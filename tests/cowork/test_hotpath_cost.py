from helpers import Engine, ProjectCase
from cowork_next.common import CoworkError, dumps
from test_field_legacy import LEGACY_SCHEMA


class HotpathCostTests(ProjectCase):
    def traced(self, action):
        statements = []
        self.e.db.set_trace_callback(statements.append)
        try:
            result = action()
        finally:
            self.e.db.set_trace_callback(None)
        return result, statements

    def enable_legacy(self):
        self.e.db.executescript(LEGACY_SCHEMA)
        self.e.db.execute("INSERT INTO meta VALUES('migration','v3-migration-1')")
        self.e.db.execute('INSERT INTO legacy_v3_import VALUES(?,?,?,?,?,?,?,?)',
                          ('v3', '0' * 64, '1' * 64, self.e.project_id, str(self.root),
                           str(self.root), 'v3-migration-1', self.clock()))
        self.e._validate_legacy_shape()

    def test_prepare_batches_all_eligible_check_updates(self):
        mids = [self.publish(to={'b': 'Relevant result'})['id'] for _ in range(40)]
        batch, statements = self.traced(lambda: self.e.prepare('s-b', explicit=True))
        updates = [sql for sql in statements if sql.startswith('UPDATE deliveries SET eligible_checks=')]
        self.assertEqual(len(updates), 1)
        self.assertTrue(all(self.row(mid, 'b')['eligible_checks'] == 1 for mid in mids))
        self.assertEqual(self.e.db.execute('SELECT count(*) FROM batch_items WHERE batch=?',
                                          (batch['id'],)).fetchone()[0], 3)
        receiver_reads = [sql for sql in statements if sql == "SELECT * FROM work WHERE agent='b'"]
        self.assertLessEqual(len(receiver_reads), 3)

    def test_undertaken_checks_still_count_without_output_budget(self):
        self.object(owner='b')
        rid = self.request(target='b', typ='clarification', object='stable', scopes=['stable'])['id']
        self.e.open_message('s-b', rid)
        self.e.handle('s-b', rid, 'considered', 'Read; clarification is still owed')
        self.e.db.execute('UPDATE sessions SET used_chars=? WHERE id=?',
                          (self.e.policy['epoch_chars'], 's-b'))
        before = self.row(rid, 'b')['eligible_checks']
        for _ in range(2):
            self.assertIsNone(self.e.prepare('s-b', explicit=True))
        self.assertEqual(self.row(rid, 'b')['eligible_checks'], before + 2)
        self.assertEqual(self.row(rid, 'b')['emissions'], 0)

    def test_snapshot_reuses_receiver_state_and_matches_regular_admission(self):
        mids = [self.publish(to={'b': 'Relevant result'})['id'] for _ in range(40)]
        pairs = [(self.e._msg(mid, metadata_only=True), self.row(mid, 'b')) for mid in mids]
        expected = [self.e.admission('b', m, d) for m, d in pairs]

        def run():
            with self.e.tx():
                with self.e._admission_snapshot('b') as context:
                    return [self.e.admission('b', m, d, _context=context) for m, d in pairs]

        actual, statements = self.traced(run)
        self.assertEqual(actual, expected)
        for table in ('agents', 'work', 'focus'):
            queries = [sql for sql in statements if sql.startswith('SELECT * FROM ' + table + ' ')]
            self.assertEqual(len(queries), 1, table)

    def test_snapshot_requires_active_scope_and_correct_receiver(self):
        mid = self.publish()['id']
        msg = self.e._msg(mid, metadata_only=True)
        with self.assertRaisesRegex(CoworkError, 'active transaction'):
            with self.e._admission_snapshot('b'):
                pass
        with self.e.tx():
            with self.e._admission_snapshot('b') as context:
                with self.assertRaisesRegex(CoworkError, 'another receiver'):
                    self.e.admission('d', msg, _context=context)
            with self.assertRaisesRegex(CoworkError, 'expired'):
                self.e.admission('b', msg, _context=context)
        with self.e.tx():
            with self.assertRaisesRegex(CoworkError, 'expired'):
                self.e.admission('b', msg, _context=context)

    def test_snapshot_cannot_cross_engine_connections(self):
        mid = self.publish()['id']
        msg = self.e._msg(mid, metadata_only=True)
        with Engine(self.root, readonly=True, clock=self.clock) as other:
            other.db.execute('BEGIN')
            try:
                with self.e.tx():
                    with self.e._admission_snapshot('b') as context:
                        with self.assertRaisesRegex(CoworkError, 'another receiver'):
                            other.admission('b', msg, _context=context)
            finally:
                other.db.rollback()

    def test_combined_ancestor_query_preserves_overlapping_graph_and_empty_roots(self):
        shared = self.publish()['id']
        left = self.publish(depends_on=[shared])['id']
        right = self.publish(depends_on=[shared])['id']
        top = self.publish(depends_on=[left, right])['id']
        roots = {top, right}
        expected = set().union(*(self.e._ancestors(mid) for mid in roots))
        actual, statements = self.traced(lambda: self.e._ancestor_union(roots))
        self.assertEqual(actual, expected)
        self.assertEqual(actual, {shared, left, right, top})
        self.assertEqual(sum(sql.startswith('WITH RECURSIVE') for sql in statements), 1)
        empty, statements = self.traced(lambda: self.e._ancestor_union(set()))
        self.assertEqual(empty, set())
        self.assertEqual(statements, [])

    def test_multiple_corrections_share_one_current_dependency_closure(self):
        roots = [self.publish(to={'b': 'Used result'})['id'] for _ in range(32)]
        for mid in roots:
            self.e.open_message('s-b', mid)
            self.e.use('s-b', mid, 'stable')
        corrections = [self.e.correct('s-a', self.key(), mid, 'challenge', 'Check a missing case')['id']
                       for mid in roots[:6]]
        pairs = [(self.e._msg(mid, metadata_only=True), self.row(mid, 'b')) for mid in corrections]

        def run():
            with self.e.tx():
                with self.e._admission_snapshot('b') as context:
                    return [self.e.admission('b', m, d, _context=context) for m, d in pairs]

        results, statements = self.traced(run)
        self.assertTrue(all(result['priority'] == 0 for result in results))
        self.assertEqual(sum(sql.startswith('WITH RECURSIVE') for sql in statements), 1)
        self.assertEqual(sum(sql.startswith('SELECT message,scope FROM usages') for sql in statements), 1)

    def test_next_snapshot_sees_new_usage_and_changed_work(self):
        mid = self.publish(to={'b': 'Available result'})['id']
        self.e.open_message('s-b', mid)
        correction = self.e.correct('s-a', self.key(), mid, 'challenge', 'Check a missing case')['id']
        msg, delivery = self.e._msg(correction, metadata_only=True), self.row(correction, 'b')

        def priority():
            with self.e.tx():
                with self.e._admission_snapshot('b') as context:
                    return self.e.admission('b', msg, delivery, _context=context)['priority']

        self.assertNotEqual(priority(), 0)
        self.e.use('s-b', mid, 'stable')
        self.assertEqual(priority(), 0)
        work = self.e._work('b')
        self.e.checkpoint('s-b', work['rev'], {'scopes': ['other']})
        self.assertNotEqual(priority(), 0)

    def test_combined_legacy_roots_preserve_aliases_and_shared_ancestors(self):
        ancestor = self.publish()['id']
        child = self.publish(depends_on=[ancestor])['id']
        self.enable_legacy()
        self.e.db.executemany('INSERT INTO legacy_v3_ids VALUES(?,?,?)',
                             [('message', 'old-ancestor', ancestor), ('message', 'old-child', child)])
        roots = {'old-child', ancestor}
        expected = set().union(*(self.e._ancestors(mid) for mid in roots))
        actual, statements = self.traced(lambda: self.e._ancestor_union(roots))
        self.assertEqual(actual, expected)
        self.assertEqual(actual, {ancestor, child})
        self.assertEqual(sum(sql.startswith('WITH RECURSIVE') for sql in statements), 1)
        self.assertEqual(len(statements), 2)

    def test_spilled_legacy_impacts_share_closure_without_hydrating_targets(self):
        used = self.publish(to={'b': 'Used result'})['id']
        unrelated = self.publish(to={'b': 'Other result'})['id']
        self.e.open_message('s-b', used)
        self.e.use('s-b', used, 'stable')
        corrections = [self.e.correct('s-a', self.key(), used, 'challenge', 'Check a missing case')['id']
                       for _ in range(2)]
        self.enable_legacy()
        for mid, target in zip(corrections, (used, unrelated)):
            self.e.db.execute('UPDATE messages SET metadata=? WHERE id=?',
                              (dumps({'affects': [], 'legacy_impact_spill': True}), mid))
            self.e.db.execute('INSERT INTO legacy_v3_impacts VALUES(?,?)', (mid, target))
        pairs = [(self.e._msg(mid, metadata_only=True), self.row(mid, 'b')) for mid in corrections]

        def run():
            with self.e.tx():
                with self.e._admission_snapshot('b') as context:
                    return [self.e.admission('b', m, d, _context=context) for m, d in pairs]

        results, statements = self.traced(run)
        self.assertEqual(results[0]['priority'], 0)
        self.assertNotEqual(results[1]['priority'], 0)
        self.assertEqual(sum(sql.startswith('WITH RECURSIVE') for sql in statements), 1)
        self.assertFalse(any(sql.startswith('SELECT target FROM legacy_v3_impacts') for sql in statements))
