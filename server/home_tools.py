"""Local, shared household tools. No microphone, raw transcript or device access."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import tool_receipts

DB = Path.home() / ".config/openai-live-esp32/home.sqlite3"
KINDS = ("shopping", "todo", "memory")
OPS = ("list", "add", "edit", "done", "undo", "delete")
POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="household")


def connect():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.close(os.open(DB, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600))
    if DB.stat().st_mode & 0o077:
        raise PermissionError("Unsafe household file permissions")
    db = sqlite3.connect(DB, timeout=0.35)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA secure_delete=ON;
        CREATE TABLE IF NOT EXISTS entries(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
            text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
            updated INTEGER NOT NULL, UNIQUE(kind,text));
        CREATE TABLE IF NOT EXISTS settings(kind TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS receipts(token TEXT PRIMARY KEY, created INTEGER NOT NULL);
    """)
    return db


def enabled(db, kind):
    return bool(
        db.execute(
            "SELECT 1 FROM settings WHERE kind=? AND enabled=1", (kind,)
        ).fetchone()
    )


def _snapshot(db):
    return dict(
        enabled={k: enabled(db, k) for k in KINDS},
        entries=[dict(r) for r in db.execute("SELECT * FROM entries ORDER BY id DESC")],
    )


def snapshot():
    with closing(connect()) as db:
        db.execute("BEGIN")
        return _snapshot(db)


def validate(args):
    if not isinstance(args, dict) or set(args) != {"kind", "op", "id", "text"}:
        raise ValueError()
    kind, op, num, text = (args[k] for k in ("kind", "op", "id", "text"))
    if (
        kind not in KINDS
        or op not in OPS
        or type(num) is not int
        or not 0 <= num <= 2**53
        or not isinstance(text, str)
        or len(text) > 120
        or not text.isprintable()
    ):
        raise ValueError()
    text = text.strip()
    if (op in ("add", "list")) != (num == 0) or (
        kind == "memory" and op in ("done", "undo")
    ):
        raise ValueError()
    if op in ("add", "edit") and not text or op in ("done", "undo", "delete") and text:
        raise ValueError()
    return kind, op, num, text


def apply(db, args, web=False, expected=None):
    kind, op, num, text = validate(args)
    if not web and not enabled(db, kind):
        return dict(error="disabled")
    now = time.time_ns() // 1000
    if op == "list":
        rows = db.execute(
            """SELECT id,text,done,updated FROM entries WHERE kind=? AND instr(text,?)>0
            ORDER BY done,id DESC LIMIT 13""",
            (kind, text),
        ).fetchall()
        return dict(items=[dict(r) for r in rows[:12]], more=len(rows) > 12)
    if op == "add":
        rows = []
        parts = [text] if web or kind == "memory" else text.split("|")
        if not 1 <= len(parts) <= 8 or any(not part.strip() for part in parts):
            raise ValueError()
        for part in parts:
            part = part.strip()
            db.execute(
                """INSERT INTO entries(kind,text,updated) VALUES(?,?,?)
                ON CONFLICT(kind,text) DO UPDATE SET done=0, updated=excluded.updated
                WHERE entries.done=1""",
                (kind, part, now),
            )
            rows.append(
                db.execute(
                    "SELECT id FROM entries WHERE kind=? AND text=?", (kind, part)
                ).fetchone()[0]
            )
        return dict(saved=rows)
    row = db.execute(
        "SELECT * FROM entries WHERE kind=? AND id=?", (kind, num)
    ).fetchone()
    if not row or (expected is not None and row["updated"] != expected):
        return dict(error="changed_or_missing")
    if op == "delete":
        db.execute("DELETE FROM entries WHERE id=?", (num,))
    elif op == "edit":
        db.execute("UPDATE entries SET text=?,updated=? WHERE id=?", (text, now, num))
    else:
        db.execute(
            "UPDATE entries SET done=?,updated=? WHERE id=?",
            (int(op == "done"), now, num),
        )
    return dict(ok=True, id=num)


def web_update(request, *, include_state=False):
    if not isinstance(request, dict):
        raise ValueError()
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if set(request) == {"kind", "enabled"}:
            if request["kind"] not in KINDS or type(request["enabled"]) is not bool:
                raise ValueError()
            db.execute(
                "INSERT OR REPLACE INTO settings VALUES(?,?)",
                (request["kind"], request["enabled"]),
            )
            result = dict(ok=True)
        else:
            request = request.copy()
            expected = request.pop("updated", None)
            if request.get("op") != "add" and type(expected) is not int:
                raise ValueError()
            try:
                result = apply(db, request, True, expected)
            except sqlite3.IntegrityError:
                return dict(error="duplicate")
        if include_state and "error" not in result:
            result["state"] = _snapshot(db)
        return result


