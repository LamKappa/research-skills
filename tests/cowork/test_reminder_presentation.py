from helpers import ProjectCase


class ReminderPresentationTests(ProjectCase):
    def change_policy(self, **values):
        path = self.root / 'cowork/project.toml'
        raw = path.read_text() + '\n' + '\n'.join(f'{k} = {v}' for k, v in values.items()) + '\n'
        path.write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)

    def selected(self, output):
        if output['batch'] is None:
            return set()
        return {row[0] for row in self.e.db.execute(
            'SELECT message FROM batch_items WHERE batch=?', (output['batch'],))}

    def ordinary_reply(self):
        parent = self.publish(author='b', to={'a': 'Invited discussion'}, create_thread=True)['id']
        return self.e.reply('s-a', self.key(), parent, 'A scoped reply to the discussion')['id']

    def advance_before_repeat(self):
        self.clock.step(self.e.policy['ordinary_unread_reminder_seconds'] + 1)
        for _ in range(self.e.policy['remind_after_checkpoints'] - 1):
            self.e.sync('s-b')

    def test_same_message_can_be_first_shown_to_another_recipient_immediately(self):
        mid = self.publish(to={'b': 'Relevant result', 'd': 'Relevant result'})['id']
        self.assertIn(mid, self.selected(self.e.sync('s-b')))
        self.assertIn(mid, self.selected(self.e.sync('s-d')))

    def test_minutes_threshold_does_not_bypass_checkpoint_or_epoch_limits(self):
        mid = self.publish()['id']
        self.assertIn(mid, self.selected(self.e.sync('s-b')))
        self.clock.step(121)
        for _ in range(7):
            self.assertNotIn(mid, self.selected(self.e.sync('s-b')))
        self.assertIn(mid, self.selected(self.e.sync('s-b')))
        self.clock.step(121)
        for _ in range(9):
            self.assertNotIn(mid, self.selected(self.e.sync('s-b')))
        self.assertEqual(self.row(mid, 'b')['emissions'], 2)

    def test_read_ordinary_does_not_repeat_in_same_context_after_timer(self):
        mid = self.publish()['id']
        self.e.sync('s-b')
        self.e.open_message('s-b', mid)
        self.clock.step(601)
        for _ in range(10):
            self.assertNotIn(mid, self.selected(self.e.sync('s-b')))
        self.assertIn(mid, self.selected(self.e.sync('s-b', restore=True)))
        self.clock.step(601)
        for _ in range(10):
            self.assertNotIn(mid, self.selected(self.e.sync('s-b')))
        self.assertIsNone(self.row(mid, 'b')['handled_at'])

    def test_fresh_discovery_precedes_old_ordinary_reply_with_one_slot(self):
        self.change_policy(batch_items=1)
        old = self.ordinary_reply()
        self.assertIn(old, self.selected(self.e.sync('s-b')))
        self.advance_before_repeat()
        fresh = self.publish(to={'b': 'A new result'})['id']
        self.assertEqual(self.selected(self.e.sync('s-b')), {fresh})
        self.assertEqual(self.selected(self.e.sync('s-b')), {old})

    def test_fresh_item_gets_small_character_budget_before_old_reply(self):
        self.change_policy(batch_chars=400)
        self.e.sync('s-b')
        old = self.ordinary_reply()
        self.assertIn(old, self.selected(self.e.sync('s-b')))
        self.advance_before_repeat()
        fresh = self.publish(scopes=['s' * 20, 'x' * 120], to={'b': 'New relevant conditions'})['id']
        output = self.e.sync('s-b')
        self.assertEqual(self.selected(output), {fresh})
        self.assertLessEqual(len(output['text']), 400)

    def test_age_reservation_does_not_insert_old_repeat_over_fresh_arrivals(self):
        old = self.ordinary_reply()
        self.e.sync('s-b')
        self.advance_before_repeat()
        fresh = {self.publish(to={'b': 'New relevant information'})['id'] for _ in range(3)}
        self.assertEqual(self.selected(self.e.sync('s-b')), fresh)
        self.assertEqual(self.selected(self.e.sync('s-b')), {old})

    def test_ordinary_repeats_are_limited_to_one_and_rotate(self):
        self.e.sync('s-b')
        mids = {self.publish(to={'b': 'Relevant result'})['id'] for _ in range(3)}
        self.assertEqual(self.selected(self.e.sync('s-b')), mids)
        self.advance_before_repeat()
        shown = []
        for _ in range(3):
            one = self.selected(self.e.sync('s-b'))
            self.assertEqual(len(one), 1)
            shown.extend(one)
        self.assertEqual(set(shown), mids)
        self.assertEqual(len(set(shown)), len(shown))

    def test_new_structured_request_precedes_old_ordinary_reply(self):
        self.change_policy(batch_items=1)
        old = self.ordinary_reply()
        self.e.sync('s-b')
        self.advance_before_repeat()
        request = self.request(target='b', scopes=['stable'])['id']
        self.assertEqual(self.selected(self.e.sync('s-b')), {request})
        self.assertEqual(self.row(old, 'b')['emissions'], 1)

    def test_directly_read_item_is_not_treated_as_new_information(self):
        self.change_policy(batch_items=1)
        self.e.sync('s-b')
        old = self.ordinary_reply()
        self.e.open_message('s-b', old)
        self.clock.step(601)
        fresh = self.note('b')['id']
        self.assertEqual(self.selected(self.e.sync('s-b')), {fresh})
        self.assertEqual(self.selected(self.e.sync('s-b')), {old})

    def test_prepared_unread_repeat_is_cancelled_after_same_context_read(self):
        mid = self.publish()['id']
        self.e.sync('s-b')
        self.advance_before_repeat()
        batch = self.e.prepare('s-b', explicit=True)
        self.assertIn(mid, batch['text'])
        self.e.open_message('s-b', mid)
        self.clock.step(601)
        output = []
        self.assertFalse(self.e.emit(batch['id'], output.append))
        self.assertEqual(output, [])
