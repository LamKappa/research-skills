"""Current-use release and provenance through typed collaboration messages."""
from unittest import mock

from helpers import Engine, ProjectCase
from cowork_next.common import CoworkError, digest, loads
from cowork_next.output import response_chars


def enable_legacy_alias(case, original, target):
    from test_field_legacy import LEGACY_SCHEMA
    case.e.db.executescript(LEGACY_SCHEMA)
    case.e.db.execute("INSERT INTO meta VALUES('migration','v3-migration-1')")
    case.e.db.execute("INSERT INTO legacy_v3_import VALUES(?,?,?,?,?,?,?,?)",
                      ("v3", "0" * 64, "1" * 64, case.e.project_id, str(case.root), str(case.root),
                       "v3-migration-1", case.clock()))
    case.e.db.execute("INSERT INTO legacy_v3_ids VALUES('message',?,?)", (original, target))
    case.e.close()
    case.e = Engine(case.root, clock=case.clock)


class CurrentUsageLifecycleTests(ProjectCase):
    def release_events(self):
        return list(self.e.db.execute("SELECT * FROM events WHERE kind='dependency.released' ORDER BY seq"))

    def test_release_preserves_results_graph_receipts_and_other_registrations(self):
        source = self.publish(to={"b": "original source recipient"})["id"]
        child = self.publish(to={}, depends_on=[source])["id"]
        self.e.use("s-b", source, "stable")
        self.e.use("s-b", source, "other-stage")
        self.e.use("s-c", source, "stable")
        messages = [tuple(r) for r in self.e.db.execute("SELECT * FROM messages ORDER BY seq")]
        dependencies = [tuple(r) for r in self.e.db.execute("SELECT * FROM dependencies")]
        delivery = dict(self.row(source, "b"))
        result = self.e.unuse("s-b", source, "stable")
        self.assertTrue(result["released"])
        self.assertEqual(result["registration"]["agent"], "b")
        self.assertEqual(result["registration"]["message"], source)
        self.assertEqual(result["registration"]["scope"], "stable")
        self.assertEqual([tuple(r) for r in self.e.db.execute("SELECT * FROM usages ORDER BY agent,scope")],
                         [("b", source, "other-stage"), ("c", source, "stable")])
        self.assertEqual(messages, [tuple(r) for r in self.e.db.execute("SELECT * FROM messages ORDER BY seq")])
        self.assertEqual(dependencies, [tuple(r) for r in self.e.db.execute("SELECT * FROM dependencies")])
        self.assertEqual(delivery, dict(self.row(source, "b")))
        self.assertEqual(self.e._ancestors(child), {source, child})
        self.assertNotIn(source, self.e._current_dependency_closure("b", None, self.e._work("b")))

    def test_release_ends_critical_priority_but_keeps_existing_correction_delivery(self):
        source = self.publish(scopes=["experimental"], to={"b": "earlier recipient"})["id"]
        child = self.publish(scopes=["experimental"], to={}, depends_on=[source])["id"]
        self.e.use("s-b", child, "stable")
        self.protect("b", scopes=["stable"])
        notice = self.e.correct("s-c", self.key(), source, "challenge", "Check this source premise")["id"]
        self.assertEqual(self.e.admission("b", self.e._msg(notice))["reason"], "CURRENT_DEPENDENCY_REVIEW")
        self.e.unuse("s-b", child, "stable")
        self.assertEqual(self.e.admission("b", self.e._msg(notice))["state"], "deferred")
        self.assertIsNotNone(self.row(notice, "b"))
        self.assertTrue(self.e._provenance(child))

    def test_explicit_focus_dependency_survives_usage_release(self):
        source = self.publish(to={})["id"]
        self.e.use("s-b", source, "stable")
        self.protect("b", scopes=["stable"], dependencies=[source])
        self.e.unuse("s-b", source, "stable")
        focus = self.e.db.execute("SELECT * FROM focus WHERE agent='b'").fetchone()
        self.assertEqual(loads(focus["dependencies"]), [source])
        self.assertIn(source, self.e._current_dependency_closure("b", focus, self.e._work("b")))

    def test_release_is_idempotent_and_can_release_inactive_sources(self):
        source = self.publish(to={})["id"]
        self.e.use("s-b", source, "stable")
        self.e.correct("s-a", self.key(), source, "withdraw", "The original result was withdrawn")
        self.assertTrue(self.e.unuse("s-b", source, "stable")["released"])
        before = "\n".join(self.e.db.iterdump())
        repeated = self.e.unuse("s-b", source, "stable")
        self.assertTrue(repeated["idempotent"])
        self.assertFalse(repeated["released"])
        self.assertEqual(before, "\n".join(self.e.db.iterdump()))
        self.assertEqual(len(self.release_events()), 1)
        self.assertEqual(self.e._msg(source)["lifecycle"], "withdrawn")

    def test_each_release_records_first_actual_use_in_its_interval(self):
        source = self.publish(to={})["id"]
        first_use = self.clock()
        self.e.use("s-b", source, "stable")
        self.clock.step()
        self.e.use("s-b", source, "stable")
        self.clock.step()
        first = self.e.unuse("s-b", source, "stable")
        self.assertEqual(first["registration"]["used_at"], first_use)
        self.clock.step()
        second_use = self.clock()
        self.e.use("s-b", source, "stable")
        self.clock.step()
        second = self.e.unuse("s-b", source, "stable")
        self.assertEqual(second["registration"]["used_at"], second_use)
        self.assertGreater(second["registration"]["used_event"], first["registration"]["used_event"])
        for event, result in zip(self.release_events(), (first, second)):
            self.assertEqual(loads(event["data"])["registration"], result["registration"])

    def test_migrated_registration_without_use_event_has_unknown_time(self):
        source = self.publish(to={})["id"]
        with self.e.tx():
            self.e.db.execute("INSERT INTO usages VALUES(?,?,?)", ("b", source, "stable"))
        released = self.e.unuse("s-b", source, "stable")
        self.assertTrue(released["released"])
        self.assertIsNone(released["registration"]["used_at"])
        self.assertIsNone(released["registration"]["used_event"])

    def test_unbound_session_cannot_release_a_registered_usage(self):
        source = self.publish(to={})["id"]
        self.e.use("s-b", source, "stable")
        before = "\n".join(self.e.db.iterdump())
        with self.assertRaises(CoworkError):
            self.e.unuse("unbound-session", source, "stable")
        self.assertEqual(before, "\n".join(self.e.db.iterdump()))

    def test_legacy_alias_releases_its_canonical_registration(self):
        source = self.publish(to={})["id"]
        enable_legacy_alias(self, "legacy-source", source)
        self.e.use("s-b", "legacy-source", "stable")
        released = self.e.unuse("s-b", "legacy-source", "stable")
        self.assertTrue(released["released"])
        self.assertEqual(released["registration"]["message"], source)
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM usages").fetchone()[0], 0)


