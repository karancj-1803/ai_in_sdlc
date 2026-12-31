"""Validating, previewing, applying and annotating patches."""

import datetime
import difflib
import hashlib
import re
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.agents.code_development.code_checks import structure_warnings
from app.agents.code_development.constants import MAX_CHANGES_PER_FILE, VBSCRIPT_SUFFIXES, VB_MODIFIERS, VB_PARSERS
from app.agents.code_development.models import PatchChange, PatchProposal, PatchValidationResult
from app.agents.code_development.ticket_markers import ticket_markers


class PatchApplyMixin:
    # ---- one file: the model writes the fix, the checked fix is the fallback ---------------------
    def _breakage(self, target_file: Path, proposal: PatchProposal) -> List[str]:
        """New syntax errors the patch would cause, as messages the model can act on."""
        try:
            original = self._read_text_with_encoding(target_file)[0]
            warnings = self.validate_structure(target_file, original, self.apply_changes_for_preview(target_file, proposal))["warnings"]
        except Exception:  # noqa: BLE001 - validate_patch reports a patch that cannot be applied
            return []
        return [w for w in warnings if "no longer parses" in w]

    def validate_patch(self, patch: PatchProposal, file_path: Path) -> PatchValidationResult:
        errors: List[str] = []
        if patch is None:
            return PatchValidationResult(valid=False, errors=["Patch proposal is missing."])
        if not patch.changes:
            return PatchValidationResult(valid=False, errors=["Patch proposal contains no changes."])
        if len(patch.changes) > MAX_CHANGES_PER_FILE:
            return PatchValidationResult(
                valid=False, errors=[f"Patch proposal has {len(patch.changes)} changes; at most {MAX_CHANGES_PER_FILE} per file."])

        file_text, _ = self._read_text_with_encoding(file_path)
        # The changes are applied one after another, so each is checked against the text the
        # earlier ones leave behind. That is also exactly what the preview and the apply do.
        current_text = self._normalize_newlines(file_text)
        total_matches = 0

        for index, change in enumerate(patch.changes, start=1):
            if change.operation != "replace":
                errors.append(f"Change {index} has unsupported operation '{change.operation}'.")
            if not change.old_code or not change.old_code.strip():
                errors.append(f"Change {index} has empty old_code.")
                continue
            if not change.new_code or not change.new_code.strip():
                errors.append(f"Change {index} has empty new_code.")
                continue
            if change.old_code == change.new_code:
                errors.append(f"Change {index} is a no-op.")

            normalized_old_code = self._normalize_newlines(change.old_code)
            if current_text.count(normalized_old_code) == 1:
                match_count = 1
            else:
                _, _, match_count = self._find_flexible_match(current_text, normalized_old_code)

            total_matches += match_count
            if match_count == 0:
                where = "the target file" if index == 1 else "the target file after the earlier changes"
                errors.append(f"Change {index} old_code was not found in {where}: {change.old_code[:80]}")
            elif match_count != 1:
                errors.append(f"Change {index} old_code is ambiguous: found {match_count} matches.")
            else:
                current_text = self._replace_once(current_text, normalized_old_code,
                                                  self._normalize_newlines(change.new_code))

        if errors:
            return PatchValidationResult(valid=False, errors=errors, match_count=total_matches)
        return PatchValidationResult(valid=True, errors=[], match_count=total_matches)

    def _replace_once(self, text: str, old_code: str, new_code: str) -> str:
        """Replace the one place old_code occurs, exactly or ignoring whitespace differences."""
        if text.count(old_code) == 1:
            return text.replace(old_code, new_code, 1)
        start, end, match_count = self._find_flexible_match(text, old_code)
        if match_count != 1:
            raise ValueError("Patch old_code is missing or ambiguous after flexible matching.")
        replacement = self._align_replacement_indentation(text[start:end], new_code)
        return text[:start] + replacement + text[end:]

    def _apply_changes(self, normalized_text: str, patch: PatchProposal) -> str:
        """Every change of a patch, in order, each against the text the earlier ones leave."""
        updated = normalized_text
        for change in patch.changes:
            updated = self._replace_once(updated, self._normalize_newlines(change.old_code),
                                         self._normalize_newlines(change.new_code))
        return updated

    def apply_changes_for_preview(self, file_path: Path, patch: PatchProposal) -> str:
        file_text, _ = self._read_text_with_encoding(file_path)
        updated = self._apply_changes(self._normalize_newlines(file_text), patch)
        return self._restore_newlines(updated, self._get_newline_style(file_text))

    @staticmethod
    def _display_path(file_path: Path, repo_root: str) -> str:
        """Path relative to the repository root, with forward slashes; just the file name if outside it."""
        try:
            return file_path.resolve().relative_to(Path(repo_root).resolve()).as_posix()
        except (ValueError, OSError):
            return file_path.name

    def generate_diff(self, file_path: Path, patch: PatchProposal, display_path: Optional[str] = None) -> str:
        original_text, _ = self._read_text_with_encoding(file_path)
        updated_text = self.apply_changes_for_preview(file_path, patch)
        original_lines = original_text.splitlines(keepends=True)
        updated_lines = updated_text.splitlines(keepends=True)
        return "".join(difflib.unified_diff(
            original_lines,
            updated_lines,
            fromfile=display_path or str(file_path),
            tofile=display_path or str(file_path),
        ))

    def request_approval(
        self,
        patch: PatchProposal,
        diff_text: str,
        structural_validation: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "status": "WAITING_APPROVAL",
            "patch": patch.model_dump(),
            "diff": diff_text,
            "structural_validation": structural_validation,
        }

    def create_backup(
        self,
        file_path: Path,
        backup_root: Optional[Path] = None,
        ticket_id: Optional[str] = None,
        repo_root: Optional[Path] = None,
    ) -> Path:
        timestamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")

        if backup_root is not None:
            backup_root = backup_root.resolve()
            backup_root.mkdir(parents=True, exist_ok=True)

            safe_ticket = re.sub(r"[^A-Za-z0-9_.-]+", "_", (ticket_id or "ticket").strip())
            ticket_dir = backup_root / safe_ticket

            if repo_root is not None:
                resolved_repo = repo_root.resolve()
                resolved_file = file_path.resolve()
                try:
                    relative_file = resolved_file.relative_to(resolved_repo)
                except ValueError as exc:
                    raise ValueError("Target file is outside the repository root.") from exc
                backup_path = ticket_dir / relative_file.parent / f"{file_path.name}.{timestamp}.bak"
            else:
                backup_path = ticket_dir / f"{file_path.name}.{timestamp}.bak"

            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_bytes(file_path.read_bytes())
            return backup_path

        backup_path = file_path.with_name(f"{file_path.name}.{timestamp}.bak")
        backup_path.write_bytes(file_path.read_bytes())
        return backup_path

    def apply_patch(
        self,
        file_path: Path,
        patch: PatchProposal,
        backup_root: Optional[Path] = None,
        ticket_id: Optional[str] = None,
        repo_root: Optional[Path] = None,
    ) -> Dict[str, Any]:
        validation = self.validate_patch(patch, file_path)
        if not validation.valid:
            raise ValueError("; ".join(validation.errors))

        backup_path = self.create_backup(
            file_path,
            backup_root=backup_root,
            ticket_id=ticket_id,
            repo_root=repo_root,
        )
        original_text, encoding = self._read_text_with_encoding(file_path)
        newline = self._get_newline_style(original_text)

        try:
            updated_text = self._restore_newlines(
                self._apply_changes(self._normalize_newlines(original_text), patch), newline)
            temporary_path = file_path.with_name(f".{file_path.name}.tmp")
            with temporary_path.open("w", encoding=encoding, newline="") as output:
                output.write(updated_text)
            temporary_path.replace(file_path)
        except Exception:
            with file_path.open("w", encoding=encoding, newline="") as output:
                output.write(original_text)
            raise

        return {
            "backup_file": str(backup_path),
            "patch_applied": True,
            "changes_count": len(patch.changes),
        }

    def apply_patch_set(
        self,
        targets: List[Tuple[Path, PatchProposal]],
        backup_root: Optional[Path] = None,
        ticket_id: Optional[str] = None,
        repo_root: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Apply patches to several files as one unit: all of them, or none.

        Every patch is checked against its file first. If a write fails part way, the
        files already written are put back from their backups.
        """
        if not targets:
            raise ValueError("No patches to apply.")
        for path, proposal in targets:
            result = self.validate_patch(proposal, path)
            if not result.valid:
                raise ValueError(f"{path.name}: " + "; ".join(result.errors))
            self.apply_changes_for_preview(path, proposal)

        done: List[Tuple[Path, str]] = []
        changes = 0
        try:
            for path, proposal in targets:
                applied = self.apply_patch(path, proposal, backup_root=backup_root,
                                           ticket_id=ticket_id, repo_root=repo_root)
                done.append((path, applied["backup_file"]))
                changes += applied["changes_count"]
            applied_file_hashes = {
                str(path): hashlib.sha256(path.read_bytes()).hexdigest()
                for path, _ in done
            }
        except Exception:
            for path, backup in reversed(done):
                shutil.copy2(backup, path)
            raise
        return {
            "backup_file": done[0][1],
            "backup_files": [backup for _, backup in done],
            "files_modified": [str(path) for path, _ in done],
            "applied_file_hashes": applied_file_hashes,
            "patch_applied": True,
            "changes_count": changes,
        }

    def validate_vbscript_structure_text(self, text: str) -> Dict[str, Any]:
        text = re.sub(r"[ \t]_[ \t]*\r?\n", " ", text)  # a continued line is one statement
        checks = {
            "Function": len(re.findall(rf"^\s*{VB_MODIFIERS}Function\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End Function": len(re.findall(r"^\s*End\s+Function\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "Sub": len(re.findall(rf"^\s*{VB_MODIFIERS}Sub\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End Sub": len(re.findall(r"^\s*End\s+Sub\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            # a block If ends its line with Then; "If x Then y = 1" needs no End If
            "If": len(re.findall(r"^\s*If\b.*\bThen[ \t\r]*(?:'.*)?$", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End If": len(re.findall(r"^\s*End\s+If\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "Select Case": len(re.findall(r"^\s*Select\s+Case\b", text, flags=re.IGNORECASE | re.MULTILINE)),
            "End Select": len(re.findall(r"^\s*End\s+Select\b", text, flags=re.IGNORECASE | re.MULTILINE)),
        }
        warnings = []
        for left, right in (
            ("Function", "End Function"),
            ("Sub", "End Sub"),
            ("If", "End If"),
            ("Select Case", "End Select"),
        ):
            if checks[left] != checks[right]:
                warnings.append(f"Structural mismatch detected: {left} count ({checks[left]}) != {right} count ({checks[right]}).")
        return {"counts": checks, "warnings": warnings}

    def validate_structure(self, file_path: Path, original_text: str, patched_text: str) -> Dict[str, Any]:
        """Warnings about what a patch broke, judged the way the file's language is written.

        Every check compares the patched file with the original, so something that was already
        odd in the file (a bracket inside a string, say) is not blamed on the patch.
        """
        language = self.language_of(file_path)

        if language.parser in VB_PARSERS or file_path.suffix.lower() in VBSCRIPT_SUFFIXES:
            before = self.validate_vbscript_structure_text(original_text)["counts"]
            after = self.validate_vbscript_structure_text(patched_text)
            counts = after["counts"]
            # only a mismatch the patch adds or changes is its fault
            return {"counts": counts, "warnings": [
                warning for warning in after["warnings"]
                for left in ("Function", "Sub", "If", "Select Case")
                if warning.startswith(f"Structural mismatch detected: {left} count")
                and counts[left] - counts["End " + left.split()[0]] != before[left] - before["End " + left.split()[0]]]}

        # Brackets, JSX/HTML tags, SQL blocks and a real parser where one is installed (code_checks).
        return {"warnings": structure_warnings(file_path, language.parser, original_text, patched_text)}

    def validate_vbscript_structure(self, file_path: Path) -> Dict[str, Any]:
        text, _ = self._read_text_with_encoding(file_path)
        return self.validate_vbscript_structure_text(text)

    def _annotate_ticket_marker(self, target_file: Path, proposal: PatchProposal,
                                ticket_id: str) -> PatchProposal:
        """The proposal with ticket comments on the changes that can safely take one.

        A change stays as it is when it covers only part of a line, already names the ticket,
        changes nothing, or lands where a comment is not certainly a comment (see ticket_markers).
        """
        ticket = ticket_id.strip()
        if not ticket:
            return proposal
        try:
            current = self._normalize_newlines(self._read_text_with_encoding(target_file)[0])
        except (OSError, ValueError):
            return proposal

        changes: List[PatchChange] = []
        for change in proposal.changes:
            old_code = self._normalize_newlines(change.old_code)
            new_code = self._normalize_newlines(change.new_code)
            if current.count(old_code) == 1:
                start = current.find(old_code)
                end, replacement = start + len(old_code), new_code
            else:
                start, end, count = self._find_flexible_match(current, old_code)
                if count != 1:  # validate_patch reports it
                    changes.append(change)
                    continue
                replacement = self._align_replacement_indentation(current[start:end], new_code)
            matched = current[start:end]
            updated = current[:start] + replacement + current[end:]
            body = replacement.rstrip("\n")
            tail = replacement[len(body):]
            line_start = updated.rfind("\n", 0, start) + 1
            stop = start + len(body)
            line_end = updated.find("\n", stop)
            rest = updated[stop:len(updated) if line_end < 0 else line_end]

            markers = None
            whole_lines = not updated[line_start:start].strip() and not rest.strip()
            if (whole_lines and body.strip() and not body.startswith("\n") and ticket not in body
                    and old_code.strip() != new_code.strip() and current.count(matched) == 1):
                lines = [line for line in updated[line_start:stop].split("\n") if line.strip()]
                indent = lines[0][:len(lines[0]) - len(lines[0].lstrip())]
                markers = ticket_markers(target_file, updated, line_start, stop, ticket, len(lines) > 1, indent)
            if markers is None:
                changes.append(change)
                current = updated
                continue

            before, after = markers
            leading = updated[line_start:start]  # indentation that old_code did not include
            if before and leading:
                before = before.lstrip() + leading
            marked = before + body + after + tail
            changes.append(PatchChange(operation=change.operation, old_code=matched, new_code=marked))
            current = current[:start] + marked + current[end:]

        marked_proposal = PatchProposal(summary=proposal.summary, risk=proposal.risk, changes=changes)
        # Last line of defence: never let the comments be what stops the file from parsing.
        if self._breakage(target_file, marked_proposal) and not self._breakage(target_file, proposal):
            return proposal
        return marked_proposal
