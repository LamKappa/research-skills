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
FOCUS = {'open': '可接协作', 'focused': '专注中', 'protected': '重点保护',
         'stale_protected': '保护待复核', 'stale_focused': '专注待复核'}
KINDS = {'note': '用户便签', 'discovery': '研究发现', 'request': '协作请求',
         'reply': '回复', 'correction': '纠错/质疑'}
STATES = {'proposed': '待回应', 'accepted': '已接受', 'response_proposed': '已答复·待确认',
          'needs_information': '需补充信息', 'deferred': '已延期', 'declined': '已拒绝',
          'resolved': '已解除', 'cancelled': '已取消', 'answered': '已答复·待确认'}
DISPOSITIONS = {'adopted': '采纳', 'considered': '已评估', 'deferred': '暂缓',
                'not_relevant': '不适用', 'incorporated': '已纳入'}
LIFECYCLE = {'stored': '有效记录', 'withdrawn': '已撤回', 'superseded': '已被替代', 'archived': '已归档'}
CLAIMS = {'PROVED': '作者标注：已证明', 'CONJECTURE': '猜想', 'COMPUTATION': '计算观察',
          'VERIFIED': '作者标注：已核验', 'NONE': '无数学声明', 'UNVERIFIED': '未核验'}
REASONS = {
    'FOCUS_PROTECTED_NEW_WORK': '重点保护：暂不接新任务',
    'FOCUS_PROTECTED_ADVICE': '重点保护：建议暂缓',
    'FOCUS_UNRELATED': '与当前重点无关，暂缓',
    'FOCUS_DEFERRED_INVITATION': '专注阶段：合作邀请暂缓',
    'EXPLICIT_DEFERRAL': '接收者已明确延期',
    'CURRENT_DEPENDENCY_REVIEW': '当前依据需要复核',
    'ALREADY_HANDLED': '消息已处理', 'INACTIVE_MESSAGE': '已撤回、被替代或归档',
    'WORK_SCOPE_CHANGED': '工作对象已变化',
    'WORK_NEED_CHANGED': '当前需求已撤销，候选保留供主动检索',
    'REQUEST_CLOSED': '当前不再提示请求原文',
    'RELEVANT_NOW': '与当前工作相关', 'ORDINARY_WINDOW': '允许普通协作',
}
EVENTS = {
    'message.stored': '发布消息', 'message.read': '读取消息', 'message.handled': '处理消息',
    'session.joined': '绑定研究身份', 'session.handoff': '交接会话',
    'work.updated': '更新工作卡', 'focus.changed': '调整当前重点',
    'config.changed': '应用项目配置', 'presentation.emitted': '接入层输出提示（非已读）',
    'request.joined': '关联同一协作请求', 'request.responded': '回应请求',
    'request.waiter_resolved': '确认自己的依赖已解除',
    'request.followup': '追问请求', 'request.cancelled_by_waiter': '取消自己的等待',
    'request.dependency': '登记请求依赖', 'object.registered': '登记研究对象',
    'object.label_changed': '更新对象标签', 'dependency.used': '登记成果依赖',
    'dependency.review_required': '相关成果需要复核', 'hot.selected': '加入热点',
    'hot.removed': '移出热点', 'thread.summarized': '更新讨论摘要',
    'probe.armed': '启动接入探针', 'probe.confirmed': '记录用户验收',
    'maintenance.archived': '归档历史消息',
}
# Strip escape/control sequences supplied by message authors before terminal output.
ESCAPE = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]')


def clean(value: Any, multiline: bool = False) -> str:
    if value is None:
        return ''
    if isinstance(value, (dict, list)):
        return '<结构化字段>'  # Do not accidentally dump another JSON block.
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


def joined(value: Any, default: str = '未登记') -> str:
    return '、'.join(tokens(value)) or default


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
        return '未记录'
    try:
        if isinstance(value, str) and not re.match(r'^\d+(\.\d+)?$', value):
            d = datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone()
        else:
            d = datetime.fromtimestamp(float(value)).astimezone()
        return d.strftime('%m-%d %H:%M:%S %z' if date else '%H:%M:%S')
    except (ValueError, TypeError, OverflowError, OSError):
        return '时间未知'


