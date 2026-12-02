#!/usr/bin/env python3
"""Check long-first workflow-family records, not scientific validity or execution."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from check_project import ContractError, HASH, SPLITS, nonempty, read_json, safe_path, sha256_file


class FamilyError(ContractError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def require(condition, code, message):
    if not condition:
        raise FamilyError(code, message)


def strings(value, label, *, empty=False):
    require(isinstance(value, list) and all(nonempty(x) for x in value), 'type', f'{label} must be a string array')
    require(empty or bool(value), 'empty', f'{label} must not be empty')
    require(len(set(value)) == len(value), 'duplicate', f'{label} has duplicates')
    return set(value)


def objects(value, label, *, empty=False):
    require(isinstance(value, list) and all(isinstance(x, dict) for x in value), 'type', f'{label} must be an object array')
    require(empty or bool(value), 'empty', f'{label} must not be empty')
    return value


def indexed(value, label):
    rows = objects(value, label)
    ids = [r.get('id') for r in rows]
    require(all(nonempty(x) for x in ids) and len(set(ids)) == len(ids), 'id', f'{label} requires unique ids')
    return dict(zip(ids, rows))


def connected(nodes, edges):
    seen = {next(iter(nodes))}
    while True:
        expanded = seen | {b for a, b in edges if a in seen and b in nodes} | {a for a, b in edges if b in seen and a in nodes}
        if expanded == seen:
            return seen == nodes
        seen = expanded


class FamilyCheck:
    def __init__(self, root, level):
        self.root = Path(root).resolve()
        self.level = level
        self.pending = []
        self.checks = []

    def artifact(self, value, label, *, pending=False):
        require(isinstance(value, dict), 'record', f'{label} must be a path/hash record')
        path = safe_path(self.root, value.get('path'), must_exist=False)
        digest = value.get('sha256')
        if pending and self.level == 'design' and digest is None:
            self.pending.append(label)
            return path
        require(isinstance(digest, str) and HASH.fullmatch(digest), 'hash', f'{label} requires SHA-256')
        safe_path(self.root, value['path'])
        require(sha256_file(path) == digest, 'hash', f'{label} hash mismatch')
        return path

    def task(self, row, kind):
        require(isinstance(row, dict), 'task', 'task record must be an object')
        path = self.artifact(row.get('task_json'), f'{kind}.task_json')
        require(path.name == 'task.json', 'task', 'task_json must name task.json')
        task = read_json(path)
        require(all(nonempty(row.get(k)) and row[k] == task.get(k) for k in ('task_id', 'version')),
                'task', 'task id/version does not match task.json')
        require(task.get('task_kind') == kind, 'task_kind', f'{row["task_id"]} must be explicitly {kind}')
        operations = indexed(task.get('operations'), 'operations')
        sources = indexed(task.get('sources'), 'sources')
        instances = task.get('instances')
        require(isinstance(instances, dict), 'split', 'task.instances must be an object')
        for split in SPLITS:
            require(isinstance(instances.get(split), dict), 'split', f'missing {split} instance')
            ids = strings(instances[split].get('source_ids'), f'{split}.source_ids')
            require(ids <= sources.keys(), 'source', f'{split} references unknown sources')
            op_ids = strings(instances[split].get('operation_ids'), f'{split}.operation_ids')
            require(op_ids <= operations.keys(), 'operation', f'{split} references unknown operations')
        # The family contract uses inherited source IDs and identity, never renamed cases.
        train = set(instances['train']['source_ids'])
        validation = set(instances['validation']['source_ids'])
        require(not train & validation, 'source_split', 'train and validation case sources overlap')
        public = objects(task.get('public_files'), 'public_files')
        public_paths = [r.get('path') for r in public]
        require(all(nonempty(p) for p in public_paths) and len(set(public_paths)) == len(public_paths),
                'public_input', 'public file paths must be unique')
        for entry in public:
            safe_path(self.root, str(path.parent.relative_to(self.root) / entry['path']), must_exist=False)
            # Reject absolute or traversal components before joining to the campaign.
            safe_path(path.parent, entry['path'], must_exist=False)
        return task, path.parent, operations, sources, public

    def public_input(self, task_root, public, artifact, split, source_ids, label):
        full = safe_path(self.root, artifact['path'], must_exist=False)
        try:
            relative = full.relative_to(task_root).as_posix()
        except ValueError as exc:
            raise FamilyError('public_input', f'{label} is outside its task directory') from exc
        matches = [p for p in public if p.get('path') == relative and p.get('role') == 'input' and p.get('split') == split]
        require(len(matches) == 1, 'public_input', f'{label} is not a declared same-split public input')
        entry = matches[0]
        require(entry.get('source_id') in source_ids, 'source_split', f'{label} source is not declared by the boundary')
        require(entry.get('sha256') == artifact.get('sha256'), 'hash', f'{label} public input hash differs')
        return entry

    def run(self):
        require(self.level in ('design', 'build'), 'level', 'level must be design or build')
        family = read_json(safe_path(self.root, 'workflow-family.json'))
        require(type(family.get('schema_version')) is int and family['schema_version'] == 1, 'schema', 'schema_version must be 1')
        require(nonempty(family.get('family_id')), 'family', 'family_id must be nonempty')
        parent = family.get('parent')
        ptask, proot, pops, psources, ppublic = self.task(parent, 'long_workflow')
        require(ptask.get('parent_workflow') is None, 'parent', 'long parent cannot itself be derived')
        self.artifact(parent.get('design_record'), 'parent.design_record')
        nodes = set(pops)
        edge_rows = objects(parent.get('edges'), 'parent.edges')
        edges = []
        for edge in edge_rows:
            a, b = edge.get('from'), edge.get('to')
            require(isinstance(a, str) and isinstance(b, str) and a in nodes and b in nodes and a != b,
                    'graph', 'edge endpoints must be distinct parent operation ids')
            require(nonempty(edge.get('handoff')), 'graph', 'each edge needs a scientific handoff description')
            edges.append((a, b))
        require(len(set(edges)) == len(edges), 'graph', 'duplicate edges')
        remaining = set(nodes)
        while remaining:
            ready = {n for n in remaining if not any(b == n and a in remaining for a, b in edges)}
            require(bool(ready), 'graph', 'parent operation graph contains a cycle')
            remaining -= ready
        require(connected(nodes, edges), 'graph', 'parent scientific graph is disconnected')
        roots = nodes - {b for _, b in edges}
        self.checks.extend(['parent_identity_and_design_hash', 'parent_operation_dag'])
        children = objects(family.get('children'), 'children')
        ids = [ptask['task_id']]
        task_roots = [proot]
        coverage = {op: set() for op in nodes}
        for child in children:
            ctask, croot, cops, csources, cpublic = self.task(child, 'short_workflow')
            cid = ctask['task_id']
            require(cid not in ids, 'duplicate', 'task ids must be unique within a family')
            ids.append(cid)
            require(all(croot != r and croot not in r.parents and r not in croot.parents for r in task_roots),
                    'task_directory', 'task directories must be separate, not nested')
            task_roots.append(croot)
            require(ctask.get('parent_workflow') == {'task_id': ptask['task_id'], 'version': ptask['version'],
                    'task_json_sha256': parent['task_json']['sha256']}, 'parent_binding', f'{cid} has a stale or wrong parent')
            require(child.get('parent_design_sha256') == parent['design_record']['sha256'],
                    'parent_binding', f'{cid} has a stale parent design')
            self.artifact(child.get('scope_record'), f'{cid}.scope_record')
            mapping = child.get('operation_map')
            require(isinstance(mapping, dict) and set(mapping) == set(cops), 'mapping', f'{cid} must map every child operation')
            require(all(isinstance(v, str) and v in nodes for v in mapping.values()), 'mapping', f'{cid} maps unknown parent operations')
            selected = set(mapping.values())
            require(bool(selected) and selected < nodes, 'mapping', f'{cid} must select a proper nonempty parent subworkflow')
            require(connected(selected, edges), 'mapping', f'{cid} selects disconnected parent operations')
            for node in selected:
                coverage[node].add(cid)
            for split in SPLITS:
                required = {o for o, row in cops.items() if row.get('required') is True}
                require(required <= set(ctask['instances'][split]['operation_ids']), 'operation', f'{cid} omits required {split} operations')
            cuts = {(a, b) for a, b in edges if a not in selected and b in selected}
            entries = {r for r in roots if r in selected}
            expected = {(split, 'checkpoint', a, b) for split in SPLITS for a, b in cuts}
            expected |= {(split, 'parent_input', None, b) for split in SPLITS for b in entries}
            found = set()
            for item in objects(child.get('inputs'), f'{cid}.inputs'):
                kind, split = item.get('kind'), item.get('split')
                a, b = item.get('from_operation_id'), item.get('to_operation_id')
                require(kind in ('checkpoint', 'parent_input') and split in SPLITS, 'boundary', 'input needs known kind and split')
                require((a is None or isinstance(a, str)) and isinstance(b, str), 'boundary', 'input boundary ids are malformed')
                key = (split, kind, a, b)
                require(key in expected, 'boundary', f'{cid} input does not match a derived cut or parent root')
                found.add(key)
                source_ids = strings(item.get('source_ids'), f'{cid}.{split}.input.source_ids')
                require(source_ids <= set(ptask['instances'][split]['source_ids']) and
                        source_ids <= set(ctask['instances'][split]['source_ids']),
                        'source_split', f'{cid} input sources must belong to parent and child same split')
                for source_id in source_ids:
                    original, inherited = psources[source_id], csources[source_id]
                    require(all(original.get(k) == inherited.get(k) for k in ('study_id', 'lineage_group', 'entity_ids', 'split')),
                            'source_identity', f'{cid} inherited source identity differs: {source_id}')
                    require(original.get('split') == split and nonempty(original.get('study_id')) and
                            nonempty(original.get('lineage_group')), 'source_split', 'case source has wrong split or no identity')
                self.artifact(item.get('artifact'), f'{cid}.{split}.{kind}.artifact', pending=True)
                cinput = self.public_input(croot, cpublic, item['artifact'], split, source_ids, cid)
                if kind == 'checkpoint':
                    self.artifact(item.get('generation_record'), f'{cid}.{split}.generation_record', pending=True)
                else:
                    # Parent input can only serve original roots, never replace a cut checkpoint.
                    parent_artifact = item.get('parent_artifact')
                    self.artifact(parent_artifact, f'{cid}.{split}.parent_artifact', pending=True)
                    pinput = self.public_input(proot, ppublic, parent_artifact, split, source_ids, 'parent')
                    require(parent_artifact.get('sha256') == item['artifact'].get('sha256') and
                            pinput.get('source_id') == cinput.get('source_id'),
                            'parent_input', 'reused parent input must have identical bytes and source identity')
            require(found == expected, 'boundary_missing', f'{cid} lacks same-split inputs for {sorted(expected-found, key=str)}')
        rows = objects(family.get('coverage'), 'coverage')
        row_ids = [r.get('parent_operation_id') for r in rows]
        require(all(isinstance(x, str) for x in row_ids) and len(set(row_ids)) == len(row_ids) and set(row_ids) == nodes,
                'coverage', 'coverage must contain each parent operation exactly once')
        for row in rows:
            op = row['parent_operation_id']
            covered = strings(row.get('child_task_ids'), 'coverage.child_task_ids', empty=True)
            require(covered == coverage[op], 'coverage', f'{op} coverage differs from actual operation maps')
            require(bool(covered) or nonempty(row.get('reason')), 'coverage', f'{op} needs a reason for not being split out')
        evaluation = family.get('evaluation')
        require(isinstance(evaluation, dict), 'evaluation', 'evaluation policy is required')
        require(evaluation.get('independent_case_counting') is False and evaluation.get('score_reporting') == 'separate',
                'evaluation', 'related long/short tasks cannot count as independent cases or merge scores')
        modes = strings(evaluation.get('exposure_modes'), 'evaluation.exposure_modes')
        require(modes <= {'long_only', 'short_only', 'short_then_long'}, 'evaluation', 'unknown exposure mode')
        self.artifact(evaluation.get('exposure_record'), 'evaluation.exposure_record')
        self.checks.extend(['child_parent_and_design_bindings', 'operation_subgraphs_and_coverage',
                            'derived_cut_boundaries_both_splits', 'checkpoint_or_parent_input_records',
                            'same_split_source_identity', 'family_scoring_and_exposure_policy'])
        return family['family_id'], len(children)


def check_family(campaign_root, level='design'):
    checker = FamilyCheck(campaign_root, level)
    report = {'level': level, 'ok': False, 'errors': [], 'checks': [], 'pending_artifacts': [],
              'verification_scope': '题组的类型、父子版本、DAG、边界、来源和文件记录一致性；不执行科学代码，不证明科学有效、真实生成顺序、端到端运行或强模型区分度。'}
    try:
        family_id, count = checker.run()
        report.update(ok=True, family_id=family_id, child_count=count)
    except FamilyError as exc:
        report['errors'].append({'code': exc.code, 'message': str(exc)})
    except (ContractError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        report['errors'].append({'code': 'malformed_family', 'message': str(exc)})
    report['checks'] = checker.checks
    report['pending_artifacts'] = checker.pending
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign_root', type=Path)
    parser.add_argument('--level', choices=('design', 'build'), default='design')
    parser.add_argument('--json', dest='json_output', type=Path)
    args = parser.parse_args(argv)
    report = check_family(args.campaign_root, args.level)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    try:
        if args.json_output:
            args.json_output.write_text(rendered, encoding='utf-8')
        print(rendered, end='')
        return 0 if report['ok'] else 1
    except OSError as exc:
        print(f'check failed: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
