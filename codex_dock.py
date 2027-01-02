"""Floating Codex controls attached to the pet's feet."""

from concurrent.futures import ThreadPoolExecutor
from html import escape

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QRegion,
    QShortcut,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QWidget,
)

import codex_client as client


def font(size, bold=False):
    f = QFont()
    f.setPixelSize(size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


def stroke(color, width=1.5):
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def surface(p, rect, radius, hover=False):
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(50, 51, 55, 247) if hover else QColor(34, 35, 38, 239))
    p.setPen(QPen(QColor(255, 255, 255, 40), 0.9))
    p.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    p.setBrush(Qt.BrushStyle.NoBrush)


class IconButton(QAbstractButton):
    def __init__(self, parent, index, tip, click):
        super().__init__(parent)
        self.index = index
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(click)
        self.setFixedSize(40, 40)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(20, 20)
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 27))
            p.drawEllipse(QPointF(), 16, 16)
            p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(stroke("#ffffff" if self.isEnabled() else "#94bafa"))
        if self.index == 0:
            line = QPainterPath(QPointF(-1.7, -6.8))
            line.lineTo(-4.3, -6.8)
            line.quadTo(-7, -6.8, -7, -4)
            line.lineTo(-7, 4)
            line.quadTo(-7, 7, -4, 7)
            line.lineTo(4, 7)
            line.quadTo(7, 7, 7, 4)
            line.lineTo(7, 2)
            line.moveTo(-2.7, 2.5)
            line.lineTo(-2.1, -0.4)
            line.lineTo(4.3, -6.8)
            line.cubicTo(6, -8.5, 8.4, -6.1, 6.8, -4.5)
            line.lineTo(0.3, 1.9)
            line.closeSubpath()
            p.drawPath(line)
        elif self.index == 1:
            for x, h in ((-5, 2), (-1.5, 5.5), (2, 3.8), (5.5, 1.5)):
                p.drawLine(QPointF(x, -h), QPointF(x, h))
        else:
            if self.parentWidget().mode == "folded":
                p.rotate(180)
            p.drawLine(-5, -2, 0, 3)
            p.drawLine(0, 3, 5, -2)


class Bubble(QAbstractButton):
    def __init__(self, dock):
        super().__init__(dock)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self.select)
        self.setFixedSize(330, 56)
        self.bind(None, "正在读取最近任务…")

    def bind(self, task, snippet):
        self.task = task
        self.snippet = snippet
        self.setAccessibleName(task.title if task else snippet)
        self.setToolTip(
            f"<qt>{escape(task.title)}<br>{escape(task.project)} · {task.status} · 点击回复</qt>"
            if task
            else "点击刷新"
        )
        self.update()

    def select(self):
        dock = self.parentWidget()
        if self.task:
            dock.compose(self.task)
        else:
            dock.refresh()

    def badge(self, p, status):
        p.save()
        p.translate(24, 20)
        good = status in ("已完成", "已回复")
        bad = status in ("失败", "已中断", "异常")
        color = (
            "#00c056"
            if good
            else "#ff8179"
            if bad
            else "#70baff"
            if status == "进行中"
            else "#edbe69"
        )
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QPointF(), 6.8, 6.8)
        p.setPen(stroke("#1d2227", 1.45))
        if good:
            p.drawLine(-2, 0, 0, 2)
            p.drawLine(0, 2, 3, -2)
        elif bad:
            p.drawLine(-2, -2, 2, 2)
            p.drawLine(2, -2, -2, 2)
        else:
            p.drawLine(0, -3, 0, 0)
            p.drawLine(0, 0, 2, 1)
        p.restore()

    def paintEvent(self, event):
        p = QPainter(self)
        surface(p, self.rect(), 28, self.underMouse())
        normal, bold = font(13), font(13, True)
        p.setFont(normal)
        p.setPen(QColor("#e7e7e8"))
        if not self.task:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.snippet)
            return
        self.badge(p, self.task.status)
        p.setFont(bold)
        width = self.width() - 36 - 17
        title = QFontMetrics(bold).elidedText(
            self.task.title, Qt.TextElideMode.ElideRight, width
        )
        p.setPen(QColor("#fafafa"))
        p.drawText(36, 25, title)
        start = 36 + QFontMetrics(bold).horizontalAdvance(title)
        p.setFont(normal)
        p.setPen(QColor("#b5b5b8"))
        metrics = QFontMetrics(normal)
        rest = self.snippet
        room = self.width() - start - 17
        if room > 45:
            prefix = "  ·  "
            # Keep the first and second lines contiguous, including CJK characters.
            n = 0
            while (
                n < len(rest)
                and metrics.horizontalAdvance(prefix + rest[: n + 1]) <= room
            ):
                n += 1
            if n < len(rest):
                p.drawText(start, 25, prefix + rest[:n])
                rest = rest[n:].lstrip()
        p.drawText(
            16,
            41,
            metrics.elidedText(rest, Qt.TextElideMode.ElideRight, self.width() - 32),
        )