class TypedMessageDependencyTests(ProjectCase):
    def answer(self, rid, source, key=None):
        self.e.open_message("s-d", rid)
        return self.e.respond("s-d", key or self.key(), rid, "answer", "The source establishes the requested rule",
                              depends_on=[source])["reply"]

    def test_source_correction_reaches_answer_consumers_and_blocks_resolution(self):
        source = self.publish("b", to={})["id"]
        rid = self.request()["id"]
        answer = self.answer(rid, source)
        self.assertIsNone(self.row(source, "a"))
        self.assertEqual(self.e._ancestors(answer), {source, answer})
        self.e.open_message("s-a", answer)
        notice = self.e.correct("s-b", self.key(), source, "withdraw", "The premise is no longer valid")["id"]
        self.assertIsNotNone(self.row(notice, "a"))
        self.assertTrue(any(p.get("message") == source for p in self.e._provenance(answer)))
        with self.assertRaises(CoworkError):
            self.e.resolve("s-a", rid, "Attempt to close against an invalidated answer")
        revised_source = self.publish("b", to={}, body="Corrected premise")["id"]
        revised_answer = self.answer(rid, revised_source)
        self.e.open_message("s-a", revised_answer)
        self.assertEqual(self.e.resolve("s-a", rid, "The revised answer closes this dependency")["state"], "resolved")
        self.assertEqual(self.e._ancestors(answer), {source, answer})

    def test_thread_reply_dependency_propagates_to_published_descendants(self):
        parent = self.publish(to={"d": "discussion participant"}, create_thread=True)["id"]
        source = self.publish("b", to={})["id"]
        reply = self.e.reply("s-d", self.key(), parent, "Apply this independent source", depends_on=[source])["id"]
        downstream = self.publish(to={}, depends_on=[reply])["id"]
        self.assertEqual(self.e._ancestors(downstream), {source, reply, downstream})
        notice = self.e.correct("s-b", self.key(), source, "challenge", "The source requires review")["id"]
        self.assertIsNotNone(self.row(notice, "a"))
        affected = {r[0] for r in self.e.db.execute("SELECT target FROM alerts WHERE source=?", (notice,))}
        self.assertEqual(affected, {source, reply, downstream})

    def test_typed_dependencies_validate_provenance_before_any_write(self):
        source_path = self.root / "source.md"
        source_path.write_text("Original evidence")
        source = self.publish("b", to={}, evidence=["source.md"])["id"]
        rid = self.request()["id"]
        self.e.open_message("s-d", rid)
        source_path.write_text("Changed evidence")
        for method in ("respond", "reply"):
            for deps in ([source], ["missing-source"], "not-a-list"):
                with self.subTest(method=method, dependencies=deps):
                    before = "\n".join(self.e.db.iterdump())
                    with self.assertRaises(CoworkError):
                        if method == "respond":
                            self.e.respond("s-d", self.key(), rid, "answer", "An answer", depends_on=deps)
                        else:
                            self.e.reply("s-d", self.key(), rid, "A reply", depends_on=deps)
                    self.assertEqual(before, "\n".join(self.e.db.iterdump()))

    def test_empty_dependencies_keep_historical_fingerprints_and_positional_arguments(self):
        rid = self.request()["id"]
        self.e.open_message("s-d", rid)
        (self.root / "answer.md").write_text("Answer evidence")
        answer_key = self.key()
        answer_body = "An answer with the original positional evidence argument"
        answer = self.e.respond("s-d", answer_key, rid, "answer", answer_body, 0, ["answer.md"])
        old_payload = {"id": rid, "action": "answer", "answer": answer_body, "defer_seconds": 0,
                       "evidence": ["answer.md"]}
        row = self.e.db.execute("SELECT fingerprint FROM idempotency WHERE actor='d' AND key=?", (answer_key,)).fetchone()
        self.assertEqual(row[0], digest({"operation": "respond", "payload": old_payload}))
        self.assertEqual(answer, self.e.respond("s-d", answer_key, rid, "answer", answer_body, 0,
                                                ["answer.md"], depends_on=[]))
        reply_key = self.key()
        reply_body = "A reply with the original positional evidence argument"
        reply = self.e.reply("s-d", reply_key, rid, reply_body, ["answer.md"])
        old_payload = {"parent": rid, "body": reply_body, "evidence": ["answer.md"]}
        row = self.e.db.execute("SELECT fingerprint FROM idempotency WHERE actor='d' AND key=?", (reply_key,)).fetchone()
        self.assertEqual(row[0], digest({"operation": "reply", "payload": old_payload}))
        self.assertEqual(reply, self.e.reply("s-d", reply_key, rid, reply_body, ["answer.md"], depends_on=[]))

    def test_nonempty_dependencies_are_part_of_idempotency(self):
        first = self.publish("b", to={})["id"]
        second = self.publish("b", to={})["id"]
        rid = self.request()["id"]
        self.e.open_message("s-d", rid)
        for method in ("respond", "reply"):
            with self.subTest(method=method):
                key = self.key()
                def call(deps):
                    if method == "respond":
                        return self.e.respond("s-d", key, rid, "answer", "An answer", depends_on=deps)
                    return self.e.reply("s-d", key, rid, "A reply", depends_on=deps)
                result = call([first, second, first])
                self.assertEqual(result, call([second, first]))
                before = "\n".join(self.e.db.iterdump())
                with self.assertRaises(CoworkError):
                    call([first])
                with self.assertRaises(CoworkError):
                    call([])
                self.assertEqual(before, "\n".join(self.e.db.iterdump()))

    def test_typed_dependency_aliases_write_only_canonical_graph_edges(self):
        source = self.publish("b", to={})["id"]
        rid = self.request()["id"]
        enable_legacy_alias(self, "legacy-source", source)
        answer = self.answer(rid, "legacy-source")
        reply = self.e.reply("s-d", self.key(), rid, "Reply using preserved evidence",
                             depends_on=["legacy-source"])["id"]
        self.assertEqual(self.e._ancestors(answer), {answer, source})
        self.assertEqual(self.e._ancestors(reply), {reply, source})
        self.assertEqual(list(self.e.db.execute("PRAGMA foreign_key_check")), [])

    def test_typed_dependency_alias_and_canonical_retries_share_identity(self):
        source = self.publish("b", to={})["id"]
        rid = self.request()["id"]
        enable_legacy_alias(self, "legacy-source", source)
        self.e.open_message("s-d", rid)
        for method in ("respond", "reply"):
            with self.subTest(method=method):
                key = self.key()
                def call(deps):
                    if method == "respond":
                        return self.e.respond("s-d", key, rid, "answer", "An answer", depends_on=deps)
                    return self.e.reply("s-d", key, rid, "A reply", depends_on=deps)
                result = call(["legacy-source", source])
                before = "\n".join(self.e.db.iterdump())
                self.assertEqual(result, call([source]))
                self.assertEqual(result, call(["legacy-source"]))
                self.assertEqual(before, "\n".join(self.e.db.iterdump()))

    def test_metadata_and_full_expose_direct_dependencies_without_parent_bodies(self):
        source = self.publish("b", to={}, body="Independent evidence. " * 2000)["id"]
        intermediate = self.publish("b", to={}, depends_on=[source], body="Derived evidence. " * 2000)["id"]
        rid = self.request()["id"]
        answer = self.answer(rid, intermediate)
        # Isolate the new direct-reference projection from the existing
        # provenance validator, which independently checks ancestor metadata.
        for view in ("metadata", "full"):
            with self.subTest(view=view), mock.patch.object(self.e, "_provenance", return_value=[]), \
                    mock.patch.object(self.e, "_msg", wraps=self.e._msg) as load:
                result = self.e.open_message("s-a", answer, view=view)
                self.assertEqual(result["depends_on"], [intermediate])
                self.assertNotIn(source, result["depends_on"])
                self.assertEqual([call.args[0] for call in load.call_args_list], [answer])
                if view == "metadata":
                    self.assertTrue(load.call_args.kwargs["metadata_only"])
                    self.assertIsNone(self.row(answer, "a")["read_at"])
        self.assertNotIn("depends_on", self.e.open_message("s-a", answer, view="body"))

    def test_complete_dependency_lists_obey_atomic_metadata_and_full_budgets(self):
        sources = [self.publish("b", to={})["id"] for _ in range(32)]
        rid = self.request()["id"]
        self.e.open_message("s-d", rid)
        answer = self.e.respond("s-d", self.key(), rid, "answer", "An answer with all declared premises",
                                depends_on=sources)["reply"]
        for view in ("metadata", "full"):
            with self.subTest(view=view):
                complete = self.e._message_view(self.e._msg(answer), view, 0, 8000, 128000)
                self.assertEqual(complete["depends_on"], sorted(sources))
                required = response_chars(self.e, complete)
                self.assertGreater(required, 1000)
                before = "\n".join(self.e.db.iterdump())
                with self.assertRaisesRegex(CoworkError, "response needs"):
                    self.e.open_message("s-a", answer, view=view, budget=required - 1)
                self.assertEqual(before, "\n".join(self.e.db.iterdump()))
                self.assertIsNone(self.row(answer, "a")["read_at"])
        delivered = self.e.open_message("s-a", answer, view="full", budget=128000)
        self.assertEqual(delivered["depends_on"], sorted(sources))


