from pathlib import Path
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from helpers import ROOT, CONFIG
from cowork_next.common import CoworkError

spec=importlib.util.spec_from_file_location('cowork_installer', ROOT/'install.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)

class InstallCLITests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name).resolve()
        self.root=self.base/'new project with spaces';self.root.mkdir()
        self.cfg=self.base/'reviewed.toml';self.cfg.write_text(CONFIG)
        (self.root/'GOAL.md').write_text('The actual project goal must remain intact.')
    def tearDown(self):self.temp.cleanup()
    def install(self):return installer.install(self.root,self.cfg,apply=True)
    def cli(self,*args,check=True):
        r=subprocess.run([sys.executable,str(self.root/'cowork/tools/cowork.py'),*args],text=True,capture_output=True,cwd=self.base)
        if check:self.assertEqual(r.returncode,0,r.stderr)
        return r
    def hook(self,session='new-session'):
        config=json.loads((self.root/'.codex/hooks.json').read_text())
        command=config['hooks']['SessionStart'][-1]['hooks'][0]['command']
        r=subprocess.run(shlex.split(command)+['--fixture'],input=json.dumps({'hook_event_name':'SessionStart','session_id':session,'cwd':str(self.root),'source':'startup'}),text=True,capture_output=True)
        self.assertEqual(r.returncode,0,r.stderr);return r
    def snapshot(self):return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
    def test_preview_writes_nothing(self):
        before=self.snapshot();r=installer.install(self.root,self.cfg)
        self.assertTrue(r['preview']);self.assertTrue(r['changes']);self.assertEqual(before,self.snapshot())
    def test_fresh_install_preserves_content_and_modes(self):
        (self.root/'AGENTS.md').write_text('Original rules.\n');(self.root/'AGENTS.md').chmod(0o640)
        self.install()
        self.assertEqual((self.root/'.agents/skills/cowork/LICENSE').read_bytes(), (ROOT/'LICENSE').read_bytes())
        self.assertTrue((self.root/'AGENTS.md').read_text().startswith('Original rules.'))
        self.assertEqual((self.root/'AGENTS.md').stat().st_mode & 0o777,0o640)
        self.assertEqual((self.root/'GOAL.md').read_text(),'The actual project goal must remain intact.')
        self.assertFalse((self.root/'cowork/.state/coordination.sqlite3').exists())
    def test_installed_watch_runs_from_another_directory(self):
        self.install(); self.cli('init')
        result = subprocess.run([sys.executable, '-B', str(self.root/'cowork/tools/cowork_watch.py'),
                                 '--once', '--view', 'agents'], cwd=self.base, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(self.root), result.stdout)
        state = json.loads(self.cli('observe').stdout)['result']
        self.assertEqual(state['stats']['read_receipts'], 0)
        self.assertFalse(state['messages'])

    def test_repeat_install_is_noop(self):
        self.install();r=self.install();self.assertEqual(r['changes'],[])
    def test_installed_cli_from_other_cwd_and_hook_binding(self):
        self.install();info=json.loads(self.cli('init').stdout)
        self.assertTrue(info['result']['initialized']);self.assertTrue((self.root/'.agents/skills/cowork/SKILL.md').is_file())
        hook=self.hook();self.assertIn('join --session new-session',hook.stdout)
        self.cli('join','--session','new-session','--agent','a')
        doc=json.loads(self.cli('doctor').stdout)['result'];self.assertEqual(Path(doc['root']),self.root)
        self.assertNotEqual(doc['adapter_status'],'user_attested_in_this_project')
    def test_human_note_cli_does_not_need_research_identity(self):
        self.install();self.cli('init')
        r=self.cli('note','create','--key','human-1','--to','a,b','--title','An idea','--body','Optional advice only')
        m=json.loads(r.stdout)['result']['id']
        state=json.loads(self.cli('observe','--details').stdout)['result']
        self.assertIn(m,json.dumps(state));self.assertEqual(len(state['team']),4)
        self.cli('note','withdraw','--key','withdraw-1','--id',m,'--reason','No longer relevant')
    def test_unknown_actor_and_bad_json_no_traceback(self):
        self.install();self.cli('init')
        r=self.cli('sync','--session','nonexistent',check=False);self.assertEqual(r.returncode,2);self.assertNotIn('Traceback',r.stderr)
        r=self.cli('publish','--session','none','--key','k','--data','[]',check=False);self.assertEqual(r.returncode,2)
    def test_existing_v3_directory_rejected_without_touching(self):
        (self.root/'cowork/.state').mkdir(parents=True)
        (self.root/'cowork/.state/coordination.sqlite3').write_bytes(b'old-version-sentinel')
        before=self.snapshot()
        with self.assertRaises(CoworkError):self.install()
        self.assertEqual(before,self.snapshot())
    def test_install_into_distribution_refused(self):
        with self.assertRaises(CoworkError):installer.install(ROOT,self.cfg)
    def test_internal_symlink_rejected(self):
        outside=self.base/'outside';outside.mkdir();(self.root/'.agents').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(CoworkError):self.install()
        self.assertEqual(list(outside.iterdir()),[])
    def test_project_root_alias_supported(self):
        alias=self.base/'alias';alias.symlink_to(self.root,target_is_directory=True)
        r=installer.install(alias,self.cfg,apply=True);self.assertEqual(r['project'],str(self.root))
        self.cli('init');self.assertEqual(json.loads(self.cli('--root',str(alias),'doctor').stdout)['result']['root'],str(self.root))
    def test_partial_failure_rolls_back_and_is_retryable(self):
        (self.root/'AGENTS.md').write_text('Keep this.\n');orig=installer._put;calls=[]
        def fault(path,data,mode=None):
            calls.append(path)
            if path == (self.root/'cowork/PROTOCOL.md').resolve():raise OSError('injected fault')
            return orig(path,data,mode)
        with mock.patch.object(installer,'_put',side_effect=fault):
            with self.assertRaises(OSError):self.install()
        self.assertIn(self.root/'cowork/PROTOCOL.md',calls)
        self.assertEqual((self.root/'AGENTS.md').read_text(),'Keep this.\n')
        self.assertFalse((self.root/'.agents/skills/cowork/SKILL.md').exists())
        self.install();self.assertTrue((self.root/'cowork/PROTOCOL.md').is_file())
    def test_preserve_unrelated_hooks_and_no_untrusted_bypass(self):
        (self.root/'.codex').mkdir();old={'description':'existing','hooks':{'PreToolUse':[{'matcher':'Bash','hooks':[{'type':'command','command':'printf harmless'}]}]}}
        (self.root/'.codex/hooks.json').write_text(json.dumps(old));self.install()
        data=json.loads((self.root/'.codex/hooks.json').read_text());self.assertEqual(data['hooks']['PreToolUse'][0],old['hooks']['PreToolUse'][0])
        self.assertNotIn('dangerously-bypass',json.dumps(data))
        self.assertNotIn('PreModelRequest',data['hooks'])
        for event in ('Stop','SessionEnd','PostCompact'):
            self.assertNotIn('additionalContextLimit',data['hooks'][event][-1]['hooks'][0])
    def test_existing_conflicting_cowork_hook_rejected(self):
        (self.root/'.codex').mkdir();(self.root/'.codex/hooks.json').write_text(json.dumps({'hooks':{'SessionStart':[{'hooks':[{'type':'command','command':'python3 /elsewhere/cowork_hook.py'}]}]}}))
        with self.assertRaises(CoworkError):self.install()
    def test_malformed_managed_markers_refused(self):
        (self.root/'AGENTS.md').write_text(installer.START)
        with self.assertRaises(CoworkError):self.install()
    def test_override_warned_not_overwritten(self):
        (self.root/'AGENTS.override.md').write_text('Other entry.')
        r=self.install();self.assertTrue(any('override' in x for x in r['warnings']))
        self.assertEqual((self.root/'AGENTS.override.md').read_text(),'Other entry.')
    def test_changed_installed_runtime_not_overwritten(self):
        self.install();f=self.root/'.agents/skills/cowork/src/cowork_next/cli.py';f.write_text('a local customization')
        with self.assertRaises(CoworkError):self.install()
        self.assertEqual(f.read_text(),'a local customization')
    def test_generic_three_participant_nonresearch_project(self):
        self.cfg.write_text('''[project]\nname="writing"\n[[agents]]\nid="author"\nrole="Draft text"\n[[agents]]\nid="reviewer"\nrole="Check consistency"\n[[agents]]\nid="fact-checker"\nrole="Check sources"\n[modules]\nknowledge=false\nhot=false\ngate=false\n''')
        self.install();self.cli('init');self.hook('writing-session')
        self.cli('join','--session','writing-session','--agent','author')
        self.cli('checkpoint','--session','writing-session','--expect-rev','0','--data','{"scopes":["report"]}')
        self.cli('publish','--session','writing-session','--key','draft-1','--data','{"title":"Outline ready","to":{"reviewer":"review structure"},"body":"A draft outline"}')
        state=json.loads(self.cli('observe').stdout)['result'];self.assertEqual(len(state['team']),3)
