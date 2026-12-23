"""Bounded, payload-free tool receipts. Diagnostics never execute or retry tools."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import struct
import threading
import time

DEVICE = {
    "set_tracking": "眼神追踪",
    "set_actions": "动作",
    "set_expression": "表情与动作",
    "countdown": "倒计时",
    "set_view": "看物模式",
    "stage": "表演和屏幕",
    "set_volume": "扬声器音量",
    "get_head_pose": "读取头部姿态",
    "look_at": "转头",
    "center_head": "回正",
    "capture_photo": "拍照",
}
HOST = {
    "host_home": "家庭工具",
    "get_current_view": "共享画面",
    "get_visual_context": "本地视觉",
}
KINDS = {"memory": "记忆", "todo": "待办", "shopping": "购物"}
OPS = {
    "add": "添加",
    "list": "查询",
    "edit": "编辑",
    "delete": "删除",
    "done": "完成",
    "undo": "恢复",
}
STATUS = ("", "完成", "失败", "动作跳过", "已排队", "已接受", "已请求", "已取消")
ENTRY = struct.Struct("<QII")
SIZE = ENTRY.size * 8
TIMEOUT = 10


def tag(cid):
    value = 14695981039346656037
    for b in cid.encode("utf8"):
        value = ((value ^ b) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return value


def unpack(data):
    if len(data) != SIZE:
        raise ValueError()
    result = []
    for key, state, us in ENTRY.iter_unpack(data):
        if not (key or state or us):
            continue
        if not key or not 0 < state < len(STATUS):
            raise ValueError()
        result.append((key, STATUS[state], round(us / 1000)))
    return result


@dataclass
class Row:
    key: int
    name: str
    label: str
    source: str
    start: float
    stamp: str
    state: str = "待确认"
    duration: int | None = None
    late: bool = False
    notified: bool = False

    def expire(self, now):
        if self.state == "待确认" and now - self.start >= TIMEOUT:
            self.state = "超时未确认"
            self.duration = TIMEOUT * 1000

    def finish(self, state, now, ms=None):
        self.expire(now)
        if self.state not in ("待确认", "超时未确认"):
            return
        self.late = self.state == "超时未确认"
        self.state = state
        self.duration = max(0, round((now - self.start) * 1000)) if ms is None else ms


class History:
    def __init__(self):
        self.lock = threading.Lock()
        self.rows = deque(maxlen=40)
        self.early = deque(maxlen=32)
        self.device_at = None
        self.input_at = None
        self.input_time = None

    def start(self, name, cid, now):
        if not isinstance(cid, str) or not 0 < len(cid) <= 128 or not cid.isascii():
            return
        if name in DEVICE:
            source, label = "机器人", DEVICE[name]
        elif name in HOST:
            source, label = "Mac mini", HOST[name]
        elif name == "web_search":
            source, label = "云端", "联网搜索"
        else:
            return
        key = tag(cid)
        with self.lock:
            if any(r.key == key for r in self.rows):
                return
            row = Row(
                key, name, label, source, now, datetime.now().strftime("%H:%M:%S")
            )
            self.rows.appendleft(row)
            if name in DEVICE:
                for at, k, state, ms in self.early:
                    if k == key and now - at <= 15:
                        row.finish(state, now, ms)
                        break
            return row

    def device(self, records, now):
        with self.lock:
            self.device_at = now
            for key, state, ms in records:
                row = next(
                    (r for r in self.rows if r.key == key and r.name in DEVICE), None
                )
                if row:
                    row.finish(state, now, ms)
                elif not any(k == key for _, k, _, _ in self.early):
                    self.early.append((now, key, state, ms))

    def finish(self, cid, state, now, operation=""):
        key = tag(cid)
        with self.lock:
            for row in self.rows:
                if row.key == key and row.name not in DEVICE:
                    if row.name == "host_home":
                        category, _, op = operation.partition(".")
                        if category in KINDS and op in OPS:
                            row.label = KINDS[category] + " · " + OPS[op]
                    row.finish(state, now)
                    return

    def snapshot(self):
        now = time.monotonic()
        with self.lock:
            rows = []
            for r in self.rows:
                r.expire(now)
                rows.append(
                    dict(
                        time=r.stamp,
                        tool=r.label,
                        source=r.source,
                        state=r.state,
                        ms=r.duration,
                        late=r.late,
                    )
                )
            return dict(
                device=self.device_at is not None and now - self.device_at < 25,
                input_time=self.input_time,
                observed=bool(
                    self.rows
                    and self.input_at is not None
                    and self.rows[0].start >= self.input_at
                ),
                rows=rows,
            )


history = History()


class Turn:
    """Only send negative feedback about this turn. A later user turn supersedes it."""

    def __init__(self, store=None):
        self.store = store or history
        self.active = deque(maxlen=12)

    def event(self, event, now):
        kind = event.get("type")
        if kind in ("session.paused", "session.resumed", "session.closed", "error") or (
            kind == "session.input_transcript.delta"
            and (event.get("delta") or "").strip()
        ):
            self.active.clear()
            if kind == "session.input_transcript.delta":
                with self.store.lock:
                    self.store.input_at = now
                    self.store.input_time = datetime.now().strftime("%H:%M:%S")
        if kind != "response.event":
            return
        sub = event.get("event") or {}
        item = sub.get("item") or {}
        t = sub.get("type")
        if item.get("type") == "web_search_call":
            cid = item.get("id")
            if t in (
                "response.output_item.added",
                "response.output_item.done",
            ) and isinstance(cid, str):
                self.store.start("web_search", cid, now)
                if t == "response.output_item.done" and item.get("status") in (
                    "completed",
                    "failed",
                ):
                    self.store.finish(
                        cid, "完成" if item["status"] == "completed" else "失败", now
                    )
        if t == "response.output_item.done" and item.get("type") == "function_call":
            name = item.get("name")
            if isinstance(name, str):
                row = self.store.start(name, item.get("call_id"), now)
                if row:
                    self.active.append(row)

    def notice(self, now):
        with self.store.lock:
            for row in self.active:
                row.expire(now)
                if row.notified or now - row.start > 15:
                    continue
                if row.state in ("失败", "动作跳过", "超时未确认", "已取消"):
                    row.notified = True
                    return f"工具状态 {row.name} {row.state}。仅在仍回答该请求时说明实际结果，勿报成功，勿重试，不另起对话。"
