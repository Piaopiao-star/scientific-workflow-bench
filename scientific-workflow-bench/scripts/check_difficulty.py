#!/usr/bin/env python3
"""Audit strong-model difficulty records; never establish scientific or statistical truth."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime
from pathlib import Path

from check_project import ContractError, check_project, read_json, safe_path, sha256_file

SCOPE = ("Record gate only: checks structure, declarations, referenced-file hashes and internal consistency. "
         "Does not execute models, recompute inference, prove historical preregistration/independence, "
         "authenticate reviewers, or establish scientific validity or statistical discrimination.")


def text(value):
    return isinstance(value, str) and bool(value.strip())


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def project_lock(root):
    task = read_json(safe_path(root, "task.json"))
    locked = {key: task.get(key) for key in ("task_id", "version", "scientific_field", "sources", "operations", "instances", "deliverables", "rubric", "critical_requirements", "public_files")}
    locked["scorer_files"] = sorted([{"path": item["path"], "role": item["role"], "sha256": sha256_file(safe_path(root, item["path"]))}
                                     for item in task.get("private_files", []) if item.get("role") in ("scorer", "scorer_dependency")], key=lambda item: item["path"])
    locked["domain_profile_sha256"] = sha256_file(safe_path(root, "domain-profile.json"))
    return locked


class Audit:
    def __init__(self, root, level):
        self.root, self.level, self.missing = Path(root).resolve(), level, []
        self.artifacts = {"authoring/difficulty.json", "authoring/difficulty.md", "domain-profile.json"}

    def need(self, condition, code, message):
        if not condition:
            self.missing.append({"code": code, "message": message})
        return bool(condition)

    def fields(self, record, names, location):
        for name in names.split():
            self.need(text(record.get(name)), "missing", f"{location}.{name} requires substantive text")

    def rows(self, value, location):
        if not self.need(isinstance(value, list) and bool(value), "missing", f"{location} requires records"):
            return []
        self.need(all(isinstance(item, dict) for item in value), "type", f"{location} entries must be objects")
        return [item for item in value if isinstance(item, dict)]

    def indexed(self, value, location):
        rows = self.rows(value, location)
        ids = [item.get("id") for item in rows]
        self.need(all(text(key) for key in ids) and len(set(ids)) == len(ids), "identity", f"{location} needs unique IDs")
        return {item["id"]: item for item in rows if text(item.get("id"))}

    def ref(self, value, location, *, document=False):
        if not isinstance(value, dict):
            self.need(False, "evidence", f"{location} requires path and sha256")
            return {}
        try:
            path = safe_path(self.root, value.get("path"))
            self.artifacts.add(value["path"])
            self.need(path.stat().st_size > 0, "evidence", f"{location} evidence is empty")
            self.need(sha256_file(path) == value.get("sha256"), "hash", f"{location} evidence hash mismatch")
            return read_json(path) if document else value
        except (ContractError, OSError) as exc:
            self.need(False, "evidence", f"{location}: {exc}")
            return {}

    def timestamp(self, value, location):
        try:
            stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise ValueError("timezone required")
            return stamp
        except (AttributeError, TypeError, ValueError):
            self.need(False, "time", f"{location} needs an ISO timestamp with timezone")
            return None

    def result(self):
        return {"level": self.level, "record_gate_passed": not self.missing,
                "missing": self.missing, "scope": SCOPE,
                "scientific_statistical_validity": "not_established_by_checker"}


def _check(a):
    a.need(a.level in ("design", "admission"), "level", "level must be design or admission")
    data = read_json(safe_path(a.root, "authoring/difficulty.json"))
    a.need(type(data.get("schema_version")) is int and data["schema_version"] == 1 and data.get("goal") == "strong_model_discrimination", "schema", "unknown schema or goal")
    domain = read_json(safe_path(a.root, "domain-profile.json"))
    basis = domain.get("definition_basis", {})
    a.fields(basis, "scientific_question evidence_checked_at", "domain.definition_basis")
    for key in ("literature_status", "data_status"):
        a.need(text(basis.get(key)) and basis[key].lower() not in ("pending", "unknown", "unresearched"), "domain_research", f"domain.{key} is not researched")
    sources = a.rows(basis.get("source_records"), "domain.source_records")
    a.need({source.get("kind") for source in sources} >= {"literature", "data"}, "domain_research", "domain needs both literature and data evidence")
    for source in sources:
        a.fields(source, "uri locator checked_at claim limitations", "domain.source")
        a.ref(source.get("evidence"), "domain.source.evidence")
    d = data.get("design", {})
    a.need(d.get("domain_profile_sha256") == sha256_file(safe_path(a.root, "domain-profile.json")), "domain_research", "design must bind the researched domain profile")
    a.fields(d, "capability_anchor anchor_mapping split_plan", "design")
    a.ref(d.get("anchor_evidence"), "anchor_evidence")
    a.ref(d.get("public_contract"), "public_contract")
    task = read_json(safe_path(a.root, "task.json"))
    a.need(any(item.get("path") == (d.get("public_contract") or {}).get("path") and item.get("role") == "instruction" for item in task.get("public_files", [])), "public_contract", "public contract must be a declared public instruction")
    leakage = d.get("leakage_review", {})
    a.fields(leakage, "rationale", "leakage_review")
    a.need(leakage.get("reveals_full_decision") is False, "answer_leakage", "public contract must not disclose the complete tested decision")
    a.ref(leakage.get("evidence"), "leakage_review.evidence")
    multiple = d.get("multiple_solutions", {})
    a.fields(multiple, "acceptance_rule", "multiple_solutions")
    routes = multiple.get("routes", [])
    a.need(isinstance(routes, list) and all(text(x) for x in routes) and
           (len(set(routes)) >= 2 or len(routes) == 1 and text(multiple.get("restriction_rationale"))),
           "multiple_solutions", "document acceptable alternatives or evidence-based scientific uniqueness")
    a.ref(multiple.get("evidence"), "multiple_solutions.evidence")
    endpoints = a.indexed(d.get("endpoints"), "endpoints")
    for key, endpoint in endpoints.items():
        a.fields(endpoint, "definition scoring_rule", key)
        a.need(endpoint.get("kind") == "scientific", "scientific_endpoint", f"{key} must measure a scientific outcome")
        bounds = endpoint.get("bounds", [])
        a.need(len(bounds) == 2 and all(finite(x) for x in bounds) and bounds[0] < bounds[1], "endpoint", f"{key} needs finite ordered bounds")
        a.need(endpoint.get("direction") in ("higher", "lower"), "endpoint", f"{key} needs score direction")
    decisions = a.indexed(d.get("decisions"), "decisions")
    for key, decision in decisions.items():
        a.fields(decision, "scientific_choice scored_consequence", key)
        a.need(decision.get("endpoint_id") in endpoints, "scientific_endpoint", f"{key} must affect a scientific endpoint")
        branches = a.indexed(decision.get("branches"), key + ".branches")
        a.need(len(branches) >= 2, "branch", f"{key} needs distinct witnessed branches")
        for branch in branches.values():
            a.fields(branch, "condition consequence", key + ".branch")
            a.ref(branch.get("witness"), key + ".branch.witness")
    baselines = a.indexed(d.get("baselines"), "baselines")
    a.need({b.get("kind") for b in baselines.values()} >= {"cheap", "all_abstain"}, "baseline", "cheap and all_abstain baselines required")
    for baseline in baselines.values():
        a.fields(baseline, "procedure applicability_rationale", "baseline")
        a.need(baseline.get("applicability") in ("applicable", "not_applicable"), "baseline", "baseline applicability must be explicit")
        if baseline.get("applicability") == "not_applicable":
            a.ref(baseline.get("exclusion_evidence"), "baseline.exclusion_evidence")
    active_baselines = {key for key, b in baselines.items() if b.get("applicability") == "applicable" and b.get("kind") in ("cheap", "all_abstain")}
    a.need(bool(active_baselines), "baseline", "at least one applicable cheap/abstention strategy must be audited")
    models = a.indexed(d.get("models"), "models")
    identities = []
    for key, model in models.items():
        a.fields(model, "provider resolved_model_id revision", key)
        a.need(str(model.get("revision", "")).strip().lower() not in ("latest", "current", "default", "auto", "stable", "main", "master", "unknown", "unversioned", "pending"), "model_identity", f"{key} revision must be pinned")
        a.ref(model.get("identity_evidence"), key + ".identity_evidence")
        identities.append(tuple(str(model.get(x, "")).strip().lower() for x in ("provider", "resolved_model_id", "revision")))
    a.need(len(models) >= 2 and len(set(identities)) == len(models), "model_identity", "at least two distinct exact resolved models; aliases/repeats do not count")
    harness = d.get("harness", {})
    a.fields(harness, "fairness_rationale", "harness")
    for key in ("protocol", "budget_plan"):
        a.ref(harness.get(key), "harness." + key)
    plan = d.get("sample_plan", {})
    a.fields(plan, "rationale independent_unit cluster_unit interval_method multiplicity stopping_rule infrastructure_policy", "sample_plan")
    a.need(finite(plan.get("interval_level")) and 0 < plan["interval_level"] < 1, "sample_plan", "declare interval coverage level")
    for key, lower in (("case_count", 1), ("repeats_per_model_case", 2)):
        a.need(type(plan.get(key)) is int and plan[key] >= lower, "sample_plan", f"sample_plan.{key} needs an explicit positive plan (with repetitions)")
    comparisons = a.indexed(d.get("comparisons"), "comparisons")
    for key, comparison in comparisons.items():
        a.fields(comparison, "contrast_definition", key)
        a.need(comparison.get("endpoint_id") in endpoints, "scientific_endpoint", f"{key} needs a scientific endpoint")
        pair = comparison.get("model_ids", [])
        a.need(isinstance(pair, list) and len(pair) == 2 and len(set(pair)) == 2 and set(pair) <= set(models), "comparison", f"{key} needs two distinct declared models")
        a.need(finite(comparison.get("minimum_effect")) and comparison["minimum_effect"] > 0, "minimum_effect", f"{key} needs a preregistered positive practical difference")
        a.need(comparison.get("kind") in ("model_difference", "domain_interaction"), "comparison", f"{key} has unknown contrast kind")
        a.need(comparison.get("aggregation") == "equal_weight_paired_mean", "comparison", f"{key} requires a recomputable equal-weight paired mean contrast")
        if comparison.get("kind") == "domain_interaction":
            domains = comparison.get("domain_ids", [])
            mapping = comparison.get("domain_entities", {})
            a.need(isinstance(domains, list) and len(domains) == 2 and len(set(domains)) == 2, "interaction", f"{key} needs two ordered preregistered domains")
            a.need(isinstance(mapping, dict) and set(mapping) == set(domains) and all(isinstance(v, list) and v and all(text(x) for x in v) and len(v) == len(set(v)) for v in mapping.values()), "interaction", f"{key} needs explicit domain-to-entity membership")
    if a.level != "admission" or a.missing:
        return
    admission = data.get("admission", {})
    prereg = a.ref(admission.get("preregistration"), "preregistration", document=True)
    results = a.ref(admission.get("results"), "results", document=True)
    report = a.ref(admission.get("report"), "report", document=True)
    locks = {name + "_sha256": admission.get(name, {}).get("sha256") for name in ("preregistration", "results", "report")}
    a.need(prereg.get("design") == d, "preregistration", "current design differs from preregistered design")
    locked = prereg.get("project_lock", {})
    lock_hash = digest(locked)
    a.need(locked == project_lock(a.root) and prereg.get("project_lock_sha256") == lock_hash, "project_lock", "data, domain, rubric, scorer or task contract differs from preregistration")
    a.ref(prereg.get("registration_receipt"), "registration_receipt")
    registered = a.timestamp(prereg.get("registered_at"), "registered_at")
    holdout = prereg.get("confirmation", {})
    frozen = a.timestamp(holdout.get("frozen_at"), "confirmation.frozen_at")
    a.need(registered and frozen and frozen <= registered, "chronology", "confirmation must be frozen by preregistration")
    a.need(holdout.get("used_for_selection") is False, "holdout", "confirmation cannot have been used for selection")
    development = results.get("development", {})
    for key in ("entity_ids", "source_groups"):
        a.need(isinstance(holdout.get(key), list) and bool(holdout[key]) and all(text(x) for x in holdout[key]), "holdout", f"confirmation.{key} required")
        a.need(isinstance(development.get(key), list) and bool(development[key]) and all(text(x) for x in development[key]), "holdout", f"development.{key} required")
        a.need(not set(holdout.get(key, [])) & set(development.get(key, [])), "holdout_overlap", f"development/confirmation overlap in {key}")
    a.need(results.get("confirmation") == holdout, "holdout", "results must use frozen confirmation manifest")
    a.need(results.get("preregistration_sha256") == locks["preregistration_sha256"], "binding", "results must bind preregistration")
    a.need(len(set(holdout.get("entity_ids", []))) == plan["case_count"], "sample_plan", "actual confirmation count differs from plan")
    completed, baseline_scores, seen, receipts, receipt_paths = [], [], set(), set(), set()
    def execution(run, label):
        a.ref(run.get("evidence"), label + ".evidence")
        receipt = run.get("evidence", {}).get("sha256")
        path = run.get("evidence", {}).get("path")
        a.need(receipt not in receipts and path not in receipt_paths, "repetition", "model and baseline trials need distinct execution receipts")
        receipts.add(receipt)
        receipt_paths.add(path)
        a.need(run.get("project_lock_sha256") == lock_hash, "project_lock", "run must bind the preregistered task lock")
        a.need(run.get("preregistration_sha256") == locks["preregistration_sha256"], "binding", "run must bind preregistration")
        started = a.timestamp(run.get("started_at"), label + ".started_at")
        a.need(started and registered and started > registered, "chronology", "runs must follow preregistration")
        a.need(run.get("harness_sha256") == harness["protocol"]["sha256"] and run.get("budget_sha256") == harness["budget_plan"]["sha256"], "harness", "run differs from planned harness/budget")
    for run in a.rows(results.get("runs"), "runs"):
        execution(run, "run")
        a.need(run.get("model_id") in models and run.get("entity_id") in holdout.get("entity_ids", []), "run_identity", "run model/entity is not registered")
        if run.get("status") == "infrastructure_error":
            a.need(run.get("scores") in ({}, None), "infrastructure", "infrastructure failures cannot carry scientific scores")
            a.fields(run, "failure_reason", "infrastructure_run")
            continue
        a.need(run.get("status") == "completed" and run.get("outcome") in ("valid_solution", "scientific_error"), "infrastructure", "classify completion/scientific outcome separately")
        a.need(type(run.get("repeat")) is int and 1 <= run["repeat"] <= plan["repeats_per_model_case"], "repetition", "run repeat outside preregistered plan")
        identity = (run.get("model_id"), run.get("entity_id"), run.get("repeat"))
        a.need(identity not in seen, "repetition", "duplicate scored model/entity/repeat")
        seen.add(identity)
        completed.append(run)
    expected = {(model, entity, repeat) for model in models for entity in holdout.get("entity_ids", [])
                for repeat in range(1, plan["repeats_per_model_case"] + 1)}
    a.need(seen == expected, "sample_plan", "completed trials do not cover the preregistered repeated panel")
    baseline_seen = set()
    for run in a.rows(results.get("baseline_runs"), "baseline_runs"):
        execution(run, "baseline_run")
        identity = (run.get("baseline_id"), run.get("entity_id"))
        a.need(identity not in baseline_seen, "baseline", "duplicate baseline/entity result")
        baseline_seen.add(identity)
        baseline_scores.append(run)
    a.need(baseline_seen == {(b, e) for b in active_baselines for e in holdout.get("entity_ids", [])}, "baseline", "applicable baseline coverage must match confirmation")
    for run in completed + baseline_scores:
        scores = run.get("scores", {})
        for key, endpoint in endpoints.items():
            value = scores.get(key)
            a.need(finite(value) and endpoint["bounds"][0] <= value <= endpoint["bounds"][1], "score", f"missing or invalid scientific score: {key}")
    if a.missing:
        return
    saturated = set()
    for key, endpoint in endpoints.items():
        values = [run["scores"][key] for run in completed]
        if all(value == endpoint["bounds"][0] for value in values) or all(value == endpoint["bounds"][1] for value in values):
            saturated.add(key)
            review = results.get("saturation_explanations", {}).get(key, {})
            a.fields(review, "explanation", "saturation." + key)
            a.ref(review.get("evidence"), "saturation." + key)
    baseline_easy = set()
    for baseline in active_baselines:
        runs = [run for run in baseline_scores if run["baseline_id"] == baseline]
        easy = {key for key, e in endpoints.items() if all(run["scores"][key] == e["bounds"][1 if e["direction"] == "higher" else 0] for run in runs)}
        baseline_easy.update(easy)
        a.need(easy != set(endpoints), "baseline_ceiling", f"{baseline} attains all scientific endpoint optima")
    qualifying = []
    observed = a.indexed(results.get("comparisons"), "results.comparisons")
    a.need(set(observed) == set(comparisons), "comparison", "report every preregistered comparison")
    for key, value in observed.items():
        a.ref(value.get("evidence"), key + ".analysis_evidence")
        planned = comparisons.get(key, {})
        interval, estimate = value.get("interval", []), value.get("estimate")
        valid = (len(interval) == 2 and all(finite(x) for x in interval) and finite(estimate)
                 and interval[0] <= estimate <= interval[1])
        a.need(valid, "interval", f"{key} needs finite ordered effect interval containing estimate")
        pair, endpoint = planned.get("model_ids", []), planned.get("endpoint_id")
        def mean_gap(entities):
            return sum(sum(run["scores"][endpoint] for run in completed if run["entity_id"] == entity and run["model_id"] == pair[0])
                       - sum(run["scores"][endpoint] for run in completed if run["entity_id"] == entity and run["model_id"] == pair[1]) for entity in entities) / (len(entities) * plan["repeats_per_model_case"])
        expected_effect = mean_gap(holdout["entity_ids"]) if planned else None
        if planned.get("kind") == "domain_interaction":
            a.need(set(value.get("domain_ids", [])) == set(planned.get("domain_ids", [])), "interaction", f"{key} needs the registered domain contrast")
            a.ref(value.get("interaction_evidence"), key + ".interaction_evidence")
            left, right = [set(planned["domain_entities"][domain]) for domain in planned["domain_ids"]]
            membership = not left & right and left | right <= set(holdout["entity_ids"])
            a.need(membership, "interaction", f"{key} domains must be disjoint registered confirmation entities")
            expected_effect = mean_gap(left) - mean_gap(right) if membership else None
        consistent = finite(estimate) and finite(expected_effect) and math.isclose(estimate, expected_effect, rel_tol=1e-9, abs_tol=1e-9)
        a.need(consistent, "estimate_consistency", f"{key} estimate differs from the preregistered paired aggregation of actual scores")
        delta = planned.get("minimum_effect", float("inf"))
        if valid and consistent and endpoint not in saturated | baseline_easy and (interval[0] > delta or interval[1] < -delta):
            qualifying.append(key)
    a.need(bool(qualifying), "discrimination", "no preregistered scientific contrast has an interval strictly beyond the practical difference")
    for key in ("preregistration_sha256", "results_sha256"):
        a.need(report.get(key) == locks[key], "binding", f"report must bind {key}")
    a.fields(report, "infrastructure_summary scientific_summary limitations", "report")
    a.ref(report.get("analysis_evidence"), "report.analysis_evidence")
    for kind in ("scientific", "statistical"):
        review = a.ref(admission.get(kind + "_review"), kind + "_review", document=True)
        a.fields(review, "reviewer assessment independence limitations", kind + "_review")
        a.need(review.get("decision") == "support", "review", f"{kind} review has unresolved revision requirements")
        for key, locked_digest in locks.items():
            a.need(review.get(key) == locked_digest, "binding", f"{kind} review must bind {key}")
    release = check_project(a.root, "release")
    a.need(release["ok"], "release", "base project release checks failed: " + "; ".join(e["code"] for e in release["errors"]))
    task = read_json(safe_path(a.root, "task.json"))
    archived = {item.get("path") for key in ("public_files", "private_files") for item in task.get(key, [])}
    a.need(a.artifacts <= archived | {"task.json", "config.json", "domain-profile.json"}, "release_closure", "difficulty evidence must be included in release allowlists")


def check_difficulty(project, level="design"):
    audit = Audit(project, level)
    try:
        _check(audit)
    except (ContractError, OSError, TypeError, KeyError, AttributeError, ValueError) as exc:
        audit.need(False, "malformed", f"unreadable or malformed difficulty record: {exc}")
    return audit.result()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--level", choices=("design", "admission"), default="design")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = check_difficulty(args.project, args.level)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    try:
        if args.output:
            if args.output.resolve().is_relative_to(args.project.resolve()) or args.output.exists() or args.output.is_symlink():
                raise ContractError("--output must be a new file outside the project")
            args.output.write_text(rendered, encoding="utf-8")
        print(rendered, end="")
        return 0 if report["record_gate_passed"] else 1
    except (OSError, ContractError) as exc:
        print(f"cannot write audit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
