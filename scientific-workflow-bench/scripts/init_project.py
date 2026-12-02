#!/usr/bin/env python3
"""Create a new, explicitly unverified scientific benchmark project."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from check_project import ContractError, read_json, safe_path, sha256_file, nonempty

# These are optional authoring examples, never an enumeration of scientific fields.
EXAMPLES = ("genomics", "proteomics", "single-cell", "materials-tensile")
PROFILES = ("generic", *EXAMPLES)  # Retained for callers of the original interface.


def init_project(
    destination: Path | str,
    profile: str | None = None,
    field: str = "",
    task_id: str = "",
    *,
    example: str | None = None,
    task_kind: str = "long_workflow",
    parent_task: Path | str | None = None,
) -> Path:
    """Copy an unresearched framework; preserve the legacy four-argument API.

    A field is free text and never selects an example automatically. New callers
    can use ``init_project(path, field=..., task_id=...)``. The optional examples
    require fresh literature/data research before their contents apply to a task.
    """
    destination = Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ContractError(f"destination already exists; refusing to overwrite: {destination}")
    if profile is not None and example is not None:
        raise ContractError("profile and example are mutually exclusive")
    if profile is not None and profile not in PROFILES:
        raise ContractError(f"unknown profile: {profile}")
    if example is not None and example not in EXAMPLES:
        raise ContractError(f"unknown example: {example}")
    if not field.strip() or not task_id.strip():
        raise ContractError("field and task-id must be nonempty")
    if task_kind not in ("long_workflow", "short_workflow"):
        raise ContractError("task-kind must be long_workflow or short_workflow")
    parent_workflow = None
    if task_kind == "short_workflow":
        if parent_task is None:
            raise ContractError("short_workflow requires --parent-task pointing to the designed long task.json")
        parent_path = Path(parent_task)
        if parent_path.is_symlink():
            raise ContractError("parent task.json must not be a symbolic link")
        parent = read_json(parent_path)
        if parent.get("task_kind") != "long_workflow" or not all(nonempty(parent.get(k)) for k in ("task_id", "version")):
            raise ContractError("parent task must explicitly identify a long_workflow with id and version")
        if parent["task_id"] == task_id.strip():
            raise ContractError("short task and parent task must have different ids")
        parent_workflow = {"task_id": parent["task_id"], "version": parent["version"],
                           "task_json_sha256": sha256_file(parent_path)}
    elif parent_task is not None:
        raise ContractError("long_workflow cannot have --parent-task")
    assets = Path(__file__).resolve().parents[1] / "assets"
    templates = assets / "templates"
    selected = example if example is not None else profile if profile is not None else "generic"
    selected_profile = safe_path(assets, f"profiles/{selected}.json")
    profile_data = read_json(selected_profile)
    profile_data["scientific_field"] = field.strip()
    profile_data["status"] = "unresearched"
    profile_data["origin"] = {
        "kind": "generic_framework" if selected == "generic" else "optional_example",
        "example": None if selected == "generic" else selected,
        "selection": "explicit_example" if example is not None else "legacy_profile" if profile is not None else "default",
    }
    profile_data["definition_basis"] = {
        "scientific_question": None,
        "literature_status": "pending",
        "data_status": "pending",
        "source_records": [],
        "evidence_checked_at": None,
    }
    # Read all sources before creating anything; scaffolding never copies symlinks.
    template_files = []
    for source in sorted(templates.rglob("*")):
        relative = source.relative_to(templates).as_posix()
        if source.is_symlink():
            raise ContractError(f"symbolic link in templates: {relative}")
        if source.is_file():
            template_files.append((safe_path(templates, relative), relative))
    task = read_json(safe_path(templates, "task.json"))
    read_json(safe_path(templates, "config.json"))
    task.update(task_id=task_id.strip(), scientific_field=field.strip(), stage="draft",
                task_kind=task_kind, parent_workflow=parent_workflow)
    destination.mkdir(parents=True)
    for source, relative in template_files:
        target = safe_path(destination, relative, must_exist=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    for directory in ("public/input/train", "public/input/validation", "private", "evidence"):
        (destination / directory).mkdir(parents=True, exist_ok=True)
    (destination / "task.json").write_text(json.dumps(task, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (destination / "domain-profile.json").write_text(json.dumps(profile_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destination.resolve()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--example", choices=EXAMPLES,
                           help="optional authoring example to re-research for this task; not supported-domain choices")
    selection.add_argument("--profile", choices=PROFILES,
                           help="legacy compatibility alias; prefer the default framework or --example")
    parser.add_argument("--field", required=True, help="any scientific field or question, as free text")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--task-kind", choices=("long_workflow", "short_workflow"), default="long_workflow")
    parser.add_argument("--parent-task", type=Path, help="designed long task.json; required for a derived short workflow")
    args = parser.parse_args(argv)
    try:
        result = init_project(args.destination, args.profile, args.field, args.task_id, example=args.example,
                              task_kind=args.task_kind, parent_task=args.parent_task)
        print(f"Created {result}\nUnresearched framework only; research papers and data to define this task's domain.\n"
              "Sources, scientific claims, runs and acceptance remain unverified.")
        return 0
    except (OSError, ContractError) as exc:
        print(f"initialization failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
