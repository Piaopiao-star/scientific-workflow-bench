"""Observable integrity, isolation and release-contract tests."""

from __future__ import annotations

import json
import copy
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from check_project import ContractError, DRAFT_FILES, EVIDENCE_KEYS, check_project, safe_path, sha256_file
from init_project import init_project
from package_release import package_release


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "project"
        init_project(self.root, "generic", "experimental physics", "WF01")

    def read_task(self):
        return json.loads((self.root / "task.json").read_text())

    def save_task(self, task):
        write_json(self.root / "task.json", task)

    def ready_fixture(self):
        """A tiny recorded-evidence fixture, not a scientific benchmark validation."""
        for path in DRAFT_FILES:
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"Fixture authoring record: {path}\n")
        (self.root / "public/instruction.md").write_text(
            "Infer measured quantity using either valid analytical method. Supply ten result files "
            "and the runnable source in code/. All input observations must be processed.\n")
        task = self.read_task()
        task["sources"] = []
        task["public_files"] = [{"path": "public/instruction.md", "role": "instruction", "split": "both", "source_id": None}]
        for split in ("train", "validation"):
            input_path = f"public/input/{split}/observations.txt"
            (self.root / input_path).write_text(f"{split}: independently observed values\n")
            receipt = f"evidence/source-{split}.txt"
            (self.root / receipt).write_text(f"Synthetic test identity receipt for {split}\n")
            source = {"id": split, "uri": f"https://example.org/study-{split}",
                      "study_id": f"study-{split}", "lineage_group": f"lineage-{split}",
                      "entity_ids": [f"specimen-{split}"], "split": split, "kind": "real",
                      "identity_verified": True, "evidence": [receipt]}
            task["sources"].append(source)
            task["public_files"].append({"path": input_path, "role": "input", "split": split, "source_id": split})
            task["instances"][split] = {"source_ids": [split], "operation_ids": ["infer"],
                                        "input_layer": "raw observations", "scope": "all observations"}
        task["operations"] = [{"id": "infer", "capability": "infer target quantity", "input_type": "measurements",
                                "required": True, "allowed_methods": ["method-a", "method-b"]}]
        task["deliverables"] = [{"id": f"d{i}", "path": f"results/result-{i}.txt", "format": "text",
                                 "required": True, "fields": [], "semantics": "estimated target quantity",
                                 "tolerance": {"absolute": 0.01}, "equivalence": "Either validated analytical method"}
                                for i in range(10)]
        task["deliverables"].append({"id": "source", "path": "code", "format": "directory", "required": True,
                                     "fields": [], "semantics": "runnable submitted source", "tolerance": None,
                                     "equivalence": "Any documented implementation that reproduces outputs"})
        task["rubric"] = [{"id": "r1", "requirement": "recover target with reproducible evidence",
                            "deliverable_ids": [d["id"] for d in task["deliverables"]], "max_points": 37.5,
                            "evidence_basis": "independent measurements", "acceptance": "within declared tolerance",
                            "equivalent_answers": ["method-a", "method-b"]}]
        task["critical_requirements"] = [{"id": "full", "description": "process every observation",
                                           "verification": "input coverage check", "rubric_ids": ["r1"]}]
        (self.root / "private/reference.py").write_text("# Reference fixture, never executed by checker\n")
        (self.root / "private/scorer.py").write_text("# Scoring fixture, never executed by checker\n")
        (self.root / "evidence/run.txt").write_text("Synthetic fixture receipt: distinct fresh runs recorded\n")
        outputs = [f"results/result-{i}.txt" for i in range(10)] + ["code/solution.py"]
        task["runs"] = []
        for split in ("train", "validation"):
            path = f"public/input/{split}/observations.txt"
            for kind in ("reference", "replay"):
                output_root = f"evidence/outputs/{split}-{kind}"
                output_hashes = {}
                for output in outputs:
                    artifact = self.root / output_root / output
                    artifact.parent.mkdir(parents=True, exist_ok=True)
                    artifact.write_text(f"Synthetic fixture output {split} {kind}: {output}\n")
                    output_hashes[output] = sha256_file(artifact)
                task["runs"].append({"id": f"{split}-{kind}", "kind": kind, "split": split, "exit_code": 0,
                                     "entrypoint": "private/reference.py",
                                     "replay_of": f"{split}-reference" if kind == "replay" else None,
                                     "evidence": ["evidence/run.txt"], "input_sha256": {path: sha256_file(self.root / path)},
                                     "code_sha256": {"private/reference.py": sha256_file(self.root / "private/reference.py")},
                                     "scorer_sha256": {"private/scorer.py": sha256_file(self.root / "private/scorer.py")},
                                     "output_root": output_root, "output_sha256": output_hashes,
                                     "output_paths": outputs.copy(), "required_output_paths": outputs.copy()})
        task["controls"] = []
        for kind in ("empty", "targeted_error", "equivalent", "stale_copy"):
            task["controls"].append({"id": kind, "type": kind,
                                     "critical_requirement_ids": ["full"] if kind == "targeted_error" else [],
                                     "expected": "accepted" if kind == "equivalent" else "rejected",
                                     "observed": "alternate method accepted" if kind == "equivalent" else "rejected as expected",
                                     "passed": True, "detected": True, "rejected": kind != "equivalent",
                                     "scorer_sha256": {"private/scorer.py": sha256_file(self.root / "private/scorer.py")},
                                     "evidence": ["evidence/run.txt"]})
        for key in EVIDENCE_KEYS[:7]:
            task["evidence"][key] = {"status": "passed", "records": ["evidence/run.txt"], "reason": None}
        task["private_files"] = []
        for directory in ("private", "authoring", "evidence"):
            for file_path in (self.root / directory).rglob("*"):
                if file_path.is_file():
                    role = {"reference.py": "reference", "scorer.py": "scorer"}.get(file_path.name, "record")
                    task["private_files"].append({"path": file_path.relative_to(self.root).as_posix(), "role": role})
        for item in task["public_files"] + task["private_files"]:
            item["sha256"] = sha256_file(self.root / item["path"])
        self.save_task(task)
        return task

    def assertFailure(self, level="release", code=None):
        report = check_project(self.root, level)
        self.assertFalse(report["ok"], report)
        if code:
            self.assertIn(code, {error["code"] for error in report["errors"]}, report)
        return report

    def test_empty_scaffold_is_not_ready_and_does_not_invent_acceptance(self):
        for level in ("draft", "build", "release"):
            self.assertFailure(level)
        self.assertTrue(all(x["status"] == "pending" for x in self.read_task()["evidence"].values()))

    def test_initializer_refuses_existing_destination(self):
        sentinel = self.root / "sentinel.txt"
        sentinel.write_text("preserve")
        with self.assertRaises(ContractError):
            init_project(self.root, "generic", "biology", "replacement")
        self.assertEqual(sentinel.read_text(), "preserve")

    def test_generic_initializer_preserves_requested_scientific_field(self):
        profile = json.loads((self.root / "domain-profile.json").read_text())
        self.assertEqual(profile["scientific_field"], "experimental physics")

    def test_zero_download_and_model_budget_are_valid(self):
        self.ready_fixture()
        config = json.loads((self.root / "config.json").read_text())
        config["budget"].update(download_gb=0, model_calls=0)
        write_json(self.root / "config.json", config)
        self.assertTrue(check_project(self.root, "draft")["ok"])

    def test_cross_split_same_study_is_rejected(self):
        task = self.ready_fixture()
        task["sources"][1]["study_id"] = task["sources"][0]["study_id"]
        self.save_task(task)
        self.assertFailure("draft", "source_overlap")

    def test_different_methods_equivalent_answers_are_accepted(self):
        task = self.ready_fixture()
        alternative_path = "private/alternative-reference.py"
        (self.root / alternative_path).write_text("# Independent alternative analytical implementation\n")
        alternative_hash = sha256_file(self.root / alternative_path)
        task["private_files"].append({"path": alternative_path, "role": "reference", "sha256": alternative_hash})
        alternative = copy.deepcopy(task["runs"][:2])
        for run in alternative:
            run.update(id="alternative-" + run["id"], entrypoint=alternative_path,
                       code_sha256={alternative_path: alternative_hash}, method="method-b")
            if run["kind"] == "replay":
                run["replay_of"] = "alternative-train-reference"
        task["runs"].extend(alternative)
        self.save_task(task)
        report = check_project(self.root, "release")
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["warnings"]), 3)
        self.assertEqual(self.read_task()["evidence"]["scientific_review"]["status"], "pending")

    def test_case_source_cannot_escape_split_by_becoming_reference(self):
        for split in ("both", "validation"):
            task = self.ready_fixture()
            derived = copy.deepcopy(task["public_files"][1])
            derived.update(path="public/reference-derived.txt", role="reference", split=split)
            (self.root / derived["path"]).write_text("case-derived values shared under a misleading role\n")
            derived["sha256"] = sha256_file(self.root / derived["path"])
            task["public_files"].append(derived)
            self.save_task(task)
            with self.subTest(split=split):
                self.assertFailure("draft", "split")

    def test_case_derived_reference_requires_source_in_instance(self):
        task = self.ready_fixture()
        task["sources"].append(dict(task["sources"][0], id="extra-train", entity_ids=["extra-specimen"]))
        task["public_files"].append({"path": "public/extra-reference.txt", "role": "reference", "split": "train",
                                     "source_id": "extra-train", "sha256": None})
        self.save_task(task)
        self.assertFailure("draft", "split")

    def test_reference_file_requires_known_source(self):
        for source_id in (None, "missing"):
            task = self.ready_fixture()
            task["public_files"].append({"path": "public/extra-reference.txt", "role": "reference", "split": "both",
                                         "source_id": source_id, "sha256": None})
            self.save_task(task)
            with self.subTest(source_id=source_id):
                self.assertFailure("draft", "reference")

    def test_instruction_must_be_available_to_both_splits(self):
        task = self.ready_fixture()
        task["public_files"][0]["split"] = "train"
        self.save_task(task)
        self.assertFailure("draft", "instruction")

    def test_supplementary_attribution_instruction_is_accepted(self):
        task = self.ready_fixture()
        path = "public/ATTRIBUTION.md"
        (self.root / path).write_text("Fixture dataset attribution and redistribution conditions.\n")
        task["public_files"].append({"path": path, "role": "instruction", "split": "both",
                                     "source_id": None, "sha256": sha256_file(self.root / path)})
        self.save_task(task)
        report = check_project(self.root, "release")
        self.assertTrue(report["ok"], report)

    def test_primary_instruction_cannot_be_omitted_from_manifest(self):
        task = self.ready_fixture()
        task["public_files"] = [p for p in task["public_files"] if p["path"] != "public/instruction.md"]
        self.save_task(task)
        self.assertFailure("draft", "instruction")

    def test_primary_instruction_cannot_have_another_role(self):
        task = self.ready_fixture()
        task["public_files"][0]["role"] = "reference"
        self.save_task(task)
        self.assertFailure("draft", "instruction")

    def test_supplementary_instruction_cannot_share_case_source_between_splits(self):
        task = self.ready_fixture()
        path = "public/case-notes.md"
        (self.root / path).write_text("Case-derived notes must retain their source split.\n")
        task["public_files"].append({"path": path, "role": "instruction", "split": "both",
                                     "source_id": "train", "sha256": sha256_file(self.root / path)})
        self.save_task(task)
        self.assertFailure("draft", "split")

    def test_updated_scorer_invalidates_old_control_and_run_locks(self):
        task = self.ready_fixture()
        (self.root / "private/scorer.py").write_text("# Changed acceptance rules\n")
        scorer_hash = sha256_file(self.root / "private/scorer.py")
        for item in task["private_files"]:
            if item["path"] == "private/scorer.py":
                item["sha256"] = scorer_hash
        self.save_task(task)
        for level in ("build", "release"):
            report = self.assertFailure(level, "scorer_hash")
            messages = [e["message"] for e in report["errors"] if e["code"] == "scorer_hash"]
            self.assertTrue(any("control" in message for message in messages), messages)
            self.assertTrue(any("run" in message for message in messages), messages)

    def test_release_requires_scorer_dependency_locks(self):
        task = self.ready_fixture()
        path = "private/scoring-thresholds.json"
        (self.root / path).write_text('{"threshold": 0.01}\n')
        task["private_files"].append({"path": path, "role": "scorer_dependency", "sha256": sha256_file(self.root / path)})
        self.save_task(task)
        self.assertTrue(check_project(self.root, "build")["ok"])
        self.assertFailure("release", "scorer_hash")
        for item in task["runs"] + task["controls"]:
            item["scorer_sha256"][path] = sha256_file(self.root / path)
        self.save_task(task)
        self.assertTrue(check_project(self.root, "release")["ok"])

    def test_log_hash_cannot_masquerade_as_executable_source(self):
        task = self.ready_fixture()
        run = task["runs"][0]
        run["entrypoint"] = "evidence/run.txt"
        run["code_sha256"] = {"evidence/run.txt": sha256_file(self.root / "evidence/run.txt")}
        self.save_task(task)
        self.assertFailure("build", "run_entrypoint")

    def test_entrypoint_must_be_present_in_code_lock(self):
        task = self.ready_fixture()
        task["runs"][0]["code_sha256"] = {"evidence/run.txt": sha256_file(self.root / "evidence/run.txt")}
        self.save_task(task)
        self.assertFailure("build", "run_entrypoint")

    def test_solver_entrypoint_requires_solver_code_role(self):
        task = self.ready_fixture()
        solver = copy.deepcopy(task["runs"][0])
        solver.update(id="solver-1", kind="solver")
        task["runs"].append(solver)
        self.save_task(task)
        self.assertFailure("build", "run_entrypoint")
        path = "private/solver.py"
        (self.root / path).write_text("# Recorded submitted solver source\n")
        digest = sha256_file(self.root / path)
        task["private_files"].append({"path": path, "role": "solver_code", "sha256": digest})
        solver.update(entrypoint=path, code_sha256={path: digest})
        self.save_task(task)
        self.assertTrue(check_project(self.root, "release")["ok"])

    def test_replay_cannot_switch_code_from_its_reference(self):
        task = self.ready_fixture()
        path = "private/switched-reference.py"
        (self.root / path).write_text("# Different runnable implementation\n")
        digest = sha256_file(self.root / path)
        task["private_files"].append({"path": path, "role": "reference", "sha256": digest})
        replay = next(run for run in task["runs"] if run["kind"] == "replay")
        replay.update(entrypoint=path, code_sha256={path: digest})
        self.save_task(task)
        self.assertFailure("build", "replay_binding")

    def test_replay_cannot_point_to_other_split_or_omit_reference(self):
        for replay_of in (None, "validation-reference"):
            task = self.ready_fixture()
            task["runs"][1]["replay_of"] = replay_of
            self.save_task(task)
            with self.subTest(replay_of=replay_of):
                self.assertFailure("build", "replay_binding")

    def test_build_can_precede_actual_runs_but_release_cannot(self):
        task = self.ready_fixture()
        task["runs"] = []
        task["controls"] = []
        for item in task["evidence"].values():
            item.update(status="pending", records=[])
        self.save_task(task)
        self.assertTrue(check_project(self.root, "build")["ok"])
        self.assertFailure("release", "runs")

    def test_hash_tampering_invalidates_artifact_and_recorded_run(self):
        self.ready_fixture()
        (self.root / "public/input/train/observations.txt").write_text("changed input")
        self.assertFailure("build", "hash")

    def test_path_traversal_in_manifest_rejected(self):
        task = self.ready_fixture()
        task["private_files"][0]["path"] = "private/../../outside.txt"
        self.save_task(task)
        self.assertFailure("build", "path")

    def test_symlink_input_rejected(self):
        self.ready_fixture()
        input_file = self.root / "public/input/train/observations.txt"
        external = self.base / "external.txt"
        external.write_bytes(input_file.read_bytes())
        input_file.unlink()
        input_file.symlink_to(external)
        self.assertFailure("build", "path")

    def test_eleven_required_outputs_allow_extra_intermediates(self):
        task = self.ready_fixture()
        self.assertEqual(len(task["deliverables"]), 11)
        for run in task["runs"]:
            output = "intermediate/debug-matrix.txt"
            artifact = self.root / run["output_root"] / output
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_text(f"Additional legitimate intermediate for {run['id']}\n")
            digest = sha256_file(artifact)
            run["output_paths"].append(output)
            run["output_sha256"][output] = digest
            task["private_files"].append({"path": artifact.relative_to(self.root).as_posix(),
                                           "role": "record", "sha256": digest})
        self.save_task(task)
        report = check_project(self.root, "release")
        self.assertTrue(report["ok"], report)

    def test_successful_run_requires_output_root_and_hashes(self):
        for field in ("output_root", "output_sha256"):
            task = self.ready_fixture()
            del task["runs"][0][field]
            self.save_task(task)
            with self.subTest(field=field):
                self.assertFailure("build")

    def test_declared_but_nonexistent_output_is_rejected(self):
        task = self.ready_fixture()
        run = task["runs"][0]
        (self.root / run["output_root"] / run["output_paths"][0]).unlink()
        self.save_task(task)
        self.assertFailure("build", "run_outputs")

    def test_output_hash_must_be_valid_and_cover_every_declared_output(self):
        for digest in (None, "not-a-sha256"):
            task = self.ready_fixture()
            run = task["runs"][0]
            path = run["output_paths"][0]
            if digest is None:
                del run["output_sha256"][path]
            else:
                run["output_sha256"][path] = digest
            self.save_task(task)
            with self.subTest(digest=digest):
                self.assertFailure("build", "output_hash")

    def test_updated_manifest_cannot_hide_tampered_old_run_output(self):
        task = self.ready_fixture()
        run = task["runs"][0]
        path = f"{run['output_root']}/{run['output_paths'][0]}"
        (self.root / path).write_text("Changed result after the recorded execution\n")
        for item in task["private_files"]:
            if item["path"] == path:
                item["sha256"] = sha256_file(self.root / path)
        self.save_task(task)
        self.assertFailure("build", "output_hash")

    def test_output_root_and_file_cannot_escape_project(self):
        for field, value in (("output_root", "../outside"), ("output_root", "/private/tmp"),
                             ("output_sha256", {"../outside.txt": "0" * 64})):
            task = self.ready_fixture()
            task["runs"][0][field] = value
            self.save_task(task)
            with self.subTest(field=field, value=value):
                self.assertFailure("build", "path")

    def test_output_symlink_cannot_escape_its_root(self):
        task = self.ready_fixture()
        run = task["runs"][0]
        artifact = self.root / run["output_root"] / run["output_paths"][0]
        outside = self.base / "outside-output.txt"
        outside.write_bytes(artifact.read_bytes())
        artifact.unlink()
        artifact.symlink_to(outside)
        self.save_task(task)
        self.assertFailure("build", "run_outputs")

    def test_run_output_must_be_in_maintainer_release(self):
        task = self.ready_fixture()
        run = task["runs"][0]
        artifact = f"{run['output_root']}/{run['output_paths'][0]}"
        task["private_files"] = [p for p in task["private_files"] if p["path"] != artifact]
        self.save_task(task)
        self.assertTrue(check_project(self.root, "build")["ok"])
        self.assertFailure("release", "release_closure")

    def test_replay_without_source_is_rejected_even_if_required_list_omits_it(self):
        task = self.ready_fixture()
        replay = next(run for run in task["runs"] if run["kind"] == "replay")
        replay["output_paths"].remove("code/solution.py")
        replay["required_output_paths"].remove("code/solution.py")
        self.save_task(task)
        self.assertFailure("release", "run_outputs")

    def test_detected_critical_error_must_really_be_rejected(self):
        task = self.ready_fixture()
        control = next(c for c in task["controls"] if c["type"] == "targeted_error")
        control.update(detected=True, rejected=False, passed=True, observed="score decreased but still passed")
        self.save_task(task)
        self.assertFailure("release", "critical_control")

    def test_release_only_archives_allowlisted_files_and_reports_pending_states(self):
        self.ready_fixture()
        (self.root / "private/not-allowlisted.txt").write_text("must not enter either archive")
        out = self.base / "release"
        manifest = package_release(self.root, out)
        with tarfile.open(out / "agent.tar.gz") as archive:
            names = archive.getnames()
            self.assertTrue(all(name.startswith("public/") for name in names))
            self.assertNotIn("task.json", names)
        with tarfile.open(out / "maintainer.tar.gz") as archive:
            names = archive.getnames()
            self.assertIn("private/scorer.py", names)
            self.assertIn("task.json", names)
            self.assertNotIn("private/not-allowlisted.txt", names)
        self.assertIn("scientific_review", manifest["incomplete_acceptance"])
        again = self.base / "release-again"
        second = package_release(self.root, again)
        self.assertEqual(manifest["archives"], second["archives"])

    def test_package_refuses_failed_project_and_inside_project_output(self):
        with self.assertRaises(ContractError):
            package_release(self.root, self.base / "failed")
        self.assertFalse((self.base / "failed").exists())
        self.ready_fixture()
        with self.assertRaises(ContractError):
            package_release(self.root, self.root / "release")

    def test_unlisted_public_file_prevents_release(self):
        self.ready_fixture()
        (self.root / "public/answer.txt").write_text("accidental answer")
        self.assertFailure("release", "unlisted_public")

    def add_public_input_copy(self, task, path="private/controls/train/observations.txt"):
        origin = "public/input/train/observations.txt"
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((self.root / origin).read_bytes())
        entry = {"path": path, "role": "public_input_copy", "public_origin": origin,
                 "copy_reason": "Reuse the unchanged observations in a private control environment.",
                 "sha256": sha256_file(target)}
        task["private_files"].append(entry)
        return entry

    def test_verified_public_input_copy_survives_release_and_packaging(self):
        task = self.ready_fixture()
        entry = self.add_public_input_copy(task)
        self.save_task(task)
        report = check_project(self.root, "release")
        self.assertTrue(report["ok"], report)
        output = self.base / "release-with-input-copy"
        package_release(self.root, output)
        with tarfile.open(output / "agent.tar.gz") as archive:
            self.assertNotIn(entry["path"], archive.getnames())
        restored = self.base / "restored-with-input-copy"
        restored.mkdir()
        with tarfile.open(output / "maintainer.tar.gz") as archive:
            self.assertIn(entry["path"], archive.getnames())
            for member in archive:
                destination = safe_path(restored, member.name, must_exist=False)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.extractfile(member).read())
        self.assertEqual((restored / entry["path"]).read_bytes(),
                         (restored / entry["public_origin"]).read_bytes())
        restored_report = check_project(restored, "release")
        self.assertTrue(restored_report["ok"], restored_report)

    def test_unmarked_public_input_copy_is_still_rejected(self):
        task = self.ready_fixture()
        entry = self.add_public_input_copy(task)
        entry["role"] = "record"
        del entry["public_origin"]
        del entry["copy_reason"]
        self.save_task(task)
        self.assertFailure("release", "content_overlap")

    def test_copy_metadata_does_not_exempt_other_private_roles(self):
        task = self.ready_fixture()
        entry = self.add_public_input_copy(task)
        for role in ("scorer", "scorer_dependency", "reference", "answer", "record"):
            with self.subTest(role=role):
                entry["role"] = role
                self.save_task(task)
                self.assertFailure("release", "content_overlap")

    def test_public_input_copy_requires_exact_declared_input_origin(self):
        task = self.ready_fixture()
        entry = self.add_public_input_copy(task)
        for origin in (None, "public/missing.txt", "public/instruction.md",
                       "public/input/validation/observations.txt",
                       "./public/input/train/observations.txt", "private/reference.py", "../outside.txt"):
            with self.subTest(origin=origin):
                entry["public_origin"] = origin
                self.save_task(task)
                report = self.assertFailure("release", "public_input_copy")
                self.assertIn("content_overlap", {e["code"] for e in report["errors"]})

    def test_public_input_copy_requires_nonempty_reason(self):
        task = self.ready_fixture()
        entry = self.add_public_input_copy(task)
        for reason in (None, "", "   ", []):
            with self.subTest(reason=reason):
                entry["copy_reason"] = reason
                self.save_task(task)
                self.assertFailure("release", "public_input_copy")

    def test_public_input_copy_rejects_content_changes_and_forged_hashes(self):
        task = self.ready_fixture()
        entry = self.add_public_input_copy(task)
        target = self.root / entry["path"]
        target.write_text("transformed observations are not an unchanged input copy\n")
        # Matching declared hashes cannot exempt mismatching actual files.
        self.save_task(task)
        report = self.assertFailure("release", "public_input_copy")
        self.assertIn("hash", {e["code"] for e in report["errors"]})
        self.assertIn("content_overlap", {e["code"] for e in report["errors"]})
        # Updating only the private declaration does not make it an exact copy.
        entry["sha256"] = sha256_file(target)
        self.save_task(task)
        self.assertFailure("release", "public_input_copy")
        # Two identical but false declarations do not replace actual hash checks.
        origin = next(p for p in task["public_files"] if p["path"] == entry["public_origin"])
        origin["sha256"] = entry["sha256"] = "0" * 64
        self.save_task(task)
        self.assertFailure("release", "public_input_copy")

    def test_verified_copy_does_not_exempt_unmarked_entry_with_same_hash(self):
        task = self.ready_fixture()
        legitimate = self.add_public_input_copy(task)
        hidden = self.add_public_input_copy(task, "private/answers/unmarked.txt")
        hidden["role"] = "answer"
        del hidden["public_origin"]
        del hidden["copy_reason"]
        self.save_task(task)
        report = self.assertFailure("release", "content_overlap")
        overlap_paths = {e["path"] for e in report["errors"] if e["code"] == "content_overlap"}
        self.assertIn(hidden["path"], overlap_paths)
        self.assertNotIn(legitimate["path"], overlap_paths)

    def test_public_input_copy_rejects_origin_with_noninput_public_role(self):
        task = self.ready_fixture()
        entry = self.add_public_input_copy(task)
        origin = next(p for p in task["public_files"] if p["path"] == entry["public_origin"])
        origin["role"] = "reference"
        self.save_task(task)
        self.assertFailure("release", "public_input_copy")

    def test_referenced_evidence_cannot_be_omitted_from_maintainer_package(self):
        task = self.ready_fixture()
        task["private_files"] = [p for p in task["private_files"] if p["path"] != "evidence/run.txt"]
        self.save_task(task)
        self.assertFailure("release", "release_closure")

    def test_required_authoring_records_must_survive_packaging(self):
        task = self.ready_fixture()
        task["private_files"] = [p for p in task["private_files"] if not p["path"].startswith("authoring/")]
        self.save_task(task)
        self.assertFailure("release", "release_closure")

    def test_automatic_metadata_can_be_referenced_as_evidence(self):
        task = self.ready_fixture()
        task["evidence"]["isolation"]["records"].append("config.json")
        self.save_task(task)
        self.assertTrue(check_project(self.root, "release")["ok"])

    def test_unpacked_maintainer_archive_passes_same_release_check(self):
        self.ready_fixture()
        output = self.base / "release"
        package_release(self.root, output)
        restored = self.base / "restored"
        restored.mkdir()
        # Archives here were generated in this test by the allowlist packager.
        with tarfile.open(output / "maintainer.tar.gz") as archive:
            for member in archive:
                destination = safe_path(restored, member.name, must_exist=False)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(archive.extractfile(member).read())
        report = check_project(restored, "release")
        self.assertTrue(report["ok"], report)

    def test_malformed_nested_values_produce_diagnostic(self):
        task = self.ready_fixture()
        task["instances"]["train"]["source_ids"] = None
        self.save_task(task)
        self.assertFailure("draft")


class PathTests(unittest.TestCase):
    def test_path_traversal_and_absolute_paths_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative in ("../secret", "/etc/passwd", "a/../../secret",
                             "C:/secret", "a\\secret", "", "."):
                with self.subTest(path=relative):
                    with self.assertRaises(ContractError):
                        safe_path(root, relative, must_exist=False)

    def test_symlink_components_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            root.mkdir()
            outside = Path(directory) / "outside"
            outside.mkdir()
            (outside / "secret.txt").write_text("private")
            (root / "linked").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ContractError):
                safe_path(root, "linked/secret.txt")

    def test_regular_nested_input_is_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            target = root / "data" / "input.txt"
            target.write_text("real input")
            self.assertEqual(safe_path(root, "data/input.txt"), target.resolve())
            self.assertEqual(len(sha256_file(target)), 64)


if __name__ == "__main__":
    unittest.main()
