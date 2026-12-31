#!/usr/bin/env python3
"""Human-readable, read-only viewer for Cowork Next observer_schema=1.

Only invokes the installed CLI's `observe` and `events` commands. Does not
open the database, consume messages, change focus, install or migrate anything.
Python 3.11+ (matching the Cowork Next runtime), standard library only.
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
import json
import math
import os
from pathlib import Path
import queue
import re
import select
import selectors
import shutil
import signal
import subprocess
import sys
import threading
import time
import unicodedata
from typing import Any

VERSION = '1.1.0'
# Only the migrated project supplies labels for its historical fields.
MIGRATION_NOTES = None
FOCUS = {'open': 'Available', 'focused': 'Focused', 'protected': 'Protected',
         'stale_protected': 'Protected, review due', 'stale_focused': 'Focused, review due'}
KINDS = {'note': 'User note', 'discovery': 'Finding', 'request': 'Request',
         'reply': 'Reply', 'correction': 'Correction or challenge'}
STATES = {'proposed': 'Awaiting response', 'accepted': 'Accepted', 'response_proposed': 'Answered, pending confirmation',
          'needs_information': 'Needs information', 'deferred': 'Deferred', 'declined': 'Declined',
          'resolved': 'Resolved', 'cancelled': 'Cancelled', 'answered': 'Answered, pending confirmation'}
DISPOSITIONS = {'adopted': 'Adopted', 'considered': 'Considered', 'deferred': 'Deferred',
                'not_relevant': 'Not relevant', 'incorporated': 'Incorporated'}
LIFECYCLE = {'stored': 'Active', 'withdrawn': 'Withdrawn', 'superseded': 'Superseded', 'archived': 'Archived'}
CLAIMS = {'PROVED': 'Author reports a proof', 'CONJECTURE': 'Conjecture', 'COMPUTATION': 'Computational observation',
          'VERIFIED': 'Author reports verification', 'NONE': 'No mathematical claim', 'UNVERIFIED': 'Unverified'}
REASONS = {
    'FOCUS_PROTECTED_NEW_WORK': 'Protected focus blocks new work',
    'FOCUS_PROTECTED_ADVICE': 'Advice deferred during protected focus',
    'FOCUS_UNRELATED': 'Outside the active focus',
    'FOCUS_DEFERRED_INVITATION': 'Invitations deferred during focus',
    'EXPLICIT_DEFERRAL': 'Recipient requested a delay',
    'CURRENT_DEPENDENCY_REVIEW': 'Current dependency needs review',
    'ALREADY_HANDLED': 'Message handled', 'INACTIVE_MESSAGE': 'Withdrawn, superseded or archived',
    'WORK_SCOPE_CHANGED': 'Work scope changed',
    'WORK_NEED_CHANGED': 'Need withdrawn. The candidate is still searchable',
    'REQUEST_CLOSED': 'Original request no longer shown',
    'RELEVANT_NOW': 'Relevant to current work', 'ORDINARY_WINDOW': 'Routine coordination allowed',
}
EVENTS = {
    'message.stored': 'Published a message', 'message.read': 'Read a message', 'message.handled': 'Handled a message',
    'session.joined': 'Joined as a participant', 'session.handoff': 'Handed off a session',
    'work.updated': 'Updated work card', 'focus.changed': 'Changed focus',
    'config.changed': 'Applied project settings', 'presentation.emitted': 'Hook emitted a notice, no read receipt',
    'request.joined': 'Joined an existing request', 'request.responded': 'Responded to a request',
    'request.waiter_resolved': 'Closed own dependency',
    'request.followup': 'Asked a follow-up', 'request.cancelled_by_waiter': 'Cancelled own wait',
    'request.dependency': 'Recorded request dependency', 'object.registered': 'Registered research object',
    'object.label_changed': 'Updated object labels', 'dependency.used': 'Recorded dependency',
    'dependency.review_required': 'Related result needs review', 'hot.selected': 'Added to highlights',
    'hot.removed': 'Removed from highlights', 'thread.summarized': 'Updated thread summary',
    'probe.armed': 'Started integration probe', 'probe.confirmed': 'Recorded user verification',
    'maintenance.archived': 'Archived a message',
}
# Strip escape/control sequences supplied by message authors before terminal output.
ESCAPE = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]')


def clean(value: Any, multiline: bool = False) -> str:
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return '<structured value>'  # Do not accidentally dump another JSON block.
    text = ESCAPE.sub('', str(value)).replace('\r\n', '\n').replace('\r', '\n')
    chars = []
    for ch in text:
        if ch == '\n':
            chars.append('\n' if multiline else ' ')
        elif ch == '\t':
            chars.append('  ')
        elif unicodedata.category(ch) not in {'Cc', 'Cf', 'Cs'}:
            chars.append(ch)
    return ''.join(chars)


def mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def records(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def tokens(value: Any) -> list[str]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return [clean(value)] if value else []
    return [clean(x) for x in value if isinstance(x, (str, int))] if isinstance(value, list) else []


def joined(value: Any, default: str = 'Unspecified') -> str:
    return ', '.join(tokens(value)) or default


def number(value: Any, default: float = 0) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (ValueError, TypeError, OverflowError):
        return default


def width(text: str) -> int:
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)


def truncate(text: Any, size: int) -> str:
    text = clean(text)
    if size <= 0:
        return ''
    if width(text) <= size:
        return text
    out, used = [], 0
    for c in text:
        n = width(c)
        if used + n > size - 1:
            break
        out.append(c); used += n
    return ''.join(out) + '…'


def pad(text: Any, size: int) -> str:
    t = truncate(text, size)
    return t + ' ' * max(0, size - width(t))


def wrap(text: Any, size: int, prefix: str = '') -> list[str]:
    size = max(4, size)
    prefix = truncate(prefix, max(0, size - 2))
    available = max(2, size - width(prefix))
    result = []
    for raw in clean(text, multiline=True).split('\n'):
        line, used = '', 0
        for ch in raw:
            n = width(ch)
            if used + n > available and line:
                result.append(prefix + line)
                line, used = '', 0
            line += ch; used += n
        result.append(prefix + line)
    return result


def local_time(value: Any, date: bool = False) -> str:
    if value is None or value == '':
        return 'Not recorded'
    try:
        if isinstance(value, str) and not re.match(r'^\d+(\.\d+)?$', value):
            d = datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone()
        else:
            d = datetime.fromtimestamp(float(value)).astimezone()
        return d.strftime('%m-%d %H:%M:%S %z' if date else '%H:%M:%S')
    except (ValueError, TypeError, OverflowError, OSError):
        return 'Unknown time'


def duration(seconds: Any) -> str:
    s = max(0, int(number(seconds)))
    if s < 60: return f'{s}s'
    if s < 3600: return f'{s // 60}m{s % 60:02}s'
    if s < 86400: return f'{s // 3600}h{s % 3600 // 60:02}m'
    return f'{s // 86400}d{s % 86400 // 3600}h'


def translate(table: dict, value: Any, fallback: str = 'Not recorded') -> str:
    v = clean(value)
    return table.get(v, v or fallback)


def actor(value: Any) -> str:
    v = clean(value)
    return 'User' if v == 'user' else v or 'Unknown source'


def reason(value: Any) -> str:
    v = clean(value)
    return REASONS.get(v, ('Unknown rule  ' + v) if v else 'No reason recorded')


def receipt(d: dict) -> str:
    parts = []
    if d.get('handled_at') is not None:
        parts.append('Handled / ' + translate(DISPOSITIONS, d.get('disposition')))
    elif d.get('read_at') is not None:
        parts.append('Read, awaiting action')
    elif number(d.get('emissions')) > 0:
        parts.append('Shown, unread')
    else:
        parts.append('No read receipt')
    if d.get('state') == 'deferred':
        parts.append('Deferred  ' + reason(d.get('reason')))
    elif not parts or d.get('state') == 'not_applicable':
        if d.get('reason') != 'ALREADY_HANDLED': parts.append(reason(d.get('reason')))
    elif d.get('state') == 'eligible' and not d.get('read_at') and not d.get('handled_at'):
        parts.append('Eligible')
    return ' · '.join(parts)


class ViewError(Exception):
    pass


@dataclass
class Snapshot:
    data: dict
    project_id: str
    release: str
    fetched: float

    @classmethod
    def parse(cls, raw: str | dict) -> 'Snapshot':
        if isinstance(raw, str):
            try: raw = json.loads(raw)
            except ValueError as exc: raise ViewError('Invalid JSON from observe. Check the project CLI.') from exc
        if not isinstance(raw, dict): raise ViewError('Incompatible observation response.')
        d = raw.get('result', raw)
        if not isinstance(d, dict) or not isinstance(d.get('team'), list) or not isinstance(d.get('messages'), list):
            raise ViewError('Expected a Cowork Next snapshot containing team and messages.')
        if type(d.get('observer_schema')) is not int or d['observer_schema'] != 1:
            raise ViewError('Unknown observer_schema. Check the snapshot format.')
        for field in ('open_requests', 'hooks'):
            if field in d and not isinstance(d[field], list): raise ViewError(f'{field} must be a list.')
        project_id = raw.get('project_id') or d.get('project_id')
        if not isinstance(project_id, str) or not project_id.strip() or not isinstance(d.get('root'), str) or not d['root'].strip():
            raise ViewError('Snapshot lacks a project identifier or root.')
        seq = mapping(d.get('stats')).get('last_event')
        if type(seq) is not int or seq < 0:
            raise ViewError('Invalid snapshot event number.')
        return cls(d, clean(project_id),
                   clean(raw.get('release') or d.get('release') or 'Not reported'), time.time())

    def items(self, key: str) -> list[dict]: return records(self.data.get(key))
    @property
    def seq(self) -> int: return self.data['stats']['last_event']
    def message(self, mid: str) -> dict:
        return next((m for m in self.items('messages') if m.get('id') == mid), {})


class Client:
    """Only read-only CLI verbs; bounded output, timeout, and own-child cleanup."""
    MAX_OUTPUT = 32 * 1024 * 1024
    MAX_ERROR = 64 * 1024

    def __init__(self, root: Path, limit: int, timeout: float, snapshot: Path | None = None, *, details: bool = False):
        self.root, self.limit, self.timeout, self.snapshot_file = root, limit, timeout, snapshot
        self.details = details
        self.project_id: str | None = None
        self.process: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.stopping = False

    @staticmethod
    def stop_child(proc: subprocess.Popen) -> None:
        # Each query starts in its own session. Never signal the app/research groups.
        try:
            if os.name == 'posix': os.killpg(proc.pid, signal.SIGKILL)
            elif proc.poll() is None: proc.kill()
        except ProcessLookupError:
            pass
        try: proc.wait(timeout=1)
        except subprocess.TimeoutExpired: pass

    def capture(self, proc: subprocess.Popen) -> tuple[str, str]:
        buffers = {'stdout': bytearray(), 'stderr': bytearray()}
        limits = {'stdout': self.MAX_OUTPUT, 'stderr': self.MAX_ERROR}
        deadline = time.monotonic() + self.timeout
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ, 'stdout')
                selector.register(proc.stderr, selectors.EVENT_READ, 'stderr')
                while selector.get_map() or proc.poll() is None:
                    if self.stopping:
                        raise ViewError('Observer stopped.')
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ViewError(f'Read-only query exceeded {self.timeout:g} seconds. Keeping the last snapshot for retry.')
                    if not selector.get_map():
                        time.sleep(min(.02, remaining))
                        continue
                    for key, _ in selector.select(min(.1, remaining)):
                        chunk = os.read(key.fileobj.fileno(), 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        channel = key.data
                        if len(buffers[channel]) + len(chunk) > limits[channel]:
                            raise ViewError('Read-only output exceeds the limit. Reduce the message window.')
                        buffers[channel].extend(chunk)
            return tuple(bytes(buffers[name]).decode('utf-8', 'replace') for name in ('stdout', 'stderr'))
        except BaseException:
            self.stop_child(proc)
            raise
        finally:
            proc.stdout.close()
            proc.stderr.close()

    def call(self, command: str, *args: str) -> dict:
        if command not in {'observe', 'events'}:
            raise ViewError('The observer only accepts read-only commands.')
        if os.name != 'posix':
            raise ViewError('Live viewing supports macOS and Linux. Use --snapshot elsewhere.')
        argv = [sys.executable, '-B', str(self.root / 'cowork/tools/cowork.py'), '--root', str(self.root), command, *args]
        with self.lock:
            if self.stopping: raise ViewError('Observer stopped.')
            self.process = subprocess.Popen(argv, cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                            stdin=subprocess.DEVNULL, start_new_session=True)
            proc = self.process
        try:
            out, err = self.capture(proc)
        finally:
            with self.lock:
                if self.process is proc: self.process = None
        if proc.returncode:
            raise ViewError(truncate(err.strip() or out.strip() or f'CLI exit code {proc.returncode}', 700))
        try: parsed = json.loads(out)
        except ValueError as exc: raise ViewError('Expected one JSON object from the CLI. Inspect the observe response.') from exc
        if not isinstance(parsed, dict): raise ViewError('Incompatible CLI response.')
        return parsed

    def fetch(self) -> Snapshot:
        if self.snapshot_file:
            guard_location(self.snapshot_file.absolute().parent)
            guard_location(self.snapshot_file.resolve().parent)
            with self.snapshot_file.open('rb') as stream:
                raw = stream.read(self.MAX_OUTPUT + 1)
            if len(raw) > self.MAX_OUTPUT:
                raise ViewError('Offline snapshot exceeds the size limit.')
            return Snapshot.parse(raw.decode('utf-8'))
        flags = ['--limit', str(self.limit)]
        if self.details: flags.append('--details')
        s = Snapshot.parse(self.call('observe', *flags))
        if Path(s.data['root']).resolve() != self.root.resolve():
            raise ViewError('Project path differs from --root. Check the selected project.')
        self.project_id = s.project_id
        return s

    def events(self, since: int) -> dict:
        value = self.call('events', '--since', str(since), '--limit', '200')
        result = value.get('result', value)
        if (not isinstance(result, dict) or type(result.get('observer_schema')) is not int or result['observer_schema'] != 1
                or not isinstance(result.get('events'), list)):
            raise ViewError('Incompatible events response.')
        if not self.project_id or value.get('project_id') != self.project_id:
            raise ViewError('Project changed. Refresh the snapshot on the next poll.')
        cursor = since
        for item in result['events']:
            if not isinstance(item, dict) or type(item.get('seq')) is not int or item['seq'] <= cursor:
                raise ViewError('Event numbers must increase. Cursor retained.')
            cursor = item['seq']
        if (type(result.get('next_since')) is not int or result['next_since'] != cursor
                or type(result.get('has_more')) is not bool):
            raise ViewError('Invalid event cursor. Cursor retained.')
        return result

    def close(self) -> None:
        with self.lock:
            self.stopping = True
            proc = self.process
        if proc:
            self.stop_child(proc)


class Poller(threading.Thread):
    def __init__(self, client: Client, interval: float):
        super().__init__(daemon=True)
        self.client, self.interval = client, interval
        self.stop_event, self.refresh = threading.Event(), threading.Event()
        self.results: queue.Queue = queue.Queue(maxsize=2)

    def run(self):
        while not self.stop_event.is_set():
            try: item = (self.client.fetch(), '')
            except (ViewError, OSError, UnicodeError) as exc: item = (None, clean(str(exc)))
            try: self.results.put_nowait(item)
            except queue.Full:
                try: self.results.get_nowait()
                except queue.Empty: pass
                self.results.put_nowait(item)
            self.refresh.wait(self.interval); self.refresh.clear()

    def close(self):
        self.stop_event.set(); self.refresh.set(); self.client.close()


def selected_message(m: dict, agents: set[str]) -> bool:
    return not agents or m.get('sender') in agents or any(d.get('agent') in agents for d in records(m.get('recipients')))


def selected_request(r: dict, agents: set[str]) -> bool:
    return not agents or r.get('target') in agents or r.get('requester') in agents or any(w.get('agent') in agents for w in records(r.get('waiters')))


def focus_name(p: dict) -> str:
    f = mapping(p.get('focus'))
    if not f: return 'No focus set'
    return translate(FOCUS, f.get('effective_mode') or f.get('mode'))


def waiter_names(r: dict, only_open: bool = True) -> str:
    ws = records(r.get('waiters'))
    if ws:
        names = [actor(w.get('agent')) for w in ws if not only_open or w.get('resolved_at') is None]
        return ', '.join(names) or 'No pending confirmations'
    return actor(r.get('requester'))


def request_problem(r: dict, s: Snapshot) -> str:
    m = s.message(clean(r.get('id')))
    return clean(r.get('question') or m.get('body') or r.get('request_key') or m.get('title') or r.get('id'))


def message_title(m: dict) -> str:
    title = clean(m.get('title'))
    if m.get('kind') == 'request' and title in {'Clarification request', 'Collaboration invitation'}:
        return clean(m.get('body')) or {'Clarification request':'Required clarification', 'Collaboration invitation':'Invitation'}[title]
    if title.startswith('Request response: '):
        action = title.split(': ', 1)[1]
        return 'Response  ' + {'accept':'Accept', 'answer':'Answer', 'defer':'Defer', 'decline':'Decline', 'need_more':'More information required'}.get(action, action)
    if title == 'Thread reply': return 'Thread reply'
    return title


def message_heading(m: dict) -> str:
    receivers = ', '.join(actor(d.get('agent')) for d in records(m.get('recipients'))) or 'No direct recipient'
    return f"{local_time(m.get('created'))}  {actor(m.get('sender'))} → {receivers}  [{translate(KINDS, m.get('kind'))}]  {message_title(m)}"


def message_detail(m: dict, cols: int) -> list[str]:
    lines = []
    def add(label: str, val: Any):
        if val is not None and val != '': lines.extend(wrap(f'{label}{clean(val, True)}', cols))
    add('', message_heading(m)); add('Message ID  ', m.get('id'))
    add('Published  ', local_time(m.get('created'), True))
    add('Scope  ', joined(m.get('scopes'), 'Unbound'))
    add('Status  ', translate(LIFECYCLE, m.get('lifecycle')))
    if m.get('claim') and m.get('claim') != 'NONE': add('Claim  ', translate(CLAIMS, m.get('claim')))
    if MIGRATION_NOTES and isinstance(m.get('legacy_v3'), dict) and m['legacy_v3']:
        add(MIGRATION_NOTES['label'], str(m['legacy_v3'].get('status')) + MIGRATION_NOTES['notice'])
    if m.get('needs_review'): add('Review  ', 'Review pending. The claim is still open.')
    lines += ['', 'Recipients and actions']
    for d in records(m.get('recipients')):
        add('  ', actor(d.get('agent')) + '  ' + receipt(d))
        if d.get('read_at') is not None: add('    Read  ', local_time(d['read_at'], True))
        if d.get('handled_at') is not None: add('    Handled  ', local_time(d['handled_at'], True))
        if d.get('handling_note'): add('    Note  ', d['handling_note'])
    lines += ['', 'Summary']
    lines.extend(wrap(m.get('summary') or '(No separate summary)', cols))
    lines += ['', 'Body from the observer snapshot. No agent read receipt is created.']
    lines.extend(wrap(m.get('body') if 'body' in m else 'Body omitted. Use --details or --message ID to view it.', cols))
    evidence = m.get('evidence')
    if evidence:
        if isinstance(evidence, str):
            try: evidence = json.loads(evidence)
            except ValueError: evidence = [evidence]
        lines += ['', 'Evidence references, unopened']
        if isinstance(evidence, dict): evidence = [evidence]
        if isinstance(evidence, list):
            for e in evidence:
                if isinstance(e, dict):
                    for k, v in e.items():
                        if isinstance(v, (str, int, float)): add('  ' + clean(k) + ': ', v)
                else: add('  ', e)
    return lines


def request_detail(r: dict, s: Snapshot, cols: int) -> list[str]:
    lines = []
    def add(label: str, val: Any): lines.extend(wrap(label + clean(val, True), cols))
    add('', f"{waiter_names(r)} → {actor(r.get('target'))}  [{translate(STATES, r.get('state'))}]")
    add('Question  ', request_problem(r, s)); add('Request ID  ', r.get('id'))
    add('Type  ', {'clarification': 'Clarification in scope', 'collaboration': 'New invitation'}.get(r.get('type'), clean(r.get('type'))))
    add('Waiting time  ', duration(r.get('waiting_seconds')))
    a = mapping(r.get('admission')); add('Delivery status  ', reason(a.get('reason')))
    if r.get('defer_until'): add('Review deferral at  ', local_time(r.get('defer_until'), True))
    if r.get('cycle'): add('Warning  ', 'A cycle exists among recorded request dependencies.')
    if r.get('object_id'): add('Object  ', r['object_id'])
    lines += ['', 'Completion criteria']; lines.extend(wrap(r.get('criteria') or 'Not reported', cols))
    lines += ['', 'Blocker']; lines.extend(wrap(r.get('blocker') or 'Not reported', cols))
    lines += ['', 'Confirmation by requester']
    for w in records(r.get('waiters')):
        status = ('Wait closed ' + local_time(w['resolved_at'], True)) if w.get('resolved_at') is not None else 'Still waiting'
        add('  ', actor(w.get('agent')) + '  ' + status)
        if w.get('blocker'): add('    Reason for waiting  ', w['blocker'])
        if w.get('resolution'): add('    Outcome  ', w['resolution'])
    if r.get('response_message'): add('Answer ID  ', r['response_message'])
    m = s.message(clean(r.get('id')))
    if m:
        lines += ['', 'Request text']; lines.extend(wrap(m.get('body') or m.get('summary') or '', cols))
    lines += ['', 'An answer can leave a request open. Check the recorded reason for closure or cancellation.']
    return lines


def agent_detail(p: dict, s: Snapshot, cols: int) -> list[str]:
    lines = []
    def add(label: str, val: Any): lines.extend(wrap(label + clean(val, True), cols))
    add('Agent  ', p.get('id')); add('Role  ', p.get('role')); add('Goal file  ', p.get('goal_ref'))
    if MIGRATION_NOTES and not p.get('checkpoint_time_known', True):
        add('Work updated  ', MIGRATION_NOTES['unknown_time'])
    else:
        add('Work updated  ', local_time(p.get('updated'), True))
    if p.get('possibly_stale'): add('Note  ', 'Work card may be stale. Check with the participant before assuming availability.')
    w = mapping(p.get('work')); lines += ['', 'Current work']
    for name, key in [('Objects', 'scopes'), ('Needs', 'needs'), ('Offers', 'offers'), ('Questions', 'questions')]:
        empty = 'No current needs' if key == 'needs' and key in w else 'Unspecified'
        add(name + '  ', joined(w.get(key), empty))
    add('Summary  ', w.get('summary') or 'Unspecified')
    f = mapping(p.get('focus')); lines += ['', 'Focus  ' + focus_name(p)]
    for name, key in [('Task', 'task'), ('Phase', 'phase'), ('Reason', 'reason'), ('Progress', 'progress'), ('Source', 'source')]:
        if f.get(key): add(name + '  ', f[key])
    if f.get('review_at'): add('Review at  ', local_time(f['review_at'], True))
    for name, key in [('Focus scope', 'scopes'), ('Dependencies', 'dependencies'), ('Allowed requests', 'allowed_requests')]:
        if f.get(key): add(name + '  ', joined(f[key], 'None'))
    if f.get('mode') == 'protected':
        lines += ['', 'Protected focus can be active while the participant continues working.']
    else:
        lines += ['', 'Hook activity and work updates do not establish availability.']
    return lines


def header(s: Snapshot, agents: set[str], cols: int) -> list[str]:
    team, reqs = s.items('team'), s.items('open_requests')
    protected = sum(focus_name(p) in {'Protected', 'Protected, review due'} for p in team)
    delayed = sum(mapping(r.get('admission')).get('state') == 'deferred' for r in reqs)
    stats = mapping(s.data.get('stats'))
    lines = ['COWORK  Read-only dashboard  |  ' + local_time(s.fetched, True),
             f"Members {len(team)}  ·  Protected {protected}  ·  Open requests {len(reqs)} (deferred {delayed})  ·  Total records {stats.get('messages', 'Not reported')}",
             f"Root {clean(s.data.get('root'))}",
             f"project_id: {s.project_id}  |  Engine {s.release}",
             f"Messages show the latest {len(s.items('messages'))} active entries. Event #{s.seq}. Handling a message leaves task acceptance and resolution separate."]
    if agents: lines.append('List filter  ' + ', '.join(sorted(agents)) + ' (counts above cover the whole project)')
    return [truncate(line, cols) for line in lines]


def overview(s: Snapshot, cols: int, agents: set[str], expanded: bool = False) -> list[str]:
    lines = ['People and current work']
    team = [p for p in s.items('team') if not agents or p.get('id') in agents]
    for p in team:
        f, w = mapping(p.get('focus')), mapping(p.get('work'))
        t = f.get('task') if f.get('mode') not in {None, 'open'} else joined(w.get('scopes'), 'No scope listed')
        lines.append(pad(p.get('id'), 15) + '  ' + pad(focus_name(p), 12) + '  ' + truncate(t, max(8, cols - 31)))
        lines.extend(wrap(w.get('summary') or p.get('role') or 'No work summary', cols, '  '))
        if p.get('possibly_stale'): lines.append('  Work card may be stale.')
    if not team: lines.append('  No matching participants.')
    reqs = [r for r in s.items('open_requests') if selected_request(r, agents)]
    lines += ['', f'Open requests  /  {len(reqs)} entries']
    for r in reqs[:10 if not expanded else len(reqs)]:
        lines.extend(wrap(f"{waiter_names(r)} → {actor(r.get('target'))}  {translate(STATES, r.get('state'))}  ·  Waiting {duration(r.get('waiting_seconds'))}", cols, '  '))
        lines.extend(wrap(truncate(request_problem(r, s), cols * 2 - 8), cols, '    '))
        lines.extend(wrap(reason(mapping(r.get('admission')).get('reason')), cols, '    '))
        if r.get('cycle'): lines.append('    Warning  Dependency cycle.')
    if not reqs: lines.append('  No open requests recorded. Research progress is unknown.')
    elif not expanded and len(reqs) > 10: lines.append(f'  Another {len(reqs)-10} entries on [3 Requests].')
    msgs = [m for m in s.items('messages') if selected_message(m, agents)]
    lines += ['', 'Recent messages and user notes']
    for m in msgs[:6 if not expanded else len(msgs)]:
        lines.extend(wrap(message_heading(m), cols, '  '))
        status = ' | '.join(actor(d.get('agent')) + '  ' + receipt(d) for d in records(m.get('recipients')))
        lines.extend(wrap(status or 'No delivery receipt', cols, '    '))
        if m.get('summary'): lines.extend(wrap(truncate(m['summary'], cols * 2), cols, '    '))
        if m.get('lifecycle') not in {None, 'stored'}: lines.append('    ' + translate(LIFECYCLE, m['lifecycle']))
        if m.get('needs_review'): lines.append('    Review pending.')
    if not msgs: lines.append('  No matching messages in this window.')
    elif not expanded and len(msgs) > 6: lines.append(f'  Another {len(msgs)-6} messages on [2 Messages].')
    hooks = s.items('hooks'); live = [h for h in hooks if h.get('origin') not in {'fixture', 'test', 'synthetic'}]
    lines += ['', 'Hook activity']
    if live:
        latest = max(live, key=lambda x: number(x.get('last_at')))
        lines.extend(wrap(f"Most recent live event recorded  {clean(latest.get('event'))} / {local_time(latest.get('last_at'), True)}. Delivery alone does not establish understanding.", cols, '  '))
    else: lines.append('  No live events recorded. Availability is unknown.')
    if hooks and len(live) != len(hooks): lines.append('  Includes simulated events. Verify the actual client separately.')
    return [truncate(x, cols) for x in lines]


class Screen:
    """Minimal POSIX terminal UI, no curses/pip dependency. Restores terminal on exit."""
    def __init__(self):
        self.old = None
        self.fd = None
        self.pending = b''
        self.pending_at = 0.0

    def __enter__(self):
        import termios
        import tty
        self.fd = sys.stdin.fileno()
        self.old = termios.tcgetattr(self.fd)
        try:
            tty.setcbreak(self.fd)
            sys.stdout.write('\x1b[?1049h\x1b[?25l\x1b[H')
            sys.stdout.flush()
        except BaseException:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)
            raise
        return self

    def __exit__(self, *_):
        import termios
        try:
            sys.stdout.write('\x1b[0m\x1b[?25h\x1b[?1049l')
            sys.stdout.flush()
        finally:
            if self.old is not None:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

    def key(self, timeout: float = .15) -> str:
        if select.select([sys.stdin], [], [], timeout)[0]:
            chunk = os.read(self.fd, 64)
            if not chunk: return 'q'
            self.pending += chunk; self.pending_at = time.monotonic()
        keys = {b'\x1b[A': 'up', b'\x1b[B': 'down', b'\x1b[C': 'right', b'\x1b[D': 'left',
                b'\x1b[5~': 'pgup', b'\x1b[6~': 'pgdn', b'\x1b[H': 'home', b'\x1b[F': 'end',
                b'\x1b[1~': 'home', b'\x1b[4~': 'end', b'\x1bOH': 'home', b'\x1bOF': 'end'}
        for seq, name in keys.items():
            if self.pending.startswith(seq):
                self.pending = self.pending[len(seq):]; return name
        if self.pending.startswith(b'\x1b'):
            if any(seq.startswith(self.pending) for seq in keys) and time.monotonic() - self.pending_at < .08:
                return ''
            if self.pending.startswith(b'\x1b['):
                self.pending = b''; return ''  # Unknown sequence, not a command.
            self.pending = self.pending[1:]; return 'esc'
        if not self.pending: return ''
        ch, self.pending = self.pending[:1], self.pending[1:]
        return {b'\r': 'enter', b'\n': 'enter', b'\t': 'tab', b'\x7f': 'esc', b'\x03': 'q'}.get(ch, ch.decode('ascii', 'ignore'))

    @staticmethod
    def draw(lines: list[str], cols: int, rows: int, color: bool):
        # Last terminal column is intentionally unused to avoid autowrap/scrolling.
        out = ['\x1b[H']
        for i, line in enumerate(lines[:rows]):
            value = truncate(line, cols)
            if color and i == 0: value = '\x1b[1;36m' + value + '\x1b[0m'
            elif color and (value.startswith('> ') or value.startswith('Error  ')):
                value = '\x1b[1;33m' + value + '\x1b[0m'
            out.append(value + '\x1b[K')
            if i < min(rows, len(lines)) - 1: out.append('\r\n')
        out.append('\x1b[J')
        sys.stdout.write(''.join(out)); sys.stdout.flush()


class UI:
    def __init__(self, view: str, agents: set[str]):
        self.view = {'overview': 1, 'messages': 2, 'requests': 3, 'agents': 4}[view]
        self.agents = agents
        self.selected = 0
        self.selected_id: str | None = None
        self.scroll = 0
        self.detail: tuple[str, dict, Snapshot] | None = None
        self.detail_scroll = 0
        self.page_size = 10
        self.last_items: list[dict] = []
        self.max_scroll = 0

    def items(self, s: Snapshot) -> list[dict]:
        if self.view == 2: return [m for m in s.items('messages') if selected_message(m, self.agents)]
        if self.view == 3: return [r for r in s.items('open_requests') if selected_request(r, self.agents)]
        if self.view == 4: return [p for p in s.items('team') if not self.agents or p.get('id') in self.agents]
        return []

    def frame(self, s: Snapshot | None, cols: int, rows: int, error: str = '') -> list[str]:
        if not s:
            return ['COWORK  Read-only dashboard', 'Loading local observations…', '',
                    'Error  ' + truncate(error, max(8, cols - 6)) if error else '', '', 'q quits this viewer and leaves sessions running.']
        top = header(s, self.agents, cols)
        labels = ['1 Overview', '2 Messages', '3 Requests', '4 People']
        top += ['  '.join(('[' + x + ']') if i + 1 == self.view else x for i, x in enumerate(labels))]
        if error:
            top += [truncate('Error  ' + error, cols), 'Showing the last successful snapshot. Current state is unknown.']
        top += ['─' * cols]
        room = max(1, rows - len(top) - 3)
        self.page_size = max(1, room // 3)
        if self.detail:
            kind, item, saved = self.detail
            if kind == 'message': body = message_detail(item, cols)
            elif kind == 'request': body = request_detail(item, saved, cols)
            else: body = agent_detail(item, saved, cols)
            self.max_scroll = max(0, len(body) - room)
            self.detail_scroll = min(self.detail_scroll, self.max_scroll)
            body = body[self.detail_scroll:self.detail_scroll + room]
            footer = f'Details {local_time(saved.fetched)} · line {self.detail_scroll+1} · Esc back · j/k scroll · space page · q quit'
        elif self.view == 1:
            body = overview(s, cols, self.agents)
            self.max_scroll = max(0, len(body) - room)
            self.scroll = min(self.scroll, self.max_scroll)
            footer = f'Overview line {self.scroll+1}–{min(len(body), self.scroll+room)}/{len(body)} · 1-4 views · j/k scroll · r refresh · q quit'
            body = body[self.scroll:self.scroll+room]
        else:
            self.last_items = self.items(s)
            if self.selected_id:
                found = next((i for i, m in enumerate(self.last_items) if m.get('id') == self.selected_id), None)
                if found is not None: self.selected = found
            self.selected = min(self.selected, max(0, len(self.last_items)-1))
            if self.last_items: self.selected_id = self.last_items[self.selected].get('id')
            page = (self.selected // self.page_size) * self.page_size
            body = []
            for idx, item in enumerate(self.last_items[page:page+self.page_size], page):
                marker = '> ' if idx == self.selected else '  '
                if self.view == 2:
                    line1 = message_heading(item)
                    line2 = ' | '.join(actor(d.get('agent')) + '  ' + receipt(d) for d in records(item.get('recipients')))
                    line3 = clean(item.get('summary')) or clean(item.get('id'))
                    if item.get('needs_review'): line3 = 'Review due · ' + line3
                    if item.get('lifecycle') not in {None, 'stored'}: line3 = translate(LIFECYCLE, item['lifecycle']) + ' · ' + line3
                elif self.view == 3:
                    line1 = f"{waiter_names(item)} → {actor(item.get('target'))}  [{translate(STATES, item.get('state'))}]  Waiting {duration(item.get('waiting_seconds'))}"
                    line2 = request_problem(item, s)
                    line3 = reason(mapping(item.get('admission')).get('reason'))
                    if item.get('cycle'): line3 = 'Dependency cycle · ' + line3
                else:
                    line1 = actor(item.get('id')) + '  [' + focus_name(item) + ']'
                    line2 = clean(mapping(item.get('work')).get('summary')) or clean(item.get('role'))
                    line3 = 'Object  ' + joined(mapping(item.get('work')).get('scopes'))
                    if item.get('possibly_stale'): line3 += ' · Work card may be stale'
                body.extend([truncate(marker + line1, cols), truncate('    ' + line2, cols), truncate('    ' + line3, cols)])
            if not body: body = ['No matching records.']
            footer = f'{self.selected+1 if self.last_items else 0}/{len(self.last_items)} · ↑↓ or j/k select · Enter details · Tab views · r refresh · q quit'
        body += [''] * max(0, room - len(body))
        return top + body[:room] + ['─' * cols, truncate(footer, cols), truncate('Read-only. Receipts, cursors and focus stay unchanged. Confirm activity and proof claims separately.', cols)]

    def key(self, key: str, s: Snapshot | None) -> None:
        if key in {'1', '2', '3', '4', 'tab', 'left', 'right'}:
            self.view = int(key) if key.isdigit() else ((self.view - 2) % 4 + 1 if key == 'left' else self.view % 4 + 1)
            self.selected, self.scroll, self.selected_id, self.detail = 0, 0, None, None
            return
        if self.detail:
            if key in {'esc', 'enter'}: self.detail = None; return
            delta = {'down':1, 'j':1, 'up':-1, 'k':-1, 'pgdn':self.page_size*3, ' ':self.page_size*3,
                     'pgup':-self.page_size*3}.get(key, 0)
            self.detail_scroll = max(0, min(self.max_scroll, self.detail_scroll + delta))
            if key == 'home': self.detail_scroll = 0
            if key == 'end': self.detail_scroll = self.max_scroll
            return
        if self.view == 1:
            delta = {'down':1, 'j':1, 'up':-1, 'k':-1, ' ':self.page_size*3, 'pgdn':self.page_size*3, 'pgup':-self.page_size*3}.get(key, 0)
            self.scroll = max(0, min(self.max_scroll, self.scroll + delta))
            if key == 'home': self.scroll = 0
            if key == 'end': self.scroll = self.max_scroll
            return
        if key == 'enter' and s and self.last_items:
            self.detail = ({2:'message',3:'request',4:'agent'}[self.view], self.last_items[self.selected], s)
            self.detail_scroll = 0
            return
        delta = {'down':1, 'j':1, 'up':-1, 'k':-1, ' ':self.page_size, 'pgdn':self.page_size, 'pgup':-self.page_size}.get(key, 0)
        self.selected = max(0, min(max(0,len(self.last_items)-1), self.selected + delta))
        if key == 'home': self.selected = 0
        if key == 'end': self.selected = max(0,len(self.last_items)-1)
        self.selected_id = self.last_items[self.selected].get('id') if self.last_items else None


def print_once(s: Snapshot, args) -> None:
    cols = args.width
    if args.message:
        m = s.message(args.message)
        if not m: raise ViewError('Message outside the recent window. Raise --limit up to 200. No read receipt was created.')
        lines = message_detail(m, cols)
    elif args.view == 'messages':
        lines = header(s, args.agents, cols)
        for m in s.items('messages'):
            if selected_message(m, args.agents): lines += ['─'*cols] + message_detail(m, cols)
    elif args.view == 'requests':
        lines = header(s, args.agents, cols)
        for r in s.items('open_requests'):
            if selected_request(r, args.agents): lines += ['─'*cols] + request_detail(r, s, cols)
    elif args.view == 'agents':
        lines = header(s, args.agents, cols)
        for p in s.items('team'):
            if not args.agents or p.get('id') in args.agents: lines += ['─'*cols] + agent_detail(p, s, cols)
    else:
        lines = header(s, args.agents, cols) + ['─'*cols] + overview(s, cols, args.agents, expanded=True)
    if not args.message:
        # A one-shot plain-text report must identify even a deeply nested project.
        lines[2] = "Root " + clean(s.data.get("root"))
    print('\n'.join(lines), flush=True)


def event_lines(e: dict, lookup: dict[str, dict], s: Snapshot, cols: int, details: bool) -> list[str]:
    kind, who, entity = clean(e.get('kind')), actor(e.get('actor')), clean(e.get('entity'))
    d = mapping(e.get('data')); m = lookup.get(entity, {})
    lines = [f"[{local_time(e.get('created'), True)}] #{e.get('seq', '?')}  {who} · {EVENTS.get(kind, kind or 'Unknown event')}"]
    title = clean(m.get('title'))
    if title: lines += wrap('  ' + title, cols)
    lines += wrap('  Reference  ' + entity, cols)
    if kind == 'message.stored':
        lines += wrap('  Recipients  ' + joined(d.get('recipients'), 'No direct recipient'), cols)
        if m:
            for r in records(m.get('recipients')): lines += wrap('  ' + actor(r.get('agent')) + '  ' + receipt(r), cols)
            text = m.get('body') if details else m.get('summary')
            if text: lines += wrap(text, cols, '  ')
        else: lines += wrap('  Event recorded. The message body is outside this snapshot.', cols)
    elif kind == 'message.handled':
        lines += wrap('  Action  ' + translate(DISPOSITIONS, d.get('disposition')) + '. The request can still be open.', cols)
        for r in records(m.get('recipients')):
            if actor(r.get('agent')) == who and r.get('handling_note'): lines += wrap(r['handling_note'], cols, '  ')
    elif kind == 'focus.changed':
        lines += wrap('  Object  ' + entity + ' · Mode  ' + translate(FOCUS, d.get('mode')) + ' · Task  ' + clean(d.get('task')), cols)
    elif kind == 'request.responded': lines += wrap('  Record  ' + translate(STATES, d.get('state')) + ' · Answer  ' + clean(d.get('reply')), cols)
    elif kind in {'request.waiter_resolved', 'request.cancelled_by_waiter'}: lines += wrap(f"  Still waiting  {d.get('remaining', 'Not reported')}", cols)
    elif kind == 'presentation.emitted': lines += wrap('  Notice emitted for  ' + joined(d.get('messages'), 'None'), cols)
    elif kind == 'work.updated': lines += wrap('  Object  ' + joined(d.get('scopes')), cols)
    elif kind not in {'message.read'}:
        for k, v in d.items():
            if k in {'token', 'probe_token'}: continue
            if isinstance(v, (str, int, float, bool)):
                lines += wrap(f'  {clean(k)}  {clean(v)}', cols)
    return lines


def event_relevant(e: dict, lookup: dict, agents: set[str]) -> bool:
    if not agents: return True
    if e.get('actor') in agents or e.get('entity') in agents: return True
    d = mapping(e.get('data'))
    if agents & set(tokens(d.get('recipients')) + tokens(d.get('affected'))): return True
    m = lookup.get(e.get('entity'))
    return bool(m and selected_message(m, agents))


def events_mode(client: Client, args) -> int:
    cursor: int | None = None
    project: str | None = None
    cache: OrderedDict[str, dict] = OrderedDict()
    last_error = ''
    error_at = 0.0
    while True:
        try:
            s = client.fetch()
            if cursor is None or s.project_id != project or s.seq < cursor:
                if cursor is not None: print('[Notice] Project or event number changed. Resetting the observation baseline.', flush=True)
                project, cursor = s.project_id, s.seq; cache.clear()
                print('\n'.join(header(s, args.agents, args.width)), flush=True)
                print('Watching events. Showing recent messages first, then following event numbers.', flush=True)
                for m in reversed(s.items('messages')[:args.tail]):
                    if selected_message(m, args.agents):
                        print('\n'.join(wrap('History  ' + message_heading(m), args.width)), flush=True)
                        if args.details and m.get('body'): print('\n'.join(wrap(m['body'], args.width, '  ')), flush=True)
            for m in s.items('messages'):
                mid = clean(m.get('id')); cache[mid] = m; cache.move_to_end(mid)
            while len(cache) > 2000: cache.popitem(last=False)
            if last_error:
                print('[Recovered] Read-only query succeeded.', flush=True); last_error = ''
            for _ in range(5):  # Bounded per loop; never jump past unprinted event pages.
                batch = client.events(cursor)
                es = records(batch.get('events'))
                # An event can commit between observe and events. Refresh before
                # rendering its title/body rather than permanently losing the body
                # from the human log merely because the first snapshot was older.
                if any(e.get('kind') == 'message.stored' and e.get('entity') not in cache for e in es):
                    fresh = client.fetch()
                    if fresh.project_id != project:
                        raise ViewError('Project changed during event retrieval. Rebuilding the baseline.')
                    s = fresh
                    for m in s.items('messages'):
                        mid = clean(m.get('id')); cache[mid] = m; cache.move_to_end(mid)
                    while len(cache) > 2000: cache.popitem(last=False)
                for e in es:
                    if e['seq'] <= cursor: continue
                    if event_relevant(e, cache, args.agents):
                        print('\n'.join(event_lines(e, cache, s, args.width, args.details)) + '\n', flush=True)
                    cursor = e['seq']
                if not batch.get('has_more'): break
                if not es: raise ViewError('The events response reports more entries but returned none. Keeping the cursor.')
            else:
                print('[Notice] More events will be fetched in order on the next poll.', flush=True)
        except (ViewError, OSError, UnicodeError) as exc:
            err = clean(str(exc)); now = time.monotonic()
            if err != last_error or now - error_at >= 30:
                print('[Read failed] ' + err + '. Project state remains unchanged.', file=sys.stderr, flush=True)
                last_error, error_at = err, now
        time.sleep(args.interval)


def dashboard(client: Client, args) -> int:
    poller, ui = Poller(client, args.interval), UI(args.view, args.agents)
    poller.start(); current = None; error = ''; previous = ''
    try:
        with Screen() as screen:
            while True:
                while True:
                    try:
                        value, err = poller.results.get_nowait()
                        if value is not None:
                            if current and value.project_id != current.project_id:
                                ui = UI(args.view, args.agents)
                            current = value
                        error = err
                    except queue.Empty: break
                size = shutil.get_terminal_size((110, 35))
                cols, rows = max(16, size.columns-1), max(6, size.lines)
                if size.columns < 45 or size.lines < 14:
                    frame = ['COWORK read-only dashboard', 'Terminal too small. Use at least 45 columns and 14 rows.',
                             'Enlarge the terminal or use --once for plain text.', 'q quits the viewer only.']
                else:
                    frame = ui.frame(current, cols, rows, error)
                fingerprint = '\n'.join(frame) + f'{cols},{rows}'
                if fingerprint != previous:
                    screen.draw(frame, cols, rows, not args.no_color); previous = fingerprint
                key = screen.key()
                if key == 'q': return 0
                if key == 'r': poller.refresh.set()
                elif key: ui.key(key, current)
    finally:
        poller.close(); poller.join(timeout=2)


def positive(value: str) -> float:
    try: n = float(value)
    except ValueError as exc: raise argparse.ArgumentTypeError('Enter a number.') from exc
    if not math.isfinite(n) or not .5 <= n <= 3600: raise argparse.ArgumentTypeError('Choose an interval from 0.5 to 3600 seconds.')
    return n


def guard_location(root: Path) -> None:
    for directory in reversed((root, *root.parents)):
        try:
            (directory / ".codex" / "cowork.paused").lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise ViewError("Cannot verify the project pause marker.") from None
        raise ViewError("Cowork is paused for this project.")


def locate_root(value: str | None) -> Path:
    if value:
        root = Path(value).expanduser().resolve()
        guard_location(root)
        if not (root/'cowork/tools/cowork.py').is_file():
            raise ViewError(f'Missing cowork/tools/cowork.py in {root}')
        return root
    current = Path.cwd().resolve()
    guard_location(current)
    for root in [current, *current.parents]:
        if (root/'cowork/tools/cowork.py').is_file() and (root/'cowork/project.toml').is_file(): return root
    raise ViewError('Run from an installed project or select one with --root.')


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Read-only Cowork Next dashboard for people, messages, notes and open requests.')
    p.add_argument('--root', help='project root, discovered from the working directory by default')
    p.add_argument('--mode', choices=['dashboard', 'events'], default='dashboard')
    p.add_argument('--view', choices=['overview', 'messages', 'requests', 'agents'], default='overview')
    p.add_argument('--interval', type=positive, default=2., help='refresh interval in seconds, default 2')
    p.add_argument('--timeout', type=positive, default=8., help='timeout per read-only query in seconds, default 8')
    p.add_argument('--limit', type=int, default=60, help='recent active messages, 1..200, default 60')
    p.add_argument('--tail', type=int, default=10, help='initial message history in events mode, 0..200')
    p.add_argument('--agent', action='append', default=[], help='filter by exact agent IDs, repeated or comma-separated')
    p.add_argument('--once', action='store_true', help='print one snapshot and exit')
    p.add_argument('--details', action='store_true', help='include bodies, which may expose research material in event logs')
    p.add_argument('--message', help='display a message from the recent window, implies --once')
    p.add_argument('--width', type=int, default=100, help='width for text or events, 40..240')
    p.add_argument('--no-color', action='store_true', help='disable dashboard colors')
    p.add_argument('--snapshot', type=Path, help='open an observe JSON snapshot without a database, implies --once')
    p.add_argument('--version', action='version', version=VERSION)
    a = p.parse_args(argv)
    if not 1 <= a.limit <= 200: p.error('--limit must be 1..200')
    if not 0 <= a.tail <= 200: p.error('--tail must be 0..200')
    if not 40 <= a.width <= 240: p.error('--width must be 40..240')
    a.agents = {s.strip() for group in a.agent for s in group.split(',') if s.strip()}
    if a.message or a.snapshot: a.once = True
    if a.message: a.details = True
    if os.environ.get('NO_COLOR'): a.no_color = True
    return a


def main(argv=None) -> int:
    args = parse_args(argv)
    client = None
    old_term = signal.getsignal(signal.SIGTERM)
    def stop(*_): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        if args.snapshot and args.root:
            guard_location(Path(args.root).expanduser().resolve())
        root = Path.cwd().resolve() if args.snapshot else locate_root(args.root)
        client = Client(root, args.limit, args.timeout, args.snapshot, details=args.details)
        if args.once:
            print_once(client.fetch(), args); return 0
        if args.mode == 'dashboard' and (os.name != 'posix' or not sys.stdin.isatty() or not sys.stdout.isatty() or os.environ.get('TERM') == 'dumb'):
            print('Using the event log in a noninteractive terminal. Use --once for one snapshot.', file=sys.stderr, flush=True)
            args.mode = 'events'
        if args.mode == 'events': return events_mode(client, args)
        return dashboard(client, args)
    except KeyboardInterrupt:
        print('\nViewer closed. Sessions and receipts remain unchanged.', file=sys.stderr)
        return 130
    except BrokenPipeError:
        try: sys.stdout = open(os.devnull, 'w')
        except OSError: pass
        return 0
    except (ViewError, OSError, UnicodeError) as exc:
        print('Cannot read collaboration state  ' + clean(str(exc)), file=sys.stderr)
        return 2
    finally:
        if client: client.close()
        signal.signal(signal.SIGTERM, old_term)


if __name__ == '__main__':
    raise SystemExit(main())
