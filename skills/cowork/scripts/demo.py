#!/usr/bin/env python3
"""Deterministic disposable scenarios. Does not launch Codex or certify real clients."""
from pathlib import Path
import json
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from cowork_next.engine import Engine
from cowork_next import __version__

CONFIG='''[project]
name="Disposable Cowork demonstration"
[[agents]]
id="prover"
role="Stable definition analysis"
[[agents]]
id="explorer"
role="Experimental structures and computations"
[[agents]]
id="architect"
role="Maintains definitions; not a team manager"
[[agents]]
id="offline"
role="Offline method development"
[[agents]]
id="online"
role="Online information constraints"
[hot]
maintainer="architect"
[policy]
check_interval_seconds=0
'''

def main():
    with tempfile.TemporaryDirectory(prefix='cowork-demo-') as temp:
        root=Path(temp).resolve();(root/'cowork').mkdir();(root/'cowork/project.toml').write_text(CONFIG)
        (root/'GOAL.md').write_text('Synthetic test project, not an actual research objective.')
        Engine.initialize(root,CONFIG)
        with Engine(root) as e:
            scopes={'prover':['stable'],'explorer':['experimental'],'architect':['stable','experimental'],
                    'offline':['offline-model'],'online':['online-model']}
            for aid,scope in scopes.items():
                sid='fixture-'+aid;e.record_hook(sid,'SessionStart',origin='fixture');e.join(sid,aid)
                e.checkpoint(sid,0,{'scopes':scope,'needs':['parameterized-bound'] if aid=='online' else [],'offers':[], 'summary':'Synthetic fixture'})
            state=e.set_focus('architect',0,{'mode':'protected','task':'C','phase':'verify-cost','scopes':['C'],
                'reason':'verify an important candidate counterexample','progress':'starting'})
            r=e.request('fixture-explorer','req-1',{'target':'architect','type':'collaboration','request_key':'different-instance',
                'question':'Calculate a different experimental instance','criteria':'a reproducible calculation',
                'blocker':'would help a separate experiment','scopes':['experimental']})
            protected=e.sync('fixture-architect')['text'];assert r['id'] not in protected
            sender_receipt=r['recipients'][0];assert sender_receipt['state']=='deferred'
            evidence=e.publish('fixture-prover','related',{'title':'Evidence for C','scopes':['C'],'body':'Synthetic independent check',
                'to':{'architect':'direct evidence for the active verification'}})
            assert evidence['id'] in e.sync('fixture-architect')['text']
            assert e.db.execute('SELECT read_at FROM deliveries WHERE message=?',(r['id'],)).fetchone()[0] is None
            e.set_focus('architect',state['rev'],{'mode':'open','reason':'verification stage recorded','progress':'stage completed'})
            assert r['id'] in e.sync('fixture-architect')['text']
            technique=root/'parameterized-method.md'
            technique.write_text('SYNTHETIC DEMO: keep t symbolic. Check which steps need advance knowledge; independently re-optimize t. No approximation theorem is claimed.')
            transfer=e.publish('fixture-offline','technique-1',{'title':'Parameterized method','scopes':['offline-model'],
                'tags':['parameterized-bound'],'evidence':['parameterized-method.md'],'claim':'CONJECTURE',
                'metadata':{'parameters':'Keep t symbolic; do not copy a fixed constant','information_model':'offline; online implementability unproved'}})
            assert any(x['agent']=='online' for x in transfer['recipients'])
            opened=e.open_message('fixture-online',transfer['id']);assert opened['claim']=='CONJECTURE'
            note=e.note('human-1',{'title':'Optional suggestion','body':'Consider a different proof; not a Goal change.','to':{'prover':'specific optional advice'}})
            e.open_message('fixture-prover',note['id']);e.handle('fixture-prover',note['id'],'considered','Not adopted now')
            assert note['id'] not in e.sync('fixture-prover')['text']
            result={'version':__version__,'deterministic_fixture_only':True,'actual_codex_clients_started':0,
                'checks':{'protected_request_persisted_but_not_presented':True,'relevant_evidence_presented':True,
                'no_fake_read_receipt':True,'deferred_request_released_at_stage_end':True,
                'parameterized_cross_model_candidate_delivered':True,'advice_handled_without_goal_change':True},
                'doctor_adapter_status':e.doctor()['adapter_status'],
                'not_a_claim_of_mathematical_correctness':True,'temporary_directory_removed_on_exit':True}
        print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0
if __name__=='__main__':raise SystemExit(main())
