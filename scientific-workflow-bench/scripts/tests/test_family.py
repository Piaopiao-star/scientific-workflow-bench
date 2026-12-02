"""Long-first derivation integrity controls using synthetic metadata only."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from check_family import check_family
from check_project import ContractError, check_project, sha256_file
from init_project import init_project
import test_workflow as workflow_tests


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def build_family(root, selections=None):
    """Synthetic files test record binding; no source or scientific run is real."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    selections = selections or [('S01', ['infer'])]
    def artifact(relative, content):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
        return {'path': relative, 'sha256': sha256_file(path)}
    proot = root / 'tasks/L01'
    init_project(proot, field='synthetic test metadata', task_id='L01')
    parent = json.loads((proot / 'task.json').read_text())
    parent['operations'] = [{'id': n, 'required': True, 'capability': n} for n in ['prepare', 'infer', 'interpret']]
    parent['sources'] = [{'id': s, 'split': s, 'study_id': f'fixture-{s}', 'lineage_group': f'fixture-{s}',
                          'entity_ids': [f'fixture-entity-{s}'], 'kind': 'synthetic'} for s in ('train', 'validation')]
    for split in ('train', 'validation'):
        raw = artifact(f'tasks/L01/public/input/{split}/raw.txt', f'{split}: synthetic raw test bytes\n')
        parent['public_files'].append({'path': f'public/input/{split}/raw.txt', 'role': 'input', 'split': split,
                                       'source_id': split, 'sha256': raw['sha256']})
        parent['instances'][split] = {'source_ids': [split], 'operation_ids': ['prepare', 'infer', 'interpret']}
    write_json(proot / 'task.json', parent)
    design = artifact('research/long-design.md', 'Synthetic long design for testing dependency records only.\n')
    edges = [{'from': 'prepare', 'to': 'infer', 'handoff': 'calibrated synthetic observations'},
             {'from': 'infer', 'to': 'interpret', 'handoff': 'synthetic estimates and uncertainty'}]
    family = {'schema_version': 1, 'family_id': 'fixture-family',
              'parent': {'task_id': 'L01', 'version': parent['version'],
                         'task_json': {'path': 'tasks/L01/task.json', 'sha256': sha256_file(proot / 'task.json')},
                         'design_record': design, 'edges': edges}, 'children': [], 'coverage': [],
              'evaluation': {'independent_case_counting': False, 'score_reporting': 'separate',
                             'exposure_modes': ['long_only', 'short_only', 'short_then_long'],
                             'exposure_record': artifact('control/exposure.md', 'Synthetic plans only; no model runs.\n')}}
    for cid, selected in selections:
        croot = root / 'tasks' / cid
        init_project(croot, field='synthetic metadata', task_id=cid, task_kind='short_workflow', parent_task=proot / 'task.json')
        child = json.loads((croot / 'task.json').read_text())
        mapping = {f'local-{n}': n for n in selected}
        child['operations'] = [{'id': n, 'required': True, 'capability': 'bounded test'} for n in mapping]
        child['sources'] = copy.deepcopy(parent['sources'])
        for split in ('train', 'validation'):
            child['instances'][split] = {'source_ids': [split], 'operation_ids': list(mapping)}
        row = {'task_id': cid, 'version': child['version'],
               'parent_design_sha256': design['sha256'], 'operation_map': mapping,
               'scope_record': artifact(f'control/{cid}-scope.md', 'Synthetic derivation scope; no scientific acceptance.\n'),
               'inputs': []}
        cuts = [(e['from'], e['to']) for e in edges if e['from'] not in selected and e['to'] in selected]
        for split in ('train', 'validation'):
            boundaries = [('checkpoint', a, b) for a, b in cuts]
            if 'prepare' in selected:
                boundaries += [('parent_input', None, 'prepare')]
            for kind, a, b in boundaries:
                name = f'{kind}-{a}-{b}.txt'
                relative = f'tasks/{cid}/public/input/{split}/{name}'
                contents = (proot / f'public/input/{split}/raw.txt').read_text() if kind == 'parent_input' else f'{split}: synthetic checkpoint {a}->{b}\n'
                out = artifact(relative, contents)
                item = {'kind': kind, 'from_operation_id': a, 'to_operation_id': b,
                        'split': split, 'source_ids': [split], 'artifact': out}
                if kind == 'checkpoint':
                    item['generation_record'] = artifact(f'tasks/{cid}/evidence/{split}-{a}-{b}.json',
                                                         '{"synthetic_fixture":true,"scientific_execution":false}\n')
                else:
                    item['parent_artifact'] = {'path': f'tasks/L01/public/input/{split}/raw.txt',
                                               'sha256': sha256_file(proot / f'public/input/{split}/raw.txt')}
                row['inputs'].append(item)
                child['public_files'].append({'path': f'public/input/{split}/{name}', 'role': 'input', 'split': split,
                                               'source_id': split, 'sha256': out['sha256']})
        write_json(croot / 'task.json', child)
        row['task_json'] = {'path': f'tasks/{cid}/task.json', 'sha256': sha256_file(croot / 'task.json')}
        family['children'].append(row)
    for op in parent['operations']:
        ids = [c['task_id'] for c in family['children'] if op['id'] in c['operation_map'].values()]
        family['coverage'].append({'parent_operation_id': op['id'], 'child_task_ids': ids,
                                   'reason': '' if ids else 'Retained in parent only in this fixture.'})
    write_json(root / 'workflow-family.json', family)
    return family


class FamilyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'campaign'
        self.family = build_family(self.root)

    def save(self):
        write_json(self.root / 'workflow-family.json', self.family)

    def child_task(self):
        return json.loads((self.root / self.family['children'][0]['task_json']['path']).read_text())

    def save_child(self, task):
        ref = self.family['children'][0]['task_json']
        write_json(self.root / ref['path'], task)
        ref['sha256'] = sha256_file(self.root / ref['path'])

    def fail(self, code, level='build'):
        self.save()
        result = check_family(self.root, level)
        self.assertFalse(result['ok'], result)
        self.assertEqual(result['errors'][0]['code'], code, result)

    def test_valid_design_and_build_with_real_file_bindings(self):
        for level in ('design', 'build'):
            report = check_family(self.root, level)
            self.assertTrue(report['ok'], report)
            self.assertFalse(report['pending_artifacts'])

    def test_cli_outputs_report_and_rejects_missing_boundary(self):
        output = self.root / 'report.json'
        command = [sys.executable, str(SCRIPTS / 'check_family.py'), str(self.root), '--level', 'build', '--json', str(output)]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(output.read_text())['ok'])
        self.family['children'][0]['inputs'].pop()
        self.save()
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(json.loads(output.read_text())['ok'])

    def test_pending_checkpoint_design_passes_but_build_rejects(self):
        child = self.child_task()
        for item in self.family['children'][0]['inputs']:
            for key in ('artifact', 'generation_record'):
                (self.root / item[key]['path']).unlink()
                item[key]['sha256'] = None
            target = item['artifact']['path'].split('tasks/S01/', 1)[1]
            next(p for p in child['public_files'] if p['path'] == target)['sha256'] = None
        self.save_child(child)
        self.save()
        report = check_family(self.root, 'design')
        self.assertTrue(report['ok'], report)
        self.assertEqual(len(report['pending_artifacts']), 4)
        self.fail('hash')

    def test_parent_task_change_invalidates_bound_short(self):
        ref = self.family['parent']['task_json']
        task = json.loads((self.root / ref['path']).read_text())
        task['version'] = '0.2.0'
        write_json(self.root / ref['path'], task)
        ref['sha256'] = sha256_file(self.root / ref['path'])
        self.family['parent']['version'] = '0.2.0'
        self.fail('parent_binding')

    def test_parent_design_change_invalidates_short_even_if_parent_task_unchanged(self):
        ref = self.family['parent']['design_record']
        (self.root / ref['path']).write_text('Changed scientific responsibility.\n')
        ref['sha256'] = sha256_file(self.root / ref['path'])
        self.fail('parent_binding')

    def test_each_cut_requires_both_splits(self):
        self.family['children'][0]['inputs'].pop()
        self.fail('boundary_missing')

    def test_multiple_incoming_edges_are_all_required_in_both_splits(self):
        pref = self.family['parent']['task_json']
        parent_path = self.root / pref['path']
        parent = json.loads(parent_path.read_text())
        parent['operations'].append({'id': 'calibrate', 'required': True})
        for instance in parent['instances'].values():
            instance['operation_ids'].append('calibrate')
        write_json(parent_path, parent)
        pref['sha256'] = sha256_file(parent_path)
        self.family['parent']['edges'].append({'from': 'calibrate', 'to': 'infer', 'handoff': 'independent calibration'})
        child = self.child_task()
        child['parent_workflow']['task_json_sha256'] = pref['sha256']
        self.save_child(child)
        self.family['coverage'].append({'parent_operation_id': 'calibrate', 'child_task_ids': [], 'reason': 'Parent-only calibration.'})
        items = self.family['children'][0]['inputs']
        for original in list(items):
            item = copy.deepcopy(original)
            item['from_operation_id'] = 'calibrate'
            items.append(item)
        self.save()
        report = check_family(self.root, 'build')
        self.assertTrue(report['ok'], report)
        items.pop()
        self.fail('boundary_missing')

    def test_raw_input_cannot_replace_cut_checkpoint(self):
        item = self.family['children'][0]['inputs'][0]
        item.update(kind='parent_input', from_operation_id=None)
        self.fail('boundary')

    def test_source_cannot_cross_split(self):
        self.family['children'][0]['inputs'][0]['source_ids'] = ['validation']
        self.fail('source_split')

    def test_child_source_identity_cannot_be_relabelled(self):
        task = self.child_task()
        task['sources'][0]['lineage_group'] = 'different-original'
        self.save_child(task)
        self.fail('source_identity')

    def test_child_artifact_must_be_same_split_public_input(self):
        task = self.child_task()
        next(x for x in task['public_files'] if x.get('split') == 'train')['split'] = 'validation'
        self.save_child(task)
        self.fail('public_input')

    def test_missing_operation_mapping_rejected(self):
        self.family['children'][0]['operation_map'] = {}
        self.fail('mapping')

    def test_child_mapping_must_cover_even_nonrequired_operation(self):
        task = self.child_task()
        task['operations'].append({'id': 'forgotten', 'required': False})
        self.save_child(task)
        self.fail('mapping')

    def test_full_parent_copy_not_a_short_workflow(self):
        task = self.child_task()
        task['operations'] = [{'id': n, 'required': True} for n in ('a', 'b', 'c')]
        for instance in task['instances'].values():
            instance['operation_ids'] = ['a', 'b', 'c']
        self.save_child(task)
        self.family['children'][0]['operation_map'] = dict(zip(('a', 'b', 'c'), ('prepare', 'infer', 'interpret')))
        self.fail('mapping')

    def test_disconnected_selected_nodes_rejected(self):
        task = self.child_task()
        task['operations'] = [{'id': n, 'required': True} for n in ('a', 'b')]
        for instance in task['instances'].values():
            instance['operation_ids'] = ['a', 'b']
        self.save_child(task)
        self.family['children'][0]['operation_map'] = {'a': 'prepare', 'b': 'interpret'}
        self.fail('mapping')

    def test_cyclic_parent_graph_rejected(self):
        self.family['parent']['edges'].append({'from': 'interpret', 'to': 'prepare', 'handoff': 'invalid cycle'})
        self.fail('graph')

    def test_fake_independent_cases_or_merged_scores_rejected(self):
        self.family['evaluation']['independent_case_counting'] = True
        self.fail('evaluation')
        self.family['evaluation']['independent_case_counting'] = False
        self.family['evaluation']['score_reporting'] = 'sum_long_and_short'
        self.fail('evaluation')

    def test_coverage_is_recomputed_and_unsplit_reason_required(self):
        self.family['coverage'][0]['child_task_ids'] = ['S01']
        self.fail('coverage')
        self.family['coverage'][0].update(child_task_ids=[], reason='')
        self.fail('coverage')

    def test_checkpoint_and_generation_record_hashes_are_checked(self):
        ref = self.family['children'][0]['inputs'][0]['generation_record']
        (self.root / ref['path']).write_text('Replaced provenance\n')
        self.fail('hash')

    def test_traversal_absolute_and_symlink_paths_rejected(self):
        original = copy.deepcopy(self.family)
        for path in ('../outside', '/tmp/outside', 'C:/outside'):
            with self.subTest(path=path):
                self.family['children'][0]['inputs'][0]['artifact']['path'] = path
                self.fail('malformed_family')
                self.family = copy.deepcopy(original)
        ref = self.family['children'][0]['inputs'][0]['artifact']
        target = self.root / ref['path']
        backup = self.root / 'copied-input'
        backup.write_bytes(target.read_bytes())
        target.unlink()
        target.symlink_to(backup)
        self.fail('malformed_family')

    def test_non_boolean_independence_claim_rejected(self):
        self.family['evaluation']['independent_case_counting'] = 0
        self.fail('evaluation')

    def test_root_subworkflow_requires_actual_matching_parent_inputs(self):
        root = self.root.parent / 'root-entry'
        family = build_family(root, [('S01', ['prepare'])])
        report = check_family(root, 'build')
        self.assertTrue(report['ok'], report)
        item = family['children'][0]['inputs'][0]
        child_path = root / family['children'][0]['task_json']['path']
        child = json.loads(child_path.read_text())
        (root / item['artifact']['path']).write_text('Different measurements\n')
        item['artifact']['sha256'] = sha256_file(root / item['artifact']['path'])
        next(p for p in child['public_files'] if p.get('split') == 'train')['sha256'] = item['artifact']['sha256']
        write_json(child_path, child)
        family['children'][0]['task_json']['sha256'] = sha256_file(child_path)
        write_json(root / 'workflow-family.json', family)
        self.assertEqual(check_family(root, 'build')['errors'][0]['code'], 'parent_input')

    def test_root_subworkflow_cannot_omit_input_declarations(self):
        root = self.root.parent / 'missing-root'
        family = build_family(root, [('S01', ['prepare'])])
        family['children'][0]['inputs'].pop()
        write_json(root / 'workflow-family.json', family)
        self.assertEqual(check_family(root, 'build')['errors'][0]['code'], 'boundary_missing')

    def test_overlapping_short_subworkflows_and_uncovered_node_are_valid(self):
        root = self.root.parent / 'overlap'
        build_family(root, [('S01', ['infer']), ('S02', ['infer', 'interpret'])])
        report = check_family(root, 'build')
        self.assertTrue(report['ok'], report)
        self.assertEqual(report['child_count'], 2)

    def test_init_short_requires_parent_before_writing(self):
        target = self.root / 'no-parent'
        with self.assertRaises(ContractError):
            init_project(target, field='science', task_id='S02', task_kind='short_workflow')
        self.assertFalse(target.exists())

    def test_init_short_binds_parent_and_long_is_default(self):
        parent = json.loads((self.root / 'tasks/L01/task.json').read_text())
        child = self.child_task()
        self.assertEqual(parent['task_kind'], 'long_workflow')
        self.assertIsNone(parent['parent_workflow'])
        self.assertEqual(child['task_kind'], 'short_workflow')
        self.assertEqual(child['parent_workflow']['task_json_sha256'], self.family['parent']['task_json']['sha256'])

    def test_cli_short_initialization_requires_explicit_parent(self):
        target = self.root / 'tasks/S02'
        command = [sys.executable, str(SCRIPTS / 'init_project.py'), str(target), '--field', 'spectroscopy',
                   '--task-id', 'S02', '--task-kind', 'short_workflow']
        missing = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(missing.returncode, 2)
        self.assertFalse(target.exists())
        success = subprocess.run(command + ['--parent-task', str(self.root / 'tasks/L01/task.json')], capture_output=True, text=True)
        self.assertEqual(success.returncode, 0, success.stderr)
        self.assertEqual(json.loads((target / 'task.json').read_text())['parent_workflow']['task_id'], 'L01')

    def test_short_missing_binding_rejected_by_individual_project_checker(self):
        task = self.child_task()
        task['parent_workflow'] = None
        self.save_child(task)
        report = check_project(self.root / 'tasks/S01', 'draft')
        self.assertIn('parent_workflow', {e['code'] for e in report['errors']})

    def test_legacy_ready_project_remains_accepted_without_reclassification(self):
        fixture = workflow_tests.WorkflowTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        task = fixture.ready_fixture()
        task.pop('task_kind')
        task.pop('parent_workflow')
        fixture.save_task(task)
        before = (fixture.root / 'task.json').read_bytes()
        report = check_project(fixture.root, 'release')
        self.assertTrue(report['ok'], report)
        self.assertIn('legacy_task_kind', {w['code'] for w in report['warnings']})
        self.assertEqual(before, (fixture.root / 'task.json').read_bytes())


if __name__ == '__main__':
    unittest.main()
