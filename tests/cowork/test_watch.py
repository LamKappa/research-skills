import copy
import importlib.util
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from helpers import ProjectCase, ROOT

spec = importlib.util.spec_from_file_location('cowork_watch_tests', ROOT / 'scripts/cowork_watch.py')
watch = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = watch
spec.loader.exec_module(watch)


def envelope(root='/tmp/watch-fixture', project='project-test'):
    return {'project_id': project, 'release': 'test', 'result': {'observer_schema': 1,
            'root': root, 'team': [], 'messages': [], 'open_requests': [], 'hooks': [],
            'stats': {'last_event': 0, 'messages': 0}}}


class WatchFormatTests(unittest.TestCase):
    def test_unknown_or_absent_schema_and_identity_fail_closed(self):
        for schema in [None, 2, True, '1']:
            raw = envelope(); raw['result']['observer_schema'] = schema
            with self.subTest(schema=schema), self.assertRaises(watch.ViewError):
                watch.Snapshot.parse(raw)
        raw = envelope(); del raw['project_id']
        with self.assertRaises(watch.ViewError): watch.Snapshot.parse(raw)

    def test_integer_event_sequence_is_not_rounded_through_float(self):
        raw = envelope(); raw['result']['stats']['last_event'] = 2**53 + 1
        self.assertEqual(watch.Snapshot.parse(raw).seq, 2**53 + 1)

    def test_author_terminal_controls_cannot_escape_into_output(self):
        result = watch.clean('中文\x1b[2J\x1b]52;c;clipboard\x07\u202e正文\x00')
        self.assertEqual(result, '中文正文')

    def test_closed_waiter_is_not_falsely_reported_as_confirmed(self):
        raw = watch.Snapshot.parse(envelope())
        request = {'id': 'r-test', 'target': 'd', 'state': 'response_proposed',
                   'waiters': [{'agent': 'a', 'resolved_at': 123, 'resolution': 'cancelled: no longer needed'}]}
        output = '\n'.join(watch.request_detail(request, raw, 100))
        self.assertIn('Wait closed', output)
        self.assertNotIn('Confirmed resolved', output)

    def test_empty_need_and_open_focus_are_not_mislabelled(self):
        snapshot = watch.Snapshot.parse(envelope())
        person = {'id': 'peer', 'work': {'needs': []}, 'focus': None}
        output = '\n'.join(watch.agent_detail(person, snapshot, 100))
        self.assertIn('Needs  No current needs', output)
        self.assertNotIn('Protected focus blocks new work', output)
        output = '\n'.join(watch.agent_detail({'id': 'peer', 'work': {}}, snapshot, 100))
        self.assertIn('Needs  Unspecified', output)
        self.assertIn('Total records', '\n'.join(watch.header(snapshot, set(), 160)))

    def test_metadata_default_and_explicit_body_request(self):
        client = watch.Client(Path('/tmp/watch-fixture'), 20, 1)
        with mock.patch.object(client, 'call', return_value=envelope()) as call:
            client.fetch(); self.assertNotIn('--details', call.call_args.args)
        client = watch.Client(Path('/tmp/watch-fixture'), 20, 1, details=True)
        with mock.patch.object(client, 'call', return_value=envelope()) as call:
            client.fetch(); self.assertIn('--details', call.call_args.args)
        self.assertTrue(watch.parse_args(['--message', 'm-one']).details)

    def test_wrong_project_or_invalid_event_cursor_does_not_advance(self):
        client = watch.Client(Path('/tmp/watch-fixture'), 20, 1); client.project_id = 'project-test'
        good = {'project_id': 'project-test', 'result': {'observer_schema': 1,
                'events': [{'seq': 5, 'kind': 'work.updated'}], 'next_since': 5, 'has_more': False}}
        variants = []
        foreign = copy.deepcopy(good); foreign['project_id'] = 'another'; variants.append(foreign)
        bad_cursor = copy.deepcopy(good); bad_cursor['result']['next_since'] = 6; variants.append(bad_cursor)
        bad_order = copy.deepcopy(good); bad_order['result']['events'] += [{'seq': 4}]; variants.append(bad_order)
        for value in variants:
            with mock.patch.object(client, 'call', return_value=value), self.assertRaises(watch.ViewError):
                client.events(3)
        with mock.patch.object(client, 'call', return_value=good):
            self.assertEqual(client.events(3)['next_since'], 5)

    def test_offline_snapshot_never_spawns_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'snapshot.json'; path.write_text(json.dumps(envelope()))
            with mock.patch.object(watch.subprocess, 'Popen') as popen:
                self.assertEqual(watch.Client(Path(folder), 20, 1, path).fetch().project_id, 'project-test')
                popen.assert_not_called()

    def test_nonreadonly_command_is_rejected_before_launch(self):
        with mock.patch.object(watch.subprocess, 'Popen') as popen, self.assertRaises(watch.ViewError):
            watch.Client(Path('/tmp'), 20, 1).call('open', '--id', 'm-one')
        popen.assert_not_called()