def household(args, token, cancelled, versions):
    kind, op, num, _ = validate(args)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "DELETE FROM receipts WHERE created < ?", (int(time.time()) - 86400,)
        )
        if db.execute("SELECT 1 FROM receipts WHERE token=?", (token,)).fetchone():
            return dict(error="already_handled")
        # Require a fresh list result from this turn for destructive changes.
        if num and num not in versions:
            return dict(error="list_first")
        data = apply(db, args, expected=versions.get(num))
        if cancelled():
            db.rollback()
            return dict(error="cancelled")
        db.execute("INSERT INTO receipts VALUES(?,?)", (token, int(time.time())))
        return data


SCHEMA = dict(
    type="function",
    name="host_home",
    strict=True,
    description='Explicit memory: add directly. Recall: list. Separate shopping/todo additions with |. id=0 for list/add. Unused text="".',
    parameters=dict(
        type="object",
        additionalProperties=False,
        required=["kind", "op", "id", "text"],
        properties=dict(
            kind=dict(type="string", enum=list(KINDS)),
            op=dict(type="string", enum=list(OPS)),
            id=dict(type="integer"),
            text=dict(type="string"),
        ),
    ),
)
REGISTRY = {"host_home": (SCHEMA, household)}


def run(name, raw, token, cancelled, versions):
    try:
        if not isinstance(raw, str) or len(raw.encode()) > 1024:
            raise ValueError()
        if cancelled():
            return dict(error="cancelled")
        return REGISTRY[name][1](json.loads(raw), token, cancelled, versions)
    except sqlite3.IntegrityError:
        return dict(error="duplicate")
    except (TypeError, ValueError, RecursionError, KeyError):
        return dict(error="invalid_request")
    except (OSError, sqlite3.Error):
        return dict(error="unavailable")


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value)


class Calls:
    """Match completed, single-tool responses. A new input invalidates late work."""

    def __init__(self, sid):
        self.sid = sid
        self.versions = {}
        self.seen = deque(maxlen=64)
        self.reset()

    def reset(self):
        if getattr(self, "stop", None):
            self.stop.set()
        self.stop = threading.Event()
        self.did = self.rid = self.call = self.future = None
        self.multiple = False
        self.versions.clear()
        self.speech = 0
        self.pending = False
        self.awaiting = None

    def suppress_observations(self, now):
        # Keep tracking running locally while the model finishes a household call.
        return self.pending or (self.awaiting is not None and now - self.awaiting < 6)

    def event(self, e, now):
        kind = e.get("type")
        if kind == "session.output_transcript.delta" and self.awaiting is not None:
            print(
                "Host subsequent speech ms",
                int((now - self.awaiting) * 1000),
                flush=True,
            )
            self.awaiting = None
        if kind in ("session.paused", "session.resumed", "session.closed", "error"):
            self.reset()
        elif kind == "session.input_transcript.delta" and e.get("delta", "").strip():
            if self.did:
                self.reset()
            self.speech = now
        elif kind == "session.delegation.created":
            incoming = self.speech
            self.reset()
            did = (e.get("delegation") or {}).get("id")
            if valid_id(did):
                print("Host delegation received", flush=True)
                self.did = did
                self.speech = incoming
        elif (
            kind == "response.event" and self.did and e.get("delegation_id") == self.did
        ):
            sub = e.get("event", {})
            t = sub.get("type")
            rid = (sub.get("response") or {}).get("id")
            if t == "response.created" and valid_id(rid):
                self.rid = rid
                self.call = None
                self.multiple = False
            elif (
                t == "response.output_item.done"
                and self.rid
                and sub.get("response_id", self.rid) == self.rid
            ):
                item = sub.get("item", {})
                if item.get("type") != "function_call":
                    return
                cid = item.get("call_id")
                if self.call and cid != self.call.get("call_id"):
                    self.multiple = True
                if valid_id(cid):
                    self.call = item
            elif t in (
                "response.failed",
                "response.cancelled",
                "response.incomplete",
                "error",
            ):
                self.reset()
            elif (
                t == "response.completed" and self.rid and rid == self.rid and self.call
            ):
                item = self.call
                self.rid = self.call = None
                cid, name = item["call_id"], item.get("name")
                if (
                    not isinstance(name, str)
                    or not name.startswith("host_")
                    or cid in self.seen
                ):
                    return
                # Only log validated operation labels. Never log text or identifiers.
                self.operation = "unknown"
                if name == "host_home":
                    try:
                        category, op, _, _ = validate(json.loads(item.get("arguments")))
                        self.operation = category + "." + op
                    except (ValueError, TypeError, RecursionError):
                        pass
                print("Host function received", self.operation, flush=True)
                self.seen.append(cid)
                self.cid = cid
                self.start = now
                self.name = name if name in REGISTRY else "unknown"
                self.deadline = now + 2
                if self.multiple or not self.speech or now - self.speech > 25:
                    self.future = None
                    self.error = "need_new_request"
                    self.pending = True
                    return
                token = hashlib.sha256((self.sid + "|" + cid).encode()).hexdigest()
                stop, deadline = self.stop, self.deadline
                self.future = POOL.submit(
                    run,
                    name,
                    item.get("arguments"),
                    token,
                    lambda: stop.is_set() or time.monotonic() >= deadline,
                    self.versions.copy(),
                )
                self.pending = True

    def take(self, now):
        if self.stop.is_set() or not self.pending:
            return
        if not self.future:
            result = dict(error=self.error)
        elif self.future.done():
            try:
                result = self.future.result()
            except Exception:
                result = dict(error="unavailable")
        elif now >= self.deadline:
            self.stop.set()
            result = dict(error="timeout_check_status")
        else:
            return
        self.pending = False
        if self.name == "host_home" and "items" in result:
            self.versions = {r["id"]: r.pop("updated") for r in result["items"]}
            if not result["items"]:
                result["status"] = "no_match"
        self.awaiting = now
        error = result.get("error")
        state = {
            "disabled": "已禁用",
            "cancelled": "已取消",
            "already_handled": "重复拦截",
            "need_new_request": "未授权",
            "timeout_check_status": "超时未确认",
            "changed_or_missing": "记录已变更",
            "list_first": "请先查询",
        }.get(
            error,
            "失败"
            if error
            else "无匹配"
            if result.get("status") == "no_match"
            else "完成",
        )
        tool_receipts.history.finish(self.cid, state, now, self.operation)
        print(
            "Host tool",
            self.name,
            self.operation,
            "result",
            result.get("error", "ok"),
            "ms",
            int((now - self.start) * 1000),
            flush=True,
        )
        item = dict(
            type="function_call_output",
            call_id=self.cid,
            output=json.dumps(result, ensure_ascii=False),
        )
        return json.dumps(dict(type="response.item.create", item=item)), json.dumps(
            dict(type="response.create")
        )


