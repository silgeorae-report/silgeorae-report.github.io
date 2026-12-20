"""단지 글에 붙는 '같은 구 안에서 비교' 자료.

단지 글은 문장 틀이 비슷해 글마다 다른 정보가 적었다(12-20 서치 콘솔: 색인 0). 이 단지의 구 안 위치와
가격이 비슷한 단지를 DB에서 계산해 사이트를 만들 때 붙인다. Claude를 부르지 않고 모든 수치는 계산값이다.
비교는 같은 면적대·같은 기간끼리만 하고, 일괄 매각은 뺀다 (analyze.drop_bulk).
"""
import statistics
from collections import Counter, defaultdict
from datetime import date

from .analyze import PYEONG, complex_key, complex_slug, drop_bulk, pct, won

MONTHS = 6
MIN_SELF = 3       # 이 단지의 최소 거래 건수 (면적대 안에서)
MIN_PEER = 5       # 순위·비슷한 단지에 넣을 최소 거래 건수
MIN_RANKED = 5     # 순위를 말할 최소 단지 수
BANDS = [(0, 60, "전용 60㎡ 이하"), (60, 85, "전용 60㎡ 초과 85㎡ 이하"), (85, 1e9, "전용 85㎡ 초과")]


def months_before(d: str, n: int) -> str:
    """d에서 n개월 전 날짜 (없는 날이면 28일로)."""
    y, m, day = (int(x) for x in d.split("-"))
    k = y * 12 + m - 1 - n
    try:
        return date(k // 12, k % 12 + 1, day).isoformat()
    except ValueError:
        return date(k // 12, k % 12 + 1, 28).isoformat()


def _band(area: float) -> int:
    return next(i for i, (lo, hi, _) in enumerate(BANDS) if lo < area <= hi)


def _ppp(rows) -> float:
    return statistics.median(r["price"] / (r["area"] / PYEONG) for r in rows)


class GuPeers:
    """구 하나의 최근 거래. 같은 구 글이 여러 편이라 한 번만 읽는다."""

    def __init__(self, conn, sgg_cd: str):
        self.sgg = sgg_cd
        rows = drop_bulk(conn.execute(
            "SELECT * FROM trades WHERE canceled = 0 AND sgg_cd = ? ORDER BY deal_date", (sgg_cd,)).fetchall())
        self.end = rows[-1]["deal_date"] if rows else None
        if not rows:
            return
        self.start = months_before(self.end, MONTHS)
        self.prior = months_before(self.end, MONTHS * 2)
        self.first = rows[0]["deal_date"]
        self.by_key = defaultdict(list)
        self.recent = defaultdict(lambda: defaultdict(list))   # 면적대 → 단지 → 거래
        for r in rows:
            k = complex_key(r)
            self.by_key[k].append(r)
            if r["deal_date"] > self.start:
                self.recent[_band(r["area"])][k].append(r)

    def compare(self, key: str, posts: dict | None = None, limit: int = 5) -> dict | None:
        """posts: 글 슬러그 → 주소 (비슷한 단지에 링크)."""
        if self.end is None:
            return None
        counts = {b: len(groups[key]) for b, groups in self.recent.items() if key in groups}
        if not counts or max(counts.values()) < MIN_SELF:
            return None
        band = max(counts, key=lambda b: (counts[b], -b))
        groups = self.recent[band]
        mine = groups[key]
        ppp = _ppp(mine)
        everyone = [r for rs in groups.values() for r in rs]
        gu_ppp = _ppp(everyone)
        umd = mine[-1]["umd"]
        in_dong = {k: rs for k, rs in groups.items() if rs[-1]["umd"] == umd}
        dong_rows = [r for rs in in_dong.values() for r in rs]

        out = {"band": BANDS[band][2], "start": self.start, "end": self.end, "count": len(mine),
               "ppp": won(ppp), "gu_ppp": won(gu_ppp), "gu_count": f"{len(everyone):,}", "gu_gap": _gap(ppp, gu_ppp),
               "umd": umd, "dong": None, "rank": None, "trend": None, "similar": []}
        if len(in_dong) >= 2 and len(dong_rows) >= MIN_PEER:
            out["dong"] = {"ppp": won(_ppp(dong_rows)), "gap": _gap(ppp, _ppp(dong_rows)), "complexes": len(in_dong)}

        peers = {k: _ppp(rs) for k, rs in groups.items() if len(rs) >= MIN_PEER}
        if key in peers and len(peers) >= MIN_RANKED:
            out["rank"] = {"no": 1 + sum(v > peers[key] for v in peers.values()), "of": len(peers)}

        near = sorted((k for k in peers if k != key), key=lambda k: (abs(peers[k] - ppp), k))[:limit]
        for k in sorted(near, key=lambda k: -peers[k]):
            rs = groups[k]
            area = Counter(round(r["area"]) for r in rs).most_common(1)[0][0]
            same = [r["price"] for r in rs if round(r["area"]) == area]
            out["similar"].append({
                "name": rs[-1]["apt_name"], "umd": rs[-1]["umd"], "count": len(rs), "ppp": won(peers[k]),
                "area": area, "median": won(statistics.median(same)),
                "url": (posts or {}).get(complex_slug(self.sgg, k))})

        # 앞선 6개월 자료가 온전히 있을 때만 같은 면적끼리 기간 비교
        if self.first <= self.prior:
            area = Counter(round(r["area"]) for r in mine).most_common(1)[0][0]
            same = [r for r in self.by_key[key] if round(r["area"]) == area]
            new = [r["price"] for r in same if r["deal_date"] > self.start]
            old = [r["price"] for r in same if self.prior < r["deal_date"] <= self.start]
            if len(new) >= MIN_SELF and len(old) >= MIN_SELF:
                a, b = statistics.median(old), statistics.median(new)
                out["trend"] = {"area": area, "old": won(a), "old_n": len(old), "new": won(b), "new_n": len(new),
                                "change": pct(b, a)}
        return out


def _gap(v: float, base: float) -> str:
    p = round((v - base) / base * 100, 1)
    return "거의 같음" if abs(p) < 1 else f"{abs(p):.1f}% {'높음' if p > 0 else '낮음'}"