def duration(seconds: Any) -> str:
    s = max(0, int(number(seconds)))
    if s < 60: return f'{s}秒'
    if s < 3600: return f'{s // 60}分{s % 60:02}秒'
    if s < 86400: return f'{s // 3600}时{s % 3600 // 60:02}分'
    return f'{s // 86400}天{s % 86400 // 3600}时'


def translate(table: dict, value: Any, fallback: str = '未记录') -> str:
    v = clean(value)
    return table.get(v, v or fallback)


def actor(value: Any) -> str:
    v = clean(value)
    return '用户' if v == 'user' else v or '未知来源'


def reason(value: Any) -> str:
    v = clean(value)
    return REASONS.get(v, ('未识别规则：' + v) if v else '未记录原因')


def receipt(d: dict) -> str:
    parts = []
    if d.get('handled_at') is not None:
        parts.append('已处理/' + translate(DISPOSITIONS, d.get('disposition')))
    elif d.get('read_at') is not None:
        parts.append('已读未处理')
    elif number(d.get('emissions')) > 0:
        parts.append('已提示未读')
    else:
        parts.append('未记录已读')
    if d.get('state') == 'deferred':
        parts.append('当前暂缓：' + reason(d.get('reason')))
    elif not parts or d.get('state') == 'not_applicable':
        if d.get('reason') != 'ALREADY_HANDLED': parts.append(reason(d.get('reason')))
    elif d.get('state') == 'eligible' and not d.get('read_at') and not d.get('handled_at'):
        parts.append('允许提示')
    return '；'.join(parts)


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
            except ValueError as exc: raise ViewError('observe 输出不是有效 JSON；请检查本地 CLI 是否被修改。') from exc
        if not isinstance(raw, dict): raise ViewError('观察接口返回类型不兼容。')
        d = raw.get('result', raw)
        if not isinstance(d, dict) or not isinstance(d.get('team'), list) or not isinstance(d.get('messages'), list):
            raise ViewError('缺少 team/messages；只支持 Cowork Next 的 observe 快照，不支持旧 v3。')
        if type(d.get('observer_schema')) is not int or d['observer_schema'] != 1:
            raise ViewError('未知 observer_schema；保留原数据，停止把未知结构解释为正常状态。')
        for field in ('open_requests', 'hooks'):
            if field in d and not isinstance(d[field], list): raise ViewError(f'{field} 字段不是列表。')
        project_id = raw.get('project_id') or d.get('project_id')
        if not isinstance(project_id, str) or not project_id.strip() or not isinstance(d.get('root'), str) or not d['root'].strip():
            raise ViewError('快照缺少明确的项目身份或目录，拒绝当作正常状态。')
        seq = mapping(d.get('stats')).get('last_event')
        if type(seq) is not int or seq < 0:
            raise ViewError('快照事件序号无效。')
        return cls(d, clean(project_id),
                   clean(raw.get('release') or d.get('release') or '未报告'), time.time())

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
                        raise ViewError('观察器已停止。')
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ViewError(f'只读查询超过 {self.timeout:g} 秒；保留上一份快照并重试。')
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
                            raise ViewError('只读查询输出超过上限；请减小消息窗口或检查状态规模。')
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
            raise ViewError('观察器拒绝调用非只读命令。')
        if os.name != 'posix':
            raise ViewError('实时监看随 Cowork 引擎支持 macOS/Linux；其他平台可用 --snapshot 离线查看。')
        argv = [sys.executable, '-B', str(self.root / 'cowork/tools/cowork.py'), '--root', str(self.root), command, *args]
        with self.lock:
            if self.stopping: raise ViewError('观察器已停止。')
            self.process = subprocess.Popen(argv, cwd=str(self.root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                            stdin=subprocess.DEVNULL, start_new_session=True)
            proc = self.process
        try:
            out, err = self.capture(proc)
        finally:
            with self.lock:
                if self.process is proc: self.process = None
        if proc.returncode:
            raise ViewError(truncate(err.strip() or out.strip() or f'CLI 退出码 {proc.returncode}', 700))
        try: parsed = json.loads(out)
        except ValueError as exc: raise ViewError('CLI 输出不是单个 JSON 对象，请运行原 observe 检查。') from exc
        if not isinstance(parsed, dict): raise ViewError('CLI 返回类型不兼容。')
        return parsed

    def fetch(self) -> Snapshot:
        if self.snapshot_file:
            guard_location(self.snapshot_file.absolute().parent)
            guard_location(self.snapshot_file.resolve().parent)
            with self.snapshot_file.open('rb') as stream:
                raw = stream.read(self.MAX_OUTPUT + 1)
            if len(raw) > self.MAX_OUTPUT:
                raise ViewError('离线快照超过大小上限。')
            return Snapshot.parse(raw.decode('utf-8'))
        flags = ['--limit', str(self.limit)]
        if self.details: flags.append('--details')
        s = Snapshot.parse(self.call('observe', *flags))
        if Path(s.data['root']).resolve() != self.root.resolve():
            raise ViewError('返回的项目目录与 --root 不一致，拒绝展示错误项目。')
        self.project_id = s.project_id
        return s

    def events(self, since: int) -> dict:
        value = self.call('events', '--since', str(since), '--limit', '200')
        result = value.get('result', value)
        if (not isinstance(result, dict) or type(result.get('observer_schema')) is not int or result['observer_schema'] != 1
                or not isinstance(result.get('events'), list)):
            raise ViewError('events 返回结构不兼容。')
        if not self.project_id or value.get('project_id') != self.project_id:
            raise ViewError('事件项目身份变化，下轮重新读取快照。')
        cursor = since
        for item in result['events']:
            if not isinstance(item, dict) or type(item.get('seq')) is not int or item['seq'] <= cursor:
                raise ViewError('事件序号无效或未严格递增；不推进游标。')
            cursor = item['seq']
        if (type(result.get('next_since')) is not int or result['next_since'] != cursor
                or type(result.get('has_more')) is not bool):
            raise ViewError('事件分页游标无效；不推进游标。')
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
    if not f: return '未登记重点'
    return translate(FOCUS, f.get('effective_mode') or f.get('mode'))


def waiter_names(r: dict, only_open: bool = True) -> str:
    ws = records(r.get('waiters'))
    if ws:
        names = [actor(w.get('agent')) for w in ws if not only_open or w.get('resolved_at') is None]
        return '、'.join(names) or '无人待确认'
    return actor(r.get('requester'))


def request_problem(r: dict, s: Snapshot) -> str:
    m = s.message(clean(r.get('id')))
    return clean(r.get('question') or m.get('body') or r.get('request_key') or m.get('title') or r.get('id'))


def message_title(m: dict) -> str:
    title = clean(m.get('title'))
    if m.get('kind') == 'request' and title in {'Clarification request', 'Collaboration invitation'}:
        return clean(m.get('body')) or {'Clarification request':'必要澄清', 'Collaboration invitation':'合作邀请'}[title]
    if title.startswith('Request response: '):
        action = title.split(': ', 1)[1]
        return '请求回应：' + {'accept':'接受', 'answer':'正式答复', 'defer':'延期', 'decline':'拒绝', 'need_more':'需要补充'}.get(action, action)
    if title == 'Thread reply': return '讨论回复'
    return title


def message_heading(m: dict) -> str:
    receivers = '、'.join(actor(d.get('agent')) for d in records(m.get('recipients'))) or '无定向收件人'
    return f"{local_time(m.get('created'))}  {actor(m.get('sender'))} → {receivers}  [{translate(KINDS, m.get('kind'))}]  {message_title(m)}"


def message_detail(m: dict, cols: int) -> list[str]:
    lines = []
    def add(label: str, val: Any):
        if val is not None and val != '': lines.extend(wrap(f'{label}{clean(val, True)}', cols))
    add('', message_heading(m)); add('消息 ID：', m.get('id'))
    add('发布时间：', local_time(m.get('created'), True))
    add('适用对象：', joined(m.get('scopes'), '未绑定'))
    add('记录状态：', translate(LIFECYCLE, m.get('lifecycle')))
    if m.get('claim') and m.get('claim') != 'NONE': add('声明：', translate(CLAIMS, m.get('claim')))
    if MIGRATION_NOTES and isinstance(m.get('legacy_v3'), dict) and m['legacy_v3']:
        add(MIGRATION_NOTES['label'], str(m['legacy_v3'].get('status')) + MIGRATION_NOTES['notice'])
    if m.get('needs_review'): add('复核：', '存在待复核记录，不代表结论已经被证明错误。')
    lines += ['', '收件与处理']
    for d in records(m.get('recipients')):
        add('  ', actor(d.get('agent')) + '：' + receipt(d))
        if d.get('read_at') is not None: add('    读取：', local_time(d['read_at'], True))
        if d.get('handled_at') is not None: add('    处理：', local_time(d['handled_at'], True))
        if d.get('handling_note'): add('    意见：', d['handling_note'])
    lines += ['', '摘要']
    lines.extend(wrap(m.get('summary') or '（无独立摘要）', cols))
    lines += ['', '正文（仅展示 observe 已返回的内容；不是 Agent 的 read/open 操作）']
    lines.extend(wrap(m.get('body') if 'body' in m else '正文未加载；启动时加 --details，或用 --message ID 查看。未调用 Agent 读取接口。', cols))
    evidence = m.get('evidence')
    if evidence:
        if isinstance(evidence, str):
            try: evidence = json.loads(evidence)
            except ValueError: evidence = [evidence]
        lines += ['', '证据引用（未自动打开）']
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
    add('问题：', request_problem(r, s)); add('请求 ID：', r.get('id'))
    add('类型：', {'clarification': '责任内澄清', 'collaboration': '新合作邀请'}.get(r.get('type'), clean(r.get('type'))))
    add('累计等待：', duration(r.get('waiting_seconds')))
    a = mapping(r.get('admission')); add('当前呈现：', reason(a.get('reason')))
    if r.get('defer_until'): add('延期复核时间：', local_time(r.get('defer_until'), True))
    if r.get('cycle'): add('警示：', '已登记的请求依赖形成循环。')
    if r.get('object_id'): add('对象：', r['object_id'])
    lines += ['', '解除条件']; lines.extend(wrap(r.get('criteria') or '未报告', cols))
    lines += ['', '阻塞原因']; lines.extend(wrap(r.get('blocker') or '未报告', cols))
    lines += ['', '各请求者的确认']
    for w in records(r.get('waiters')):
        status = ('等待已关闭 ' + local_time(w['resolved_at'], True)) if w.get('resolved_at') is not None else '尚未确认解除'
        add('  ', actor(w.get('agent')) + '：' + status)
        if w.get('blocker'): add('    等待原因：', w['blocker'])
        if w.get('resolution'): add('    结论：', w['resolution'])
    if r.get('response_message'): add('答复消息 ID：', r['response_message'])
    m = s.message(clean(r.get('id')))
    if m:
        lines += ['', '请求原文']; lines.extend(wrap(m.get('body') or m.get('summary') or '', cols))
    lines += ['', '已答复不等于已解除；关闭等待可能是确认或取消，以原因和事件记录为准。']
    return lines


def agent_detail(p: dict, s: Snapshot, cols: int) -> list[str]:
    lines = []
    def add(label: str, val: Any): lines.extend(wrap(label + clean(val, True), cols))
    add('成员：', p.get('id')); add('角色：', p.get('role')); add('目标文件：', p.get('goal_ref'))
    if MIGRATION_NOTES and not p.get('checkpoint_time_known', True):
        add('工作卡更新：', MIGRATION_NOTES['unknown_time'])
    else:
        add('工作卡更新：', local_time(p.get('updated'), True))
    if p.get('possibly_stale'): add('提示：', '工作卡可能过时；不能据此判断离线或空闲。')
    w = mapping(p.get('work')); lines += ['', '当前工作']
    for name, key in [('研究对象', 'scopes'), ('需要', 'needs'), ('可提供', 'offers'), ('具体问题', 'questions')]:
        empty = '当前无需求' if key == 'needs' and key in w else '未登记'
        add(name + '：', joined(w.get(key), empty))
    add('工作说明：', w.get('summary') or '未登记')
    f = mapping(p.get('focus')); lines += ['', '当前重点：' + focus_name(p)]
    for name, key in [('任务', 'task'), ('阶段', 'phase'), ('理由', 'reason'), ('进展', 'progress'), ('来源', 'source')]:
        if f.get(key): add(name + '：', f[key])
    if f.get('review_at'): add('复核时间：', local_time(f['review_at'], True))
    for name, key in [('重点对象', 'scopes'), ('依据', 'dependencies'), ('允许的新请求', 'allowed_requests')]:
        if f.get(key): add(name + '：', joined(f[key], '无'))
    if f.get('mode') == 'protected':
        lines += ['', '重点保护不代表研究者离线或停止工作。']
    else:
        lines += ['', 'Hook 活动或工作卡更新时间不等于在线、空闲。']
    return lines


def header(s: Snapshot, agents: set[str], cols: int) -> list[str]:
    team, reqs = s.items('team'), s.items('open_requests')
    protected = sum(focus_name(p) in {'重点保护', '保护待复核'} for p in team)
    delayed = sum(mapping(r.get('admission')).get('state') == 'deferred' for r in reqs)
    stats = mapping(s.data.get('stats'))
    lines = ['COWORK  人类只读看板  |  ' + local_time(s.fetched, True),
             f"成员 {len(team)}  ·  重点保护 {protected}  ·  未结请求 {len(reqs)}（暂缓 {delayed}）  ·  记录总数 {stats.get('messages', '未报告')}",
             f"目录 {clean(s.data.get('root'))}",
             f"project_id: {s.project_id}  |  引擎 {s.release}",
             f"消息区仅含最近 {len(s.items('messages'))} 条非归档记录；事件 #{s.seq}。已处理 ≠ 接受任务/解除依赖。"]
    if agents: lines.append('列表筛选：' + '、'.join(sorted(agents)) + '（上方计数仍为整个项目）')
    return [truncate(line, cols) for line in lines]


def overview(s: Snapshot, cols: int, agents: set[str], expanded: bool = False) -> list[str]:
    lines = ['成员与当前工作']
    team = [p for p in s.items('team') if not agents or p.get('id') in agents]
    for p in team:
        f, w = mapping(p.get('focus')), mapping(p.get('work'))
        t = f.get('task') if f.get('mode') not in {None, 'open'} else joined(w.get('scopes'), '未登记对象')
        lines.append(pad(p.get('id'), 15) + '  ' + pad(focus_name(p), 12) + '  ' + truncate(t, max(8, cols - 31)))
        lines.extend(wrap(w.get('summary') or p.get('role') or '未登记工作说明', cols, '  '))
        if p.get('possibly_stale'): lines.append('  工作卡可能过时（不代表离线）。')
    if not team: lines.append('  无匹配成员。')
    reqs = [r for r in s.items('open_requests') if selected_request(r, agents)]
    lines += ['', f'等待与协作请求  /  {len(reqs)} 项']
    for r in reqs[:10 if not expanded else len(reqs)]:
        lines.extend(wrap(f"{waiter_names(r)} → {actor(r.get('target'))}  {translate(STATES, r.get('state'))}  ·  等待 {duration(r.get('waiting_seconds'))}", cols, '  '))
        lines.extend(wrap(truncate(request_problem(r, s), cols * 2 - 8), cols, '    '))
        lines.extend(wrap(reason(mapping(r.get('admission')).get('reason')), cols, '    '))
        if r.get('cycle'): lines.append('    注意：存在依赖循环。')
    if not reqs: lines.append('  没有登记中的未结请求；不据此推断研究是否顺利。')
    elif not expanded and len(reqs) > 10: lines.append(f'  还有 {len(reqs)-10} 项，请切到 [3 请求]。')
    msgs = [m for m in s.items('messages') if selected_message(m, agents)]
    lines += ['', '最近消息 / 用户便签']
    for m in msgs[:6 if not expanded else len(msgs)]:
        lines.extend(wrap(message_heading(m), cols, '  '))
        status = ' | '.join(actor(d.get('agent')) + '：' + receipt(d) for d in records(m.get('recipients')))
        lines.extend(wrap(status or '无收件回执', cols, '    '))
        if m.get('summary'): lines.extend(wrap(truncate(m['summary'], cols * 2), cols, '    '))
        if m.get('lifecycle') not in {None, 'stored'}: lines.append('    ' + translate(LIFECYCLE, m['lifecycle']))
        if m.get('needs_review'): lines.append('    注意：有待复核标记。')
    if not msgs: lines.append('  当前消息窗口内没有匹配消息。')
    elif not expanded and len(msgs) > 6: lines.append(f'  其余 {len(msgs)-6} 条请切到 [2 消息]。')
    hooks = s.items('hooks'); live = [h for h in hooks if h.get('origin') not in {'fixture', 'test', 'synthetic'}]
    lines += ['', 'Hook 观察']
    if live:
        latest = max(live, key=lambda x: number(x.get('last_at')))
        lines.extend(wrap(f"非 fixture 事件最近记录：{clean(latest.get('event'))} / {local_time(latest.get('last_at'), True)}。这不证明模型已理解提示。", cols, '  '))
    else: lines.append('  未见非 fixture 事件记录；不据此推断在线状态。')
    if hooks and len(live) != len(hooks): lines.append('  含模拟/fixture 记录，不能用作真实客户端验收。')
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
            elif color and (value.startswith('> ') or value.startswith('错误：')):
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
            return ['COWORK  人类只读看板', '正在读取本地观察接口……', '',
                    '错误：' + truncate(error, max(8, cols - 6)) if error else '', '', 'q 退出；不会停止研究 Agent。']
        top = header(s, self.agents, cols)
        labels = ['1 总览', '2 消息/便签', '3 等待请求', '4 成员']
        top += ['  '.join(('[' + x + ']') if i + 1 == self.view else x for i, x in enumerate(labels))]
        if error:
            top += [truncate('错误：' + error, cols), '显示的是上一次成功快照，不能当作当前状态。']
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
            footer = f'详情快照 {local_time(saved.fetched)} · 行 {self.detail_scroll+1} 起；Esc 返回，j/k 滚动，空格翻页，q 退出'
        elif self.view == 1:
            body = overview(s, cols, self.agents)
            self.max_scroll = max(0, len(body) - room)
            self.scroll = min(self.scroll, self.max_scroll)
            footer = f'总览行 {self.scroll+1}–{min(len(body), self.scroll+room)}/{len(body)} · 1-4 切页；j/k 滚动；r 刷新；q 退出'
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
                    line2 = ' | '.join(actor(d.get('agent')) + '：' + receipt(d) for d in records(item.get('recipients')))
                    line3 = clean(item.get('summary')) or clean(item.get('id'))
                    if item.get('needs_review'): line3 = '待复核 · ' + line3
                    if item.get('lifecycle') not in {None, 'stored'}: line3 = translate(LIFECYCLE, item['lifecycle']) + ' · ' + line3
                elif self.view == 3:
                    line1 = f"{waiter_names(item)} → {actor(item.get('target'))}  [{translate(STATES, item.get('state'))}]  等待 {duration(item.get('waiting_seconds'))}"
                    line2 = request_problem(item, s)
                    line3 = reason(mapping(item.get('admission')).get('reason'))
                    if item.get('cycle'): line3 = '依赖循环 · ' + line3
                else:
                    line1 = actor(item.get('id')) + '  [' + focus_name(item) + ']'
                    line2 = clean(mapping(item.get('work')).get('summary')) or clean(item.get('role'))
                    line3 = '对象：' + joined(mapping(item.get('work')).get('scopes'))
                    if item.get('possibly_stale'): line3 += ' · 工作卡可能过时'
                body.extend([truncate(marker + line1, cols), truncate('    ' + line2, cols), truncate('    ' + line3, cols)])
            if not body: body = ['没有匹配记录。']
            footer = f'{self.selected+1 if self.last_items else 0}/{len(self.last_items)} · ↑↓/j/k 选择；Enter 详情；Tab 切页；r 刷新；q 退出'
        body += [''] * max(0, room - len(body))
        return top + body[:room] + ['─' * cols, truncate(footer, cols), truncate('只读：不改变回执、同步游标或重点。Hook 活动不等于在线，声明状态不等于证明核验。', cols)]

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
        if not m: raise ViewError('此 ID 不在当前最近消息窗口中；可增大 --limit，最大 200。未调用 Agent 读取接口。')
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
        lines[2] = "目录 " + clean(s.data.get("root"))
    print('\n'.join(lines), flush=True)


def event_lines(e: dict, lookup: dict[str, dict], s: Snapshot, cols: int, details: bool) -> list[str]:
    kind, who, entity = clean(e.get('kind')), actor(e.get('actor')), clean(e.get('entity'))
    d = mapping(e.get('data')); m = lookup.get(entity, {})
    lines = [f"[{local_time(e.get('created'), True)}] #{e.get('seq', '?')}  {who} · {EVENTS.get(kind, kind or '未知事件')}"]
    title = clean(m.get('title'))
    if title: lines += wrap('  ' + title, cols)
    lines += wrap('  引用：' + entity, cols)
    if kind == 'message.stored':
        lines += wrap('  收件人：' + joined(d.get('recipients'), '无定向收件人'), cols)
        if m:
            for r in records(m.get('recipients')): lines += wrap('  ' + actor(r.get('agent')) + '：' + receipt(r), cols)
            text = m.get('body') if details else m.get('summary')
            if text: lines += wrap(text, cols, '  ')
        else: lines += wrap('  正文不在本轮快照窗口中；事件仍已记录，未代 Agent 读取。', cols)
    elif kind == 'message.handled':
        lines += wrap('  处置：' + translate(DISPOSITIONS, d.get('disposition')) + '；不等于解除请求。', cols)
        for r in records(m.get('recipients')):
            if actor(r.get('agent')) == who and r.get('handling_note'): lines += wrap(r['handling_note'], cols, '  ')
    elif kind == 'focus.changed':
        lines += wrap('  对象：' + entity + '；模式：' + translate(FOCUS, d.get('mode')) + '；任务：' + clean(d.get('task')), cols)
    elif kind == 'request.responded': lines += wrap('  当前记录：' + translate(STATES, d.get('state')) + '；答复：' + clean(d.get('reply')), cols)
    elif kind in {'request.waiter_resolved', 'request.cancelled_by_waiter'}: lines += wrap(f"  尚未关闭的等待人数：{d.get('remaining', '未报告')}", cols)
    elif kind == 'presentation.emitted': lines += wrap('  仅表示接入层输出提示；消息：' + joined(d.get('messages'), '无'), cols)
    elif kind == 'work.updated': lines += wrap('  对象：' + joined(d.get('scopes')), cols)
    elif kind not in {'message.read'}:
        for k, v in d.items():
            if k in {'token', 'probe_token'}: continue
            if isinstance(v, (str, int, float, bool)):
                lines += wrap(f'  {clean(k)}：{clean(v)}', cols)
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
                if cursor is not None: print('[提示] 项目或事件序号变化，重新建立观察基线；不是历史重放。', flush=True)
                project, cursor = s.project_id, s.seq; cache.clear()
                print('\n'.join(header(s, args.agents, args.width)), flush=True)
                print('事件观察开始。启动时仅展示少量最近消息；后续按事件序号读取。', flush=True)
                for m in reversed(s.items('messages')[:args.tail]):
                    if selected_message(m, args.agents):
                        print('\n'.join(wrap('历史：' + message_heading(m), args.width)), flush=True)
                        if args.details and m.get('body'): print('\n'.join(wrap(m['body'], args.width, '  ')), flush=True)
            for m in s.items('messages'):
                mid = clean(m.get('id')); cache[mid] = m; cache.move_to_end(mid)
            while len(cache) > 2000: cache.popitem(last=False)
            if last_error:
                print('[恢复] 只读查询恢复。', flush=True); last_error = ''
            for _ in range(5):  # Bounded per loop; never jump past unprinted event pages.
                batch = client.events(cursor)
                es = records(batch.get('events'))
                # An event can commit between observe and events. Refresh before
                # rendering its title/body rather than permanently losing the body
                # from the human log merely because the first snapshot was older.
                if any(e.get('kind') == 'message.stored' and e.get('entity') not in cache for e in es):
                    fresh = client.fetch()
                    if fresh.project_id != project:
                        raise ViewError('读取事件时项目发生变化，下轮重新建立基线。')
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
                if not es: raise ViewError('事件接口报告 has_more 但没有事件；停止游标推进。')
            else:
                print('[提示] 事件较多，下轮继续读取剩余页，不跳过游标。', flush=True)
        except (ViewError, OSError, UnicodeError) as exc:
            err = clean(str(exc)); now = time.monotonic()
            if err != last_error or now - error_at >= 30:
                print('[读取失败] ' + err + '；未修改研究状态。', file=sys.stderr, flush=True)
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
                    frame = ['COWORK 只读看板', '终端过小，建议至少 45 列 × 14 行。',
                             '放大终端；或用 --once 输出普通文本。', 'q 退出（不停止 Agent）。']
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
    except ValueError as exc: raise argparse.ArgumentTypeError('需要数值。') from exc
    if not math.isfinite(n) or not .5 <= n <= 3600: raise argparse.ArgumentTypeError('范围为 0.5 到 3600 秒。')
    return n


def guard_location(root: Path) -> None:
    for directory in reversed((root, *root.parents)):
        try:
            (directory / ".codex" / "cowork.paused").lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise ViewError("无法确认协作暂停状态。") from None
        raise ViewError("项目已暂停协作。")


def locate_root(value: str | None) -> Path:
    if value:
        root = Path(value).expanduser().resolve()
        guard_location(root)
        if not (root/'cowork/tools/cowork.py').is_file():
            raise ViewError(f'指定目录未找到 cowork/tools/cowork.py：{root}')
        return root
    current = Path.cwd().resolve()
    guard_location(current)
    for root in [current, *current.parents]:
        if (root/'cowork/tools/cowork.py').is_file() and (root/'cowork/project.toml').is_file(): return root
    raise ViewError('当前目录及上级目录没有安装后的 cowork/tools/cowork.py。请在项目根目录运行，或指定 --root。')


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Cowork Next 中文只读看板：成员、消息、便签、等待关系；不修改研究状态。')
    p.add_argument('--root', help='项目根目录；默认从当前目录向上查找')
    p.add_argument('--mode', choices=['dashboard', 'events'], default='dashboard')
    p.add_argument('--view', choices=['overview', 'messages', 'requests', 'agents'], default='overview')
    p.add_argument('--interval', type=positive, default=2., help='刷新间隔秒，默认 2')
    p.add_argument('--timeout', type=positive, default=8., help='单次只读查询超时秒，默认 8')
    p.add_argument('--limit', type=int, default=60, help='最近非归档消息窗口，1..200，默认 60；非全部历史')
    p.add_argument('--tail', type=int, default=10, help='events 启动时历史消息条数，0..200')
    p.add_argument('--agent', action='append', default=[], help='按实际 Agent-ID 筛选，可重复或逗号分隔；不猜 A1 别名')
    p.add_argument('--once', action='store_true', help='输出一次人类可读文本后退出')
    p.add_argument('--details', action='store_true', help='显式载入消息正文；事件日志也会输出正文，可能保存研究材料')
    p.add_argument('--message', help='只读展示最近窗口内指定消息全文；隐含 --once')
    p.add_argument('--width', type=int, default=100, help='普通文本或事件日志宽度，40..240')
    p.add_argument('--no-color', action='store_true', help='禁用看板颜色；日志从不输出颜色')
    p.add_argument('--snapshot', type=Path, help='离线读取 observe JSON 快照，不连接数据库，隐含 --once')
    p.add_argument('--version', action='version', version=VERSION)
    a = p.parse_args(argv)
    if not 1 <= a.limit <= 200: p.error('--limit 必须在 1..200 之间')
    if not 0 <= a.tail <= 200: p.error('--tail 必须在 0..200 之间')
    if not 40 <= a.width <= 240: p.error('--width 必须在 40..240 之间')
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
            print('非交互终端，改用人类可读事件日志；仅查看一次请加 --once。', file=sys.stderr, flush=True)
            args.mode = 'events'
        if args.mode == 'events': return events_mode(client, args)
        return dashboard(client, args)
    except KeyboardInterrupt:
        print('\n看板已退出；未停止研究 Agent，未改动任何回执。', file=sys.stderr)
        return 130
    except BrokenPipeError:
        try: sys.stdout = open(os.devnull, 'w')
        except OSError: pass
        return 0
    except (ViewError, OSError, UnicodeError) as exc:
        print('无法读取协作状态：' + clean(str(exc)), file=sys.stderr)
        return 2
    finally:
        if client: client.close()
        signal.signal(signal.SIGTERM, old_term)


if __name__ == '__main__':
    raise SystemExit(main())
