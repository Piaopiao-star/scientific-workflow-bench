#!/usr/bin/env python3
"""Build local agent and maintainer archives from an explicit file allowlist."""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import tarfile
import tempfile
from pathlib import Path

from check_project import ContractError, EVIDENCE_KEYS, check_project, read_json, safe_path, sha256_file


def _archive(root: Path, destination: Path, members: list[str], expected: dict[str, str]) -> None:
    with destination.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.PAX_FORMAT) as archive:
                for relative in sorted(members):
                    source = safe_path(root, relative)
                    if sha256_file(source) != expected[relative]:
                        raise ContractError(f"file changed after release validation: {relative}")
                    info = tarfile.TarInfo(relative)
                    info.size = source.stat().st_size
                    info.mode = 0o755 if source.stat().st_mode & 0o111 else 0o644
                    info.mtime = info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    with source.open("rb") as content:
                        archive.addfile(info, content)


def package_release(project: Path | str, output: Path | str) -> dict:
    root = Path(project).resolve()
    output = Path(output).resolve()
    if output == root or root in output.parents:
        raise ContractError("archive output must be outside the project directory")
    report = check_project(root, "release")
    if not report["ok"]:
        errors = "; ".join(item["message"] for item in report["errors"])
        raise ContractError("release checks failed: " + errors)
    task = read_json(safe_path(root, "task.json"))
    public = [entry["path"] for entry in task["public_files"]]
    private = [entry["path"] for entry in task["private_files"]]
    metadata = ["config.json", "task.json", "domain-profile.json"]
    members = public + private + metadata
    # Canonical names must be unique even if spelled differently in a manifest.
    canonical = [safe_path(root, p).relative_to(root).as_posix() for p in members]
    if len(canonical) != len(set(canonical)):
        raise ContractError("duplicate archive member")
    expected = {entry["path"]: entry["sha256"] for entry in task["public_files"] + task["private_files"]}
    expected.update({p: sha256_file(safe_path(root, p)) for p in metadata})
    output.mkdir(parents=True, exist_ok=True)
    destinations = ("agent.tar.gz", "maintainer.tar.gz", "release-manifest.json")
    if any((output / name).exists() or (output / name).is_symlink() for name in destinations):
        raise ContractError("release output files already exist; choose a fresh output directory")
    manifest = {"schema_version": 1, "task_id": task["task_id"], "version": task["version"],
                "verification_scope": report["verification_scope"],
                "warnings": report["warnings"],
                "incomplete_acceptance": {key: task["evidence"][key] for key in EVIDENCE_KEYS
                                          if task["evidence"][key]["status"] != "passed"},
                "archives": {}}
    # Stage all outputs in a sibling directory before exposing finished archives.
    with tempfile.TemporaryDirectory(prefix=".release-", dir=output) as staging:
        temp = Path(staging)
        for name, selected in (("agent.tar.gz", public), ("maintainer.tar.gz", members)):
            _archive(root, temp / name, selected, expected)
            manifest["archives"][name] = {
                "sha256": sha256_file(temp / name),
                "files": [{"path": p, "sha256": expected[p]} for p in sorted(selected)]}
        (temp / "release-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for name in destinations:
            # Never replace an existing file, including files created concurrently.
            os.link(temp / name, output / name)
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        manifest = package_release(args.project, args.output)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ContractError) as exc:
        print(f"packaging failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