class DirectHome:
    """Single owner for paired Alpha 7 calls. Never relay a late Sideband copy."""

    def __init__(self, sid):
        self.sid = sid
        self.scope = None
        self.versions = {}
        self.expires = 0

    def reply(self, packet):
        now = time.monotonic()
        try:
            if len(packet) != 960 or packet[:4] != b'H763':
                raise ValueError()
            cid = packet[4:69].rstrip(b'\0').decode('ascii')
            did = packet[69:198].rstrip(b'\0').decode('ascii')
            raw = packet[198:].rstrip(b'\0')
            if (not valid_id(cid) or not valid_id(did) or len(cid) > 64
                    or len(did) > 128 or len(raw) > 512):
                raise ValueError()
            text = raw.decode('utf8')
            kind, op, _, _ = validate(json.loads(text))
        except (ValueError, TypeError, RecursionError):
            return self.pack(dict(error='invalid_request'))

        scope = (did, kind)
        if scope != self.scope or now >= self.expires:
            self.versions.clear()
        self.scope = scope
        tool_receipts.history.start('host_home', cid, now)
        token = hashlib.sha256((self.sid + '|' + cid).encode()).hexdigest()
        result = run('host_home', text, token, lambda: time.monotonic()-now > .65,
                     self.versions.copy())
        self.versions.clear()
        if 'items' in result:
            items = result['items']
            versions = {r['id']: r.pop('updated') for r in items}
            if not items:
                result['status'] = 'no_match'
            while len(self.encode(result)) > 954 and items:
                result['more'] = True
                items.pop()
            self.versions = {r['id']: versions[r['id']] for r in items}
            self.expires = now + 25
        ok = 'error' not in result
        tool_receipts.history.finish(cid, '完成' if ok else '失败', time.monotonic(), kind+'.'+op)
        print('LAN home', kind, op, result.get('error', 'ok'),
              'ms', round((time.monotonic()-now)*1000), flush=True)
        return self.pack(result)

    @staticmethod
    def encode(result):
        return json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode()

    @classmethod
    def pack(cls, result):
        body = cls.encode(result)
        if len(body) > 954:
            return cls.pack(dict(error='result_too_large'))
        return (b'R763' + bytes(['error' not in result]) + body).ljust(960, b'\0')
