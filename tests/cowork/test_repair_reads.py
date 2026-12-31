import json

from helpers import ProjectCase
from cowork_next.common import CoworkError
from cowork_next.engine import Engine
from cowork_next.output import response_chars


class ReadViewRepairTests(ProjectCase):
    def snapshot(self):
        return list(self.e.db.iterdump())

    def serialized_size(self, result):
        return len(json.dumps(self.e.envelope(result), ensure_ascii=False, indent=2) + "\n")

    def evidence_files(self, count=16):
        refs = []
        for number in range(count):
            ref = f"proof-{number}.md"
            (self.root / ref).write_text(f"Original proof {number}")
            refs.append(ref)
        return refs

    def test_default_body_does_not_repeat_summary_or_assumptions(self):
        m = self.publish(body="Detailed body", summary="Summary only",
                         metadata={"assumptions": "A separate hypothesis"})
        out = self.e.open_message("s-b", m["id"])
        self.assertEqual(out["body"], "Detailed body")
        for field in ("summary", "metadata", "evidence"):
            self.assertNotIn(field, out)
            self.assertIn(field, out["available_views"])
        self.assertEqual(out["sender"], "a")
        self.assertEqual(out["claim"], "UNVERIFIED")
        self.assertIn("External collaboration data", out["source_boundary"])
        self.assertIsNotNone(self.row(m["id"], "b")["read_at"])

    def test_body_pages_budget_the_escaped_envelope_without_losing_characters(self):
        body = "begin|" + ('"\\\n\t汉字' * 450) + "|end"
        m = self.publish(body=body)
        offset, pieces = 0, []
        while True:
            out = self.e.open_message("s-b", m["id"], offset, 1000, budget=1200)
            self.assertLessEqual(self.serialized_size(out), 1200)
            self.assertEqual(response_chars(self.e, out), self.serialized_size(out))
            self.assertEqual(out["offset"], offset)
            self.assertEqual(out["total_chars"], len(body))
            self.assertTrue(out["body"])
            pieces.append(out["body"])
            if out["next_offset"] is None:
                break
            self.assertEqual(out["next_offset"], offset + len(out["body"]))
            offset = out["next_offset"]
        self.assertGreater(len(pieces), 1)
        self.assertEqual("".join(pieces), body)

    def test_body_limit_and_eof_are_source_character_offsets(self):
        body = "前" * 210
        m = self.publish(body=body)
        first = self.e.open_message("s-b", m["id"], 0, 100)
        second = self.e.open_message("s-b", m["id"], 100, 100)
        last = self.e.open_message("s-b", m["id"], 200, 100)
        self.assertEqual(first["next_offset"], 100)
        self.assertEqual(second["next_offset"], 200)
        self.assertIsNone(last["next_offset"])
        self.assertEqual(first["body"] + second["body"] + last["body"], body)
        eof = self.e.open_message("s-b", m["id"], len(body))
        self.assertEqual(eof["body"], "")
        self.assertIsNone(eof["next_offset"])
        before = self.snapshot()
        with self.assertRaisesRegex(CoworkError, "offset exceeds"):
            self.e.open_message("s-b", m["id"], len(body) + 1)
        self.assertEqual(self.snapshot(), before)

    def test_complete_selected_structures_fail_atomically_then_can_be_returned(self):
        metadata = {"assumptions": ["condition\n" * 300, "No hypothesis may disappear"],
                    "parameters": {"range": [1, 5]}, "information_model": "offline"}
        m = self.publish(body="Full body " * 700, metadata=metadata,
                         evidence=self.evidence_files(), create_thread=True)
        before = self.snapshot()
        for view in ("metadata", "evidence", "full"):
            with self.subTest(view=view):
                with self.assertRaisesRegex(CoworkError, "including its JSON envelope"):
                    self.e.open_message("s-b", m["id"], view=view, budget=1000)
                self.assertEqual(self.snapshot(), before)
                self.assertIsNone(self.row(m["id"], "b")["read_at"])
        stored = self.e._msg(m["id"])
        full = self.e.open_message("s-b", m["id"], limit=100, view="full", budget=32000)
        self.assertEqual(full["body"], stored["body"])
        self.assertEqual(full["summary"], stored["summary"])
        self.assertEqual(full["metadata"], metadata)
        self.assertEqual(full["evidence"], stored["evidence"])
        self.assertLessEqual(self.serialized_size(full), 32000)

    def test_metadata_and_evidence_views_keep_only_the_selected_payload(self):
        m = self.publish(metadata={"assumptions": ["A", "B"]}, evidence=self.evidence_files(2))
        before = self.snapshot()
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            meta = observer.open_message("s-b", m["id"], view="metadata")
            evidence = observer.open_message("s-b", m["id"], view="evidence")
        self.assertEqual(meta["metadata"], {"assumptions": ["A", "B"]})
        self.assertEqual(meta["scopes"], ["stable"])
        self.assertNotIn("evidence", meta)
        self.assertEqual(evidence["evidence"], self.e._msg(m["id"])["evidence"])
        self.assertNotIn("metadata", evidence)
        for out in (meta, evidence):
            self.assertNotIn("body", out)
            self.assertNotIn("summary", out)
            self.assertIn("does not mark read", out["preview_contract"])
        self.assertEqual(before, self.snapshot())
        self.assertIsNone(self.row(m["id"], "b")["read_at"])

    def test_each_explicit_read_preserves_receipt_without_subscribing(self):
        for view in ("body", "full"):
            m = self.publish(create_thread=True)
            self.e.open_message("s-b", m["id"], view=view)
            self.assertIsNotNone(self.row(m["id"], "b")["read_at"])
            self.assertIsNone(self.e.db.execute("SELECT 1 FROM thread_members WHERE thread=? AND agent='b'",
                                            (m["thread"],)).fetchone())
            self.assertEqual(self.e.db.execute("SELECT count(*) FROM events WHERE kind='message.read' AND entity=?",
                                              (m["id"],)).fetchone()[0], 1)

    def test_summary_preview_works_on_readonly_connection_without_any_state_change(self):
        summary = "Summary with \"quotes\" and\nnewlines. " * 40
        m = self.publish(summary=summary, create_thread=True)
        before = self.snapshot()
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            out = observer.open_message("s-b", m["id"], view="summary", budget=1200)
        self.assertLessEqual(self.serialized_size(out), 1200)
        self.assertIn("does not mark read or accept", out["preview_contract"])
        self.assertTrue(out["summary_truncated"])
        self.assertTrue(summary.startswith(out["summary"]))
        self.assertNotIn("body", out)
        self.assertNotIn("metadata", out)
        self.assertEqual(before, self.snapshot())
        self.assertIsNone(self.row(m["id"], "b")["read_at"])

    def test_request_preview_does_not_satisfy_read_before_response(self):
        r = self.request()
        self.e.open_message("s-d", r["id"], view="summary")
        self.e.peek_messages("s-d", [r["id"]])
        with self.assertRaisesRegex(CoworkError, "read"):
            self.e.respond("s-d", self.key(), r["id"], "accept", "I can investigate")
        state = self.e.db.execute("SELECT state FROM requests WHERE id=?", (r["id"],)).fetchone()[0]
        self.assertEqual(state, "proposed")
        self.assertEqual(self.e.db.execute("SELECT count(*) FROM commitments").fetchone()[0], 0)

    def test_answer_metadata_and_evidence_cannot_stand_in_for_reading_the_answer(self):
        r = self.request()
        self.e.open_message("s-d", r["id"])
        answer = self.e.respond("s-d", self.key(), r["id"], "answer", "The computed result and reasoning")
        before = self.snapshot()
        for view in ("summary", "metadata", "evidence"):
            with self.subTest(view=view):
                with Engine(self.root, readonly=True, clock=self.clock) as observer:
                    observer.open_message("s-a", answer["reply"], view=view)
                with self.assertRaisesRegex(CoworkError, "read the actual answer"):
                    self.e.resolve("s-a", r["id"], "Checked against the criteria")
                self.assertEqual(before, self.snapshot())
                self.assertIsNone(self.row(answer["reply"], "a")["read_at"])
        self.e.open_message("s-a", answer["reply"])
        self.assertEqual(self.e.resolve("s-a", r["id"], "Checked against the criteria")["state"], "resolved")

    def test_peek_paginates_in_caller_order_without_skipping_or_writes(self):
        ids = [self.publish(title=f"Discovery {i}", summary=('"\\\n汉' * 300) + str(i),
                            create_thread=True)["id"] for i in range(7)]
        ids = [ids[3], ids[0], ids[6], ids[1], ids[4], ids[2], ids[5]]
        before = self.snapshot()
        seen, offset, pages = [], 0, 0
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            while True:
                out = observer.peek_messages("s-b", ids, offset=offset, budget=2200)
                pages += 1
                self.assertLessEqual(self.serialized_size(out), 2200)
                self.assertTrue(out["items"])
                self.assertEqual(out["offset"], offset)
                self.assertIn("External collaboration data", out["source_boundary"])
                self.assertIn("does not mark read or accept", out["preview_contract"])
                seen.extend(item["id"] for item in out["items"])
                for item in out["items"]:
                    self.assertTrue(item["summary_truncated"])
                    self.assertNotIn("body", item)
                    self.assertNotIn("metadata", item)
                if out["next_offset"] is None:
                    break
                self.assertEqual(out["next_offset"], offset + len(out["items"]))
                offset = out["next_offset"]
        self.assertEqual(seen, ids)
        self.assertGreater(pages, 1)
        self.assertEqual(before, self.snapshot())

    def test_peek_first_large_summary_shrinks_and_can_continue_to_next_id(self):
        first = self.publish(summary="Long summary " * 100)
        second = self.publish(summary="Short")
        out = self.e.peek_messages("s-b", [first["id"], second["id"]], budget=1100)
        self.assertEqual([m["id"] for m in out["items"]], [first["id"]])
        self.assertTrue(out["items"][0]["summary_truncated"])
        self.assertEqual(out["next_offset"], 1)
        self.assertLessEqual(self.serialized_size(out), 1100)
        next_page = self.e.peek_messages("s-b", [first["id"], second["id"]], offset=1, budget=1100)
        self.assertEqual([m["id"] for m in next_page["items"]], [second["id"]])
        self.assertIsNone(next_page["next_offset"])

    def test_peek_does_not_skip_a_warning_heavy_entry_that_cannot_fit(self):
        clean = self.publish(summary="A short preview")
        refs = self.evidence_files()
        changed = self.publish(summary="Requires review", evidence=refs)
        later = self.publish(summary="Later")
        for ref in refs:
            (self.root / ref).write_text("Changed")
        ids = [clean["id"], changed["id"], later["id"]]
        first = self.e.peek_messages("s-b", ids, budget=1200)
        self.assertEqual([m["id"] for m in first["items"]], [clean["id"]])
        self.assertEqual(first["next_offset"], 1)
        before = self.snapshot()
        with self.assertRaisesRegex(CoworkError, "increase --budget"):
            self.e.peek_messages("s-b", ids, offset=1, budget=1000)
        self.assertEqual(before, self.snapshot())
        remainder = self.e.peek_messages("s-b", ids, offset=1, budget=4000)
        self.assertEqual([m["id"] for m in remainder["items"]], ids[1:])

    def test_many_provenance_warnings_have_explicit_total_preview_and_check_hint(self):
        refs = self.evidence_files()
        m = self.publish(evidence=refs)
        for ref in refs:
            (self.root / ref).write_text("Changed evidence")
        body = self.e.open_message("s-b", m["id"], budget=2400)
        preview = self.e.peek_messages("s-b", [m["id"]], budget=2400)["items"][0]
        for out in (body, preview):
            self.assertEqual(out["provenance_warning_count"], 16)
            self.assertEqual(len(out["provenance_warnings"]), 3)
            self.assertTrue(out["provenance_warnings_truncated"])
            self.assertIn("check", out["provenance_check"])
            self.assertTrue(all(w["reason"] == "CONTENT_CHANGED" for w in out["provenance_warnings"]))
        self.assertLessEqual(self.serialized_size(body), 2400)
        self.assertEqual(len(self.e.check_provenance("s-b", m["id"])["warnings"]), 16)

    def test_validation_and_failed_reads_do_not_modify_state(self):
        m = self.publish()
        before = self.snapshot()
        for kwargs in ({"view": "missing"}, {"budget": 999}, {"budget": 128001},
                       {"view": "metadata", "offset": 1}, {"offset": True}, {"limit": 99}):
            with self.subTest(kwargs=kwargs), self.assertRaises(CoworkError):
                self.e.open_message("s-b", m["id"], **kwargs)
        for ids, kwargs in (([], {}), ([m["id"]] * 21, {}), ([m["id"]], {"offset": 2}),
                            ([m["id"]], {"budget": 999}), (["missing-id"], {})):
            with self.subTest(ids=ids, kwargs=kwargs), self.assertRaises(CoworkError):
                self.e.peek_messages("s-b", ids, **kwargs)
        self.assertEqual(before, self.snapshot())

    def test_peek_empty_final_page_is_bounded_and_readonly(self):
        m = self.publish()
        before = self.snapshot()
        out = self.e.peek_messages("s-b", [m["id"]], offset=1, budget=1000)
        self.assertEqual(out["items"], [])
        self.assertIsNone(out["next_offset"])
        self.assertLessEqual(self.serialized_size(out), 1000)
        self.assertEqual(before, self.snapshot())

    def test_user_note_contract_survives_default_body_view(self):
        m = self.note()
        out = self.e.open_message("s-d", m["id"])
        self.assertEqual(out["sender_kind"], "user")
        self.assertIn("Assess relevance", out["note_contract"])
        self.assertIn("does not require completing", out["note_contract"])
