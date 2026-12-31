"""Body read receipts require successful delivery of actual body content."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from helpers import ProjectCase, ROOT
from cowork_next.common import CoworkError
from cowork_next.engine import Engine


class ReadDeliveryTests(ProjectCase):
    def snapshot(self):
        return list(self.e.db.iterdump())

    def answered_request(self):
        request = self.request()["id"]
        self.e.open_message("s-d", request)
        body = "The computed result and the boundary conditions needed to verify it."
        answer = self.e.respond("s-d", self.key(), request, "answer", body)["reply"]
        return request, answer, body

    def test_writer_receives_body_before_read_state_is_recorded(self):
        for view in ("body", "full"):
            with self.subTest(view=view):
                message = self.publish(create_thread=True)
                before = self.snapshot()
                delivered = []

                def writer(result):
                    self.assertEqual(self.snapshot(), before)
                    delivered.append(result)

                result = self.e.open_message("s-b", message["id"], view=view, writer=writer)
                self.assertEqual(delivered, [result])
                self.assertEqual(result["body"], "Details and conditions")
                self.assertIsNotNone(self.row(message["id"], "b")["read_at"])
                self.assertIsNone(self.e.db.execute(
                    "SELECT 1 FROM thread_members WHERE thread=? AND agent='b'",
                    (message["thread"],)).fetchone())

    def test_failed_writer_leaves_no_read_state_and_can_retry(self):
        for view in ("body", "full"):
            with self.subTest(view=view):
                message = self.publish(create_thread=True)
                before = self.snapshot()

                def failed_writer(_):
                    raise BrokenPipeError("response output failed")

                with self.assertRaises(BrokenPipeError):
                    self.e.open_message("s-b", message["id"], view=view, writer=failed_writer)
                self.assertEqual(self.snapshot(), before)
                self.assertFalse(self.e.db.in_transaction)
                delivered = []
                self.e.open_message("s-b", message["id"], view=view, writer=delivered.append)
                self.assertEqual(len(delivered), 1)
                self.assertIsNotNone(self.row(message["id"], "b")["read_at"])
                self.assertEqual(self.e.db.execute(
                    "SELECT count(*) FROM events WHERE kind='message.read' AND entity=?",
                    (message["id"],)).fetchone()[0], 1)

    def test_preview_writers_work_on_readonly_connections_without_receipts(self):
        message = self.publish(create_thread=True)
        before = self.snapshot()
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            for view in ("summary", "metadata", "evidence"):
                with self.subTest(view=view):
                    delivered = []
                    result = observer.open_message("s-b", message["id"], view=view,
                                                   writer=delivered.append)
                    self.assertEqual(delivered, [result])

                    def failed_writer(_):
                        raise BrokenPipeError("preview output failed")

                    with self.assertRaises(BrokenPipeError):
                        observer.open_message("s-b", message["id"], view=view,
                                              writer=failed_writer)
                    self.assertFalse(observer.db.in_transaction)
                    self.assertEqual(self.snapshot(), before)

    def test_readonly_previews_do_not_load_message_bodies(self):
        message = self.publish(body="Long derivation. " * 3000, summary="A useful summary",
                               metadata={"assumptions": "A required condition"})
        before = self.snapshot()
        with Engine(self.root, readonly=True, clock=self.clock) as observer:
            for view in ("summary", "metadata", "evidence", "peek"):
                with self.subTest(view=view):
                    statements = []
                    observer.db.set_trace_callback(statements.append)
                    try:
                        result = (observer.peek_messages("s-b", [message["id"]]) if view == "peek" else
                                  observer.open_message("s-b", message["id"], view=view))
                    finally:
                        observer.db.set_trace_callback(None)
                    queries = [statement for statement in statements
                               if re.search(r"\bFROM\s+messages\b", statement, re.IGNORECASE)]
                    self.assertTrue(queries)
                    for query in queries:
                        self.assertNotRegex(query, r"(?i)\bSELECT\s+\*")
                        self.assertNotRegex(query, r"(?i)\bbody\b")
                    if view == "summary":
                        self.assertEqual(result["summary"], "A useful summary")
                    elif view == "peek":
                        self.assertEqual(result["items"][0]["summary"], "A useful summary")
                    elif view == "metadata":
                        self.assertEqual(result["metadata"], {"assumptions": "A required condition"})
                    else:
                        self.assertEqual(result["evidence"], [])
        self.assertEqual(self.snapshot(), before)

    def test_eof_body_does_not_create_or_refresh_any_read_state(self):
        body = "A nonempty message body"
        message = self.publish(body=body, create_thread=True)
        before = self.snapshot()
        result = self.e.open_message("s-b", message["id"], offset=len(body))
        self.assertEqual(result["body"], "")
        self.assertEqual(self.snapshot(), before)
        delivered = []
        result = self.e.open_message("s-b", message["id"], offset=len(body), writer=delivered.append)
        self.assertEqual(delivered, [result])
        self.assertEqual(self.snapshot(), before)

        self.e.open_message("s-b", message["id"])
        self.clock.step()
        before = self.snapshot()
        self.e.open_message("s-b", message["id"], offset=len(body), writer=delivered.append)
        self.assertEqual(self.snapshot(), before)

    def test_eof_only_answer_read_cannot_resolve_request(self):
        request, answer, body = self.answered_request()
        before = self.snapshot()
        delivered = []
        self.e.open_message("s-a", answer, offset=len(body), writer=delivered.append)
        self.assertEqual(delivered[0]["body"], "")
        self.assertEqual(self.snapshot(), before)
        with self.assertRaisesRegex(CoworkError, "read the actual answer"):
            self.e.resolve("s-a", request, "Answer verified")
        self.e.open_message("s-a", answer, view="full", writer=delivered.append)
        self.assertEqual(self.e.resolve("s-a", request, "Answer verified")["state"], "resolved")

    def test_cli_output_failure_cannot_resolve_request_and_retry_emits_one_json(self):
        request, answer, body = self.answered_request()
        before = self.snapshot()
        command = [sys.executable, "-B", str(ROOT / "scripts/cowork.py"), "--root", str(self.root),
                   "open", "--session", "s-a", "--id", answer]
        if Path("/dev/full").exists():
            rejected = open("/dev/full", "wb")
        else:
            # A pipe with no reader exercises a real failed stdout write on macOS.
            reader, writer = os.pipe()
            os.close(reader)
            rejected = os.fdopen(writer, "wb")
        with rejected as failed_output:
            failed = subprocess.run(command, stdout=failed_output, stderr=subprocess.PIPE,
                                    text=True, timeout=10)
        self.assertNotEqual(failed.returncode, 0)
        self.assertEqual(self.snapshot(), before)
        with self.assertRaisesRegex(CoworkError, "read the actual answer"):
            self.e.resolve("s-a", request, "Answer verified")

        retry = subprocess.run(command, capture_output=True, text=True, timeout=10)
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(json.loads(retry.stdout)["result"]["body"], body)
        self.assertIsNotNone(self.row(answer, "a")["read_at"])
        self.assertEqual(self.e.resolve("s-a", request, "Answer verified")["state"], "resolved")
