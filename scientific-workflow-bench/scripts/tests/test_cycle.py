"""Observable development-loop controls; adapters below are explicit test doubles."""
from __future__ import annotations

import copy
import contextlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from check_project import ContractError, sha256_file
from run_cycle import start, advance, run_loop, submit, load, write_json, tree_hash, audit_compliance, reconcile_judge
from test_family import build_family


ADAPTER = r'''import json,sys
from pathlib import Path
r=json.loads(Path(sys.argv[1]).read_text()); role=r['role']; out={'job_id':r['job_id'],'status':'ok'}
if role=='solver':
 p=Path(r['workspace'])/'submission';p.mkdir(exist_ok=True);(p/'answer.json').write_text('{"unit":"equivalent","value":4}\n')
 out.update(submission_dir='submission',summary='Explicit software test double, not a model.')
elif role=='judge':
 good=json.loads((Path(r['run_root'])/r['baseline_validation']).read_text())['passed']
 status='conformant' if good else 'implementation_defect'
 out.update(decision='accept' if good else 'repair_recipe',repair_kind='implementation_only',repair_files=[] if good else ['private/scorer.py'],proposed_repair_conformant=True,reason='Actual fixture control result',issues=[] if good else ['Equivalent representation rejected'],draft_compliance={'status':status,'summary':'Scientific contract unchanged; implementation status separately shown','requirements':[{'id':x['id'],'status':status,'evidence':[r['draft'],str(Path(r['run_root'])/r['baseline_validation'])]} for x in r['draft_requirements']]})
elif role=='reviser':
 (Path(r['project'])/'private/scorer.py').write_text('fixed\n')
 out.update(summary='Fixed only implementation test marker',changed_files=['private/scorer.py'],draft_compliant=True)
else:
 ev=[{'id':'e'+str(i),'path':x['path'],'sha256':x['sha256']} for i,x in enumerate(r['evidence_options'])]
 did=next(x['id'] for x in ev if x['sha256']==r['draft_sha256']); ids=[x['id'] for x in ev]
 performed=r['retest_performed']
 out['candidate']={'schema_version':1,'task_id':r['task_id'],'task_version':r['task_version'],'family_id':r['family_id'],'draft_sha256':r['draft_sha256'],'source_scope':'development','audience':'authoring_only','status':'verified' if performed and r['outcome']['outcome']=='promotion_pending' else 'unverified','tags':['equivalence'],'findings':[{'summary':'Test double demonstrates frozen-contract implementation repair','evidence_ids':ids}],'actions':[{'summary':'Repair only the preauthorized private scorer','evidence_ids':ids}] if performed else [],'retest':{'performed':performed,'outcome':'passed' if performed else 'not_run','evidence_ids':ids if performed else []},'limitations':['Synthetic software control, not a real model or scientific observation.'],'evidence':ev}
Path(sys.argv[2]).write_text(json.dumps(out))
'''
HOOK = r'''import json,sys
from pathlib import Path
r=json.loads(Path(sys.argv[1]).read_text()); good=(Path(r['project'])/'private/scorer.py').read_text()=='fixed\n'
out={'status':'ok','passed':good,'issues':[] if good else ['Equivalent representation rejected']}
if r['role']=='score':out.update(score=10 if good else 0,max_score=10)
else:out.update(checks=['equivalent accepted','targeted error rejected'])
Path(sys.argv[2]).write_text(json.dumps(out))
'''


