"""Evidence integrity, append-only storage and bounded authoring retrieval."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from experience_library import add_card, query_cards
from check_project import ContractError


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ExperienceLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.library = self.base / "library"
        self.evidence = self.base / "run"
        self.evidence.mkdir()
        (self.evidence / "draft.md").write_text("Frozen scientific contract\n")
        (self.evidence / "score.json").write_text('{"synthetic_test":true,"observed":"unit mismatch"}\n')
        self.card = {"schema_version": 1, "task_id": "L01", "task_version": "0.1.0",
                     "family_id": "family-a", "draft_sha256": digest((self.evidence / "draft.md").read_bytes()),
                     "source_scope": "development", "audience": "authoring_only", "status": "unverified",
                     "tags": ["unit-consistency", "calibration"],
                     "findings": [{"summary": "Unit mismatch can be diagnosed before calibration.", "evidence_ids": ["score"]}],
                     "actions": [], "retest": {"performed": False, "outcome": "not_run", "evidence_ids": []},
                     "limitations": ["Synthetic software fixture; no scientific or model-capability conclusion."],
                     "evidence": [{"id": name, "path": path, "sha256": digest((self.evidence / path).read_bytes())}
                                  for name, path in [("draft", "draft.md"), ("score", "score.json")]]}

    def add(self, card=None):
        return add_card(self.library, self.card if card is None else card, self.evidence)

    def test_append_deduplicate_and_preserve_evidence_after_origin_changes(self):
        first = self.add()
        second = self.add()
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(first["card_id"], second["card_id"])
        (self.evidence / "score.json").write_text("changed working record")
        found = query_cards(self.library, "calibration")
        self.assertEqual(found["manifest"], [{"card_id": first["card_id"], "sha256": first["sha256"]}])
        stored = found["cards"][0]["card"]["evidence"][1]
        self.assertEqual(digest((self.library / stored["path"]).read_bytes()), stored["sha256"])

    def test_changed_card_creates_new_object_without_overwriting_old(self):
        first = self.add()
        original = (self.library / first["path"]).read_bytes()
        self.card["limitations"].append("Only one tool failure was observed.")
        second = self.add()
        self.assertNotEqual(first["card_id"], second["card_id"])
        self.assertEqual((self.library / first["path"]).read_bytes(), original)
        self.assertEqual(len(list((self.library / "cards").glob("*.json"))), 2)

    def test_failed_retest_is_retained_as_unverified(self):
        self.card["actions"] = [{"summary": "Adjusted unit conversion code.", "evidence_ids": ["score"]}]
        self.card["retest"] = {"performed": True, "outcome": "failed", "evidence_ids": ["score"]}
        self.add()
        found = query_cards(self.library, "unit")
        self.assertEqual(found["authoring_context"][0]["retest_outcome"], "failed")
        self.assertEqual(found["authoring_context"][0]["status"], "unverified")

    def test_verified_requires_successful_retest_and_action(self):
        self.card["status"] = "verified"
        with self.assertRaises(ContractError):
            self.add()
        self.card["retest"] = {"performed": True, "outcome": "passed", "evidence_ids": ["score"]}
        with self.assertRaises(ContractError):
            self.add()
        self.card["actions"] = [{"summary": "Aligned implementation to frozen draft.", "evidence_ids": ["score"]}]
        self.assertTrue(self.add()["created"])

    def test_retest_state_contradictions_rejected(self):
        for retest in [{"performed": False, "outcome": "passed", "evidence_ids": []},
                       {"performed": True, "outcome": "passed", "evidence_ids": []},
                       {"performed": False, "outcome": "not_run", "evidence_ids": ["score"]},
                       {"performed": True, "outcome": "failed", "evidence_ids": ["unknown"]}]:
            with self.subTest(retest=retest):
                card = copy.deepcopy(self.card)
                card["retest"] = retest
                with self.assertRaises(ContractError):
                    self.add(card)

    def test_confirmation_and_solver_audience_rejected(self):
        for key, value in [("source_scope", "confirmation"), ("source_scope", "blind"), ("audience", "solver")]:
            with self.subTest(key=key, value=value):
                card = copy.deepcopy(self.card)
                card[key] = value
                with self.assertRaises(ContractError):
                    self.add(card)
        self.assertFalse(self.library.exists())

    def test_missing_or_unbound_draft_rejected(self):
        self.card["draft_sha256"] = "1" * 64
        with self.assertRaises(ContractError):
            self.add()
        self.assertFalse(self.library.exists())

    def test_modified_or_missing_evidence_rejected_before_publish(self):
        (self.evidence / "score.json").write_text("tampered")
        with self.assertRaises(ContractError):
            self.add()
        self.assertFalse(self.library.exists())
        (self.evidence / "score.json").unlink()
        with self.assertRaises(ContractError):
            self.add()

    def test_invalid_evidence_references_and_duplicate_ids_rejected(self):
        for mutate in [lambda c: c["findings"][0].update(evidence_ids=["unknown"]),
                       lambda c: c["evidence"][1].update(id="draft")]:
            card = copy.deepcopy(self.card)
            mutate(card)
            with self.assertRaises(ContractError):
                self.add(card)

    def test_absolute_traversal_and_symlink_evidence_rejected(self):
        for path in ["../outside", "/etc/passwd", "C:/outside", "a\\b"]:
            with self.subTest(path=path):
                card = copy.deepcopy(self.card)
                card["evidence"][1]["path"] = path
                with self.assertRaises(ContractError):
                    self.add(card)
        (self.evidence / "link.json").symlink_to(self.evidence / "score.json")
        self.card["evidence"][1]["path"] = "link.json"
        with self.assertRaises(ContractError):
            self.add()

    def test_library_root_and_component_symlinks_rejected(self):
        target = self.base / "target"
        target.mkdir()
        self.library.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ContractError):
            self.add()
        self.library.unlink()
        self.library.mkdir()
        (self.library / "evidence").symlink_to(target, target_is_directory=True)
        with self.assertRaises(ContractError):
            self.add()

    def test_library_evidence_tampering_fails_closed(self):
        self.add()
        list((self.library / "evidence").iterdir())[0].write_text("altered")
        with self.assertRaises(ContractError):
            query_cards(self.library, "unit")
        with self.assertRaises(ContractError):
            self.add()

    def test_library_card_tampering_fails_closed(self):
        receipt = self.add()
        path = self.library / receipt["path"]
        stored = json.loads(path.read_text())
        stored["card"]["findings"][0]["summary"] = "unauthorized change"
        path.write_text(json.dumps(stored))
        with self.assertRaises(ContractError):
            query_cards(self.library, "unit")

    def test_query_bounds_purpose_and_family_exclusion(self):
        self.add()
        self.assertEqual(query_cards(self.library, "unit", exclude_family_ids=["family-a"])["cards"], [])
        for purpose in ["solver", "confirmation", "blind"]:
            with self.assertRaises(ContractError):
                query_cards(self.library, "unit", purpose=purpose)
        for limit in [0, -1, 51, True]:
            with self.assertRaises(ContractError):
                query_cards(self.library, "unit", limit=limit)

    def test_search_ranking_receipt_and_safe_authoring_projection(self):
        first = self.add()
        other = copy.deepcopy(self.card)
        other["family_id"] = "family-b"
        other["tags"] = ["segmentation"]
        other["findings"] = [{"summary": "Cell boundaries require independent labels.", "evidence_ids": ["score"]}]
        self.add(other)
        found = query_cards(self.library, "unit calibration", tags=["unit-consistency"], limit=1)
        self.assertEqual(found["manifest"][0]["card_id"], first["card_id"])
        self.assertEqual(found["cards"][0]["matched_tags"], ["unit-consistency"])
        self.assertGreater(found["cards"][0]["score"], 5)
        context = found["authoring_context"][0]
        self.assertNotIn("evidence", context)
        self.assertNotIn("draft_sha256", context)
        self.assertEqual(found, query_cards(self.library, "unit calibration", tags=["unit-consistency"], limit=1))
        self.assertEqual(query_cards(self.library, "astronomical-redshift")["cards"], [])

    def test_chinese_query_matches_scientific_lesson(self):
        self.card["findings"][0]["summary"] = "单位换算错误影响校准曲线。"
        self.add()
        found = query_cards(self.library, "单位校准")
        self.assertEqual(len(found["cards"]), 1)
        self.assertIn("单位", found["cards"][0]["matched_terms"])

    def test_empty_library_query_does_not_create_state(self):
        found = query_cards(self.library, "calibration")
        self.assertFalse(self.library.exists())
        self.assertEqual(found["cards"], [])
        self.assertEqual(found["manifest"], [])

    def test_unexpected_answer_field_rejected(self):
        self.card["reference_answer"] = "do not distribute"
        with self.assertRaises(ContractError):
            self.add()

    def test_concurrent_identical_append_is_idempotent(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(lambda _: self.add(), range(4)))
        self.assertEqual(len({r["card_id"] for r in receipts}), 1)
        self.assertEqual(sum(r["created"] for r in receipts), 1)
        self.assertEqual(len(query_cards(self.library)["cards"]), 1)

    def test_actual_cli_add_query_and_reject(self):
        candidate = self.base / "candidate.json"
        candidate.write_text(json.dumps(self.card))
        script = str(SCRIPTS / "experience_library.py")
        add = subprocess.run([sys.executable, script, "add", "--library", str(self.library),
                              "--card", str(candidate), "--evidence-root", str(self.evidence)],
                             capture_output=True, text=True)
        self.assertEqual(add.returncode, 0, add.stderr)
        receipt = json.loads(add.stdout)
        output = self.base / "retrieval.json"
        query = subprocess.run([sys.executable, script, "query", "--library", str(self.library),
                                "--tag", "calibration", "--output", str(output)], capture_output=True, text=True)
        self.assertEqual(query.returncode, 0, query.stderr)
        self.assertEqual(json.loads(output.read_text())["manifest"][0]["card_id"], receipt["card_id"])
        rejected = subprocess.run([sys.executable, script, "query", "--library", str(self.library),
                                   "--purpose", "solver"], capture_output=True, text=True)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn("only for authors", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