@unittest.skipUnless(os.name == 'posix', 'live viewer uses the POSIX Cowork runtime')
class WatchProcessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.launcher = self.root / 'cowork/tools/cowork.py'; self.launcher.parent.mkdir(parents=True)
        self.pid = self.root / 'query.pid'
    def tearDown(self): self.temp.cleanup()
    def program(self, body):
        self.launcher.write_text('import os,time,sys\nfrom pathlib import Path\n' +
                                 f'Path({str(self.pid)!r}).write_text(str(os.getpid()))\n' + body)
    def assert_reaped(self):
        pid = int(self.pid.read_text())
        with self.assertRaises(ProcessLookupError): os.kill(pid, 0)
    def test_oversize_query_is_stopped_before_unbounded_capture(self):
        self.program("while True:\n os.write(1,b'x'*65536)\n")
        client = watch.Client(self.root, 20, 2); client.MAX_OUTPUT = 4096
        with self.assertRaisesRegex(watch.ViewError, 'exceeds the limit'): client.call('observe')
        self.assert_reaped()
    def test_query_timeout_reaps_own_subprocess(self):
        self.program('time.sleep(30)\n')
        client = watch.Client(self.root, 20, .2)
        with self.assertRaisesRegex(watch.ViewError, 'exceeded'): client.call('observe')
        self.assert_reaped()


@unittest.skipUnless(os.name == 'posix', 'terminal/runtime test')
class WatchIntegrationTests(ProjectCase):
    def setUp(self):
        super().setUp()
        launcher = self.root / 'cowork/tools/cowork.py'; launcher.parent.mkdir()
        launcher.write_text('import sys\n' + f'sys.path.insert(0,{str(ROOT / "src")!r})\n' +
                            'from cowork_next.cli import main\n' +
                            f'raise SystemExit(main(default_root={str(self.root)!r}))\n')
    def test_once_is_readonly_and_bodies_are_opt_in(self):
        self.publish(body='PRIVATE_BODY_ONLY', to={'b': 'test'})
        before = '\n'.join(self.e.db.iterdump())
        command = [sys.executable, '-B', str(ROOT / 'scripts/cowork_watch.py'), '--root', str(self.root),
                   '--once', '--view', 'messages']
        result = subprocess.run(command, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('PRIVATE_BODY_ONLY', result.stdout)
        detailed = subprocess.run(command + ['--details'], capture_output=True, text=True, timeout=5)
        self.assertEqual(detailed.returncode, 0, detailed.stderr)
        self.assertIn('PRIVATE_BODY_ONLY', detailed.stdout)
        self.assertEqual(before, '\n'.join(self.e.db.iterdump()))

    def test_terminal_q_restores_terminal_without_touching_research(self):
        import pty, termios, fcntl, struct
        master, slave = pty.openpty(); initial = termios.tcgetattr(slave)
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 100, 0, 0))
        env = os.environ.copy(); env['TERM'] = 'xterm-256color'; env['PYTHONDONTWRITEBYTECODE'] = '1'
        process = subprocess.Popen([sys.executable, '-B', str(ROOT / 'scripts/cowork_watch.py'),
                                    '--root', str(self.root)], stdin=slave, stdout=slave, stderr=slave,
                                   env=env, start_new_session=True)
        output = b''; before = '\n'.join(self.e.db.iterdump())
        try:
            until = time.monotonic() + 4
            while b'\x1b[?1049h' not in output and time.monotonic() < until:
                if select.select([master], [], [], .1)[0]: output += os.read(master, 65536)
            self.assertIn(b'\x1b[?1049h', output)
            os.write(master, b'q')
            # A real terminal keeps draining its PTY. Waiting without reading can
            # block draw() on the PTY buffer before the child gets to read q.
            until = time.monotonic() + 4
            while process.poll() is None and time.monotonic() < until:
                if select.select([master], [], [], .05)[0]: output += os.read(master, 65536)
            self.assertEqual(process.poll(), 0, output[-1200:])
            while select.select([master], [], [], .05)[0]: output += os.read(master, 65536)
            self.assertIn(b'\x1b[?1049l', output)
            restored = termios.tcgetattr(slave)
            # Darwin toggles PENDIN as input is returned to canonical processing;
            # it is pending-input status, not the user's saved terminal mode.
            pendin = getattr(termios, 'PENDIN', 0)
            restored[3] &= ~pendin
            initial[3] &= ~pendin
            self.assertEqual(restored, initial)
            self.assertEqual(before, '\n'.join(self.e.db.iterdump()))
        finally:
            if process.poll() is None: os.killpg(process.pid, signal.SIGKILL); process.wait()
            os.close(master); os.close(slave)

    def test_events_log_stops_without_consuming_messages(self):
        process = subprocess.Popen([sys.executable, '-B', str(ROOT / 'scripts/cowork_watch.py'),
                                    '--root', str(self.root), '--mode', 'events', '--interval', '.5'],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        observed = bytearray()
        def wait_for(marker):
            # Read from the underlying descriptor rather than mixing buffered
            # readline with select. The poll interval does not bound query time.
            until = time.monotonic() + 5
            while marker not in observed:
                remaining = until - time.monotonic()
                if remaining <= 0 or not select.select([process.stdout], [], [], remaining)[0]:
                    self.fail("event observer did not emit the required marker within five seconds")
                chunk = os.read(process.stdout.fileno(), 65536)
                self.assertTrue(chunk, "event observer exited before the marker")
                observed.extend(chunk)
                self.assertLess(len(observed), 1048576)
        try:
            wait_for('Watching events'.encode())
            mid = self.publish(title='New watched event', to={'b': 'test'})['id']
            expected = '\n'.join(self.e.db.iterdump())
            wait_for(mid.encode())
            process.terminate(); tail, errors = process.communicate(timeout=4)
            self.assertIn(mid.encode(), observed)
            self.assertEqual(process.returncode, 130, errors)
            self.assertIsNone(self.row(mid, 'b')['read_at'])
            self.assertEqual(expected, '\n'.join(self.e.db.iterdump()))
        finally:
            if process.poll() is None: process.kill(); process.communicate()
