from helpers import ProjectCase
from cowork_next.common import CoworkError


class Bugfix3Tests(ProjectCase):
    def test_answer_rejects_late_nonanswer_actions_without_any_writes(self):
        for action in ['accept', 'defer', 'decline', 'need_more']:
            with self.subTest(action=action):
                rid = self.request()['id']
                self.e.open_message('s-d', rid)
                answer = self.e.respond('s-d', self.key(), rid, 'answer', 'Complete answer')['reply']
                self.e.open_message('s-a', answer)
                before = '\n'.join(self.e.db.iterdump())
                with self.assertRaisesRegex(CoworkError, 'already has an answer'):
                    self.e.respond('s-d', self.key(), rid, action, 'Late action', defer_seconds=60)
                self.assertEqual(before, '\n'.join(self.e.db.iterdump()))
                self.assertEqual(self.e.request_status(rid)['answer'], answer)
                self.assertEqual(self.e.resolve('s-a', rid, 'Actual answer checked')['state'], 'resolved')

    def test_revised_answer_requires_reading_the_new_answer(self):
        rid = self.request()['id']; self.e.open_message('s-d', rid)
        first = self.e.respond('s-d', self.key(), rid, 'answer', 'First answer')['reply']
        self.e.open_message('s-a', first)
        second = self.e.respond('s-d', self.key(), rid, 'answer', 'Corrected answer')['reply']
        self.assertNotEqual(first, second)
        with self.assertRaisesRegex(CoworkError, 'read the actual answer'):
            self.e.resolve('s-a', rid, 'Old read is insufficient')
        self.e.open_message('s-a', second)
        self.assertEqual(self.e.resolve('s-a', rid, 'New answer checked')['state'], 'resolved')

    def test_idempotent_old_accept_does_not_change_current_answer(self):
        rid = self.request()['id']; self.e.open_message('s-d', rid)
        key = self.key(); self.e.respond('s-d', key, rid, 'accept', 'Will investigate')
        answer = self.e.respond('s-d', self.key(), rid, 'answer', 'Complete answer')['reply']
        self.e.respond('s-d', key, rid, 'accept', 'Will investigate')
        self.assertEqual(self.e.request_status(rid)['answer'], answer)

    def test_protected_followup_uses_allowlisted_logical_request(self):
        self.object(); rid = self.request(typ='clarification', object='stable')['id']
        self.e.open_message('s-d', rid)
        self.e.respond('s-d', self.key(), rid, 'answer', 'Partial boundary rule')
        self.protect(scopes=['different-focus'], allowed_requests=[rid])
        followup = self.e.followup('s-a', self.key(), rid, 'PRIVATE_NEW_BOUNDARY')['id']
        unrelated = self.request('b', object='unrelated')['id']
        output = self.e.sync('s-d')['text']
        self.assertIn(followup, output)
        self.assertIn('logical_request=' + rid, output)
        self.assertNotIn('PRIVATE_NEW_BOUNDARY', output)
        self.assertNotIn(unrelated, output)
        self.assertIsNone(self.row(followup, 'd')['read_at'])

    def test_followup_not_stale_parent_gets_limited_context_budget(self):
        config = self.root / 'cowork/project.toml'
        raw = config.read_text().replace('gate_after_checkpoints = 2', 'gate_after_checkpoints = 2\nbatch_chars = 400')
        config.write_text(raw); self.e.apply_config(raw, 1)
        for _ in range(3): self.e.sync('s-d')  # Deliver initial peer-card metadata first.
        rid = self.request()['id']; self.e.open_message('s-d', rid)
        self.e.respond('s-d', self.key(), rid, 'answer', 'Initial answer')
        followup = self.e.followup('s-a', self.key(), rid, 'New boundary condition')['id']
        output = self.e.sync('s-d')['text']
        self.assertIn(followup, output)
        self.assertFalse(any(line.startswith(rid + ' ') for line in output.splitlines()))
        self.assertLessEqual(len(output), 400)

    def test_followup_receipt_matches_committed_admission(self):
        self.object(); rid = self.request(typ='clarification', object='stable')['id']
        self.e.open_message('s-d', rid)
        self.e.respond('s-d', self.key(), rid, 'answer', 'Initial answer')
        self.protect(scopes=['stable'], allowed_requests=[rid])
        result = self.e.followup('s-a', self.key(), rid, 'Boundary convention?')
        committed = self.e.explain(result['id'], 'd')['admission']
        self.assertEqual(result['recipients'][0]['state'], 'eligible')
        self.assertEqual(result['recipients'][0]['state'], committed['state'])

    def test_focused_followup_retains_clarification_type(self):
        self.object(); rid = self.request(typ='clarification', object='stable')['id']
        self.e.open_message('s-d', rid)
        self.e.respond('s-d', self.key(), rid, 'answer', 'First partial answer')
        self.protect(mode='focused', scopes=['stable'])
        followup = self.e.followup('s-a', self.key(), rid, 'Boundary convention?')['id']
        self.assertEqual(self.e.explain(followup, 'd')['admission']['state'], 'eligible')

    def test_followup_closes_after_answer_and_is_not_replayed(self):
        rid = self.request()['id']; self.e.open_message('s-d', rid)
        self.e.respond('s-d', self.key(), rid, 'answer', 'Initial answer')
        followup = self.e.followup('s-a', self.key(), rid, 'Further detail')['id']
        self.e.open_message('s-d', followup)
        self.e.respond('s-d', self.key(), rid, 'answer', 'Detailed answer')
        self.assertEqual(self.e.explain(followup, 'd')['admission']['state'], 'not_applicable')
        self.assertNotIn(followup, self.e.sync('s-d', restore=True)['text'])

    def test_handling_followup_does_not_erase_unanswered_obligation(self):
        self.object(); rid = self.request(typ='clarification', object='stable')['id']
        self.e.open_message('s-d', rid)
        self.e.respond('s-d', self.key(), rid, 'answer', 'Partial answer')
        followup = self.e.followup('s-a', self.key(), rid, 'Still missing detail')['id']
        self.e.open_message('s-d', followup)
        self.e.handle('s-d', followup, 'considered', 'Read, not yet answered')
        self.assertEqual(self.e.explain(followup, 'd')['admission']['state'], 'eligible')
        self.assertIn(followup, self.e.sync('s-d')['text'])

    def test_need_withdrawal_suppresses_queue_but_not_explicit_discovery(self):
        self.e.checkpoint('s-a', 1, {'scopes': ['source'], 'offers': ['transfer']})
        self.e.checkpoint('s-b', 1, {'scopes': ['target'], 'needs': ['transfer']})
        mid = self.publish(scopes=['source'], tags=['transfer'])['id']
        self.e.checkpoint('s-b', 2, {'scopes': ['unrelated'], 'needs': []})
        self.assertEqual(self.e.explain(mid, 'b')['admission']['reason'], 'WORK_NEED_CHANGED')
        self.assertNotIn(mid, self.e.sync('s-b')['text'])
        self.assertIn(mid, [item['id'] for item in self.e.discover('s-b', ['transfer'])['candidates']])

    def test_need_withdrawal_cancels_already_prepared_batch(self):
        self.e.checkpoint('s-a', 1, {'scopes': ['source']})
        self.e.checkpoint('s-b', 1, {'scopes': ['target'], 'needs': ['transfer']})
        mid = self.publish(scopes=['source'], tags=['transfer'])['id']
        batch = self.e.prepare('s-b', explicit=True)
        self.e.checkpoint('s-b', 2, {'needs': []})
        emitted = []
        self.assertFalse(self.e.emit(batch['id'], emitted.append))
        self.assertEqual(emitted, [])
        self.assertIsNone(self.row(mid, 'b')['read_at'])

    def test_new_shared_scope_keeps_a_queued_transfer_relevant(self):
        self.e.checkpoint('s-a', 1, {'scopes': ['source']})
        self.e.checkpoint('s-b', 1, {'scopes': ['target'], 'needs': ['transfer']})
        mid = self.publish(scopes=['source'], tags=['transfer'])['id']
        self.e.checkpoint('s-b', 2, {'scopes': ['source'], 'needs': []})
        self.assertIn(mid, self.e.sync('s-b')['text'])

    def test_explicit_transfer_and_critical_correction_are_not_dropped(self):
        self.e.checkpoint('s-a', 1, {'scopes': ['source']})
        mid = self.publish(scopes=['source'], tags=['transfer'], transfers={'b': 'A specified cross-model method'})['id']
        self.assertIn(mid, self.e.sync('s-b')['text'])
        self.e.use('s-b', mid, 'important-focus')
        self.protect(target='b', scopes=['important-focus'])
        correction = self.e.correct('s-a', self.key(), mid, 'withdraw', 'Source conditions changed')['id']
        self.assertEqual(self.e.explain(correction, 'b')['admission']['priority'], 0)

    def test_inactive_history_does_not_fill_late_answer_queue(self):
        config = self.root / 'cowork/project.toml'
        raw = config.read_text().replace('gate_after_checkpoints = 2', 'gate_after_checkpoints = 2\npending_limit = 5')
        config.write_text(raw); self.e.apply_config(raw, 1)
        for _ in range(5):
            mid = self.publish(to={'b': 'temporary finding'})['id']
            correction = self.e.correct('s-a', self.key(), mid, 'withdraw', 'No longer applies')['id']
            self.e.open_message('s-b', correction)
            self.e.handle('s-b', correction, 'considered', 'Withdrawal reviewed')
        self.assertEqual(self.e._pending_count('b'), 0)
        rid = self.request(request_key='shared-after-history')['id']
        self.e.open_message('s-d', rid)
        answer = self.e.respond('s-d', self.key(), rid, 'answer', 'Full answer')['reply']
        self.assertEqual(self.request('b', request_key='shared-after-history')['id'], rid)
        self.assertIsNotNone(self.row(answer, 'b'))
        self.assertIsNone(self.row(answer, 'b')['read_at'])

    def test_real_live_backpressure_still_rolls_back_late_subscription(self):
        config = self.root / 'cowork/project.toml'
        raw = config.read_text().replace('gate_after_checkpoints = 2', 'gate_after_checkpoints = 2\npending_limit = 5')
        config.write_text(raw); self.e.apply_config(raw, 1)
        for _ in range(5): self.publish(to={'b': 'active finding'})
        rid = self.request(request_key='actually-full')['id']; self.e.open_message('s-d', rid)
        answer = self.e.respond('s-d', self.key(), rid, 'answer', 'Answer')['reply']
        with self.assertRaisesRegex(CoworkError, 'backpressure'):
            self.request('b', request_key='actually-full')
        self.assertEqual(self.e.request_status(rid)['total_waiters'], 1)
        self.assertIsNone(self.row(answer, 'b'))
