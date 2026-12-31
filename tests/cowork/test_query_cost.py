from unittest.mock import patch

from helpers import ProjectCase
from cowork_next.common import CoworkError, loads
from cowork_next.engine import Engine


class QueryCostTests(ProjectCase):
    def test_legacy_discover_api_filters_before_metadata_reads_and_keeps_ten_item_limit(self):
        for _ in range(12):
            self.publish(tags=['unrelated'], body='z' * 4000)
        matches = [self.publish(tags=['needle'], summary='Matched result', body='q' * 4000)['id']
                   for _ in range(12)]
        with patch.object(self.e, '_msg', wraps=self.e._msg) as fetch:
            missing, counts = self.capture_reads(self.e, lambda: self.e.discover('s-b', ['absent']))
            self.assertEqual(missing['candidates'], [])
            self.assertEqual(fetch.call_count, 0)
            self.assertEqual(counts['body_characters'], 0)
        with patch.object(self.e, '_msg', wraps=self.e._msg) as fetch:
            found, counts = self.capture_reads(self.e, lambda: self.e.discover('s-b', ['needle']))
            self.assertEqual([item['id'] for item in found['candidates']], matches[-10:][::-1])
            self.assertEqual(fetch.call_count, 10)
            self.assertTrue(all(call.kwargs.get('metadata_only') for call in fetch.call_args_list))
            self.assertEqual(counts['body_characters'], 0)

    def capture_reads(self, engine, action):
        counts = {'body_characters': 0, 'discovery_rows': 0, 'discovery_summary_characters': 0}
        previous = engine.db.row_factory

        def row(cursor, values):
            names = [column[0] for column in cursor.description]
            if 'body' in names:
                counts['body_characters'] += len(values[names.index('body')] or '')
            if names == ['id', 'title', 'summary', 'scopes', 'tags', 'claim']:
                counts['discovery_rows'] += 1
                counts['discovery_summary_characters'] += len(values[2])
            return previous(cursor, values)

        engine.db.row_factory = row
        try:
            return action(), counts
        finally:
            engine.db.row_factory = previous

    def test_summary_observer_omits_body_reads_and_reuses_each_request(self):
        requests = [self.request(question='q' * 4000)['id'] for _ in range(4)]
        latest = self.publish(body='z' * 64000, summary='Visible summary')['id']
        before = '\n'.join(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            with patch.object(reader, '_msg', wraps=reader._msg) as fetch:
                result, counts = self.capture_reads(reader, lambda: reader.inspect_state(limit=1))
            self.assertEqual(counts['body_characters'], 0)
            self.assertEqual(fetch.call_count, len(requests) + 1)
            self.assertEqual([item['id'] for item in result['messages']], [latest])
            self.assertEqual(result['messages'][0]['summary'], 'Visible summary')
            self.assertNotIn('body', result['messages'][0])
            self.assertEqual({item['id'] for item in result['open_requests']}, set(requests))
            self.assertEqual(reader.db.total_changes, 0)
        self.assertEqual('\n'.join(self.e.db.iterdump()), before)

    def test_summary_observer_output_matches_full_message_fetching(self):
        self.request(question='Question details')
        self.publish(body='z' * 64000, summary='Precise visible summary')
        expected = self.e.inspect_state(limit=2)
        original = self.e._msg
        with patch.object(self.e, '_msg', side_effect=lambda mid, **kwargs: original(mid)):
            fully_fetched = self.e.inspect_state(limit=2)
        self.assertEqual(expected, fully_fetched)

    def test_reused_observer_refreshes_only_approved_configuration(self):
        mid = self.publish(to={'b': 'Relevant finding'})['id']
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            first = reader.inspect_state(limit=1)
            self.assertEqual(first['config_rev'], 1)
            self.assertEqual(first['messages'][0]['recipients'][0]['state'], 'eligible')
            path = self.root / 'cowork/project.toml'
            original = path.read_text()
            restricted = original.replace('id = "a"\n', 'id = "a"\ncollaborators = []\n')
            path.write_text(restricted)
            self.e.apply_config(restricted, self.e.config_rev)
            before = '\n'.join(self.e.db.iterdump())
            for content in (restricted, original):
                # A later, un-applied on-disk edit must not override revision 2.
                path.write_text(content)
                current = reader.inspect_state(limit=1)
                self.assertEqual(current['config_rev'], 2)
                self.assertEqual(current['messages'][0]['id'], mid)
                self.assertEqual(current['messages'][0]['recipients'][0]['reason'], 'COLLABORATION_BOUNDARY')
                self.assertEqual(reader.db.total_changes, 0)
            self.assertEqual('\n'.join(self.e.db.iterdump()), before)

    def test_detailed_observer_preserves_body_and_evidence(self):
        body = 'details ' * 7000
        mid = self.publish(body=body)['id']
        result, counts = self.capture_reads(self.e, lambda: self.e.inspect_state(limit=1, details=True))
        self.assertEqual(result['messages'][0]['id'], mid)
        self.assertEqual(result['messages'][0]['body'], body.strip())
        self.assertEqual(result['messages'][0]['evidence'], [])
        self.assertEqual(counts['body_characters'], len(body.strip()))
        self.assertIsNone(self.row(mid, 'b')['read_at'])

    def test_route_explanation_uses_metadata_without_read_receipt(self):
        mid = self.publish(body='z' * 64000)['id']
        before = '\n'.join(self.e.db.iterdump())
        result, counts = self.capture_reads(self.e, lambda: self.e.explain(mid, 'b'))
        self.assertEqual(counts['body_characters'], 0)
        self.assertTrue(result['stored_delivery'])
        self.assertTrue(result['not_a_read_receipt'])
        self.assertEqual(result['admission']['state'], 'eligible')
        self.assertEqual('\n'.join(self.e.db.iterdump()), before)

    def test_discover_unmatched_and_empty_tags_do_not_fetch_summaries(self):
        for _ in range(12):
            self.publish(to={}, tags=['other'], summary='s' * 1600, body='z' * 64000)
        before = '\n'.join(self.e.db.iterdump())
        for tags in (['absent'], []):
            with self.subTest(tags=tags):
                result, counts = self.capture_reads(self.e, lambda: self.e.discover_page('s-b', tags, budget=1000))
                self.assertEqual(result['items'], [])
                self.assertEqual(result['total'], 0)
                self.assertEqual(counts, {'body_characters': 0, 'discovery_rows': 0, 'discovery_summary_characters': 0})
        self.assertEqual('\n'.join(self.e.db.iterdump()), before)

    def test_discover_fetches_each_match_once_with_stable_order_and_pagination(self):
        ids = []
        for index in range(9):
            tags = ['needle', 'other'] if index % 2 else ['other']
            ids.append(self.publish(to={}, tags=tags, title=f'Match {index}', summary='s' * 1600)['id'])
        for _ in range(5):
            self.publish(to={}, tags=['Needle'], summary='Unmatched case')
        output, counts = self.capture_reads(self.e, lambda: self.e.discover_page(
            's-b', ['other', 'needle', 'other'], view='full', budget=128000))
        self.assertEqual([item['id'] for item in output['items']], ids[::-1])
        self.assertEqual(counts['discovery_rows'], len(ids))
        self.assertEqual(counts['discovery_summary_characters'], len(ids) * 1600)
        self.assertEqual(counts['body_characters'], 0)
        first = self.e.discover_page('s-b', ['other', 'needle'], budget=1600)
        self.assertIsNotNone(first['next_cursor'])
        self.publish(to={}, tags=['unrelated'])
        second = self.e.discover_page('s-b', ['needle', 'other'], budget=128000, cursor=first['next_cursor'])
        self.assertEqual([item['id'] for item in first['items'] + second['items']], ids[::-1])
        self.publish(to={}, tags=['needle'])
        with self.assertRaisesRegex(CoworkError, 'restart'):
            self.e.discover_page('s-b', ['needle', 'other'], cursor=first['next_cursor'])

    def request_data(self, blocker):
        return {'target': 'd', 'type': 'collaboration', 'request_key': 'long-blocker-question',
                'question': 'Evaluate the finite instance.', 'criteria': 'Return its exact cost.',
                'blocker': blocker, 'scopes': ['stable']}

    def test_full_long_blocker_is_retained_and_route_summary_is_explicit(self):
        blocker = 'b' * 1200
        data = self.request_data(blocker)
        key = self.key()
        result = self.e.request('s-a', key, data)
        mid = result['id']
        self.assertEqual(self.e.db.execute('SELECT blocker FROM requests WHERE id=?', (mid,)).fetchone()[0], blocker)
        self.assertEqual(self.e._msg(mid, metadata_only=True)['metadata']['blocker'], blocker)
        self.assertEqual(self.e.db.execute('SELECT blocker FROM request_waiters WHERE request=? AND agent=?', (mid, 'a')).fetchone()[0], blocker)
        reason = loads(self.row(mid, 'd')['route'])['reason']
        self.assertLessEqual(len(reason), 600)
        self.assertTrue(reason.startswith('Blocker summary: '))
        self.assertIn('full blocker retained', reason)
        self.assertEqual(self.e.request('s-a', key, data), result)
        with self.assertRaisesRegex(CoworkError, 'different|conflict|reused'):
            self.e.request('s-a', key, {**data, 'blocker': blocker[:-1] + 'c'})

    def test_late_joiner_keeps_full_blocker_with_bounded_answer_route(self):
        data = self.request_data('Original purpose')
        rid = self.e.request('s-a', self.key(), data)['id']
        self.e.open_message('s-d', rid)
        answer = self.e.respond('s-d', self.key(), rid, 'answer', 'The instance cost is finite.')['reply']
        blocker = 'j' * 1200
        joined_data = {**data, 'blocker': blocker}
        key = self.key()
        joined = self.e.request('s-b', key, joined_data)
        self.assertTrue(joined['joined'])
        self.assertEqual(joined['id'], rid)
        self.assertEqual(self.e.db.execute('SELECT blocker FROM request_waiters WHERE request=? AND agent=?', (rid, 'b')).fetchone()[0], blocker)
        self.assertEqual(self.e.db.execute('SELECT blocker FROM requests WHERE id=?', (rid,)).fetchone()[0], 'Original purpose')
        route = loads(self.row(answer, 'b')['route'])
        self.assertEqual(route['code'], 'JOINED_EXISTING_REQUEST')
        self.assertLessEqual(len(route['reason']), 600)
        self.assertTrue(route['reason'].startswith('Blocker summary: '))
        self.assertIsNone(self.row(answer, 'b')['read_at'])
        self.assertEqual(self.e.request('s-b', key, joined_data), joined)

    def test_short_route_reason_is_unchanged_and_overlong_blocker_is_rejected(self):
        blocker = 's' * 600
        result = self.e.request('s-a', self.key(), self.request_data(blocker))
        self.assertEqual(loads(self.row(result['id'], 'd')['route'])['reason'], blocker)
        before = '\n'.join(self.e.db.iterdump())
        with self.assertRaises(CoworkError):
            self.e.request('s-a', self.key(), self.request_data('x' * 1201))
        self.assertEqual('\n'.join(self.e.db.iterdump()), before)
