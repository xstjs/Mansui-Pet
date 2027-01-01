"""Small, on-demand client for the local Codex app-server stdio protocol."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
from threading import Timer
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
        sortKey="updated_at",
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


def session(row, status):
    title = row.get("name") or row.get("preview") or "未命名会话"
    return Session(
        str(UUID(row["id"])),
        " ".join(title.split())[:120],
        Path(row["cwd"]).name,
        row["updatedAt"],
        status,
    )


def recent_activity():
    """Read only two turn summaries. Keep more titles for the recipient picker."""
    with server() as call:
        rows, _ = sessions(call)
        tasks, snippets = [], {}
        for row in rows:
            status = "待确认"
            if len(tasks) < 2:
                try:
                    turn = latest(call, row["id"], "summary")
                    status = status_of(row, turn)
                    question, answer = messages(turn)
                    text = answer or question or status
                    snippets[row["id"]] = " ".join(text[:500].split())
                except CodexError:
                    snippets[row["id"]] = "暂时无法读取进度"
            tasks.append(session(row, status))
        return tasks, snippets


def list_tasks(term="", cursor=None):
    with server() as call:
        rows, more = sessions(call, searchTerm=term or None, cursor=cursor)
        tasks = []
        for row in rows:
            try:
                status = status_of(row, latest(call, row["id"], "notLoaded"))
            except CodexError:
                status = "待确认"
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
        turn = latest(call, tid, "summary")
        queue = call("thread/queue/list", threadId=tid, limit=50)
        count = str(len(queue["data"])) + ("+" if queue.get("nextCursor") else "")
        return status_of(row, turn), count, preview(turn)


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
