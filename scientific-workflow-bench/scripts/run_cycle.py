#!/usr/bin/env python3
"""Bounded development solver/judge/repair loop with immutable draft and receipts.

Command adapters are trusted executors, not an OS sandbox. Queue mode permits a
host agent to supply each role through its own fresh-context and sandbox tools.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
import uuid

from check_project import ContractError, HASH, nonempty, read_json, safe_path, sha256_file
from check_family import check_family

ROLES = ('solver', 'judge', 'reviser', 'distiller')
TERMINAL = {'complete', 'budget_exhausted', 'wall_budget_exhausted', 'needs_lead_decision',
            'infrastructure_error', 'revision_rejected', 'needs_reconciliation'}


class EvidenceLocatorError(ContractError):
    """A judge file locator cannot be resolved under the explicit evidence policy."""


def require(ok, message):
    if not ok:
        raise ContractError(message)


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex)
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def positive(value, name, zero=False):
    require(type(value) is int and value >= (0 if zero else 1), f'{name} must be a bounded integer')
    return value


def file_record(root, relative):
    path = safe_path(Path(root), relative)
    return {'path': relative, 'sha256': sha256_file(path), 'bytes': path.stat().st_size}


def verify_record(root, record):
    require(isinstance(record, dict), 'path/hash record required')
    path = safe_path(Path(root), record.get('path'))
    digest = record.get('sha256')
    require(isinstance(digest, str) and HASH.fullmatch(digest), 'actual SHA-256 required')
    require(sha256_file(path) == digest, f'locked artifact changed: {record["path"]}')
    return path


def tree_hash(root):
    result = {}
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'artifact directory must exist without symlink')
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink(), f'symlink artifact forbidden: {path.name}')
        if path.is_file():
            relative = path.relative_to(root).as_posix()
            result[relative] = sha256_file(safe_path(root, relative))
        else:
            require(path.is_dir(), 'nonregular artifacts forbidden')
    return result


def copy_files(source, target, paths):
    target = Path(target)
    target.mkdir(parents=True, exist_ok=False)
    for relative in paths:
        src = safe_path(Path(source), relative)
        dest = safe_path(target, relative, must_exist=False)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)


def copy_tree(source, target):
    paths = tree_hash(source)
    copy_files(source, target, paths)
    return paths


def seal_files(run, state, paths):
    """Detect accidental rewriting of completed evidence, not a hostile state owner."""
    sealed = state.setdefault('immutable_evidence', {})
    for relative in paths:
        digest = sha256_file(safe_path(run, relative))
        require(relative not in sealed or sealed[relative] == digest, 'completed evidence changed: ' + relative)
        sealed[relative] = digest


def actual_retest(state):
    current = state['rounds'][-1]
    performed = state['revisions'] > 0 and bool(current['trials'])
    outcome = ('passed' if current.get('validation_passed') is True and all(t['passed'] for t in current['trials']) else 'failed') if performed else 'not_run'
    return performed, outcome


@contextlib.contextmanager
def state_lock(run_dir):
    """Never automatically break a stale lock: a prior invocation may be alive."""
    path = Path(run_dir) / '.writer-lock'
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise ContractError('cycle is locked; reconcile the prior process before removing .writer-lock') from exc
    try:
        os.write(fd, str(os.getpid()).encode()); os.close(fd)
        yield
    finally:
        path.unlink(missing_ok=True)


def paths_list(value, root, name):
    require(isinstance(value, list) and value and all(nonempty(p) for p in value), f'{name} must be a nonempty file list')
    require(len(set(value)) == len(value), f'{name} contains duplicates')
    for p in value:
        safe_path(root, p)
    return value


def check_config(campaign, config):
    require(config.get('schema_version') == 1, 'cycle schema_version must be 1')
    require(config.get('lifecycle') == 'development', 'automation may only use development data')
    require(config.get('split') in ('train', 'validation'), 'development split required')
    project = safe_path(campaign, config.get('project'), must_exist=False)
    require(project.is_dir(), 'project directory missing')
    task = read_json(safe_path(project, 'task.json'))
    require(config.get('task_id') == task.get('task_id') and config.get('task_version') == task.get('version'), 'task identity/version mismatch')
    require(task.get('task_kind') in ('long_workflow', 'short_workflow'), 'task must be explicitly classified')
    family_path = verify_record(campaign, config.get('family'))
    require(family_path.name == 'workflow-family.json', 'family lock must name workflow-family.json')
    family_level = config['family'].get('level', 'build')
    require(family_level in ('design', 'build'), 'family level invalid')
    family_check = check_family(family_path.parent, family_level)
    require(family_check['ok'], 'family gate failed: ' + json.dumps(family_check['errors'], ensure_ascii=False))
    family = read_json(family_path)
    members = [family['parent']] + family['children']
    matches = [m for m in members if m['task_id'] == task['task_id']]
    require(len(matches) == 1, 'task is not a unique member of the family')
    require(verify_record(family_path.parent, matches[0]['task_json']) == project / 'task.json', 'family task path mismatch')
    draft = verify_record(campaign, config.get('draft'))
    compliance = read_json(verify_record(campaign, config.get('compliance')))
    verify_record(campaign, config.get('authority'))
    require(compliance.get('draft_sha256') == config['draft']['sha256'] and
            compliance.get('task_id') == task['task_id'] and compliance.get('task_version') == task['version'], 'draft compliance identity mismatch')
    require(compliance.get('status') == 'approved' and nonempty(compliance.get('reviewed_by')), 'lead-approved draft compliance required')
    rows = compliance.get('requirements')
    require(isinstance(rows, list) and rows, 'nonempty draft requirement mapping required')
    ids = [r.get('id') for r in rows if isinstance(r, dict)]
    require(len(ids) == len(rows) and all(nonempty(i) for i in ids) and len(set(ids)) == len(ids), 'draft requirement ids invalid')
    operations = {x['id'] for x in task['operations']}
    rubrics = {x['id'] for x in task.get('rubric', [])}
    mapped_operations, mapped_rubrics = set(), set()
    for row in rows:
        require(nonempty(row.get('draft_locator')), 'draft locator required')
        for key, allowed, collected in [('operation_ids', operations, mapped_operations), ('rubric_ids', rubrics, mapped_rubrics)]:
            values = row.get(key)
            require(isinstance(values, list) and all(isinstance(x, str) and x in allowed for x in values), f'invalid {key} mapping')
            collected.update(values)
        paths_list(row.get('artifact_paths'), project, 'compliance artifact_paths')
    required = {x['id'] for x in task['operations'] if x.get('required')}
    require(required <= mapped_operations and rubrics <= mapped_rubrics, 'draft matrix must cover required operations and all rubric ids')
    snapshot = paths_list(config.get('snapshot_files'), project, 'snapshot_files')
    require('task.json' in snapshot, 'task.json must be snapshotted')
    public = [p for p in task['public_files'] if p.get('split') in ('both', config['split'])]
    require(public and all(p['path'] in snapshot for p in public), 'snapshot must contain the selected public file pool')
    for entry in public:
        require(entry['path'].startswith('public/'), 'public file must be inside public/')
        verify_record(project, entry)
    for row in rows:
        require(set(row['artifact_paths']) <= set(snapshot), 'compliance artifacts must be snapshotted')
    repair = config.get('repair_allowlist', [])
    require(isinstance(repair, list) and len(set(repair)) == len(repair), 'repair_allowlist invalid')
    for p in repair:
        require(isinstance(p, str) and p.startswith('private/') and p in snapshot, 'automatic repairs only touch existing snapshotted private implementation files')
    hooks = config.get('hooks')
    require(isinstance(hooks, dict), 'score and validate hooks required')
    for name in ('score', 'validate'):
        argv = hooks.get(name, {}).get('argv')
        require(isinstance(argv, list) and argv and all(nonempty(a) for a in argv), f'{name} hook requires argv array')
    locked = paths_list(hooks['validate'].get('locked_files'), project, 'validate.locked_files')
    require(set(locked) <= set(snapshot) and not set(locked) & set(repair), 'validation controls must be frozen outside repair allowlist')
    adapters = config.get('adapters')
    require(isinstance(adapters, dict), 'adapters required')
    for role in ROLES:
        a = adapters.get(role)
        require(isinstance(a, dict) and a.get('mode') in ('queue', 'command') and nonempty(a.get('model_id')), f'{role} adapter requires mode/model_id')
        if a['mode'] == 'command':
            require(isinstance(a.get('argv'), list) and a['argv'] and all(nonempty(x) for x in a['argv']), f'{role} argv invalid')
    budget = config.get('budget', {})
    for key in ('max_model_calls', 'trials_per_round', 'command_timeout_seconds', 'total_wall_seconds'):
        positive(budget.get(key), key)
    positive(budget.get('max_revisions'), 'max_revisions', zero=True)
    require(budget['trials_per_round'] <= 100 and budget['max_model_calls'] <= 10000 and budget['max_revisions'] <= 100, 'unreasonably large loop budget')
    experience = config.get('experience')
    require(isinstance(experience, dict), 'experience library config required')
    library = safe_path(campaign, experience.get('library'), must_exist=False)
    require(library != project and project not in library.parents, 'experience library must be separate from task')
    positive(experience.get('limit', 5), 'experience.limit')
    names = config.get('env_allowlist', [])
    require(isinstance(names, list) and all(isinstance(n, str) and n.isidentifier() for n in names), 'env_allowlist must contain environment variable names')
    return task, family, compliance, snapshot, public, family_check


def start(campaign, config_path, run_dir):
    campaign = Path(campaign).resolve()
    config_file = safe_path(campaign, config_path)
    config = read_json(config_file)
    task, family, compliance, snapshot, public, family_report = check_config(campaign, config)
    run_dir = Path(run_dir).absolute()
    require(not run_dir.exists() and not run_dir.is_symlink(), 'run directory already exists; use advance/status')
    run_dir = run_dir.resolve()
    project = campaign / config['project']
    require(run_dir != project and project not in run_dir.parents, 'run directory cannot be inside the source project')
    # Resolve each existing ancestor to reject symlink output aliases.
    for p in [run_dir, *run_dir.parents]:
        require(not p.is_symlink(), 'run directory symlink forbidden')
    run_dir.mkdir(parents=True)
    write_json(run_dir / 'config.json', config)
    for name in ('draft', 'compliance', 'authority', 'family'):
        src = verify_record(campaign, config[name])
        dest = run_dir / 'contract' / (name + src.suffix)
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(src, dest)
    write_json(run_dir / 'contract/family-check.json', family_report)
    copy_files(project, run_dir / 'snapshots/r000/project', snapshot)
    snapshot_hashes = tree_hash(run_dir / 'snapshots/r000/project')
    write_json(run_dir / 'snapshots/r000/manifest.json', snapshot_hashes)
    from experience_library import query_cards
    exp = config['experience']
    retrieval = query_cards(campaign / exp['library'], query=exp.get('query', ''), tags=exp.get('tags', ()), limit=exp.get('limit', 5), purpose='authoring')
    write_json(run_dir / 'experience-retrieval.json', retrieval)
    state = {'schema_version': 1, 'run_id': run_dir.name, 'created_at': now(), 'created_epoch': time.time(),
             'campaign_root': str(campaign), 'config_source': config_path, 'config_source_sha256': sha256_file(config_file), 'config_sha256': sha256_file(run_dir / 'config.json'),
             'status': 'ready', 'phase': 'solver', 'round': 0, 'trial': 0, 'model_calls_reserved': 0,
             'revisions': 0, 'active_job': None, 'jobs': [], 'rounds': [{'round': 0, 'project': 'snapshots/r000/project', 'manifest': 'snapshots/r000/manifest.json', 'trials': []}],
             'task_id': task['task_id'], 'task_version': task['version'], 'task_kind': task['task_kind'], 'family_id': family['family_id'],
             'source_snapshot_hashes': snapshot_hashes, 'draft_requirements': compliance['requirements'],
             'selected_public': public, 'candidate_result': None, 'outcome': None,
             'execution_scope': 'development only; copied public workspace is not a sandbox; adapters enforce any actual isolation'}
    seal_files(run_dir, state, ['experience-retrieval.json', 'contract/family-check.json', 'snapshots/r000/manifest.json'])
    write_json(run_dir / 'state.json', state)
    return state


def load(run_dir):
    run = Path(run_dir).resolve()
    state = read_json(safe_path(run, 'state.json'))
    config = read_json(safe_path(run, 'config.json'))
    require(sha256_file(run / 'config.json') == state['config_sha256'], 'run config changed')
    return run, state, config


def save(run, state):
    state['updated_at'] = now()
    write_json(run / 'state.json', state)


def verify_frozen(run, state, config):
    for relative, digest in state.get('immutable_evidence', {}).items():
        require(sha256_file(safe_path(run, relative)) == digest, 'completed evidence changed: ' + relative)
    campaign = Path(state['campaign_root'])
    require(sha256_file(safe_path(campaign, state['config_source'])) == state['config_source_sha256'], 'source cycle config changed')
    for name in ('draft', 'compliance', 'authority', 'family'):
        verify_record(campaign, config[name])
        suffix = Path(config[name]['path']).suffix
        require(sha256_file(safe_path(run, 'contract/' + name + suffix)) == config[name]['sha256'], 'frozen contract copy changed')
    family_path = safe_path(campaign, config['family']['path'])
    require(check_family(family_path.parent, config['family'].get('level', 'build'))['ok'], 'family references changed or failed their gate during cycle')
    for relative, digest in state['source_snapshot_hashes'].items():
        require(sha256_file(safe_path(campaign / config['project'], relative)) == digest, 'original project changed during loop')
    for row in state['rounds']:
        expected = read_json(safe_path(run, row['manifest']))
        require(tree_hash(run / row['project']) == expected, 'frozen round snapshot changed')
        for trial in row['trials']:
            require(tree_hash(run / trial['submission']) == read_json(safe_path(run, trial['manifest'])), 'frozen solver submission changed')


def context_payload(run, state, config):
    retrieval = read_json(run / 'experience-retrieval.json')
    # query_cards supplies a reduced authoring-only view; never pass raw evidence.
    context = retrieval.get('authoring_context')
    if context is None:
        context = [{'card_id': x['card_id'], 'sha256': x['sha256'],
                    'findings': [i['summary'] for i in x['card'].get('findings', [])],
                    'actions': [i['summary'] for i in x['card'].get('actions', [])],
                    'limitations': x['card'].get('limitations', [])} for x in retrieval.get('cards', [])]
    return context


def base_request(run, state, config, role, workspace, job_id):
    req = {'schema_version': 1, 'job_id': job_id, 'role': role, 'task_id': state['task_id'],
           'task_version': state['task_version'], 'split': config['split'], 'round': state['round'],
           'workspace': str(workspace), 'lifecycle': 'development', 'model_id': config['adapters'][role]['model_id'],
           'response_path': str(workspace / 'response.json'), 'limits': {'timeout_seconds': min(config['budget']['command_timeout_seconds'], max(0, config['budget']['total_wall_seconds'] - (time.time() - state['created_epoch'])))}}
    if role == 'solver':
        req.update({'public_root': str(workspace / 'public'), 'submission_dir': 'submission',
                    'instruction': 'Solve only the public task using supplied public files. Write the required files and runnable code under submission/. You are a fresh solver, not an author or reviewer. Do not search for private answers, prior trials, other tasks or experience records.',
                    'response_contract': {'job_id': job_id, 'status': 'ok', 'submission_dir': 'submission', 'summary': 'what was done and actual limitations'}})
    else:
        req.update({'draft': str(run / ('contract/draft' + Path(config['draft']['path']).suffix)),
                    'draft_sha256': config['draft']['sha256'], 'draft_requirements': state['draft_requirements'],
                    'authority': str(run / ('contract/authority' + Path(config['authority']['path']).suffix)),
                    'family_evidence': [str(run / ('contract/family' + Path(config['family']['path']).suffix)), str(run / 'contract/family-check.json')],
                    'authoring_experience': context_payload(run, state, config),
                    'experience_policy': 'Authoring-only suggestions, never authority to change the frozen draft or proof of science. Preserve task-specific boundaries; do not copy answers.'})
    return req


def new_job(run, state, config, role):
    if state['model_calls_reserved'] >= config['budget']['max_model_calls']:
        state['status'] = 'budget_exhausted'; state['outcome'] = 'model_call_budget_exhausted'; save(run, state); return
    job_id = f'{len(state["jobs"])+1:04d}-{role}-{uuid.uuid4().hex[:8]}'
    relative = f'jobs/{job_id}'
    workspace = run / relative
    workspace.mkdir(parents=True)
    req = base_request(run, state, config, role, workspace, job_id)
    current = state['rounds'][-1]
    project = run / current['project']
    if role == 'solver':
        (workspace / 'public').mkdir()
        for entry in state['selected_public']:
            src = safe_path(project, entry['path']); dst = workspace / entry['path']
            dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src, dst)
        (workspace / 'submission').mkdir()
        req['public_manifest'] = tree_hash(workspace / 'public')
    elif role == 'judge':
        req.update({'project': str(project), 'trials': current['trials'], 'baseline_validation': current.get('validation'), 'run_root': str(run),
                    'evidence_aliases': project_evidence_aliases(run, state),
                    'evidence_locator_policy': 'Use exact run-relative paths. Project-relative aliases are accepted only when listed in evidence_aliases; no other directories are searched.',
                    'repair_allowlist': config['repair_allowlist'],
                    'instruction': 'Review actual frozen outputs, scores and validation against every frozen draft requirement. Distinguish scorer/contract bugs, infrastructure and scientific solver errors. Accept only draft-conformant evidence and passing validation. Report existing implementation defects honestly as implementation_defect, not conformant; proposed_repair_conformant must separately assess whether the proposed repair restores rather than changes the draft. Propose implementation_only repairs only inside the preauthorized private file list; any scientific goal, data scope, input level, rubric/threshold change requires needs_lead_decision. Do not edit files. Experience is advisory only.',
                    'response_contract': {'job_id': job_id, 'status': 'ok', 'decision': 'accept|repair_recipe|needs_lead_decision|infrastructure_error', 'repair_kind': 'implementation_only|scientific_change', 'repair_files': [], 'reason': 'evidence-based decision', 'issues': [],
                                          'proposed_repair_conformant': True, 'draft_compliance': {'status': 'conformant|implementation_defect|deviation|uncertain', 'summary': 'current implementation versus frozen draft; implementation_defect is not a scope change', 'requirements': [{'id': '<every frozen requirement id>', 'status': 'conformant|implementation_defect|deviation|uncertain', 'evidence': ['actual run-relative file path optionally followed by #locator']}]}}})
    elif role == 'reviser':
        candidate = workspace / 'candidate'
        copy_tree(project, candidate)
        req.update({'project': str(candidate), 'source_project': str(project), 'judge': current['judge'], 'run_root': str(run),
                    'allowed_files': current['judge']['repair_files'], 'repair_allowlist': current['judge']['repair_files'],
                    'instruction': 'Apply only the approved implementation repair to existing allowed_files in candidate. Strictly preserve frozen draft, public files, task.json, controls, science goal and scoring policy. Do not edit any other path. Do not invent new acceptance or run evidence. Explain exact changes and remaining limitations.',
                    'response_contract': {'job_id': job_id, 'status': 'ok', 'summary': 'actual repair', 'changed_files': [], 'draft_compliant': True}})
    else:
        evidence = [file_record(run, 'contract/draft' + Path(config['draft']['path']).suffix), file_record(run, 'cycle-outcome.json')]
        for row in state['rounds']:
            for trial in row['trials']:
                evidence.append(file_record(run, trial['score']))
            if row.get('validation'):
                evidence.append(file_record(run, row['validation']))
            for key in ('rejected_revision_validation', 'repair_manifest', 'resolved_audit'):
                if row.get(key):
                    evidence.append(file_record(run, row[key]))
            if row.get('judge_job'):
                judge_job = next(j for j in state['jobs'] if j['job_id'] == row['judge_job'])
                evidence.append(file_record(run, judge_job['workspace'] + '/accepted-response.json'))
            for replay in row.get('rescored', []):
                evidence.append(file_record(run, replay['score']))
        performed, retest_outcome = actual_retest(state)
        eligible_verified = performed and retest_outcome == 'passed' and state['outcome'] == 'promotion_pending'
        req.update({'run_root': str(run), 'family_id': state['family_id'], 'outcome': state['candidate_result'], 'evidence_options': evidence,
                    'retest_performed': performed, 'actual_retest_outcome': retest_outcome, 'eligible_verified': eligible_verified,
                    'instruction': 'Distill this actual development history into a scoped authoring-only experience card. Retain observed limitations and failed repairs; never include scientific answer values, raw data, private paths outside evidence roots, or instructions to ignore the draft. Evidence paths are relative to run_root. Include the frozen draft as evidence. Card evidence entries have exactly id/path/sha256; discard bytes from evidence_options. Retest means fresh solver after an accepted implementation revision; use retest_performed and actual_retest_outcome exactly. verified requires eligible_verified=true, outcome=promotion_pending, observed actions and repair evidence. Every other outcome requires unverified even if fresh solver retest passed. Use actions=[] when no action occurred. verified means recorded successful retest only, never scientific truth or generality.',
                    'response_contract': {'job_id': job_id, 'status': 'ok', 'candidate': {'schema_version': 1, 'task_id': state['task_id'], 'task_version': state['task_version'], 'family_id': state['family_id'], 'draft_sha256': config['draft']['sha256'], 'source_scope': 'development', 'audience': 'authoring_only', 'status': 'verified|unverified', 'tags': config['experience'].get('tags', []), 'findings': [{'summary': 'observation', 'evidence_ids': ['e1']}], 'actions': [{'summary': 'actual change only, or use [] if no action occurred', 'evidence_ids': ['e2']}], 'retest': {'performed': performed, 'outcome': retest_outcome, 'evidence_ids': []}, 'limitations': ['bounded development observation; not scientific/model calibration'], 'evidence': [{'id': 'e1', 'path': '<one evidence_options path>', 'sha256': '<matching actual SHA-256>'}]}}})
    write_json(workspace / 'request.json', req)
    record = {'job_id': job_id, 'role': role, 'workspace': relative, 'request_sha256': sha256_file(workspace / 'request.json'),
              'state': 'prepared', 'prepared_at': now(), 'model_id': config['adapters'][role]['model_id']}
    state['jobs'].append(record); state['active_job'] = job_id; state['model_calls_reserved'] += 1
    state['status'] = 'awaiting_response' if config['adapters'][role]['mode'] == 'queue' else 'ready'
    seal_files(run, state, [relative + '/request.json'])
    save(run, state)


def command(argv, replacements, cwd, timeout, receipt_path, env_names=()):
    rendered = []
    for token in argv:
        for key, value in replacements.items():
            token = token.replace('{' + key + '}', str(value))
        rendered.append(token)
    env_keys = {'PATH', 'HOME', 'TMPDIR', 'TEMP', 'TMP', 'LANG', 'LC_ALL', 'SYSTEMROOT'} | set(env_names)
    require(all(isinstance(k, str) and k.isidentifier() for k in env_keys), 'environment allowlist contains invalid names')
    env = {k: os.environ[k] for k in env_keys if k in os.environ}
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    receipt = {'argv': rendered, 'cwd': str(cwd), 'started_at': now(), 'timeout_seconds': timeout,
               'isolation': 'trusted adapter; OS isolation not established by this runner', 'shell': False}
    started = time.monotonic()
    stdout_path = receipt_path.with_suffix('.stdout.txt'); stderr_path = receipt_path.with_suffix('.stderr.txt')
    with stdout_path.open('wb') as stdout, stderr_path.open('wb') as stderr:
        try:
            process = subprocess.Popen(rendered, cwd=cwd, env=env, shell=False, start_new_session=True, stdout=stdout, stderr=stderr)
            receipt['pid'] = process.pid
            try:
                receipt['exit_code'] = process.wait(timeout=timeout); receipt['timed_out'] = False
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL); process.wait()
                receipt.update(exit_code=process.returncode, timed_out=True)
        except OSError as exc:
            receipt.update(exit_code=None, timed_out=False, error=str(exc))
    receipt.update(ended_at=now(), wall_seconds=time.monotonic()-started,
                   stdout_sha256=sha256_file(stdout_path), stderr_sha256=sha256_file(stderr_path))
    write_json(receipt_path, receipt)
    return receipt


def hook(run, state, config, name, project, submission, label):
    directory = run / 'hooks' / label
    require(not directory.exists(), 'hook already exists; reconcile interrupted execution rather than repeat')
    directory.mkdir(parents=True)
    req = {'schema_version': 1, 'role': name, 'project': str(project), 'submission': str(submission) if submission else None,
           'workspace': str(directory), 'response_path': str(directory / 'response.json'), 'split': config['split'],
           'task_id': state['task_id'], 'task_version': state['task_version'], 'draft_sha256': config['draft']['sha256']}
    write_json(directory / 'request.json', req)
    # The dispatch reservation is durable before any hook is started.
    state['inflight_hook'] = label; save(run, state)
    before = tree_hash(project)
    submission_before = tree_hash(submission) if submission else None
    remaining = config['budget']['total_wall_seconds'] - (time.time() - state['created_epoch'])
    require(remaining > 0, 'total wall budget exhausted before hook')
    timeout = min(config['budget']['command_timeout_seconds'], remaining)
    receipt = command(config['hooks'][name]['argv'], {'request': directory / 'request.json', 'response': directory / 'response.json',
                      'workspace': directory, 'project': project, 'submission': submission or '', 'timeout': timeout}, directory,
                      timeout, directory / 'execution.json', config.get('env_allowlist', []))
    seal_files(run, state, [p.relative_to(run).as_posix() for p in directory.iterdir() if p.is_file()])
    require(tree_hash(project) == before and (not submission or tree_hash(submission) == submission_before), 'hook mutated immutable input/project')
    require(receipt['exit_code'] == 0 and not receipt['timed_out'], f'{name} hook infrastructure failure; see execution receipt')
    response = read_json(safe_path(directory, 'response.json'))
    require(response.get('status') == 'ok' and type(response.get('passed')) is bool and isinstance(response.get('issues'), list), f'{name} hook response invalid')
    if name == 'score':
        score, maximum = response.get('score'), response.get('max_score')
        require(type(score) in (int, float) and type(maximum) in (int, float) and math.isfinite(score) and math.isfinite(maximum) and maximum > 0 and 0 <= score <= maximum, 'score bounds invalid')
    else:
        require(isinstance(response.get('checks'), list) and response['checks'], 'validate must report executed checks')
    state.pop('inflight_hook', None); save(run, state)
    return directory.relative_to(run).as_posix() + '/response.json', response


def project_evidence_aliases(run, state):
    current = state['rounds'][-1]
    manifest = read_json(safe_path(run, current['manifest']))
    return {relative: current['project'] + '/' + relative for relative in manifest}


def audit_compliance(response, state, run, allow_project_aliases=True):
    audit = response.get('draft_compliance')
    require(isinstance(audit, dict) and nonempty(audit.get('summary')), 'judge must return explicit draft_compliance audit')
    rows = audit.get('requirements')
    require(isinstance(rows, list) and all(isinstance(x, dict) for x in rows), 'judge requirement audit missing')
    expected = {x['id'] for x in state['draft_requirements']}
    ids = [x.get('id') for x in rows]
    require(all(isinstance(x, str) for x in ids) and set(ids) == expected and len(ids) == len(expected), 'judge must audit every frozen draft requirement once')
    allowed = ('conformant', 'implementation_defect', 'deviation', 'uncertain')
    require(audit.get('status') in allowed and all(x.get('status') in allowed and isinstance(x.get('evidence'), list) and x['evidence'] and all(nonempty(p) for p in x['evidence']) for x in rows), 'judge audit must include statuses and evidence locators')
    aliases = project_evidence_aliases(run, state) if allow_project_aliases else {}
    resolved = json.loads(json.dumps(audit))
    resolutions = []
    for row, resolved_row in zip(rows, resolved['requirements']):
        resolved_row['evidence'] = []
        for locator in row['evidence']:
            raw, separator, fragment = locator.partition('#')
            path = Path(raw)
            if path.is_absolute():
                try: raw = path.relative_to(run).as_posix()
                except ValueError as exc: raise EvidenceLocatorError('judge evidence must refer to provided run artifacts') from exc
            elif raw in aliases:
                # Exact manifest keys only: never infer a file by basename or search other rounds.
                raw = aliases[raw]
            try:
                safe_path(run, raw)
            except ContractError as exc:
                raise EvidenceLocatorError(str(exc)) from exc
            canonical = raw + (separator + fragment if separator else '')
            resolved_row['evidence'].append(canonical)
            resolutions.append({'supplied': locator, 'resolved': canonical})
    conforms = audit['status'] == 'conformant' and all(x['status'] == 'conformant' for x in rows)
    repairable = audit['status'] in ('conformant', 'implementation_defect') and all(x['status'] in ('conformant', 'implementation_defect') for x in rows)
    return conforms, repairable, {'draft_compliance': resolved, 'evidence_aliases': aliases, 'locator_resolutions': resolutions,
                                'semantic_validation': 'not_established_by_file_resolution'}


def apply_judge_response(run, state, config, job, response):
    """Only local validation/state transitions; never dispatches hooks or model calls."""
    current = state['rounds'][-1]
    compliant, repairable, audit = audit_compliance(response, state, run)
    audit_path = job['workspace'] + '/resolved-audit.json'
    require(not (run / audit_path).exists(), 'resolved judge audit already exists')
    audit['source_response_sha256'] = job['response_sha256']
    write_json(run / audit_path, audit)
    seal_files(run, state, [audit_path])
    current['judge'] = response; current['judge_job'] = job['job_id']; current['resolved_audit'] = audit_path
    decision = response.get('decision')
    require(decision in ('accept', 'repair_recipe', 'needs_lead_decision', 'infrastructure_error'), 'unknown judge decision')
    require(nonempty(response.get('reason')) and isinstance(response.get('issues'), list), 'judge reason/issues required')
    if decision == 'infrastructure_error':
        finish(run, state, config, 'infrastructure_error', response['reason'])
    elif decision == 'needs_lead_decision' or not repairable or response.get('repair_kind') == 'scientific_change':
        finish(run, state, config, 'needs_lead_decision', response['reason'])
    elif decision == 'accept':
        require(compliant and current.get('validation_passed') is True, 'judge cannot accept draft defects or failing validation controls')
        finish(run, state, config, 'promotion_pending' if state['revisions'] else 'reviewed_no_change', response['reason'])
    else:
        files = response.get('repair_files')
        require(response.get('proposed_repair_conformant') is True and response.get('repair_kind') == 'implementation_only' and isinstance(files, list) and files and all(isinstance(p, str) for p in files), 'repair must identify implementation-only files')
        if not set(files) <= set(config['repair_allowlist']):
            finish(run, state, config, 'needs_lead_decision', 'judge requested files outside preauthorized repair allowlist')
        elif state['revisions'] >= config['budget']['max_revisions']:
            finish(run, state, config, 'revision_limit', 'bounded revision limit reached')
        else:
            state['phase'] = 'reviser'


def finish(run, state, config, outcome, reason):
    state['outcome'] = outcome
    result = {'outcome': outcome, 'reason': reason, 'task_id': state['task_id'], 'task_version': state['task_version'],
              'draft_sha256': config['draft']['sha256'], 'family_id': state['family_id'], 'revisions': state['revisions'],
              'candidate_project': state['rounds'][-1]['project'], 'candidate_manifest': state['rounds'][-1]['manifest'],
              'promotion': 'requires_lead_review_new_version_and_family_rebinding' if state['revisions'] else 'no_source_change',
              'scientific_review': 'pending', 'strong_model_discrimination': 'pending', 'run_scope': 'development'}
    state['candidate_result'] = result
    write_json(run / 'cycle-outcome.json', result)
    seal_files(run, state, ['cycle-outcome.json'])
    state['phase'] = 'distiller'; state['status'] = 'ready'; save(run, state)


def process_response(run, state, config, job, response_path):
    workspace = run / job['workspace']
    require(sha256_file(workspace / 'request.json') == job['request_sha256'], 'job request changed')
    response = read_json(Path(response_path))
    require(response.get('job_id') == job['job_id'], 'response job_id mismatch')
    require(response.get('status') in ('ok', 'infrastructure_error'), 'model response status invalid')
    # Save a receipt without overwriting the original response or submission.
    accepted = workspace / 'accepted-response.json'
    require(not accepted.exists(), 'response already consumed')
    write_json(accepted, response)
    seal_files(run, state, [accepted.relative_to(run).as_posix()])
    job.update(state='consumed', response_sha256=sha256_file(accepted), completed_at=now())
    state['active_job'] = None
    state['processing_job'] = job['job_id']
    state['status'] = 'ready'
    save(run, state)
    if response['status'] == 'infrastructure_error':
        state['status'] = 'infrastructure_error'; state['outcome'] = 'adapter_reported_infrastructure_error'; state.pop('processing_job', None); save(run, state); return
    current = state['rounds'][-1]
    project = run / current['project']
    role = job['role']
    if role == 'solver':
        require(response.get('submission_dir') == 'submission', 'solver must return workspace submission directory')
        req = read_json(workspace / 'request.json')
        require(tree_hash(workspace / 'public') == req['public_manifest'], 'solver changed public inputs')
        manifest = tree_hash(workspace / 'submission')
        require(bool(manifest), 'empty solver submission')
        require(sum((workspace/'submission'/p).stat().st_size for p in manifest) <= config.get('max_submission_bytes', 32 * 1024 * 1024), 'submission exceeds configured byte limit')
        base = f'rounds/r{state["round"]:03d}/trial-{len(current["trials"])+1:03d}'
        copy_tree(workspace / 'submission', run / base / 'submission')
        write_json(run / base / 'submission-manifest.json', manifest)
        seal_files(run, state, [base + '/submission-manifest.json'])
        trial = {'job_id': job['job_id'], 'submission': base+'/submission', 'manifest': base+'/submission-manifest.json'}
        score_path, score = hook(run, state, config, 'score', project, run / trial['submission'], f'r{state["round"]:03d}-t{len(current["trials"])+1:03d}-score')
        trial.update(score=score_path, passed=score['passed']); current['trials'].append(trial)
        if len(current['trials']) < config['budget']['trials_per_round']:
            state['phase'] = 'solver'
        else:
            if 'validation' not in current:
                path, result = hook(run, state, config, 'validate', project, None, f'r{state["round"]:03d}-validate')
                current.update(validation=path, validation_passed=result['passed'])
            state['phase'] = 'judge'
    elif role == 'judge':
        apply_judge_response(run, state, config, job, response)
    elif role == 'reviser':
        require(response.get('draft_compliant') is True and nonempty(response.get('summary')), 'reviser must state draft conformity with explanation')
        before = read_json(run / current['manifest']); after = tree_hash(workspace / 'candidate')
        require(set(before) == set(after), 'repair cannot add or delete project files')
        changed = sorted(p for p in before if before[p] != after[p])
        require(changed and set(changed) <= set(current['judge']['repair_files']), 'repair touched unapproved files or made no change')
        require(isinstance(response.get('changed_files'), list) and set(response['changed_files']) == set(changed), 'reported changes differ from actual file hashes')
        candidate = workspace / 'candidate'
        repair_manifest = job['workspace'] + '/repair-manifest.json'
        write_json(run / repair_manifest, {'job_id': job['job_id'], 'draft_sha256': config['draft']['sha256'],
                   'changes': [{'path': p, 'before_sha256': before[p], 'after_sha256': after[p]} for p in changed],
                   'acceptance': 'pending unchanged controls and fresh solver'})
        seal_files(run, state, [repair_manifest])
        current['repair_manifest'] = repair_manifest
        validation_path, validation = hook(run, state, config, 'validate', candidate, None, f'revision-{state["revisions"]+1:03d}-validate')
        if not validation['passed']:
            current['rejected_revision_validation'] = validation_path
            finish(run, state, config, 'revision_rejected', 'candidate failed actual unchanged validation controls')
        else:
            revision = state['revisions'] + 1
            relative = f'snapshots/r{revision:03d}'
            copy_tree(candidate, run / relative / 'project')
            write_json(run / relative / 'manifest.json', after)
            seal_files(run, state, [relative + '/manifest.json'])
            rescored = []
            for index, trial in enumerate(current['trials']):
                score_path, score = hook(run, state, config, 'score', run / relative / 'project', run / trial['submission'], f'revision-{revision:03d}-rescore-{index+1:03d}')
                rescored.append({'submission': trial['submission'], 'original_score': trial['score'], 'score': score_path, 'passed': score['passed'], 'new_solver_attempt': False})
            state['revisions'] = revision; state['round'] = revision
            state['rounds'].append({'round': revision, 'project': relative+'/project', 'manifest': relative+'/manifest.json', 'trials': [],
                                    'validation': validation_path, 'validation_passed': True, 'rescored': rescored, 'changed_files': changed})
            state['phase'] = 'solver'
    else:
        candidate = response.get('candidate')
        require(isinstance(candidate, dict), 'distiller candidate missing')
        for key, expected in [('task_id',state['task_id']),('task_version',state['task_version']),('family_id',state['family_id']),('draft_sha256',config['draft']['sha256'])]:
            require(candidate.get(key) == expected, 'experience card identity mismatch')
        require(candidate.get('source_scope') == 'development' and candidate.get('audience') == 'authoring_only', 'experience must remain development authoring-only')
        retest = candidate.get('retest', {})
        performed, retest_outcome = actual_retest(state)
        require(retest.get('performed') == performed, 'experience retest claim differs from actual loop')
        require(retest.get('outcome') == retest_outcome, 'experience retest outcome differs from actual fresh solver results')
        if candidate.get('status') == 'verified':
            require(performed and state['outcome'] == 'promotion_pending' and state['rounds'][-1].get('validation_passed') is True and all(t['passed'] for t in state['rounds'][-1]['trials']) and retest.get('outcome') == 'passed', 'verified experience requires successful actual post-repair review and fresh passing trials')
        from experience_library import add_card
        receipt = add_card(Path(state['campaign_root']) / config['experience']['library'], candidate, run)
        write_json(run / 'experience-receipt.json', receipt)
        seal_files(run, state, ['experience-receipt.json'])
        state['experience_receipt'] = receipt; state['status'] = 'complete'; state['phase'] = 'done'
    state.pop('processing_job', None)
    save(run, state)


def advance(run_dir):
    run = Path(run_dir).resolve()
    with state_lock(run):
        run, state, config = load(run)
        try:
            verify_frozen(run, state, config)
            if state['status'] in TERMINAL:
                return state
            if state.get('inflight_hook') or state.get('processing_job'):
                state['status'] = 'needs_reconciliation'; state['outcome'] = 'interrupted_response_processing_or_hook'; save(run, state); return state
            if time.time() - state['created_epoch'] >= config['budget']['total_wall_seconds']:
                state['status'] = 'wall_budget_exhausted'; save(run, state); return state
            if not state['active_job']:
                new_job(run, state, config, state['phase'])
                if not state['active_job']:
                    return state
            job = next(j for j in state['jobs'] if j['job_id'] == state['active_job'])
            workspace = run / job['workspace']
            adapter = config['adapters'][job['role']]
            if job['state'] == 'dispatched':
                state['status'] = 'needs_reconciliation'; state['outcome'] = 'interrupted_model_call'; save(run, state); return state
            if adapter['mode'] == 'queue':
                state['status'] = 'awaiting_response'; save(run, state); return state
            job['state'] = 'dispatched'; job['dispatched_at'] = now(); state['status'] = 'executing'; save(run, state)
            require(sha256_file(workspace / 'request.json') == job['request_sha256'], 'job request changed before dispatch')
            req = read_json(workspace / 'request.json')
            replacements = {'request': workspace/'request.json', 'response': workspace/'response.json', 'workspace': workspace,
                            'project': req.get('project', workspace/'public'), 'submission': workspace/'submission'}
            remaining = config['budget']['total_wall_seconds'] - (time.time()-state['created_epoch'])
            timeout = min(config['budget']['command_timeout_seconds'], remaining)
            require(timeout > 0, 'wall budget exhausted before model dispatch')
            replacements['timeout'] = timeout
            receipt = command(adapter['argv'], replacements, workspace, timeout, workspace/'execution.json', config.get('env_allowlist', []))
            seal_files(run, state, [job['workspace'] + '/' + p for p in ('execution.json', 'execution.stdout.txt', 'execution.stderr.txt')])
            job['execution_sha256'] = sha256_file(workspace/'execution.json')
            if receipt['exit_code'] != 0 or receipt['timed_out']:
                state['status'] = 'infrastructure_error'; state['outcome'] = 'adapter_execution_failed'; save(run,state); return state
            verify_frozen(run, state, config)
            process_response(run, state, config, job, safe_path(workspace, 'response.json'))
        except (ContractError, OSError, ValueError, TypeError, KeyError) as exc:
            state['status'] = 'needs_lead_decision'; state['error'] = str(exc); save(run, state)
        return state


def submit(run_dir, job_id, response_path):
    run = Path(run_dir).resolve()
    with state_lock(run):
        run, state, config = load(run)
        require(state.get('active_job') == job_id, 'no matching pending job')
        job = next(j for j in state['jobs'] if j['job_id'] == job_id)
        require(job['state'] in ('prepared', 'dispatched'), 'job is already consumed')
        verify_frozen(run, state, config)
        process_response(run, state, config, job, Path(response_path))
        return state


def reconcile_judge(run_dir, job_id, reason):
    """Revalidate one sealed judge after a reproducible legacy locator-only failure.

    This does not rerun a model, hook, response import, or candidate modification.
    Unknown dispatches and partially applied judge decisions remain unrecoverable here.
    """
    run = Path(run_dir).resolve()
    with state_lock(run):
        run, state, config = load(run)
        require(nonempty(reason), 'reconciliation requires a recorded lead reason')
        verify_frozen(run, state, config)
        require(state['status'] in ('needs_lead_decision', 'needs_reconciliation') and
                state.get('processing_job') == job_id and state.get('active_job') is None and
                state.get('phase') == 'judge' and not state.get('inflight_hook'), 'only an interrupted consumed judge response is eligible')
        require(not state.get('reconciliation_attempt'), 'previous reconciliation attempt requires manual review')
        require(state['jobs'] and state['jobs'][-1]['job_id'] == job_id, 'later jobs prevent judge reconciliation')
        job = state['jobs'][-1]
        require(job['role'] == 'judge' and job['state'] == 'consumed', 'judge must already be consumed; no new call is allowed')
        current = state['rounds'][-1]
        require(current.get('judge_job') != job_id and not current.get('resolved_audit') and
                state.get('outcome') is None and not (run/'cycle-outcome.json').exists(), 'judge already applied a decision or downstream action')
        require(state['round'] == current['round'], 'round mismatch')
        workspace = run / job['workspace']
        request = read_json(safe_path(workspace, 'request.json'))
        require(request.get('round') == state['round'] and request.get('role') == 'judge' and
                request.get('project') == str(run/current['project']), 'judge request is not bound to the current frozen project')
        accepted_relative = job['workspace'] + '/accepted-response.json'
        accepted = safe_path(run, accepted_relative)
        require(state.get('immutable_evidence', {}).get(accepted_relative) == job.get('response_sha256') == sha256_file(accepted), 'judge response must already be sealed')
        require(sha256_file(workspace/'request.json') == job['request_sha256'], 'judge request hash changed')
        response = read_json(accepted)
        require(response.get('job_id') == job_id and response.get('status') == 'ok', 'sealed judge identity/status mismatch')
        # Reproduce precisely the old failure. Structural/semantic errors and unknown
        # interruptions are not safely recoverable through this command.
        try:
            audit_compliance(response, state, run, allow_project_aliases=False)
        except EvidenceLocatorError as exc:
            require(str(exc) == state.get('error'), 'original locator failure does not match the sealed response')
        else:
            raise ContractError('response has no reproducible legacy evidence-locator failure')
        audit_compliance(response, state, run)  # Must now resolve using only exact frozen aliases.
        recovery = 'reconciliations/' + uuid.uuid4().hex
        directory = run / recovery
        directory.mkdir(parents=True)
        shutil.copyfile(run/'state.json', directory/'state-before.json')
        receipt = {'schema_version': 1, 'job_id': job_id, 'reason': reason, 'created_at': now(),
                   'operation': 'revalidate_sealed_judge_locator_only', 'original_error': state['error'],
                   'state_before_sha256': sha256_file(directory/'state-before.json'),
                   'accepted_response_sha256': sha256_file(accepted), 'request_sha256': job['request_sha256'],
                   'engine_sha256': sha256_file(Path(__file__).resolve()),
                   'model_calls_reserved_before': state['model_calls_reserved'], 'new_model_calls': 0, 'new_hooks': 0,
                   'alias_policy': 'exact current frozen project manifest only'}
        write_json(directory/'request.json', receipt)
        seal_files(run, state, [recovery+'/state-before.json', recovery+'/request.json'])
        state['reconciliation_attempt'] = recovery; save(run, state)
        try:
            apply_judge_response(run, state, config, job, response)
            require(sha256_file(accepted) == receipt['accepted_response_sha256'], 'original judge response changed')
            require(state['model_calls_reserved'] == receipt['model_calls_reserved_before'], 'reconciliation changed model budget')
            state.pop('processing_job', None); state.pop('error', None); state.pop('reconciliation_attempt', None)
            state['status'] = 'ready'
            receipt.update(completed_at=now(), status='applied', outcome=state.get('outcome'), next_phase=state['phase'],
                           model_calls_reserved_after=state['model_calls_reserved'])
        except (ContractError, OSError, ValueError, TypeError, KeyError) as exc:
            state['status'] = 'needs_reconciliation'; state['error'] = str(exc)
            receipt.update(completed_at=now(), status='failed', error=str(exc))
        write_json(directory/'result.json', receipt)
        seal_files(run, state, [recovery+'/result.json'])
        state.setdefault('reconciliations', []).append(recovery+'/result.json')
        save(run, state)
        return state


def run_loop(campaign, config_path, run_dir):
    start(campaign, config_path, run_dir)
    while True:
        state = advance(run_dir)
        if state['status'] in TERMINAL or state['status'] == 'awaiting_response':
            return state


def summary(state, run_dir):
    job = next((j for j in state['jobs'] if j['job_id'] == state.get('active_job')), None)
    return {'run_dir': str(Path(run_dir).resolve()), 'status': state['status'], 'phase': state['phase'], 'outcome': state.get('outcome'),
            'model_calls_reserved': state['model_calls_reserved'], 'revisions': state['revisions'],
            'pending_job': ({'job_id': job['job_id'], 'role': job['role'], 'request': str(Path(run_dir).resolve()/job['workspace']/'request.json')} if job else None),
            'error': state.get('error'), 'scientific_validity': 'not_established', 'strong_model_discrimination': 'not_established'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for name in ('start', 'run'):
        p = sub.add_parser(name); p.add_argument('--campaign', type=Path, required=True); p.add_argument('--config', required=True); p.add_argument('--run-dir', type=Path, required=True)
    for name in ('advance', 'status', 'submit', 'reconcile'):
        p = sub.add_parser(name); p.add_argument('--run-dir', type=Path, required=True)
        if name == 'submit':
            p.add_argument('--job-id', required=True); p.add_argument('--response', type=Path, required=True)
        elif name == 'reconcile':
            p.add_argument('--job-id', required=True); p.add_argument('--reason', required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == 'start': state = start(args.campaign,args.config,args.run_dir)
        elif args.action == 'run': state = run_loop(args.campaign,args.config,args.run_dir)
        elif args.action == 'advance': state = advance(args.run_dir)
        elif args.action == 'submit': state = submit(args.run_dir,args.job_id,args.response)
        elif args.action == 'reconcile': state = reconcile_judge(args.run_dir,args.job_id,args.reason)
        else: _,state,_ = load(args.run_dir)
        print(json.dumps(summary(state,args.run_dir),ensure_ascii=False,indent=2))
        return 0 if state['status'] in ('ready','awaiting_response','complete') else 1
    except (ContractError,OSError,ValueError,TypeError,KeyError) as exc:
        print(json.dumps({'ok':False,'error':str(exc)},ensure_ascii=False),file=sys.stderr);return 2


if __name__ == '__main__':
    sys.exit(main())
