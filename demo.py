"""A small original snow bunny, drawn locally without asset downloads."""

from math import cos, pi, sin
from PIL import Image, ImageDraw

from atlas import H, W, SIZE, TIMINGS, cell

INK = "#3d3442"
WHITE = "#fffdf8"
PINK = "#f69b94"
RED = "#d6534a"


def draw_frame(action, index, count):
    scale = 3
    image = Image.new("RGBA", (W * scale, H * scale))
    pen = ImageDraw.Draw(image)
    phase = index * 2 * pi / count
    walk = action in ("left", "right")
    stride = round(sin(phase) * 9) if walk else 0
    rise = (0, 12, 29, 12, 0)[index] if action == "jump" else 0
    bob = round(3 * cos(phase))
    x, y = 96, 113 - rise - (abs(stride) // 2 if walk else 0)

    def point(a, b):
        return round((x + a) * scale), round((y + b) * scale)

    def oval(a, b, rx, ry, color=WHITE, outline=INK):
        pen.ellipse(
            (*point(a - rx, b - ry), *point(a + rx, b + ry)),
            color,
            outline,
            width=3 * scale,
        )

    def line(points, color=INK, width=3):
        pen.line([point(*p) for p in points], color, width * scale, joint="curve")

    def patch(points, color):
        pen.polygon([point(*p) for p in points], color)
        line([*points, points[0]])

    for side in (-1, 1):
        oval(side * 17 + stride * side, 66 - max(0, stride * side), 14, 8)
    oval(0, 40, 39, 31)
    patch([(21, 17), (48, 24), (60, 46 + bob), (39, 44 + bob)], RED)
    oval(0, 24, 43, 14, RED)
    y += bob
    for side in (-1, 1):
        ear = side * (25 + (bob if walk else 0))
        oval(ear, -48, 15, 29)
        oval(ear, -51, 7, 18, "#ffcab9", None)
    oval(0, -9, 57, 40)
    # A golden lozenge between the ears.
    patch([(-8, -46), (0, -54), (8, -46), (0, -38)], "#ffc356")
    dx = 11 if action == "right" else -11 if action == "left" else 0
    dy = 0
    if action == "gaze":
        dx, dy = round(12 * sin(phase)), -round(10 * cos(phase))
    elif action in ("sad", "read"):
        dy = 5 - bob
    elif action in ("review", "wait"):
        dx = round(8 * sin(phase))
        dy = 3 if action == "review" else -4
    x += dx
    y += dy
    for side in (-1, 1):
        oval(side * 29, 1, 8, 4, PINK, None)
        eye = side * 18
        if (action == "idle" and index == 2) or action == "sad":
            line([(eye - 5, -8), (eye, -6), (eye + 5, -8)])
        else:
            oval(eye, -9, 5, 7, INK, None)
            oval(eye - 1, -12, 1.8, 1.8, WHITE, None)
    if action == "sad":
        line([(-5, 6), (0, 3), (5, 6)])
    else:
        line([(-7, 2), (-4, 5), (0, 2), (4, 5), (7, 2)], width=2)
    x -= dx
    y -= dy + bob
    if action == "read":
        patch([(-30, 27), (0, 34), (30, 27), (30, 53), (0, 60), (-30, 53)], "#63958e")
        line([(0, 34), (0, 60)])
        line([(6, 38), (22, 34)], WHITE, 2)
    for side in (-1, 1):
        ax, ay = side * 32, 40 + side * stride
        if action == "wave" and side == 1:
            ax, ay = (36, 53, 56, 43)[index], (35, 5, 12, 27)[index]
        elif action == "jump":
            ax, ay = side * (32 + rise * 0.63), 39 - rise
        elif action == "review" and side == -1:
            ax, ay = -6, 21 + bob
        elif action == "wait":
            ax, ay = side * 13, 28 + bob
        oval(ax, ay, 10, 11)
    return image.resize((W, H), Image.Resampling.LANCZOS)


def make_demo():
    sheet = Image.new("RGBA", SIZE)
    for row, (action, delays) in enumerate(TIMINGS.items()):
        for n in range(len(delays)):
            sheet.paste(draw_frame(action, n, len(delays)), (W * n, H * row))
    sheet.paste(cell(sheet, 0, 0), (W * 6, 0))
    for n in range(16):
        sheet.paste(draw_frame("gaze", n, 16), (W * (n % 8), H * (9 + n // 8)))
    return sheet
