"""같은 축척 평면 그림 (12-13 운영자 요청): '10억이면 8.1평 vs 39.4평'을 숫자 대신 크기로 보여 준다.

면적과 축척만 자료에서 오고, 방 배치는 크기에 맞춘 예시다(화면과 설명란에 그렇게 적는다).
침대는 어느 평면에서나 실제 크기(1.5m×2m)로 똑같이 그려 크기 차이의 기준이 되게 한다.
"""
import math

from PIL import Image, ImageDraw

from .analyze import PYEONG
from .render import font

ASPECT = 1.3            # 모든 평면의 가로:세로. 같은 모양이어야 크기만 비교된다
WALL, LINE, FLOOR, WET, HALL = "#f8fafc", "#94a3b8", (51, 65, 85), (30, 73, 104), (63, 63, 80)
BED = (1.5, 2.0)
# (이름, x0, y0, x1, y1 비율, 문: 벽 방향+위치 비율)
LAYOUTS = [
    (36, [("욕실", 0, 0, .34, .42, "b.7"), ("현관", .34, 0, .56, .42, "b.5"), ("주방", .56, 0, 1, .42, ""),
          ("방", 0, .42, 1, 1, "")]),
    (56, [("욕실", 0, 0, .28, .38, "r.7"), ("현관", .28, 0, .45, .38, "b.5"), ("주방", .45, 0, 1, .38, ""),
          ("방", 0, .38, .36, 1, "r.2"), ("거실", .36, .38, .64, 1, ""), ("방", .64, .38, 1, 1, "l.2")]),
    (100, [("방", 0, 0, .3, .42, "r.8"), ("욕실", 0, .42, .3, .6, "r.5"), ("방", 0, .6, .3, 1, "r.25"),
           ("현관", .3, 0, .45, .3, "b.5"), ("주방", .45, 0, 1, .3, ""), ("거실", .3, .3, .72, 1, ""),
           ("욕실", .72, .3, 1, .52, "l.5"), ("방", .72, .52, 1, 1, "l.25")]),
    (1e9, [("방", 0, 0, .28, .38, "r.8"), ("욕실", 0, .38, .28, .58, "r.5"), ("방", 0, .58, .28, 1, "r.25"),
           ("현관", .28, 0, .42, .3, "b.5"), ("주방", .42, 0, .7, .3, ""), ("거실", .28, .3, .7, 1, ""),
           ("방", .7, 0, 1, .36, "l.85"), ("욕실", .7, .36, 1, .55, "l.5"), ("방", .7, .55, 1, 1, "l.25")]),
]


def size_m(pyeong: float) -> tuple[float, float]:
    """전용 평수 → 평면의 가로·세로(m). 가로×세로 = 실제 면적."""
    h = math.sqrt(pyeong * PYEONG / ASPECT)
    return h * ASPECT, h


def size_px(pyeong: float, k: float) -> tuple[int, int]:
    w, h = size_m(pyeong)
    return round(w * k), round(h * k)


def scale_for(pyeong: float, box_w: float, box_h: float) -> float:
    """가장 큰 평면이 상자에 꼭 맞는 축척(px/m). 한 영상 안에서는 이 값 하나만 쓴다."""
    w, h = size_m(pyeong)
    return min(box_w / w, box_h / h)


