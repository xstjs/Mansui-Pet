import os
from contextlib import nullcontext
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import codex_client as client
from pet import Pet, load_companion


class ClientTest(unittest.TestCase):
    def test_unfinished_is_not_reported_as_stopped(self):
        row = {"status": {"type": "notLoaded"}}
        turn = {"status": "interrupted", "completedAt": None}
        self.assertEqual(client.status_of(row, turn), "待确认")
        turn["completedAt"] = 100
        self.assertEqual(client.status_of(row, turn), "已中断")
        row["status"] = {"type": "active", "activeFlags": ["waitingOnApproval"]}
        self.assertEqual(client.status_of(row, turn), "待批准")

    def test_session_filters(self):
        tid = str(uuid4())
        main = dict(
            id=tid, name="例子", cwd="/demo", updatedAt=1, status={"type": "idle"}
        )
        child = dict(main, id=str(uuid4()), parentThreadId=tid)
        call = Mock(
            side_effect=[
                {"data": [main, child], "nextCursor": "next"},
                {"data": [{"status": "completed"}]},
            ]
        )
        with patch.object(client, "server", return_value=nullcontext(call)):
            rows, cursor = client.list_tasks("例子", "prev")
        self.assertEqual([r.id for r in rows], [tid])
        self.assertEqual(cursor, "next")
        args = call.call_args_list[0].kwargs
        self.assertTrue(args["currentAccountOnly"])
        self.assertFalse(args["archived"])
        self.assertEqual(args["searchTerm"], "例子")
        self.assertEqual(args["cursor"], "prev")

    def test_no_fallback_to_another_thread(self):
        call = Mock(return_value={"data": [{"id": str(uuid4())}]})
        with patch.object(client, "server", return_value=nullcontext(call)):
            with self.assertRaises(client.CodexError):
                client.enqueue(str(uuid4()), "hello")
        self.assertEqual(call.call_count, 1)
        self.assertEqual(call.call_args.args, ("thread/list",))

    def test_handle_ack_mismatch_without_retry(self):
        tid = str(uuid4())
        call = Mock(
            side_effect=[
                {"data": [{"id": tid}]},
                {"queuedSubmission": {"id": "123", "clientUserMessageId": "other"}},
            ]
        )
        with patch.object(client, "server", return_value=nullcontext(call)):
            with self.assertRaises(client.CodexError):
                client.enqueue(tid, "测试\n第二行")
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args.args, ("thread/queue/add",))
        self.assertEqual(call.call_args.kwargs["threadId"], tid)
        self.assertEqual(call.call_args.kwargs["input"][0]["text"], "测试\n第二行")


class PanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.sheet = load_companion()

    def setUp(self):
        self.a, self.b = [
            client.Session(str(uuid4()), "同名任务", project, 1, "待确认")
            for project in ("一", "二")
        ]
        self.listing = self.enterContext(
            patch.object(client, "list_tasks", return_value=([self.a, self.b], None))
        )
        self.enterContext(
            patch.object(
                client, "task_details", return_value=("待确认", "0", "<b>普通文本</b>")
            )
        )
        self.send = self.enterContext(patch.object(client, "enqueue"))
        self.pet = Pet(self.sheet)
        self.pet.show()
        self.pet.show_tasks()
        self.panel = self.pet.tasks
        self.wait()

    def wait(self):
        for _ in range(200):
            if self.panel.future is None:
                return
            QTest.qWait(10)
        self.fail("panel still loading")

    def select(self, index):
        self.panel.tree.setCurrentItem(self.panel.tree.topLevelItem(index))
        self.wait()

    def tearDown(self):
        self.panel.close()
        self.pet.close()
        self.pet.deleteLater()
        self.app.processEvents()

    def test_drafts_and_send(self):
        w = self.panel
        self.assertFalse(w.send.isEnabled())
        self.select(0)
        self.assertEqual(w.history.toPlainText(), "<b>普通文本</b>")
        w.editor.setPlainText("只发到一")
        self.select(1)
        self.assertEqual(w.editor.toPlainText(), "")
        w.editor.setPlainText("只发到二")
        self.listing.return_value = ([self.b, self.a], None)
        w.refresh()
        self.wait()
        self.assertEqual(w.selected.id, self.b.id)
        self.assertEqual(w.editor.toPlainText(), "只发到二")
        self.select(1)
        self.assertEqual(w.editor.toPlainText(), "只发到一")
        QTest.keyClick(w.editor, Qt.Key.Key_Return)
        self.send.assert_not_called()
        text = w.editor.toPlainText()
        w.send.click()
        w.send.click()
        self.wait()
        self.send.assert_called_once_with(self.a.id, text)
        self.assertEqual(w.editor.toPlainText(), "")
        self.assertFalse(w.send.isEnabled())

    def test_no_retry_on_unknown_result(self):
        self.select(0)
        self.send.side_effect = TimeoutError("private data")
        self.panel.editor.setPlainText("留住草稿")
        self.panel.send.click()
        self.wait()
        self.assertEqual(self.panel.editor.toPlainText(), "留住草稿")
        self.assertNotIn("private data", self.panel.notice.text())
        self.assertFalse(self.panel.send.isEnabled())
        self.assertEqual(self.send.call_count, 1)
