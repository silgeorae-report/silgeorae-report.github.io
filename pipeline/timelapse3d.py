"""서울 25개 구 3D 타임랩스: 실제 구 경계 모양을 평당 중위가만큼 솟아오르게 세우고 월 순서대로 재생한다.

  python -m pipeline.timelapse3d --out out/seoul_3d.mp4 [--end 202609] [--months 12]

- 숫자 규칙: 화면의 모든 수치는 seoul_facts()가 DB에서 계산한 값(won() 문자열)만 쓴다.
- 신고 기한(계약 후 30일)이 끝나지 않은 달은 빼도록 기본 끝 달은 '이번 달 - 2개월'.
- 지도는 OpenStreetMap 구 경계(data/seoul_gu_osm.json, ODbL — 화면·설명에 출처 표기)를 그대로 쓴다.
- 3D는 외부 라이브러리 없이 회전 + 등각 투영을 직접 계산해 Pillow로 그린다 (2배로 그린 뒤 축소해 계단 현상 제거).
"""
import argparse
import functools
import json
import math
import re
import statistics
import subprocess
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw

from .analyze import PYEONG, prev_ym, won
from .motion import FPS, THEMES, ease, _gradient
from .regions import SEOUL
from .render import W, H, font, level
from .tts import FFMPEG

GEO_FILE = Path(__file__).resolve().parent.parent / "data" / "seoul_gu_osm.json"
MAP_ATTRIBUTION = "지도 경계 © OpenStreetMap contributors (ODbL)"
MAP_WIDTH = 6.4        # 지도 동서 폭을 이 단위로 맞춘다 (높이·카메라 배율의 기준)


@functools.lru_cache(maxsize=1)
def shapes() -> dict[str, list[tuple[float, float]]]:
    """구 이름 → 경계 꼭짓점 [(x 동쪽, y 남쪽)] (지도 중심이 0, 동서 폭 MAP_WIDTH). 꼭짓점 순서는 반시계(화면 기준)로 맞춘다."""
    raw = json.loads(GEO_FILE.read_text(encoding="utf-8"))["districts"]
    lons = [x for d in raw.values() for x, _ in d["ring"]]
    lats = [y for d in raw.values() for _, y in d["ring"]]
    lat0 = (min(lats) + max(lats)) / 2
    k = math.cos(math.radians(lat0))
    lon0 = (min(lons) + max(lons)) / 2
    unit = MAP_WIDTH / ((max(lons) - min(lons)) * k)
    out = {}
    for gu, d in raw.items():
        ring = [((x - lon0) * k * unit, (lat0 - y) * unit) for x, y in d["ring"]]
        if ring[0] == ring[-1]:
            ring = ring[:-1]
        if _area(ring) < 0:
            ring.reverse()
        out[gu] = ring
    return out


def _area(ring) -> float:
    return sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1]
               for i in range(len(ring))) / 2


CELL = 0.2             # 앞뒤 순서를 정하는 격자 칸 크기 (지도 폭 6.4 기준 약 32칸)


def _clip(poly, axis: int, val: float, keep_less: bool):
    """다각형을 축 평행선 하나로 자른다 (Sutherland–Hodgman 한 단계)."""
    out = []
    n = len(poly)
    for i in range(n):
        cur, nxt = poly[i], poly[(i + 1) % n]
        cin = (cur[axis] <= val) if keep_less else (cur[axis] >= val)
        nin = (nxt[axis] <= val) if keep_less else (nxt[axis] >= val)
        if cin:
            out.append(cur)
        if cin != nin:
            t = (val - cur[axis]) / (nxt[axis] - cur[axis])
            out.append((cur[0] + (nxt[0] - cur[0]) * t, cur[1] + (nxt[1] - cur[1]) * t))
    return out