class CompletionNotice(QPushButton):
    """Non-activating pet bubble, independent of the card/editor layout."""

    def __init__(self, dock):
        super().__init__(dock)
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        for attr in (
            Qt.WidgetAttribute.WA_TranslucentBackground,
            Qt.WidgetAttribute.WA_ShowWithoutActivating,
            Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow,
        ):
            self.setAttribute(attr)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(font(13, True))
        self.setStyleSheet("""
            QPushButton { color: #fff; background: #21493e; border: 1px solid #709e89;
                          border-radius: 19px; padding: 0 14px; }
            QPushButton:hover { background: #28614f; }
        """)
        self.expiry = QTimer(self, singleShot=True, interval=8000)
        self.expiry.timeout.connect(self.dismiss)
        self.clicked.connect(self.open_result)
        self.pet = dock.pet
        self.ids = set()

    def present(self, finished):
        self.ids.update(task.id for task in finished)
        if len(self.ids) == 1:
            task = finished[0]
            text = f"✓  任务{task.status}  ·  {task.title}"
        else:
            text = f"✓  {len(self.ids)} 个任务有了结果，点击查看"
        metrics = self.fontMetrics()
        label = metrics.elidedText(text, Qt.TextElideMode.ElideRight, 290)
        self.setText(label.replace("&", "&&"))
        self.setFixedSize(metrics.horizontalAdvance(label) + 36, 40)
        self.reposition()
        self.show()
        self.expiry.start()
        if self.pet.press_pos is None and self.pet.state == "idle":
            self.pet.play("jump")

    def reposition(self):
        area = self.pet.screen().availableGeometry().adjusted(6, 6, -6, -6)
        rect = self.pet.geometry()
        x = rect.center().x() - self.width() // 2
        y = rect.top() - self.height() - 4
        if y < area.top():
            x = (
                rect.right()
                if rect.center().x() < area.center().x()
                else rect.left() - self.width()
            )
            y = rect.top() + 8
        self.move(
            max(area.left(), min(x, area.right() + 1 - self.width())),
            max(area.top(), min(y, area.bottom() + 1 - self.height())),
        )

    def dismiss(self):
        self.expiry.stop()
        self.hide()
        self.ids.clear()
        self.setText("")

    def open_result(self):
        ids = tuple(self.ids)
        self.dismiss()
        if len(ids) != 1 or not QDesktopServices.openUrl(
            QUrl("codex://threads/" + ids[0])
        ):
            self.pet.show_tasks()