def build_cycle_fixture(root, mode='command'):
    root = Path(root)
    family = build_family(root)
    project = root/'tasks/L01'
    (project/'private/scorer.py').write_text('broken\n')
    (project/'private/validate.py').write_text('# Frozen control implementation for test double hook\n')
    task = json.loads((project/'task.json').read_text())
    task['rubric'] = [{'id':'r1','requirement':'Equivalent units accepted'}]
    task['public_files'][0]['sha256'] = sha256_file(project/'public/instruction.md')
    write_json(project/'task.json',task)
    family['parent']['task_json']['sha256']=sha256_file(project/'task.json')
    for child in family['children']:
        path=root/child['task_json']['path']; t=json.loads(path.read_text())
        t['parent_workflow']['task_json_sha256']=family['parent']['task_json']['sha256']
        write_json(path,t); child['task_json']['sha256']=sha256_file(path)
    write_json(root/'workflow-family.json',family)
    draft=family['parent']['design_record']
    authority=root/'control/authority.md';authority.write_text('Lead permits private/scorer.py implementation fixes only. No scientific changes.\n')
    compliance={'draft_sha256':draft['sha256'],'task_id':'L01','task_version':'0.1.0','status':'approved','reviewed_by':'fixture-lead','requirements':[{'id':'D1','draft_locator':'test synthetic design','operation_ids':['prepare','infer','interpret'],'rubric_ids':['r1'],'artifact_paths':['public/instruction.md','private/scorer.py']}]}
    write_json(root/'control/compliance.json',compliance)
    adapter=root/'adapter.py';adapter.write_text(ADAPTER)
    hook=root/'hook.py';hook.write_text(HOOK)
    config={'schema_version':1,'project':'tasks/L01','task_id':'L01','task_version':'0.1.0','split':'train','lifecycle':'development','family':{'path':'workflow-family.json','sha256':sha256_file(root/'workflow-family.json'),'level':'build'},'draft':draft,'compliance':{'path':'control/compliance.json','sha256':sha256_file(root/'control/compliance.json')},'authority':{'path':'control/authority.md','sha256':sha256_file(authority)},'snapshot_files':['task.json','public/instruction.md','public/input/train/raw.txt','private/scorer.py','private/validate.py'],'repair_allowlist':['private/scorer.py'],'budget':{'max_model_calls':6,'max_revisions':1,'trials_per_round':1,'command_timeout_seconds':5,'total_wall_seconds':90},'adapters':{role:{'mode':mode,'model_id':'explicit-test-double','argv':[sys.executable,str(adapter),'{request}','{response}']} for role in ['solver','judge','reviser','distiller']},'hooks':{name:{'argv':[sys.executable,str(hook),'{request}','{response}'],**({'locked_files':['private/validate.py']} if name=='validate' else {})} for name in ['score','validate']},'experience':{'library':'authoring-library','query':'equivalence','tags':['equivalence'],'limit':5}}
    write_json(root/'cycle.json',config)
    return config


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'campaign';self.config=build_cycle_fixture(self.root)
        self.run=Path(self.temp.name)/'run'

    def save_config(self):
        write_json(self.root/'cycle.json',self.config)

    def begin(self):
        self.save_config();return start(self.root,'cycle.json',self.run)

    def test_actual_six_stage_test_double_loop_and_frozen_rescore(self):
        before=tree_hash(self.root/'tasks/L01')
        state=run_loop(self.root,'cycle.json',self.run)
        self.assertEqual(state['status'],'complete',state)
        self.assertEqual(state['model_calls_reserved'],6)
        self.assertEqual(state['outcome'],'promotion_pending')
        self.assertEqual(state['revisions'],1)
        self.assertEqual(tree_hash(self.root/'tasks/L01'),before)
        self.assertFalse(state['rounds'][0]['trials'][0]['passed'])
        self.assertTrue(state['rounds'][1]['rescored'][0]['passed'])
        self.assertFalse(state['rounds'][1]['rescored'][0]['new_solver_attempt'])
        self.assertTrue(state['rounds'][1]['trials'][0]['passed'])
        solver_jobs=[j for j in state['jobs'] if j['role']=='solver']
        self.assertEqual(len(solver_jobs),2)
        self.assertNotEqual(solver_jobs[0]['workspace'],solver_jobs[1]['workspace'])
        self.assertTrue((self.run/'experience-receipt.json').is_file())
        judge=state['rounds'][0]['judge'];self.assertEqual(judge['draft_compliance']['status'],'implementation_defect')

    def test_command_call_budget_does_not_dispatch_extra_role(self):
        self.config['budget']['max_model_calls']=2;self.save_config()
        state=run_loop(self.root,'cycle.json',self.run)
        self.assertEqual(state['status'],'budget_exhausted')
        self.assertEqual(state['model_calls_reserved'],2)
        self.assertEqual([j['role'] for j in state['jobs']],['solver','judge'])
        self.assertEqual(advance(self.run)['model_calls_reserved'],2)

    def test_resume_never_repeats_unknown_dispatched_model(self):
        self.config['adapters']['solver']['mode']='queue';self.begin();state=advance(self.run)
        state['jobs'][0]['state']='dispatched';write_json(self.run/'state.json',state)
        result=advance(self.run)
        self.assertEqual(result['status'],'needs_reconciliation')
        self.assertEqual(result['model_calls_reserved'],1)

    def test_interrupted_response_requires_reconciliation(self):
        self.begin();state=load(self.run)[1];state['processing_job']='prior-job';write_json(self.run/'state.json',state)
        result=advance(self.run);self.assertEqual(result['status'],'needs_reconciliation')
        self.assertEqual(result['model_calls_reserved'],0)

    def test_queue_reservation_idempotent_and_solver_context_public_only(self):
        self.config['adapters']['solver']['mode']='queue';self.begin();a=advance(self.run);b=advance(self.run)
        self.assertEqual(a['active_job'],b['active_job']);self.assertEqual(b['model_calls_reserved'],1)
        job=b['jobs'][0];req=json.loads((self.run/job['workspace']/'request.json').read_text())
        for forbidden in ('draft','project','authoring_experience','run_root','source_project'):
            self.assertNotIn(forbidden,req)
        self.assertEqual(set(tree_hash(self.run/job['workspace']/'public')),{'instruction.md','input/train/raw.txt'})

    def test_queue_response_import_runs_real_hook_and_prevents_replay(self):
        self.config['adapters']['solver']['mode']='queue';self.begin();state=advance(self.run)
        job=state['jobs'][0];workspace=self.run/job['workspace']
        (workspace/'submission/answer.txt').write_text('A software test answer')
        path=self.root/'reply.json';write_json(path,{'job_id':job['job_id'],'status':'ok','submission_dir':'submission','summary':'test'})
        state=submit(self.run,job['job_id'],path)
        self.assertEqual(state['phase'],'judge');self.assertFalse(state['rounds'][0]['trials'][0]['passed'])
        with self.assertRaises(ContractError):submit(self.run,job['job_id'],path)

    def test_preexisting_output_refused(self):
        self.begin()
        with self.assertRaises(ContractError):start(self.root,'cycle.json',self.run)

    def test_noncanonical_input_config_is_accepted_and_source_locked(self):
        (self.root/'cycle.json').write_text(json.dumps(self.config,separators=(',',':')))
        start(self.root,'cycle.json',self.run);load(self.run)
        (self.root/'cycle.json').write_text(json.dumps(self.config,indent=4))
        result=advance(self.run);self.assertEqual(result['status'],'needs_lead_decision')
        self.assertEqual(result['model_calls_reserved'],0)

    def test_frozen_draft_change_blocks_before_call(self):
        self.begin();(self.root/self.config['draft']['path']).write_text('Changed scope')
        state=advance(self.run);self.assertEqual(state['status'],'needs_lead_decision');self.assertEqual(state['model_calls_reserved'],0)

    def test_snapshot_source_change_blocks_before_call(self):
        self.begin();(self.root/'tasks/L01/private/scorer.py').write_text('fixed\n')
        state=advance(self.run);self.assertEqual(state['status'],'needs_lead_decision')

    def test_hook_controls_cannot_be_repair_targets(self):
        self.config['repair_allowlist'].append('private/validate.py');self.save_config()
        with self.assertRaises(ContractError):start(self.root,'cycle.json',self.run)
        self.assertFalse(self.run.exists())

    def test_public_contract_cannot_be_repair_target(self):
        self.config['repair_allowlist'].append('public/instruction.md');self.save_config()
        with self.assertRaises(ContractError):start(self.root,'cycle.json',self.run)

    def test_snapshot_traversal_refused(self):
        self.config['snapshot_files'].append('../L01/task.json');self.save_config()
        with self.assertRaises(ContractError):start(self.root,'cycle.json',self.run)

    def test_final_blind_lifecycle_refused(self):
        self.config['lifecycle']='confirmation';self.save_config()
        with self.assertRaises(ContractError):start(self.root,'cycle.json',self.run)

    def test_timeout_records_failure_and_cannot_respend(self):
        self.config['budget']['command_timeout_seconds']=1
        self.config['adapters']['solver']['argv']=[sys.executable,'-c','import time;time.sleep(30)']
        self.save_config();began=time.monotonic();state=run_loop(self.root,'cycle.json',self.run)
        self.assertLess(time.monotonic()-began,5)
        self.assertEqual(state['status'],'infrastructure_error');self.assertEqual(state['model_calls_reserved'],1)
        receipt=json.loads((self.run/state['jobs'][0]['workspace']/'execution.json').read_text())
        self.assertTrue(receipt['timed_out']);self.assertEqual(advance(self.run)['model_calls_reserved'],1)

    def test_unauthorized_candidate_edit_not_accepted(self):
        adapter=self.root/'adapter.py';s=adapter.read_text();s=s.replace("out.update(summary='Fixed only implementation test marker'", "(Path(r['project'])/'task.json').write_text('{}')\n out.update(summary='Fixed only implementation test marker'")
        adapter.write_text(s);state=run_loop(self.root,'cycle.json',self.run)
        self.assertEqual(state['status'],'needs_lead_decision');self.assertEqual(state['revisions'],0)
        self.assertIn('unapproved',state['error'])

    def test_failed_actual_control_keeps_previous_snapshot(self):
        adapter=self.root/'adapter.py';adapter.write_text(adapter.read_text().replace("write_text('fixed\\n')", "write_text('still-broken\\n')"))
        state=run_loop(self.root,'cycle.json',self.run)
        self.assertEqual(state['status'],'complete',state);self.assertEqual(state['outcome'],'revision_rejected');self.assertEqual(state['revisions'],0)
        self.assertEqual(len(state['rounds']),1)
        distiller=next(j for j in state['jobs'] if j['role']=='distiller')
        request=json.loads((self.run/distiller['workspace']/'request.json').read_text())
        paths={p['path'] for p in request['evidence_options']}
        self.assertIn(state['rounds'][0]['rejected_revision_validation'],paths)
        self.assertIn(state['rounds'][0]['repair_manifest'],paths)
        judge=next(j for j in state['jobs'] if j['role']=='judge')
        self.assertIn(judge['workspace']+'/accepted-response.json',paths)
        self.assertEqual(request['actual_retest_outcome'],'not_run')

    def test_changed_pending_request_not_dispatched(self):
        self.config['adapters']['solver']['mode']='queue';self.begin();state=advance(self.run)
        job=state['jobs'][0];(self.run/job['workspace']/'request.json').write_text('{}')
        # Queue import also verifies the immutable request before consuming response.
        path=self.root/'response.json';write_json(path,{'job_id':job['job_id'],'status':'infrastructure_error'})
        with self.assertRaises(ContractError):submit(self.run,job['job_id'],path)

    def test_experience_retrieved_but_not_given_to_solver(self):
        state=run_loop(self.root,'cycle.json',self.run);self.assertEqual(state['status'],'complete',state)
        second=Path(self.temp.name)/'second';start(self.root,'cycle.json',second)
        retrieval=json.loads((second/'experience-retrieval.json').read_text());self.assertEqual(len(retrieval['cards']),1)
        state=advance(second);state=advance(second)
        judge=next(j for j in state['jobs'] if j['role']=='judge')
        request=json.loads((second/judge['workspace']/'request.json').read_text())
        self.assertTrue(request['authoring_experience'])
        solver=state['jobs'][0];request=json.loads((second/solver['workspace']/'request.json').read_text())
        self.assertNotIn('authoring_experience',request)

    def test_original_family_change_prevents_next_call(self):
        self.begin();family_path=self.root/'workflow-family.json';family_path.write_text('{}')
        state=advance(self.run);self.assertEqual(state['status'],'needs_lead_decision');self.assertEqual(state['model_calls_reserved'],0)

    def test_advance_reads_latest_state_only_after_lock(self):
        self.begin()
        @contextlib.contextmanager
        def changed_before_lock(run):
            state=load(run)[1];state['status']='budget_exhausted';state['model_calls_reserved']=6
            write_json(run/'state.json',state)
            yield
        with patch('run_cycle.state_lock',changed_before_lock):
            state=advance(self.run)
        self.assertEqual(state['status'],'budget_exhausted')
        self.assertEqual(state['model_calls_reserved'],6)
        self.assertEqual(state['jobs'],[])

    def test_submit_reads_latest_state_only_after_lock(self):
        self.config['adapters']['solver']['mode']='queue';self.begin();state=advance(self.run)
        job=state['jobs'][0];reply=self.root/'reply.json'
        write_json(reply,{'job_id':job['job_id'],'status':'infrastructure_error'})
        @contextlib.contextmanager
        def changed_before_lock(run):
            current=load(run)[1];current['active_job']=None
            write_json(run/'state.json',current)
            yield
        with patch('run_cycle.state_lock',changed_before_lock):
            with self.assertRaisesRegex(ContractError,'no matching pending job'):
                submit(self.run,job['job_id'],reply)
        self.assertFalse((self.run/job['workspace']/'accepted-response.json').exists())

    def test_retrieval_receipt_cannot_silently_change(self):
        self.begin();write_json(self.run/'experience-retrieval.json',{'cards':[],'authoring_context':['tampered']})
        state=advance(self.run)
        self.assertEqual(state['status'],'needs_lead_decision')
        self.assertEqual(state['model_calls_reserved'],0)
        self.assertIn('completed evidence changed',state['error'])

    def test_completed_score_cannot_silently_change(self):
        self.begin();state=advance(self.run)
        score=self.run/state['rounds'][0]['trials'][0]['score']
        write_json(score,{'status':'ok','score':10,'max_score':10,'passed':True,'issues':[]})
        result=advance(self.run)
        self.assertEqual(result['status'],'needs_lead_decision')
        self.assertEqual(result['model_calls_reserved'],1)
        self.assertIn('completed evidence changed',result['error'])

    def test_round_manifest_cannot_hide_snapshot_rewrite(self):
        self.begin();state=load(self.run)[1];project=self.run/state['rounds'][0]['project']
        (project/'private/scorer.py').write_text('fixed\n')
        write_json(self.run/state['rounds'][0]['manifest'],tree_hash(project))
        result=advance(self.run)
        self.assertEqual(result['status'],'needs_lead_decision')
        self.assertEqual(result['model_calls_reserved'],0)

    def test_unverified_card_cannot_claim_failed_fresh_trial_passed(self):
        hook=self.root/'hook.py';hook.write_text(hook.read_text().replace('max_score=10)','max_score=10,passed=False)'))
        adapter=self.root/'adapter.py';adapter.write_text(adapter.read_text().replace("'status':'verified' if performed and r['outcome']['outcome']=='promotion_pending' else 'unverified'", "'status':'unverified'"))
        state=run_loop(self.root,'cycle.json',self.run)
        self.assertEqual(state['status'],'needs_lead_decision',state)
        self.assertIn('retest outcome differs',state['error'])
        distiller=next(j for j in state['jobs'] if j['role']=='distiller')
        req=json.loads((self.run/distiller['workspace']/'request.json').read_text())
        self.assertEqual(req['actual_retest_outcome'],'failed')
        self.assertFalse((self.run/'experience-receipt.json').exists())

    def test_timeout_placeholder_is_actual_dispatch_budget(self):
        self.config['adapters']['solver']['argv'].append('{timeout}')
        self.begin();state=advance(self.run);job=state['jobs'][0]
        receipt=json.loads((self.run/job['workspace']/'execution.json').read_text())
        self.assertEqual(float(receipt['argv'][-1]),receipt['timeout_seconds'])
        self.assertLessEqual(receipt['timeout_seconds'],self.config['budget']['command_timeout_seconds'])

    def stopped_legacy_judge(self, locator='public/instruction.md'):
        self.begin()
        for _ in range(4):state=advance(self.run)
        self.assertEqual(state['phase'],'judge')
        adapter=self.root/'adapter.py'
        adapter.write_text(adapter.read_text().replace("status='conformant' if good", "good=False\n status='conformant' if good").replace("'evidence':[r['draft'],", "'evidence':["+repr(locator)+","))
        def strict_old_audit(response,state,run,**kwargs):
            return audit_compliance(response,state,run,allow_project_aliases=False)
        with patch('run_cycle.audit_compliance',strict_old_audit):
            state=advance(self.run)
        self.assertEqual(state['status'],'needs_lead_decision',state)
        self.assertEqual(state['model_calls_reserved'],5)
        self.assertIsNotNone(state.get('processing_job'))
        return state

    def test_project_relative_evidence_has_exact_frozen_alias_and_resolved_receipt(self):
        adapter=self.root/'adapter.py';adapter.write_text(adapter.read_text().replace("'evidence':[r['draft'],", "'evidence':['public/instruction.md',"))
        self.begin();advance(self.run);state=advance(self.run)
        job=state['jobs'][-1];request=json.loads((self.run/job['workspace']/'request.json').read_text())
        self.assertEqual(request['evidence_aliases']['public/instruction.md'],'snapshots/r000/project/public/instruction.md')
        audit=json.loads((self.run/state['rounds'][0]['resolved_audit']).read_text())
        self.assertEqual(audit['draft_compliance']['requirements'][0]['evidence'][0],'snapshots/r000/project/public/instruction.md')
        original=json.loads((self.run/job['workspace']/'accepted-response.json').read_text())
        self.assertEqual(original['draft_compliance']['requirements'][0]['evidence'][0],'public/instruction.md')

    def test_reconcile_sealed_judge_without_new_call_and_keep_revision_limit(self):
        before=self.stopped_legacy_judge();job=before['jobs'][-1]
        original=(self.run/job['workspace']/'accepted-response.json').read_bytes()
        frozen_state=(self.run/'state.json').read_bytes()
        with patch('run_cycle.command',side_effect=AssertionError('reconcile cannot dispatch')):
            state=reconcile_judge(self.run,job['job_id'],'Lead approved exact locator-only restoration')
        self.assertEqual(state['model_calls_reserved'],5)
        self.assertEqual(state['outcome'],'revision_limit')
        self.assertEqual(state['revisions'],1)
        self.assertEqual(state['phase'],'distiller')
        self.assertEqual((self.run/job['workspace']/'accepted-response.json').read_bytes(),original)
        receipt_path=self.run/state['reconciliations'][0]
        self.assertEqual((receipt_path.parent/'state-before.json').read_bytes(),frozen_state)
        self.assertEqual(json.loads(receipt_path.read_text())['new_model_calls'],0)
        with self.assertRaises(ContractError):reconcile_judge(self.run,job['job_id'],'Replay prohibited')
        state=advance(self.run)
        self.assertEqual(state['status'],'complete',state)
        self.assertEqual(state['model_calls_reserved'],6)
        req=json.loads((self.run/state['jobs'][-1]['workspace']/'request.json').read_text())
        self.assertFalse(req['eligible_verified'])
        self.assertEqual(req['actual_retest_outcome'],'passed')

    def test_reconcile_refuses_any_downstream_judge_action(self):
        state=self.stopped_legacy_judge();job=state['jobs'][-1]
        state['rounds'][-1]['judge_job']=job['job_id'];write_json(self.run/'state.json',state)
        with self.assertRaisesRegex(ContractError,'already applied'):
            reconcile_judge(self.run,job['job_id'],'Do not replay downstream action')

    def test_reconcile_refuses_changed_or_unsealed_response(self):
        state=self.stopped_legacy_judge();job=state['jobs'][-1]
        relative=job['workspace']+'/accepted-response.json'
        state['immutable_evidence'].pop(relative);write_json(self.run/'state.json',state)
        with self.assertRaisesRegex(ContractError,'already be sealed'):
            reconcile_judge(self.run,job['job_id'],'Missing seal is not recoverable')

    def test_reconcile_does_not_guess_project_file_by_basename(self):
        state=self.stopped_legacy_judge(locator='instruction.md');job=state['jobs'][-1]
        with self.assertRaisesRegex(ContractError,'missing regular file'):
            reconcile_judge(self.run,job['job_id'],'Aliases must be exact')
        self.assertFalse((self.run/'reconciliations').exists())

    def test_reconcile_requires_reproducible_original_locator_error(self):
        state=self.stopped_legacy_judge();job=state['jobs'][-1]
        state['error']='unrelated infrastructure failure';write_json(self.run/'state.json',state)
        with self.assertRaisesRegex(ContractError,'does not match'):
            reconcile_judge(self.run,job['job_id'],'Cannot recover unrelated errors')


if __name__=='__main__': unittest.main()
