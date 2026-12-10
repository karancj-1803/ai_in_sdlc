"""Automatic artifact validation, creation, and refresh lifecycle."""
from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Dict, Any

from .indexer import RepositoryIndexer

_REQUIRED = (
    "function_index", "file_index", "symbol_index", "dependency_index",
    "reverse_dependency_index", "function_call_graph", "function_callers",
    "search_tokens", "repository_manifest", "build_metadata",
)
_LOCKS: Dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def _project_lock(folder: Path) -> threading.RLock:
    key = str(folder.resolve())
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.RLock())


def validate_artifacts(repo_root: Path, artifact_folder: Path) -> tuple[bool, list[str]]:
    """Validate required files, JSON, and repository identity."""
    missing = [name for name in _REQUIRED if not (artifact_folder / f"{name}.json").is_file()]
    if missing:
        return False, missing

    for name in _REQUIRED:
        path = artifact_folder / f"{name}.json"
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return False, [f"invalid:{name}:{exc}"]

    try:
        metadata = json.loads((artifact_folder / "build_metadata.json").read_text(encoding="utf-8"))
        repository_root = Path(str(metadata.get("repository_root", ""))).resolve()
        if metadata and repo_root.resolve() != repository_root:
            return False, ["repository_root mismatch"]
    except (OSError, json.JSONDecodeError) as exc:
        return False, [f"invalid:build_metadata:{exc}"]

    return True, []


def _acquire_process_lock(folder: Path, timeout: float = 120.0) -> Path:
    folder.parent.mkdir(parents=True, exist_ok=True)
    lock = folder.parent / f".{folder.name}.lock"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            lock.touch(exist_ok=False)
            return lock
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 1800:
                    lock.unlink(missing_ok=True)
            except OSError:
                pass
            time.sleep(0.1)
    raise TimeoutError(f"Timed out waiting for code-analysis artifact lock: {folder}")


def _project_name(repo_root: Path) -> str:
    import os
    import re

    name = os.getenv("PROJECT_NAME", "").strip() or repo_root.name
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return name or "unknown_project"


def migrate_flat_artifacts(repo_root: Path, artifact_folder: Path) -> bool:
    """Move validated flat artifacts into <project_name>_artifacts once."""
    repo_root = repo_root.resolve()
    artifact_folder = artifact_folder.resolve()

    if artifact_folder.name.endswith("_artifacts"):
        return False

    if artifact_folder.name.lower() != "artifacts":
        return False

    required = [name for name in _REQUIRED if (artifact_folder / f"{name}.json").is_file()]
    if len(required) != len(_REQUIRED):
        return False

    metadata_path = artifact_folder / "build_metadata.json"
    if not metadata_path.is_file():
        return False

    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        stored_root = Path(str(metadata.get("repository_root", ""))).resolve()
    except (OSError, json.JSONDecodeError, ValueError):
        return False

    if stored_root != repo_root:
        return False

    project_name = _project_name(repo_root)
    project_folder = artifact_folder / f"{project_name}_artifacts"
    if project_folder.exists():
        return False

    project_folder.mkdir(parents=True, exist_ok=True)
    try:
        for source in artifact_folder.iterdir():
            if source.is_file() and source.suffix == ".json":
                shutil.move(str(source), str(project_folder / source.name))
        return True
    except Exception:
        shutil.rmtree(project_folder, ignore_errors=True)
        raise


def ensure_artifacts(repo_root: Path, artifact_folder: Path) -> Dict[str, Any]:
    """Build missing/corrupt artifacts once, or refresh changed source files."""
    repo_root = Path(repo_root).resolve()
    artifact_folder = Path(artifact_folder).resolve()

    legacy_container = artifact_folder.parent if artifact_folder.name.endswith("_artifacts") else artifact_folder
    if migrate_flat_artifacts(repo_root, legacy_container):
        artifact_folder = legacy_container / f"{_project_name(repo_root)}_artifacts"

    if artifact_folder == legacy_container:
        if migrate_flat_artifacts(repo_root, artifact_folder):
            artifact_folder = artifact_folder / f"{_project_name(repo_root)}_artifacts"

    with _project_lock(artifact_folder):
        lock = _acquire_process_lock(artifact_folder)
        try:
            migrate_flat_artifacts(repo_root, artifact_folder)
            valid, reasons = validate_artifacts(repo_root, artifact_folder)
            if not valid:
                RepositoryIndexer(repo_root).save(artifact_folder)
                valid, reasons = validate_artifacts(repo_root, artifact_folder)
                if not valid:
                    raise RuntimeError(f"Artifact validation failed after build: {reasons}")
                return {"action": "built", "reasons": reasons, "refreshed": True}

            from .repo_index import RepoIndex
            index = RepoIndex.load(artifact_folder, repo_root)
            refreshed = index.refresh_if_needed(artifact_folder)
            return {
                "action": "refreshed" if refreshed else "loaded",
                "reasons": [],
                "refreshed": refreshed,
            }
        finally:
            lock.unlink(missing_ok=True)