class TaskDock(QWidget):
    def __init__(self, pet, folded=False):
        super().__init__(
            pet,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setWindowTitle("满穗 · 最近任务")
        for attr in (
            Qt.WidgetAttribute.WA_TranslucentBackground,
            Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow,
            Qt.WidgetAttribute.WA_ShowWithoutActivating,
        ):
            self.setAttribute(attr)
        self.pet = pet
        self.mode = "folded" if folded else "cards"
        self.tasks = []
        self.loading = True
        self.write_when_ready = False
        self.target = None
        self.drafts = {}
        self.future = None
        self.sending = False
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.complete)
        self.auto = QTimer(self)
        self.auto.setInterval(15000)
        self.auto.timeout.connect(self.check_activity)
        self.background = None
        self.tracker = client.CompletionTracker()
        self.notice = CompletionNotice(self)
        self.notify = pet.settings.value("notifyCompletion", True, type=bool)
        self.icons = [
            IconButton(self, 0, "写消息", self.write),
            IconButton(self, 1, "刷新最近任务", self.refresh),
            IconButton(self, 2, "收起 / 展开最近任务", self.toggle),
        ]
        self.cards = [Bubble(self), Bubble(self)]
        self.cards[0].move(0, 52)
        self.cards[1].move(0, 116)
        self.editor_box = QWidget(self)
        self.editor_box.setGeometry(0, 52, 330, 120)
        self.editor_box.setStyleSheet("""
            QPushButton {color: #fafafa; background: transparent; border: none;
                text-align: left; font-size: 13px; font-weight: 600; border-radius: 10px;}
            QPushButton:hover {background: #414144;}
            QPushButton:disabled {color: #8b8b8e;}
            QPlainTextEdit {color: white; background: transparent; border: none;
                font-size: 13px; selection-background-color: #41608d;}
            QLabel {color: #bdbdc2; font-size: 11px;}
        """)
        self.picker = QPushButton(self.editor_box)
        self.picker.setGeometry(12, 6, 241, 26)
        self.picker.clicked.connect(self.pick)
        self.open_link = QPushButton("打开 ↗", self.editor_box)
        self.open_link.setGeometry(260, 6, 56, 26)
        self.open_link.clicked.connect(self.open_thread)
        self.editor = QPlainTextEdit(self.editor_box)
        self.editor.setGeometry(11, 32, 306, 51)
        self.editor.setPlaceholderText("写下消息，回车换行…")
        self.editor.textChanged.connect(self.can_send)
        self.note = QLabel(self.editor_box)
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setGeometry(15, 85, 225, 26)
        self.send = QPushButton("发送 ↑", self.editor_box)
        self.send.setGeometry(248, 84, 68, 28)
        self.send.setStyleSheet("""
          QPushButton {background: #fafafa; color: #1b1b1c; border-radius: 14px; text-align: center;}
          QPushButton:disabled {background: #424246; color: #aaa;}
        """)
        self.send.clicked.connect(self.submit)
        self.escape = QShortcut(QKeySequence("Esc"), self, activated=self.back)

    def present(self):
        self.layout_dock()
        self.show()
        self.check_activity()

    def set_notifications(self, enabled):
        self.notify = enabled
        self.pet.settings.setValue("notifyCompletion", enabled)
        self.tracker = client.CompletionTracker()
        self.notice.dismiss()
        self.layout_dock()
        if enabled:
            self.check_activity()

    def hideEvent(self, event):
        self.auto.stop()
        self.notice.dismiss()
        self.tracker = client.CompletionTracker()
        self.write_when_ready = False
        super().hideEvent(event)

    def layout_dock(self):
        pet = self.pet
        anchor = pet.geometry().center()
        screen = QGuiApplication.screenAt(anchor) or pet.screen()
        area = screen.availableGeometry().adjusted(6, 5, -6, -8)
        count = 2 if self.loading else max(1, min(2, len(self.tasks)))
        height = {"folded": 40, "cards": 44 + 64 * count, "edit": 172}[self.mode]
        width = 120 if self.mode == "folded" else 330
        left = max(area.left(), min(anchor.x() - width // 2, area.right() + 1 - width))
        bar = max(0, min(anchor.x() - left - 60, width - 120))
        y = pet.y() + pet.height() + 1
        if y + height > area.bottom() + 1 and not pet.dragging:
            new_y = max(area.top(), area.bottom() + 1 - height - pet.height() - 1)
            if new_y < pet.y():
                pet.move(pet.x(), new_y)
                y = new_y + pet.height() + 1
            if y + height > area.bottom() + 1:
                # An oversized pet can fill a small display. Keep controls reachable.
                y = area.bottom() + 1 - height
        self.setGeometry(left, y, width, height)
        for i, icon in enumerate(self.icons):
            icon.move(bar + i * 40, 0)
            icon.update()
        self.bar = QRectF(bar, 0, 120, 40)
        region = QRegion(self.bar.toRect())
        for i, card in enumerate(self.cards):
            visible = self.mode == "cards" and i < max(1, min(2, len(self.tasks)))
            card.setVisible(visible)
            if visible:
                region |= QRegion(card.geometry())
        self.editor_box.setVisible(self.mode == "edit")
        if self.mode == "edit":
            region |= QRegion(self.editor_box.geometry())
        self.setMask(region)
        if self.notice.isVisible():
            self.notice.reposition()
        if self.mode == "cards" or self.notify:
            if not self.auto.isActive():
                self.auto.start()
        else:
            self.auto.stop()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        surface(p, self.bar, 20)
        p.setPen(QPen(QColor(255, 255, 255, 27), 1))
        for dx in (40, 80):
            x = int(self.bar.left()) + dx
            p.drawLine(x, 10, x, 30)
        if self.mode == "edit":
            surface(p, self.editor_box.geometry(), 20)

    def toggle(self):
        if self.mode == "edit":
            self.back()
            return
        self.mode = "cards" if self.mode == "folded" else "folded"
        self.pet.settings.setValue("folded", self.mode == "folded")
        if self.mode == "folded":
            self.write_when_ready = False
        self.layout_dock()
        if self.mode == "cards":
            self.refresh()

    def back(self):
        if self.mode == "edit" and not self.sending:
            self.drafts[self.target.id] = self.editor.toPlainText()
            self.mode = "cards"
            self.layout_dock()
            self.refresh()

    def check_activity(self):
        if not self.isVisible() or self.future or self.background:
            return
        if self.mode == "cards":
            self.refresh()
        elif self.notify:
            # A background check must never open the dock or replace a draft.
            self.background = self.worker.submit(
                client.recent_activity, summaries=False
            )
            self.poll.start(65)

    def observe(self, tasks):
        active = any(t.status == "进行中" for t in tasks)
        self.auto.setInterval(6000 if active else 15000)
        if self.notify and self.isVisible():
            finished = self.tracker.observe(tasks)
            if finished:
                self.notice.present(finished)

    def refresh(self):
        if self.mode == "edit":
            self.back()
            return
        if self.mode == "folded":
            self.toggle()
            return
        if not self.future and self.isVisible():
            self.run(client.recent_activity, monitor=self.notify)

    def run(self, fn, *args, **kwargs):
        self.future = self.worker.submit(fn, *args, **kwargs)
        self.icons[1].setEnabled(False)
        self.poll.start(65)

    def complete(self):
        if self.background:
            if not self.background.done():
                return
            background, self.background = self.background, None
            if not background.exception() and self.notify and self.isVisible():
                self.observe(background.result()[0])
        if not self.future:
            self.poll.stop()
            return
        if not self.future.done():
            return
        self.poll.stop()
        future, self.future = self.future, None
        self.icons[1].setEnabled(True)
        if self.sending:
            self.sending = False
            self.picker.setEnabled(True)
            self.editor.setEnabled(True)
            if future.exception():
                self.note.setText("未确认入队，请先打开原会话检查")
                self.editor.setReadOnly(True)
            else:
                self.editor.clear()
                self.drafts.pop(self.target.id, None)
                self.note.setText("已入队，等待 Codex 处理")
                self.pet.play("wave")
            self.can_send()
            return
        self.loading = False
        self.can_send()
        if future.exception():
            self.tasks = []
            self.cards[0].bind(None, "暂时无法读取 Codex，点此重试")
        else:
            self.tasks, snippets = future.result()
            if not self.tasks:
                self.cards[0].bind(None, "暂无最近会话，点此刷新")
            self.observe(self.tasks)
            for card, task in zip(self.cards, self.tasks):
                card.bind(task, snippets[task.id])
        if self.isVisible() and self.mode == "cards":
            if self.write_when_ready and self.tasks:
                self.compose(self.tasks[0])
            else:
                self.layout_dock()
        self.write_when_ready = False

    def write(self):
        if self.mode == "edit":
            self.back()
        elif self.tasks:
            self.compose(self.tasks[0])
        else:
            self.write_when_ready = True
            self.refresh()

    def pick(self):
        menu = QMenu(self)
        choices = {}
        for task in self.tasks:
            name = f"{task.title[:29]}  ·  {task.project}  ·  {task.id[-6:]}"
            action = menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(task.id == self.target.id)
            choices[action] = task
        menu.addSeparator()
        all_tasks = menu.addAction("搜索全部会话…")
        action = menu.exec(self.picker.mapToGlobal(self.picker.rect().bottomLeft()))
        if action in choices:
            self.compose(choices[action])
        elif action == all_tasks:
            self.pet.show_tasks()
        menu.deleteLater()

    def compose(self, task):
        if self.sending:
            return
        if self.mode == "edit":
            self.drafts[self.target.id] = self.editor.toPlainText()
        self.mode, self.target = "edit", task
        self.pet.settings.setValue("folded", False)
        self.editor.setReadOnly(False)
        self.picker.setToolTip(f"<qt>{escape(task.title)}<br>{task.id}</qt>")
        self.editor.setPlainText(self.drafts.get(task.id, ""))
        self.picker.setText(
            "  "
            + self.picker.fontMetrics().elidedText(
                task.title.replace("&", "&&"), Qt.TextElideMode.ElideRight, 202
            )
            + "  ⌄"
        )
        self.note.setText(f"{task.project[:10]} · {task.id[-6:]} · 发送到队列")
        self.can_send()
        self.layout_dock()
        self.raise_()
        self.activateWindow()
        self.editor.setFocus()

    def open_thread(self):
        if not QDesktopServices.openUrl(QUrl("codex://threads/" + self.target.id)):
            self.note.setText("请在 Codex 中打开原会话")

    def can_send(self):
        self.send.setEnabled(
            not self.future
            and not self.sending
            and not self.editor.isReadOnly()
            and bool(self.editor.toPlainText().strip())
        )

    def submit(self):
        if self.future or not self.send.isEnabled() or self.mode != "edit":
            return
        self.sending = True
        self.picker.setEnabled(False)
        self.editor.setEnabled(False)
        self.can_send()
        self.note.setText("正在发送…")
        self.run(client.enqueue, self.target.id, self.editor.toPlainText())