def tiles(ring, cell: float = CELL):
    """구 경계를 격자 칸으로 잘라 [(칸 중심, 조각 중심, 윗면 조각, [경계 선분])] 으로 돌려준다.

    구 모양은 오목하고 길어서 구 단위로 앞뒤를 정하면 뒤 구가 앞 구를 덮는 오류가 난다. 작은 칸 단위로 앞뒤를 정한다.
    경계 선분(벽·경계선이 될 부분)은 칸 경계에서 나눠 중점이 속한 칸에 넣는다.
    한 칸에 두 구가 걸치면 조각 중심으로 앞뒤를 가른다 (경계 벽이 앞 구 윗면을 덮지 않게).
    """
    xs, ys = [x for x, _ in ring], [y for _, y in ring]
    c0, c1 = math.floor(min(xs) / cell), math.floor(max(xs) / cell)
    r0, r1 = math.floor(min(ys) / cell), math.floor(max(ys) / cell)
    segs: dict[tuple[int, int], list] = {}
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        ts = {0.0, 1.0}
        for axis in (0, 1):
            lo, hi = sorted((a[axis], b[axis]))
            for g in range(math.floor(lo / cell) + 1, math.floor(hi / cell) + 1):
                ts.add((g * cell - a[axis]) / (b[axis] - a[axis]))
        ts = sorted(ts)
        for t0, t1 in zip(ts, ts[1:]):
            p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
            p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
            key = (math.floor((p0[0] + p1[0]) / 2 / cell), math.floor((p0[1] + p1[1]) / 2 / cell))
            segs.setdefault(key, []).append((p0, p1))
    out = []
    for c in range(c0, c1 + 1):
        for r in range(r0, r1 + 1):
            poly = ring
            for axis, val, less in ((0, c * cell, False), (0, (c + 1) * cell, True),
                                    (1, r * cell, False), (1, (r + 1) * cell, True)):
                poly = _clip(poly, axis, val, less)
                if len(poly) < 3:
                    break
            if len(poly) < 3 or abs(_area(poly)) < 1e-7:
                if (c, r) in segs:
                    sg = segs[(c, r)]
                    mid = (sum(a[0] + b[0] for a, b in sg) / (2 * len(sg)),
                           sum(a[1] + b[1] for a, b in sg) / (2 * len(sg)))
                    out.append((((c + 0.5) * cell, (r + 0.5) * cell), mid, None, sg))
                continue
            out.append((((c + 0.5) * cell, (r + 0.5) * cell), _centroid(poly), poly, segs.get((c, r), [])))
    return out


def _centroid(ring) -> tuple[float, float]:
    a = _area(ring)
    cx = cy = 0.0
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        c = x0 * y1 - x1 * y0
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    return cx / (6 * a), cy / (6 * a)


MIN_TRADES = 10        # 구·월 거래가 이보다 적으면 그 달 값은 비워 둔다 (중위가 신뢰도)
SOURCE = "자료: 국토교통부 아파트 매매 실거래가 · 계약월 기준 · 해제 거래 제외"


def default_end(today: date | None = None) -> str:
    today = today or date.today()
    return prev_ym(f"{today.year:04d}{today.month:02d}", 2)


def seoul_facts(conn, end_ym: str, months: int = 12) -> dict:
    """월별·구별 평당 중위가(만원)와 화면용 문자열. 모든 화면 수치의 유일한 출처."""
    yms = [end_ym]
    for _ in range(months - 1):
        yms.insert(0, prev_ym(yms[0]))
    vals: dict[str, dict[str, float]] = {}
    counts: dict[str, int] = {}
    for ym in yms:
        vals[ym] = {}
        n_total = 0
        for cd, (gu, _) in SEOUL.items():
            rows = conn.execute("SELECT price, area FROM trades WHERE canceled = 0 AND sgg_cd = ? AND deal_ym = ?",
                                (cd, ym)).fetchall()
            n_total += len(rows)
            if len(rows) >= MIN_TRADES:
                vals[ym][gu] = statistics.median(r["price"] / (r["area"] / PYEONG) for r in rows)
        counts[ym] = n_total
    yms = [ym for ym in yms if vals[ym]]
    if len(yms) < 2:
        raise ValueError("타임랩스에 쓸 달이 2개 미만입니다")
    last = vals[yms[-1]]
    rank = sorted(last.items(), key=lambda kv: -kv[1])
    facts = {
        "start_month": _ym(yms[0]), "end_month": _ym(yms[-1]),
        "top1_gu": rank[0][0], "top1_ppp": won(rank[0][1]),
        "low1_gu": rank[-1][0], "low1_ppp": won(rank[-1][1]),
        "trade_total": f"{sum(counts[ym] for ym in yms):,}건",
    }
    # 첫 달 → 끝 달 평당 중위가가 가장 많이 오른 구 (01-02 처음 보는 사람 검사 클릭 2: '첫 화면이 지난 달이고
    # 1~3위가 뻔함' → 표지에 이 질문을 걸고 대본 끝에서 답한다). 오른 구가 없으면 넣지 않는다.
    first = vals[yms[0]]
    rises = {g: last[g] / first[g] - 1 for g in last if g in first and first[g] > 0}
    if rises:
        g, r = max(rises.items(), key=lambda kv: kv[1])
        if r > 0:
            facts["rise_gu"], facts["rise_pct"] = g, f"+{r * 100:.1f}%"
    return {"months": yms, "values": vals, "counts": counts, "facts": facts}


