"""Shapes of a proposed patch and its validation result."""

from typing import Dict, List

from pydantic import BaseModel, Field


class PatchChange(BaseModel):
    operation: str
    old_code: str
    new_code: str


class PatchProposal(BaseModel):
    summary: str
    risk: str
    changes: List[PatchChange]


class CodePatchOutput(BaseModel):
    ticket_id: str
    patched_files: List[Dict[str, str]]
    summary: str


class PatchValidationResult(BaseModel):
    valid: bool = False
    errors: List[str] = Field(default_factory=list)
    match_count: int = 0
    replacement_applied: bool = False
