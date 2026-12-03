"""Read-only view over the indexer artifacts, with BM25 retrieval.

Retrieval uses real term statistics (IDF), so rare identifiers outrank common
words. Documents are functions (name x3 + path + full body) and whole files
(path x3 + all tokens), so top-level ASP page code is searchable too.
"""
from __future__ import annotations

import hashlib
import json
import os
import math
import posixpath
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional
from dotenv import load_dotenv

from .indexer import read_text_file, tokenize
from .language_registry import SKIP_DIRS, TEXT_EXTENSIONS

load_dotenv()

REQUIRED_ARTIFACTS = (
    "function_index", "file_index", "symbol_index", "dependency_index",
    "reverse_dependency_index", "function_call_graph", "function_callers", "search_tokens",
)
OPTIONAL_ARTIFACTS = (
    "repository_manifest", "analysis_symbols", "reference_index",
    "entry_point_index", "database_index", "api_index",
    "control_flow_index", "data_flow_index", "semantic_chunks", "build_metadata",
    "qualified_symbols", "import_index", "framework_index", "unresolved_calls",
)
STOP = {
    "the", "and", "for", "with", "that", "this", "when", "from", "have", "not", "are", "was",
    "ticket", "issue", "jira", "user", "problem", "error", "should", "does", "has", "but",
    "actual", "expected", "behaviour", "behavior", "screen", "page", "summary", "description",
}


class BM25:
    def __init__(self, docs: List[List[str]], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.n = len(docs)
        self.lengths = [len(d) for d in docs]
        self.avgdl = (sum(self.lengths) / self.n) if self.n else 1.0
        self.postings: Dict[str, List[tuple]] = defaultdict(list)
        for idx, doc in enumerate(docs):
            for term, tf in Counter(doc).items():
                self.postings[term].append((idx, tf))
        self.idf = {t: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5))
                    for t, p in self.postings.items()}

    def scores(self, query: List[str]) -> Dict[int, float]:
        out: Dict[int, float] = defaultdict(float)
        for term in query:
            for idx, tf in self.postings.get(term, ()):
                norm = tf + self.k1 * (1 - self.b + self.b * self.lengths[idx] / self.avgdl)
                out[idx] += self.idf[term] * tf * (self.k1 + 1) / norm
        return out