class CurrentUsagePageTests(ProjectCase):
    def test_usage_pages_are_bounded_readonly_and_do_not_hydrate_sources(self):
        sources = [self.publish(to={}, body="Source body is not part of this index. " * 1000)["id"]
                   for _ in range(23)]
        for mid in sources:
            self.e.use("s-b", mid, "stable")
        self.e.use("s-b", sources[0], "other-stage")
        self.e.use("s-c", sources[0], "stable")
        self.e.unuse("s-b", sources[-1], "stable")
        before = "\n".join(self.e.db.iterdump())
        items = []
        cursors = set()
        cursor = None
        with Engine(self.root, readonly=True, clock=self.clock) as reader, \
                mock.patch.object(reader, "_msg", side_effect=AssertionError("must not load messages")), \
                mock.patch.object(reader, "_provenance", side_effect=AssertionError("must not check provenance")):
            for _ in range(30):
                page = reader.usage_page(agent="b", scope="stable", cursor=cursor, budget=1200)
                self.assertEqual(page["total"], 22)
                self.assertLessEqual(response_chars(reader, page), 1200)
                items.extend(page["items"])
                cursor = page["next_cursor"]
                self.assertEqual(page["has_more"], cursor is not None)
                if cursor is None:
                    break
                self.assertTrue(page["items"])
                self.assertNotIn(cursor, cursors)
                cursors.add(cursor)
            else:
                self.fail("usage pagination did not terminate")
            self.assertGreater(len(cursors), 0)
            self.assertEqual(reader.usage_page(agent="b")["total"], 23)
        self.assertEqual([item["message"] for item in items], sorted(sources[:-1]))
        for item in items:
            self.assertEqual(set(item), {"type", "agent", "message", "scope", "metadata_hint"})
            self.assertEqual((item["type"], item["agent"], item["scope"]), ("usage", "b", "stable"))
            self.assertEqual(item["metadata_hint"], f"open --id {item['message']} --view metadata")
        self.assertEqual(before, "\n".join(self.e.db.iterdump()))

    def test_usage_cursor_binds_filter_and_expires_after_release(self):
        sources = [self.publish(to={})["id"] for _ in range(8)]
        for mid in sources:
            self.e.use("s-b", mid, "stable")
            self.e.use("s-c", mid, "stable")
        first = self.e.usage_page(agent="b", scope="stable", budget=1000)
        cursor = first["next_cursor"]
        self.assertTrue(cursor)
        for filters in ({"agent": "c", "scope": "stable"}, {"agent": "b", "scope": "other-stage"}):
            with self.subTest(filters=filters), self.assertRaisesRegex(CoworkError, "first page"):
                self.e.usage_page(**filters, cursor=cursor)
        rest = self.e.usage_page(agent="b", scope="stable", cursor=cursor, budget=128000)
        self.assertEqual([item["message"] for item in first["items"] + rest["items"]], sorted(sources))
        self.e.unuse("s-b", sources[-1], "stable")
        with self.assertRaisesRegex(CoworkError, "first page"):
            self.e.usage_page(agent="b", scope="stable", cursor=cursor)
        self.assertEqual(self.e.usage_page(agent="b", scope="stable")["total"], 7)

    def test_empty_usage_page_and_invalid_filters(self):
        empty = self.e.usage_page(agent="b", budget=1000)
        self.assertEqual(empty["kind"], "uses")
        self.assertEqual(empty["items"], [])
        self.assertEqual(empty["total"], 0)
        self.assertFalse(empty["has_more"])
        self.assertIsNone(empty["next_cursor"])
        self.assertLessEqual(response_chars(self.e, empty), 1000)
        for filters in ({"agent": "unknown-agent"}, {"agent": "b", "scope": "../unsafe"}):
            with self.subTest(filters=filters), self.assertRaises(CoworkError):
                self.e.usage_page(**filters)
