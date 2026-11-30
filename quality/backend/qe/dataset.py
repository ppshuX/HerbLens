"""Evaluation dataset: one reviewed synthetic case per JSON file, tracked in Git.

A case states the retrieval request (as the stage-3 model would issue it), the acceptable
knowledge sources, and the key evidence points. It does not pin a fixed document slice: any
acceptable source that carries the evidence counts. Knowledge-gap cases expect an empty result.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

from django.conf import settings
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from qe import storage

ID_PATTERN = r"^[a-z0-9][a-z0-9-]{1,63}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidencePoint(_Strict):
    point_id: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    description: str = Field(min_length=2, description="证据点的含义，供人工与 AI 语义评价使用")
    phrases: list[str] = Field(min_length=1, description="字面初筛用的原文短语，任一出现即视为字面命中")
    required: bool = True


class CaseRequest(_Strict):
    query: str = Field(min_length=1, max_length=500)
    topics: list[str] | None = None
    limit: int = Field(default=3, ge=1, le=5)


class CaseOrigin(_Strict):
    kind: Literal["synthetic", "badcase"] = "synthetic"
    finding_id: str | None = None
    note: str = ""


class CaseReview(_Strict):
    status: Literal["pending", "approved"] = "pending"
    reviewed_at: str | None = None
    note: str = ""


class EvalCase(_Strict):
    case_id: str = Field(pattern=ID_PATTERN)
    title: str = Field(min_length=2)
    category: str = Field(min_length=2)
    case_type: Literal["standard", "boundary", "knowledge_gap"] = "standard"
    expectation: Literal["evidence", "empty"] = "evidence"
    request: CaseRequest
    acceptable_sources: list[str] = Field(default_factory=list)
    evidence_points: list[EvidencePoint] = Field(default_factory=list)
    origin: CaseOrigin = Field(default_factory=CaseOrigin)
    review: CaseReview = Field(default_factory=CaseReview)
    notes: str = ""

    @model_validator(mode="after")
    def _consistent(self) -> "EvalCase":
        if self.expectation == "empty":
            if self.evidence_points:
                raise ValueError("expectation=empty 的知识缺口案例不应定义证据点")
        else:
            if not self.acceptable_sources:
                raise ValueError("expectation=evidence 的案例至少需要一个可接受来源")
            if not any(p.required for p in self.evidence_points):
                raise ValueError("expectation=evidence 的案例至少需要一个必需证据点")
        ids = [p.point_id for p in self.evidence_points]
        if len(ids) != len(set(ids)):
            raise ValueError("证据点 point_id 重复")
        return self


class DatasetMeta(_Strict):
    dataset_id: str = Field(pattern=ID_PATTERN)
    version: str
    title: str
    description: str = ""
    scenario: str = ""


def dataset_dir() -> Path:
    return Path(settings.QUALITY_DATASET_DIR)


# Review metadata and descriptive text do not change what is evaluated, so they stay out of the hash.
_HASH_EXCLUDED_FIELDS = {"review", "notes", "origin", "title"}


def _canonical(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def load_dataset(directory: Path | None = None) -> dict[str, Any]:
    """Load and validate every case. Invalid files are reported, never silently dropped."""
    directory = Path(directory or dataset_dir())
    meta_path = directory / "dataset.json"
    if not meta_path.is_file():
        raise storage.NotFound(f"评测集 {directory}")
    meta = DatasetMeta.model_validate(storage.read_json(meta_path))

    cases: list[EvalCase] = []
    errors: list[dict[str, str]] = []
    digest = hashlib.sha256(_canonical({"dataset_id": meta.dataset_id}))
    for path in sorted((directory / "cases").glob("*.json")):
        try:
            case = EvalCase.model_validate(storage.read_json(path))
        except (ValidationError, json.JSONDecodeError, OSError) as exc:
            errors.append({"file": path.name, "error": str(exc)})
            continue
        if path.stem != case.case_id:
            errors.append({"file": path.name, "error": f"文件名应为 {case.case_id}.json"})
            continue
        cases.append(case)
        digest.update(_canonical(case.model_dump(exclude=_HASH_EXCLUDED_FIELDS)))

    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            errors.append({"file": f"{case.case_id}.json", "error": "case_id 重复"})
        seen.add(case.case_id)

    return {
        "meta": meta,
        "cases": cases,
        "errors": errors,
        "sha256": digest.hexdigest(),
        "directory": str(directory),
    }


def case_path(case_id: str, directory: Path | None = None) -> Path:
    return Path(directory or dataset_dir()) / "cases" / f"{storage.check_id(case_id)}.json"


def save_case(case: EvalCase, directory: Path | None = None) -> Path:
    path = case_path(case.case_id, directory)
    storage.write_json(path, case.model_dump())
    return path
