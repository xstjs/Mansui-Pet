"""Small, on-demand client for the local Codex app-server stdio protocol."""

from collections import OrderedDict
from contextlib import closing, contextmanager
from dataclasses import dataclass
import json
import os
import sqlite3
from pathlib import Path
import shutil
import subprocess
from threading import Lock, Timer
from time import time
from uuid import UUID, uuid4


class CodexError(Exception):
    """Safe to show to the user. Never include raw server responses."""


def executable():
    for app in ("ChatGPT", "Codex"):
        path = Path(f"/Applications/{app}.app/Contents/Resources/codex-cli/bin/codex")
        if path.is_file():
            return str(path)
    path = shutil.which("codex")
    if not path:
        raise CodexError("找不到 Codex。请安装或更新桌面客户端并登录。")
    return path


@contextmanager
def server():
    with subprocess.Popen(
        [executable(), "app-server", "--stdio"],
        cwd=Path.home(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        encoding="utf-8",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:
        timer = Timer(20, process.kill)
        timer.start()

        def call(method, **params):
            message = {"method": method, "params": params}
            if method != "initialized":
                message["id"] = str(uuid4())
            process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
            process.stdin.flush()
            if "id" not in message:
                return
            for line in process.stdout:
                reply = json.loads(line)
                if reply.get("id") != message["id"] or "method" in reply:
                    continue
                if "error" in reply:
                    raise CodexError("Codex 无法完成请求，请检查登录状态和客户端版本。")
                return reply["result"]
            raise CodexError("Codex 连接超时或已关闭，请刷新。")

        try:
            call(
                "initialize",
                clientInfo={"name": "mansui_pet", "version": "1.0"},
                capabilities={"experimentalApi": True},
            )
            call("initialized")
            yield call
        finally:
            timer.cancel()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()


@dataclass(frozen=True)
class Session:
    id: str
    title: str
    project: str
    updated: int
    status: str
    turn_start: int = 0


class CompletionTracker:
    """Only retain turn times and states. Never replay history on startup."""

    def __init__(self):
        self.started = int(time())
        self.previous = {}

    def observe(self, tasks):
        finished = []
        for task in tasks:
            if task.status in ("未同步", "待确认", "未查询", "暂无记录"):
                continue
            start = task.turn_start or task.updated
            old_start, old_status = self.previous.get(task.id, (0, None))
            was_active = old_status in ("进行中", "待回复", "待批准")
            success = ("已完成", "已回复")
            # A follow-up may give an active desktop turn a later recency
            # than its actual start. The final record restores the earlier time.
            if was_active and old_start == task.updated and start < old_start:
                start = old_start
            if start < old_start or (start == old_start and old_status in success):
                continue
            if task.status in success:
                # Also catch a whole short turn between two polls.
                new_turn = start > max(self.started, old_start)
                if was_active or new_turn:
                    finished.append(task)
            self.previous[task.id] = (start, task.status)
        # Limit memory without losing a running task on a transient empty page.
        if len(self.previous) > 128:
            current = {t.id for t in tasks}
            self.previous = {k: v for k, v in self.previous.items() if k in current}
        return finished


def status_of(thread, turn):
    runtime = thread["status"]
    if runtime["type"] == "active":
        flags = runtime.get("activeFlags", [])
        if "waitingOnApproval" in flags:
            return "待批准"
        if "waitingOnUserInput" in flags:
            return "待回复"
        return "进行中"
    if runtime["type"] == "systemError":
        return "异常"
    # An independent server can see an unfinished desktop turn as interrupted.
    if turn.get("status") == "interrupted" and turn.get("completedAt") is None:
        return "待确认"
    return {
        "completed": "已完成",
        "failed": "失败",
        "interrupted": "已中断",
        "inProgress": "进行中",
    }.get(turn.get("status"), "暂无记录")


def sessions(call, **filters):
    # Include desktop providers even if the CLI has a different default provider.
    page = call(
        "thread/list",
        currentAccountOnly=True,
        archived=False,
        useStateDbOnly=True,
        modelProviders=[],
        sortKey="recency_at",
        limit=16,
        **filters,
    )
    return [
        row
        for row in page["data"]
        if not row.get("parentThreadId") and not row.get("attachedToThreadId")
    ], page.get("nextCursor")


def latest(call, tid, view):
    result = call(
        "thread/turns/list",
        threadId=tid,
        limit=1,
        sortDirection="desc",
        itemsView=view,
        deferImages=True,
    )
    return next(iter(result["data"]), {})


def desktop_value(database, sql, args):
    """Read only scoped desktop hints. Older installations may lack any of them."""
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    try:
        uri = (home / database).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.08)) as db:
            result = db.execute(sql, args).fetchone()
            return result[0] if result else None
    except (sqlite3.Error, OSError, ValueError):
        return None


def published_at(tid):
    value = desktop_value(
        "state_5.sqlite",
        "SELECT last_published_turn FROM thread_read_receipts WHERE thread_id=?",
        (tid,),
    )
    try:
        turn_id = UUID(str(value))
    except ValueError:
        return None
    # Codex turn IDs are UUIDv7. Compare their start times, not file modification dates.
    if turn_id.version == 7:
        return (turn_id.int >> 80) // 1000
    return None


