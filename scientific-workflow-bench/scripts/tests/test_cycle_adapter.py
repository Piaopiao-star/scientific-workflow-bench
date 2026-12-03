"""Offline adapter conformance tests; never launch a model or use network."""
import json,os,signal,subprocess,sys,tempfile,time,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from codex_cycle_adapter import AdapterError,apply_result,inspect_events,make_prompt,materials_from_workspace,parse_final

class AdapterTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
 def test_plain_and_fenced_final_json(self):
  self.assertEqual(parse_final('{"status":"ok"}'),parse_final('```json\n{"status":"ok"}\n```'))
 def test_nonobject_final_rejected(self):
  with self.assertRaises(AdapterError):parse_final('[]')
 def test_no_tool_stream_and_unknown_model(self):
  r=inspect_events('\n'.join(json.dumps(x) for x in [{'type':'thread.started'},{'type':'item.completed','item':{'type':'agent_message','text':'{}'}},{'type':'turn.completed','usage':{'output_tokens':10}}]))
  self.assertEqual(r['tool_events_observed'],0);self.assertEqual(r['exact_backend_identity'],'unknown')
 def test_tool_stream_rejected(self):
  for typ in ['command_execution','mcp_tool_call','web_search','file_change']:
   with self.assertRaises(AdapterError):inspect_events(json.dumps({'type':'item.completed','item':{'type':typ}})+'\n'+json.dumps({'type':'turn.completed'}))
 def test_incomplete_stream_rejected(self):
  with self.assertRaises(AdapterError):inspect_events('{"type":"turn.started"}')
 def test_solver_materials_exclude_private_and_experience(self):
  (self.root/'public').mkdir();(self.root/'public/input.txt').write_text('observable')
  (self.root/'private').mkdir();(self.root/'private/answer.txt').write_text('PRIVATE_ANSWER_SENTINEL')
  req={'role':'solver','job_id':'j1','split':'train','experience':['secret card'],'project':'/private/source','materials':{'private/answer':'secret','public/instruction.md':'public text'}}
  materials=materials_from_workspace(req,self.root);prompt=make_prompt(req,materials)
  self.assertIn('observable',prompt);self.assertNotIn('secret',prompt);self.assertNotIn('/private/source',prompt);self.assertNotIn('PRIVATE_ANSWER_SENTINEL',prompt)
 def test_solver_materializes_fresh_submission(self):
  (self.root/'submission').mkdir()
  response=apply_result({'role':'solver','job_id':'j1'},{'job_id':'j1','status':'ok','files':{'result.json':'{}'}},self.root)
  self.assertEqual(response['submission_dir'],'submission');self.assertEqual((self.root/'submission/result.json').read_text(),'{}')
  with self.assertRaises(AdapterError):apply_result({'role':'solver','job_id':'j1'},{'job_id':'j1','status':'ok','files':{'result.json':'{}'}},self.root)
 def test_solver_path_traversal_rejected(self):
  with self.assertRaises(AdapterError):apply_result({'role':'solver','job_id':'j1'},{'job_id':'j1','status':'ok','files':{'../outside':'x'}},self.root)
  self.assertFalse((self.root/'outside').exists())
 def test_revision_allowlist_and_existing_file_only(self):
  (self.root/'private').mkdir();p=self.root/'private/scorer.py';p.write_text('old')
  req={'role':'reviser','job_id':'r1','project':str(self.root),'repair_allowlist':['private/scorer.py']}
  with self.assertRaises(AdapterError):apply_result(req,{'job_id':'r1','status':'ok','replacement_files':{'public/instruction.md':'changed'}},self.root)
  self.assertEqual(p.read_text(),'old')
  out=apply_result(req,{'job_id':'r1','status':'ok','replacement_files':{'private/scorer.py':'new'}},self.root)
  self.assertEqual(out['changed_files'],['private/scorer.py']);self.assertEqual(p.read_text(),'new')
 def test_wrong_job_rejected_before_files(self):
  with self.assertRaises(AdapterError):apply_result({'role':'solver','job_id':'a'},{'job_id':'b','status':'ok','files':{'result.json':'{}'}},self.root)
  self.assertFalse((self.root/'submission').exists())
 def timeout_probe(self,inner):
  fake=self.root/'fake-codex'
  fake.write_text('#!'+sys.executable+'\nimport os,sys,subprocess,time\nfrom pathlib import Path\nif "--version" in sys.argv:\n print("fake-codex offline-test");sys.exit(0)\nchild=subprocess.Popen([sys.executable,"-c","import time;time.sleep(120)"])\nPath("fake-pids.json").write_text(__import__("json").dumps([os.getpid(),child.pid]))\nsys.stdin.read()\ntime.sleep(120)\n')
  fake.chmod(0o755);(self.root/'public').mkdir()
  request={'job_id':'offline-timeout','role':'solver','limits':{'timeout_seconds':2 if inner else 120}}
  (self.root/'request.json').write_text(json.dumps(request))
  adapter=Path(__file__).resolve().parents[1]/'codex_cycle_adapter.py'
  proc=subprocess.Popen([sys.executable,str(adapter),str(self.root/'request.json'),str(self.root/'response.json'),'--codex',str(fake),'--timeout',str(2 if inner else 120)],cwd=self.root,start_new_session=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  self.addCleanup(lambda: os.killpg(proc.pid,signal.SIGKILL) if proc.poll() is None else None)
  until=time.monotonic()+5
  while not (self.root/'fake-pids.json').exists() and time.monotonic()<until:time.sleep(.02)
  self.assertTrue((self.root/'fake-pids.json').exists())
  pids=json.loads((self.root/'fake-pids.json').read_text())
  if not inner:os.killpg(proc.pid,signal.SIGKILL)
  proc.communicate(timeout=5)
  for pid in pids:
   until=time.monotonic()+3
   alive=True
   while time.monotonic()<until:
    try:os.kill(pid,0)
    except ProcessLookupError:alive=False;break
    time.sleep(.02)
   self.assertFalse(alive,f'child PID remains after dedicated group kill: {pid}')
  if inner:
   self.assertEqual(json.loads((self.root/'response.json').read_text())['status'],'infrastructure_error')
   self.assertTrue(json.loads((self.root/'adapter-receipt.json').read_text())['timed_out'])
 def test_outer_timeout_leaves_no_live_cli_children(self):self.timeout_probe(False)
 def test_inner_timeout_leaves_no_live_cli_children(self):self.timeout_probe(True)

if __name__=='__main__':unittest.main()
