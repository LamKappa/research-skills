"""Optional reader/writer compatibility for an already completed v3-migration-1.

This adapter never imports history, creates legacy tables, repairs state, or grants
session/research authority. New projects continue to use the ordinary v4 schema.
"""
from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
from .common import require_active, require, loads, dumps, text, bounded_int, tokens

LEGACY_COLUMNS = {
    'legacy_v3_import': {'id', 'snapshot_sha256', 'manifest_sha256', 'source_project_id',
                         'source_root', 'target_root', 'tool_version', 'created'},
    'legacy_v3_ids': {'category', 'original', 'target'},
    'legacy_v3_keys': {'actor', 'key', 'fingerprint', 'message'},
    'legacy_v3_messages': {'message', 'original', 'status', 'kind', 'version', 'compacted_at',
                           'unreviewed', 'summary_missing', 'recovery'},
    'legacy_v3_deliveries': {'message', 'agent'},
    'legacy_v3_rows': {'table_name', 'row_key', 'data', 'sha256'},
    'legacy_v3_evidence': {'sha256', 'ref', 'provenance'},
    'legacy_v3_presentations': {'session', 'epoch', 'batch', 'emitted_at'},
    'legacy_v3_impacts': {'cause', 'target'},
}
LEGACY_PRIMARY_KEYS = {
    'legacy_v3_import': ('id',), 'legacy_v3_ids': ('category', 'original'),
    'legacy_v3_keys': ('actor', 'key'), 'legacy_v3_messages': ('message',),
    'legacy_v3_deliveries': ('message', 'agent'), 'legacy_v3_rows': ('table_name', 'row_key'),
    'legacy_v3_evidence': ('sha256',), 'legacy_v3_presentations': ('session', 'epoch'),
    'legacy_v3_impacts': ('cause', 'target'),
}


