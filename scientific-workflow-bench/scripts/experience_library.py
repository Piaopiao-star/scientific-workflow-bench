#!/usr/bin/env python3
"""Append evidence-bound authoring lessons and retrieve them without solver exposure."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from check_project import ContractError, HASH, nonempty, read_json, safe_path

FIELDS = {"schema_version", "task_id", "task_version", "family_id", "draft_sha256",
          "source_scope", "audience", "status", "tags", "findings", "actions",
          "retest", "limitations", "evidence"}


def _require(condition, message):
    if not condition:
        raise ContractError(message)


def _canonical(value):
    try:
        return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                           allow_nan=False) + "\n").encode("utf-8")
    except (ValueError, TypeError) as exc:
        raise ContractError(f"card is not canonical JSON: {exc}") from exc


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _strings(value, label, *, empty=False, maximum=100):
    _require(isinstance(value, list) and (empty or bool(value)), f"{label} must be a string array")
    _require(len(value) <= maximum and all(nonempty(x) and len(x) <= 12000 for x in value),
             f"{label} has empty, oversized or non-string entries")
    _require(len(value) == len(set(value)), f"{label} has duplicate entries")
    return value


def _library_root(library, *, create=False):
    root = Path(library)
    _require(not root.is_symlink(), "library root must not be a symbolic link")
    if create:
        root.mkdir(parents=True, exist_ok=True)
    _require(not root.exists() or root.is_dir(), "library must be a directory")
    return root.resolve()


def _immutable_write(root, relative, data):
    """Publish a complete file once; an existing object must have identical bytes."""
    destination = safe_path(root, relative, must_exist=False)
    destination.parent.mkdir(parents=True, exist_ok=True)
    safe_path(root, relative, must_exist=False)
    if destination.exists():
        _require(destination.is_file() and destination.read_bytes() == data,
                 f"immutable object differs: {relative}")
        return False
    descriptor, temporary = tempfile.mkstemp(prefix=".pending-", dir=destination.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, destination)
            return True
        except FileExistsError:
            safe_path(root, relative)
            _require(destination.read_bytes() == data, f"immutable object differs: {relative}")
            return False
    finally:
        Path(temporary).unlink(missing_ok=True)


def _validate_candidate(candidate):
    _require(isinstance(candidate, dict), "card candidate must be an object")
    _require(set(candidate) == FIELDS, f"card fields differ: missing={sorted(FIELDS-set(candidate))}, "
             f"unexpected={sorted(set(candidate)-FIELDS)}")
    _require(type(candidate["schema_version"]) is int and candidate["schema_version"] == 1,
             "card schema_version must be 1")
    for key in ("task_id", "task_version", "family_id"):
        _require(nonempty(candidate[key]) and len(candidate[key]) <= 300, f"{key} is required")
    _require(isinstance(candidate["draft_sha256"], str) and HASH.fullmatch(candidate["draft_sha256"]),
             "draft_sha256 must bind a frozen draft")
    _require(candidate["source_scope"] == "development", "confirmation/blind material cannot enter development experience")
    _require(candidate["audience"] == "authoring_only", "experience audience must be authoring_only")
    _require(candidate["status"] in ("verified", "unverified"), "unknown experience status")
    _strings(candidate["tags"], "tags", maximum=32)
    _strings(candidate["limitations"], "limitations")
    evidence = candidate["evidence"]
    _require(isinstance(evidence, list) and 0 < len(evidence) <= 100, "evidence must be a nonempty bounded array")
    ids = []
    for item in evidence:
        _require(isinstance(item, dict) and set(item) == {"id", "path", "sha256"}, "evidence needs id/path/sha256")
        _require(nonempty(item["id"]), "evidence id is required")
        _require(isinstance(item["sha256"], str) and HASH.fullmatch(item["sha256"]), "evidence hash is required")
        ids.append(item["id"])
    _require(len(ids) == len(set(ids)), "evidence ids must be unique")
    _require(any(item["sha256"] == candidate["draft_sha256"] for item in evidence),
             "evidence must include the frozen draft matching draft_sha256")
    known = set(ids)
    for label in ("findings", "actions"):
        rows = candidate[label]
        _require(isinstance(rows, list) and len(rows) <= 100 and (label == "actions" or bool(rows)),
                 f"{label} must be an array; findings cannot be empty")
        for row in rows:
            _require(isinstance(row, dict) and set(row) == {"summary", "evidence_ids"}, f"{label} entries need summary/evidence_ids")
            _require(nonempty(row["summary"]) and len(row["summary"]) <= 12000, f"{label} summary is required")
            refs = _strings(row["evidence_ids"], f"{label}.evidence_ids")
            _require(set(refs) <= known, f"{label} references unknown evidence")
    retest = candidate["retest"]
    _require(isinstance(retest, dict) and set(retest) == {"performed", "outcome", "evidence_ids"},
             "retest needs performed/outcome/evidence_ids")
    _require(type(retest["performed"]) is bool, "retest.performed must be boolean")
    expected = ("passed", "failed") if retest["performed"] else ("not_run",)
    _require(retest["outcome"] in expected, "retest outcome contradicts performed state")
    refs = _strings(retest["evidence_ids"], "retest.evidence_ids", empty=not retest["performed"])
    _require(set(refs) <= known, "retest references unknown evidence")
    _require(retest["performed"] or not refs, "not-run retest cannot claim retest evidence")
    if candidate["status"] == "verified":
        _require(retest["performed"] and retest["outcome"] == "passed" and bool(candidate["actions"]),
                 "verified experience requires recorded action and successful retest")
    return candidate


def add_card(library, candidate, evidence_root):
    """Validate and append a card; `verified` means recorded retest, not scientific certification."""
    _validate_candidate(candidate)
    origin = Path(evidence_root)
    _require(origin.is_dir() and not origin.is_symlink(), "evidence root must be a real directory")
    # Read every required artifact before publishing anything. Copies preserve the
    # reviewed bytes if the working task changes after the card was recorded.
    copies = {}
    normalized = json.loads(_canonical(candidate))
    for item in normalized["evidence"]:
        source = safe_path(origin, item["path"])
        content = source.read_bytes()
        _require(_digest(content) == item["sha256"], f"evidence hash mismatch: {item['id']}")
        relative = f"evidence/{item['sha256']}"
        copies[relative] = content
        item["path"] = relative
    payload = _canonical(normalized)
    digest = _digest(payload)
    card_id = "exp-" + digest
    envelope = {"card_id": card_id, "sha256": digest, "card": normalized}
    root = _library_root(library, create=True)
    for relative, content in copies.items():
        _immutable_write(root, relative, content)
    relative = f"cards/{digest}.json"
    created = _immutable_write(root, relative, _canonical(envelope))
    return {"card_id": card_id, "sha256": digest, "path": relative, "created": created}


def _read_card(root, path):
    envelope = read_json(safe_path(root, path))
    _require(set(envelope) == {"card_id", "sha256", "card"}, "invalid stored card envelope")
    card = _validate_candidate(envelope["card"])
    digest = _digest(_canonical(card))
    _require(envelope["sha256"] == digest and envelope["card_id"] == "exp-" + digest and
             path == f"cards/{digest}.json", "stored card hash or identity mismatch")
    for item in card["evidence"]:
        _require(item["path"] == f"evidence/{item['sha256']}", "stored evidence must be content addressed")
        file = safe_path(root, item["path"])
        _require(_digest(file.read_bytes()) == item["sha256"], "stored evidence hash mismatch")
    return envelope


def _terms(query):
    words = re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", query.lower())
    terms = set()
    for word in words:
        if re.fullmatch(r"[\u3400-\u9fff]+", word) and len(word) > 2:
            terms.update(word[i:i+2] for i in range(len(word)-1))
        else:
            terms.add(word)
    return sorted(terms)


def query_cards(library, query="", tags=(), limit=5, purpose="authoring", exclude_family_ids=()):
    """Deterministically retrieve bounded authoring-only lessons with auditable matches."""
    _require(purpose == "authoring", "experience retrieval is only for authors, never solvers or confirmation")
    _require(isinstance(query, str) and len(query) <= 12000, "query must be bounded text")
    _require(type(limit) is int and 1 <= limit <= 50, "limit must be an integer from 1 to 50")
    requested_tags = sorted(set(_strings(list(tags), "query tags", empty=True, maximum=32)))
    excluded = sorted(set(_strings(list(exclude_family_ids), "excluded families", empty=True)))
    root = _library_root(library)
    terms = _terms(query)
    rows = []
    cards_dir = safe_path(root, "cards", must_exist=False)
    if cards_dir.exists():
        _require(cards_dir.is_dir(), "cards must be a directory")
        for path in sorted(cards_dir.iterdir()):
            if path.name.startswith(".pending-"):
                continue
            _require(not path.is_symlink() and path.is_file() and path.suffix == ".json", "unexpected library card entry")
            entry = _read_card(root, path.relative_to(root).as_posix())
            card = entry["card"]
            if card["family_id"] in excluded:
                continue
            text = " ".join(card["tags"] + [r["summary"] for r in card["findings"] + card["actions"]] + card["limitations"]).lower()
            matched_terms = [term for term in terms if term in text]
            matched_tags = [tag for tag in requested_tags if tag.lower() in {t.lower() for t in card["tags"]}]
            score = len(matched_terms) + 5 * len(matched_tags)
            if (terms or requested_tags) and score == 0:
                continue
            rows.append({**entry, "score": score, "matched_terms": matched_terms, "matched_tags": matched_tags})
    rows.sort(key=lambda row: (-row["score"], row["card_id"]))
    chosen = rows[:limit]
    context = [{"card_id": row["card_id"], "sha256": row["sha256"],
                "status": row["card"]["status"], "tags": row["card"]["tags"],
                "findings": [x["summary"] for x in row["card"]["findings"]],
                "actions": [x["summary"] for x in row["card"]["actions"]],
                "retest_outcome": row["card"]["retest"]["outcome"],
                "limitations": row["card"]["limitations"]} for row in chosen]
    return {"schema_version": 1, "purpose": "authoring", "query": query, "tags": requested_tags,
            "limit": limit, "exclude_family_ids": excluded, "selection_policy": "tag_overlap_x5_plus_query_terms; stable card_id tie-break",
            "cards": chosen, "manifest": [{"card_id": r["card_id"], "sha256": r["sha256"]} for r in chosen],
            "authoring_context": context,
            "limitations": "Retrieval matches text, not scientific applicability. Author must check frozen-draft compatibility; do not expose cards or evidence to solvers."}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    add = subs.add_parser("add")
    add.add_argument("--library", required=True, type=Path)
    add.add_argument("--card", required=True, type=Path)
    add.add_argument("--evidence-root", required=True, type=Path)
    add.add_argument("--output", type=Path)
    query = subs.add_parser("query")
    query.add_argument("--library", required=True, type=Path)
    query.add_argument("--query", default="")
    query.add_argument("--tag", action="append", default=[])
    query.add_argument("--limit", type=int, default=5)
    query.add_argument("--purpose", default="authoring")
    query.add_argument("--exclude-family", action="append", default=[])
    query.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        result = (add_card(args.library, read_json(args.card), args.evidence_root) if args.command == "add" else
                  query_cards(args.library, args.query, args.tag, args.limit, args.purpose, args.exclude_family))
        rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
        print(rendered, end="")
        return 0
    except (ContractError, OSError, TypeError, ValueError) as exc:
        print(f"experience library failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
