"""Offline desktop sprite companion. Run python pet.py [sheet.png]."""

import argparse
from functools import lru_cache
from math import hypot
from pathlib import Path
import sys
from time import monotonic

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QWidget

from atlas import H, W, STATES, TIMINGS, direction, load
from demo import make_demo

LABELS = ("待机", "向右跑", "向左跑", "挥手", "跳跃", "失落", "等待", "读书", "思考")


@lru_cache(maxsize=32768)
def ink_color(argb):
    """Display palette for the warm, low-chroma locks of the bundled character."""
    r, g, b = (argb >> 16) & 255, (argb >> 8) & 255, argb & 255
    # Exclude blue fabric and tassels, warm skin, red cords and bright ornaments.
    if g >= 146 or b - r >= 9 or b - g >= 22 or r - g >= 34 or g - b >= 10:
        return argb
    amount = min(
        1.0,
        (146 - g) / 34,
        (9 + r - b) / 8,
        (22 + g - b) / 7,
        (34 - r + g) / 12,
        (10 + b - g) / 8,
    )
    # Keep near-black strands distinct and let the silver reflections rise
    # more steeply than the midtones. Match the ink portrait's charcoal sheen.
    light = (r + 2 * g + b) // 4
    shine = max(0, light - 56)
    tone = min(light, light * 0.29 + shine * 0.47 + shine**2 * 0.009)
    red = round(r + (tone - r) * amount)
    green = round(g + (tone - g) * amount)
    blue = round(b + (tone + 3 - b) * amount)
    return (argb & 0xFF000000) | red << 16 | green << 8 | blue


def ink_frame(pixmap, row, col):
    """Render a single Qt texture on first use. Never alter the source atlas."""
    frame = (
        pixmap.copy(col * W, row * H, W, H)
        .toImage()
        .convertToFormat(QImage.Format.Format_ARGB32)
    )
    pixels = frame.bits().cast("I")
    # Below the shoulders the hair trails to either side of the outfit.
    running = row in (1, 2)
    for y in range(144 if running else 163):
        if y < 100:
            ranges = ((26, 166),)
        elif running:
            ranges = ((26, 114),) if row == 1 else ((78, 166),)
        else:
            ranges = ((26, 85), (111, 166))
        for start, end in ranges:
            for i in range(y * W + start, y * W + end):
                color = pixels[i]
                if color < 0x10000000:
                    continue
                # Keep dark pupils and lashes surrounded by pale face tones.
                if 40 <= y < 110 and (pixels[i + 6 * W] & 0xFF0000) >= 0xAC0000:
                    if (pixels[i + 3 * W - 3] & 0xFF0000) >= 0x900000 or (
                        pixels[i + 3 * W + 3] & 0xFF0000
                    ) >= 0x900000:
                        continue
                pixels[i] = ink_color(color)
    return QPixmap.fromImage(frame)


