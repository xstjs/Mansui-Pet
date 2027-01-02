from dataclasses import replace
import os
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import codex_client as client
from pet import Pet, load_companion


class DockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.sheet = load_companion()

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.pet = Pet(self.sheet)
        self.pet.settings = QSettings(folder + "/test.ini", QSettings.Format.IniFormat)
        self.pet.settings.setValue("showDock", True)
        self.first, self.second = [
            client.Session(str(uuid4()), "同名任务", project, 100, "已完成")
            for project in ("设计", "测试")
        ]
        self.listing = self.enterContext(
            patch.object(
                client,
                "recent_activity",
                return_value=(
                    [self.first, self.second],
                    {self.first.id: "预览一", self.second.id: "预览二"},
                ),
            )
        )
        self.send = self.enterContext(patch.object(client, "enqueue"))
        self.pet.show()
        self.pet.start_dock()
        self.dock = self.pet.dock
        self.wait()

    def wait(self):
        for _ in range(200):
            QTest.qWait(10)
            if self.dock.future is None and self.dock.background is None:
                return
        self.fail("Dock did not finish")

    def tearDown(self):
        self.dock.close()
        self.pet.close()
        self.pet.deleteLater()
        self.app.processEvents()

    def test_attach_resize_and_fold(self):
        d = self.dock
        self.assertTrue(d.cards[1].isVisible())
        self.assertEqual(d.cards[1].snippet, "预览二")
        self.assertTrue(d.auto.isActive())
        area = self.pet.screen().availableGeometry()
        for x in (0, 450, area.right() - self.pet.width()):
            self.pet.move(x, area.bottom() - self.pet.height())
            self.app.processEvents()
            self.assertTrue(area.contains(d.geometry()))
            self.assertEqual(self.pet.geometry().bottom() + 2, d.y())
        self.pet.set_scale(1.5)
        self.app.processEvents()
        self.assertTrue(area.contains(d.geometry()))
        d.icons[2].click()
        self.assertEqual(d.height(), 40)
        self.assertTrue(d.auto.isActive())
        self.assertFalse(d.cards[0].isVisible())
        self.assertTrue(self.pet.settings.value("folded", type=bool))
        d.icons[2].click()
        self.wait()
        self.assertTrue(d.cards[0].isVisible())
        self.assertEqual(self.listing.call_count, 2)
        self.pet.settings.setValue("showDock", False)
        self.pet.start_dock()
        self.assertFalse(d.isVisible())
        self.assertFalse(d.auto.isActive())

    def test_inline_reply_stays_on_selected_thread(self):
        d = self.dock
        QTest.mouseClick(d.cards[1], Qt.MouseButton.LeftButton)
        self.assertEqual(d.target, self.second)
        self.assertTrue(d.auto.isActive())
        self.assertTrue(d.editor_box.isVisible())
        d.editor.setPlainText("给第二个会话")
        d.compose(self.first)
        self.assertEqual(d.editor.toPlainText(), "")
        d.compose(self.second)
        self.assertEqual(d.editor.toPlainText(), "给第二个会话")
        self.send.assert_not_called()
        d.send.click()
        d.send.click()
        self.wait()
        self.send.assert_called_once_with(self.second.id, "给第二个会话")
        self.assertEqual(d.editor.toPlainText(), "")
        self.assertIn("已入队", d.note.text())
        d.icons[2].click()
        self.wait()
        self.assertEqual(d.mode, "cards")

    def test_send_failure_preserves_text(self):
        d = self.dock
        self.send.side_effect = TimeoutError("do not display")
        d.icons[0].click()
        d.editor.setPlainText("草稿")
        d.send.click()
        self.wait()
        self.assertEqual(d.editor.toPlainText(), "草稿")
        self.assertFalse(d.send.isEnabled())
        self.assertNotIn("do not display", d.note.text())
        self.send.assert_called_once_with(self.first.id, "草稿")

    def test_no_results_recovery(self):
        d = self.dock
        data = self.listing.return_value
        self.listing.return_value = ([], {})
        d.icons[1].click()
        self.wait()
        self.assertIsNone(d.cards[0].task)
        self.assertFalse(d.cards[1].isVisible())
        self.listing.return_value = data
        d.icons[0].click()
        self.wait()
        self.assertEqual(d.mode, "edit")
        self.assertEqual(d.target, self.first)

    def check_status(self, status):
        tasks = [replace(self.first, status=status, updated=101), self.second]
        self.listing.return_value = (tasks, {t.id: t.status for t in tasks})
        self.dock.check_activity()
        self.wait()

    def test_folded_completion_opens_exact_thread_once(self):
        d = self.dock
        self.assertFalse(d.notice.isVisible())
        d.toggle()
        self.check_status("进行中")
        self.assertEqual(d.auto.interval(), 6000)
        self.assertFalse(d.notice.isVisible())
        self.check_status("未同步")
        self.check_status("已回复")
        self.listing.assert_called_with(summaries=False)
        self.assertEqual(d.mode, "folded")
        self.assertTrue(d.notice.isVisible())
        self.assertTrue(d.notice.expiry.isActive())
        self.assertEqual(self.pet.state, "jump")
        self.assertIn("已回复", d.notice.text())
        for pos in ((0, 0), (300, 220), (560, 0)):
            self.pet.move(*pos)
            self.app.processEvents()
            self.assertTrue(
                self.pet.screen().availableGeometry().contains(d.notice.geometry())
            )
        with patch("codex_dock.QDesktopServices.openUrl", return_value=True) as link:
            d.notice.click()
            self.assertEqual(
                link.call_args.args[0].toString(), "codex://threads/" + self.first.id
            )
        self.check_status("已完成")
        self.assertFalse(d.notice.isVisible())
        self.assertFalse(d.notice.expiry.isActive())

    def test_background_does_not_disrupt_editor_or_drag(self):
        d = self.dock
        d.compose(self.second)
        d.editor.setPlainText("保留草稿")
        self.check_status("进行中")
        QTest.mousePress(self.pet, Qt.MouseButton.LeftButton)
        self.pet.play("left")
        self.pet.dragging = True
        self.check_status("已完成")
        self.assertEqual(self.pet.state, "left")
        self.assertEqual(d.mode, "edit")
        self.assertEqual(d.target, self.second)
        self.assertEqual(d.editor.toPlainText(), "保留草稿")
        self.assertTrue(d.notice.isVisible())
        d.notice.expiry.start(10)
        QTest.qWait(60)
        self.assertFalse(d.notice.isVisible())
        self.send.assert_not_called()
        QTest.mouseRelease(self.pet, Qt.MouseButton.LeftButton)

    def test_disable_suspends_folded_polling(self):
        d = self.dock
        d.toggle()
        d.set_notifications(False)
        self.assertFalse(d.auto.isActive())
        self.assertFalse(self.pet.settings.value("notifyCompletion", type=bool))
        d.check_activity()
        self.assertEqual(self.listing.call_count, 1)
        d.toggle()
        self.wait()
        self.listing.assert_called_with(monitor=False)
        self.check_status("进行中")
        self.check_status("已完成")
        self.assertFalse(d.notice.isVisible())

    def test_simultaneous_completions_merge(self):
        d = self.dock
        d.observe([replace(t, status="进行中", updated=102) for t in d.tasks])
        d.observe([replace(t, updated=102) for t in reversed(d.tasks)])
        self.assertEqual(d.notice.ids, {self.first.id, self.second.id})
        self.assertIn("2 个任务", d.notice.text())
        with patch.object(self.pet, "show_tasks") as opened:
            d.notice.click()
            opened.assert_called_once()
        self.assertFalse(d.notice.isVisible())
