"""Non-modal task browser. Only an explicit send click submits a message."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html import escape

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

import codex_client as codex


def button(title, slot):
    widget = QPushButton(title)
    widget.setAutoDefault(False)
    widget.clicked.connect(slot)
    return widget


def label(text):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    return widget


class TaskPanel(QDialog):
    def __init__(self, pet):
        super().__init__(pet, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle("满穗 · Codex 任务与会话")
        self.resize(550, 625)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.job_finished)
        self.future = self.selected = self.cursor = None
        self.term = ""
        self.drafts = {}
        self.ready = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("按会话标题搜索，回车查询")
        self.search.setClearButtonEnabled(True)
        self.search.returnPressed.connect(self.refresh)
        self.search.textChanged.connect(self.controls)
        self.refresh_button = button("查询 / 刷新", self.refresh)
        self.more = button("更多", self.load_more)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.refresh_button)
        bar.addWidget(self.more)
        layout.addLayout(bar)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["最近会话", "项目", "状态", "更新"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setMinimumHeight(115)
        self.tree.setStyleSheet("QTreeView::item { height: 27px; }")
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i, width in enumerate((92, 76, 112), 1):
            self.tree.setColumnWidth(i, width)
        self.tree.currentItemChanged.connect(self.choose)
        layout.addWidget(self.tree, 3)
        heading = QHBoxLayout()
        self.target = label("请选择要查看的会话")
        self.jump = button("打开原会话 ↗", self.open_thread)
        heading.addWidget(self.target, 1)
        heading.addWidget(self.jump)
        layout.addLayout(heading)
        self.history = QPlainTextEdit()
        self.history.setReadOnly(True)
        self.history.setPlaceholderText("选择会话后，这里会显示最新一轮的文字摘要。")
        layout.addWidget(self.history, 2)
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("给选中的会话留言，回车换行…")
        self.editor.setFixedHeight(80)
        self.editor.setTabChangesFocus(True)
        self.editor.textChanged.connect(self.controls)
        layout.addWidget(self.editor)
        bottom = QHBoxLayout()
        self.notice = label("")
        self.send = button("发送到队列", self.submit)
        bottom.addWidget(self.notice, 1)
        bottom.addWidget(self.send)
        layout.addLayout(bottom)
        hint = label(
            "本机记录可能滞后。「待确认」表示无法确认任务是否结束。\n消息入队后，如未开始处理，请打开原会话继续。"
        )
        hint.setStyleSheet("font-size: 12px;")
        layout.addWidget(hint)
        self.controls()

    def present(self):
        if not self.isVisible():
            pet = self.parentWidget()
            area = pet.screen().availableGeometry().adjusted(10, 35, -10, -10)
            self.resize(
                min(self.width(), area.width()), min(self.height(), area.height())
            )
            x = pet.x() - self.width() - 8
            if x < area.left():
                x = pet.geometry().right() + 8
            y = pet.geometry().bottom() - self.height()
            self.move(
                max(area.left(), min(x, area.right() - self.width())),
                max(area.top(), min(y, area.bottom() - self.height())),
            )
            self.show()
            if self.future is None:
                self.refresh()
        self.raise_()
        self.activateWindow()

    def controls(self):
        free = self.future is None
        for widget in (self.search, self.refresh_button, self.tree):
            widget.setEnabled(free)
        self.more.setEnabled(
            free and bool(self.cursor) and self.search.text().strip() == self.term
        )
        self.jump.setEnabled(self.selected is not None)
        self.editor.setEnabled(free and self.ready)
        self.send.setEnabled(
            free and self.ready and bool(self.editor.toPlainText().strip())
        )

    def run(self, job, callback, *args):
        if self.future is not None:
            return
        self.sending = job is codex.enqueue
        self.notice.setText("正在发送…" if self.sending else "正在读取本机记录…")
        self.callback = callback
        self.future = self.worker.submit(job, *args)
        self.controls()
        self.poll.start(60)

    def job_finished(self):
        if not self.future.done():
            return
        self.poll.stop()
        result, self.future = self.future, None
        try:
            value = result.result()
        except Exception as exc:
            message = (
                str(exc)
                if isinstance(exc, codex.CodexError)
                else "无法读取 Codex，请更新客户端后重试。"
            )
            if self.sending:
                self.ready = False
                message = "未确认发送结果。请先打开原会话检查，再刷新以免重复发送。"
            self.notice.setText(message)
        else:
            self.callback(value)
        self.controls()

    def refresh(self):
        if self.future is not None:
            return
        self.term = self.search.text().strip()
        self.cursor = None
        self.ready = False
        self.run(codex.list_tasks, self.populate, self.term)

    def load_more(self):
        self.run(codex.list_tasks, self.populate, self.term, self.cursor)

    def populate(self, result):
        tasks, cursor = result
        reset = self.cursor is None
        previous = self.selected
        if reset:
            self.tree.clear()
        self.cursor = cursor
        existing = {
            self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole).id
            for i in range(self.tree.topLevelItemCount())
        }
        restore = None
        for task in tasks:
            if task.id in existing:
                continue
            updated = datetime.fromtimestamp(task.updated)
            stamp = updated.strftime(
                "%H:%M" if updated.date() == datetime.now().date() else "%m/%d %H:%M"
            )
            item = QTreeWidgetItem([task.title, task.project, task.status, stamp])
            item.setToolTip(0, f"<qt>{escape(task.title)}<br>{task.id}</qt>")
            item.setToolTip(1, f"<qt>{escape(task.project)}</qt>")
            item.setToolTip(3, updated.strftime("%Y-%m-%d %H:%M:%S"))
            item.setData(0, Qt.ItemDataRole.UserRole, task)
            self.tree.addTopLevelItem(item)
            if previous and previous.id == task.id:
                restore = item
        count = self.tree.topLevelItemCount()
        self.notice.setText(
            f"已列出 {count} 个会话"
            if count
            else "未找到会话，请调整搜索词或检查登录状态。"
        )
        if restore:
            self.tree.setCurrentItem(restore)

    def choose(self, item, previous):
        if self.selected:
            self.drafts[self.selected.id] = self.editor.toPlainText()
        self.selected = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        self.ready = False
        self.history.clear()
        self.editor.clear()
        if not self.selected:
            self.target.setText("请选择要查看的会话")
            self.controls()
            return
        task = self.selected
        title = task.title[:48] + ("…" if len(task.title) > 48 else "")
        self.target.setText(f"{title}  ·  {task.id[-8:]}")
        self.editor.setPlainText(self.drafts.get(task.id, ""))
        self.run(codex.task_details, self.details, task.id)

    def details(self, result):
        status, count, text = result
        self.tree.currentItem().setText(2, status)
        self.history.setPlainText(text)
        self.notice.setText(f"{status}  ·  队列中有 {count} 条消息")
        self.ready = True

    def open_thread(self):
        if self.selected and not QDesktopServices.openUrl(
            QUrl("codex://threads/" + self.selected.id)
        ):
            self.notice.setText("无法打开链接，请在桌面客户端中查找该会话。")

    def submit(self):
        if self.send.isEnabled():
            self.run(
                codex.enqueue, self.sent, self.selected.id, self.editor.toPlainText()
            )

    def sent(self, _):
        self.drafts.pop(self.selected.id, None)
        self.editor.clear()
        self.notice.setText("已收到入队回执，等待 Codex 处理。")
        self.parentWidget().play("wave")
