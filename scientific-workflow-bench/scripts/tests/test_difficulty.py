"""Synthetic fixtures test record checking only; they are not model/science evidence."""

from __future__ import annotations

import copy
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from check_difficulty import check_difficulty, digest, main, project_lock
from check_project import sha256_file
import test_workflow as fixtures


class DifficultyTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.WorkflowTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.fixture.ready_fixture()
        self.path = self.root / "authoring/difficulty.json"

    def save(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"path": path.relative_to(self.root).as_posix(), "sha256": sha256_file(path)}

    def ref(self, name):
        path = self.root / "evidence" / (name + ".txt")
        path.write_text("SYNTHETIC TEST FIXTURE ONLY: " + name + "\n", encoding="utf-8")
        return {"path": path.relative_to(self.root).as_posix(), "sha256": sha256_file(path)}

    def synthetic(self):
        """No actual model, source, reviewer, preregistration or scientific finding exists."""
        domain = json.loads((self.root / "domain-profile.json").read_text())
        domain["status"] = "draft_researched"
        domain["definition_basis"] = {"scientific_question": "Synthetic question only", "literature_status": "checked", "data_status": "checked", "evidence_checked_at": "2026-01-01",
                                      "source_records": [{"kind": kind, "uri": "https://example.org/synthetic-" + kind, "locator": "Synthetic fixture location", "checked_at": "2026-01-01", "claim": "Synthetic claim only", "limitations": "No real scientific source", "evidence": self.ref("synthetic-source-" + kind)} for kind in ("literature", "data")]}
        self.save(self.root / "domain-profile.json", domain)
        d = {
            "domain_profile_sha256": sha256_file(self.root / "domain-profile.json"),
            "capability_anchor": "Synthetic capability for checker tests only",
            "anchor_mapping": "Synthetic original-to-revised decision mapping",
            "anchor_evidence": self.ref("synthetic-anchor"),
            "public_contract": {"path": "public/instruction.md", "sha256": sha256_file(self.root / "public/instruction.md")},
            "leakage_review": {"reveals_full_decision": False, "rationale": "Synthetic review only", "evidence": self.ref("synthetic-leakage")},
            "multiple_solutions": {"routes": ["synthetic-route-a", "synthetic-route-b"], "acceptance_rule": "Synthetic equivalence rule", "evidence": self.ref("synthetic-equivalence")},
            "decisions": [{"id": "choice", "scientific_choice": "Synthetic scientific choice", "scored_consequence": "Synthetic change in recovery score", "endpoint_id": "science",
                           "branches": [{"id": branch, "condition": "Synthetic branch condition " + branch, "consequence": "Synthetic score consequence", "witness": self.ref("synthetic-branch-" + branch)} for branch in ("a", "b")]}],
            "endpoints": [{"id": "science", "kind": "scientific", "definition": "Synthetic scientific recovery score", "scoring_rule": "Synthetic scoring rule", "bounds": [0, 100], "direction": "higher"}],
            "baselines": [{"id": "cheap", "kind": "cheap", "procedure": "Synthetic cheap rule", "applicability": "applicable", "applicability_rationale": "Synthetic test strategy"}, {"id": "abstain", "kind": "all_abstain", "procedure": "Synthetic abstention rule", "applicability": "applicable", "applicability_rationale": "Synthetic test strategy"}],
            "models": [{"id": model, "provider": "synthetic-provider", "resolved_model_id": "synthetic-model-" + model, "revision": "fixture-r1", "identity_evidence": self.ref("synthetic-model-" + model)} for model in ("a", "b")],
            "harness": {"protocol": self.ref("synthetic-harness"), "budget_plan": self.ref("synthetic-budget"), "fairness_rationale": "Identical synthetic harness and per-run allowances"},
            "sample_plan": {"case_count": 2, "repeats_per_model_case": 2, "rationale": "Small synthetic checker fixture; no power claim", "independent_unit": "synthetic entity", "cluster_unit": "synthetic source group", "interval_method": "Synthetic interval; not inferred from data", "interval_level": 0.95, "multiplicity": "One synthetic planned contrast", "stopping_rule": "Complete synthetic plan", "infrastructure_policy": "Separate synthetic failures and complete planned successful runs"},
            "comparisons": [{"id": "contrast", "kind": "model_difference", "aggregation": "equal_weight_paired_mean", "endpoint_id": "science", "model_ids": ["a", "b"], "minimum_effect": 5, "contrast_definition": "Synthetic model A minus model B"}],
            "split_plan": "Synthetic development and confirmation entities and source groups are disjoint; no confirmation-based selection",
        }
        confirmation = {"frozen_at": "2026-01-01T00:00:00Z", "entity_ids": ["confirm-a", "confirm-b"], "source_groups": ["confirm-source"], "used_for_selection": False}
        self.data = {"schema_version": 1, "goal": "strong_model_discrimination", "design": d, "admission": {}}
        self.prereg = {"design": copy.deepcopy(d), "registered_at": "2026-01-02T00:00:00Z", "registration_receipt": self.ref("synthetic-registration-receipt"), "confirmation": confirmation}
        self.prereg["project_lock"] = project_lock(self.root)
        self.prereg["project_lock_sha256"] = digest(self.prereg["project_lock"])
        self.results = {"confirmation": copy.deepcopy(confirmation), "development": {"entity_ids": ["dev-a"], "source_groups": ["dev-source"]}, "runs": [], "baseline_runs": [],
                        "comparisons": [{"id": "contrast", "estimate": 30, "interval": [15, 45], "evidence": self.ref("synthetic-analysis")}], "saturation_explanations": {}}
        for model in ("a", "b"):
            for entity in confirmation["entity_ids"]:
                for repeat in (1, 2):
                    self.results["runs"].append({"model_id": model, "entity_id": entity, "repeat": repeat, "status": "completed", "outcome": "valid_solution", "started_at": "2026-01-03T00:00:00Z", "harness_sha256": d["harness"]["protocol"]["sha256"], "budget_sha256": d["harness"]["budget_plan"]["sha256"], "project_lock_sha256": self.prereg["project_lock_sha256"], "scores": {"science": 70 + repeat if model == "a" else 40 + repeat}, "evidence": self.ref(f"synthetic-run-{model}-{entity}-{repeat}")})
        for baseline in ("cheap", "abstain"):
            for entity in confirmation["entity_ids"]:
                self.results["baseline_runs"].append({"baseline_id": baseline, "entity_id": entity, "started_at": "2026-01-03T00:00:00Z", "harness_sha256": d["harness"]["protocol"]["sha256"], "budget_sha256": d["harness"]["budget_plan"]["sha256"], "project_lock_sha256": self.prereg["project_lock_sha256"], "scores": {"science": 10 if baseline == "cheap" else 0}, "evidence": self.ref(f"synthetic-baseline-{baseline}-{entity}")})
        self.seal()

    def seal(self, *, update_prereg_design=False):
        if update_prereg_design:
            self.prereg["design"] = copy.deepcopy(self.data["design"])
        admission = self.data["admission"]
        admission["preregistration"] = self.save(self.root / "evidence/preregistration.json", self.prereg)
        self.results["preregistration_sha256"] = admission["preregistration"]["sha256"]
        for run in self.results["runs"] + self.results["baseline_runs"]:
            run["preregistration_sha256"] = admission["preregistration"]["sha256"]
        admission["results"] = self.save(self.root / "evidence/results.json", self.results)
        report = {"preregistration_sha256": admission["preregistration"]["sha256"], "results_sha256": admission["results"]["sha256"], "infrastructure_summary": "Synthetic classification only", "scientific_summary": "Synthetic contrast only", "limitations": "Not scientific evidence", "analysis_evidence": self.ref("synthetic-report-analysis")}
        admission["report"] = self.save(self.root / "evidence/report.json", report)
        for kind in ("scientific", "statistical"):
            review = {"reviewer": "Synthetic reviewer; no human review occurred", "assessment": "Synthetic structural fixture only", "independence": "Synthetic identity", "limitations": "No scientific or statistical claim", "decision": "support"}
            review.update({key + "_sha256": admission[key]["sha256"] for key in ("preregistration", "results", "report")})
            admission[kind + "_review"] = self.save(self.root / "evidence" / (kind + "-review.json"), review)
        self.save(self.path, self.data)
        self.sync_release_manifest()

    def sync_release_manifest(self):
        task = self.fixture.read_task()
        entries = {entry["path"]: entry for entry in task["private_files"]}
        for folder in ("authoring", "evidence"):
            for path in (self.root / folder).rglob("*"):
                if path.is_file():
                    relative = path.relative_to(self.root).as_posix()
                    entries[relative] = {"path": relative, "role": "record", "sha256": sha256_file(path)}
        task["private_files"] = list(entries.values())
        self.fixture.save_task(task)

    def assert_rejected(self, code, level="admission"):
        report = check_difficulty(self.root, level)
        self.assertFalse(report["record_gate_passed"], report)
        self.assertIn(code, {item["code"] for item in report["missing"]}, report)
        return report

    def test_empty_template_is_pending_and_cannot_pass_design(self):
        self.assert_rejected("missing", "design")

    def test_synthetic_design_passes_only_record_gate(self):
        self.synthetic()
        report = check_difficulty(self.root, "design")
        self.assertTrue(report["record_gate_passed"], report)
        self.assertEqual(report["scientific_statistical_validity"], "not_established_by_checker")

    def test_synthetic_admission_passes_with_real_base_release_check(self):
        self.synthetic()
        report = check_difficulty(self.root, "admission")
        self.assertTrue(report["record_gate_passed"], report)

    def test_two_aliases_of_same_exact_model_are_rejected(self):
        self.synthetic()
        self.data["design"]["models"][1]["resolved_model_id"] = "SYNTHETIC-MODEL-A"
        self.seal(update_prereg_design=True)
        self.assert_rejected("model_identity")

    def test_missing_model_revision_is_rejected(self):
        self.synthetic()
        self.data["design"]["models"][1]["revision"] = ""
        self.seal(update_prereg_design=True)
        self.assert_rejected("missing")

    def test_all_100_cannot_qualify_even_with_saturation_explanation(self):
        self.synthetic()
        for run in self.results["runs"]:
            run["scores"]["science"] = 100
        self.results["saturation_explanations"]["science"] = {"explanation": "Synthetic ceiling", "evidence": self.ref("synthetic-ceiling")}
        self.seal()
        self.assert_rejected("discrimination")

    def test_equal_interior_scores_cannot_claim_nonzero_difference(self):
        self.synthetic()
        for run in self.results["runs"]:
            run["scores"]["science"] = 50
        self.seal()
        self.assert_rejected("estimate_consistency")

    def test_unrelated_endpoint_cannot_hide_perfect_baseline_on_qualifying_endpoint(self):
        self.synthetic()
        extra = copy.deepcopy(self.data["design"]["endpoints"][0])
        extra["id"] = "auxiliary"
        self.data["design"]["endpoints"].append(extra)
        for run in self.results["runs"] + self.results["baseline_runs"]:
            run["scores"]["auxiliary"] = 1
            if run.get("baseline_id") == "cheap":
                run["scores"]["science"] = 100
        self.seal(update_prereg_design=True)
        self.assert_rejected("discrimination")

    def test_baseline_cannot_reuse_model_execution_receipt(self):
        self.synthetic()
        self.results["baseline_runs"][0]["evidence"] = copy.deepcopy(self.results["runs"][0]["evidence"])
        self.seal()
        self.assert_rejected("repetition")

    def test_baseline_must_bind_frozen_task_and_harness(self):
        self.synthetic()
        self.results["baseline_runs"][0]["project_lock_sha256"] = "0" * 64
        self.seal()
        self.assert_rejected("project_lock")

    def test_domain_interaction_recomputes_registered_domain_contrast(self):
        self.synthetic()
        self.data["design"]["comparisons"][0].update(kind="domain_interaction", domain_ids=["first", "second"], domain_entities={"first": ["confirm-a"], "second": ["confirm-b"]})
        for run in self.results["runs"]:
            if run["model_id"] == "a":
                run["scores"]["science"] = (80 if run["entity_id"] == "confirm-a" else 50) + run["repeat"]
        self.results["comparisons"][0].update(domain_ids=["first", "second"], interaction_evidence=self.ref("synthetic-domain-interaction"))
        self.seal(update_prereg_design=True)
        report = check_difficulty(self.root, "admission")
        self.assertTrue(report["record_gate_passed"], report)
        self.results["comparisons"][0]["estimate"] = 25
        self.seal()
        self.assert_rejected("estimate_consistency")

    def test_unexplained_floor_is_rejected(self):
        self.synthetic()
        for run in self.results["runs"]:
            run["scores"]["science"] = 0
        self.seal()
        self.assert_rejected("discrimination")

    def test_uncertain_interval_cannot_establish_discrimination(self):
        self.synthetic()
        self.results["comparisons"][0].update(estimate=1, interval=[-4, 9])
        self.seal()
        self.assert_rejected("discrimination")

    def test_interval_boundary_must_strictly_exceed_practical_difference(self):
        self.synthetic()
        self.results["comparisons"][0].update(estimate=10, interval=[5, 20])
        self.seal()
        self.assert_rejected("discrimination")

    def test_non_scientific_endpoint_is_rejected(self):
        self.synthetic()
        self.data["design"]["endpoints"][0]["kind"] = "formatting"
        self.seal(update_prereg_design=True)
        self.assert_rejected("scientific_endpoint")

    def test_holdout_entity_or_source_overlap_is_rejected(self):
        for key in ("entity_ids", "source_groups"):
            with self.subTest(key=key):
                self.synthetic()
                self.results["development"][key] = self.prereg["confirmation"][key]
                self.seal()
                self.assert_rejected("holdout_overlap")

    def test_confirmation_used_for_selection_is_rejected(self):
        self.synthetic()
        self.prereg["confirmation"]["used_for_selection"] = True
        self.results["confirmation"] = copy.deepcopy(self.prereg["confirmation"])
        self.seal()
        self.assert_rejected("holdout")

    def test_evidence_hash_change_is_rejected(self):
        self.synthetic()
        path = self.root / self.results["runs"][0]["evidence"]["path"]
        path.write_text("tampered synthetic receipt", encoding="utf-8")
        self.assert_rejected("hash")

    def test_infrastructure_failure_cannot_be_scored_as_scientific_failure(self):
        self.synthetic()
        self.results["runs"][0].update(status="infrastructure_error", failure_reason="Synthetic outage", scores={"science": 0})
        self.seal()
        self.assert_rejected("infrastructure")

    def test_separately_recorded_infrastructure_failure_can_coexist_with_complete_panel(self):
        self.synthetic()
        run = copy.deepcopy(self.results["runs"][0])
        run.update(status="infrastructure_error", failure_reason="Synthetic outage", scores={}, evidence=self.ref("synthetic-infra-run"))
        self.results["runs"].append(run)
        self.seal()
        report = check_difficulty(self.root, "admission")
        self.assertTrue(report["record_gate_passed"], report)

    def test_missing_multiple_solutions_is_rejected(self):
        self.synthetic()
        self.data["design"]["multiple_solutions"]["routes"] = ["one-route"]
        self.seal(update_prereg_design=True)
        self.assert_rejected("multiple_solutions")

    def test_public_full_answer_disclosure_is_rejected(self):
        self.synthetic()
        self.data["design"]["leakage_review"]["reveals_full_decision"] = True
        self.seal(update_prereg_design=True)
        self.assert_rejected("answer_leakage")

    def test_no_actual_branch_witness_is_rejected(self):
        self.synthetic()
        self.data["design"]["decisions"][0]["branches"][0]["witness"] = None
        self.seal(update_prereg_design=True)
        self.assert_rejected("evidence")

    def test_changes_after_preregistration_are_rejected(self):
        self.synthetic()
        self.data["design"]["comparisons"][0]["minimum_effect"] = 1
        self.seal()
        self.assert_rejected("preregistration")

    def test_run_before_preregistration_is_rejected(self):
        self.synthetic()
        self.results["runs"][0]["started_at"] = "2025-12-31T00:00:00Z"
        self.seal()
        self.assert_rejected("chronology")

    def test_same_model_repetition_is_not_a_two_model_panel(self):
        self.synthetic()
        self.results["runs"] = [run for run in self.results["runs"] if run["model_id"] == "a"]
        self.seal()
        self.assert_rejected("sample_plan")

    def test_duplicate_repeat_is_rejected(self):
        self.synthetic()
        self.results["runs"].append(copy.deepcopy(self.results["runs"][0]))
        self.seal()
        self.assert_rejected("repetition")

    def test_cheap_or_all_abstain_full_score_is_rejected(self):
        for baseline in ("cheap", "abstain"):
            with self.subTest(baseline=baseline):
                self.synthetic()
                for run in self.results["baseline_runs"]:
                    if run["baseline_id"] == baseline:
                        run["scores"]["science"] = 100
                self.seal()
                self.assert_rejected("baseline_ceiling")

    def test_base_release_gate_is_required(self):
        self.synthetic()
        task = self.fixture.read_task()
        task["evidence"]["data_audit"]["status"] = "pending"
        self.fixture.save_task(task)
        self.assert_rejected("release")

    def test_unresearched_domain_cannot_pass_design(self):
        self.synthetic()
        domain = json.loads((self.root / "domain-profile.json").read_text())
        domain["definition_basis"]["source_records"] = []
        self.save(self.root / "domain-profile.json", domain)
        self.data["design"]["domain_profile_sha256"] = sha256_file(self.root / "domain-profile.json")
        self.seal(update_prereg_design=True)
        self.assert_rejected("domain_research", "design")

    def test_mutable_model_revision_alias_is_rejected(self):
        self.synthetic()
        self.data["design"]["models"][1]["revision"] = "latest"
        self.seal(update_prereg_design=True)
        self.assert_rejected("model_identity")

    def test_scorer_change_cannot_be_hidden_by_resealing_current_records(self):
        self.synthetic()
        (self.root / "private/scorer.py").write_text("# changed synthetic scorer\n")
        self.seal()
        self.assert_rejected("project_lock")

    def test_rubric_change_cannot_be_hidden_by_resealing_current_records(self):
        self.synthetic()
        task = self.fixture.read_task()
        task["rubric"][0]["max_points"] = 100
        self.fixture.save_task(task)
        self.seal()
        self.assert_rejected("project_lock")

    def test_difficulty_evidence_must_survive_release(self):
        self.synthetic()
        task = self.fixture.read_task()
        target = self.results["runs"][0]["evidence"]["path"]
        task["private_files"] = [item for item in task["private_files"] if item["path"] != target]
        self.fixture.save_task(task)
        self.assert_rejected("release_closure")

    def test_public_contract_cannot_point_to_unrelated_evidence(self):
        self.synthetic()
        self.data["design"]["public_contract"] = self.ref("synthetic-unrelated-document")
        self.seal(update_prereg_design=True)
        self.assert_rejected("public_contract", "design")

    def test_evidence_backed_baseline_inapplicability_does_not_require_fake_results(self):
        self.synthetic()
        self.data["design"]["baselines"][1].update(applicability="not_applicable", applicability_rationale="Synthetic scoped exclusion requiring scientific review", exclusion_evidence=self.ref("synthetic-baseline-exclusion"))
        self.results["baseline_runs"] = [run for run in self.results["baseline_runs"] if run["baseline_id"] != "abstain"]
        self.seal(update_prereg_design=True)
        report = check_difficulty(self.root, "admission")
        self.assertTrue(report["record_gate_passed"], report)

    def test_scientific_uniqueness_requires_explicit_evidence_backed_restriction(self):
        self.synthetic()
        self.data["design"]["multiple_solutions"].update(routes=["one-scientific-route"], restriction_rationale="Synthetic uniqueness argument; equivalent implementations remain accepted")
        self.seal(update_prereg_design=True)
        report = check_difficulty(self.root, "design")
        self.assertTrue(report["record_gate_passed"], report)

    def test_cli_output_cannot_overwrite_project_inputs_or_existing_files(self):
        self.synthetic()
        external = self.root.parent / "existing-report.json"
        external.write_text("preserve external file")
        for output in (self.path, external):
            with self.subTest(output=output):
                before = output.read_bytes()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = main(["--project", str(self.root), "--level", "design", "--output", str(output)])
                self.assertEqual(code, 2)
                self.assertEqual(output.read_bytes(), before)

    def test_cli_writes_report_to_new_external_file(self):
        self.synthetic()
        output = self.root.parent / "new-audit.json"
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["--project", str(self.root), "--level", "design", "--output", str(output)])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.read_text())["record_gate_passed"])

    def test_missing_review_is_rejected(self):
        self.synthetic()
        self.data["admission"]["statistical_review"] = None
        self.save(self.path, self.data)
        self.assert_rejected("evidence")

    def test_malformed_values_return_a_report_instead_of_raising(self):
        self.save(self.path, {"design": None})
        self.assert_rejected("malformed", "design")


if __name__ == "__main__":
    unittest.main()
