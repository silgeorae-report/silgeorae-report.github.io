"""호기심 특집 숏폼: '1억으로 서울에서 살 수 있는 아파트는?', '서울에서 집값이 가장 비싼 동네 TOP 5' 같은 질문형 영상.

  python -m pipeline.curiosity --topic budget_1 --out out/q.mp4      # 한 편 렌더 (업로드 없음)
  python -m pipeline.curiosity --list                                 # 주제별 facts 미리 보기

- 지역 월간 리포트(shorts.py)와 달리 Claude를 부르지 않는다. 대본은 주제별 고정 틀에 DB에서 계산한 문자열만 넣는다
  (timelapse3d.py와 같은 방식 — 숫자 환각이 생길 수 없음). check()가 화면 밖 글의 숫자도 다시 대조한다.
- 기간: 신고 기한이 끝난 최근 3개월(끝 달 = 이번 달 - 2개월, timelapse3d.default_end).
- 매일 실행에서 produce_due()가 config [shorts].curiosity_every_days 간격으로 한 편씩, 아직 안 만든 주제를 차례로 만든다.
- 영상: 질문(훅) → 카드가 하나씩 쌓임(순위는 5위부터 1위로 공개) → 댓글 질문 마무리. 마지막 화면은 카드가 다 쌓인
  상태라 반복 재생 때 '처음 질문'으로 자연스럽게 이어진다.
"""
import argparse
import hashlib
import json
import math
import re
import shutil
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw

from . import assets, fx, plan, tower
from .analyze import PYEONG, prev_ym, won
from .motion import FPS, THEMES, _chunks, _gradient, _put, _sprite, ease, load_clip, load_photo, render_scene
from .regions import METRO, SEOUL
from .render import H, W, _wrap, font
from .timelapse3d import MAP_ATTRIBUTION, default_end

MONTHS = 3
SEOUL_GU = [v[0] for v in SEOUL.values()]
MIN_DONG_TRADES = 15          # 동 평당 중위가: 3개월 거래가 이보다 적은 동은 뺀다
MIN_GU_TRADES = 10
BAND = (80.0, 86.0)           # 국민평형: 전용 84㎡ 안팎 (㎡)
# 만들 순서. 같은 끝 달 안에서 한 바퀴 돌면 다음 끝 달(다음 달)에 다시 처음부터.
# 12-13 운영자 의견('실거래가를 그대로 주기보다 흥미를 끄는 관점을') → 내 돈·내 집에 대입되는 관점 3개를 앞에 추가
TOPICS = ["money_area", "same_home_gap", "first_floor", "price_quiz", "budget_1", "budget_map", "outside_seoul_dong", "priciest_dong", "most_traded", "metro_dong", "pyeong84",
          "old_vs_new", "budget_5", "budget_3", "map3d_space", "floor_tower", "map3d_jeonse", "capital_space", "map3d_volume", "map3d_jeonse_ratio", "capital_84", "map3d_rise", "map3d_wolse", "top_deals", "cheapest_dong"]
# map3d_*: 3D 지도 특집 (12-25 운영자 요청 — 월 1회 타임랩스로만 쓰던 3D 지도를 다른 관점에도). 지도형이 조회·시청 지속 모두 가장 좋았음     # 12-20: 내 예산에 대입되는 편을 순위 편보다 먼저
# 구별 관점 편: '10억으로 ○○구에서 몇 평?' — 서울 전체 주제와 번갈아 나가 주제가 바닥나지 않게 한다
_GU_FIRST = ["11680", "11320", "11710", "11350", "11200", "11500", "11440", "11380", "11740", "11530"]   # 10억 크기가 뚜렷이 갈리고 거래가 많은 구부터
GU_TOPICS = [f"gu_{code}" for code in _GU_FIRST + [c for c in SEOUL if c not in _GU_FIRST]]
MONEY = 100000                # '10억으로 몇 평' 기준 금액(만원)
GAP_MIN = 5                   # 같은 단지·같은 면적 가격 차이: 중개거래가 이만큼 넘는 묶음만
GAP_BAND = 0.3                # 묶음 중간값에서 30% 넘게 벗어난 거래는 특수 거래일 수 있어 뺀다
BUDGET_TIERS = (7, 10, 15, 20)  # 예산 지도(budget_map) 구간, 억 원. 국민평형 구별 중간값이 이 값 이하인 구를 차례로 색칠
QUIZ_MIN_TRADES = 10          # 가격 퀴즈 후보: 3개월 거래가 이만큼 넘는 단지
REVEAL_LAST = 0.55            # 마지막(1위) 카드 공개까지 뜸 들이는 시간(초)
QUIZ_PAUSE = 3.0              # 가격 퀴즈 문제 장면 끝의 카운트다운(초, 내레이션 없음)
NATION_TOPICS = {"outside_seoul_dong", "metro_dong", "capital_space", "capital_84"}
RENT_TOPICS = {"map3d_jeonse", "map3d_jeonse_ratio", "map3d_wolse"}      # data/rent_gu.json (pipeline/rent.py) 이 필요한 주제
JEONSE = 50000                # '5억 전세로 몇 평' 기준 보증금(만원)
CAPITAL_MIN = 60              # 수도권 비교: 3개월 거래가 이만큼 넘는 시·구만 (국민평형은 CAPITAL_MIN_84)
CAPITAL_MIN_84 = 20   # data/nation_dong.json (pipeline/nation.py) 이 필요한 주제
# floor_tower: 3D 건물 첫 편 (12-25 운영자 요청 — 3D를 지도 말고 건물에도). 아파트 한 동을 세우고 층 구간마다 가격 차이를 칠한다
FLOOR_BANDS = [(1, 1, "1층", 1), (2, 4, "2~4층", 3), (5, 9, "5~9층", 5), (10, 19, "10~19층", 10), (20, 99, "20층 이상", 8)]  # (부터, 까지, 이름, 그릴 층 수)
TOWER_MIN = 4                 # 층별 가격: 같은 단지·같은 면적 중개거래가 이만큼 넘는 묶음만
TOWER_BAND_MIN = 30           # 층 구간마다 거래가 이만큼은 있어야 한다
TOWER_NOTE = "건물 그림은 예시 · 같은 단지·같은 평수 보통 가격과의 차이"
CAPITAL_PHOTOS = ["수원시", "광명시", "하남시", "인천", "안산시", "화성시", "남양주시", "고양시", "의왕시"]      # 수도권 편 첫 화면
METRO_PHOTOS = ["부산", "대구", "대전", "광주", "울산"]
PHOTO_REGIONS = ["송파구", "성동구", "노원구", "양천구", "서대문구", "중구", "동작구", "강남구", "마포구"]      # 아파트·도심이 넓게 보이는 사진이 있는 구 (첫 화면·마무리 배경)
PLAN_NOTE = "영상 속 평면 그림은 면적만 같은 축척으로 맞춘 것이고, 방 배치는 예시입니다."
NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _gu(code: str) -> str:
    return SEOUL[code][0]


def _period(end_ym: str) -> tuple[list[str], str]:
    yms = [prev_ym(end_ym, i) for i in range(MONTHS - 1, -1, -1)]
    a, b = yms[0], yms[-1]
    label = (f"{a[:4]}년 {int(a[4:])}~{int(b[4:])}월" if a[:4] == b[:4]
             else f"{a[:4]}년 {int(a[4:])}월~{b[:4]}년 {int(b[4:])}월")
    return yms, label


BULK = 5      # 같은 단지·같은 날 직거래가 이만큼 넘게 몰리면 일괄 매각으로 보고 뺀다


def _drop_bulk(rows, key=lambda r: (r[0], r[2], r[7]), direct=lambda r: r[8] == "직거래"):
    """신축 건물을 통째로 파는 일괄 매각(11-30 확인: 한 단지 하루 직거래 115건)은 시장 거래가 아니므로 제외."""
    groups = Counter(key(r) for r in rows if direct(r))
    return [r for r in rows if not (direct(r) and groups[key(r)] >= BULK)]


def _rows(conn, yms):
    q = ("SELECT sgg_cd, umd, apt_name, area, price, floor, build_year, deal_date, dealing_type FROM trades "
         f"WHERE canceled = 0 AND deal_ym IN ({','.join('?' * len(yms))})")
    return _drop_bulk([r for r in conn.execute(q, yms).fetchall() if r[0] in SEOUL])


def _group(rows, key, val) -> dict:
    out = defaultdict(list)
    for r in rows:
        out[key(r)].append(val(r))
    return out


def _sqm(area: float) -> str:
    return f"전용 {area:.0f}㎡(약 {area / PYEONG:.0f}평)"


def _eok(v) -> str:
    """카드 설명용 짧은 금액: 254500 → '25.45억' (긴 '25억 4,500만원'은 카드에서 잘림)."""
    return f"{v / 10000:.4f}".rstrip("0").rstrip(".") + "억"


def _homes(rows) -> dict:
    """같은 단지·같은 전용면적 묶음(중개거래, 이름 있는 단지, 층 정보 있음)."""
    ok = [r for r in rows if r[8] != "직거래" and r[2] and "(" not in r[2] and r[5]]
    return _group(ok, lambda r: (r[0], r[1], r[2], round(r[3], 1)), lambda r: r)


def _gaps(rows) -> list[dict]:
    """같은 단지·같은 면적에서 가장 싼 거래와 가장 비싼 거래의 차이, 큰 순. 단지마다 한 번만."""
    best = {}
    for (g, u, apt, area), v in _homes(rows).items():
        med = statistics.median(r[4] for r in v)
        v = [r for r in v if abs(r[4] / med - 1) <= GAP_BAND]
        if len(v) < GAP_MIN:
            continue
        lo, hi = min(r[4] for r in v), max(r[4] for r in v)
        cur = {"gu": _gu(g), "umd": u, "apt": re.sub(r"\d+동~\d+동$", "", apt), "area": area, "lo": lo, "hi": hi,
               "diff": hi - lo, "n": len(v)}
        k = (g, u, apt)
        if hi > lo and (k not in best or cur["diff"] > best[k]["diff"]):
            best[k] = cur
    return sorted(best.values(), key=lambda x: (-x["diff"], x["apt"]))


def _pyeong_for(rows) -> float:
    """MONEY 로 살 수 있는 전용면적(평) = MONEY ÷ 전용 평당 거래가 중간값."""
    return MONEY / statistics.median(r[4] / r[3] * PYEONG for r in rows)


