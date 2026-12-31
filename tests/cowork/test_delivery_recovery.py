import io
from unittest.mock import patch

from helpers import CONFIG, ProjectCase
from cowork_next.common import loads
from cowork_next.engine import Engine
from cowork_next.hooks import handle_hook


class DeliveryRecoveryTests(ProjectCase):
    def configure(self, **values):
        raw = CONFIG + '\n' + '\n'.join(f'{key} = {value}' for key, value in values.items()) + '\n'
        (self.root / 'cowork/project.toml').write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)

    def session(self):
        return dict(self.e.db.execute("SELECT * FROM sessions WHERE id='s-b'").fetchone())

    def maintenance(self, prefix):
        row = self.e.db.execute('SELECT value FROM maintenance WHERE key=?', (prefix + ':s-b',)).fetchone()
        return row[0] if row else None

    def hook(self, event):
        out, err = io.StringIO(), io.StringIO()
        payload = {'hook_event_name': event, 'session_id': 's-b', 'cwd': str(self.root),
                   'tool_name': 'fixture-tool', 'turn_id': self.key(), 'tool_use_id': self.key()}
        with patch('cowork_next.store.time.time', self.clock):
            self.assertEqual(handle_hook(self.root, payload, out, err, fixture=True), 0)
        self.assertEqual(err.getvalue(), '')
        return out.getvalue()

    def compact_request(self):
        self.e.sync('s-b', restore=True)
        self.clock.step(10)
        self.assertEqual(self.hook('PostCompact'), '')
        self.clock.step(1)
        self.assertIsNotNone(self.maintenance('restore-pending'))

    def test_cancelled_hook_recovery_retries_same_epoch_inside_debounce(self):
        self.compact_request()
        original_emit = Engine.emit

        def change_focus_then_emit(engine, bid, writer):
            self.protect(target='b', scopes=['stable'], progress='Changed after preparation')
            return original_emit(engine, bid, writer)

        with patch.object(Engine, 'emit', change_focus_then_emit):
            self.assertEqual(self.hook('PreToolUse'), '')
        before = self.session()
        self.assertIsNotNone(self.maintenance('restore-pending'))
        self.assertIsNotNone(self.maintenance('presentation-recovery'))
        self.clock.step(1)
        retry = self.hook('PostToolUse')
        self.assertIn('Cowork resume:', retry)
        self.assertIn('Bound identity=b;', retry)
        self.assertIn('Do not reload all history.', retry)
        after = self.session()
        self.assertEqual(after['epoch'], before['epoch'])
        self.assertEqual(after['last_recovery'], before['last_recovery'])
        self.assertGreater(after['used_chars'], before['used_chars'])
        self.assertIsNone(self.maintenance('restore-pending'))
        self.assertIsNone(self.maintenance('presentation-recovery'))
        self.assertNotIn('Cowork resume:', self.hook('PreToolUse'))

    def test_config_cancelled_recovery_retries_after_debounce_without_new_epoch(self):
        self.compact_request()
        batch = self.e.prepare('s-b', restore=True, explicit=True)
        before = self.session()
        self.configure(batch_chars=400, recovery_chars=600)
        self.assertFalse(self.e.emit(batch['id'], lambda _: self.fail('stale batch emitted')))
        self.clock.step(30)
        retry = self.e.prepare('s-b', explicit=True)
        self.assertIn('Cowork resume:', retry['text'])
        self.assertEqual(retry['epoch'], before['epoch'])
        self.assertEqual(self.session()['last_recovery'], before['last_recovery'])
        self.assertEqual(self.session()['used_chars'], before['used_chars'])
        self.assertTrue(self.e.emit(retry['id'], lambda _: None))
        self.assertIsNone(self.maintenance('restore-pending'))

    def test_live_lease_does_not_acknowledge_recovery(self):
        self.compact_request()
        batch = self.e.prepare('s-b', restore=True, explicit=True)
        before = self.session()
        pending = self.maintenance('restore-pending')
        self.assertEqual(self.hook('PreToolUse'), '')
        self.assertEqual(self.session(), before)
        self.assertEqual(self.maintenance('restore-pending'), pending)
        self.clock.step(self.e.policy['presentation_lease_seconds'] + 1)
        self.assertIn('Cowork resume:', self.hook('PostToolUse'))
        row = self.e.db.execute('SELECT status FROM batches WHERE id=?', (batch['id'],)).fetchone()
        self.assertEqual(row[0], 'emitted')
        self.assertEqual(self.session()['epoch'], before['epoch'])
        self.assertIsNone(self.maintenance('restore-pending'))

    def test_failed_writer_and_readonly_observation_cannot_acknowledge_recovery(self):
        self.compact_request()
        batch = self.e.prepare('s-b', restore=True, explicit=True)
        pending = self.maintenance('presentation-recovery')
        before = self.session()
        with self.assertRaises(BrokenPipeError):
            self.e.emit(batch['id'], lambda _: (_ for _ in ()).throw(BrokenPipeError()))
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            observer.team()
        self.assertEqual(self.maintenance('presentation-recovery'), pending)
        self.assertIsNotNone(self.maintenance('restore-pending'))
        self.assertEqual(self.session(), before)
        self.clock.step(self.e.policy['presentation_lease_seconds'] + 1)
        retry = self.e.prepare('s-b', restore=True, explicit=True)
        self.assertEqual(retry['id'], batch['id'])
        self.assertTrue(self.e.emit(retry['id'], lambda _: None))
        self.assertIsNone(self.maintenance('presentation-recovery'))
        self.assertIsNone(self.maintenance('restore-pending'))

    def test_same_hook_receipt_retries_failed_recovery_after_lease_then_stays_quiet(self):
        self.compact_request()
        payload = {'hook_event_name': 'PreToolUse', 'session_id': 's-b', 'cwd': str(self.root),
                   'tool_name': 'fixture-tool', 'turn_id': 'retry-turn', 'tool_use_id': 'retry-use'}

        class ClosedOutput(io.StringIO):
            def write(self, text):
                raise BrokenPipeError('fixture closed output')

        error = io.StringIO()
        with patch('cowork_next.store.time.time', self.clock):
            self.assertEqual(handle_hook(self.root, payload, ClosedOutput(), error, fixture=True), 0)
        self.assertIn('degraded', error.getvalue())
        before = self.session()
        self.assertEqual(before['used_chars'], 0)
        self.assertIsNotNone(self.maintenance('presentation-recovery'))
        self.assertIsNotNone(self.maintenance('restore-pending'))

        def retry():
            output, error = io.StringIO(), io.StringIO()
            with patch('cowork_next.store.time.time', self.clock):
                self.assertEqual(handle_hook(self.root, payload, output, error, fixture=True), 0)
            self.assertEqual(error.getvalue(), '')
            return output.getvalue()

        self.assertEqual(retry(), '')  # The original preparation still owns its lease.
        self.assertEqual(self.session(), before)
        self.clock.step(self.e.policy['presentation_lease_seconds'] + 1)
        restored = retry()
        self.assertIn('Cowork resume:', restored)
        self.assertIn('Bound identity=b;', restored)
        self.assertIn('Do not reload all history.', restored)
        after = self.session()
        self.assertEqual(after['epoch'], before['epoch'])
        self.assertEqual(after['last_recovery'], before['last_recovery'])
        self.assertGreater(after['used_chars'], 0)
        self.assertIsNone(self.maintenance('presentation-recovery'))
        self.assertIsNone(self.maintenance('restore-pending'))
        self.assertEqual(retry(), '')
        self.assertEqual(self.session(), after)
        observed = self.e.db.execute("SELECT count FROM hook_observations WHERE session='s-b' "
                                     "AND event='PreToolUse' AND origin='fixture'").fetchone()
        self.assertEqual(observed[0], 1)

    def test_partial_recovery_cannot_consume_remaining_budget_or_reset_it(self):
        self.compact_request()
        batch = self.e.prepare('s-b', restore=True, explicit=True)
        self.protect(target='b', scopes=['stable'], progress='Invalidate prepared recovery')
        self.assertFalse(self.e.emit(batch['id'], lambda _: self.fail('stale batch emitted')))
        # Model an already charged context with less than one complete recovery
        # block remaining. A retry must neither clip the block nor reset charges.
        with self.e.tx():
            self.e.db.execute("UPDATE sessions SET used_chars=? WHERE id='s-b'",
                              (self.e.policy['epoch_chars'] - 50,))
        before = self.session()
        self.clock.step(30)
        self.assertIsNone(self.e.prepare('s-b', restore=True, explicit=True))
        after = self.session()
        self.assertEqual(after['used_chars'], before['used_chars'])
        self.assertEqual(after['epoch'], before['epoch'])
        self.assertEqual(after['last_recovery'], before['last_recovery'])
        self.assertIsNotNone(self.maintenance('restore-pending'))
        self.assertIsNotNone(self.maintenance('presentation-recovery'))

    def test_acknowledgement_does_not_erase_a_newer_compaction_request(self):
        self.compact_request()
        batch = self.e.prepare('s-b', restore=True, explicit=True)
        old = self.maintenance('restore-pending')
        self.clock.step(1)
        self.hook('PostCompact')
        new = self.maintenance('restore-pending')
        self.assertNotEqual(new, old)
        self.assertTrue(self.e.emit(batch['id'], lambda _: None))
        self.assertEqual(self.maintenance('restore-pending'), new)
        self.clock.step(4)
        self.assertIn('Cowork resume:', self.hook('PreToolUse'))
        self.assertIsNone(self.maintenance('restore-pending'))

    def test_recovery_snapshot_marks_only_complete_core_block(self):
        self.configure(recovery_chars=600)
        batch = self.e.prepare('s-b', restore=True, explicit=True)
        snapshot = loads(batch['snapshot'])
        self.assertTrue(snapshot['recovery_included'])
        self.assertIn('Cowork resume:', batch['text'])
        self.assertIn('Bound identity=b;', batch['text'])
        self.assertIn('Do not reload all history.', batch['text'])
        self.assertIsNotNone(self.maintenance('presentation-recovery'))
        self.assertLessEqual(len(batch['text']), 600)

    def test_deduplicated_observation_cannot_reopen_completed_recovery(self):
        self.compact_request()
        self.assertIn('Cowork resume:', self.hook('PreToolUse'))
        self.assertIsNone(self.maintenance('restore-pending'))
        before = '\n'.join(self.e.db.iterdump())
        # PostCompact currently has no stable call ID and is not deduplicated by
        # record_hook. Honor an explicit duplicate result without inventing one
        # from equal turns/payloads, which may represent two real compactions.
        with patch.object(Engine, 'record_hook', return_value={'duplicate': True, 'bound': True}):
            self.assertEqual(self.hook('PostCompact'), '')
        self.assertEqual('\n'.join(self.e.db.iterdump()), before)

    def narrow_budget(self):
        self.configure(batch_chars=400, recovery_chars=600)
        for _ in range(3):
            self.e.sync('s-b')

    def test_long_ordinary_index_is_visible_without_creating_read_receipt(self):
        self.narrow_budget()
        mid = self.publish(scopes=['x' * 128, 'y' * 128], to={'b': 'Relevant result'})['id']
        result = self.e.sync('s-b')
        self.assertIn(mid, result['text'])
        self.assertIn('type=discovery', result['text'])
        self.assertIn('Metadata omitted; open --view metadata.', result['text'])
        self.assertLessEqual(len(result['text']), 400)
        self.assertEqual(self.row(mid, 'b')['emissions'], 1)
        self.assertIsNone(self.row(mid, 'b')['read_at'])
        self.assertIsNone(self.row(mid, 'b')['handled_at'])

    def test_long_clarification_keeps_request_identity_and_state(self):
        self.narrow_budget()
        oid = 'o' * 128
        self.object(oid, owner='b')
        rid = self.request(target='b', typ='clarification', object=oid,
                           scopes=['x' * 128, 'y' * 128])['id']
        result = self.e.sync('s-b')
        self.assertIn(rid, result['text'])
        self.assertIn('request_type=clarification state=proposed', result['text'])
        self.assertIn('logical_request=' + rid, result['text'])
        self.assertIn('Metadata omitted;', result['text'])
        self.assertLessEqual(len(result['text']), 400)
        self.assertEqual(self.e.request_status(rid)['state'], 'proposed')
        self.assertIsNone(self.row(rid, 'b')['read_at'])

    def test_compact_followup_preserves_invitation_and_logical_request(self):
        self.narrow_budget()
        rid = self.request(target='b', scopes=['x' * 128, 'y' * 128])['id']
        followup = self.e.followup('s-a', self.key(), rid, 'An additional condition')['id']
        result = self.e.sync('s-b')
        self.assertIn(followup, result['text'])
        self.assertIn('logical_request=' + rid, result['text'])
        self.assertIn('Invitation: accept/defer/decline; no automatic obligation.', result['text'])
        self.assertLessEqual(len(result['text']), 400)
        self.assertEqual(self.row(rid, 'b')['emissions'], 0)
        self.assertEqual(self.row(followup, 'b')['emissions'], 1)
        self.assertEqual(self.e.request_status(rid)['state'], 'proposed')

    def test_compact_writer_failure_has_no_receipt_and_retries_whole_record(self):
        self.narrow_budget()
        mid = self.publish(scopes=['x' * 128, 'y' * 128], to={'b': 'Relevant result'})['id']
        batch = self.e.prepare('s-b', explicit=True)
        before = self.session()
        self.assertIn('Metadata omitted;', batch['text'])
        with self.assertRaises(BrokenPipeError):
            self.e.emit(batch['id'], lambda _: (_ for _ in ()).throw(BrokenPipeError()))
        self.assertEqual(self.session()['used_chars'], before['used_chars'])
        self.assertEqual(self.row(mid, 'b')['emissions'], 0)
        self.clock.step(self.e.policy['presentation_lease_seconds'] + 1)
        retry = self.e.prepare('s-b', explicit=True)
        self.assertEqual(retry['id'], batch['id'])
        written = []
        self.assertTrue(self.e.emit(retry['id'], written.append))
        self.assertEqual(written, [batch['text']])
        self.assertEqual(self.row(mid, 'b')['emissions'], 1)

    def test_too_little_room_for_compact_record_does_not_emit_footer_only(self):
        self.narrow_budget()
        mid = self.publish(scopes=['x' * 128, 'y' * 128], to={'b': 'Relevant result'})['id']
        with self.e.tx():
            self.e.db.execute("UPDATE sessions SET used_chars=? WHERE id='s-b'",
                              (self.e.policy['epoch_chars'] - 50,))
        self.assertEqual(self.e.sync('s-b'), {'text': '', 'batch': None})
        self.assertEqual(self.row(mid, 'b')['emissions'], 0)
        self.assertIsNone(self.row(mid, 'b')['read_at'])

    def test_full_index_keeps_metadata_when_it_fits(self):
        mid = self.publish()['id']
        result = self.e.sync('s-b')
        self.assertIn(mid, result['text'])
        self.assertIn('scopes=stable', result['text'])
        self.assertNotIn('Metadata omitted;', result['text'])
