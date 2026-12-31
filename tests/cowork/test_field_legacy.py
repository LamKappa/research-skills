"""Exercise an entirely synthetic migrated project, including a disposable database copy."""
from contextlib import closing
from pathlib import Path
import hashlib
import shutil
import sqlite3
import tempfile
import unittest

from helpers import Engine, ProjectCase
from cowork_next.common import CoworkError, digest, dumps, loads


LEGACY_SCHEMA = '''
CREATE TABLE legacy_v3_import(id TEXT PRIMARY KEY,snapshot_sha256 TEXT NOT NULL,
 manifest_sha256 TEXT NOT NULL,source_project_id TEXT NOT NULL,source_root TEXT NOT NULL,
 target_root TEXT NOT NULL,tool_version TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE legacy_v3_ids(category TEXT NOT NULL,original TEXT NOT NULL,target TEXT NOT NULL,
 PRIMARY KEY(category,original),UNIQUE(category,target));
CREATE TABLE legacy_v3_keys(actor TEXT NOT NULL,key TEXT NOT NULL,fingerprint TEXT NOT NULL,
 message TEXT NOT NULL REFERENCES messages(id),PRIMARY KEY(actor,key));
CREATE TABLE legacy_v3_messages(message TEXT PRIMARY KEY REFERENCES messages(id),original TEXT NOT NULL,
 status TEXT NOT NULL,kind TEXT NOT NULL,version TEXT NOT NULL,compacted_at REAL,
 unreviewed INTEGER NOT NULL,summary_missing INTEGER NOT NULL,recovery TEXT NOT NULL);
CREATE TABLE legacy_v3_deliveries(message TEXT NOT NULL REFERENCES messages(id),
 agent TEXT NOT NULL REFERENCES agents(id),PRIMARY KEY(message,agent));
CREATE TABLE legacy_v3_rows(table_name TEXT NOT NULL,row_key TEXT NOT NULL,data TEXT NOT NULL,
 sha256 TEXT NOT NULL,PRIMARY KEY(table_name,row_key));
CREATE TABLE legacy_v3_evidence(sha256 TEXT PRIMARY KEY,ref TEXT NOT NULL,provenance TEXT NOT NULL);
CREATE TABLE legacy_v3_presentations(session TEXT NOT NULL REFERENCES sessions(id),epoch INTEGER NOT NULL,
 batch TEXT NOT NULL REFERENCES batches(id),emitted_at REAL NOT NULL,PRIMARY KEY(session,epoch));
CREATE TABLE legacy_v3_impacts(cause TEXT NOT NULL REFERENCES messages(id),
 target TEXT NOT NULL REFERENCES messages(id),PRIMARY KEY(cause,target));
'''


class OrdinaryProjectLegacyTests(ProjectCase):
    def test_ordinary_project_does_not_create_legacy_tables(self):
        self.assertFalse(self.e._has_v3())
        self.assertIsNone(self.e.legacy_status())
        self.assertEqual([], list(self.e.db.execute(
            "SELECT name FROM sqlite_master WHERE name GLOB 'legacy_v3_*'")))
        mid=self.publish(to={'b':'relevant'})['id']
        self.assertNotIn('legacy_v3',self.e.open_message('s-b',mid,view='metadata'))

    def test_partial_or_unknown_migration_is_rejected(self):
        self.e.db.execute('CREATE TABLE legacy_v3_import(id TEXT PRIMARY KEY)')
        with self.assertRaisesRegex(CoworkError,'LEGACY_V3_INCOMPATIBLE'):
            Engine(self.root,readonly=True)
        self.e.db.execute("INSERT INTO meta VALUES('migration','future-unsupported')")
        with self.assertRaisesRegex(CoworkError,'LEGACY_V3_INCOMPATIBLE'):
            Engine(self.root)

    def test_fence_blocks_existing_writer_but_allows_readonly_inspection(self):
        fence=self.root/'cowork/.state/MIGRATION_IN_PROGRESS.json'
        fence.write_text('{}')
        before=self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0]
        with self.assertRaisesRegex(CoworkError,'MIGRATION_IN_PROGRESS'):
            self.publish()
        self.assertEqual(before,self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0])
        with self.assertRaisesRegex(CoworkError,'MIGRATION_IN_PROGRESS'):
            Engine(self.root)
        with Engine(self.root,readonly=True) as reader:
            self.assertFalse(reader._has_v3())


class MigratedProjectTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.object()
        self.legacy_id=self.publish(to={'b':'original recipient'},create_thread=True)['id']
        self.original_id='m-original-v3'
        self.e.db.executescript(LEGACY_SCHEMA)
        self.e.db.execute("INSERT INTO meta VALUES('migration','v3-migration-1')")
        self.e.db.execute('INSERT INTO legacy_v3_import VALUES(?,?,?,?,?,?,?,?)',
                         ('v3','0'*64,'1'*64,self.e.project_id,str(self.root),str(self.root),'v3-migration-1',self.clock()))
        self.e.db.execute('INSERT INTO legacy_v3_ids VALUES(?,?,?)',('message',self.original_id,self.legacy_id))
        self.e.db.execute('INSERT INTO legacy_v3_ids VALUES(?,?,?)',('version','v3-stable','stable'))
        self.e.db.execute('INSERT INTO legacy_v3_keys VALUES(?,?,?,?)',('a','reserved-v3-key','legacy-fingerprint',self.legacy_id))
        self.e.db.execute('INSERT INTO legacy_v3_messages VALUES(?,?,?,?,?,?,?,?,?)',
                         (self.legacy_id,self.original_id,'PROVED','discovery','v3-stable',None,1,0,'{}'))
        self.e.db.execute('INSERT INTO legacy_v3_deliveries VALUES(?,?)',(self.legacy_id,'b'))
        for table,key,data in [('messages',self.original_id,{'body':'Original historical body','status':'PROVED'}),
                               ('meta','stable',{'value':'UNSET'}),
                               ('meta','goal',{'value':dumps([{'path':'GOAL.md','anchor':'',
                                                            'sha256':digest((self.root/'GOAL.md').read_bytes())}])})]:
            self.e.db.execute('INSERT INTO legacy_v3_rows VALUES(?,?,?,?)',(table,key,dumps(data),digest(data)))
        recovery=self.root/'cowork/legacy-v3/evidence.txt'
        recovery.parent.mkdir(parents=True,exist_ok=True)
        recovery.write_text('Preserved source bytes')
        self.recovery_sha=digest(recovery.read_bytes())
        self.e.db.execute('INSERT INTO legacy_v3_evidence VALUES(?,?,?)',
                         (self.recovery_sha,'cowork/legacy-v3/evidence.txt',dumps({'source':'historical snapshot'})))
        self.e.close()
        self.e=Engine(self.root,clock=self.clock)

    def test_previews_preserve_historical_claim_and_do_not_create_receipts(self):
        before=self.e.db.total_changes
        for view in ('summary','metadata','evidence'):
            result=self.e.open_message('s-b',self.original_id,view=view,budget=4000)
            self.assertEqual(self.legacy_id,result['id'])
            self.assertEqual('PROVED',result['legacy_v3']['status'])
            self.assertIn('historical author declaration',result['legacy_v3']['claim_semantics'])
        self.e.peek_messages('s-b',[self.original_id],budget=4000)
        self.assertEqual(before,self.e.db.total_changes)
        self.assertIsNone(self.row(self.legacy_id,'b')['read_at'])
        with Engine(self.root,readonly=True) as reader:
            reader.open_message('s-b',self.original_id,view='summary')

    def test_failed_body_writer_and_eof_cannot_create_receipts(self):
        thread=self.e._msg(self.legacy_id)['thread']
        before=[tuple(r) for r in self.e.db.execute('SELECT * FROM thread_members WHERE thread=?',(thread,))]
        def broken(_):
            raise BrokenPipeError('output failed')
        with self.assertRaises(BrokenPipeError):
            self.e.open_message('s-b',self.original_id,writer=broken)
        body=self.e._msg(self.legacy_id)['body']
        self.e.open_message('s-b',self.original_id,offset=len(body))
        self.assertIsNone(self.row(self.legacy_id,'b')['read_at'])
        self.assertEqual(before,[tuple(r) for r in self.e.db.execute('SELECT * FROM thread_members WHERE thread=?',(thread,))])
        self.assertEqual(0,self.e.db.execute("SELECT count(*) FROM events WHERE kind='message.read' AND entity=?",(self.legacy_id,)).fetchone()[0])
        self.e.open_message('s-c',self.original_id)
        self.assertIsNone(self.row(self.legacy_id,'c'))
        self.assertIsNone(self.e.db.execute('SELECT 1 FROM thread_members WHERE thread=? AND agent=?',(thread,'c')).fetchone())

    def test_historical_pending_is_index_only_and_not_active_capacity(self):
        msg=self.e._msg(self.legacy_id,metadata_only=True)
        self.assertEqual('LEGACY_PENDING_INDEX_ONLY',self.e.admission('b',msg,self.row(self.legacy_id,'b'))['reason'])
        self.assertEqual(0,self.e._pending_count('b'))
        rows=list(self.e.db.execute('SELECT m.id '+self.e._queue_deliveries_sql(presentation=True),('b',)))
        self.assertNotIn(self.legacy_id,[r[0] for r in rows])
        self.assertEqual(1,self.e.legacy_pending('b')['pending_total'])
        self.assertIsNone(self.row(self.legacy_id,'b')['read_at'])

    def test_legacy_idempotency_key_remains_reserved(self):
        before=self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0]
        with self.assertRaisesRegex(CoworkError,'LEGACY_V3_KEY_RESERVED'):
            self.e.publish('s-a','reserved-v3-key',{'title':'New','body':'New content','scopes':['stable']})
        self.assertEqual(before,self.e.db.execute('SELECT count(*) FROM messages').fetchone()[0])

    def test_spilled_correction_reaches_current_dependency_despite_focus(self):
        self.protect(target='b',dependencies=[self.legacy_id])
        with self.e.tx():
            notice=self.e._insert('a','agent',{'kind':'correction','title':'Historical impact notice',
                'body':'Review source','scopes':['stable'],
                'metadata':{'legacy_impact_spill':True,'affects':[]}},force_to={'b':'affected reader'},internal=True)
            self.e.db.execute('INSERT INTO legacy_v3_impacts VALUES(?,?)',(notice['id'],self.legacy_id))
            self.e.db.execute('INSERT INTO legacy_v3_deliveries VALUES(?,?)',(notice['id'],'b'))
        admission=self.e.admission('b',self.e._msg(notice['id']),self.row(notice['id'],'b'))
        self.assertEqual(('eligible',0),(admission['state'],admission['priority']))
        self.assertEqual([self.legacy_id],self.e.legacy_impact(notice['id'],limit=1)['targets'])
        selected=[]
        for _ in range(2):
            batch=self.e.prepare('s-b',explicit=True)
            if batch:
                selected.extend(r[0] for r in self.e.db.execute('SELECT message FROM batch_items WHERE batch=?',(batch['id'],)))
                self.e.emit(batch['id'],lambda _:None)
        self.assertIn(notice['id'],selected)

    def test_legacy_ack_preserves_old_record_and_prevents_overwrite(self):
        source=self.e.legacy_row('messages',self.original_id)
        with self.assertRaisesRegex(CoworkError,'read your own'):
            self.e.legacy_ack('s-b',self.original_id)
        self.e.open_message('s-b',self.original_id)
        self.e.legacy_ack('s-b',self.original_id,'handled','reviewed')
        self.assertEqual('legacy_handled',self.row(self.legacy_id,'b')['disposition'])
        self.assertTrue(self.e.legacy_ack('s-b',self.original_id,'handled','reviewed')['duplicate'])
        with self.assertRaisesRegex(CoworkError,'no overwrite'):
            self.e.legacy_ack('s-b',self.original_id,'irrelevant','different')
        self.assertEqual(source,self.e.legacy_row('messages',self.original_id))

    def test_original_goal_guard_and_evidence_hash_remain_effective(self):
        self.assertEqual([],self.e._legacy_goal_warnings())
        self.assertEqual('UNSET',self.e.legacy_versions(limit=1)['stable'])
        self.e.legacy_evidence(self.recovery_sha)
        (self.root/'GOAL.md').write_text('Changed fixed source')
        with self.assertRaisesRegex(CoworkError,'fixed original Goal'):
            self.e.set_label('s-d','Stable','stable',0)
        (self.root/'cowork/legacy-v3/evidence.txt').write_text('Changed bytes')
        with self.assertRaisesRegex(CoworkError,'changed'):
            self.e.legacy_evidence(self.recovery_sha)

    def test_new_superseding_correction_retains_original_and_invalidates_dependents(self):
        key=self.key()
        payload={'title':'Revised historical result','body':'Corrected conditions','summary':'Review update'}
        result=self.e.legacy_supersede('s-a',key,self.original_id,payload)
        self.assertEqual('superseded',self.e._msg(self.legacy_id)['lifecycle'])
        self.assertEqual('correction',self.e._msg(result['id'])['kind'])
        self.assertIsNotNone(self.row(result['id'],'b'))
        self.assertIsNotNone(self.e.db.execute('SELECT 1 FROM alerts WHERE target=? AND source=?',
                                             (self.legacy_id,result['id'])).fetchone())
        self.assertEqual('PROVED',self.e.legacy_row('messages',self.original_id)['data']['status'])
        changes=self.e.db.total_changes
        self.assertEqual(result,self.e.legacy_supersede('s-a',key,self.original_id,payload))
        self.assertEqual(result,self.e.legacy_supersede('s-a',key,self.legacy_id,payload))
        self.assertEqual(changes,self.e.db.total_changes)
        with self.assertRaisesRegex(CoworkError,'idempotency key reused'):
            self.e.legacy_supersede('s-a',key,self.original_id,{**payload,'body':'Changed content'})
        with self.assertRaisesRegex(CoworkError,'only author may supersede an active'):
            self.e.legacy_supersede('s-a',self.key(),self.original_id,payload)

    def test_reply_resolves_original_alias_and_retries_by_canonical_target(self):
        key=self.key()
        result=self.e.reply('s-b',key,self.original_id,'Explicit reply to a migrated thread')
        self.assertEqual(self.legacy_id,self.e._msg(result['id'])['parent'])
        self.assertIsNotNone(self.row(result['id'],'a'))
        self.assertEqual(result,self.e.reply('s-b',key,self.legacy_id,'Explicit reply to a migrated thread'))
        with self.assertRaisesRegex(CoworkError,'idempotency key reused'):
            self.e.reply('s-b',key,self.original_id,'Different reply')

    def test_publication_preview_and_write_resolve_alias_fields_without_mutating_payload(self):
        self.e.db.execute('UPDATE legacy_v3_messages SET unreviewed=0 WHERE message=?',(self.legacy_id,))
        data={'title':'Derived result','body':'Conditions inherited from the original result',
              'scopes':['stable'],'depends_on':[self.original_id],
              'parent':self.original_id,'to':{'b':'dependent result'}}
        original=dumps(data)
        changes=self.e.db.total_changes
        preview=self.e.preview_publish('s-a',data)
        self.assertTrue(preview['can_publish'])
        self.assertEqual(changes,self.e.db.total_changes)
        self.assertEqual(original,dumps(data))
        key=self.key()
        result=self.e.publish('s-a',key,data)
        self.assertEqual(original,dumps(data))
        self.assertEqual(self.legacy_id,self.e._msg(result['id'])['parent'])
        self.assertEqual([(result['id'],self.legacy_id)],
                         [tuple(r) for r in self.e.db.execute('SELECT * FROM dependencies WHERE child=?',(result['id'],))])
        self.assertEqual(result,self.e.publish('s-a',key,data))
        with self.assertRaisesRegex(CoworkError,'idempotency key reused'):
            self.e.publish('s-a',key,{**data,'parent':self.legacy_id})
        with self.e.tx():
            revised=self.e._insert('a','agent',{'title':'Internal compatible revision','body':'Replacement',
                'scopes':['stable'],'replaces':self.original_id},force_to={'b':'revision'},internal=True)
        self.assertEqual(self.legacy_id,self.e._msg(revised['id'])['replaces'])
        with self.assertRaisesRegex(CoworkError,'use revise'):
            self.e.publish('s-a',self.key(),{**data,'replaces':self.original_id})

    def test_aliases_are_canonical_for_hot_and_route_inspection(self):
        self.e.db.execute('UPDATE legacy_v3_messages SET unreviewed=0 WHERE message=?',(self.legacy_id,))
        self.assertTrue(self.e.explain(self.original_id,'b')['stored_delivery'])
        self.e.hot_select('s-d',self.original_id,'Historical source relevant to current work')
        self.assertEqual([self.legacy_id],[r[0] for r in self.e.db.execute('SELECT message FROM hot')])
        self.e.hot_remove('s-d',self.original_id)
        self.assertEqual(0,self.e.db.execute('SELECT count(*) FROM hot').fetchone()[0])

    def test_incomplete_known_migration_refuses_open(self):
        self.e.db.execute('DROP TABLE legacy_v3_impacts')
        with self.assertRaisesRegex(CoworkError,'incomplete migration tables'):
            Engine(self.root,readonly=True)


    def test_exported_synthetic_snapshot_on_temporary_copy(self):
        with self.e.tx():
            notice = self.e._insert("a", "agent", {
                "kind": "correction", "title": "Test correction", "body": "Recheck the endpoint",
                "scopes": ["stable"], "metadata": {"legacy_impact_spill": True, "affects": []},
            }, force_to={"b": "affected"}, internal=True)
            self.e.db.execute("INSERT INTO legacy_v3_impacts VALUES (?, ?)", (notice["id"], self.legacy_id))
        source = self.root / "snapshot.sqlite3"
        with closing(sqlite3.connect(source)) as copy:
            self.e.db.backup(copy)
            self.assertEqual(copy.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro&immutable=1',uri=True)) as original:
            original.execute('PRAGMA query_only=ON')
            counts={name:original.execute('SELECT count(*) FROM '+name).fetchone()[0]
                    for name in ('legacy_v3_messages','legacy_v3_keys','legacy_v3_rows','legacy_v3_impacts')}
            version_count=original.execute("SELECT count(*) FROM legacy_v3_ids WHERE category='version'").fetchone()[0]
            spill_count=original.execute('SELECT count(DISTINCT cause) FROM legacy_v3_impacts').fetchone()[0]
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)/'project'
            # Only copy files. Nothing in the exported project is invoked.
            shutil.copytree(self.root,root,ignore=shutil.ignore_patterns('.agents','.state','snapshot.sqlite3'))
            path=root/'cowork/.state/coordination.sqlite3'
            path.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,path)
            with closing(sqlite3.connect(path)) as relocated, relocated:
                relocated.execute("UPDATE meta SET value=? WHERE key='root'",(str(root.resolve()),))
            baseline=hashlib.sha256(path.read_bytes()).hexdigest()
            with Engine(root,readonly=True) as e:
                self.assertEqual(counts['legacy_v3_messages'],e.db.execute('SELECT count(*) FROM legacy_v3_messages').fetchone()[0])
                self.assertEqual(counts['legacy_v3_keys'],e.db.execute('SELECT count(*) FROM legacy_v3_keys').fetchone()[0])
                self.assertEqual(counts['legacy_v3_rows'],e.legacy_status()['retained_rows'])
                self.assertEqual(version_count,e.legacy_versions(limit=1)['total'])
                self.assertEqual(1 if version_count>1 else None,e.legacy_versions(limit=1)['next_offset'])
                pair=e.db.execute('''SELECT d.message,d.agent,s.id AS session FROM legacy_v3_deliveries d
                    JOIN deliveries actual ON actual.message=d.message AND actual.agent=d.agent
                    JOIN sessions s ON s.agent=d.agent AND s.active=1
                    WHERE actual.read_at IS NULL LIMIT 1''').fetchone()
                self.assertIsNotNone(pair)
                e.open_message(pair['session'],pair['message'],view='summary',budget=10000)
                self.assertIsNone(e.db.execute('SELECT read_at FROM deliveries WHERE message=? AND agent=?',
                                             (pair['message'],pair['agent'])).fetchone()[0])
                spills=list(e.db.execute('SELECT cause,count(*) AS n FROM legacy_v3_impacts GROUP BY cause'))
                self.assertEqual(spill_count,len(spills))
                self.assertEqual(counts['legacy_v3_impacts'],sum(x['n'] for x in spills))
                for spill in spills:
                    page=e.legacy_impact(spill['cause'],limit=1)
                    self.assertEqual(spill['n'],page['total'])
                    self.assertEqual(1,len(page['targets']))
                self.assertEqual([],e.db.execute('PRAGMA foreign_key_check').fetchall())
            self.assertEqual(baseline,hashlib.sha256(path.read_bytes()).hexdigest())
            with Engine(root) as e:
                key=e.db.execute('SELECT actor,key FROM legacy_v3_keys LIMIT 1').fetchone()
                with self.assertRaisesRegex(CoworkError,'LEGACY_V3_KEY_RESERVED'):
                    e.idempotent(key['actor'],key['key'],'publish',{},lambda:None)
                def broken(_):
                    raise BrokenPipeError('copy-only output failure')
                with self.assertRaises(BrokenPipeError):
                    e.open_message(pair['session'],pair['message'],writer=broken)
                self.assertIsNone(e.db.execute('SELECT read_at FROM deliveries WHERE message=? AND agent=?',
                                             (pair['message'],pair['agent'])).fetchone()[0])
            self.assertEqual(baseline,hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(source_hash,hashlib.sha256(source.read_bytes()).hexdigest())


if __name__=='__main__':
    unittest.main()
