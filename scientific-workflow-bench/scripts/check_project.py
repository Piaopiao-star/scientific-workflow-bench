#!/usr/bin/env python3
"""Check a scientific benchmark's recorded evidence without executing task code."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath


class ContractError(ValueError):
    """A malformed project or unsafe project-relative path."""


def safe_path(root: Path, relative: str, *, must_exist: bool = True) -> Path:
    """Resolve a portable file path, rejecting traversal and symlink components."""
    if not isinstance(relative, str) or not relative or "\\" in relative or "\x00" in relative:
        raise ContractError(f"invalid relative path: {relative!r}")
    pure = PurePosixPath(relative)
    if pure.is_absolute() or ".." in pure.parts or relative in (".", ""):
        raise ContractError(f"unsafe relative path: {relative!r}")
    if re.match(r"^[A-Za-z]:", relative):
        raise ContractError(f"absolute drive path is not allowed: {relative!r}")
    base = root.resolve()
    candidate = base
    for part in pure.parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise ContractError(f"symbolic links are not allowed: {relative!r}")
    try:
        candidate.resolve().relative_to(base)
    except ValueError as exc:
        raise ContractError(f"path escapes project: {relative!r}") from exc
    if must_exist and not candidate.is_file():
        raise ContractError(f"missing regular file: {relative!r}")
    return candidate


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContractError(f"cannot read JSON {path.name}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContractError(f"{path.name} must contain a JSON object")
    return value


class Checker:
    def __init__(self, project: Path, level: str):
        self.root = project.resolve()
        self.level = level
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.checks: list[str] = []

    def error(self, code: str, message: str, path: str = "") -> None:
        self.errors.append({"code": code, "path": path, "message": message})

    def warning(self, code: str, message: str, path: str = "") -> None:
        self.warnings.append({"code": code, "path": path, "message": message})

    def file(self, path: str) -> Path | None:
        try:
            return safe_path(self.root, path)
        except (ContractError, OSError) as exc:
            self.error("path", str(exc), str(path))
            return None

    def document(self, path: str) -> dict:
        file_path = self.file(path)
        if file_path is None:
            return {}
        try:
            return read_json(file_path)
        except ContractError as exc:
            self.error("json", str(exc), path)
            return {}

    def result(self) -> dict:
        return {"level": self.level, "ok": not self.errors,
                "errors": self.errors, "warnings": self.warnings,
                "checks": self.checks,
                "verification_scope": "结构和记录一致性检查，不等于科学有效性；不执行任务代码。"}


SPLITS = ("train", "validation")
EVIDENCE_KEYS = ("data_audit", "reference_runs", "independent_check", "controls",
                 "isolation", "package_replay", "source_independent_validation",
                 "agent_calibration", "scientific_review", "formal_acceptance")
DRAFT_FILES = tuple("authoring/" + name + ".md" for name in (
    "concept", "recipe", "source-ledger", "coverage", "review", "acceptance", "experience"))
HASH = re.compile(r"^[0-9a-f]{64}$")


def nonempty(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def number(value, *, zero=False) -> bool:
    return (type(value) in (int, float) and value == value and
            value != float("inf") and (value >= 0 if zero else value > 0))


def _check_project(project: Path | str, level: str = "draft") -> dict:
    checker = Checker(Path(project), level)
    checker.checks = []
    if level not in ("draft", "build", "release"):
        checker.error("level", "level must be draft, build or release")
        return checker.result()
    if not checker.root.is_dir():
        checker.error("project", "project directory does not exist")
        return checker.result()
    task = checker.document("task.json")
    config = checker.document("config.json")
    checker.document("domain-profile.json")
    for path in DRAFT_FILES + ("public/instruction.md",):
        checker.file(path)
    if not task or not config:
        return checker.result()
    for doc, name in ((task, "task.json"), (config, "config.json")):
        if type(doc.get("schema_version")) is not int or doc["schema_version"] != 1:
            checker.error("schema", "schema_version must be 1", name)
    for field in ("task_id", "version", "scientific_field"):
        if not nonempty(task.get(field)):
            checker.error("field", f"{field} must be nonempty", "task.json")
    if "task_kind" not in task:
        checker.warning("legacy_task_kind", "legacy task has no explicit workflow kind; not automatically classified", "task.json")
        if task.get("parent_workflow") is not None:
            checker.error("task_kind", "parent_workflow requires explicit short_workflow kind", "task.json")
    elif task.get("task_kind") not in ("long_workflow", "short_workflow"):
        checker.error("task_kind", "task_kind must be long_workflow or short_workflow", "task.json")
    elif task["task_kind"] == "long_workflow":
        if task.get("parent_workflow") is not None:
            checker.error("parent_workflow", "long_workflow must not have a parent_workflow", "task.json")
    else:
        parent = task.get("parent_workflow")
        if (not isinstance(parent, dict) or not nonempty(parent.get("task_id"))
                or not nonempty(parent.get("version"))
                or not isinstance(parent.get("task_json_sha256"), str)
                or not HASH.fullmatch(parent["task_json_sha256"])
                or parent["task_id"] == task.get("task_id")):
            checker.error("parent_workflow", "short_workflow requires a distinct parent id, version and task.json SHA-256", "task.json")
    if task.get("stage") not in ("draft", "built", "computationally_verified"):
        checker.error("stage", "unknown task stage", "task.json")
    if config.get("mode") not in ("full", "draft", "build", "validate", "resume"):
        checker.error("config", "unknown execution mode", "config.json")
    budget = config.get("budget")
    if not isinstance(budget, dict):
        checker.error("config", "budget must be an object")
    else:
        for key in ("cpu_threads", "memory_gb", "wall_hours", "download_gb", "storage_gb", "model_calls"):
            if key not in budget or (budget[key] is not None and not number(budget[key], zero=key in ("model_calls", "download_gb"))):
                checker.error("config", f"invalid budget.{key}")
    solver = config.get("solver")
    if not isinstance(solver, dict):
        checker.error("config", "solver must be an object")
    else:
        if not (type(solver.get("enabled")) is bool or solver.get("enabled") == "auto"):
            checker.error("config", "solver.enabled must be auto or a boolean")
        for key, minimum in (("trials_per_version", 1), ("max_revision_rounds", 0)):
            if type(solver.get(key)) is not int or solver[key] < minimum:
                checker.error("config", f"invalid solver.{key}")
    if type(config.get("max_candidate_attempts")) is not int or config["max_candidate_attempts"] < 1:
        checker.error("config", "max_candidate_attempts must be a positive integer")

    def records(name, *, required=False):
        value = task.get(name)
        if not isinstance(value, list):
            checker.error("type", f"{name} must be an array")
            return []
        if required and not value:
            checker.error("empty", f"{name} must not be empty")
        result = []
        for item in value:
            if not isinstance(item, dict):
                checker.error("type", f"{name} entries must be objects")
            else:
                result.append(item)
        return result

    def strings(value, label, *, required=False):
        if not isinstance(value, list) or any(not nonempty(x) for x in value):
            checker.error("type", f"{label} must be an array of nonempty strings")
            return []
        if required and not value:
            checker.error("empty", f"{label} must not be empty")
        if len(set(value)) != len(value):
            checker.error("duplicate", f"duplicate values in {label}")
        return value

    def index(items, label):
        result = {}
        for item in items:
            key = item.get("id")
            if not nonempty(key):
                checker.error("id", f"{label} requires a nonempty id")
            elif key in result:
                checker.error("duplicate", f"duplicate {label} id: {key}")
            else:
                result[key] = item
        return result

    def refs(value, known, label, *, required=False):
        values = strings(value, label, required=required)
        for ref in values:
            if ref not in known:
                checker.error("reference", f"unknown {label}: {ref}")
        return values

    def path_syntax(path, label):
        try:
            safe_path(checker.root, path, must_exist=False)
            return PurePosixPath(path).as_posix()
        except (ContractError, OSError) as exc:
            checker.error("path", f"{label}: {exc}")
            return None

    referenced_artifacts = set()

    def evidence_paths(value, label, *, required=False, exists=False):
        paths = strings(value, label, required=required)
        for path in paths:
            normalized = path_syntax(path, label)
            if normalized:
                referenced_artifacts.add(normalized)
            if normalized and exists:
                checker.file(path)
        return paths

    sources = index(records("sources", required=True), "source")
    operations = index(records("operations", required=True), "operation")
    deliverables = index(records("deliverables", required=True), "deliverable")
    rubric = index(records("rubric", required=True), "rubric")
    critical = index(records("critical_requirements"), "critical requirement")
    runs = index(records("runs"), "run")
    controls = index(records("controls"), "control")
    public = records("public_files", required=True)
    private = records("private_files")
    instances = task.get("instances")
    if not isinstance(instances, dict):
        checker.error("instances", "instances must be an object")
        instances = {}

    for key, source in sources.items():
        for field in ("uri", "study_id", "lineage_group"):
            if not nonempty(source.get(field)):
                checker.error("source", f"source {key} requires {field}")
        strings(source.get("entity_ids"), f"source {key} entity_ids")
        if source.get("split") not in SPLITS + ("shared_reference",):
            checker.error("source", f"invalid split for source {key}")
        if source.get("kind") not in ("real", "semi_synthetic", "synthetic", "reference"):
            checker.error("source", f"invalid kind for source {key}")
        if source.get("split") == "shared_reference" and source.get("kind") != "reference":
            checker.error("source", f"shared_reference must be reference data: {key}")
        if type(source.get("identity_verified")) is not bool:
            checker.error("source", f"source {key} identity_verified must be boolean")
        evidence_paths(source.get("evidence"), f"source {key} evidence",
                       required=level == "release", exists=level != "draft")
        if level == "release" and source.get("identity_verified") is not True:
            checker.error("identity", f"source identity is not verified: {key}")
    split_sources = {split: [] for split in SPLITS}
    for split in SPLITS:
        instance = instances.get(split)
        if not isinstance(instance, dict):
            checker.error("instances", f"missing {split} instance")
            continue
        selected = refs(instance.get("source_ids"), sources, f"{split} source_ids", required=True)
        for source_id in selected:
            source = sources.get(source_id, {})
            if source.get("split") not in (split, "shared_reference"):
                checker.error("split", f"{split} uses source assigned to another split: {source_id}")
            if source.get("split") != "shared_reference":
                split_sources[split].append(source)
        if not split_sources[split]:
            checker.error("split", f"{split} requires its own evaluation source")
        covered = refs(instance.get("operation_ids"), operations, f"{split} operation_ids", required=True)
        required = {key for key, op in operations.items() if op.get("required") is True}
        if required - set(covered):
            checker.error("coverage", f"{split} misses required operations: {sorted(required - set(covered))}")
        for field in ("input_layer", "scope"):
            if not nonempty(instance.get(field)):
                checker.error("instances", f"{split}.{field} must be nonempty")
    # Check declared source pools as well as references; unused records cannot hide overlap.
    for train in (s for s in sources.values() if s.get("split") == "train"):
        for valid in (s for s in sources.values() if s.get("split") == "validation"):
            for field in ("uri", "study_id", "lineage_group"):
                if nonempty(train.get(field)) and train.get(field) == valid.get(field):
                    checker.error("source_overlap", f"train/validation share {field}: {train[field]}")
            left = train.get("entity_ids") if isinstance(train.get("entity_ids"), list) else []
            right = valid.get("entity_ids") if isinstance(valid.get("entity_ids"), list) else []
            overlap = {x for x in left if isinstance(x, str)} & {x for x in right if isinstance(x, str)}
            if overlap:
                checker.error("source_overlap", f"train/validation share entities: {sorted(overlap)}")
    for key, operation in operations.items():
        for field in ("capability", "input_type"):
            if not nonempty(operation.get(field)):
                checker.error("operation", f"operation {key} requires {field}")
        if type(operation.get("required")) is not bool:
            checker.error("operation", f"operation {key}.required must be boolean")
        strings(operation.get("allowed_methods"), f"operation {key} allowed_methods")

    declared_files = {}
    actual_file_hashes = {}
    for pool, entries in (("public", public), ("private", private)):
        for entry in entries:
            path = path_syntax(entry.get("path"), pool + " file")
            if not path:
                continue
            if path in declared_files:
                checker.error("duplicate", f"file declared more than once: {path}")
            declared_files[path] = entry
            allowed = ("public/",) if pool == "public" else ("private/", "authoring/", "evidence/")
            if not path.startswith(allowed):
                checker.error("visibility", f"{pool} path outside permitted roots: {path}")
            if not nonempty(entry.get("role")):
                checker.error("file", f"missing role: {path}")
            if pool == "public":
                if entry.get("role") not in ("instruction", "input", "reference"):
                    checker.error("file", f"invalid public role: {path}")
                if entry.get("split") not in SPLITS + ("both",):
                    checker.error("split", f"invalid file split: {path}")
                source_id = entry.get("source_id")
                if source_id is not None and (not isinstance(source_id, str) or source_id not in sources):
                    checker.error("reference", f"unknown source_id for {path}")
                source = sources.get(source_id, {}) if isinstance(source_id, str) else {}
                if entry.get("role") == "reference" and not source:
                    checker.error("reference", f"reference file requires a known source_id: {path}")
                if source.get("split") in SPLITS:
                    source_split = source["split"]
                    if entry.get("split") != source_split:
                        checker.error("split", f"case-derived file must retain source split {source_split}: {path}")
                    instance = instances.get(source_split, {})
                    selected = instance.get("source_ids", []) if isinstance(instance, dict) else []
                    if not isinstance(selected, list) or source_id not in selected:
                        checker.error("split", f"file source absent from its instance: {path}")
                if entry.get("role") == "input":
                    if entry.get("split") not in SPLITS or source.get("split") != entry.get("split"):
                        checker.error("split", f"input requires matching case source and split: {path}")
                if source.get("split") == "shared_reference" and entry.get("role") != "reference":
                    checker.error("source", f"shared_reference requires role=reference: {path}")
            digest = entry.get("sha256")
            if digest is not None and (not isinstance(digest, str) or not HASH.fullmatch(digest)):
                checker.error("hash", f"invalid SHA-256: {path}")
            if level != "draft":
                actual = checker.file(path)
                if not isinstance(digest, str) or not HASH.fullmatch(digest):
                    checker.error("hash", f"missing SHA-256: {path}")
                elif actual:
                    actual_file_hashes[path] = sha256_file(actual)
                    if actual_file_hashes[path] != digest:
                        checker.error("hash", f"SHA-256 mismatch: {path}")
    # A private control may reuse a public input verbatim. Validate each explicit
    # copy, never exempt an entire digest: another private answer can share it.
    public_by_path = {entry.get("path"): entry for entry in public
                      if isinstance(entry.get("path"), str)}
    verified_input_copies = set()
    for entry in private:
        if entry.get("role") != "public_input_copy":
            continue
        path = path_syntax(entry.get("path"), "private input copy")
        origin = entry.get("public_origin")
        origin_path = path_syntax(origin, "public input copy origin")
        source = public_by_path.get(origin) if isinstance(origin, str) else None
        valid = bool(path and origin_path and source and source.get("role") == "input")
        if not valid:
            checker.error("public_input_copy", "public_origin must exactly reference a declared public input", str(entry.get("path")))
        if not nonempty(entry.get("copy_reason")):
            checker.error("public_input_copy", "public_input_copy requires a nonempty copy_reason", str(entry.get("path")))
            valid = False
        if level != "draft" and valid:
            digest = entry.get("sha256")
            valid = (isinstance(digest, str) and bool(HASH.fullmatch(digest)) and
                     digest == source.get("sha256") and
                     actual_file_hashes.get(path) == digest and
                     actual_file_hashes.get(origin_path) == digest)
            if not valid:
                checker.error("public_input_copy", "copy and public_origin must have equal verified content hashes", path)
            else:
                verified_input_copies.add(id(entry))
    instructions = [p for p in public if p.get("role") == "instruction"]
    primary_instructions = [p for p in instructions if p.get("path") == "public/instruction.md"]
    if len(primary_instructions) != 1 or primary_instructions[0].get("split") != "both":
        checker.error("instruction", "public/instruction.md must have role=instruction and split=both")
    if level != "draft":
        for split in SPLITS:
            if not any(p.get("role") == "input" and p.get("split") == split for p in public):
                checker.error("inputs", f"no public input for {split}")
    for key, deliverable in deliverables.items():
        path_syntax(deliverable.get("path"), f"deliverable {key}")
        for field in ("format", "semantics"):
            if not nonempty(deliverable.get(field)):
                checker.error("deliverable", f"deliverable {key} requires {field}")
        if type(deliverable.get("required")) is not bool:
            checker.error("deliverable", f"deliverable {key}.required must be boolean")
        strings(deliverable.get("fields"), f"deliverable {key} fields")
        for field in ("tolerance", "equivalence"):
            if field not in deliverable:
                checker.error("deliverable", f"deliverable {key} must declare {field}")
    mapped = set()
    for key, item in rubric.items():
        mapped.update(refs(item.get("deliverable_ids"), deliverables, f"rubric {key} deliverable_ids", required=True))
        if not number(item.get("max_points"), zero=True):
            checker.error("rubric", f"rubric {key} max_points must be nonnegative")
        for field in ("requirement", "evidence_basis", "acceptance"):
            if not nonempty(item.get(field)):
                checker.error("rubric", f"rubric {key} requires {field}")
        if "equivalent_answers" not in item:
            checker.error("rubric", f"rubric {key} must declare equivalent_answers")
    for key, deliverable in deliverables.items():
        if deliverable.get("required") and key not in mapped:
            checker.error("rubric", f"required deliverable is not mapped to rubric: {key}")
    for key, item in critical.items():
        refs(item.get("rubric_ids"), rubric, f"critical {key} rubric_ids", required=True)
        for field in ("description", "verification"):
            if not nonempty(item.get(field)):
                checker.error("critical", f"critical {key} requires {field}")

    evidence = task.get("evidence")
    if not isinstance(evidence, dict):
        checker.error("evidence", "evidence must be an object")
        evidence = {}
    for key in EVIDENCE_KEYS:
        item = evidence.get(key)
        if not isinstance(item, dict):
            checker.error("evidence", f"missing evidence status: {key}")
            continue
        status = item.get("status")
        if status not in ("pending", "passed", "failed", "not_applicable"):
            checker.error("evidence", f"invalid status: {key}")
        evidence_paths(item.get("records"), f"{key} records",
                       required=level != "draft" and status == "passed",
                       exists=level != "draft")
        if status == "not_applicable" and not nonempty(item.get("reason")):
            checker.error("evidence", f"{key} not_applicable requires a reason")
        if level == "release":
            if key in EVIDENCE_KEYS[:7] and status != "passed":
                checker.error("acceptance", f"computational acceptance has not passed: {key}")
            if key in EVIDENCE_KEYS[7:] and status != "passed":
                checker.warning("pending_acceptance", f"{key}: {status}; no completed acceptance is claimed")

    private_by_path = {PurePosixPath(p["path"]).as_posix(): p for p in private if nonempty(p.get("path"))}
    scorer_paths = {path for path, p in private_by_path.items() if p.get("role") in ("scorer", "scorer_dependency")}

    def check_scorer_lock(value, label, *, required=False):
        if not isinstance(value, dict):
            checker.error("scorer_hash", f"{label}.scorer_sha256 must be an object")
            return
        normalized_paths = set()
        for path, digest in value.items():
            normalized = path_syntax(path, f"{label} scorer_sha256")
            if normalized:
                if normalized in normalized_paths:
                    checker.error("scorer_hash", f"duplicate normalized scorer lock: {label}: {normalized}")
                normalized_paths.add(normalized)
                referenced_artifacts.add(normalized)
            if not isinstance(digest, str) or not HASH.fullmatch(digest):
                checker.error("scorer_hash", f"invalid scorer hash in {label}: {path}")
            elif level != "draft" and normalized:
                actual = checker.file(path)
                if actual and sha256_file(actual) != digest:
                    checker.error("scorer_hash", f"stale scorer version in {label}: {path}")
        if required and scorer_paths - normalized_paths:
            checker.error("scorer_hash", f"{label} does not lock all scorer files: {sorted(scorer_paths - normalized_paths)}")

    for run_id, run in runs.items():
        if run.get("kind") not in ("reference", "replay", "solver") or run.get("split") not in SPLITS:
            checker.error("run", f"invalid kind/split: {run_id}")
        if run.get("exit_code") is not None and type(run.get("exit_code")) is not int:
            checker.error("run", f"exit_code must be integer or null: {run_id}")
        successful = type(run.get("exit_code")) is int and run["exit_code"] == 0
        entrypoint = run.get("entrypoint")
        entrypoint_path = path_syntax(entrypoint, f"run {run_id} entrypoint") if entrypoint is not None else None
        if entrypoint_path:
            referenced_artifacts.add(entrypoint_path)
        if level != "draft" and successful:
            role = "solver_code" if run.get("kind") == "solver" else "reference"
            if not entrypoint_path or private_by_path.get(entrypoint_path, {}).get("role") != role:
                checker.error("run_entrypoint", f"successful run {run_id} requires a private entrypoint with role={role}")
            code_lock = run.get("code_sha256")
            if not isinstance(code_lock, dict) or entrypoint not in code_lock:
                checker.error("run_entrypoint", f"run {run_id} must lock its entrypoint in code_sha256")
        check_scorer_lock(run.get("scorer_sha256", {}), f"run {run_id}",
                          required=level == "release" and successful)
        if run.get("kind") == "replay" and (run.get("replay_of") is not None or (level != "draft" and successful)):
            replay_of = run.get("replay_of")
            original = runs.get(replay_of) if isinstance(replay_of, str) else None
            if (not original or original.get("kind") != "reference"
                    or original.get("split") != run.get("split")):
                checker.error("replay_binding", f"replay {run_id} must name a reference run from the same split")
            else:
                for field in ("entrypoint", "input_sha256", "code_sha256"):
                    if run.get(field) != original.get(field):
                        checker.error("replay_binding", f"replay {run_id} changed {field} from reference {replay_of}")
                if successful and not (type(original.get("exit_code")) is int and original["exit_code"] == 0):
                    checker.error("replay_binding", f"successful replay {run_id} requires a successful reference {replay_of}")
        evidence_paths(run.get("evidence"), f"run {run_id} evidence",
                       required=level == "release", exists=level != "draft")
        outputs = strings(run.get("output_paths"), f"run {run_id} output_paths")
        required = strings(run.get("required_output_paths"), f"run {run_id} required_output_paths")
        for path in outputs + required:
            path_syntax(path, f"run {run_id} output")
        # A declared filename is not evidence that the process produced a file.
        # Keep archived outputs separate from the run-relative submission paths.
        output_root = run.get("output_root")
        output_locks = run.get("output_sha256", {})
        needs_outputs = level != "draft" and successful
        output_directory = None
        normalized_root = None
        if output_root is not None or needs_outputs:
            normalized_root = path_syntax(output_root, f"run {run_id} output_root")
            if normalized_root:
                if not normalized_root.startswith(("private/", "evidence/")):
                    checker.error("run_outputs", f"run {run_id} output_root must be in private/ or evidence/")
                output_directory = safe_path(checker.root, output_root, must_exist=False)
                if level != "draft" and not output_directory.is_dir():
                    checker.error("run_outputs", f"run {run_id} output_root is not an existing directory: {output_root}")
        if not isinstance(output_locks, dict):
            checker.error("output_hash", f"run {run_id}.output_sha256 must be an object")
            output_locks = {}
        if needs_outputs and not output_locks:
            checker.error("output_hash", f"successful run {run_id} requires nonempty output_sha256")
        normalized_output_locks = set()
        for path, digest in output_locks.items():
            normalized = path_syntax(path, f"run {run_id} output_sha256")
            if normalized:
                if normalized in normalized_output_locks:
                    checker.error("output_hash", f"duplicate normalized output lock: {run_id}: {normalized}")
                normalized_output_locks.add(normalized)
            if normalized and normalized_root:
                artifact = f"{normalized_root}/{normalized}"
                referenced_artifacts.add(artifact)
                # Resolve again relative to the output root: reject symlinks or
                # escaped paths even when the manifest's hash has been updated.
                try:
                    actual = safe_path(output_directory, path, must_exist=level != "draft")
                except (ContractError, OSError) as exc:
                    checker.error("run_outputs", f"run {run_id}: {exc}")
                    actual = None
            else:
                actual = None
            if not isinstance(digest, str) or not HASH.fullmatch(digest):
                checker.error("output_hash", f"invalid output hash in run {run_id}: {path}")
            elif level != "draft" and actual and sha256_file(actual) != digest:
                checker.error("output_hash", f"stale output in run {run_id}: {path}")
        if needs_outputs:
            normalized_outputs = {PurePosixPath(path).as_posix() for path in outputs}
            missing_hashes = normalized_outputs - normalized_output_locks
            if missing_hashes:
                checker.error("output_hash", f"run {run_id} does not hash every output: {sorted(missing_hashes)}")
        if level != "draft" and not set(required).issubset(outputs):
            checker.error("run_outputs", f"required outputs missing in run {run_id}: {sorted(set(required) - set(outputs))}")
        if level != "draft" and run.get("exit_code") == 0 and run.get("kind") in ("reference", "replay"):
            for item in deliverables.values():
                if not item.get("required") or not nonempty(item.get("path")):
                    continue
                path = PurePosixPath(item["path"]).as_posix()
                if item.get("format") == "directory":
                    present = any(p.startswith(path.rstrip("/") + "/") and not p.endswith("/") for p in outputs)
                else:
                    present = path in outputs
                if not present:
                    checker.error("run_outputs", f"run {run_id} lacks required deliverable contents: {path}")
        for name in ("input_sha256", "code_sha256"):
            locks = run.get(name)
            if not isinstance(locks, dict):
                checker.error("run_hash", f"run {run_id}.{name} must be an object")
                continue
            if level == "release" and not locks:
                checker.error("run_hash", f"run {run_id}.{name} must not be empty")
            for path, digest in locks.items():
                valid = path_syntax(path, f"run {run_id} {name}")
                if valid:
                    referenced_artifacts.add(valid)
                if not isinstance(digest, str) or not HASH.fullmatch(digest):
                    checker.error("run_hash", f"invalid hash in run {run_id}: {path}")
                elif level != "draft" and valid:
                    actual = checker.file(path)
                    if actual and sha256_file(actual) != digest:
                        checker.error("run_hash", f"stale run {run_id} hash: {path}")
            if level != "draft" and name == "input_sha256" and locks:
                expected = {p.get("path") for p in public if p.get("role") in ("input", "reference")
                            and p.get("split") in (run.get("split"), "both")}
                if expected - set(locks):
                    checker.error("run_hash", f"run {run_id} does not lock every input: {sorted(expected - set(locks))}")
                other = {p.get("path") for p in public if p.get("split") in SPLITS and p.get("split") != run.get("split")}
                if other & set(locks):
                    checker.error("split", f"run {run_id} includes another split's inputs")
    control_types = set()
    critical_covered = set()
    for key, control in controls.items():
        kind = control.get("type")
        if kind not in ("empty", "targeted_error", "equivalent", "stale_copy"):
            checker.error("control", f"invalid control type: {key}")
        else:
            control_types.add(kind)
        targets = refs(control.get("critical_requirement_ids"), critical, f"control {key} critical_requirement_ids")
        if not nonempty(control.get("expected")):
            checker.error("control", f"control {key} requires expected result")
        for field in ("passed", "detected", "rejected"):
            if control.get(field) is not None and type(control.get(field)) is not bool:
                checker.error("control", f"control {key}.{field} must be boolean or null")
        evidence_paths(control.get("evidence"), f"control {key} evidence",
                       required=level == "release", exists=level != "draft")
        check_scorer_lock(control.get("scorer_sha256", {}), f"control {key}", required=level == "release")
        if level == "release":
            if control.get("passed") is not True or not nonempty(control.get("observed")):
                checker.error("control", f"control did not demonstrably pass: {key}")
            if kind == "equivalent" and control.get("rejected") is not False:
                checker.error("control", f"equivalent answer must be accepted: {key}")
            if kind in ("empty", "stale_copy") and control.get("rejected") is not True:
                checker.error("control", f"invalid submission must be rejected: {key}")
            if kind == "targeted_error" and targets:
                if control.get("detected") is not True or control.get("rejected") is not True:
                    checker.error("critical_control", f"critical wrong answer must be detected AND rejected: {key}")
                elif control.get("passed") is True:
                    critical_covered.update(targets)
    if level == "release":
        # Required authoring records must survive unpacking too. Root metadata is
        # always included by the packager and need not be listed twice.
        metadata = {"config.json", "task.json", "domain-profile.json"}
        missing_artifacts = (referenced_artifacts | set(DRAFT_FILES)) - set(declared_files) - metadata
        if missing_artifacts:
            checker.error("release_closure", f"referenced evidence/code missing from release allowlists: {sorted(missing_artifacts)}")
        missing = {"empty", "targeted_error", "equivalent", "stale_copy"} - control_types
        if missing:
            checker.error("controls", f"missing control types: {sorted(missing)}")
        if set(critical) - critical_covered:
            checker.error("critical_control", f"critical requirements lack rejecting controls: {sorted(set(critical) - critical_covered)}")
        for split in SPLITS:
            for kind in ("reference", "replay"):
                if not any(r.get("split") == split and r.get("kind") == kind and type(r.get("exit_code")) is int
                           and r.get("exit_code") == 0 for r in runs.values()):
                    checker.error("runs", f"missing successful {split} {kind} run")
        roles = {p.get("role") for p in private if isinstance(p.get("role"), str)}
        if not {"scorer", "reference"}.issubset(roles):
            checker.error("private", "private_files requires scorer and reference entrypoints")
        public_paths = {p.get("path") for p in public if isinstance(p.get("path"), str)}
        public_root = checker.root / "public"
        if public_root.is_dir():
            for path in public_root.rglob("*"):
                rel = path.relative_to(checker.root).as_posix()
                if path.is_symlink():
                    checker.error("path", f"symbolic link in public tree: {rel}")
                elif path.is_file() and rel not in public_paths:
                    checker.error("unlisted_public", f"unlisted public file: {rel}")
        public_hashes = {p.get("sha256") for p in public if isinstance(p.get("sha256"), str)}
        for entry in private:
            digest = entry.get("sha256")
            if isinstance(digest, str) and digest in public_hashes and id(entry) not in verified_input_copies:
                checker.error("content_overlap", "private file matches public content without a verified public_input_copy declaration",
                              str(entry.get("path")))
    checker.checks.extend(["schema_and_references", "split_identity_conflicts", "required_capability_coverage",
                           "deliverable_rubric_mapping"])
    if level != "draft":
        checker.checks.extend(["file_hashes", "recorded_run_bindings", "required_outputs_inclusion",
                               "scorer_version_bindings", "entrypoint_and_replay_bindings",
                               "archived_output_hashes"])
    if level == "release":
        checker.checks.extend(["computational_acceptance_records", "reference_and_replay_records",
                               "critical_control_rejection", "release_visibility"])
    return checker.result()


def check_project(project: Path | str, level: str = "draft") -> dict:
    try:
        return _check_project(project, level)
    except (TypeError, KeyError, AttributeError, ValueError, OSError) as exc:
        checker = Checker(Path(project), level)
        checker.error("malformed_project", f"invalid project value or unreadable artifact: {exc}")
        return checker.result()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--level", choices=("draft", "build", "release"), default="draft")
    parser.add_argument("--json", dest="json_output", type=Path)
    args = parser.parse_args(argv)
    try:
        report = check_project(args.project, args.level)
        rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.json_output:
            args.json_output.write_text(rendered, encoding="utf-8")
        print(rendered, end="")
        return 0 if report["ok"] else 1
    except (OSError, ContractError) as exc:
        print(f"check failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
