import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4, UUID

import codex_client as client


def turn_id(seconds):
    return str(UUID(int=((seconds * 1000) << 80) | (7 << 76) | (2 << 62)))


class ActivityTest(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"CODEX_HOME": str(home)}))
        self.tid = str(uuid4())
        self.row = {"id": self.tid, "status": {"type": "notLoaded"}, "recencyAt": 500}
        self.history = {
            "startedAt": 100,
            "completedAt": None,
            "status": "interrupted",
            "items": [{"type": "agentMessage", "text": "旧回复"}],
        }
        self.call = Mock(return_value={"data": [self.history]})
        (home / "sqlite").mkdir()
        self.activity = sqlite3.connect(home / "sqlite/codex.db")
        self.receipts = sqlite3.connect(home / "state_5.sqlite")
        self.prompts = sqlite3.connect(home / ".codex-global-state.sqlite")
        for db in (self.activity, self.receipts, self.prompts):
            self.addCleanup(db.close)
        self.activity.execute(
            "create table active_chat_turns(thread_id text, observed_at_ms integer)"
        )
        self.receipts.execute(
            "create table thread_read_receipts(thread_id text, last_published_turn text)"
        )
        self.prompts.execute("create table settings(key text, value text)")
        self.prompts.execute(
            "insert into settings values ('prompt-history',?)",
            (
                json.dumps(
                    {
                        self.tid: [{"markdown": "旧提问"}, {"markdown": "新的提问"}],
                        str(uuid4()): [{"markdown": "不应读取其他会话"}],
                    }
                ),
            ),
        )
        self.prompts.commit()

    def current(self, view="summary"):
        return client.current_turn(self.call, self.row, view)

    def publish(self, at):
        self.receipts.execute("delete from thread_read_receipts")
        self.receipts.execute(
            "insert into thread_read_receipts values (?,?)", (self.tid, turn_id(at))
        )
        self.receipts.commit()

    def test_live_to_published_after_followup(self):
        self.publish(200)
        self.activity.execute(
            "insert into active_chat_turns values (?,500000)", (self.tid,)
        )
        self.activity.commit()
        status, turn = self.current()
        self.assertEqual(status, "进行中")
        self.assertEqual(turn["localPrompt"], "新的提问")
        self.assertNotIn("旧回复", client.preview(turn))
        self.activity.execute("delete from active_chat_turns")
        self.activity.commit()
        self.assertNotEqual(self.current()[0], "已回复")
        self.publish(450)
        self.assertEqual(self.current()[0], "已回复")

    def test_previous_reply_and_other_active_thread_do_not_count(self):
        self.publish(200)
        self.activity.execute(
            "insert into active_chat_turns values (?,500000)", (str(uuid4()),)
        )
        self.activity.commit()
        self.assertEqual(self.current()[0], "未同步")
        self.publish(500)
        self.assertEqual(self.current()[0], "已回复")

    def test_fresh_terminal_turn_takes_precedence(self):
        self.history.update(status="completed", startedAt=500, completedAt=512)
        with patch.object(client, "desktop_value", side_effect=AssertionError):
            status, turn = self.current()
        self.assertEqual(status, "已完成")
        self.assertEqual(client.messages(turn)[1], "旧回复")

    def test_no_desktop_database_does_not_create_one(self):
        with (
            tempfile.TemporaryDirectory() as empty,
            patch.dict(os.environ, {"CODEX_HOME": empty}),
        ):
            self.assertEqual(self.current(), ("未同步", {"localPrompt": ""}))
            self.assertEqual(list(Path(empty).iterdir()), [])

    def test_no_prompt_for_metadata(self):
        with patch.object(client, "last_prompt", side_effect=AssertionError):
            self.assertEqual(self.current("notLoaded")[0], "未同步")


class CompletionTest(unittest.TestCase):
    def test_history_short_turns_and_errors(self):
        tracker = client.CompletionTracker()
        tracker.started = 100

        def check(stamp, status):
            task = client.Session("id", "标题", "项目", stamp, status)
            return tracker.observe([task])

        self.assertFalse(check(10, "已完成"))
        self.assertFalse(check(20, "已回复"))
        self.assertTrue(check(101, "已完成"))
        self.assertFalse(check(101, "已完成"))
        self.assertFalse(check(102, "进行中"))
        self.assertFalse(check(102, "失败"))
        self.assertFalse(check(103, "已中断"))
        self.assertFalse(check(104, "进行中"))
        self.assertFalse(tracker.observe([]))
        self.assertFalse(check(101, "已完成"))
        self.assertTrue(check(104, "已完成"))
        self.assertFalse(check(104, "已回复"))

    def test_followup_can_precede_its_recency_without_replaying(self):
        tracker = client.CompletionTracker()
        active = client.Session("id", "标题", "项目", 500, "进行中")
        done = client.Session("id", "标题", "项目", 500, "已完成", 450)
        self.assertFalse(tracker.observe([active]))
        self.assertEqual(tracker.observe([done]), [done])
        self.assertFalse(tracker.observe([active]))
        self.assertFalse(tracker.observe([done]))

    def test_folded_queries_no_message_bodies(self):
        from contextlib import nullcontext

        rows = [
            dict(id=str(uuid4()), name="样例", cwd="/demo", updatedAt=20)
            for _ in range(3)
        ]
        with (
            patch.object(client, "server", return_value=nullcontext(None)),
            patch.object(client, "sessions", return_value=(rows, None)),
            patch.object(
                client, "current_turn", return_value=("进行中", {"startedAt": 10})
            ) as read,
            patch.object(client, "messages", side_effect=AssertionError),
        ):
            tasks, snippets = client.recent_activity(summaries=False)
            self.assertFalse(snippets)
            self.assertEqual(len(tasks), 3)
            self.assertEqual(
                [call.args[2] for call in read.call_args_list], ["notLoaded"] * 3
            )
