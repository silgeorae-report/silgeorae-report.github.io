"""3D 아파트 한 동: 층 띠마다 색을 칠해 '층별 가격'을 보여 준다 (호기심 특집 floor_tower, curiosity.TowerScene).

12-25 운영자 의견('3D를 지도에만 쓰지 말고 건물 등에도')의 첫 편. 3D 지도와 같은 등각 투영(timelapse3d.project)으로
직육면체 건물을 직접 그린다 — 층마다 띠, 창문, 옥상. 2배로 그린 뒤 줄인다.
"""
import math

from PIL import Image, ImageDraw

from .render import W
from .timelapse3d import _shade, project

SIZE = (W, 1000)        # 건물 그림 크기 (화면에 그대로 얹는다)
FLOOR_H = 0.17          # 한 층 높이 (지도 단위)
HALF = (0.95, 0.62)     # 건물 평면 절반 크기 (동서, 남북)
DARK = (58, 66, 84)     # 아직 공개하지 않은 층
WIN_ON, WIN_OFF = (255, 236, 170), (30, 36, 50)


def _quad(p0, p1, z0, z1, angle, scale, cx, cy):
    return [project(*p0, z0, angle, scale, cx, cy)[:2], project(*p1, z0, angle, scale, cx, cy)[:2],
            project(*p1, z1, angle, scale, cx, cy)[:2], project(*p0, z1, angle, scale, cx, cy)[:2]]


def _lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def draw(floors: list[int], colors: list, angle: float, glow: int | None = None, grow: float = 1.0):
    """floors: 띠마다 그릴 층 수(아래 → 위). colors: 띠마다 (r,g,b) 또는 None(미공개).
    glow: 밝게 강조할 띠, grow: 그 띠가 차오르는 정도(0~1).
    반환: (RGBA 그림, 띠마다 오른쪽 가장자리의 가운데 화면 좌표 [(x, y), ...])."""
    S = 2
    sw, sh = SIZE[0] * S, SIZE[1] * S
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    total = sum(floors)
    scale = min(190.0, 760 / (total * FLOOR_H)) * S
    cx, cy = sw * 0.42, sh * 0.88           # 오른쪽에 이름표 자리를 남긴다
    ca, sa = math.cos(angle), math.sin(angle)
    hx, hy = HALF
    ring = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    # 바닥 (단지 마당)
    pad = 1.9
    d.polygon([project(x * pad, y * pad, 0, angle, scale, cx, cy)[:2] for x, y in ring], fill=(20, 28, 44, 150))
    faces = []
    for i in range(4):
        p0, p1 = ring[i], ring[(i + 1) % 4]
        ex, ey = p1[0] - p0[0], p1[1] - p0[1]
        rx, ry = ey * ca + ex * sa, ey * sa - ex * ca
        ln = math.hypot(rx, ry) or 1
        if (rx + ry) / ln > 0.02:           # 카메라 쪽 면만
            lit = 0.62 + 0.38 * max(0.0, (rx * -0.55 + ry * 0.35) / ln + 0.5) / 1.5
            faces.append((p0, p1, lit, math.hypot(ex, ey)))
    anchors, z = [], 0.0
    for b, n in enumerate(floors):
        col = colors[b]
        base = DARK if col is None else col
        part = grow if (b == glow and col is not None) else 1.0
        for k in range(n):
            z0, z1 = z + k * FLOOR_H, z + (k + 1) * FLOOR_H
            on = col is not None and k < n * part + 1e-9
            c = base if on else DARK
            for p0, p1, lit, length in faces:
                q = _quad(p0, p1, z0, z1, angle, scale, cx, cy)
                wall = _shade(c, lit * (1.12 if b == glow and on else 1.0))
                d.polygon(q, fill=(*wall, 255), outline=(*_shade(wall, 0.72), 255))
                cols = max(3, round(length / 0.27))          # 창문
                for j in range(cols):
                    u0, u1 = (j + 0.3) / cols, (j + 0.7) / cols
                    a0, a1 = _lerp(q[0], q[1], u0), _lerp(q[0], q[1], u1)
                    b0, b1 = _lerp(q[3], q[2], u0), _lerp(q[3], q[2], u1)
                    win = [_lerp(a0, b0, 0.3), _lerp(a1, b1, 0.3), _lerp(a1, b1, 0.7), _lerp(a0, b0, 0.7)]
                    lit_win = on and (j * 7 + (b * 31 + k) * 13) % 5 != 0       # 켜진 창이 고르게 섞이게
                    glass = tuple(round(w * 0.6 + v * 0.4) for w, v in zip(WIN_ON, c)) if lit_win else WIN_OFF    # 창 불빛에도 띠 색을 섞는다
                    d.polygon(win, fill=(*glass, 255))
        mid = z + n * FLOOR_H / 2
        xs = [project(x, y, mid, angle, scale, cx, cy)[0] for x, y in ring]
        ys = [project(x, y, mid, angle, scale, cx, cy)[1] for x, y in ring]
        k = xs.index(max(xs))
        anchors.append((xs[k] / S, ys[k] / S))
        z += n * FLOOR_H
    top = colors[-1] if colors[-1] is not None else DARK
    d.polygon([project(x, y, z, angle, scale, cx, cy)[:2] for x, y in ring],
              fill=(*_shade(top, 0.55), 255), outline=(*_shade(top, 0.9), 255))
    inner = [(x * 0.35, y * 0.45) for x, y in ring]          # 옥상 구조물
    for i in range(4):
        p0, p1 = inner[i], inner[(i + 1) % 4]
        d.polygon(_quad(p0, p1, z, z + 0.18, angle, scale, cx, cy), fill=(*_shade(top, 0.45), 255))
    d.polygon([project(x, y, z + 0.18, angle, scale, cx, cy)[:2] for x, y in inner], fill=(*_shade(top, 0.7), 255))
    return img.resize(SIZE, Image.LANCZOS), anchors