def draw_plan(pyeong: float, k: float, labels: bool = True) -> Image.Image:
    """평면 한 장. 2배로 그린 뒤 줄인다."""
    s, (w, h) = 2, size_px(pyeong, k)
    u = k * s                                   # 1m 의 픽셀
    im = Image.new("RGBA", (w * s, h * s), FLOOR + (255,))
    d = ImageDraw.Draw(im)
    rooms = next(r for limit, r in LAYOUTS if pyeong * PYEONG < limit)
    wall = max(4, int(0.12 * u))
    X, Y = w * s - 1, h * s - 1
    for name, x0, y0, x1, y1, _ in rooms:
        fill = WET if name == "욕실" else HALL if name in ("현관", "주방") else FLOOR
        d.rectangle((x0 * X, y0 * Y, x1 * X, y1 * Y), fill=fill + (255,))
    for name, x0, y0, x1, y1, _ in rooms:
        if name in ("방", "욕실", "현관"):
            d.rectangle((x0 * X, y0 * Y, x1 * X, y1 * Y), outline=WALL, width=wall // 2 + 1)
    for name, x0, y0, x1, y1, door in rooms:
        a, b, c, e = x0 * X, y0 * Y, x1 * X, y1 * Y
        if door:                                # 문: 벽을 끊고 여닫는 호를 그린다
            side, at, dw = door[0], float(door[1:]), 0.75 * u
            bg = (WET if name == "욕실" else HALL if name == "현관" else FLOOR) + (255,)
            if side == "b":
                cx = min(a + (c - a) * at, c - dw / 2 - wall)
                d.rectangle((cx - dw / 2, e - wall, cx + dw / 2, e + wall), fill=bg)
                if name != "현관":
                    d.arc((cx - dw * 1.5, e - dw, cx + dw / 2, e + dw), 270, 360, fill=LINE, width=3)
            else:
                cy = min(max(b + (e - b) * at, b + dw / 2 + wall), e - dw / 2 - wall)
                x = c if side == "r" else a
                d.rectangle((x - wall, cy - dw / 2, x + wall, cy + dw / 2), fill=bg)
                box = (x - dw, cy - dw / 2, x + dw, cy + dw * 1.5)
                d.arc(box, *((180, 270) if side == "r" else (270, 360)), fill=LINE, width=3)
        if name == "방":
            _bed(d, a, b, c, e, u, wall)
        elif name == "거실":
            sw, sd = min(2.0 * u, (c - a) * .7), 0.8 * u
            mx = (a + c) / 2
            d.rounded_rectangle((mx - sw / 2, e - sd - .5 * u, mx + sw / 2, e - .5 * u), radius=int(.12 * u),
                                fill="#64748b", outline=LINE, width=2)
        elif name == "주방":
            d.rectangle((a + wall, b + wall, c - wall, b + wall + .55 * u), fill="#78716c", outline=LINE, width=2)
    d.rectangle((0, 0, X, Y), outline=WALL, width=wall)
    for name, x0, y0, x1, y1, _ in rooms:       # 남쪽 창문
        if name in ("방", "거실") and y1 >= .99:
            a, c = x0 * X, x1 * X
            d.rectangle((a + (c - a) * .25, Y - wall + 2, c - (c - a) * .25, Y - 1), fill="#38bdf8")
    if labels:
        f = font(28 * s)
        for name, x0, y0, x1, y1, _ in rooms:
            tw = d.textlength(name, font=f)
            if tw + 8 * s > (x1 - x0) * X or 40 * s > (y1 - y0) * Y:
                continue
            a, b, c, e = x0 * X, y0 * Y, x1 * X, y1 * Y
            if name == "방":                    # 침대와 겹치지 않게 방 위쪽 (원룸은 오른쪽)
                wide = (c - a) > 1.5 * (e - b)
                cx, cy = ((c + a + BED[0] * u) / 2, (b + e) / 2) if wide else ((a + c) / 2, b + 30 * s)
            elif name == "거실":
                cx, cy = (a + c) / 2, b + (e - b) * .14
            elif name == "주방":
                cx, cy = (a + c) / 2, min(e - 20 * s, (b + .55 * u + e) / 2 + 4 * s)
            else:
                cx, cy = (a + c) / 2, (b + e) / 2
            d.text((cx, cy), name, font=f, fill="#e2e8f0", anchor="mm")
    return im.resize((w, h), Image.LANCZOS)


def _bed(d, a, b, c, e, u, wall):
    bw, bh = BED[0] * u, BED[1] * u
    x, y = a + wall + .12 * u, e - wall - .12 * u - bh
    if c - a <= 1.5 * (e - b):                  # 일반 방: 가운데
        x = (a + c - bw) / 2
    d.rounded_rectangle((x, y, x + bw, y + bh), radius=int(.1 * u), fill="#fde68a", outline="#f59e0b", width=3)
    for i in (0, 1):
        px = x + bw * (.08 + .46 * i)
        d.rounded_rectangle((px, y + .1 * u, px + bw * .38, y + .5 * u), radius=int(.07 * u), fill="#fffbeb")


def dashed(d: ImageDraw.ImageDraw, box, fill, width=5, dash=22, gap=14):
    x0, y0, x1, y1 = box
    for ax, ay, bx, by in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        n = math.hypot(bx - ax, by - ay) or 1
        ux, uy, p = (bx - ax) / n, (by - ay) / n, 0
        while p < n:
            q = min(n, p + dash)
            d.line((ax + ux * p, ay + uy * p, ax + ux * q, ay + uy * q), fill=fill, width=width)
            p += dash + gap