def _ym(ym: str) -> str:
    return f"{ym[:4]}년 {int(ym[4:])}월"


# ---------------------------------------------------------------- 3D 투영

def project(x: float, y: float, z: float, angle: float, scale: float, cx: float, cy: float):
    """지도 좌표(x 동쪽, y 남쪽, z 위)를 회전 후 등각 투영한 화면 좌표와 깊이(클수록 앞)."""
    ca, sa = math.cos(angle), math.sin(angle)
    xr, yr = x * ca - y * sa, x * sa + y * ca
    sx = cx + (xr - yr) * scale * 0.866
    sy = cy + (xr + yr) * scale * 0.5 - z * scale
    return sx, sy, xr + yr


def _shade(rgb, k: float):
    return tuple(max(0, min(255, int(c * k))) for c in rgb)


def _hex(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _color(p: float, lo_rgb, hi_rgb):
    return tuple(int(lo_rgb[i] + (hi_rgb[i] - lo_rgb[i]) * p) for i in range(3))


def _hull(points):
    """볼록 껍질 (반시계)."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _inside(pt, hull) -> bool:
    n = len(hull)
    if n < 3:
        return False
    sign = None
    for i in range(n):
        a, b = hull[i], hull[(i + 1) % n]
        c = (b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0])
        if c != 0:
            if sign is None:
                sign = c > 0
            elif (c > 0) != sign:
                return False
    return True


# 겹친 강조 이름표를 옮길 자리 (이름표 폭·높이의 배수): 위 → 오른쪽 위 → 왼쪽 위 → 더 멀리
LEADER_SPOTS = ((0, -1.5), (1.1, -1.2), (-1.1, -1.2), (0, -2.8), (1.5, -2.3), (-1.5, -2.3), (0, -4.2), (1.6, -3.6),
                (-1.6, -3.6), (0, -5.6), (2.0, -0.6), (-2.0, -0.6))


class Timelapse:
    HOLD_START, PER_MONTH, HOLD_END = 1.6, 1.5, 3.4
    COVER = 1.4                                  # 이 시각 전(표지·미리보기 1.2초 프레임)엔 달 대신 질문
    QUESTION = "1년 새 가장 많이 오른 구는?"

    def __init__(self, data: dict, theme: str = "midnight", site_title: str = "실거래가 리포트"):
        self.d, self.th = data, THEMES[theme]
        self.site_title = site_title
        self.months = data["months"]
        allv = [v for ym in self.months for v in data["values"][ym].values()]
        self.vmax = max(allv)
        self.vmin = min(allv)
        self.seconds = self.HOLD_START + self.PER_MONTH * (len(self.months) - 1) + self.HOLD_END
        self.grad = _gradient(self.th)
        self.lo_rgb, self.hi_rgb = _hex(self.th["bar"]), _hex(self.th["accent"])
        self.shapes = shapes()
        self.centers = {gu: _centroid(r) for gu, r in self.shapes.items()}
        self.tiles = {gu: tiles(r) for gu, r in self.shapes.items()}

    def values_at(self, t: float) -> tuple[dict, int, float]:
        """시각 t의 구별 값(앞뒤 달 사이 보간), 현재 달 index, 전환 진행률."""
        u = (t - self.HOLD_START) / self.PER_MONTH
        i = max(0, min(len(self.months) - 1, int(math.floor(u)) if u > 0 else 0))
        frac = 0.0 if u <= 0 or i >= len(self.months) - 1 else ease((u - i) / 0.7)
        a = self.d["values"][self.months[i]]
        b = self.d["values"][self.months[min(i + 1, len(self.months) - 1)]]
        out = {}
        for gu in self.shapes:
            va, vb = a.get(gu), b.get(gu)
            if va is None and vb is None:
                continue
            va = vb if va is None else va
            vb = va if vb is None else vb
            out[gu] = va + (vb - va) * frac
        shown = i + 1 if frac > 0.5 else i
        return out, min(shown, len(self.months) - 1), frac

    # ------------------------------------------------------------ 그리기

    def _tone(self, p: float) -> float:
        """값의 위치(0~1) → 색의 위치."""
        return p

    def _scene3d(self, vals: dict, angle: float, grow: float, highlight: set, named: set | None = None) -> Image.Image:
        S = 2                              # 2배로 그리고 축소
        sw, sh = W * S, 980 * S
        img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        scale, cx, cy = 116 * S, sw / 2, sh * 0.58
        ca, sa = math.cos(angle), math.sin(angle)
        light = (-0.55, 0.35)              # 빛 방향(회전 후 화면 기준): 왼쪽 앞에서
        grid = _hex(self.th["grid"])
        # 바닥: 모든 구 경계를 얇게 깐다 (값이 빈 구도 지도 모양이 보이게)
        for ring in self.shapes.values():
            d.polygon([project(x, y, 0, angle, scale, cx, cy)[:2] for x, y in ring],
                      fill=(*grid, 90), outline=(*_shade(grid, 1.6), 160))
        pieces, labels, hulls = [], [], []
        for gu, ring in self.shapes.items():
            v = vals.get(gu)
            p = 0.0 if v is None else (v - self.vmin) / ((self.vmax - self.vmin) or 1)
            hgt = 0.0 if v is None else (0.06 + 2.8 * (v / self.vmax) ** 1.8) * grow
            base = (90, 100, 115) if v is None else _color(self._tone(p), self.lo_rgb, self.hi_rgb)
            hi = gu in highlight
            style = (base, _shade(base, 1.08), _shade(base, 1.45 if hi else 0.7), 5 if hi else 2)
            for (mx, my), (px, py), poly, segs in self.tiles[gu]:
                walls, lines = [], []
                for (x0, y0), (x1, y1) in segs:
                    b0, b1 = project(x0, y0, 0, angle, scale, cx, cy), project(x1, y1, 0, angle, scale, cx, cy)
                    t0, t1 = project(x0, y0, hgt, angle, scale, cx, cy), project(x1, y1, hgt, angle, scale, cx, cy)
                    lines.append((t0[:2], t1[:2]))
                    ex, ey = x1 - x0, y1 - y0
                    rx, ry = ey * ca + ex * sa, ey * sa - ex * ca  # 바깥쪽 법선 (ey, -ex)을 회전
                    ln = math.hypot(rx, ry) or 1
                    if hgt <= 0 or (rx + ry) / ln <= 0.02:      # 카메라 반대쪽 면은 안 그림
                        continue
                    lit = 0.58 + 0.32 * max(0.0, (rx * light[0] + ry * light[1]) / ln + 0.5) / 1.5
                    walls.append(((b0[2] + b1[2]) / 2, [b0[:2], b1[:2], t1[:2], t0[:2]], lit))
                top = None if poly is None else [project(x, y, hgt, angle, scale, cx, cy)[:2] for x, y in poly]
                pieces.append(((project(mx, my, 0, angle, 1, 0, 0)[2], project(px, py, 0, angle, 1, 0, 0)[2]),
                               top, walls, lines, style))
            ring_pts = [project(x, y, z, angle, scale, cx, cy) for x, y in ring for z in (0, hgt)]
            gx, gy = self.centers[gu]
            tx, ty = project(gx, gy, hgt, angle, scale, cx, cy)[:2]
            if named is None or gu in named:      # named 를 주면 그 구만 이름을 단다 (아직 공개 안 한 구는 숨김)
                labels.append((hi, project(gx, gy, 0, angle, 1, 0, 0)[2], gu, tx, ty))
            hulls.append((project(gx, gy, 0, angle, 1, 0, 0)[2], _hull([q[:2] for q in ring_pts])))
        for _, top, walls, edges, (base, top_c, line_c, lw) in sorted(pieces, key=lambda t: t[0]):
            for _, poly, lit in sorted(walls, key=lambda t: t[0]):
                c = _shade(base, lit)
                d.polygon(poly, fill=(*c, 255), outline=(*c, 255))
            if top:
                d.polygon(top, fill=(*top_c, 255), outline=(*top_c, 255))
            for a2, b2 in edges:
                d.line([a2, b2], fill=(*line_c, 255), width=lw)
        # 이름표: 상위 3개 구 먼저(크게), 나머지는 앞쪽부터. 이미 놓인 이름표와 겹치면 생략.
        # 강조한 구는 생략하지 않고 빈자리로 옮긴 뒤 지시선으로 잇는다 (강남·서초·용산·성동처럼 붙어 있는 구)
        placed, leaders, texts = [], [], []

        def clash(b):
            return any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in placed)
        for hi, my_depth, gu, tx, ty in sorted(labels, key=lambda l: (not l[0], -l[1])):
            size = (40 if hi else 26) * S
            box = self._label_box(d, gu, tx, ty, size, hi)
            def hidden(pt):                      # 더 앞에 있는 구의 기둥에 가려지는 점인지
                return any(dep > my_depth + 1e-9 and _inside(pt, h) for dep, h in hulls)
            if hi and (clash(box) or hidden((tx, ty))):
                bw, bh = box[2] - box[0], box[3] - box[1]
                for ox, oy in LEADER_SPOTS:
                    lx, ly = tx + ox * bw, ty + oy * bh
                    b2 = self._label_box(d, gu, lx, ly, size, hi)
                    corners = [(b2[0], b2[1]), (b2[2], b2[1]), (b2[0], b2[3]), (b2[2], b2[3]), (lx, ly)]
                    if (b2[0] >= 8 * S and b2[2] <= sw - 8 * S and b2[1] >= 8 * S and not clash(b2)
                            and not any(hidden(c) for c in corners)):
                        placed.append(b2)
                        # 지시선은 이름표에서 구 쪽으로 긋되, 앞 기둥에 가려지는 곳에서 멈춘다 (점은 보일 때만)
                        start, end = (lx, b2[3] - size * 0.1), (tx, ty)
                        for k in range(1, 41):
                            pt = (start[0] + (tx - start[0]) * k / 40, start[1] + (ty - start[1]) * k / 40)
                            if hidden(pt):
                                break
                            end = pt
                        leaders.append((end, start, end == (tx, ty) or k == 40))
                        texts.append((gu, lx, ly, size, hi))
                        break
                continue
            if clash(box):
                continue
            # 더 앞에 있는 구에 가려지는 이름표는 그 구 이름으로 오해되므로 생략 (상위 3개는 항상 표시)
            pts = [(box[0], ty), (tx, ty), (box[2], ty)]
            if not hi and any(dep > my_depth + 1e-9 and any(_inside(pt, h) for pt in pts) for dep, h in hulls):
                continue
            placed.append(box)
            texts.append((gu, tx, ty, size, hi))
        for (ax, ay), (bx, by), dot in leaders:     # 지시선을 먼저 그려 이름표 글자를 덮지 않게
            d.line([(ax, ay), (bx, by)], fill=(255, 255, 255, 230), width=2 * S)
            if dot:
                r = 5 * S
                d.ellipse((ax - r, ay - r, ax + r, ay + r), fill=(255, 255, 255, 255))
        for gu, lx, ly, size, hi in texts:
            self._label(d, gu, lx, ly, size, hi, S)
        return img.resize((W, 980), Image.LANCZOS)

    @staticmethod
    def _label_box(d, gu, tx, ty, size, bold):
        name = gu[:-1] if len(gu) > 2 else gu
        f = font(size, bold)
        tw = d.textlength(name, font=f)
        pad = size * 0.15
        return (tx - tw / 2 - pad, ty - f.size * 0.6 - pad, tx + tw / 2 + pad, ty + f.size * 0.7 + pad)

    @staticmethod
    def _label(d, gu, tx, ty, size, bold, S):
        name = gu[:-1] if len(gu) > 2 else gu      # '구'는 빼고 짧게
        f = font(size, bold)
        tw = d.textlength(name, font=f)
        d.text((tx - tw / 2 + 2 * S, ty - f.size * 0.6 + 2 * S), name, font=f, fill=(0, 0, 0, 170))
        d.text((tx - tw / 2, ty - f.size * 0.6), name, font=f, fill=(255, 255, 255, 255))

    def frame(self, t: float) -> Image.Image:
        th, facts = self.th, self.d["facts"]
        fr = self.grad.copy()
        d = ImageDraw.Draw(fr)
        # 머리글
        tag = self.site_title
        tw = d.textlength(tag, font=font(40)) + 60
        d.rounded_rectangle(((W - tw) / 2, 150, (W + tw) / 2, 215), radius=32, fill=th["chip"])
        d.text(((W - d.textlength(tag, font=font(40))) / 2, 158), tag, font=font(40), fill="#ffffff")
        title = "서울 25개 구 평당 중위가"
        d.text(((W - d.textlength(title, font=font(72))) / 2, 250), title, font=font(72), fill=th["text"])
        sub = f"{facts['start_month']} ~ {facts['end_month']}"
        d.text(((W - d.textlength(sub, font=font(40, False))) / 2, 345), sub, font=font(40, False), fill=th["muted"])

        vals, idx, _ = self.values_at(t)
        ym = self.months[idx]
        month = _ym(ym)
        if t < self.COVER and facts.get("rise_gu"):       # 표지: 지난 달 대신 질문 (답은 대본 끝)
            q = self.QUESTION
            d.text(((W - d.textlength(q, font=font(72))) / 2, 420), q, font=font(72), fill=th["accent"])
        else:
            d.text(((W - d.textlength(month, font=font(96))) / 2, 410), month, font=font(96), fill=th["accent"])

        angle = math.radians(-24 - 18 * (t / self.seconds))           # 북쪽이 대략 위, 천천히 도는 카메라
        grow = 0.35 + 0.65 * ease(t / 1.2)                        # 첫 프레임(표지)도 비어 보이지 않게
        cur = self.d["values"][ym]
        top3 = [g for g, _ in sorted(cur.items(), key=lambda kv: -kv[1])[:3]]
        scene = self._scene3d(vals, angle, grow, set(top3))
        fr.paste(scene, (0, 470), scene)

        # 아래 순위 (현재 달의 DB 값 그대로)
        y = 1440
        d.text((110, y), "이번 달 상위 3개 구 (3.3㎡당)", font=font(40, False), fill=th["muted"])
        for k, gu in enumerate(top3):
            yy = y + 62 + k * 74
            d.text((110, yy), f"{k + 1}", font=font(54), fill=th["accent"])
            d.text((180, yy), gu, font=font(54), fill=th["text"])
            v = won(cur[gu])
            d.text((W - 110 - d.textlength(v, font=font(54)), yy), v, font=font(54), fill=th["text"])
        # 범례 막대
        ly = 1385
        for i in range(300):
            c = _color(i / 299, self.lo_rgb, self.hi_rgb)
            d.line([(390 + i, ly), (390 + i, ly + 16)], fill=c)
        d.text((390 - 12 - d.textlength("낮음", font=font(28, False)), ly - 8), "낮음", font=font(28, False),
               fill=th["muted"])
        d.text((702, ly - 8), "높음", font=font(28, False), fill=th["muted"])
        d.text((60, H - 150), SOURCE, font=font(26, False), fill=th["muted"])
        d.text((60, H - 112), MAP_ATTRIBUTION, font=font(26, False), fill=th["muted"])
        d.rectangle((0, 0, int(W * min(1.0, t / self.seconds)), 10), fill=th["accent"])
        return fr


class Relief(Timelapse):
    """달과 무관한 구별 값 하나를 같은 3D 지도로 세운다 (호기심 특집의 지도 장면, curiosity.Map3DScene).
    높이는 0~1로 맞춘 값을 받는다 — 무엇을 높이로 삼을지는 부르는 쪽이 정한다."""

    def __init__(self, theme: str = "midnight", low: float = 0.0):
        """low: 가장 낮은 구의 높이. 색은 low~1 에 펼쳐, 값이 몰려 있어도 높고 낮음이 색으로 구분되게 한다."""
        self.th = THEMES[theme]
        self.vmax, self.vmin = 1.0, 0.0
        self.low = min(max(low, 0.0), 0.95) ** (1 / 1.8)
        self.lo_rgb, self.hi_rgb = _hex(self.th["bar"]), _hex(self.th["accent"])
        if theme == "ember":        # bar 와 accent 가 둘 다 주황이라 구분이 안 됨 → 어두운 적갈색에서 시작 (12-25)
            self.lo_rgb = (122, 66, 50)
        self.shapes = shapes()
        self.centers = {gu: _centroid(r) for gu, r in self.shapes.items()}
        self.tiles = {gu: tiles(r) for gu, r in self.shapes.items()}

    def _tone(self, p: float) -> float:
        return min(max((p - self.low) / (1 - self.low), 0.0), 1.0)

    def visible(self, heights: dict, angle: float, gu: str) -> bool:
        """이 각도에서 gu 의 기둥 윗면 가운데가 더 앞에 선 기둥에 가려지지 않는지 (지도를 돌릴지 정할 때 쓴다)."""
        def hgt(g):
            return 0.06 + 2.8 * max(heights.get(g) or 0.0, 0.0)
        gx, gy = self.centers[gu]
        mine = project(gx, gy, 0, angle, 1, 0, 0)[2]
        pt = project(gx, gy, hgt(gu), angle, 1, 0, 0)[:2]
        for g, ring in self.shapes.items():
            if g == gu or not heights.get(g):
                continue
            cx, cy = self.centers[g]
            if project(cx, cy, 0, angle, 1, 0, 0)[2] <= mine:
                continue
            hull = _hull([project(x, y, z, angle, 1, 0, 0)[:2] for x, y in ring for z in (0, hgt(g))])
            if _inside(pt, hull):
                return False
        return True

    def draw(self, heights: dict, angle: float, highlight=(), named: set | None = None) -> Image.Image:
        """heights: {구: 0~1}. 없는 구는 바닥만. 높이가 값에 비례하도록 _scene3d 의 1.8제곱을 미리 되돌린다."""
        vals = {g: max(h, 0.0) ** (1 / 1.8) for g, h in heights.items() if h is not None and h > 0}
        return self._scene3d(vals, angle, 1.0, set(highlight), named)


def render(conn, out: Path, end_ym: str | None = None, months: int = 12, theme: str = "midnight",
           site_title: str = "실거래가 리포트", audio: Path | None = None, audio_secs: float = 0.0,
           data: dict | None = None) -> dict:
    data = data or seoul_facts(conn, end_ym or default_end(), months)
    tl = Timelapse(data, theme, site_title)
    if audio_secs + 0.8 > tl.seconds:                   # 내레이션이 길면 마지막 정지 화면을 늘린다
        tl.HOLD_END += audio_secs + 0.8 - tl.seconds
        tl.seconds = audio_secs + 0.8
    n = round(tl.seconds * FPS)
    out.parent.mkdir(parents=True, exist_ok=True)
    a_in = ["-i", str(audio)] if audio else ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    proc = subprocess.Popen([
        FFMPEG, "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        *a_in, "-af", "apad",
        "-map", "0:v", "-map", "1:a", "-t", f"{n / FPS:.3f}", "-pix_fmt", "yuv420p",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(out),
    ], stdin=subprocess.PIPE)
    try:
        for i in range(n):
            proc.stdin.write(tl.frame(i / FPS).tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 인코딩 실패")
    level(Path(out))
    return {"path": str(out), "seconds": round(n / FPS, 2), "facts": data["facts"], "months": data["months"]}


# ---------------------------------------------------------------- 월 1회 숏폼 게시

FIXED_NUMBERS = {"25", "3", "1"}     # 고정 문구의 숫자: '25개 구', '3D', '1년 새'
NUM = re.compile(r"\d+(?:[.,]\d+)*")


def slug_for(end_ym: str) -> str:
    return f"seoul-3d-{end_ym}"


def script(facts: dict, post_url: str) -> dict:
    """대본·제목·설명. 수치는 facts 문자열(top1/low1, 기간)만 그대로 넣는다 (Claude를 부르지 않는 고정 틀)."""
    f = facts
    rise = f.get("rise_gu")
    if rise:   # 표지 질문('1년 새 가장 많이 오른 구는?')을 먼저 던지고 끝에서 답한다 (01-02)
        narration = (f"1년 새 서울에서 아파트 평당가가 가장 많이 오른 구는 어디일까요? "
                     f"{f['start_month']}부터 {f['end_month']}까지 25개 구 평당 중위가를 3D 지도로 봅니다. "
                     f"{f['end_month']} 기준 가장 높은 곳은 {f['top1_gu']}, 평당 {f['top1_ppp']}. "
                     f"가장 낮은 곳은 {f['low1_gu']}, 평당 {f['low1_ppp']}. "
                     f"가장 많이 오른 곳은 {rise}, {f['rise_pct']}였습니다. 구별 자세한 표는 블로그에 있습니다.")
        title = f"1년 새 서울 아파트 평당가 가장 많이 오른 구는? 25개 구 3D 지도 ({f['end_month']}까지) #Shorts"
    else:
        narration = (f"{f['start_month']}부터 {f['end_month']}까지, 서울 25개 구 아파트 평당 중위가를 3D 지도로 봅니다. "
                     f"{f['end_month']} 기준 가장 높은 곳은 {f['top1_gu']}, 평당 {f['top1_ppp']}. "
                     f"가장 낮은 곳은 {f['low1_gu']}, 평당 {f['low1_ppp']}입니다. 구별 자세한 표는 블로그에 있습니다.")
        title = f"서울 25개 구 평당 중위가 월별 변화 3D 지도 ({f['end_month']}까지) #Shorts"
    tags = ["서울아파트", "실거래가", "아파트시세", "평당가격", "부동산데이터"]
    description = (f"{f['start_month']}~{f['end_month']} 서울 25개 구 아파트 평당(3.3㎡) 중위 거래가격을 "
                   f"실제 구 경계 모양의 월별 3D 지도로 정리했습니다.\n"
                   f"{f['end_month']} 기준 최고 {f['top1_gu']} {f['top1_ppp']}, 최저 {f['low1_gu']} {f['low1_ppp']}.\n"
                   + (f"{f['start_month']} 대비 {f['end_month']} 평당 중위가가 가장 많이 오른 구는 {rise}({f['rise_pct']})입니다. "
                      "달마다 거래된 집이 달라 중위가 변화가 곧 같은 집의 시세 변화는 아닙니다.\n" if rise else "") +
                   f"기간 중 거래 {f['trade_total']} (해제 거래 제외, 계약월 기준). "
                   f"거래가 적은 구·월은 값을 비웠습니다. 지도 경계 © OpenStreetMap contributors (ODbL).\n\n"
                   f"구별 상세 표: {post_url}\n"
                   "자료: 국토교통부 실거래가 공개시스템. 정보 제공 목적이며 투자 권유가 아닙니다.\n\n"
                   + " ".join("#" + t for t in tags))
    return {"narration": narration, "title": title, "description": description, "tags": tags}


def check(sc: dict, facts: dict, banned=()) -> list[str]:
    """화면 밖 글(대본·제목·설명)의 숫자가 모두 facts 또는 고정 문구에서 온 것인지 확인."""
    allowed = set(FIXED_NUMBERS) | {"3.3"}
    for v in facts.values():
        allowed |= set(NUM.findall(str(v)))
    problems = []
    for name in ("narration", "title", "description"):
        text = sc[name].split("http")[0] if name == "description" else sc[name]
        for num in NUM.findall(text):
            if num not in allowed:
                problems.append(f"{name}: 근거 없는 숫자 '{num}'")
        for phrase in banned:
            if phrase in sc[name]:
                problems.append(f"{name}: 금지 표현 '{phrase}'")
    return problems


def produce_monthly(conn, cfg, out_dir: Path, today: date | None = None) -> str | None:
    """이번 달 타임랩스를 아직 안 만들었으면 렌더하고 videos 에 'rendered'로 넣는다 (업로드는 기존 흐름이 처리).

    끝 달이 매달 한 번 바뀌므로 한 달에 한 편만 만들어진다. 이미 있으면 None.
    """
    import json
    import shutil

    from . import db, tts
    end = default_end(today)
    slug = slug_for(end)
    if conn.execute("SELECT 1 FROM videos WHERE slug = ?", (slug,)).fetchone():
        return None
    data = seoul_facts(conn, end, 12)
    facts = data["facts"]
    site = cfg["site"]
    sc = script(facts, f"{site['base_url']}/")
    problems = check(sc, facts, cfg["quality"]["banned_phrases"])
    if problems:
        db.log_rejection(conn, "video:" + slug, problems)
        raise ValueError("; ".join(problems[:3]))
    work = out_dir / f"_{slug}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        s = cfg["shorts"]
        audio = work / "n.mp3"
        secs = tts.speak(sc["narration"], audio, s["tts_provider"], s["voice"])
        if secs + 0.8 > s["max_seconds"]:
            raise ValueError(f"내레이션 {secs:.1f}초가 너무 김")
        res = render(conn, out_dir / f"{slug}.mp4", theme="midnight", site_title=site["title"],
                     audio=audio, audio_secs=secs, data=data)
        Timelapse(data, "midnight", site["title"]).frame(1.2).convert("RGB").save(out_dir / f"{slug}.jpg", quality=90)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    ts = db.now_iso()
    conn.execute(
        """INSERT OR REPLACE INTO videos (slug, title, description, tags, seconds, status,
               created_at, updated_at, variant) VALUES (?, ?, ?, ?, ?, 'rendered', ?, ?, ?)""",
        (slug, sc["title"], sc["description"], json.dumps(sc["tags"], ensure_ascii=False), res["seconds"], ts, ts,
         json.dumps({"format": "timelapse3d"}, ensure_ascii=False)))
    conn.commit()
    return slug


def main():
    from . import db
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/seoul_3d.mp4")
    ap.add_argument("--end", default=None)
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--theme", default="midnight", choices=sorted(THEMES))
    ap.add_argument("--frames", default="", help="이 초(쉼표 구분)의 프레임을 PNG로 저장하고 끝냄")
    a = ap.parse_args()
    conn = db.connect()
    if a.frames:
        tl = Timelapse(seoul_facts(conn, a.end or default_end(), a.months), a.theme)
        for s in a.frames.split(","):
            p = Path(a.out).with_name(f"frame_{float(s):05.1f}.png")
            p.parent.mkdir(parents=True, exist_ok=True)
            tl.frame(float(s)).save(p)
            print(p)
        return
    print(render(conn, Path(a.out), a.end, a.months, a.theme))


if __name__ == "__main__":
    main()