class LegacyV3:
    def __init__(self, root, *, readonly=False, **kwargs):
        require_active(Path(root))
        self._legacy_fence = Path(root).expanduser().resolve() / 'cowork/.state/MIGRATION_IN_PROGRESS.json'
        require(readonly or not self._legacy_fence.exists(),
                'MIGRATION_IN_PROGRESS: writers are fenced until migration recovery completes')
        super().__init__(root, readonly=readonly, **kwargs)
        try:
            self._validate_legacy_shape()
        except BaseException:
            self.db.close()
            raise

    def _validate_legacy_shape(self):
        tables = {r[0] for r in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name GLOB 'legacy_v3_*'")}
        marker = self.db.execute("SELECT value FROM meta WHERE key='migration'").fetchone()
        if not tables and marker is None:
            self._legacy_v3_present = False
            return
        require(marker is not None and marker[0] == 'v3-migration-1',
                'LEGACY_V3_INCOMPATIBLE: unknown or missing migration marker; no automatic repair')
        require(set(LEGACY_COLUMNS) <= tables,
                'LEGACY_V3_INCOMPATIBLE: incomplete migration tables; restore the complete compatible state')
        for table, expected in LEGACY_COLUMNS.items():
            info = list(self.db.execute(f'PRAGMA table_info({table})'))
            columns = {r[1] for r in info}
            require(expected <= columns, f'LEGACY_V3_INCOMPATIBLE: unsupported columns in {table}')
            primary = tuple(r[1] for r in sorted(info, key=lambda r:r[5]) if r[5])
            require(primary == LEGACY_PRIMARY_KEYS[table],
                    f'LEGACY_V3_INCOMPATIBLE: unsupported key in {table}')
        imports = list(self.db.execute('SELECT id,tool_version FROM legacy_v3_import'))
        require(len(imports) == 1 and tuple(imports[0]) == ('v3', 'v3-migration-1'),
                'LEGACY_V3_INCOMPATIBLE: missing or unsupported completed import record')
        self._legacy_v3_present = True

    @contextmanager
    def tx(self, *args, **kwargs):
        # An already open writer must also respect a fence established later.
        require_active(self.root)
        require(not self._legacy_fence.exists(),
                'MIGRATION_IN_PROGRESS: writers are fenced until migration recovery completes')
        with super().tx(*args, **kwargs) as transaction:
            yield transaction

    def _v3_resolve(self, mid):
        if self._has_v3():
            row=self.db.execute("SELECT target FROM legacy_v3_ids WHERE category='message' AND original=?",(mid,)).fetchone()
            if row:return row[0]
        return mid

    def _has_v3(self):
        if not hasattr(self, '_legacy_v3_present'):
            self._validate_legacy_shape()
        return self._legacy_v3_present

    def idempotent(self, actor, key, operation, payload, action):
        if self._has_v3():
            require(not self.db.execute('SELECT 1 FROM legacy_v3_keys WHERE actor=? AND key=?', (actor,key)).fetchone(),
                    'LEGACY_V3_KEY_RESERVED: use a new key; v3 fingerprints are not v4 operation fingerprints')
        return super().idempotent(actor,key,operation,payload,action)

    def _insert(self,sender,sender_kind,data,*,force_to=None,internal=False,preview=False):
        if self._has_v3():
            # Resolve before both preview and insertion: _msg() accepting an old
            # alias must not leave that alias in a later foreign-key write.
            # Keep the caller's payload intact for its idempotency fingerprint.
            data=dict(data)
            for field in ('parent','replaces'):
                if data.get(field):
                    data[field]=self._v3_resolve(data[field])
            if 'depends_on' in data:
                data['depends_on']=[self._v3_resolve(mid) for mid in tokens(data['depends_on'],'dependencies')]
        if preview:
            # Route previews must never append spill relations or any receipt.
            return super()._insert(sender,sender_kind,data,force_to=force_to,internal=internal,preview=True)
        meta=data.get('metadata',{})
        require(isinstance(meta,dict),'metadata must be a bounded object')
        targets=meta.get('affects',[])
        if self._has_v3() and internal and targets and len(dumps(meta))>10000:
            compact={**meta,'affects':[],'legacy_impact_spill':True,'affects_total':len(targets),'impact_lookup':'legacy-impact'}
            result=super()._insert(sender,sender_kind,{**data,'metadata':compact},force_to=force_to,internal=internal)
            self.db.executemany('INSERT INTO legacy_v3_impacts VALUES(?,?)',[(result['id'],t) for t in sorted(set(targets))])
            m=self._msg(result['id'],metadata_only=True)
            for recipient in result['recipients']:
                d=self.db.execute('SELECT * FROM deliveries WHERE message=? AND agent=?',(result['id'],recipient['agent'])).fetchone()
                recipient.update(self.admission(recipient['agent'],m,d))
            return result
        return super()._insert(sender,sender_kind,data,force_to=force_to,internal=internal)

    def _legacy_affects(self,msg):
        if self._has_v3() and msg['metadata'].get('legacy_impact_spill'):
            return {r[0] for r in self.db.execute('SELECT target FROM legacy_v3_impacts WHERE cause=?',(msg['id'],))}
        return set(msg['metadata'].get('affects',[]))

    def _impact_current(self,aid,msg,focus,work,*,_context=None):
        if not self._has_v3() or not msg['metadata'].get('legacy_impact_spill'):
            return super()._impact_current(aid,msg,focus,work,_context=_context)
        if super()._impact_current(aid,msg,focus,work,_context=_context):
            return True
        closure=self._current_dependency_closure(aid,focus,work,_context=_context)
        if not closure:
            return False
        # Probe the indexed spill table with the already computed current
        # closure; never hydrate the potentially much larger affected set.
        return self.db.execute('''SELECT 1 FROM legacy_v3_impacts WHERE cause=?
            AND target IN(SELECT value FROM json_each(?)) LIMIT 1''',
            (msg['id'],dumps(sorted(closure)))).fetchone() is not None

    def legacy_impact(self,mid,offset=0,limit=20):
        bounded_int(offset,'offset',0,2**31-1);bounded_int(limit,'limit',1,100)
        require(self._has_v3(),'no v3 migration')
        mid=self._v3_resolve(mid);m=self._msg(mid,metadata_only=True)
        if m['metadata'].get('legacy_impact_spill'):
            total=self.db.execute('SELECT count(*) FROM legacy_v3_impacts WHERE cause=?',(mid,)).fetchone()[0]
            items=[r[0] for r in self.db.execute('SELECT target FROM legacy_v3_impacts WHERE cause=? ORDER BY target LIMIT ? OFFSET ?',
                                               (mid,limit,offset))]
        else:
            targets=sorted(self._legacy_affects(m));total=len(targets);items=targets[offset:offset+limit]
        return {'id':mid,'total':total,'targets':items,'next_offset':offset+len(items) if offset+len(items)<total else None,
                'meaning':'review dependent claims; an alert is not a mathematical refutation','readonly':True}

    def _msg(self, mid, *, metadata_only=False, include_summary=False):
        mid=self._v3_resolve(mid)
        m=super()._msg(mid, metadata_only=metadata_only, include_summary=include_summary)
        if self._has_v3():
            row=self.db.execute('SELECT original,status,kind,version,compacted_at,unreviewed,summary_missing,recovery FROM legacy_v3_messages WHERE message=?',(m['id'],)).fetchone()
            if row:
                m['legacy_v3']=dict(row)
                m['legacy_v3']['claim_semantics']='historical author declaration; migration does not verify mathematics'
                m['legacy_v3']['original_record_command']='legacy-row --table messages --key '+row['original']
        return m

    def _read_fields(self, m, view):
        result=super()._read_fields(m,view)
        if 'legacy_v3' in m:
            result['legacy_v3']=m['legacy_v3']
        return result

    def _provenance(self, mid):
        mid=self._v3_resolve(mid)
        problems=super()._provenance(mid)
        if not self._has_v3(): return problems
        for ancestor in sorted(self._ancestors(mid)):
            row=self.db.execute('SELECT * FROM legacy_v3_messages WHERE message=?',(ancestor,)).fetchone()
            if not row: continue
            if row['unreviewed']: problems.append({'message':ancestor,'reason':'LEGACY_UNREVIEWED'})
            if row['summary_missing']: problems.append({'message':ancestor,'reason':'SOURCE_SUMMARY_MISSING'})
            if row['version']!='framework-independent' and not row['unreviewed']:
                found=self.db.execute("SELECT target FROM legacy_v3_ids WHERE category='version' AND original=?",(row['version'],)).fetchone()
                if not found: problems.append({'message':ancestor,'reason':'VERSION_UNREGISTERED'})
        return problems

    def _ancestors(self, mid):
        return super()._ancestors(self._v3_resolve(mid))

    def _ancestor_union(self, roots):
        if self._has_v3() and roots:
            roots={r[0] for r in self.db.execute('''SELECT COALESCE(alias.target,root.value)
                FROM json_each(?) root LEFT JOIN legacy_v3_ids alias
                ON alias.category='message' AND alias.original=root.value''',(dumps(sorted(roots)),))}
        return super()._ancestor_union(roots)

    def _descendants(self, mid):
        return super()._descendants(self._v3_resolve(mid))

    def open_message(self, session, mid, offset=0, limit=8000, *, view='body', budget=10000, writer=None):
        return super().open_message(session,self._v3_resolve(mid),offset,limit,
                                    view=view,budget=budget,writer=writer)

    def handle(self, session, mid, disposition, note):
        return super().handle(session,self._v3_resolve(mid),disposition,note)

    def reply(self, session, key, parent, body, evidence=None, depends_on=None):
        # Single-ID operations use canonical IDs, including in their retry key
        # payload, consistently with correct/revise below.
        return super().reply(session,key,self._v3_resolve(parent),body,evidence,depends_on=depends_on)

    def note(self, key, data, *, replaces=None):
        return super().note(key,data,replaces=self._v3_resolve(replaces) if replaces else None)

    def hot_select(self, session, mid, note):
        return super().hot_select(session,self._v3_resolve(mid),note)

    def hot_remove(self, session, mid):
        return super().hot_remove(session,self._v3_resolve(mid))

    def explain(self, mid, aid):
        return super().explain(self._v3_resolve(mid),aid)

    def correct(self, session, key, target, action, explanation, evidence=None):
        return super().correct(session,key,self._v3_resolve(target),action,explanation,evidence)

    def revise(self, session, key, target, data):
        return super().revise(session,key,self._v3_resolve(target),data)

    def use(self, session, mid, scope):
        return super().use(session,self._v3_resolve(mid),scope)

    def check_provenance(self, session, mid, *, notify=False):
        return super().check_provenance(session,self._v3_resolve(mid),notify=notify)

    def legacy_supersede(self, session, key, target, data):
        require(self._has_v3(),'no v3 migration')
        require(set(data)<= {'title','summary','body','evidence','claim','metadata'},'use inherited scopes and a fresh correction payload')
        require(set(data.get('metadata',{})) <= {'assumptions','parameters','information_model','open_questions'},'reserved metadata')
        target=self._v3_resolve(target)
        with self.tx():
            aid=self.actor(session)
            def act():
                old=self._msg(target)
                compatible='legacy_v3' in old or old['metadata'].get('legacy_relation')=='supersedes'
                require(compatible and old['sender']==aid and old['lifecycle']=='stored','only author may supersede an active migrated result/compatibility correction')
                affected,agents=self._affected_recipients(target);agents.discard(aid)
                payload={**data,'kind':'correction','scopes':old['scopes'],'parent':target,'replaces':target,
                         'metadata':{**data.get('metadata',{}),'affects':sorted(affected),'action':'supersedes','legacy_relation':'supersedes'}}
                result=self._insert(aid,'agent',payload,force_to={a:'supersedes an original v3 result you received or used' for a in agents},internal=True)
                self.db.execute("UPDATE messages SET lifecycle='superseded' WHERE id=?",(target,))
                self._invalidate(target,result['id'],'SOURCE_REVISED')
                return result
            return self.idempotent(aid,key,'legacy_v3.supersede',{'target':target,'data':data},act)

    def admission(self, aid, msg, delivery=None,*,_context=None):
        result=super().admission(aid,msg,delivery,_context=_context)
        if (self._has_v3() and result['state']=='eligible' and result['priority']!=0 and delivery is not None
            and self.db.execute('SELECT 1 FROM legacy_v3_deliveries WHERE message=? AND agent=?',(msg['id'],aid)).fetchone()):
            return {'state':'deferred','reason':'LEGACY_PENDING_INDEX_ONLY','priority':70,
                    'entry':'legacy-pending; explicit open/legacy-ack; receipts unchanged'}
        return result

    def _queue_deliveries_sql(self, *, presentation=False):
        query=super()._queue_deliveries_sql(presentation=presentation)
        if self._has_v3() and presentation:
            # Only correction rows can satisfy the priority-zero exception to
            # the historical-index gate. Avoid rescanning all other v3 rows.
            query+=''' AND (m.kind='correction' OR NOT EXISTS(
                SELECT 1 FROM legacy_v3_deliveries old
                WHERE old.message=d.message AND old.agent=d.agent))'''
        return query

    def _pending_count(self, aid):
        if not self._has_v3():
            return super()._pending_count(aid)
        return self.db.execute('SELECT count(*) '+self._queue_deliveries_sql()+''' AND NOT EXISTS(
            SELECT 1 FROM legacy_v3_deliveries old
            WHERE old.message=d.message AND old.agent=d.agent)''',(aid,)).fetchone()[0]

    def legacy_pending(self, aid, after_seq=0, limit=5):
        self.agent(aid);bounded_int(after_seq,'after_seq',0,2**63-1);bounded_int(limit,'limit',1,100)
        require(self._has_v3(),'no v3 migration')
        base=''' FROM deliveries d JOIN messages m ON m.id=d.message JOIN legacy_v3_messages l ON l.message=m.id
                  WHERE d.agent=? AND d.handled_at IS NULL'''
        total=self.db.execute('SELECT count(*)'+base,(aid,)).fetchone()[0]
        inactive=self.db.execute("SELECT count(*)"+base+" AND m.lifecycle!='stored'",(aid,)).fetchone()[0]
        rows=[dict(r) for r in self.db.execute('''SELECT m.seq,m.id,l.original,m.sender,l.kind,l.status,l.version,m.lifecycle,
            d.read_at,d.handled_at,l.unreviewed,l.summary_missing'''+base+' AND m.seq>? ORDER BY m.seq LIMIT ?',(aid,after_seq,limit))]
        next_seq=rows[-1]['seq'] if rows else after_seq
        return {'pending_total':total,'inactive_pending':inactive,'items':rows,'next_after_seq':next_seq,
                'has_more':bool(self.db.execute('SELECT 1'+base+' AND m.seq>? LIMIT 1',(aid,next_seq)).fetchone()),
                'semantics':'all unhandled v3 recipients including inactive items; list does not read/handle/accept'}

    def legacy_status(self):
        if not self._has_v3(): return None
        return {'import':dict(self.db.execute('SELECT * FROM legacy_v3_import').fetchone()),
                'pending':{a[0]:{k:v for k,v in self.legacy_pending(a[0],limit=1).items() if k in ('pending_total','inactive_pending')}
                           for a in self.db.execute('SELECT id FROM agents WHERE active=1')},
                'retained_rows':self.db.execute('SELECT count(*) FROM legacy_v3_rows').fetchone()[0],
                'missing_historical_fields':['evidence_size','delivery_created','alert_created','agent_checkpoint_time'],
                'session_binding':'not migrated; actual Hook observation and explicit join required'}

    def legacy_row(self, table, key):
        require(self._has_v3(),'no v3 migration')
        row=self.db.execute('SELECT data,sha256 FROM legacy_v3_rows WHERE table_name=? AND row_key=?',(table,key)).fetchone()
        require(row is not None,'unknown legacy row; composite keys are canonical JSON arrays')
        return {'table':table,'key':key,'data':loads(row['data']),'sha256':row['sha256'],'raw_snapshot_record':True}

    def legacy_evidence(self, sha256):
        require(self._has_v3(),'no v3 migration')
        row=self.db.execute('SELECT * FROM legacy_v3_evidence WHERE sha256=?',(sha256,)).fetchone()
        require(row is not None,'no recovered historical bytes for this hash')
        from .common import safe_path,digest
        p=safe_path(self.root,row['ref'],must_exist=True)
        require(digest(p.read_bytes())==sha256,'recovered historical bytes changed')
        return {'sha256':sha256,'ref':row['ref'],'provenance':loads(row['provenance']),
                'warning':'original path drift/missing warnings remain; recovery is not mathematical revalidation'}

    def legacy_versions(self, offset=0, limit=20):
        require(self._has_v3(),'no v3 migration')
        bounded_int(offset,'offset',0,2**31-1);bounded_int(limit,'limit',1,100)
        total=self.db.execute("SELECT count(*) FROM legacy_v3_ids WHERE category='version'").fetchone()[0]
        rows=[]
        for r in self.db.execute("SELECT original,target FROM legacy_v3_ids WHERE category='version' ORDER BY original LIMIT ? OFFSET ?",(limit,offset)):
            o=self.db.execute('SELECT * FROM objects WHERE id=?',(r['target'],)).fetchone()
            require(o is not None,'LEGACY_V3_INCOMPATIBLE: mapped historical version is missing')
            rows.append({'original':r['original'],'object':r['target'],'owner':o['owner'],
                         'historical_manifest':loads(o['manifest']),'warnings':self._check_manifest(loads(o['manifest']))})
        stable=self.legacy_row('meta','stable')['data']['value']
        goal=self.db.execute("SELECT data FROM legacy_v3_rows WHERE table_name='meta' AND row_key='goal'").fetchone()
        return {'stable':stable,'versions':rows,'total':total,'offset':offset,
                'next_offset':offset+len(rows) if offset+len(rows)<total else None,
                'goal_evidence':loads(loads(goal[0])['value']) if goal else None,
                'goal_current_warnings':self._legacy_goal_warnings(),
                'current_native_stable':dict(v) if (v:=self.db.execute("SELECT * FROM labels WHERE name='Stable'").fetchone()) else None,
                'stable_unset_is_preserved':stable=='UNSET'}

    def _legacy_goal_warnings(self):
        if not self._has_v3():return []
        goal=self.db.execute("SELECT data FROM legacy_v3_rows WHERE table_name='meta' AND row_key='goal'").fetchone()
        if not goal:return [{'reason':'GOAL_UNREGISTERED'}]
        refs=[]
        for e in loads(loads(goal[0])['value']):
            name=e['path']
            if name.startswith(('cowork/','.agents/','.codex/','skills/')) or name in ('AGENTS.md','AGENTS.override.md'):name='cowork/legacy-v3/files/'+name
            refs.append({'ref':name+('#'+e['anchor'] if e['anchor'] else ''),'sha256':e['sha256'],'size':None})
        return self._check_manifest(refs)

    def set_label(self,session,name,object_id,expected_rev):
        if self._has_v3() and name=='Stable':require(not self._legacy_goal_warnings(),'fixed original Goal changed/unavailable; explicit user review required before Stable change')
        return super().set_label(session,name,object_id,expected_rev)

    def legacy_ack(self, session, mid, disposition='handled', note=''):
        require(self._has_v3(),'no v3 migration')
        require(disposition in {'handled','irrelevant'},'legacy disposition must be handled or irrelevant')
        note=text(note,'legacy acknowledgement note',240,empty=disposition=='handled')
        with self.tx():
            aid=self.actor(session);m=self._msg(mid);mid=m['id']
            require(self.db.execute('SELECT 1 FROM legacy_v3_deliveries WHERE message=? AND agent=?',(mid,aid)).fetchone(), 'not an imported delivery')
            d=self.db.execute('SELECT * FROM deliveries WHERE message=? AND agent=?',(mid,aid)).fetchone()
            require(d and d['read_at'] is not None,'read your own delivery before legacy acknowledgement')
            value='legacy_'+disposition
            if d['handled_at'] is not None:
                require((d['disposition'],d['note'])==(value,note),'historical receipt differs; no overwrite')
                return {'id':mid,'duplicate':True,'handled_at':d['handled_at']}
            self.db.execute('UPDATE deliveries SET handled_at=?,disposition=?,note=? WHERE message=? AND agent=?',(self.now(),value,note,mid,aid))
            self.event('legacy_v3.delivery_handled',aid,mid,{'disposition':disposition,'not_adoption_or_acceptance':True})
            return {'id':mid,'handled':True,'semantics':'handled is not endorsement, task acceptance or request completion'}

    def legacy_recovery_lines(self, aid, session, epoch):
        if not self._has_v3() or self.db.execute('SELECT 1 FROM legacy_v3_presentations WHERE session=? AND epoch=?',(session,epoch)).fetchone(): return []
        return [f'V3 history retained: legacy-pending --agent {aid}. Historical receipts unchanged; review only when relevant.']

    def legacy_recovery_emitted(self, session, epoch, batch):
        if self._has_v3() and epoch is not None:
            self.db.execute('INSERT OR IGNORE INTO legacy_v3_presentations VALUES(?,?,?,?)',(session,epoch,batch,self.now()))

    def team(self):
        result=super().team()
        if self._has_v3():
            for a in result:
                r=self.db.execute("SELECT data FROM legacy_v3_rows WHERE table_name='agents' AND row_key=?",(a['id'],)).fetchone()
                if r: a['legacy_v3_checkpoint']=loads(r[0]);a['checkpoint_time_known']=a['updated']!=0
        return result

    def inspect_state(self, limit=20, *, details=False):
        result=super().inspect_state(limit,details=details)
        if self._has_v3():
            result['legacy_v3']=self.legacy_status() if details else {
                'compatibility':'v3-migration-1','history_access':'legacy-status; legacy-pending',
                'automatic_history_replay':False}
            for item in result['messages']:
                m=self._msg(item['id'],metadata_only=True)
                if 'legacy_v3' in m:
                    item['legacy_v3']=m['legacy_v3'] if details else {
                        k:m['legacy_v3'][k] for k in ('status','version','unreviewed','summary_missing')}
                    item['needs_review'] |= bool(m['legacy_v3']['unreviewed'] or m['legacy_v3']['summary_missing'])
                    if details:
                        warnings=self._provenance(item['id'])
                        item['needs_review'] |= bool(warnings)
                        item['provenance_warning_count']=len(warnings)
                        item['review_warning_reasons']=sorted({w['reason'] for w in warnings})
        return result

    def hot_view(self, session=None):
        rows=super().hot_view(session)
        if not self._has_v3():return rows
        label=self.db.execute("SELECT object_id FROM labels WHERE name='Stable'").fetchone()
        stable=label[0] if label else None
        result=[]
        for row in rows:
            m=self._msg(row['id'])
            if 'legacy_v3' not in m or m['legacy_v3']['version']=='framework-independent' or stable in m['scopes']:
                result.append(row)
        return result

    def doctor(self):
        result=super().doctor()
        if self._has_v3():
            result['migration_compatibility']='v3-migration-1 compatibility enabled'
            result['legacy_v3']=self.legacy_status()
            result['warnings'].append('V3_HISTORY_COMPATIBILITY: original dispositions, claims and pending index use legacy-* commands')
            if self._legacy_goal_warnings():result['warnings'].append('FIXED_GOAL_NEEDS_USER_REVIEW')
            for row in self.db.execute("SELECT target FROM legacy_v3_ids WHERE category='version'"):
                version=self.db.execute('SELECT manifest FROM objects WHERE id=?',(row[0],)).fetchone()
                if not version or self._check_manifest(loads(version[0])):
                    result['warnings'].append('LEGACY_VERSION_DEFINITION_NEEDS_REVIEW')
                    break
        return result