def facts_for(conn, topic: str, end_ym: str) -> dict | None:
    """주제의 화면·대본 재료. 자료가 부족하면 None.

    반환: {question, short, intro, items:[{rank, label, value, sub, say}], outro, title, tags, desc, period}
    items 는 화면에 나오는 순서(순위형은 5위→1위)."""
    yms, period = _period(end_ym)
    rows = _rows(conn, yms)
    if len(rows) < 500:
        return None
    total = len(rows)

    if topic == "money_area":
        per = _group(rows, lambda r: r[0], lambda r: r)
        ranked = sorted((_pyeong_for(v), _gu(g)) for g, v in per.items() if len(v) >= MIN_GU_TRADES)
        if len(ranked) < 20:
            return None
        n = len(ranked) - 1
        pick = [ranked[round(n * k / 4)] for k in range(5)]
        ratio = f"{pick[-1][0] / pick[0][0]:.1f}배"
        items = [{"rank": "", "label": g, "value": f"전용 {a:.1f}평", "sub": "", "bar": a / pick[-1][0],
                  "plan": {"pyeong": a, "ref": pick[0][0] if i else None, "ref_name": pick[0][1], "max": pick[-1][0],
                           "prev": pick[i - 1][0] if i else None},
                  "say": (f"{g}에서는 전용 {a:.1f}평." if i == 0 else f"{g} {a:.1f}평." if i < 4 else
                          f"{g}는 {a:.1f}평. 같은 돈인데 크기가 {ratio} 차이입니다.")} for i, (a, g) in enumerate(pick)]
        items[-1]["sub"] = f"가장 작은 곳의 {ratio}"
        return dict(
            period=period, question="10억으로 서울 아파트 몇 평 살 수 있을까?", short="10억이면 몇 평?",
            intro="10억으로 서울 아파트, 몇 평까지 살 수 있을까요? 구마다 이렇게 다릅니다.",
            teaser={"rank": "", "label": "10억 = ???구에서는", "value": f"전용 {pick[0][0]:.1f}평", "sub": ""},
            items=items, outro="여러분 동네는 10억에 몇 평일까요? 댓글로 알려 주세요.",
            title=f"10억으로 서울 아파트 몇 평? 구마다 {ratio} 차이",
            tags=["10억아파트", "내집마련", "서울아파트", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 매매 실거래의 구별 전용면적 평당 중간값으로 10억을 나눠 본 크기입니다. "
                  f"{pick[0][1]} 전용 {pick[0][0]:.1f}평, {pick[-1][1]} 전용 {pick[-1][0]:.1f}평으로 {ratio} 차이입니다. "
                  "공급면적이 아닌 전용면적 기준이고, 단지마다 가격은 다릅니다. " + PLAN_NOTE))

    if topic in ("capital_space", "capital_84"):
        # 수도권 비교 (12-25 운영자 요청: 서울만이 아니라 수도권으로, 같은 돈의 넓이·같은 넓이의 값)
        from . import nation
        data = nation.load(end_ym)
        if not data:
            return None
        cap = [a for a in data["areas"] if a["sido"] in ("경기", "인천")]

        def nm(a):
            return a["name"] if a["sido"] == "경기" else f"인천 {a['name']}"
        if topic == "capital_space":
            cap = sorted((a for a in cap if a["n"] >= CAPITAL_MIN), key=lambda a: -a["ppp"])
            if len(cap) < 15:
                return None
            seoul = _pyeong_for(rows)
            n = round((len(cap) - 1) * 0.6)     # 아주 싼 곳은 10억이 100평을 넘어 실제 아파트 크기와 동떨어진다 → 비싼 쪽 60% 안에서
            pick = [cap[round(n * k / 3)] for k in range(4)]             # 비싼 곳 → 싼 곳, 고르게 4곳
            sizes = [("서울 보통", seoul)] + [(nm(a), MONEY / a["ppp"]) for a in pick]
            big = max(v for _, v in sizes)
            ratio = f"{sizes[-1][1] / seoul:.1f}배"
            items = []
            for i, (g, a) in enumerate(sizes):
                items.append({"rank": "", "label": g, "value": f"전용 {a:.1f}평", "sub": "", "bar": a / big,
                              "plan": {"pyeong": a, "ref": seoul if i else None, "ref_name": "서울 보통", "max": big,
                                       "prev": sizes[i - 1][1] if i else None},
                              "say": (f"서울에서는 보통 전용 {a:.1f}평." if i == 0 else f"{g} {a:.1f}평." if i < 4 else
                                      f"{g}는 {a:.1f}평. 서울 보통의 {ratio}입니다.")})
            items[-1]["sub"] = f"서울 보통의 {ratio}"
            return dict(
                period=period, scope="수도권", photo_region=pick[0]["name"].split()[0],
                question="10억으로 수도권에서는 몇 평 살 수 있을까?", short="10억이면 수도권 몇 평?",
                intro="10억으로 서울을 벗어나면 아파트가 얼마나 넓어질까요? 경기와 인천을 같은 축척으로 비교했습니다.",
                teaser={"rank": "", "label": "10억 = 서울 보통", "value": f"전용 {seoul:.1f}평", "sub": ""},
                items=items, outro="여러분이라면 어디를 고르시겠어요? 댓글로 알려 주세요.",
                title=f"10억으로 수도권 아파트 몇 평? 서울 보통의 {ratio}까지",
                tags=["10억아파트", "수도권아파트", "경기도아파트", "내집마련", "실거래가"],
                desc=(f"{period} 아파트 매매 실거래의 시·구별 전용면적 평당 중간값으로 10억을 나눠 본 크기입니다"
                      f"(경기·인천은 거래 {CAPITAL_MIN}건 이상인 시·구 가운데 평당가가 높은 쪽에서 값 순서로 고르게 골랐습니다). "
                      f"서울 보통 전용 {seoul:.1f}평, {sizes[-1][0]} 전용 {sizes[-1][1]:.1f}평. "
                      "공급면적이 아닌 전용면적 기준이고, 단지마다 가격은 다릅니다. " + PLAN_NOTE))
        cap = sorted((a for a in cap if a["n84"] >= CAPITAL_MIN_84), key=lambda a: -a["p84"])
        s84 = [r[4] for r in rows if BAND[0] <= r[3] <= BAND[1]]
        if len(cap) < 15 or len(s84) < 100:
            return None
        seoul = statistics.median(s84)
        n = len(cap) - 1
        pick = [cap[0], cap[round(n / 3)], cap[round(n * 2 / 3)], cap[-1]]
        ratio = f"{seoul / cap[-1]['p84']:.1f}배"
        items = [{"rank": "기준", "label": "서울 보통", "value": won(seoul), "sub": f"거래 {len(s84):,}건",
                  "say": f"서울의 국민평형은 보통 {won(seoul)}입니다."}]
        for i, a in enumerate(pick):
            lead = ("경기·인천에서 가장 비싼 곳은 " if i == 0 else "가장 싼 곳은 " if i == 3 else "")
            items.append({"rank": "가장 비싼 곳" if i == 0 else "가장 싼 곳" if i == 3 else "", "label": nm(a),
                          "value": won(a["p84"]), "sub": f"거래 {a['n84']:,}건",
                          "say": f"{lead}{nm(a)}, {won(a['p84'])}" + ("입니다." if lead else ".")})
        items[-1]["say"] += f" 서울 보통과 {ratio} 차이입니다."
        items[-1]["sub"] = f"서울의 1/{ratio[:-1]}"
        return dict(
            period=period, scope="수도권", photo_region=pick[0]["name"].split()[0],
            question="같은 국민평형 84㎡, 서울과 경기·인천은 얼마나 다를까?", short="84㎡ 서울 vs 경기·인천",
            intro="같은 국민평형 84㎡ 아파트, 서울을 벗어나면 값이 얼마나 달라질까요?",
            teaser={"rank": "", "label": "서울 ÷ ???", "value": ratio, "sub": ""},
            items=items, outro="여러분 동네 국민평형은 얼마일까요? 댓글로 알려 주세요.",
            title=f"국민평형 84㎡, 서울과 경기·인천 가격 차이 최대 {ratio}",
            tags=["국민평형", "수도권아파트", "경기도아파트", "서울아파트", "실거래가"],
            desc=(f"{period} 아파트 매매 중 전용 80~86㎡ 거래의 가격 중간값입니다"
                  f"(경기·인천은 거래 {CAPITAL_MIN_84}건 이상인 시·구를 값 순서로 고르게 골랐습니다). "
                  f"서울 보통 {won(seoul)}, {nm(pick[0])} {won(pick[0]['p84'])}, {nm(pick[-1])} {won(pick[-1]['p84'])}."))

    if topic.startswith("map3d_"):
        per = _group(rows, lambda r: r[0], lambda r: r)
        big = {_gu(g): v for g, v in per.items() if len(v) >= MIN_GU_TRADES}
        if topic == "map3d_space":
            vals = {g: _pyeong_for(v) for g, v in big.items()}
            text = {g: f"전용 {a:.1f}평" for g, a in vals.items()}
            meta = dict(
                question="10억으로 가장 넓게 살 수 있는 구는?", short="10억으로 몇 평? 3D 지도",
                intro="10억으로 살 수 있는 넓이를 서울 지도 위에 높이로 세워 봤습니다. 가장 넓은 곳은 어디일까요?",
                outro="여러분 동네는 10억에 몇 평일까요? 댓글로 알려 주세요.", low_word="가장 좁은 곳", unit="넓이",
                title="10억으로 가장 넓게 살 수 있는 구는? 서울 3D 지도",
                tags=["10억아파트", "내집마련", "서울아파트", "실거래가", "3D지도"],
                how="구별 전용면적 평당 거래가 중간값으로 10억을 나눈 넓이(전용면적 기준)")
        elif topic == "map3d_volume":
            vals = {g: float(len(v)) for g, v in big.items()}
            text = {g: f"{int(n):,}건" for g, n in vals.items()}
            meta = dict(
                question="서울에서 아파트가 가장 많이 팔린 구는?", short="구별 거래 건수 3D 지도",
                intro="서울 아파트 거래 건수를 지도 위에 높이로 세워 봤습니다. 가장 많이 팔린 구는 어디일까요?",
                outro="여러분 동네는 몇 위였나요? 댓글로 알려 주세요.", low_word="가장 적은 곳", unit="거래 건수",
                title="서울에서 아파트가 가장 많이 팔린 구는? 거래 건수 3D 지도",
                tags=["아파트거래량", "서울아파트", "실거래가", "부동산", "3D지도"],
                how="구별 매매 거래 건수(해제 거래와 일괄 매각으로 보이는 직거래 제외)")
        elif topic == "map3d_rise":
            # 1년 전 같은 석 달과 비교. 그 석 달 자료가 모두 있어야 한다 (collect.backfill_months 가 채움)
            old_yms = [prev_ym(ym, 12) for ym in yms]
            have = {r[0] for r in conn.execute("SELECT DISTINCT deal_ym FROM trades")}
            if not set(old_yms) <= have:
                return None
            old = {_gu(g): v for g, v in _group(_rows(conn, old_yms), lambda r: r[0], lambda r: r).items()
                   if len(v) >= MIN_GU_TRADES * 3}

            def ppp(v):
                return statistics.median(r[4] / r[3] * PYEONG for r in v)
            vals = {g: (ppp(v) / ppp(old[g]) - 1) * 100 for g, v in big.items() if g in old and len(v) >= MIN_GU_TRADES * 3}
            text = {g: f"{x:+.1f}%" for g, x in vals.items()}
            meta = dict(
                question="1년 새 평당가가 가장 많이 오른 구는?", short="1년 새 평당가 변화 3D 지도",
                intro="1년 전 같은 기간과 견준 평당 거래가 변화를 서울 지도 위에 높이로 세워 봤습니다. 가장 많이 오른 구는 어디일까요?",
                outro="여러분 동네는 얼마나 달라졌나요? 댓글로 알려 주세요.", low_word="가장 낮은 곳", unit="변화율",
                title="1년 새 평당가가 가장 많이 오른 구는? 서울 3D 지도",
                tags=["아파트값상승률", "서울아파트", "실거래가", "부동산", "3D지도"],
                how="구별 전용면적 평당 거래가 중간값을 1년 전 같은 석 달과 견준 변화율. 거래된 집의 면적·단지 구성이 달라진 영향도 섞여 있어 같은 집의 값 변화와는 다른 값")
        elif topic in RENT_TOPICS:
            from . import rent
            data = rent.load(end_ym)
            if not data:
                return None
            gus = data["gus"]
            if topic == "map3d_jeonse":
                vals = {g: JEONSE / d["jeonse_ppp"] for g, d in gus.items() if d["jeonse_n"] >= MIN_GU_TRADES}
                text = {g: f"전용 {a:.1f}평" for g, a in vals.items()}
                meta = dict(
                    question="5억 전세로 가장 넓게 살 수 있는 구는?", short="5억 전세로 몇 평? 3D 지도",
                    intro="5억 전세로 살 수 있는 넓이를 서울 지도 위에 높이로 세워 봤습니다. 가장 넓은 곳은 어디일까요?",
                    outro="여러분 동네는 5억 전세로 몇 평일까요? 댓글로 알려 주세요.", low_word="가장 좁은 곳", unit="넓이",
                    title="5억 전세로 가장 넓게 살 수 있는 구는? 서울 3D 지도",
                    tags=["전세", "서울전세", "아파트전세", "실거래가", "3D지도"],
                    how="구별 전용면적 평당 전세 보증금 중간값으로 5억을 나눈 넓이(전용면적 기준, 갱신으로 신고된 계약 제외)")
            elif topic == "map3d_jeonse_ratio":
                vals = {g: d["ratio"] for g, d in gus.items() if d["ratio"] is not None and d["ratio_homes"] >= MIN_GU_TRADES}
                text = {g: f"{x:.1f}%" for g, x in vals.items()}
                meta = dict(
                    question="전세가 집값에 가장 가까운 구는?", short="구별 전세가율 3D 지도",
                    intro="같은 아파트, 같은 평수에서 전세가 집값의 몇 퍼센트인지 서울 지도 위에 높이로 세워 봤습니다. 가장 높은 구는 어디일까요?",
                    outro="여러분 동네 전세는 집값의 몇 퍼센트일까요? 댓글로 알려 주세요.", low_word="가장 낮은 곳", unit="전세가율",
                    title="전세가 집값에 가장 가까운 구는? 서울 전세가율 3D 지도",
                    tags=["전세가율", "전세", "서울아파트", "실거래가", "3D지도"],
                    how=("같은 단지·같은 전용면적에서 전세와 매매가 모두 있었던 집들의 전세가율(전세 보증금 중간값을 매매가 중간값으로 나눈 비율)을 "
                         "구별 중간값으로 낸 것(갱신으로 신고된 계약 제외)"))
            else:
                vals = {g: d["wolse_n"] / (d["wolse_n"] + d["jeonse_n"]) * 100 for g, d in gus.items()
                        if d["wolse_n"] + d["jeonse_n"] >= MIN_GU_TRADES * 3}
                text = {g: f"{x:.1f}%" for g, x in vals.items()}
                meta = dict(
                    question="월세 계약 비중이 가장 높은 구는?", short="구별 월세 비중 3D 지도",
                    intro="새로 맺은 아파트 전월세 계약 가운데 월세가 얼마나 되는지 서울 지도 위에 높이로 세워 봤습니다. 가장 높은 구는 어디일까요?",
                    outro="전세와 월세, 여러분은 어느 쪽인가요? 댓글로 알려 주세요.", low_word="가장 낮은 곳", unit="월세 비중",
                    title="월세 계약 비중이 가장 높은 구는? 서울 3D 지도",
                    tags=["월세", "전세", "서울아파트", "실거래가", "3D지도"],
                    how="신고된 전월세 계약 가운데 월세가 있는 계약의 비중(보증부 월세 포함, 갱신으로 신고된 계약과 임대 전용 건물로 보이는 단지 제외)")
            meta["kind"] = "전월세 실거래" if topic != "map3d_jeonse_ratio" else "전세·매매 실거래"
        else:
            raise ValueError(f"알 수 없는 주제 {topic}")
        ranked = sorted(vals, key=lambda g: vals[g])            # 낮은 값 → 높은 값
        if len(ranked) < 20:
            return None
        n = len(ranked)
        lo, hi = vals[ranked[0]], vals[ranked[-1]]
        base = min(lo, 0.0) if topic != "map3d_rise" else lo - (hi - lo) * 0.12      # 변화율은 가장 낮은 구도 조금 세운다
        heights = {g: max(0.03, (vals[g] - base) / ((hi - base) or 1)) for g in ranked}
        half = n // 2
        groups = [ranked[:half], ranked[half:n - 3], [ranked[-3]], [ranked[-2]], [ranked[-1]]]
        items, shown = [], []
        for k, grp in enumerate(groups):
            shown = shown + grp
            if k == 0:
                it = {"rank": f"{n - half + 1}~{n}위", "label": f"아래쪽 {len(grp)}개 구", "value": f"{text[grp[0]]}~",
                      "sub": f"{meta['low_word']} {grp[0]}",
                      "say": f"먼저 아래쪽 {len(grp)}개 구. {meta['low_word']}은 {grp[0]}, {text[grp[0]]}입니다."}
            elif k == 1:
                it = {"rank": f"4~{n - half}위", "label": f"가운데 {len(grp)}개 구", "value": f"~{text[grp[-1]]}",
                      "sub": f"4위 {grp[-1]}",
                      "say": f"가운데 {len(grp)}개 구가 올라옵니다. 4위는 {grp[-1]}, {text[grp[-1]]}."}
            else:
                r = 5 - k
                it = {"rank": f"{r}위", "label": grp[0], "value": text[grp[0]], "sub": "",
                      "say": f"{r}위 {grp[0]}, {text[grp[0]]}." if r > 1 else f"1위는 {grp[0]}, {text[grp[0]]}입니다."}
                if text[grp[0]] == text[ranked[-r - 1]]:      # 화면에 같은 값으로 보이면 순위가 틀린 것처럼 읽히므로 밝힌다
                    it["sub"] = f"{ranked[-r - 1]}와 근소한 차이"
                    it["say"] = f"근소한 차이로 {r}위{'는' if r == 1 else ''} {grp[0]}, {text[grp[0]]}{'입니다' if r == 1 else ''}."
            it.update(gus=list(shown), new=list(grp))
            items.append(it)
        top, low = ranked[-1], ranked[0]
        return dict(
            period=period, map3d={"h": heights, "text": text, "unit": meta["unit"]},
            question=meta["question"], short=meta["short"], intro=meta["intro"], items=items, outro=meta["outro"],
            title=meta["title"], tags=meta["tags"],
            desc=(f"{period} 서울 아파트 {meta.get('kind', '매매 실거래')}를 구 경계 모양의 3D 지도에 높이로 나타냈습니다"
                  f"(거래 {MIN_GU_TRADES}건 이상인 구). 높이는 {meta['how']}입니다. "
                  f"1위 {top} {text[top]}, {meta['low_word']} {low} {text[low]}. "
                  f"{MAP_ATTRIBUTION}."))

    if topic == "floor_tower":
        rel, used = defaultdict(list), 0
        for v in _homes(rows).values():
            mid = statistics.median(r[4] for r in v)
            v = [r for r in v if abs(r[4] / mid - 1) <= GAP_BAND]
            if len(v) < TOWER_MIN:
                continue
            mid = statistics.median(r[4] for r in v)
            used += len(v)
            for r in v:
                for lo, hi, name, _ in FLOOR_BANDS:
                    if lo <= r[5] <= hi:
                        rel[name].append(r[4] / mid - 1)
        if any(len(rel[name]) < TOWER_BAND_MIN for _, _, name, _ in FLOOR_BANDS):
            return None
        pct = [round(statistics.median(rel[name]) * 100, 1) + 0.0 for _, _, name, _ in FLOOR_BANDS]

        def word(v):
            return "보통 가격과 거의 같았습니다" if abs(v) < 0.05 else f"{abs(v):.1f}% {'낮았습니다' if v < 0 else '높았습니다'}"

        def money(v):
            return "차이 거의 없음" if abs(v) < 0.05 else f"10억 집이면 약 {won(abs(v) * MONEY / 100)} {'낮음' if v < 0 else '높음'}"

        items = []
        for k, ((_, _, name, _), v) in enumerate(zip(FLOOR_BANDS, pct)):
            say = (f"먼저 {name}. 같은 단지 같은 평수의 보통 가격보다 {word(v)}." if k == 0 else
                   f"가장 위, {name}은 {word(v)}." if k == len(pct) - 1 else f"{name}은 {word(v)}.")
            items.append({"rank": "", "label": name, "value": "0.0%" if abs(v) < 0.05 else f"{v:+.1f}%", "sub": money(v), "say": say})
        names = [b[2] for b in FLOOR_BANDS]
        low, high = names[pct.index(min(pct))], names[pct.index(max(pct))]
        flat = max(abs(v) for v in pct[2:]) < 1.0          # 5층부터는 차이가 1%도 안 나는지
        outro = ((f"{low}만 뚜렷하게 쌌고, 5층부터는 층에 따른 차이가 1%도 안 됐습니다." if flat else
                  f"가장 싼 층은 {low}, 가장 비싼 층은 {high}이었습니다.") + " 몇 층에 살고 싶으세요? 댓글로 알려 주세요.")
        return dict(
            period=period, tower={"floors": [b[3] for b in FLOOR_BANDS], "pct": pct},
            question="아파트는 몇 층이 가장 비쌀까?", short="층별 가격 3D 타워",
            intro="아파트는 몇 층이 가장 비쌀까요? 같은 단지, 같은 평수에서 층만 다른 거래를 비교해 건물에 칠해 봤습니다.",
            teaser={"rank": "", "label": "층에 따라 최대", "value": f"{max(pct) - min(pct):.1f}%p 차이", "sub": ""},
            items=items, outro=outro,
            title="아파트 몇 층이 가장 비쌀까? 같은 단지·같은 평수로 본 층별 가격",
            tags=["로열층", "아파트1층", "서울아파트", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 중개거래 가운데 같은 단지·같은 전용면적에서 {TOWER_MIN}건 이상 거래된 묶음만 골라, "
                  "거래 가격이 그 묶음의 중간값(보통 가격)보다 얼마나 높거나 낮은지를 층 구간별 중간값으로 나타냈습니다. "
                  + ", ".join(f"{it['label']} {it['value']}" for it in items)
                  + ". 계약 시기와 향·내부 상태 차이는 보정하지 않았습니다. 영상 속 건물은 예시 그림입니다."))

    if topic == "same_home_gap":
        pick = _gaps(rows)[:5]
        if len(pick) < 5:
            return None
        items = []
        for i in range(4, -1, -1):
            x = pick[i]
            items.append({"rank": f"{i + 1}위", "label": f"{x['gu']} {x['apt']}", "value": f"{won(x['diff'])} 차이",
                          "sub": f"{x['area']:.0f}㎡ {_eok(x['lo'])}~{_eok(x['hi'])}",
                          "say": f"{i + 1}위 {x['gu']} {x['apt']}, {won(x['diff'])} 차이." if i else
                                 f"1위는 {x['gu']} {x['apt']}. 같은 평수인데 {won(x['diff'])} 차이입니다."})
        top = pick[0]
        return dict(
            period=period, question="같은 단지, 같은 평수인데 몇 억 차이?", short="같은 집인데 가격 차이",
            intro="같은 단지, 같은 평수인데 가격이 몇 억씩 다릅니다. 차이가 가장 컸던 곳, 5위부터 공개합니다.",
            items=items, outro="이 차이, 층일까요 시기일까요? 여러분 생각을 댓글로 알려 주세요.",
            title=f"같은 단지 같은 평수인데 {won(top['diff'])} 차이? 서울 가격 차이 TOP 5",
            tags=["아파트가격차이", "서울아파트", "실거래가", "아파트순위", "부동산"],
            desc=(f"{period} 서울 아파트 중개거래에서 같은 단지·같은 전용면적의 최저가와 최고가 차이를 비교했습니다"
                  f"(거래 {GAP_MIN}건 이상, 중간값에서 {GAP_BAND * 100:.0f}% 넘게 벗어난 거래 제외). "
                  f"1위는 {top['gu']} {top['apt']} {won(top['diff'])}입니다. "
                  "계약 시기·층·향·내부 상태가 달라 생긴 차이일 수 있습니다."))

    if topic == "first_floor":
        comp = []
        for (g, u, apt, area), v in _homes(rows).items():
            lo, hi = [r[4] for r in v if r[5] == 1], [r[4] for r in v if r[5] >= 5]
            if lo and len(hi) >= 3:
                a, b = statistics.median(lo), statistics.median(hi)
                comp.append((a / b - 1, b - a, f"{_gu(g)} {apt}", area, a, b))
        if len(comp) < 30:
            return None
        cheaper = sum(1 for c in comp if c[0] < 0)
        rate, gap = statistics.median(c[0] for c in comp), statistics.median(c[1] for c in comp)
        big = max((c for c in comp if c[0] >= -GAP_BAND), key=lambda c: c[1])
        if rate >= 0 or gap <= 0:
            return None
        rate_s, share = f"{-rate * 100:.1f}%", f"{cheaper / len(comp) * 100:.0f}%"
        items = [
            {"rank": "", "label": "같은 단지·평수끼리 비교", "value": f"{len(comp):,}곳", "sub": "1층 vs 5층 이상",
             "say": f"1층과 5층 이상이 모두 팔린 같은 단지, 같은 평수 {len(comp):,}곳을 비교했습니다."},
            {"rank": "", "label": "1층이 더 싼 곳", "value": f"{cheaper:,}곳", "sub": f"전체의 {share}",
             "say": f"1층이 더 싼 곳은 {cheaper:,}곳, {share}였습니다."},
            {"rank": "", "label": "보통 차이(중간값)", "value": f"{won(gap)} 저렴", "sub": f"{rate_s} 낮음",
             "say": f"1층은 보통 {rate_s}, {won(gap)} 저렴했습니다."},
            {"rank": "", "label": big[2], "value": f"{won(big[1])} 차이", "sub": f"1층 {won(big[4])} · 5층 이상 {won(big[5])}",
             "say": f"차이가 가장 큰 곳은 {big[2]}, {won(big[1])}입니다."},
        ]
        return dict(
            period=period, question="아파트 1층은 얼마나 쌀까?", short="1층 vs 5층 이상",
            intro="같은 아파트, 같은 평수. 1층이면 얼마나 쌀까요? 실제 거래로 비교했습니다.",
            teaser={"rank": "", "label": "같은 평수인데 1층은", "value": f"{won(big[1])} 저렴", "sub": "차이가 가장 큰 곳"},
            items=items, outro="이 정도 차이면 1층, 괜찮으세요? 댓글로 알려 주세요.",
            title=f"아파트 1층은 얼마나 쌀까? 같은 단지 같은 평수 {len(comp):,}곳 비교",
            tags=["아파트1층", "로열층", "서울아파트", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 중개거래에서 1층과 5층 이상(3건 이상)이 모두 거래된 같은 단지·같은 전용면적 "
                  f"{len(comp):,}곳의 가격 중간값을 비교했습니다. 1층이 보통 {rate_s}({won(gap)}) 낮았습니다. "
                  "계약 시기와 내부 상태 차이는 따로 보정하지 않았습니다."))

    if topic in GU_TOPICS:
        code = topic[3:]
        gu, mine = _gu(code), [r for r in rows if r[0] == code]
        gaps = _gaps(mine)
        std = [r[4] for r in mine if BAND[0] <= r[3] <= BAND[1]]
        if len(mine) < 50 or len(std) < MIN_GU_TRADES or not gaps:
            return None
        a, seoul, x, med = _pyeong_for(mine), _pyeong_for(rows), gaps[0], statistics.median(std)
        # 첫 화면의 비교 상대: 그 구에 살지 않아도 궁금하게 강남구와 견준다 (12-20 처음 보는 사람 검사 도봉구 클릭 2 —
        # '도봉구 사람이 아니면 볼 이유가 약하고, 서울 평균보다 넓겠지 하고 답이 예상된다'). 강남구 편은 서울 보통 그대로
        gn = [r for r in rows if r[0] == "11680"]
        vs, vs_p = ("강남구", _pyeong_for(gn)) if code != "11680" and len(gn) >= 50 else ("서울 보통", seoul)
        items = [
            {"rank": "", "label": f"{gu}에서 10억이면", "value": f"전용 {a:.1f}평", "sub": f"서울 보통 {seoul:.1f}평",
             "plan": {"pyeong": a, "ref": seoul, "ref_name": "서울 보통", "max": max(a, seoul), "prev": None},
             "say": f"{gu}에서 10억이면 전용 {a:.1f}평. 서울 보통은 {seoul:.1f}평입니다."},
            {"rank": "", "label": "국민평형 84㎡ 보통 가격", "value": won(med), "sub": f"거래 {len(std):,}건",
             "say": f"국민평형 84㎡는 보통 {won(med)}에 거래됐습니다."},
            {"rank": "", "label": x["apt"], "value": f"{won(x['diff'])} 차이",
             "sub": f"같은 {x['area']:.0f}㎡ {_eok(x['lo'])}~{_eok(x['hi'])}",
             "say": f"같은 단지, 같은 평수도 다릅니다. {x['apt']}, {won(x['diff'])} 차이가 났습니다."},
        ]
        return dict(
            period=period, scope=f"서울 {gu}", question=f"10억으로 {gu}에서 몇 평?", short=f"10억이면 {gu} 몇 평?",
            intro=f"10억으로 {gu} 아파트, 몇 평까지 살 수 있을까요?",
            teaser={"rank": "", "label": f"{vs} 전용 {vs_p:.1f}평, {gu}는", "value": "???평", "sub": ""},
            items=items, outro=f"{gu} 10억, 넓은 편일까요 좁은 편일까요? 댓글로 알려 주세요.",
            title=f"10억으로 {gu}에서 몇 평? 서울 보통은 {seoul:.1f}평",
            tags=[f"{gu}아파트", "10억아파트", "국민평형", "실거래가", "내집마련"],
            desc=(f"{period} {gu} 아파트 매매 실거래의 전용면적 평당 중간값으로 10억을 나누면 전용 {a:.1f}평입니다"
                  f"(서울 전체 {seoul:.1f}평{f', 강남구 {vs_p:.1f}평' if vs == '강남구' else ''}). 국민평형 84㎡(전용 80~86㎡) 가격 중간값은 {won(med)}입니다. "
                  "공급면적이 아닌 전용면적 기준이고, 같은 평수의 가격 차이는 계약 시기·층·내부 상태 때문일 수 있습니다. " + PLAN_NOTE))

    if topic.startswith("budget_") and topic[7:].isdigit():
        eok = int(topic.split("_")[1])
        cap = eok * 10000
        hit = [r for r in rows if r[4] <= cap]
        if len(hit) < 5:
            return None
        share = len(hit) / total * 100
        by_gu = Counter(_gu(r[0]) for r in hit).most_common(1)[0]
        med_area = statistics.median(r[3] for r in hit)
        # '가장 넓은 집' 후보: '(770-39)'·'강남(488)'처럼 지번이 붙은 이름 없는 건물과, 같은 구 평당 중위가의
        # 40%에 못 미치는 거래(지분 거래 등 특수 거래로 보임 — 11-30 동작구 89㎡ 1억 6,000만원)는 뺀다
        gu_ppp = {g: statistics.median(v) for g, v in _group(rows, lambda r: r[0], lambda r: r[4] / r[3]).items()}
        named = [r for r in hit if r[2] and "(" not in r[2] and r[4] / r[3] >= 0.4 * gu_ppp[r[0]]] or hit
        big = max(named, key=lambda r: (r[3], -r[4]))
        share_s = f"{share:.1f}%" if share < 10 else f"{share:.0f}%"
        items = [
            {"rank": "", "label": f"{eok}억 이하 거래", "value": f"{len(hit):,}건",
             "sub": f"서울 전체 {total:,}건 중 {share_s}",
             "say": f"{period} 서울 아파트 거래 {total:,}건 가운데 {eok}억 이하는 {len(hit):,}건, {share_s}였습니다."},
            {"rank": "", "label": "가장 많이 거래된 곳", "value": by_gu[0], "sub": f"{by_gu[1]:,}건",
             "say": f"가장 많이 거래된 곳은 {by_gu[0]}, {by_gu[1]:,}건입니다."},
            {"rank": "", "label": "보통 크기(중간값)", "value": _sqm(med_area), "sub": "",
             "say": f"크기는 중간값이 {_sqm(med_area)}입니다."},
            {"rank": "", "label": "가장 넓은 집", "value": big[2],
             "sub": f"{_gu(big[0])} {big[1]} · {_sqm(big[3])} · {won(big[4])}",
             "say": f"가장 넓은 집은 {_gu(big[0])} {big[2]}, {_sqm(big[3])}이 {won(big[4])}에 거래됐습니다."},
        ]
        return dict(
            period=period, question=f"{eok}억으로 서울에서 살 수 있는 아파트는?", short=f"{eok}억으로 서울 아파트?",
            intro=f"{eok}억으로 서울에서 살 수 있는 아파트, 얼마나 될까요?",
            items=items, outro=f"여러분이라면 {eok}억으로 어디를 고르시겠어요? 댓글로 알려 주세요.",
            title=f"{eok}억으로 서울에서 살 수 있는 아파트는? 실거래 {len(hit):,}건 분석",
            tags=[f"{eok}억아파트", "서울아파트", "실거래가", "내집마련", "부동산"],
            desc=(f"{period} 서울 아파트 매매 실거래 {total:,}건 중 {eok}억 이하 {len(hit):,}건을 정리했습니다. "
                  f"가장 많이 거래된 곳은 {by_gu[0]}, 크기 중간값은 {_sqm(med_area)}입니다."))

    if topic in NATION_TOPICS:
        from . import nation
        data = nation.load(end_ym)
        if not data or len(data["codes_with_data"]) < 60:     # 수집이 크게 빠졌으면 만들지 않는다
            return None
        if topic == "outside_seoul_dong":
            pool, scope = data["dongs"], "경기·인천·지방 5대 도시·세종"
            question, short = "서울 빼고 아파트값이 가장 비싼 동네 TOP 5", "서울 밖 가장 비싼 동네"
            intro = "서울을 빼면, 아파트값이 가장 비싼 동네는 어디일까요? 5위부터 공개합니다."
            outro = "예상한 동네가 있었나요? 댓글로 알려 주세요."
            tags = ["아파트시세", "경기도아파트", "평당가격", "실거래가", "부동산"]
        else:
            pool, scope = [d for d in data["dongs"] if d["sido"] in METRO], "부산·대구·광주·대전·울산"
            question, short = "지방 5대 도시에서 아파트값이 가장 비싼 동네 TOP 5", "지방 5대 도시 비싼 동네"
            intro = "부산, 대구, 광주, 대전, 울산. 이 다섯 도시에서 가장 비싼 동네는 어디일까요? 5위부터 공개합니다."
            outro = "여러분 동네는 몇 위쯤일까요? 댓글로 알려 주세요."
            tags = ["부산아파트", "대구아파트", "지방아파트", "실거래가", "부동산"]
        pick = [d for d in pool if d["n"] >= MIN_DONG_TRADES][:5]
        if len(pick) < 5:
            return None
        items = []
        for i in range(4, -1, -1):
            d = pick[i]
            name = f"{d['sido']} {d['name']} {d['umd']}"
            items.append({"rank": f"{i + 1}위", "label": name, "value": f"평당 {won(d['ppp'])}", "sub": f"거래 {d['n']:,}건",
                          "say": f"{i + 1}위, {name}. 평당 {won(d['ppp'])}." if i else
                                 f"그리고 1위는 {name}, 평당 {won(d['ppp'])}입니다."})
        top = pick[0]
        return dict(
            period=period, scope=scope, question=question, short=short, intro=intro, items=items, outro=outro,
            title=f"{question} ({period} 실거래)", tags=tags,
            desc=(f"{period} {scope} 아파트 매매 실거래로 동별 평당(3.3㎡) 중위가를 계산했습니다 "
                  f"(거래 {MIN_DONG_TRADES}건 이상인 동). 1위는 {top['sido']} {top['name']} {top['umd']} "
                  f"평당 {won(top['ppp'])}입니다."))

    if topic == "most_traded":
        cnt = Counter((r[0], r[1], r[2]) for r in rows if r[2] and not r[2].startswith("("))
        pick = cnt.most_common(5)
        if len(pick) < 5:
            return None
        items = []
        for i in range(4, -1, -1):
            (g, u, apt), n = pick[i]
            items.append({"rank": f"{i + 1}위", "label": apt, "value": f"{n:,}건", "sub": f"{_gu(g)} {u}",
                          "say": f"{i + 1}위 {_gu(g)} {apt}, {n:,}건." if i else
                                 f"1위는 {_gu(g)} {u} {apt}, 석 달 동안 {n:,}건이 거래됐습니다."})
        return dict(
            period=period, question="서울에서 가장 많이 거래된 아파트 TOP 5", short="가장 많이 거래된 단지",
            intro=f"{period}, 서울에서 거래가 가장 많았던 아파트 단지는 어디일까요? 5위부터 공개합니다.",
            items=items, outro="이 중에 아는 단지가 있나요? 댓글로 알려 주세요.",
            title=f"서울에서 가장 많이 거래된 아파트 TOP 5 ({period} 실거래)",
            tags=["서울아파트", "대단지아파트", "실거래가", "아파트순위", "부동산"],
            desc=(f"{period} 서울 아파트 매매 실거래를 단지별로 세었습니다(해제 거래·같은 날 몰린 일괄 직거래 제외). "
                  f"1위는 {_gu(pick[0][0][0])} {pick[0][0][2]} {pick[0][1]:,}건입니다."))

    if topic == "old_vs_new":
        year = int(end_ym[:4])
        bands = [("새 아파트", "지은 지 5년 이하", lambda a: a <= 5), ("10~19년", "지은 지 10~19년", lambda a: 10 <= a <= 19),
                 ("20~29년", "지은 지 20~29년", lambda a: 20 <= a <= 29), ("30년 이상", "지은 지 30년 이상", lambda a: a >= 30)]
        vals = []
        for label, long, ok in bands:
            v = [r[4] / r[3] * PYEONG for r in rows if r[6] and ok(year - r[6])]
            if len(v) < 30:
                return None
            vals.append((label, long, statistics.median(v), len(v)))
        items = [{"rank": "", "label": long, "value": f"평당 {won(m)}", "sub": f"거래 {n:,}건",
                  "say": f"{long} 아파트는 평당 {won(m)}." if i < 3 else
                         f"그리고 {long} 아파트는 평당 {won(m)}입니다."}
                 for i, (label, long, m, n) in enumerate(vals)]
        hi = max(vals, key=lambda x: x[2])
        lo = min(vals, key=lambda x: x[2])
        return dict(
            # 12-13 처음 보는 사람 검사 이해 5·클릭 2('글자뿐, 당연히 새 아파트겠지 싶어 넘긴다') → 답이 뻔하지 않은 질문으로 바꾸고,
            # 가장 싼 구간의 가격을 연수만 가려 첫 화면에 보여 준다
            period=period, question="오래된 아파트일수록 쌀까?",
            teaser={"rank": "", "label": "가장 싼 건 지은 지 ???년", "value": f"평당 {won(lo[2])}", "sub": ""},
            short="새 아파트 vs 오래된 아파트",
            intro="서울에서는 오래된 아파트일수록 쌀까요? 지은 햇수별 평당 가격을 비교했습니다.",
            items=items, outro="결과가 예상과 같았나요? 댓글로 알려 주세요.",
            title=f"오래된 아파트일수록 쌀까? 서울 새 아파트 vs 30년 이상 평당가 ({period} 실거래)",
            tags=["신축아파트", "구축아파트", "서울아파트", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 매매 실거래를 준공 후 경과 연수로 나눠 평당(3.3㎡) 중위가를 비교했습니다. "
                  f"가장 높은 구간은 {hi[1]} 평당 {won(hi[2])}입니다. 지은 지 6~9년은 비교에서 뺐고, 단지 위치·규모가 섞인 단순 비교입니다."))

    if topic in ("priciest_dong", "cheapest_dong"):
        per = defaultdict(list)
        for r in rows:
            per[(r[0], r[1])].append(r[4] / r[3] * PYEONG)
        ranked = sorted(((f"{_gu(g)} {u}", statistics.median(v), len(v)) for (g, u), v in per.items()
                         if len(v) >= MIN_DONG_TRADES), key=lambda x: -x[1])
        if len(ranked) < 10:
            return None
        pick = ranked[:5] if topic == "priciest_dong" else ranked[::-1][:5]
        word = "비싼" if topic == "priciest_dong" else "싼"
        items = []
        for i in range(4, -1, -1):
            name, ppp, n = pick[i]
            items.append({"rank": f"{i + 1}위", "label": name, "value": f"평당 {won(ppp)}", "sub": f"거래 {n:,}건",
                          "say": f"{i + 1}위, {name}. 평당 {won(ppp)}입니다." if i else
                                 f"그리고 1위는 {name}, 평당 {won(ppp)}입니다."})
        return dict(
            period=period, question=f"서울에서 아파트값이 가장 {word} 동네 TOP 5", short=f"가장 {word} 동네 TOP 5",
            intro=f"서울에서 아파트값이 가장 {word} 동네는 어디일까요? 평당 중위가로 5위부터 공개합니다.",
            items=items,
            outro=("이 중에 가 본 동네가 있나요? 댓글로 알려 주세요." if topic == "priciest_dong"
                   else "여러분 동네도 순위에 있나요? 댓글로 알려 주세요."),
            title=f"서울에서 아파트값이 가장 {word} 동네 TOP 5 ({period} 실거래)",
            tags=["서울아파트", "아파트시세", "평당가격", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 매매 실거래로 동별 평당(3.3㎡) 중위가를 계산했습니다. "
                  f"거래 {MIN_DONG_TRADES}건 이상인 동만 비교했고, 1위는 {pick[0][0]} 평당 {won(pick[0][1])}입니다."))

    if topic == "top_deals":
        best = {}
        for r in rows:
            k = (r[0], r[2])
            if k not in best or r[4] > best[k][4]:
                best[k] = r
        pick = sorted(best.values(), key=lambda r: -r[4])[:5]
        if len(pick) < 5:
            return None
        items = []
        for i in range(4, -1, -1):
            r = pick[i]
            items.append({"rank": f"{i + 1}위", "label": r[2], "value": won(r[4]),
                          "sub": f"{_gu(r[0])} {r[1]} · {_sqm(r[3])}",
                          "say": (f"{i + 1}위, {_gu(r[0])} {r[2]}, {won(r[4])}." if i else
                                  f"1위는 {_gu(r[0])} {r[2]}, {_sqm(r[3])}이 {won(r[4])}에 거래됐습니다.")})
        return dict(
            period=period, question="서울에서 가장 비싸게 팔린 아파트 TOP 5", short="최고가 거래 TOP 5",
            intro=f"{period}, 서울에서 가장 비싸게 팔린 아파트는 어디일까요? 5위부터 공개합니다.",
            items=items, outro="1위 가격, 예상하셨나요? 댓글로 알려 주세요.",
            title=f"서울에서 가장 비싸게 팔린 아파트 TOP 5 ({period} 실거래)",
            tags=["최고가아파트", "서울아파트", "실거래가", "아파트순위", "부동산"],
            desc=(f"{period} 서울 아파트 매매 실거래 중 가장 비싼 거래 5건입니다(같은 단지는 최고가 1건만). "
                  f"1위는 {_gu(pick[0][0])} {pick[0][2]} {won(pick[0][4])}."))

    if topic == "budget_map":
        # 국민평형(전용 80~86㎡) 거래 가격 중간값이 예산 이하인 구를 구간마다 지도에 더해 칠한다 (RESEARCH 대기열 14)
        per = defaultdict(list)
        for r in rows:
            if BAND[0] <= r[3] <= BAND[1]:
                per[_gu(r[0])].append(r[4])
        med = {g: statistics.median(v) for g, v in per.items() if len(v) >= MIN_GU_TRADES}
        if len(med) < 20:
            return None
        items, colored, levels = [], set(), {}

        def names(gs, k=3):
            gs = sorted(gs, key=lambda g: med[g])
            return "·".join(gs[:k]) + (f" 외 {len(gs) - k}곳" if len(gs) > k else "")

        def said(gs):
            gs = sorted(gs, key=lambda g: med[g])
            return ", ".join(gs[:2]) + (" 등" if len(gs) > 2 else "")

        lo = min(med, key=med.get)
        for lv, eok in enumerate(BUDGET_TIERS):
            new = {g for g, v in med.items() if v <= eok * 10000} - colored
            if not new:
                continue
            colored |= new
            levels.update({g: lv for g in new})
            first = not items
            items.append({"rank": "", "label": f"{eok}억 이하", "value": f"{len(colored)}개 구",
                          "sub": (f"{names(new)} · 최저 {won(med[lo])}" if first else f"새로 {len(new)}곳: {names(new)}"),
                          "gus": sorted(colored), "new": sorted(new),
                          "say": ((f"{eok}억 이하인 곳은 {lo} 한 곳, 중간값 {won(med[lo])}입니다." if len(new) == 1 else
                                   f"{eok}억 이하인 곳은 {said(new)}, {len(new)}개 구입니다.") if first else
                                  f"{eok}억이면 {len(new)}개 구가 더해져 모두 {len(colored)}개 구.")})
        rest = sorted(set(med) - colored, key=lambda g: -med[g])
        if len(items) < 3 or not rest:
            return None
        top = rest[0]
        items.append({"rank": "", "label": f"{BUDGET_TIERS[-1]}억 넘는 곳", "value": f"{len(rest)}개 구",
                      "sub": f"가장 높은 곳 {top} {won(med[top])}", "gus": sorted(colored), "new": [],
                      "over": rest,
                      "say": f"{BUDGET_TIERS[-1]}억을 넘는 곳은 {len(rest)}개 구, 가장 높은 {top}는 {won(med[top])}입니다."})
        return dict(
            period=period, map=True, levels=levels, missing=sorted(set(SEOUL_GU) - set(med)),
            question="국민평형 84㎡, 예산 얼마면 서울 어디까지?", short="예산별 국민평형 지도",
            intro="국민평형 84㎡ 아파트, 예산이 얼마면 서울 어느 구까지 될까요? 거래 가격 중간값으로 칠해 봤습니다.",
            items=items, outro="여러분 예산이면 어느 구까지인가요? 댓글로 알려 주세요.",
            title=f"국민평형 84㎡, 예산 얼마면 서울 어디까지? ({period} 실거래 지도)",
            tags=["국민평형", "내집마련", "서울아파트", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 매매 중 전용 80~86㎡ 거래의 구별 가격 중간값을 예산 구간별 지도로 칠했습니다"
                  f"(거래 {MIN_GU_TRADES}건 이상인 구). 가장 낮은 곳은 {lo} {won(med[lo])}, "
                  f"가장 높은 곳은 {top} {won(med[top])}입니다. 중간값 기준이라 같은 구 안에서도 단지마다 가격 차이가 큽니다. "
                  "지도 경계 © OpenStreetMap contributors (ODbL)."))

    if topic == "price_quiz":
        # 가격 퀴즈 (RESEARCH 대기열 15): 거래가 많은 단지 3곳의 실제 계약 1건씩. 단지 정보를 먼저 보여 주고
        # 3초 카운트다운 뒤 가격 공개. 계약 1건은 그 단지 주력 면적 거래 가격 중간값에 가장 가까운 것(특이 거래 회피).
        cnt = Counter((r[0], r[1], r[2]) for r in rows if r[2] and "(" not in r[2])
        cands = []
        for (g, u, apt), n in cnt.most_common(60):
            if n < QUIZ_MIN_TRADES:
                break
            tr = [r for r in rows if (r[0], r[1], r[2]) == (g, u, apt) and r[5] and r[5] > 0 and r[6]]
            if not tr:
                continue
            main = Counter(round(r[3]) for r in tr).most_common(1)[0][0]
            same = [r for r in tr if abs(r[3] - main) <= 1]
            if len(same) < 5:
                continue
            med = statistics.median(r[4] for r in same)
            rep = min(same, key=lambda r: (abs(r[4] - med), r[7]))
            cands.append(rep)
        if len(cands) < 6:
            return None
        cands.sort(key=lambda r: r[4])
        picks, used = [], set()
        for idx in (0, len(cands) // 2, len(cands) - 1):          # 싼 곳 → 중간 → 비싼 곳, 구는 겹치지 않게
            order = sorted(range(len(cands)), key=lambda j: abs(j - idx))
            r = next((cands[j] for j in order if cands[j][0] not in used and cands[j] not in picks), None)
            if r is None:
                return None
            picks.append(r)
            used.add(r[0])
        items = []
        for k, r in enumerate(picks, 1):
            gu, ym = _gu(r[0]), r[7][:7].split("-")
            items.append({"rank": f"문제 {k}", "label": r[2], "value": "?", "quiz": True, "pause": QUIZ_PAUSE,
                          "place": f"{gu} {r[1]}", "facts": [_sqm(r[3]), f"{r[5]}층 · {r[6]}년 준공"],
                          "sub": f"{gu} {r[1]} · {_sqm(r[3])} · {r[5]}층 · {r[6]}년 준공",
                          "say": f"문제 {k}. {gu} {r[2]}, {r[3]:.0f}㎡ {r[5]}층, {r[6]}년 준공."})
            items.append({"rank": "정답", "label": r[2], "value": won(r[4]), "answer": True,
                          "place": f"{gu} {r[1]}", "facts": items[-1]["facts"],
                          "sub": f"{int(ym[0])}년 {int(ym[1])}월 계약",
                          "say": f"정답, {won(r[4])}."})
        return dict(
            period=period, quiz=True, question="이 아파트, 얼마에 팔렸을까?", short="실거래가 퀴즈",
            intro="서울 아파트 실거래가 퀴즈! 3초 안에 가격을 맞혀 보세요.",
            items=items, outro="몇 문제 맞히셨나요? 댓글로 알려 주세요.",
            title="이 아파트, 얼마에 팔렸을까? 서울 실거래가 퀴즈 3문제",
            tags=["실거래가퀴즈", "서울아파트", "아파트가격", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 매매 실거래 가운데 거래가 많은 단지 3곳의 실제 계약 1건씩을 문제로 냈습니다"
                  "(단지에서 가장 많이 거래된 면적의 가격 중간값에 가장 가까운 거래). 정답: "
                  + ", ".join(f"{_gu(r[0])} {r[2]} {won(r[4])}" for r in picks) + "."))

    if topic == "pyeong84":
        # 처음엔 '10억이면 어디서 몇 평?'(9~11억 거래의 면적 중간값)이었으나 구마다 거의 모두 84㎡로 같게 나와 바꿈 (11-30)
        per = defaultdict(list)
        for r in rows:
            if BAND[0] <= r[3] <= BAND[1]:
                per[_gu(r[0])].append(r[4])
        ranked = sorted(((g, statistics.median(v), len(v)) for g, v in per.items() if len(v) >= MIN_GU_TRADES),
                        key=lambda x: -x[1])
        if len(ranked) < 8:
            return None
        low = ranked[-1]
        ratio = f"{ranked[0][1] / low[1]:.1f}배"
        items = []
        for i in range(2, -1, -1):
            g, v, n = ranked[i]
            items.append({"rank": f"{i + 1}위", "label": g, "value": won(v), "sub": f"거래 {n:,}건",
                          "say": f"{i + 1}위 {g}, {won(v)}." if i else f"1위는 {g}, 중간값 {won(v)}입니다."})
        items.append({"rank": "가장 싼 곳", "label": low[0], "value": won(low[1]), "sub": f"거래 {low[2]:,}건",
                      "say": f"가장 싼 곳은 {low[0]}, {won(low[1])}입니다."})
        items.append({"rank": "", "label": f"{ranked[0][0]} ÷ {low[0]}", "value": ratio, "sub": "",
                      "say": f"같은 국민평형인데 가격 차이가 {ratio}입니다."})
        return dict(
            period=period, question="국민평형 84㎡, 서울에서 가장 비싼 구와 싼 구", short="국민평형 84㎡ 구별 가격",
            intro="같은 국민평형 84㎡ 아파트, 서울 어느 구가 가장 비쌀까요?",
            items=items, outro="여러분 동네 국민평형은 얼마일까요? 댓글로 알려 주세요.",
            teaser={"rank": "", "label": "??? ÷ ???", "value": ratio, "sub": ""},
            title=f"국민평형 84㎡ 서울에서 가장 비싼 구 vs 가장 싼 구 ({period} 실거래)",
            tags=["국민평형", "84제곱미터", "서울아파트", "실거래가", "부동산"],
            desc=(f"{period} 서울 아파트 매매 중 전용 80~86㎡ 거래의 구별 가격 중간값입니다"
                  f"(거래 {MIN_GU_TRADES}건 이상인 구). 1위 {ranked[0][0]} {won(ranked[0][1])}, "
                  f"가장 싼 곳 {low[0]} {won(low[1])}, 차이 {ratio}."))
    raise ValueError(f"알 수 없는 주제 {topic}")


def slug_for(topic: str, end_ym: str) -> str:
    return f"seoul-q-{topic.replace('_', '-')}-{end_ym}"


def script(f: dict, site_url: str) -> dict:
    title = f["title"][:90] + " #Shorts"
    topic = f.get("topic", "")
    # 01-01 매일 점검: 전세 3D 지도 설명란이 '매매' 자료라고 적혀 있었음 → 주제에 맞는 자료 이름
    kind = ("매매·전월세" if topic == "map3d_jeonse_ratio" else "전월세" if topic in RENT_TOPICS else "매매")
    description = (f["desc"] + "\n\n" + f["outro"] + "\n\n"
                   f"구별·단지별 실거래 리포트: {site_url}\n"
                   f"자료: 국토교통부 아파트 {kind} 실거래가 공개시스템 (계약월 기준, 해제 거래 제외). "
                   "정보 제공 목적이며 투자 권유가 아닙니다.\n\n" + " ".join("#" + t for t in f["tags"]))
    return {"title": title, "description": description, "tags": f["tags"]}


def check(f: dict, sc: dict, banned=()) -> list[str]:
    """대본·제목·설명의 숫자가 모두 화면 값(items) 또는 기간·고정 문구에서 온 것인지."""
    allowed = {"5", "3.3", "1", "2", "3", "4", "84", "80", "86", "6", "9", "10", "19", "20", "29", "30",
               str(MIN_DONG_TRADES), str(MIN_GU_TRADES), str(TOWER_MIN), str(CAPITAL_MIN), str(CAPITAL_MIN_84)}
    for it in f["items"]:
        for k in ("rank", "label", "value", "sub"):
            allowed |= set(NUM.findall(it[k]))
    allowed |= set(NUM.findall(f["period"])) | set(NUM.findall(f["question"]))
    allowed |= set(NUM.findall((f.get("teaser") or {}).get("label", "")))      # 첫 화면 비교값도 자료에서 계산한 값
    texts = {"intro": f["intro"], "outro": f["outro"], "title": sc["title"],
             "description": sc["description"].split("http")[0]}
    texts.update({f"item{i}": it["say"] for i, it in enumerate(f["items"])})
    problems = []
    for name, text in texts.items():
        for num in NUM.findall(text.replace("#Shorts", "")):
            if num not in allowed:
                problems.append(f"{name}: 근거 없는 숫자 '{num}'")
        for phrase in banned:
            if phrase in text:
                problems.append(f"{name}: 금지 표현 '{phrase}'")
    return problems


# ---------------------------------------------------------------- 화면

SCREEN_SOURCE = "자료: 국토교통부 실거래가 공개시스템"


class CardScene:
    """질문 제목 + 카드 목록. stage=-1 은 훅(질문만), 0..n-1 은 그 카드까지 표시(마지막 카드가 들어옴), n 은 마무리."""

    def __init__(self, f: dict, stage: int, narration: str, seconds: float, theme: str, site_title: str):
        self.f, self.stage, self.seconds = f, stage, seconds
        self.th = th = THEMES[theme]
        self.backdrop, self.t0 = None, 0.0      # produce() 가 움직이는 배경과 영상 안에서의 시작 시각을 넣는다
        self.grad = _gradient(th)
        self.bg = Image.new("RGBA", (W, H), (0, 0, 0, 0))      # 고정 글자(채널 이름·기간) 층
        d = ImageDraw.Draw(self.bg)
        tw = d.textlength(site_title, font=font(40)) + 60
        d.rounded_rectangle(((W - tw) / 2, 150, (W + tw) / 2, 215), radius=32, fill=th["chip"])
        d.text(((W - d.textlength(site_title, font=font(40))) / 2, 158), site_title, font=font(40), fill="#ffffff")
        per = f"{f.get('scope', '서울')} 아파트 실거래 · {f['period']}"
        # 서울 밖 주제는 범위 설명이 길어 화면 가장자리에 닿음(12-06) → 좌우 여백 80px 안에 들도록 글자를 줄임
        ps = 40
        while ps > 28 and d.textlength(per, font=font(ps, False)) > W - 160:
            ps -= 2
        d.text(((W - d.textlength(per, font=font(ps, False))) / 2, 240 + (40 - ps) / 2), per,
               font=font(ps, False), fill=th["muted"])
        sf = font(26, False)        # 화면에도 자료 출처 (설명란에만 있던 것, 12-14)
        d.text(((W - d.textlength(SCREEN_SOURCE, font=sf)) / 2, 294), SCREEN_SOURCE, font=sf, fill=th["muted"])
        n = len(f["items"])
        self.hook = stage < 0
        self.attr = _sprite(MAP_ATTRIBUTION, font(26, False), th["muted"])
        self.q_big = _sprite(f["question"], font(104), th["text"], W - 160)
        self.q_small = _sprite(f["short"], font(72), th["accent"])
        self.cards = [self._card(it, i == n - 1) for i, it in enumerate(f["items"])]
        # 훅 화면에 1위 카드를 이름만 가린 채('???') 미리 보여 준다 — 12-09 처음 보는 사람 검사 비싼 동네 TOP 5
        # 클릭 2('글자뿐인 표지, 숫자·시각적 훅이 없다'). 1위 값(가격)이 보이고 어디인지는 끝까지 봐야 안다.
        top = f["items"][-1] if f["items"] else None
        if self.hook and f.get("teaser"):
            # 주제가 직접 정한 미리보기 카드(12-12 처음 보는 사람 검사 국민평형 84㎡ 클릭 2 — '답의 단서가 없다,
            # 가격 차이 배수를 크게, 구 이름은 가려서')
            self.teaser = self._card(f["teaser"], True, big=True)
        else:
            self.teaser = (self._card(dict(top, label="??? 어디일까요", sub="" if "근소한 차이" in top["sub"] else top["sub"]), True)
                           if self.hook and top and top.get("rank") and top.get("value") else None)
        self.cta = _sprite("댓글로 알려 주세요", font(56), th["accent"]) if stage >= n else None
        self.ghosts = [self._ghost(it, c.height, i == n - 1) for i, (it, c) in enumerate(zip(f["items"], self.cards))]
        self.dim = [fx.faded(c, 0.5) for c in self.cards]
        self.locator = None
        gu = SEOUL.get(str(f.get("topic", ""))[3:], (None,))[0] if str(f.get("topic", "")).startswith("gu_") else None
        if self.hook and gu:
            self.locator = _locator(gu, th)
        self.caps = _chunks(narration, 16)
        tot = sum(len(c) for c in self.caps) or 1
        acc, self.cap_at = 0, []
        for c in self.caps:
            self.cap_at.append(max(0.3, seconds - 0.35) * acc / tot)
            acc += len(c)
        self.cap_sprites = [self._caption(c) for c in self.caps]

    def _base(self, t: float) -> Image.Image:
        """움직이는 배경 + 고정 글자."""
        if self.backdrop is None:
            self.backdrop = fx.Skyline(self.grad, 1, self.th["accent"], _drop(self.f))
        fr = self.backdrop.at(self.t0 + t)
        fr.paste(self.bg, (0, 0), self.bg)
        return fr

    def _ghost(self, it: dict, h: int, last: bool) -> Image.Image:
        """아직 공개하지 않은 카드 자리: 윤곽과 '?'만 (결과를 암시해 끝까지 기다리게 — arXiv 2009.03784)."""
        img = Image.new("RGBA", (W, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        a = 190 if last else 90
        d.rounded_rectangle((60, 0, W - 61, h - 1), radius=26, fill=self.th["top"] + (110,),
                            outline=_rgb(self.th["accent"] if last else self.th["muted"]) + (a,), width=3 if last else 2)
        txt = f"{it['rank']}  ?" if it["rank"] else "?"
        d.text(((W - d.textlength(txt, font=font(54))) / 2, h / 2 - 36), txt, font=font(54),
               fill=_rgb(self.th["accent"] if last else self.th["muted"]) + (a,))
        return img

    def events(self) -> list:
        """효과음 시각표 [(초, 종류)]."""
        n = len(self.f["items"])
        if self.hook:
            return [(0.0, "whoosh"), (0.35, "pop")]
        if self.stage >= n:
            return [(0.3, "pop")]
        ticks = [(0.3 + 0.09 * k, "tick") for k in range(5)]
        if self.stage == n - 1:
            return [(0.0, "rise"), (REVEAL_LAST, "ding"), (REVEAL_LAST, "whoosh")]
        return [(0.05, "whoosh"), (0.2, "pop")] + ticks

    def _card(self, it: dict, last: bool, big: bool = False) -> Image.Image:
        th = self.th
        h = 170 if it["sub"] else 130
        # 첫 화면 미리보기의 값은 크게 (12-14 처음 보는 사람 검사: '제일 센 미끼인 8.1평이 작은 글씨로 구석에 묻힌다')
        vs = 44
        if big and not it["sub"]:
            pr = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
            room = W - 120 - 34 - 40 - 30 - pr.textlength(it["label"], font=font(50))
            vs = next((s for s in range(76, 44, -4) if pr.textlength(it["value"], font=font(s)) <= room), 44)
        sub_below = False
        if it["sub"] and len(self.f["items"]) <= 4:   # 5장(TOP 5)은 화면 높이가 모자라 그대로 줄임표
            # 값 옆에 설명이 다 들어가지 않으면 '…'로 자르지 말고 값 아래 줄에 쓴다
            pr = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
            x0 = 34 + (pr.textlength(it["rank"], font=font(50)) + 26 if it["rank"] else 0)
            vx0 = x0 + pr.textlength(it["value"], font=font(44)) + 24
            if pr.textlength(it["sub"], font=font(36, False)) > W - 120 - vx0 - 30:
                sub_below, h = True, 220
        img = Image.new("RGBA", (W - 120, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # 움직이는 배경 위에서도 글자가 읽히게 카드 바탕을 테마의 어두운 색으로 깔고 살짝 밝힌다
        fill = tuple(min(255, c + (26 if last else 16)) for c in th["top"]) + (215,)
        d.rounded_rectangle((0, 0, W - 121, h - 1), radius=26, fill=fill,
                            outline=th["accent"] if last else th["grid"], width=4 if last else 2)
        if it.get("bar"):       # 크기 비교 주제: 카드 바닥을 값에 비례해 채워 차이가 눈에 보이게
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(layer).rounded_rectangle((6, 6, 6 + int((W - 134) * it["bar"]), h - 7), radius=20,
                                                    fill=_rgb(th["accent"]) + (120,))
            img.alpha_composite(layer)
        x = 34
        if it["rank"]:
            rf = font(50)
            d.text((x, 30), it["rank"], font=rf, fill=th["accent"])
            x += d.textlength(it["rank"], font=rf) + 26
        lf = font(50)
        label = it["label"]
        while d.textlength(label, font=lf) > W - 120 - x - 40 and len(label) > 4:
            label = label[:-2] + "…"
        d.text((x, 30), label, font=lf, fill=th["text"])
        vf = font(vs)
        val = it["value"]
        if it["sub"]:
            d.text((x, 98), val, font=vf, fill=th["accent"])
            sub = it["sub"]
            sf = font(36, False)
            vx = x + d.textlength(val, font=vf) + 24
            sy = 108
            if sub_below:
                vx, sy = x, 160
            while d.textlength(sub, font=sf) > W - 120 - vx - 30 and len(sub) > 4:
                sub = sub[:-2] + "…"
            if vx < W - 300:
                d.text((vx, sy), sub, font=sf, fill=th["muted"])
        else:
            d.text((W - 160 - d.textlength(val, font=vf), 36 - round((vs - 44) * 0.72)), val, font=vf, fill=th["accent"])
        full = Image.new("RGBA", (W, h), (0, 0, 0, 0))     # _put 은 x=0 에 붙이므로 화면 폭으로 맞춘다
        full.paste(img, (60, 0), img)
        return full

    def _caption(self, text: str) -> Image.Image:
        f = font(60)
        probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        lines = _wrap(probe, text, f, W - 160)
        h = len(lines) * 80 + 40
        img = Image.new("RGBA", (W, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        wmax = max(d.textlength(x, font=f) for x in lines) + 90
        d.rounded_rectangle(((W - wmax) / 2, 0, (W + wmax) / 2, h), radius=28, fill=self.th["cap"])
        for i, line in enumerate(lines):
            x = (W - d.textlength(line, font=f)) / 2
            for w in re.findall(r"\S+\s*", line):
                d.text((x, 18 + i * 80), w, font=f, fill=self.th["accent"] if re.search(r"\d", w) else "#ffffff")
                x += d.textlength(w, font=f)
        return img

    def _entering(self, fr, i: int, y: int, t: float, at: float):
        """새 카드: 튀어 오르며 들어오고 숫자·막대가 차오른 뒤 빛이 훑고 지나간다."""
        it, c, last = self.f["items"][i], self.cards[i], i == len(self.cards) - 1
        p = ease((t - at - 0.1) / 0.6)
        if p < 1 and t > at and self.counts:
            live = dict(it, value=fx.count_value(it["value"], max(p, 0.02)))
            if it.get("bar"):
                live["bar"] = max(0.03, it["bar"] * p)
            live = self._card(live, last)
            c = live if live.height == c.height else c
        if t < at:
            fr.paste(self.ghosts[i], (0, y), self.ghosts[i])
        fx.pop(fr, c, y, t, at, 0.5, 0.82)
        fx.sweep(fr, (64, y + 4, W - 64, y + c.height - 4), (t - at - 0.65) / 0.55)

    counts = True       # 퀴즈 마무리처럼 items 와 cards 가 다른 장면은 False

    def frame(self, t: float, progress: float) -> Image.Image:
        fr = self._base(t)
        n = len(self.cards)
        if self.hook:
            # 첫 프레임부터 질문이 크게 보이고 내려앉는다 (넘기기 전에 읽을 거리가 있게)
            fx.pop(fr, self.q_big, 560, t, 0.0, 0.35, 1.12)
            d = ImageDraw.Draw(fr)
            w = int((W - 360) * ease((t - 0.2) / 0.6))
            d.rounded_rectangle((180, 560 + self.q_big.height + 50, 180 + max(w, 8), 572 + self.q_big.height + 50),
                                radius=6, fill=self.th["accent"])
            ty = 560 + self.q_big.height + 130
            if self.teaser is not None:
                fx.pop(fr, self.teaser, ty, t, 0.0, 0.35, 1.06)
                fx.sweep(fr, (64, ty + 4, W - 64, ty + self.teaser.height - 4), ((t - 1.2) % 2.2) / 0.6)
                ty += self.teaser.height + 30
            if self.locator is not None and ty + self.locator[0].height < 1570:
                base, lit = self.locator
                fr.paste(base, ((W - base.width) // 2, ty), base)
                k = 0.45 + 0.55 * abs(math.sin(2.6 * t + 0.8))       # 이번 구가 깜빡인다
                lit = fx.faded(lit, k)
                fr.paste(lit, ((W - lit.width) // 2, ty), lit)
                fr.paste(self.attr, (0, ty + base.height + 4), self.attr)
        else:
            fr.paste(self.q_small, (0, 330), self.q_small)
            gap = 24
            total_h = sum(c.height for c in self.cards[:n]) + gap * (n - 1)
            y = 470 + max(0, (900 - total_h) // 2)
            top_y = y
            if self.stage == n - 1:      # 꽃가루는 카드 뒤로 날려 글자를 가리지 않게 한다 (12-20)
                fx.confetti(fr, t, REVEAL_LAST + 0.1, y + total_h - self.cards[-1].height,
                            [self.th["accent"], "#ffffff", self.th["bar"]])
            for i in range(n):
                c = self.cards[i]
                if i == self.stage:          # 이번 장면에 새로 들어오는 카드
                    at = REVEAL_LAST if i == n - 1 else 0.12
                    top_y = y
                    self._entering(fr, i, y, t, at)
                elif i > self.stage:
                    fr.paste(self.ghosts[i], (0, y), self.ghosts[i])
                elif self.stage < n - 1:      # 앞서 공개한 카드는 한 걸음 물러난다 (마지막 장면부터는 모두 밝게 비교)
                    fr.paste(self.dim[i], (0, y), self.dim[i])
                else:
                    fr.paste(c, (0, y), c)
                y += c.height + gap
            if self.cta is not None:
                fx.pop(fr, self.cta, y + 20 + int(8 * math.sin(4 * t)), t, 0.3)
            if self.stage == n - 1:
                fr = fx.punch(fr, t, REVEAL_LAST, top_y)
        return self._finish(fr, t, progress)

    def _finish(self, fr, t: float, progress: float) -> Image.Image:
        """자막과 진행 막대."""
        idx = max(i for i, at in enumerate(self.cap_at) if at <= t)
        cap = self.cap_sprites[idx]
        # 1위 공개 전에는 자막이 답을 먼저 말하지 않게 숨긴다
        hold = REVEAL_LAST if self.stage == len(self.cards) - 1 and not self.hook else 0.0
        if t >= hold:
            fx.pop(fr, cap, 1660 - cap.height // 2, t, max(hold, self.cap_at[idx]), 0.25, 0.88)
        ImageDraw.Draw(fr).rectangle((0, 0, int(W * progress), 10), fill=self.th["accent"])
        return fr


LEVEL_COLORS = ["#34d399", "#a3e635", "#facc15", "#fb923c"]   # BUDGET_TIERS 순서 (낮은 예산 → 높은 예산)
OVER_COLOR = "#f87171"
MAP_BOX = (60, 700, W - 60, 1450)     # 지도가 들어갈 화면 영역 (x0, y0, x1, y1)


_POLY_CACHE: dict = {}


def _label_points(mw: int, mh: int, polys: dict, ss: int) -> dict:
    """이름표 자리: 무게중심 대신 구 안쪽에서 경계와 가장 먼 점(모양을 깎아 들어가 마지막에 남는 곳).
    가늘거나 오목한 구(구로·서대문·양천)에서 이름이 경계를 넘지 않게 한다. 화면 크기가 같으면 한 번만 계산."""
    from PIL import ImageFilter
    key = (mw, mh, ss)
    if key in _POLY_CACHE:
        return _POLY_CACHE[key]
    out = {}
    for g in polys:
        m = Image.new("L", (mw, mh), 0)
        ImageDraw.Draw(m).polygon([(x / ss, y / ss) for x, y in polys[g]], fill=255)
        last = m
        for _ in range(60):
            nxt = m.filter(ImageFilter.MinFilter(5))
            if not nxt.getbbox():
                break
            last = m = nxt
        x0, y0, x1, y1 = last.getbbox()
        out[g] = ((x0 + x1) / 2, (y0 + y1) / 2)
    _POLY_CACHE[key] = out
    return out


def _rgb(h: str):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


class MapScene(CardScene):
    """예산 지도: 위에 이번 구간 카드, 아래에 서울 구 지도. 이번 구간에 새로 더해진 구가 서서히 칠해진다.
    stage 의미는 CardScene 과 같다 (-1 훅, 0..n-1 카드, n 마무리)."""
    SS = 2      # 2배로 그린 뒤 줄여 경계선을 부드럽게

    def __init__(self, f: dict, stage: int, narration: str, seconds: float, theme: str, site_title: str):
        super().__init__(f, stage, narration, seconds, theme, site_title)
        from .timelapse3d import shapes
        sh = shapes()
        xs = [x for r in sh.values() for x, _ in r]
        ys = [y for r in sh.values() for _, y in r]
        x0, y0, x1, y1 = MAP_BOX
        k = min((x1 - x0) / (max(xs) - min(xs)), (y1 - y0) / (max(ys) - min(ys)))
        self.mw, self.mh = int((max(xs) - min(xs)) * k), int((max(ys) - min(ys)) * k)
        self.mx, self.my = (W - self.mw) // 2, y0 + (y1 - y0 - self.mh) // 2
        s = self.SS
        self.polys = {g: [((x - min(xs)) * k * s, (y - min(ys)) * k * s) for x, y in r] for g, r in sh.items()}
        self.centers = _label_points(self.mw, self.mh, self.polys, s)
        n = len(f["items"])
        i = min(stage, n - 1)
        self.after = self._map(f["items"][i]) if stage >= 0 else self._map(None)
        self.before = self._map(f["items"][i - 1]) if 0 < stage < n else (self._map(None) if stage == 0 else None)
        self.legend = self._legend()
        self.attr = _sprite(MAP_ATTRIBUTION, font(26, False), self.th["muted"])

    def _fill(self, g: str, it):
        lv = self.f["levels"]
        if it is not None and g in it["gus"]:
            return _rgb(LEVEL_COLORS[lv[g]]) + (255,)
        if it is not None and g in it.get("over", []):
            return _rgb(OVER_COLOR) + (255,)
        if g in self.f["missing"]:
            return (60, 60, 70, 160)
        return (148, 163, 184, 90)

    def _map(self, it) -> Image.Image:
        s = self.SS
        img = Image.new("RGBA", (self.mw * s, self.mh * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        new = set(it["new"]) if it else set()
        for g, poly in self.polys.items():
            d.polygon(poly, fill=self._fill(g, it), outline=(15, 23, 42, 255), width=2 * s)
        for g in new:     # 이번 구간에 새로 들어온 구는 흰 테두리
            d.line(self.polys[g] + [self.polys[g][0]], fill=(255, 255, 255, 255), width=4 * s, joint="curve")
        img = img.resize((self.mw, self.mh), Image.LANCZOS)
        d = ImageDraw.Draw(img)
        lf = font(25)
        lit = set(it["gus"]) | set(it.get("over", [])) if it else set()
        for g, (cx, cy) in self.centers.items():
            if g not in lit:
                continue
            name = g[:-1] if len(g) > 2 else g      # 지도 위는 '종로·서대문'처럼 짧게 (중구는 그대로)
            w = d.textlength(name, font=lf)
            # 이름이 경계선에 걸쳐도 읽히게 그 구의 색으로 테두리를 둘러 선을 덮는다
            d.text((cx - w / 2, cy - 15), name, font=lf, fill="#111827", stroke_width=3,
                   stroke_fill=self._fill(g, it)[:3])
        return img

    def _legend(self) -> Image.Image:
        keys = [(f"{e}억 이하", c) for e, c in zip(BUDGET_TIERS, LEVEL_COLORS)] + [(f"{BUDGET_TIERS[-1]}억 초과", OVER_COLOR)]
        lf = font(28, False)
        img = Image.new("RGBA", (W, 50), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        widths = [34 + d.textlength(t, font=lf) + 26 for t, _ in keys]
        x = (W - sum(widths)) / 2
        for (t, c), w in zip(keys, widths):
            d.rounded_rectangle((x, 12, x + 24, 36), radius=5, fill=c)
            d.text((x + 34, 6), t, font=lf, fill=self.th["muted"])
            x += w
        return img

    def frame(self, t: float, progress: float) -> Image.Image:
        if self.hook:
            fr = super().frame(t, progress).convert("RGBA")
            small = self.after.resize((self.mw // 2, self.mh // 2), Image.LANCZOS)   # 훅에도 지도 윤곽을 작게
            fr.alpha_composite(small, ((W - small.width) // 2, 1180))
            return fr.convert("RGB")
        fr = self._base(t).convert("RGBA")
        fr.paste(self.q_small, (0, 330), self.q_small)
        n = len(self.cards)
        if self.stage < n:
            fx.pop(fr, self.cards[self.stage], 450, t, 0.1, 0.45, 0.82)
        else:
            _put(fr, self.cta, 480, t, 0.2)
        if self.before is not None:
            p = ease((t - 0.25) / 0.7)
            m = Image.blend(self.before, self.after, p) if p < 1 else self.after
        else:
            m = self.after
        fr.alpha_composite(m, (self.mx, self.my))
        fr.alpha_composite(self.legend, (0, self.my + self.mh + 18))
        fr.alpha_composite(self.attr, (0, self.my + self.mh + 74))
        idx = max(i for i, at in enumerate(self.cap_at) if at <= t)
        cap = self.cap_sprites[idx]
        _put(fr, cap, 1700 - cap.height // 2, t, self.cap_at[idx], 0.18, 18)
        ImageDraw.Draw(fr).rectangle((0, 0, int(W * progress), 10), fill=self.th["accent"])
        return fr.convert("RGB")


class QuizScene(CardScene):
    """가격 퀴즈: 문제 장면은 단지 정보 + 가려진 가격(?) + 끝 3초 카운트다운(줄어드는 막대와 큰 숫자),
    정답 장면은 같은 카드에서 가격이 튀어나오듯 공개. 마무리는 정답 3개를 모아 보여 준다."""

    BOX = (120, 1130, W - 120, 1390)      # 가격 칸

    def __init__(self, f: dict, stage: int, narration: str, seconds: float, theme: str, site_title: str):
        super().__init__(f, stage, narration, seconds, theme, site_title)
        th, items, n = self.th, f["items"], len(f["items"])
        answers = [it for it in items if it.get("answer")]
        self.counts = False
        # 마무리: 정답 카드 3장(단지명 + 가격 + 위치)
        self.cards = [self._card(dict(it, rank=f"{k}", sub=it["place"]), k == len(answers))
                      for k, it in enumerate(answers, 1)]
        self.it = items[stage] if 0 <= stage < n else None
        # 훅 장면도 글자만 있는 표지 대신 첫 문제 카드(가격 '?')를 바로 보여 준다 — 12-08 처음 보는 사람 검사
        # 클릭 2('글자만 있는 표지, 맞혀 보고 싶게 만드는 단지명·평수가 없다'). 카운트다운은 문제 장면에서만.
        self.preview = stage < 0 and bool(items) and bool(items[0].get("quiz"))
        if self.preview:
            self.it = items[0]
        self.pause = 0.0 if self.preview else (self.it or {}).get("pause", 0.0)
        if self.pause:          # 자막은 말하는 동안에만 나눠 보이고, 카운트다운 동안은 마지막 구절 유지
            talk = max(0.3, seconds - self.pause - 0.35)
            tot = sum(len(c) for c in self.caps) or 1
            acc, self.cap_at = 0, []
            for c in self.caps:
                self.cap_at.append(talk * acc / tot)
                acc += len(c)
        if self.it:
            it = self.it
            num = sum(1 for x in items[:max(stage, 0) + 1] if x.get("quiz"))
            chip = f["question"] if self.preview else f"문제 {num} / {len(answers)}"
            self.chip = _sprite(chip, font(46), th["accent"], W - 200)
            self.name = _sprite(it["label"], font(84), th["text"], W - 200)
            self.place = _sprite(it["place"], font(54, False), th["muted"])
            self.facts = [_sprite(x, font(54), th["text"]) for x in it["facts"]]
            self.qmark = _sprite("?", font(150), th["muted"])
            self.price = _sprite(it["value"], font(108), th["accent"], W - 300)
            self.when = _sprite(it["sub"], font(40, False), th["muted"]) if it.get("answer") else None
            self.digits = {k: _sprite(str(k), font(150), th["accent"]) for k in (1, 2, 3)}

    def events(self) -> list:
        if not self.it or self.preview:
            return [(0.0, "whoosh")]
        if self.it.get("quiz"):
            s = self.seconds - self.pause
            return [(0.05, "whoosh")] + [(s + k, "pop") for k in range(int(self.pause))]
        return [(0.0, "ding")]

    def frame(self, t: float, progress: float) -> Image.Image:
        if self.it is None:          # 훅·마무리는 카드 장면 그대로
            return super().frame(t, progress)
        th, it = self.th, self.it
        fr = self._base(t)
        fr.paste(self.q_small, (0, 330), self.q_small)
        d = ImageDraw.Draw(fr)
        d.rounded_rectangle((60, 450, W - 60, 1500), radius=34, outline=th["grid"], width=2)
        first = it.get("quiz")       # 문제 장면만 정보가 차례로 등장, 정답 장면은 이미 떠 있는 상태
        anim = ((lambda sp, y, delay: _put(fr, sp, y, t, delay)) if first and not self.preview
                else (lambda sp, y, delay: fr.paste(sp, (0, y), sp)))
        anim(self.chip, 485, 0.0)
        anim(self.name, 570, 0.1)
        y = 570 + self.name.height + 20
        anim(self.place, y, 0.25)
        y += self.place.height + 30
        for k, sp in enumerate(self.facts):
            anim(sp, y, 0.45 + 0.2 * k)
            y += sp.height + 14
        x0, y0, x1, y1 = self.BOX
        d.rounded_rectangle(self.BOX, radius=28, outline=th["accent"], width=5)
        cy = (y0 + y1) // 2
        if self.preview:
            fr.paste(self.qmark, (0, cy - self.qmark.height // 2), self.qmark)
        elif first:
            cd0 = self.seconds - self.pause
            left = self.seconds - t
            if t < cd0:
                fr.paste(self.qmark, (0, cy - self.qmark.height // 2), self.qmark)
                frac = 1.0
            else:
                k = max(1, min(3, int(left) + 1))
                sp = self.digits[k]
                fr.paste(sp, (0, cy - sp.height // 2), sp)
                frac = max(0.0, left / self.pause)
            # 줄어드는 타이머 막대 (가격 칸 아래)
            d.rounded_rectangle((x0, y1 + 24, x1, y1 + 50), radius=13, outline=th["grid"], width=2)
            if frac > 0:
                d.rounded_rectangle((x0, y1 + 24, x0 + max(26, int((x1 - x0) * frac)), y1 + 50), radius=13,
                                    fill=th["accent"])
        else:
            fx.confetti(fr, t, 0.05, cy, [th["accent"], "#ffffff", th["bar"]], n=30)
            p = ease(t / 0.35)
            sp = self.price
            if p < 1:          # 작게 시작해 커지며 공개
                s = 0.6 + 0.4 * p
                sp = sp.resize((max(1, int(sp.width * s)), max(1, int(sp.height * s))), Image.LANCZOS)
                mask = sp.getchannel("A").point(lambda a: int(a * p))
                fr.paste(sp, ((W - sp.width) // 2, cy - sp.height // 2), mask)
            else:
                fr.paste(sp, (0, cy - sp.height // 2), sp)
            if self.when is not None:
                _put(fr, self.when, y1 + 20, t, 0.3)
        if not (first and t >= self.seconds - self.pause):     # 카운트다운 동안은 자막을 치워 타이머에 집중
            idx = max(i for i, at in enumerate(self.cap_at) if at <= t)
            cap = self.cap_sprites[idx]
            _put(fr, cap, 1660 - cap.height // 2, t, self.cap_at[idx], 0.18, 18)
        ImageDraw.Draw(fr).rectangle((0, 0, int(W * progress), 10), fill=th["accent"])
        return fr


class PlanScene(CardScene):
    """같은 축척 평면 비교: 이번 구의 평면이 앞 구의 크기에서 실제 비율만큼 커지고, 기준 크기는 점선으로 남는다.
    훅에서는 가장 작은 평면과 가장 큰 평면을 이름 없이 나란히 보여 준다. 마무리는 막대 카드(CardScene)."""
    BOX = (60, 650, W - 60, 1500)       # 1m 눈금 바탕
    PAD = 34
    cut = 0.0           # 그 지역의 실제 사진을 크게 보여 주는 시간(초). produce() 가 사진이 있을 때만 넣는다

    def events(self) -> list:
        ev = super().events()
        if self.cut and not self.hook:
            ev.append(((REVEAL_LAST if self.stage == len(self.cards) - 1 else 0.0) + self.cut, "whoosh"))
        return ev

    def __init__(self, f: dict, stage: int, narration: str, seconds: float, theme: str, site_title: str):
        super().__init__(f, stage, narration, seconds, theme, site_title)
        th = self.th
        if self.hook:
            small, big = f["items"][0]["plan"]["pyeong"], f["items"][-1]["plan"]["pyeong"]
            top = 560 + self.q_big.height + 130 + (self.teaser.height + 40 if self.teaser is not None else 0)
            k = plan.scale_for(big, 570, min(400, 1560 - top))
            a, b = [plan.draw_plan(p, k, False) for p in (small, big)]
            self.pair = Image.new("RGBA", (W, b.height), (0, 0, 0, 0))
            x = (W - a.width - b.width - 60) // 2
            self.pair.paste(a, (x, b.height - a.height), a)
            self.pair.paste(b, (x + a.width + 60, 0), b)
            self.pair_y = top
            return
        self.p = p = f["items"][stage]["plan"]
        x0, y0, x1, y1 = self.BOX
        self.k = k = plan.scale_for(p["max"], x1 - x0 - 2 * self.PAD, y1 - y0 - 2 * self.PAD - 46)
        mw, mh = plan.size_px(p["max"], k)
        self.ox, self.oy = (W - mw) // 2, y1 - self.PAD      # 모든 평면의 왼쪽 아래 모서리
        self.plan = plan.draw_plan(p["pyeong"], k)
        self.before = fx.faded(plan.draw_plan(p["prev"], k), 0.75) if p["prev"] else None
        self.panel = panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(panel)
        d.rounded_rectangle(self.BOX, radius=30, fill=th["top"] + (225,), outline=th["grid"], width=2)
        g = self.ox - math.floor((self.ox - x0 - 4) / k) * k
        while g < x1 - 4:
            d.line((g, y0 + 4, g, y1 - 4), fill=(148, 163, 184, 45), width=1)
            g += k
        g = self.oy + math.floor((y1 - 4 - self.oy) / k) * k
        while g > y0 + 4:
            d.line((x0 + 4, g, x1 - 4, g), fill=(148, 163, 184, 45), width=1)
            g -= k
        if p["pyeong"] < p["max"] and p["max"] != p["ref"]:          # 마지막에 나올 가장 큰 평면 자리
            plan.dashed(d, (self.ox, self.oy - mh, self.ox + mw, self.oy), _rgb(th["muted"]) + (130,), 3)
            d.text((self.ox + mw - 50, self.oy - mh + 60), "?", font=font(72), fill=_rgb(th["muted"]) + (190,), anchor="mm")
        self.ref = None
        if p["ref"]:
            self.ref = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(self.ref)
            rw, rh = plan.size_px(p["ref"], k)
            inside = p["ref"] < 0.6 * p["pyeong"] and p["ref_name"] != "서울 보통"   # 비슷한 크기를 덮으면 이번 구가 안 보인다
            box = (self.ox, self.oy - rh, self.ox + rw, self.oy)
            if inside:
                d.rectangle(box, fill=(8, 12, 24, 150))
            plan.dashed(d, box, "#fb7185", 7)
            txt, lf = f"{p['ref_name']} {p['ref']:.1f}평", font(38)
            tw = d.textlength(txt, font=lf) + 28
            # 안쪽 기준은 그 칸 가운데, 바깥쪽 기준은 점선 위 오른쪽 끝에 이름표
            lx = self.ox + rw / 2 if inside else min(self.ox + rw - tw / 2, x1 - tw / 2 - 12)
            ly = self.oy - rh / 2 if inside else self.oy - rh
            if not inside and p["ref"] < p["pyeong"]:
                # 기준이 이번 평면보다 작으면 점선 위 이름표가 방 이름을 가린다(12-18 도봉구 '주방')
                # → 이름표는 평면 위쪽 빈 자리에 두고 점선으로 잇는다
                ly, rx = self.oy - self.plan.height - 38, self.ox + rw
                d.line((rx, self.oy - rh, rx, ly), fill="#fb7185", width=4)
            d.rounded_rectangle((lx - tw / 2, ly - 30, lx + tw / 2, ly + 30), radius=14, fill="#be123c")
            d.text((lx, ly), txt, font=lf, fill="#ffffff", anchor="mm")
        self.note = _sprite("눈금 한 칸 1m · 침대 크기는 모두 같음 · 방 배치는 예시", font(30, False), th["muted"])

    def frame(self, t: float, progress: float) -> Image.Image:
        if self.hook:
            fr = super().frame(t, progress)
            # 첫 프레임부터 두 평면이 온전히 보이고 제목과 함께 내려앉는다. 바닥에서 솟아오르게 했더니 0.5초 화면에
            # 잘린 조각만 남아 오류처럼 보였다 (12-14 처음 보는 사람 검사)
            fx.pop(fr, self.pair, self.pair_y, t, 0.0, 0.35, 1.12)
            return fr
        n, i = len(self.cards), self.stage
        at = REVEAL_LAST if i == n - 1 else 0.12
        fr = self._base(t)
        fr.paste(self.q_small, (0, 330), self.q_small)
        self._entering(fr, i, 460, t, at)
        photo = None
        if self.cut:        # 사진 → 평면도. 마지막 장면은 공개 직전까지 평면도 판을 보여 준다
            start = REVEAL_LAST if i == n - 1 else 0.0
            shown = 1.0 if t < start else fx.clamp((t - start - self.cut) / 0.25)
            at += self.cut
            if shown <= 0:
                return self._finish(fr, t, progress)
            photo = fr.copy() if shown < 1 else None
        fr.paste(self.panel, (0, 0), self.panel)
        w1, h1 = self.plan.size
        if t < at:
            if self.before is not None:
                fr.paste(self.before, (self.ox, self.oy - self.before.height), self.before)
        else:
            s0 = self.before.width / w1 if self.before is not None else 0.25
            s = s0 + (1 - s0) * ease((t - at) / 0.8)
            w, h = round(w1 * s), round(h1 * s)
            # 가구가 늘어나 보이지 않게, 벽이 밀려나며 실제 축척의 평면이 드러난다
            part = self.plan.crop((0, h1 - h, w, h1))
            fr.paste(part, (self.ox, self.oy - h), part)
            if s < 1:
                ImageDraw.Draw(fr).rectangle((self.ox, self.oy - h, self.ox + w, self.oy), outline="#ffffff", width=8)
            elif t < at + 1.5:
                fx.sweep(fr, (self.ox, self.oy - h1, self.ox + w1, self.oy), (t - at - 0.85) / 0.6)
        if self.ref is not None:
            k = fx.clamp((t - at - 0.7) / 0.3)
            if k > 0:
                ref = self.ref if k >= 1 else fx.faded(self.ref, k)
                fr.paste(ref, (0, 0), ref)
        fr.paste(self.note, (0, self.BOX[3] + 12), self.note)
        if photo is not None:
            fr = Image.blend(photo, fr, shown)
        if i == n - 1:
            fx.confetti(fr, t, at + 0.1, 560, [self.th["accent"], "#ffffff", self.th["bar"]])
            fr = fx.punch(fr, t, at, 1000)
        return self._finish(fr, t, progress)


class Map3DScene(CardScene):
    """3D 지도 특집: 위에 이번 단계 카드, 아래에 구 경계 모양 기둥 지도. 단계마다 새 구가 솟아오르고 1위는 뜸을 들인다.
    훅은 이름을 가린 완성 지도를 미리 보여 준다 (어디가 가장 높은지는 끝까지 봐야 안다)."""
    MAP_Y = 560
    cut = 0.0           # 새 구의 실제 사진을 크게 보여 주는 시간(초). produce() 가 사진이 있을 때만 넣는다

    def events(self) -> list:
        ev = super().events()
        if self.cut and 0 <= self.stage < len(self.cards):       # 사진에서 지도로 넘어가는 소리
            ev.append(((REVEAL_LAST if self.stage == len(self.cards) - 1 else 0.0) + self.cut, "whoosh"))
        return ev

    def _map_alpha(self, t: float) -> float:
        """사진이 나오는 동안 지도를 숨긴다. 1위 장면은 공개 직전까지 지도를 보여 주다 사진으로 바뀐다."""
        if not self.cut or not 0 <= self.stage < len(self.cards):
            return 1.0
        start = REVEAL_LAST if self.stage == len(self.cards) - 1 else 0.0
        return 1.0 if t < start else max(0.0, min(1.0, (t - start - self.cut) / 0.3))

    def __init__(self, f: dict, stage: int, narration: str, seconds: float, theme: str, site_title: str):
        super().__init__(f, stage, narration, seconds, theme, site_title)
        from .timelapse3d import Relief
        self.h = f["map3d"]["h"]
        self.relief = Relief(theme, min(self.h.values()))
        n = len(f["items"])
        self.new = set(f["items"][stage]["new"]) if 0 <= stage < n else set()
        self.shown = set(f["items"][min(stage, n - 1)]["gus"]) if stage >= 0 else set(self.h)
        self.top3 = set(sorted(self.h, key=lambda g: -self.h[g])[:3])
        self.note = _sprite(f"높이 = {f['map3d']['unit']} · {MAP_ATTRIBUTION}", font(26, False), self.th["muted"])

    HOME = -24.0        # 기본 카메라 각도(도): 북쪽이 대략 위
    TURNS = (0, 30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180)      # 덜 돌리는 쪽부터 시험

    def _aim(self, stage: int) -> float:
        """그 단계에서 새로 솟는 구가 하나인데 앞 기둥에 가려지면, 가려지지 않을 때까지만 지도를 돌린 각도(도).
        (12-25 운영자 의견: 3D에서 잘 안 보이는 곳은 지도를 돌려서 보여 준다)"""
        items = self.f["items"]
        if not 0 <= stage < len(items) or len(items[stage]["new"]) != 1:
            return self.HOME
        gu = items[stage]["new"][0]
        heights = {g: self.h[g] for g in items[stage]["gus"]}
        for turn in self.TURNS:
            if self.relief.visible(heights, math.radians(self.HOME + turn), gu):
                return self.HOME + turn
        return self.HOME

    def _map(self, t: float) -> Image.Image:
        n = len(self.cards)
        if self.stage >= n:                  # 마무리: 한 바퀴 돌려 모든 쪽을 보여 준다
            deg = self._aim(n - 1) + 360 * ease(t / max(self.seconds - 0.3, 1.0))
        else:
            a, b = self._aim(self.stage - 1), self._aim(self.stage)
            deg = a + (b - a) * ease(t / 0.8) - 1.0 * t      # 이전 단계 각도에서 돌아 들어온 뒤 천천히 흐른다
        angle = math.radians(deg)
        if self.hook:
            return self.relief.draw(self.h, angle, (), set())
        at = (REVEAL_LAST if self.stage == n - 1 else 0.25) + self.cut
        k = ease((t - at) / 0.9)
        heights = {g: self.h[g] * (k if g in self.new else 1.0) for g in self.shown}
        lit = (self.new if len(self.new) <= 3 else set()) if self.stage < n else self.top3   # 여러 구가 한꺼번에 솟을 땐 강조 없이
        named = (self.shown - self.new) | (self.new if k > 0.5 else set())
        return self.relief.draw(heights, angle, lit, named)

    def frame(self, t: float, progress: float) -> Image.Image:
        if self.hook:
            fr = CardScene.frame(self, t, progress).convert("RGBA")
            m = self._map(t)
            y = 560 + self.q_big.height + 130 + (self.teaser.height + 20 if self.teaser is not None else 0)
            m = m.crop(m.getbbox())              # 그림의 빈 여백을 빼고 카드 아래 남는 자리에 맞춘다 (12-25: 기둥이 카드를 가림)
            k = min((W - 200) / 1080, (1570 - y) / 760)      # 돌면서 크기가 흔들리지 않게 고정 배율
            m = m.resize((int(m.width * k), int(m.height * k)), Image.LANCZOS)
            fr.alpha_composite(m, ((W - m.width) // 2, max(y, 1575 - m.height)))
            return fr.convert("RGB")
        fr = self._base(t).convert("RGBA")
        fr.paste(self.q_small, (0, 330), self.q_small)
        n = len(self.cards)
        alpha = self._map_alpha(t)
        if alpha > 0:
            m = self._map(t)
            fr.alpha_composite(m if alpha >= 1 else fx.faded(m, alpha), (0, self.MAP_Y))
        if self.stage < n:
            last = self.stage == n - 1
            fx.pop(fr, self.cards[self.stage], 440, t, REVEAL_LAST if last else 0.1, 0.45, 0.82)
        else:
            _put(fr, self.cta, 470, t, 0.2)
        fr.alpha_composite(self.note, (0, 1548))
        fr = fr.convert("RGB")
        if self.stage == n - 1:
            fr = fx.punch(fr, t, REVEAL_LAST, 440)
        return self._finish(fr, t, progress)


class TowerScene(CardScene):
    """3D 건물 특집: 아파트 한 동을 세우고 아래층부터 층 구간마다 가격 차이 색을 칠해 올라간다 (pipeline/tower.py).
    훅은 다 칠한 건물을 숫자 없이 보여 주고, 마무리에는 건물을 한 바퀴 돌린다."""
    TOWER_Y = 560
    LOW, MID, HIGH = (56, 132, 255), (164, 170, 180), (255, 140, 30)

    def __init__(self, f: dict, stage: int, narration: str, seconds: float, theme: str, site_title: str):
        super().__init__(f, stage, narration, seconds, theme, site_title)
        self.floors, self.pct = f["tower"]["floors"], f["tower"]["pct"]
        self.colors = [self._color(v) for v in self.pct]
        self.note = _sprite(TOWER_NOTE, font(26, False), self.th["muted"])
        self.tags = [self._tag(it, c) for it, c in zip(f["items"], self.colors)]

    def _color(self, v: float):
        k = min(1.0, (abs(v) / 5.5) ** 0.5)          # 작은 차이도 색이 구분되게
        end = self.LOW if v < 0 else self.HIGH
        return tuple(round(m + (e - m) * k) for m, e in zip(self.MID, end))

    def _tag(self, it: dict, color) -> Image.Image:
        """건물 옆 이름표: 층 구간과 값."""
        pr = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        w = int(max(pr.textlength(it["label"], font=font(32, False)), pr.textlength(it["value"], font=font(46)))) + 44
        img = Image.new("RGBA", (w, 104), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w - 1, 103), radius=18, fill=self.th["top"] + (225,), outline=color + (255,), width=3)
        d.text((22, 8), it["label"], font=font(32, False), fill=self.th["muted"])
        d.text((22, 44), it["value"], font=font(46), fill=color + (255,))
        return img

    def _angle(self, t: float) -> float:
        n = len(self.cards)
        if self.stage >= n:                  # 마무리: 한 바퀴
            return -40 + 7 * n + 360 * ease(t / max(self.seconds - 0.3, 1.0))
        return -40 + 7 * max(self.stage, 0) + 7 * ease(t / max(self.seconds, 1.0))      # 단계마다 조금씩 돌아 들어간다

    def _tower(self, t: float):
        n = len(self.cards)
        angle = math.radians(self._angle(t))
        if self.hook or self.stage >= n:
            return tower.draw(self.floors, self.colors, angle), n
        at = REVEAL_LAST if self.stage == n - 1 else 0.25
        k = ease((t - at) / 0.9)
        cols = [c if i <= self.stage else None for i, c in enumerate(self.colors)]
        if k <= 0:
            cols[self.stage] = None
        return tower.draw(self.floors, cols, angle, self.stage, k), self.stage + (1 if k > 0.6 else 0)

    def frame(self, t: float, progress: float) -> Image.Image:
        if self.hook:
            fr = CardScene.frame(self, t, progress).convert("RGBA")
            (m, _), _ = self._tower(t)
            y = 560 + self.q_big.height + 130 + (self.teaser.height + 30 if self.teaser is not None else 0)
            k = max(0.35, min(0.6, (1560 - y) / m.height))          # 미리보기 카드 아래 남는 자리에 맞춘다
            m = m.resize((int(m.width * k), int(m.height * k)), Image.LANCZOS)
            fr.alpha_composite(m, ((W - m.width) // 2 + int(86 * k), y))
            return fr.convert("RGB")
        fr = self._base(t).convert("RGBA")
        fr.paste(self.q_small, (0, 330), self.q_small)
        n = len(self.cards)
        (img, anchors), shown = self._tower(t)
        fr.alpha_composite(img, (0, self.TOWER_Y))
        d = ImageDraw.Draw(fr)
        y_prev = None
        for i in range(shown):               # 이름표: 아래층부터, 서로 겹치지 않게 위로 민다
            ax, ay = anchors[i][0], anchors[i][1] + self.TOWER_Y
            tag = self.tags[i]
            y = ay - tag.height / 2 if y_prev is None else min(ay - tag.height / 2, y_prev - tag.height - 10)
            y_prev = y
            x = min(max(ax + 70, 760), W - tag.width - 30)
            d.line([(ax + 4, ay), (x, y + tag.height / 2)], fill=self.colors[i] + (255,), width=4)
            d.ellipse((ax - 4, ay - 8, ax + 12, ay + 8), fill=self.colors[i] + (255,))
            fr.alpha_composite(tag if i == self.stage or self.stage >= n - 1 else fx.faded(tag, 0.72), (int(x), int(y)))
        if self.stage < n:
            fx.pop(fr, self.cards[self.stage], 420, t, REVEAL_LAST if self.stage == n - 1 else 0.1, 0.45, 0.82)
        else:
            _put(fr, self.cta, 470, t, 0.2)
        fr.alpha_composite(self.note, (0, 1548))
        fr = fr.convert("RGB")
        if self.stage == n - 1:
            fr = fx.punch(fr, t, REVEAL_LAST, 420)
        return self._finish(fr, t, progress)


def _drop(f: dict) -> int:
    """지도·퀴즈는 아래쪽까지 글자가 있어 야경을 낮게 깐다."""
    return 230 if f.get("map") or f.get("map3d") or f.get("tower") or f.get("quiz") or any(it.get("plan") for it in f["items"]) else 0


def _locator(gu: str, th) -> tuple[Image.Image, Image.Image]:
    """서울 지도에서 이번 구의 위치: (전체 윤곽, 이번 구만 칠한 층)."""
    from .timelapse3d import shapes
    sh, w, s = shapes(), 340, 2
    xs = [x for r in sh.values() for x, _ in r]
    ys = [y for r in sh.values() for _, y in r]
    k = w / (max(xs) - min(xs)) * s
    size = (w * s + 8, int((max(ys) - min(ys)) * k) + 8)
    out = []
    for only in (None, gu):
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for g, ring in sh.items():
            if only and g != only:
                continue
            pts = [((x - min(xs)) * k + 4, (y - min(ys)) * k + 4) for x, y in ring]
            d.polygon(pts, fill=_rgb(th["accent"]) + (255,) if only else (148, 163, 184, 110),
                      outline=(255, 255, 255, 255) if only else (15, 23, 42, 255), width=4)
        out.append(im.resize((size[0] // s, size[1] // s), Image.LANCZOS))
    return out[0], out[1]


def _backdrop(conn, f: dict, slug: str, theme: str, work: Path, total: float):
    """움직이는 배경과 출처. 구별 편은 그 구의 사진, 서울 전체 주제는 절반은 무료 스톡 영상·절반은 직접 그린 야경.
    (12-25 운영자 의견으로 지도·3D·퀴즈 편도 실사를 쓴다 — 예전엔 늘 그린 야경.)
    자료를 못 받으면 야경으로 대신한다. (배경, 종류, 설명란 출처, 화면 출처)"""
    th = THEMES[theme]
    seed = int(hashlib.sha256(slug.encode()).hexdigest()[:8], 16)
    try:
        if f["topic"].startswith("gu_"):
            path, short, full = assets.region_photo(conn, None, SEOUL[f["topic"][3:]][0], work)
            im = load_photo(path, th)
            if im is not None:
                return fx.PhotoBackdrop(im, total), "photo", full, short
        elif f.get("photo_region"):       # 수도권 편: 대표 지역 사진 (없으면 아래 야경)
            path, short, full = assets.region_photo(conn, None, f["photo_region"], work)
            im = load_photo(path, th)
            if im is not None:
                return fx.PhotoBackdrop(im, total), "photo", full, short
        if not f["topic"].startswith("gu_"):       # 12-25 운영자 의견: 쓸 수 있는 사진·영상 자료는 최대한 넣는다 (예전엔 절반만 영상, 절반은 그린 야경)
            path, short, full = assets.stock_clip(conn, slug, work)
            clip = load_clip(path)
            if clip is not None:
                return fx.ClipBackdrop(clip), "clip", full, short
            # 영상을 못 받으면 아파트가 보이는 서울 사진. 답(상위 3곳)이 되는 구는 피한다
            names = " ".join(it["label"] for it in f["items"][-3:])
            pool = [g for g in PHOTO_REGIONS if g not in names]
            path, short, full = assets.region_photo(conn, None, pool[seed % len(pool)], work)
            im = load_photo(path, th)
            if im is not None:
                return fx.PhotoBackdrop(im, total), "photo", full, short
    except Exception as e:      # 배경 때문에 영상 제작이 멈추지 않게
        print(f"[curiosity] 배경 자료 건너뜀: {type(e).__name__}")
    return fx.Skyline(_gradient(th), seed, th["accent"], _drop(f)), "skyline", None, None


def _place(label: str) -> str | None:
    """서울 밖 편의 카드 이름 → 사진 이름. '성남시 분당구'→성남시, '경기 과천시 원문동'→과천시, '인천 서구'→인천.
    인천·부산의 '서구/중구'가 서울의 구 사진과 섞이지 않게 앞쪽 시 이름만 쓴다."""
    if label.startswith("서울"):
        return PHOTO_REGIONS[0]
    words = [w for w in label.split() if w not in ("경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주")]
    return words[0] if words else None


def _stage_region(f: dict, stage: int) -> str | None:
    """이 장면이 말하는 서울의 구 (사진을 고를 때 쓴다). 여러 구가 함께 나오면 대본이 이름을 부르는 구."""
    if not 0 <= stage < len(f["items"]) or f["topic"].startswith("gu_") or f.get("quiz"):
        return None
    it = f["items"][stage]
    if f["topic"] in NATION_TOPICS:
        return _place(it["label"])
    if it.get("new"):
        return next((g for g in it["new"] if g in it["say"]), None)
    hit = next((g for g in SEOUL_GU if it["label"].startswith(g)), None)
    if hit:
        return hit
    said = [(it["say"].find(g), g) for g in SEOUL_GU if g in it["say"]]      # 단지 순위 편: '5위, 성동구 ○○' 의 구
    return min(said)[1] if said else None


def _stage_photo(conn, f: dict, stage: int, theme: str, secs: float, work: Path):
    """장면별 실제 사진 배경: (배경, 화면 출처, 설명란 출처) 또는 None. 사진 때문에 영상 제작이 멈추지 않게 한다."""
    region = _stage_region(f, stage)
    if not region:
        return None
    try:
        path, short, full = assets.region_photo(conn, None, region, work)
        if path is None:
            return None
        with Image.open(path) as im:
            im.load()
            cut = min(1.5, secs * 0.34) if f.get("map3d") or f["items"][stage].get("plan") else 0.0
            start = REVEAL_LAST if stage == len(f["items"]) - 1 else 0.0
            return fx.StagePhoto(im, THEMES[theme]["top"], secs, cut, start), f"{region} {short}", f"{region} {full}"
    except Exception as e:
        print(f"[curiosity] {region} 사진 건너뜀: {type(e).__name__}")
        return None


def _city_photos(conn, f: dict, slug: str, work: Path) -> list:
    """서울 여러 곳의 사진 [(그림, 화면 출처, 설명란 출처)]. 답(상위 3곳)이 되는 구는 뺀다. 구별 편은 빈 목록.
    서울 밖 편은 수도권 도시들, 5대 광역시 편은 그 다섯 도시(질문에서 모두 부르므로 답이 드러나지 않는다)."""
    if f["topic"].startswith("gu_"):
        return []
    names = " ".join(it["label"] for it in f["items"][-3:])
    pool = [g for g in PHOTO_REGIONS if g not in names]
    if f["topic"] == "metro_dong":
        pool = METRO_PHOTOS
    elif f["topic"] in NATION_TOPICS:
        pool = [g for g in CAPITAL_PHOTOS if not any(g in it["label"] for it in f["items"])]
    k = int(hashlib.sha256(slug.encode()).hexdigest()[:8], 16) % len(pool)
    out = []
    for g in (pool[k:] + pool[:k])[:6]:
        try:
            path, short, full = assets.region_photo(conn, None, g, work)
            if path is not None:
                with Image.open(path) as im:
                    out.append((im.convert("RGB"), f"{g} {short}", f"{g} {full}"))
        except Exception as e:
            print(f"[curiosity] {g} 사진 건너뜀: {type(e).__name__}")
    return out


def scene_for(f: dict, stage: int, *a):
    items = f["items"]
    planned = (all(it.get("plan") for it in items) if stage < 0       # 구별 편의 훅은 위치 지도를 쓴다
               else stage < len(items) and bool(items[stage].get("plan")))
    cls = TowerScene if f.get("tower") else Map3DScene if f.get("map3d") else MapScene if f.get("map") else QuizScene if f.get("quiz") else PlanScene if planned else CardScene
    return cls(f, stage, *a)


def _spoken(text: str) -> str:
    """기호를 읽기 쉬운 말로 (자막은 그대로): '7~9월' → '7월부터 9월', '㎡' → '제곱미터'."""
    return re.sub(r"(\d+)~(\d+)(년|월)", r"\1\3부터 \2\3", text).replace("㎡", "제곱미터")


def produce(conn, cfg, topic: str, end_ym: str, out_dir: Path) -> str:
    """한 편을 렌더해 videos 에 'rendered'로 넣는다 (업로드는 기존 흐름). slug 반환."""
    from . import db, render, tts
    f = facts_for(conn, topic, end_ym)
    if not f:
        raise ValueError(f"{topic}: 자료 부족")
    f["topic"] = topic
    site = cfg["site"]
    sc = script(f, f"{site['base_url']}/")
    slug = slug_for(topic, end_ym)
    problems = check(f, sc, cfg["quality"]["banned_phrases"])
    if problems:
        db.log_rejection(conn, "video:" + slug, problems)
        raise ValueError("; ".join(problems[:3]))
    s = cfg["shorts"]
    theme = ["midnight", "ember", "forest"][(TOPICS + GU_TOPICS).index(topic) % 3]
    lines = [f["intro"]] + [it["say"] for it in f["items"]] + [f["outro"]]
    work = out_dir / f"_{slug}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        parts, total = [], 0.0
        for i, text in enumerate(lines):
            audio = work / f"{i}.mp3"
            secs = tts.speak(_spoken(text), audio, s["tts_provider"], s["voice"], s.get("tail_silence", 0.0)) + 0.35
            if 1 <= i <= len(f["items"]):        # 가격 퀴즈 문제 장면: 말이 끝난 뒤 카운트다운 (소리 없음)
                secs += f["items"][i - 1].get("pause", 0.0)
            parts.append((text, audio, secs))
            total += secs
        if total > s["max_seconds"]:
            raise ValueError(f"영상 길이 {total:.1f}초 > {s['max_seconds']}초")
        segs, offset = [], 0.0
        back, kind, credit, credit_short = _backdrop(conn, f, slug, theme, work, total)
        credits, shots = [], 0
        city = _city_photos(conn, f, slug, work)
        for i, (text, audio, secs) in enumerate(parts):
            scene = scene_for(f, i - 1, text, secs, theme, site["title"])
            scene.backdrop, scene.t0, on_screen = back, offset, credit_short
            shot = _stage_photo(conn, f, i - 1, theme, secs, work)
            if not shot and len(city) > 1 and i == 0:            # 첫 화면: 여러 동네 사진이 빠르게 바뀐다
                use = city[:min(len(city), int(secs // fx.Montage.EVERY) + 1)]
                shot = (fx.Montage([c[0] for c in use], THEMES[theme]["top"]), "사진 출처는 설명란에 적었습니다", "\n".join(c[2] for c in use))
            elif not shot and f["topic"] in NATION_TOPICS and 0 < i <= len(f["items"]):     # 사진이 없는 도시: 다른 도시 사진을 붙이지 않는다
                shot = (fx.Skyline(_gradient(THEMES[theme]), i, THEMES[theme]["accent"], _drop(f)), None, "")
            elif not shot and city and (kind != "clip" or f["topic"] in NATION_TOPICS):            # 구가 정해지지 않은 장면: 장면마다 다른 사진
                c = city[i % len(city)]
                shot = (fx.StagePhoto(c[0], THEMES[theme]["top"], secs), c[1], c[2])
            if shot:
                scene.backdrop, scene.t0, on_screen = shot[0], 0.0, shot[1]
                scene.cut = getattr(shot[0], "cut", 0.0)
                shots += bool(shot[2])
                credits += [c for c in shot[2].split("\n") if c and c not in credits]
            elif credit and credit not in credits:
                credits.append(credit)
            scene.cap_at = tts.cue_times(scene.caps, audio, _spoken) or scene.cap_at   # 자막을 실제 말소리에 맞춤
            if on_screen:
                ImageDraw.Draw(scene.bg).text((60, H - 110), on_screen[:60], font=font(26, False),
                                              fill=THEMES[theme]["muted"])
            if i == 0:
                scene.frame(secs - 0.1, 0.0).save(out_dir / f"{slug}.jpg", quality=90)
            seg = work / f"{i}.mp4"
            render_scene(scene, audio, seg, offset, total, fx.sfx_track(scene.events(), secs, work / f"{i}.wav"))
            segs.append(seg)
            offset += secs
        render.concat(segs, out_dir / f"{slug}.mp4")
    finally:
        if hasattr(locals().get("back"), "close"):
            back.close()        # 배경 클립을 읽던 ffmpeg 를 끝내야 작업 폴더를 지울 수 있다
        shutil.rmtree(work, ignore_errors=True)
    ts = db.now_iso()
    conn.execute(
        """INSERT OR REPLACE INTO videos (slug, title, description, tags, seconds, status,
               created_at, updated_at, variant) VALUES (?, ?, ?, ?, ?, 'rendered', ?, ?, ?)""",
        (slug, sc["title"], sc["description"] + ("\n\n" + "\n".join(credits) if credits else ""), json.dumps(sc["tags"], ensure_ascii=False), round(total, 1), ts, ts,
         json.dumps({"format": "curiosity", "topic": topic, "fx": "v2", "backdrop": kind, "photos": shots,
                     "plan": any(it.get("plan") for it in f["items"]), "map3d": bool(f.get("map3d")), "tower": bool(f.get("tower"))}, ensure_ascii=False)))
    conn.commit()
    return slug


GU_STREAK = 2   # 12-27: 구별 편 2편 → 서울 전체 주제 1편 (구별 편 YouTube 997·955·951회 vs 같은 기간 서울 전체 v2 97·607·387회)


def topic_order(conn) -> list[str]:
    """서울 전체 주제와 구별 편을 섞어: 최근 특집이 구별 편 GU_STREAK편 연속이면 서울 전체 주제를 앞에, 아니면 구별 편을 앞에.
    구별 편은 '10억으로 몇 평'의 이어지는 편이라 서울 전체 편(money_area)이 나간 뒤부터."""
    city, gu = _order(conn, TOPICS), _order(conn, GU_TOPICS)
    recent = [r[0] for r in conn.execute(
        "SELECT slug FROM videos WHERE slug LIKE 'seoul-q-%' ORDER BY created_at DESC LIMIT ?", (GU_STREAK,))]
    started = conn.execute("SELECT 1 FROM videos WHERE slug LIKE 'seoul-q-money-area-%'").fetchone()
    streak = len(recent) == GU_STREAK and all(s.startswith("seoul-q-gu-") for s in recent)
    return gu + city if started and not streak else city + gu


def _order(conn, topics: list[str]) -> list[str]:
    """한 번도 안 만든 주제 먼저(TOPICS 순서), 그다음 가장 오래전에 만든 주제 순.
    슬러그에 기간(end_ym)이 들어가 달이 바뀌면 모든 주제가 '안 만든 것'이 되므로,
    기간과 관계없이 주제별 마지막 제작 시각으로 돌아가며 고른다 (12-02: 1억 특집이 이틀 만에 반복된 문제)."""
    last: dict[str, str] = {}
    for slug, at in conn.execute("SELECT slug, created_at FROM videos WHERE slug LIKE 'seoul-q-%'"):
        for t in topics:
            if slug.startswith(f"seoul-q-{t.replace('_', '-')}-") and slug[len(f"seoul-q-{t.replace('_', '-')}-"):].isdigit():
                last[t] = max(last.get(t, ""), at or "")
    return sorted(topics, key=lambda t: (t in last, last.get(t, ""), topics.index(t)))


def produce_due(conn, cfg, out_dir: Path, today: date | None = None, fill_gap: bool = False) -> str | None:
    """마지막 특집에서 curiosity_every_days 일이 지났으면 아직 안 만든 다음 주제 한 편. 만들 게 없으면 None.
    자료가 부족한 주제(예: 거래가 적은 달의 '1억 이하')는 건너뛰고 다음 주제로 간다.
    fill_gap=True(그날 만들 구 리포트 숏폼이 없는 날)면 간격과 관계없이 하루 한 편까지 만든다 —
    12-07: 9·10월분 구 리포트 영상이 다 나가고 11월분은 15일부터라 숏폼 0편인 날이 생김."""
    every = int(cfg["shorts"].get("curiosity_every_days", 0) or 0)
    if every <= 0:
        return None
    last = conn.execute("SELECT MAX(created_at) FROM videos WHERE slug LIKE 'seoul-q-%'").fetchone()[0]
    gap = 1 if fill_gap else every
    # 간격은 한국 날짜로 센다. 시간으로 세면(예전: 22시간) 전날 실행이 늦게(08:00) 돌고 오늘 실행이 일찍(02:00)
    # 돌 때 특집이 빠짐(12-23 숏츠 0편). 하루 두 번 all 실행은 워크플로 gate가 막는다
    if last:
        kst = timezone(timedelta(hours=9))
        last_day = datetime.fromisoformat(last).astimezone(kst).date()
        if (datetime.now(kst).date() - last_day).days < gap:
            return None
    end = default_end(today)
    made = {r[0] for r in conn.execute("SELECT slug FROM videos WHERE slug LIKE 'seoul-q-%'")}
    for topic in topic_order(conn):
        if slug_for(topic, end) in made:
            continue
        if topic in NATION_TOPICS:
            from . import nation
            nation.ensure(cfg, end, _period(end)[0], log=print)
        if topic in RENT_TOPICS:
            from . import rent
            rent.ensure(conn, cfg, end, _period(end)[0], log=print)
        if not facts_for(conn, topic, end):
            continue
        try:
            return produce(conn, cfg, topic, end, out_dir)
        except ValueError as e:      # 길이 초과·숫자 검사 실패: 이 주제는 건너뛰고 다음 주제 (12-07 가격 퀴즈 추가 때)
            print(f"[curiosity] {topic} 건너뜀: {e}")
    return None


def main():
    from . import db
    from .config import load_config as load
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", default=TOPICS[0], choices=TOPICS + GU_TOPICS)
    ap.add_argument("--end", default=None)
    ap.add_argument("--out", default="out")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--frames", default="", help="장면 번호:초 (예: -1:2,2:3,5:4) 프레임 PNG만 저장")
    a = ap.parse_args()
    conn = db.connect()
    end = a.end or default_end()
    if a.list:
        for t in TOPICS + GU_TOPICS:
            f = facts_for(conn, t, end)
            print(t, json.dumps(f, ensure_ascii=False, indent=1) if f else "자료 부족")
        return
    if a.frames:
        f = dict(facts_for(conn, a.topic, end), topic=a.topic)
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        for spec in a.frames.split(","):
            st, sec = spec.split(":")
            sc = scene_for(f, int(st), "자막 미리보기 문장입니다", 4.0, "midnight", "실거래가 리포트")
            p = out / f"{a.topic}_{st}.png"
            sc.frame(float(sec), 0.5).save(p)
            print(p)
        return
    cfg = load()
    print(produce(conn, cfg, a.topic, end, Path(a.out)))


if __name__ == "__main__":
    main()
