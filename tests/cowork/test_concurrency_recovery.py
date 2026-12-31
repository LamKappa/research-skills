import contextlib
import importlib.util
import json
import os
import select
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from helpers import ProjectCase, ROOT, CONFIG
from cowork_next.engine import Engine
from cowork_next.common import CoworkError, digest

spec=importlib.util.spec_from_file_location('backup_restore',ROOT/'scripts/restore_backup.py')
restoremod=importlib.util.module_from_spec(spec);spec.loader.exec_module(restoremod)

class ConcurrencyRecoveryTests(ProjectCase):
    def launch(self,body,*args):
        code=f"import sys,json,os;sys.path.insert(0,{str(ROOT/'src')!r});from cowork_next.engine import Engine\n"+body
        return subprocess.Popen([sys.executable,'-c',code,str(self.root),*args],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    def finish(self,processes,expected=0):
        outputs=[]
        for p in processes:
            out,err=p.communicate(timeout=20);self.assertEqual(p.returncode,expected,err);outputs.append(out)
        return outputs
    def test_multiprocess_same_key_returns_single_message(self):
        code="with Engine(sys.argv[1]) as e: print(json.dumps(e.publish('s-a','same-key',{'title':'Concurrent','to':{'b':'peer'},'scopes':['stable']})))"
        outputs=self.finish([self.launch(code) for _ in range(10)])
        self.assertEqual(len({json.loads(o)['id'] for o in outputs}),1)
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0],1)
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM deliveries').fetchone()[0],1)
    def test_multiprocess_distinct_delivery_no_loss(self):
        code="with Engine(sys.argv[1]) as e: print(json.dumps(e.publish('s-a',sys.argv[2],{'title':sys.argv[2],'to':{'b':'peer','d':'definition'},'scopes':['stable']})))"
        outputs=self.finish([self.launch(code,f'concurrent-{i}') for i in range(16)])
        self.assertEqual(len({json.loads(o)['id'] for o in outputs}),16)
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM deliveries').fetchone()[0],32)
    def test_process_crash_rolls_back_uncommitted_insert(self):
        code="with Engine(sys.argv[1]) as e:\n with e.tx():\n  e._insert('a','agent',{'title':'Crash','to':{'b':'peer'}})\n  os._exit(17)"
        self.finish([self.launch(code)],17)
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0],0)
        self.publish(to={'b':'still works'})
    def test_commit_success_lost_output_retry_is_idempotent(self):
        code="with Engine(sys.argv[1]) as e:\n e.publish('s-a','lost-response',{'title':'Committed','to':{'b':'peer'}})\n os._exit(19)"
        self.finish([self.launch(code)],19)
        m=self.e.publish('s-a','lost-response',{'title':'Committed','to':{'b':'peer'}})
        self.assertIsNotNone(m['id']);self.assertEqual(self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0],1)
    def test_concurrent_preparation_has_one_live_lease(self):
        self.publish(to={'d':'peer'})
        code="with Engine(sys.argv[1]) as e: print(json.dumps(e.prepare('s-d',explicit=True)))"
        results=[json.loads(o) for o in self.finish([self.launch(code) for _ in range(8)])]
        self.assertEqual(sum(r is not None for r in results),1)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM batches WHERE status='prepared'").fetchone()[0],1)
    def test_concurrent_first_initialization_is_single_project(self):
        new=self.root/'another-project';(new/'cowork').mkdir(parents=True);(new/'cowork/project.toml').write_text(CONFIG)
        code="from pathlib import Path\np=Path(sys.argv[2]);print(json.dumps(Engine.initialize(p,(p/'cowork/project.toml').read_text())))"
        outputs=[json.loads(o) for o in self.finish([self.launch(code,str(new)) for _ in range(8)])]
        self.assertEqual(len({o['project_id'] for o in outputs}),1)
        self.assertEqual(sum(o['result']['initialized'] for o in outputs),1)
    def test_backup_restore_preview_and_explicit_confirmation(self):
        m=self.publish(to={'b':'peer'})['id'];backup=Path(self.e.backup()['path'])
        self.publish(to={'d':'peer'})
        before=self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0]
        r=restoremod.restore(self.root,backup);self.assertTrue(r['preview'])
        self.assertEqual(before,self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0])
        with self.assertRaises(CoworkError):restoremod.restore(self.root,backup,apply=True)
        self.e.close()
        try:
            result=restoremod.restore(self.root,backup,apply=True,sessions_paused=True)
            self.assertTrue(result['applied'])
        finally:self.e=Engine(self.root,clock=self.clock)
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0],1)
        self.assertEqual(self.e._msg(m)['lifecycle'],'stored')
    def test_restore_refuses_other_project(self):
        backup=Path(self.e.backup()['path'])
        other=self.root/'different';(other/'cowork').mkdir(parents=True);(other/'cowork/project.toml').write_text(CONFIG)
        Engine.initialize(other,CONFIG)
        with self.assertRaises(CoworkError):restoremod.restore(other,backup)
    def test_observer_cli_changes_no_sql_state(self):
        self.publish(to={'b':'peer'})
        before=digest('\n'.join(self.e.db.iterdump()))
        r=subprocess.run([sys.executable,str(ROOT/'scripts/cowork.py'),'--root',str(self.root),'observe','--details'],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(before,digest('\n'.join(self.e.db.iterdump())))
    def test_jsonl_monitor_is_readonly_and_stops_on_sigterm(self):
        p=subprocess.Popen([sys.executable,'-u',str(ROOT/'scripts/cowork.py'),'--root',str(self.root),'observe','--watch','--interval','0.2','--mode','jsonl'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            readable,_,_=select.select([p.stdout],[],[],5);self.assertTrue(readable)
            first=json.loads(p.stdout.readline());self.assertEqual(first['project_id'],self.e.project_id)
            m=self.publish(to={'b':'peer'})['id']
            readable,_,_=select.select([p.stdout],[],[],5);self.assertTrue(readable)
            event=json.loads(p.stdout.readline());self.assertEqual(event['result']['entity'],m)
            self.assertIsNone(self.row(m,'b')['read_at']);p.terminate();p.communicate(timeout=5);self.assertEqual(p.returncode,0)
        finally:
            if p.poll() is None:p.kill();p.communicate()
    def test_late_requester_can_read_existing_answer(self):
        r=self.request(request_key='shared-question')['id'];self.e.open_message('s-d',r)
        answer=self.e.respond('s-d','ans',r,'answer','Here is the exact calculation.')['reply']
        again=self.request(author='b',request_key='shared-question')
        self.assertEqual(again['id'],r);self.assertIsNotNone(self.row(answer,'b'));self.assertIsNone(self.row(answer,'b')['read_at'])
        self.e.open_message('s-b',answer);result=self.e.resolve('s-b',r,'sufficient');self.assertEqual(result['remaining_waiters'],1)
    def test_cancel_cannot_rewrite_successfully_resolved_request(self):
        r=self.request()['id'];self.e.open_message('s-d',r)
        ans=self.e.respond('s-d',self.key(),r,'answer','Completed calculation')['reply'];self.e.open_message('s-a',ans)
        self.e.resolve('s-a',r,'sufficient')
        with self.assertRaises(CoworkError):self.e.cancel_request('s-a',r,'changed my mind')
        self.assertEqual(self.e.db.execute('SELECT state FROM requests WHERE id=?',(r,)).fetchone()[0],'resolved')
    def test_invalid_transfer_container_rejected(self):
        with self.assertRaises(CoworkError):self.publish(transfers=['b'])