class RepoIndex:
    def __init__(self, artifacts: Dict[str, Any], repo_root):
        self.repo_root = Path(repo_root).resolve()
        for name in REQUIRED_ARTIFACTS:
            setattr(self, name, artifacts[name])
        for name in OPTIONAL_ARTIFACTS:
            setattr(self, name, artifacts.get(name, {} if name not in {"semantic_chunks"} else []))
        self._lines_cache: Dict[str, List[str]] = {}
        self._by_lower = {f.lower(): f for f in self.file_index}
        self._by_basename: Dict[str, List[str]] = defaultdict(list)
        for f in self.file_index:
            self._by_basename[posixpath.basename(f).lower()].append(f)
        self._build_search()

    @classmethod
    def load(cls, folder, repo_root) -> "RepoIndex":
        folder = Path(folder)
        missing = [n for n in REQUIRED_ARTIFACTS if not (folder / f"{n}.json").exists()]
        print(folder)
        print(missing)
        if missing:
            raise FileNotFoundError(
                f"Index artifacts missing in {folder}: {', '.join(missing)}. "
                "Rebuild with: python -m code_analysis_agent.indexer <repo_root> <folder>")
        data = {n: json.loads((folder / f"{n}.json").read_text(encoding="utf-8"))
                for n in REQUIRED_ARTIFACTS}
        for n in OPTIONAL_ARTIFACTS:
            path = folder / f"{n}.json"
            if path.exists():
                data[n] = json.loads(path.read_text(encoding="utf-8"))
        return cls(data, repo_root)

    # ---- search ----------------------------------------------------------
    def _build_search(self) -> None:
        self._fids = list(self.function_index)
        fdocs = []
        for fid in self._fids:
            m = self.function_index[fid]
            fdocs.append(tokenize(m["name"]) * 3 + tokenize(m["file"]) + tokenize(m["body"]))
        self._fbm = BM25(fdocs)
        self._files = list(self.file_index)
        self._filebm = BM25([tokenize(f) * 3 + list(self.search_tokens.get(f, [])) for f in self._files])

    def search(self, query: str, k_functions: int = 8, k_files: int = 4) -> List[Dict[str, Any]]:
        q = [t for t in dict.fromkeys(tokenize(query)) if t not in STOP]
        if not q:
            return []
        results: List[Dict[str, Any]] = []
        fs = sorted(self._fbm.scores(q).items(), key=lambda kv: -kv[1])[:k_functions]
        for idx, score in fs:
            m = self.function_index[self._fids[idx]]
            results.append({"kind": "function", "id": m["id"], "file": m["file"],
                            "start_line": m["start_line"], "end_line": m["end_line"],
                            "score": round(score, 2)})
        file_scores = self._filebm.scores(q)
        for idx in list(file_scores):
            if len(self.reverse_dependency_index.get(self._files[idx], ())) > 50:
                file_scores[idx] *= 0.5
        for idx, score in sorted(file_scores.items(), key=lambda kv: -kv[1])[:k_files]:
            results.append({"kind": "file", "id": self._files[idx], "file": self._files[idx],
                            "score": round(score, 2)})

        # Symbol and chunk matches provide exact-symbol and semantic-style fallback
        # coverage without indexing unsupported repository languages.
        query_lower = str(query).lower()
        for sid, meta in self.analysis_symbols.items():
            text = f"{meta.get('name', '')} {meta.get('kind', '')}".lower()
            if any(term in text for term in q):
                results.append({"kind": "symbol", "id": sid, "file": meta["file"],
                                "start_line": meta["start_line"], "end_line": meta["end_line"],
                                "score": round(sum(1 for term in q if term in text) * 1.5, 2)})
        chunk_hits: List[Dict[str, Any]] = []
        for chunk in (self.semantic_chunks or []):
            text = str(chunk.get("text", ""))[:4000].lower()
            lexical = sum(1 for term in q if term in text)
            similarity = SequenceMatcher(None, query_lower[:500], text[:500]).ratio()
            score = lexical * 1.2 + similarity * 4.0
            if score > 1.0:
                chunk_hits.append({"kind": "chunk", "id": chunk["id"], "file": chunk["file"],
                                   "start_line": chunk["start_line"], "end_line": chunk["end_line"],
                                   "score": round(score, 2)})
        results.extend(sorted(chunk_hits, key=lambda h: -h["score"] )[:6])

        unique: Dict[tuple, Dict[str, Any]] = {}
        for hit in results:
            key = (hit["kind"], hit["id"])
            if key not in unique or hit["score"] > unique[key]["score"]:
                unique[key] = hit
        results = sorted(unique.values(), key=lambda h: -h["score"] )[:30]

        query_terms = set(str(query).lower().replace("_", " ").split())
        framework = getattr(self, "framework_index", {})
        imports = getattr(self, "import_index", {})
        for hit in results:
            hit_file = hit.get("file", "")
            hit_id = str(hit.get("id", "")).lower()
            hit_name = posixpath.basename(hit_file).lower()
            if any(term and (term == hit_name or term in hit_id) for term in query_terms):
                hit["score"] = round(hit["score"] + 2.0, 2)
            if hit_file in imports:
                if any(term in " ".join(imports[hit_file]).lower() for term in query_terms):
                    hit["score"] = round(hit["score"] + 1.5, 2)
            if hit_file in framework:
                entries = " ".join(framework[hit_file].get("entries", [])).lower()
                if any(term in entries for term in query_terms):
                    hit["score"] = round(hit["score"] + 1.0, 2)

        return sorted(results, key=lambda h: -h["score"] )[:30]

    # ---- lookups -----------------------------------------------------------
    def resolve_file(self, path: str) -> Optional[str]:
        norm = posixpath.normpath(str(path).replace("\\", "/").strip().lstrip("/"))
        if norm.lower() in self._by_lower:
            return self._by_lower[norm.lower()]
        matches = self._by_basename.get(posixpath.basename(norm).lower(), [])
        return matches[0] if len(matches) == 1 else None

    def resolve_function(self, ref: str) -> List[str]:
        ref = str(ref).strip()
        if ref in self.function_index:
            return [ref]
        lowered = ref.lower()
        qualified = getattr(self, "qualified_symbols", {})
        if lowered in qualified:
            fid = qualified[lowered].get("id")
            return [fid] if fid in self.function_index else []
        qualified_matches = [
            meta["id"] for key, meta in qualified.items()
            if key.endswith("::" + lowered) or meta.get("qualified_name", "").lower().endswith("::" + lowered)
        ]
        if len(qualified_matches) == 1:
            return qualified_matches
        exact = [f for f in self.function_index if f.lower() == lowered]
        if exact:
            return exact
        if "::" in ref:
            file_part, name = ref.rsplit("::", 1)
            file = self.resolve_file(file_part)
            return [f for f in (self.file_index.get(file) or {}).get("functions", [])
                    if self.function_index[f]["name"].lower() == name.lower()]
        return list(self.symbol_index.get(lowered, []))

    def function_at(self, file: str, line: int) -> str:
        best, span = "", None
        for fid in (self.file_index.get(file) or {}).get("functions", []):
            m = self.function_index[fid]
            if m["start_line"] <= line <= m["end_line"]:
                size = m["end_line"] - m["start_line"]
                if span is None or size < span:
                    best, span = fid, size
        return best

    def lines(self, file: str) -> List[str]:
        if file not in self._lines_cache:
            if len(self._lines_cache) > 300:
                self._lines_cache.clear()
            path = (self.repo_root / file).resolve()
            try:
                path.relative_to(self.repo_root)
                self._lines_cache[file] = read_text_file(path).splitlines()
            except (ValueError, OSError):
                self._lines_cache[file] = []
        return self._lines_cache[file]

    def describe(self, fid: str) -> str:
        m = self.function_index[fid]
        return f"{fid} (lines {m['start_line']}-{m['end_line']})"

    def refresh_if_needed(self, artifact_folder) -> bool:
        """Rebuild when an ASP/INC/JS/XML file hash differs from the indexed manifest.

        This is intentionally scoped: other repository file types do not participate
        in code analysis or index invalidation.
        """
        from .indexer import RepositoryIndexer
        project_name = os.getenv("PROJECT_NAME")
        manifest = self.repository_manifest if isinstance(self.repository_manifest, dict) else {}
        changed = False
        allowed = TEXT_EXTENSIONS
        current_files = set()
        for path in self.repo_root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in allowed:
                continue
            if set(path.relative_to(self.repo_root).parts) & SKIP_DIRS:
                continue
            rel = path.relative_to(self.repo_root).as_posix()
            current_files.add(rel)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if manifest.get(rel, {}).get("hash") != digest:
                changed = True
                break
        if set(manifest) != current_files:
            changed = True
        if not changed:
            return False

        RepositoryIndexer(self.repo_root).save(artifact_folder)
        refreshed = RepoIndex.load(artifact_folder, self.repo_root)
        for name in REQUIRED_ARTIFACTS:
            setattr(self, name, getattr(refreshed, name))
        for name in OPTIONAL_ARTIFACTS:
            setattr(self, name, getattr(refreshed, name))
        self._lines_cache.clear()
        self._by_lower = {f.lower(): f for f in self.file_index}
        self._by_basename.clear()
        for f in self.file_index:
            self._by_basename[posixpath.basename(f).lower()].append(f)
        self._build_search()
        return True