def last_prompt(tid):
    path = f'$."{UUID(tid)}"[#-1].markdown'
    text = desktop_value(
        ".codex-global-state.sqlite",
        "SELECT substr(json_extract(value, ?),1,1400) FROM settings "
        "WHERE key='prompt-history' AND json_valid(value) AND json_extract(value, ?) IS NOT NULL LIMIT 1",
        (path, path),
    )
    return text.strip() if isinstance(text, str) else ""


# A follow-up can advance recencyAt without starting a new turn. Observe the
# publication transition for that same activity, retaining no conversation text.
_active_publications = OrderedDict()
_activity_lock = Lock()


def desktop_status(tid, recent, end):
    active = desktop_value(
        "sqlite/codex.db",
        "SELECT max(observed_at_ms) FROM active_chat_turns WHERE thread_id=?",
        (tid,),
    )
    published = published_at(tid)
    key = (tid, recent)
    with _activity_lock:
        if active:
            _active_publications.setdefault(key, published)
            if len(_active_publications) > 64:
                _active_publications.popitem(last=False)
            return "进行中"
        baseline = _active_publications.get(key)
    if published and (
        published >= max(recent, end) - 1
        or (baseline and published > baseline and published > end)
    ):
        return "已回复"
    return "未同步"


def current_turn(call, row, view):
    """Reconcile CLI history with the desktop for a thread from the current account."""
    tid = row["id"]
    try:
        turn = latest(call, tid, view)
    except CodexError:
        turn = {}
    status = status_of(row, turn)
    recent = row.get("recencyAt") or 0
    end = turn.get("completedAt") or turn.get("startedAt") or 0
    stale = recent > end + 1
    unresolved = not turn or status == "待确认"
    if not stale and not unresolved:
        return status, turn

    # A separate stdio server does not own the desktop's live turns. Even its
    # newest summary can describe a much older turn after a rollout replacement.
    if row["status"]["type"] not in ("active", "systemError"):
        status = desktop_status(tid, recent, end)
    if stale or not turn:
        # Never attribute a prior answer to the new request.
        turn = {"localPrompt": last_prompt(tid) if view == "summary" else ""}
    return status, turn


def session(row, status, turn_start=0):
    title = row.get("name") or row.get("preview") or "未命名会话"
    return Session(
        str(UUID(row["id"])),
        " ".join(title.split())[:120],
        Path(row["cwd"]).name,
        row.get("recencyAt") or row["updatedAt"],
        status,
        turn_start,
    )


def recent_activity(*, summaries=True, monitor=True):
    """Only visible cards need message bodies. Other checks use metadata."""

    with server() as call:
        rows, _ = sessions(call)
        tasks, snippets = [], {}
        for row in rows:
            status = "未查询"
            show = summaries and len(tasks) < 2
            start = 0
            if show or monitor:
                status, turn = current_turn(
                    call, row, "summary" if show else "notLoaded"
                )
                start = turn.get("startedAt") or 0
            if show:
                question, answer = messages(turn)
                prompt = turn.get("localPrompt") or question
                text = answer or (f"你问 · {prompt}" if prompt else "")
                if status != "已完成":
                    text = f"{status} · {text}" if text else status
                snippets[row["id"]] = " ".join((text or status)[:500].split())
            tasks.append(session(row, status, start))
        return tasks, snippets


def list_tasks(term="", cursor=None):
    with server() as call:
        rows, more = sessions(call, searchTerm=term or None, cursor=cursor)
        tasks = []
        for row in rows:
            status, _ = current_turn(call, row, "notLoaded")
            tasks.append(session(row, status))
        return tasks, more


def check_target(call, tid):
    rows, _ = sessions(call, includedThreadIds=[tid])
    if len(rows) != 1 or rows[0]["id"] != tid:
        raise CodexError("该会话已不可用，请刷新并重新选择。")
    return rows[0]


def messages(turn):
    question = answer = ""
    for item in turn.get("items", []):
        if item["type"] == "userMessage":
            question = "\n".join(
                part["text"] for part in item["content"] if part["type"] == "text"
            )
        elif item["type"] == "agentMessage":
            answer = item["text"]
    return question, answer


def preview(turn):
    if "localPrompt" in turn:
        prompt = turn["localPrompt"]
        return (
            f"最近提问　{prompt}\n\n" if prompt else ""
        ) + "本地记录尚未同步，请打开原会话查看最新内容。"
    question, answer = messages(turn)
    return (
        "\n\n".join(
            f"{who}　{body[:1400]}{'…' if len(body) > 1400 else ''}"
            for who, body in (("我", question), ("Codex", answer))
            if body.strip()
        )
        or "这一轮暂无文字记录。"
    )


def task_details(tid):
    with server() as call:
        row = check_target(call, tid)
        status, turn = current_turn(call, row, "summary")
        queue = call("thread/queue/list", threadId=tid, limit=50)
        count = str(len(queue["data"])) + ("+" if queue.get("nextCursor") else "")
        return status, count, preview(turn)


def enqueue(tid, body):
    if not body.strip():
        raise CodexError("请输入消息。")
    with server() as call:
        check_target(call, tid)
        message_id = str(uuid4())
        # No retries on lost acknowledgments. The first request may have succeeded.
        result = call(
            "thread/queue/add",
            threadId=tid,
            clientUserMessageId=message_id,
            input=[{"type": "text", "text": body, "text_elements": []}],
        )
        ack = result["queuedSubmission"]
        if not ack.get("id") or ack.get("clientUserMessageId") != message_id:
            raise CodexError("未收到匹配的消息回执。")
