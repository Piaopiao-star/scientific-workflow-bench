"""Research-first scaffolding accepts arbitrary fields without a domain registry."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from check_project import ContractError
from init_project import EXAMPLES, PROFILES, init_project


class DomainInitializationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()

    def cli(self, destination, field, *selection):
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "init_project.py"), str(destination),
             "--field", field, "--task-id", "arbitrary-question-01", *selection],
            text=True, capture_output=True, check=False,
        )

    def read_json(self, destination, filename):
        return json.loads((destination / filename).read_text(encoding="utf-8"))

    def assert_unresearched(self, destination):
        profile = self.read_json(destination, "domain-profile.json")
        task = self.read_json(destination, "task.json")
        self.assertEqual(profile["status"], "unresearched")
        self.assertEqual(profile["definition_basis"]["source_records"], [])
        self.assertIsNone(profile["definition_basis"]["evidence_checked_at"])
        self.assertEqual(profile["definition_basis"]["literature_status"], "pending")
        self.assertEqual(profile["definition_basis"]["data_status"], "pending")
        self.assertEqual(task["sources"], [])
        self.assertEqual(task["runs"], [])
        self.assertTrue(all(item["status"] == "pending" for item in task["evidence"].values()))
        return profile

    def test_cli_accepts_unregistered_field_without_selection_or_fabricated_facts(self):
        destination = self.base / "unknown-field"
        field = "冰川水文学与行星冰壳裂隙：跨尺度观测的不确定性"
        result = self.cli(destination, field)
        self.assertEqual(result.returncode, 0, result.stderr)
        profile = self.assert_unresearched(destination)
        self.assertEqual(profile["scientific_field"], field)
        self.assertEqual(self.read_json(destination, "task.json")["scientific_field"], field)
        self.assertEqual(profile["origin"], {
            "kind": "generic_framework", "example": None, "selection": "default",
        })
        for key in ("entities", "input_layers", "capabilities", "source_grouping",
                    "equivalences", "critical_errors", "truth_limits"):
            self.assertEqual(profile[key], [], key)

    def test_matching_field_does_not_automatically_load_example(self):
        destination = self.base / "matching-field"
        result = self.cli(destination, "genomics")
        self.assertEqual(result.returncode, 0, result.stderr)
        profile = self.assert_unresearched(destination)
        self.assertIsNone(profile["origin"]["example"])
        self.assertEqual(profile["capabilities"], [])

    def test_each_example_requires_explicit_selection_and_remains_unresearched(self):
        for example in EXAMPLES:
            with self.subTest(example=example):
                destination = self.base / example
                result = self.cli(destination, "用户实际问题", "--example", example)
                self.assertEqual(result.returncode, 0, result.stderr)
                profile = self.assert_unresearched(destination)
                self.assertEqual(profile["scientific_field"], "用户实际问题")
                self.assertEqual(profile["origin"], {
                    "kind": "optional_example", "example": example, "selection": "explicit_example",
                })
                self.assertTrue(profile["capabilities"])

    def test_default_keyword_api_does_not_require_a_profile(self):
        destination = self.base / "keyword-api"
        result = init_project(destination, field="atmospheric electricity", task_id="AE01")
        self.assertEqual(result, destination.resolve())
        self.assertEqual(self.assert_unresearched(destination)["origin"]["selection"], "default")

    def test_legacy_positional_api_remains_compatible_for_all_prior_profiles(self):
        for profile_name in PROFILES:
            with self.subTest(profile=profile_name):
                destination = self.base / profile_name
                result = init_project(destination, profile_name, "legacy caller's field", "LEG01")
                self.assertEqual(result, destination.resolve())
                profile = self.assert_unresearched(destination)
                self.assertEqual(profile["id"], profile_name)
                self.assertEqual(profile["origin"]["selection"], "legacy_profile")

    def test_legacy_cli_remains_compatible(self):
        destination = self.base / "legacy-cli"
        result = self.cli(destination, "spectroscopy", "--profile", "generic")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.assert_unresearched(destination)["origin"]["selection"], "legacy_profile")

    def test_cli_rejects_combined_profile_and_example_before_writing(self):
        destination = self.base / "mutually-exclusive"
        result = self.cli(destination, "physics", "--profile", "generic", "--example", "genomics")
        self.assertEqual(result.returncode, 2)
        self.assertFalse(destination.exists())

    def test_api_rejects_combined_profile_and_example_before_writing(self):
        destination = self.base / "mutually-exclusive-api"
        with self.assertRaises(ContractError):
            init_project(destination, "generic", "physics", "BAD01", example="genomics")
        self.assertFalse(destination.exists())

    def test_api_rejects_unknown_example_without_creating_destination(self):
        destination = self.base / "unknown-example"
        with self.assertRaises(ContractError):
            init_project(destination, field="planetary seismology", task_id="PS01", example="../task")
        self.assertFalse(destination.exists())

    def test_existing_directory_and_files_are_never_overwritten(self):
        destination = self.base / "existing"
        destination.mkdir()
        sentinel = destination / "task.json"
        sentinel.write_text("existing user contents", encoding="utf-8")
        result = self.cli(destination, "new field")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(sentinel.read_text(encoding="utf-8"), "existing user contents")
        self.assertEqual(list(destination.iterdir()), [sentinel])

    def test_broken_symlink_destination_is_not_followed_or_replaced(self):
        destination = self.base / "broken-link"
        missing_target = self.base / "absent-target"
        destination.symlink_to(missing_target, target_is_directory=True)
        with self.assertRaises(ContractError):
            init_project(destination, field="ecohydrology", task_id="ECO01")
        self.assertTrue(destination.is_symlink())
        self.assertFalse(missing_target.exists())


if __name__ == "__main__":
    unittest.main()