class Pet(QWidget):
    def __init__(self, sheet, scale=1.25):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.settings = QSettings("MansuiPet", "Companion")
        self.dock = None
        self.setWindowTitle("Mansui Pet")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setToolTip("单击挥手 · 双击跳跃 · 拖动移动 · 滚轮缩放 · 右键菜单")
        self.ink_hair = self.settings.value("inkHair", True, type=bool)
        self.set_sheet(sheet)
        self.follow = True
        self.press_pos = None
        self.dragging = False
        self.last_cursor = QCursor.pos()
        self.last_motion = -10.0
        self.frame = (0, 0)
        self.set_scale(scale)
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 24, area.bottom() - self.height() - 12)
        self.keep_visible()
        self.play("idle")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(30)

    def set_sheet(self, sheet):
        self.pixmap = QPixmap.fromImage(ImageQt(sheet))
        self.bundled = sheet.info.get("mansui_gait") is True
        self.ink_frames = {}

    def set_ink_hair(self, enabled):
        self.ink_hair = enabled
        self.settings.setValue("inkHair", enabled)
        self.update()

    def play(self, state):
        if self.dragging and state not in ("left", "right"):
            return
        self.state = state
        self.index = 0
        self.deadline = monotonic() + TIMINGS[state][0] / 1000
        self.display(STATES.index(state), 0)

    def display(self, row, col):
        if self.frame != (row, col):
            self.frame = (row, col)
            self.update()

    def tick(self):
        now = monotonic()
        cursor = QCursor.pos()
        if self.last_cursor != cursor:
            self.last_cursor = cursor
            self.last_motion = now
        if now >= self.deadline:
            self.index += 1
            if self.index == len(TIMINGS[self.state]):
                if self.dragging:
                    self.index = 2 if self.bundled and self.state == "left" else 0
                else:
                    self.index = 0
                    self.state = "idle"
            # The last pose's extra hold is for one-shot menu previews only.
            timing = TIMINGS[self.state]
            duration = timing[0] if self.dragging else timing[self.index]
            self.deadline = now + duration / 1000
        if self.follow and self.state == "idle" and now - self.last_motion < 1.0:
            delta = self.mapFromGlobal(cursor) - QPoint(
                self.width() // 2, self.height() // 3
            )
            if hypot(delta.x(), delta.y()) > 10 * self.scale:
                sector = direction(delta.x(), delta.y())
                self.display(9 + sector // 8, sector % 8)
                return
        self.display(STATES.index(self.state), self.index)

    def paintEvent(self, event):
        row, col = self.frame
        source = self.pixmap
        if self.bundled and self.ink_hair:
            if self.frame not in self.ink_frames:
                self.ink_frames[self.frame] = ink_frame(source, row, col)
            source = self.ink_frames[self.frame]
            row = col = 0
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(
            0, 0, self.width(), self.height(), source, col * W, row * H, W, H
        )
        painter.end()

    def keep_visible(self):
        screen = QGuiApplication.screenAt(self.geometry().center()) or self.screen()
        rect = screen.availableGeometry()
        x = max(rect.left(), min(self.x(), rect.right() + 1 - self.width()))
        y = max(rect.top(), min(self.y(), rect.bottom() + 1 - self.height()))
        self.move(x, y)

    def set_scale(self, factor):
        # Keep the feet still while the head moves up or down.
        anchor = self.pos() + QPoint(self.width() // 2, self.height())
        self.scale = max(0.5, min(factor, 3.0))
        self.resize(round(W * self.scale), round(H * self.scale))
        self.move(anchor - QPoint(self.width() // 2, self.height()))
        self.keep_visible()

    def wheelEvent(self, event):
        steps = event.angleDelta().y() / 120
        if steps:
            self.set_scale(self.scale + steps * 0.1)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_pos = event.globalPosition().toPoint()
            self.origin = self.pos()

    def mouseMoveEvent(self, event):
        if self.press_pos is None:
            return
        delta = event.globalPosition().toPoint() - self.press_pos
        if (
            not self.dragging
            and delta.manhattanLength() < QApplication.startDragDistance()
        ):
            return
        # Track the pointer's furthest point in the current direction.
        # Window coordinates can lag, and vertical moves must not flip the pet.
        dx = delta.x()
        if not self.dragging:
            self.dragging = True
            self.drag_extreme = dx
            self.play("left" if dx < 0 else "right")
        else:
            sign = -1 if self.state == "left" else 1
            advance = (dx - self.drag_extreme) * sign
            if advance > 0:
                self.drag_extreme = dx
            elif advance <= -3:
                self.drag_extreme = dx
                self.play("right" if sign < 0 else "left")
        self.move(self.origin + delta)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.press_pos is not None:
            self.press_pos = None
            self.keep_visible()
            was_dragging = self.dragging
            self.dragging = False
            self.play("idle" if was_dragging else "wave")
            self.position_dock()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_pos = None
            self.dragging = False
            self.play("jump")

    def start_dock(self):
        if not self.settings.contains("showDock"):
            from codex_client import CodexError, executable

            try:
                executable()
            except CodexError:
                return
        if self.settings.value("showDock", True, type=bool):
            if self.dock is None:
                from codex_dock import TaskDock

                self.dock = TaskDock(
                    self, self.settings.value("folded", False, type=bool)
                )
            self.dock.present()
        elif self.dock:
            self.dock.hide()

    def position_dock(self):
        if self.dock and self.dock.isVisible():
            self.dock.layout_dock()

    def moveEvent(self, event):
        self.position_dock()

    def resizeEvent(self, event):
        self.position_dock()

    def show_tasks(self):
        if not hasattr(self, "tasks"):
            from codex_panel import TaskPanel

            self.tasks = TaskPanel(self)
        self.tasks.present()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        dock_toggle = menu.addAction("悬浮工具条与任务气泡")
        dock_toggle.setCheckable(True)
        dock_toggle.setChecked(bool(self.dock and self.dock.isVisible()))
        notify = menu.addAction("任务完成提醒")
        notify.setCheckable(True)
        notify.setChecked(self.settings.value("notifyCompletion", True, type=bool))
        notify.setEnabled(dock_toggle.isChecked())
        tasks = menu.addAction("Codex 任务与会话…")
        menu.addSeparator()
        actions = menu.addMenu("动作")
        for state, label in zip(STATES, LABELS):
            actions.addAction(label).triggered.connect(
                lambda checked, s=state: self.play(s)
            )
        sizes = menu.addMenu(f"大小 · {self.scale:.0%}")
        for factor in (0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3):
            sizes.addAction(f"{factor:.0%}").triggered.connect(
                lambda checked, f=factor: self.set_scale(f)
            )
        gaze = menu.addAction("视线跟随")
        gaze.setCheckable(True)
        gaze.setChecked(self.follow)
        ink = menu.addAction("乌黑发色")
        ink.setCheckable(True)
        ink.setChecked(self.bundled and self.ink_hair)
        ink.setEnabled(self.bundled)
        choose = menu.addAction("载入本地图集…")
        menu.addSeparator()
        close = menu.addAction("退出")
        selected = menu.exec(event.globalPos())
        if selected == dock_toggle:
            self.settings.setValue("showDock", dock_toggle.isChecked())
            self.start_dock()
        elif selected == notify:
            self.dock.set_notifications(notify.isChecked())
        elif selected == tasks:
            self.show_tasks()
        elif selected == gaze:
            self.follow = gaze.isChecked()
        elif selected == ink:
            self.set_ink_hair(ink.isChecked())
        elif selected == choose:
            path, _ = QFileDialog.getOpenFileName(
                self, "选择图集", "", "PNG / WebP (*.png *.webp)"
            )
            if path:
                try:
                    self.set_sheet(load_companion(path))
                    self.play("wave")
                    self.update()
                except (OSError, ValueError) as exc:
                    QMessageBox.warning(self, "无法读取图集", str(exc))
        elif selected == close:
            QApplication.quit()
        menu.deleteLater()


def load_companion(path=None):
    bundled = Path(__file__).resolve().parent / "mansui" / "spritesheet.png"
    if path is not None and Path(path).resolve() != bundled:
        return load(path)
    if path is None and not bundled.is_file():
        return make_demo()
    sheet = load(bundled)
    # The bundled left strip is ABCABCAB. After frame 7 resume on C,
    # leaving user-supplied eight-frame cycles untouched.
    sheet.info["mansui_gait"] = True
    return sheet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", nargs="?", type=Path)
    parser.add_argument("--scale", type=float, default=1.25, help="0.5 to 3.0")
    args = parser.parse_args()
    if not 0.5 <= args.scale <= 3:
        parser.error("--scale must be between 0.5 and 3")
    try:
        sheet = load_companion(args.sheet)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    app = QApplication([])
    pet = Pet(sheet, args.scale)
    pet.show()
    pet.start_dock()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
