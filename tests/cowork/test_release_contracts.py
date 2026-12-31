import json
import subprocess
import sys
from unittest import mock
from helpers import ProjectCase, ROOT
from cowork_next.config import parse_config
from cowork_next.common import CoworkError, loads

class ReleaseContractTests(ProjectCase):
    def test_all_example_profiles_parse_without_fixed_four_roles(self):
        counts=[]
        for p in (ROOT/'examples').glob('*.toml'):
            c=parse_config(p.read_text());counts.append(len(c['agents']))
            self.assertTrue(c['modules']['notes']);self.assertTrue(c['modules']['focus'])
        self.assertIn(2,counts);self.assertIn(3,counts);self.assertIn(4,counts)
    def test_demo_script_runs_only_disposable_fixture(self):
        p=subprocess.run([sys.executable,str(ROOT/'scripts/demo.py')],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stderr)
        d=json.loads(p.stdout);self.assertTrue(d['deterministic_fixture_only'])
        self.assertEqual(d['actual_codex_clients_started'],0);self.assertTrue(all(d['checks'].values()))
        self.assertEqual(d['doctor_adapter_status'],'unverified_degraded')
    def test_budget_clipping_does_not_mark_unemitted_peer_seen(self):
        self.e.checkpoint('s-a',1,{'scopes':['stable','x'*120]})
        self.e.checkpoint('s-c',1,{'scopes':['stable','y'*120]})
        self.e.sync('s-b')
        current=self.e.db.execute("SELECT seen_work FROM sessions WHERE id='s-b'").fetchone()[0]
        # Every marked revision must have actually appeared in a committed batch.
        for aid,revision in loads(current).items():
            self.assertTrue(self.e.db.execute("SELECT 1 FROM batches WHERE session='s-b' AND status='emitted' AND text LIKE ?",(f'%Peer {aid}: work_revision={revision};%',)).fetchone())
    def test_hook_presentation_does_not_read_message_body(self):
        m=self.publish(body='x'*64000,to={'b':'same object'})['id']
        sql=[];self.e.db.set_trace_callback(sql.append)
        self.e.sync('s-b');self.e.db.set_trace_callback(None)
        self.assertFalse(any('SELECT * FROM messages' in x for x in sql))
        self.assertIsNone(self.row(m,'b')['read_at'])
    def test_notes_module_can_be_disabled_without_fabricating_user_agent(self):
        raw=(self.root/'cowork/project.toml').read_text().replace('gate = true','gate = true\nnotes = false')
        (self.root/'cowork/project.toml').write_text(raw);self.e.apply_config(raw,1)
        with self.assertRaises(CoworkError):self.note()
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM agents').fetchone()[0],4)
    def test_active_focus_prevents_accidental_module_disable(self):
        self.protect();raw=(self.root/'cowork/project.toml').read_text().replace('gate = true','gate = true\nfocus = false')
        preview=self.e.preview_config(raw);self.assertTrue(preview['blocked'])
    def test_active_request_prevents_accidental_module_disable(self):
        self.request();raw=(self.root/'cowork/project.toml').read_text().replace('gate = true','gate = false\nrequests = false')
        self.assertTrue(self.e.preview_config(raw)['blocked'])
    def test_receiver_can_voluntarily_open_deferred_message_without_other_receipts(self):
        self.protect();m=self.publish(to={'d':'related later','b':'same object'})['id']
        self.assertNotIn(m,self.e.sync('s-d')['text'])
        self.e.open_message('s-d',m);self.assertIsNotNone(self.row(m,'d')['read_at']);self.assertIsNone(self.row(m,'b')['read_at'])
    def test_own_handled_advice_does_not_resurrect_after_actual_contract_restore(self):
        n=self.note('b')['id'];self.e.open_message('s-b',n);self.e.handle('s-b',n,'considered','not adopted')
        self.e.sync('s-b',restore=True);self.clock.step(10)
        self.assertNotIn(n,self.e.sync('s-b',restore=True)['text'])
    def test_installed_skill_references_exist_in_distribution_docs(self):
        import re
        skill=(ROOT/'SKILL.md').read_text()
        for rel in re.findall(r'references/([A-Za-z0-9_\-]+\.md)',skill):
            self.assertTrue((ROOT/'references'/rel).is_file(),rel)
