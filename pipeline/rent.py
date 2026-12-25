"""서울 아파트 전월세 실거래를 특집용으로만 모아 구별 집계(전세가율·전세 평당가·월세 비중)를 만든다 (12-25 운영자 요청).

매매 수집(collect.py → trades 표)과 섞지 않고, nation.py 처럼 특집 기간(최근 3개월)이 바뀔 때 한 번만 모아
data/rent_gu.json 에 구별 값만 저장한다 (25개 구 × 3개월, 쪽 나눔 포함 100회 안팎, 하루 한도 10,000회).

- 전세 = 월세가 0인 계약. '갱신'으로 신고된 계약은 예전 값에 묶여 있어 모두 뺀다.
- 전세가율 = 같은 단지·같은 전용면적에서 같은 기간에 전세와 매매가 모두 있었던 집들의 (전세 중간값 ÷ 매매 중간값)의 구별 중간값.

  python -m pipeline.rent --end 202610      # DATA_GO_KR_KEY 가 있을 때만 동작
"""
import argparse
import json
import os
import statistics
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone

import requests

from . import collect
from .analyze import PYEONG
from .config import DATA_DIR
from .regions import SEOUL

FILE = DATA_DIR / "rent_gu.json"
BIG_MIN = 50
RENTAL_MIN, RENTAL_SHARE = 30, 0.95      # 새 계약이 이만큼 넘고 거의 모두 월세인 단지 = 임대 전용 건물(기업형 임대·행복주택 등) → 뺀다
RULE = 2                # 제외 기준이 바뀌면 올린다 (옛 기준으로 만든 파일은 다시 모은다)
BIG_SHARE = 0.2         # 한 단지가 그 구 새 계약의 이 비율을 넘으면 임대 단지 일괄 입주 등으로 보고 뺀다 (12-25 중랑구 월세 비중 86.5%)


def parse_items(xml_text: str, sgg_cd: str) -> tuple[list[dict], int]:
    """전월세 응답 → [{sgg_cd, umd, apt_name, area, deal_ym, deposit, monthly, renewal}], 전체 건수."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise collect.CollectError("XML 파싱 실패") from e
    auth = root.find(".//returnAuthMsg")
    if auth is not None:
        raise collect.CollectError(f"API 인증 오류: {auth.text}")
    code = (root.findtext(".//resultCode") or "").strip()
    if code not in ("000", "00", ""):
        raise collect.CollectError(f"API 오류 {code}: {root.findtext('.//resultMsg')}")
    rows = []
    for it in root.iter("item"):
        def g(tag):
            return (it.findtext(tag) or "").strip()
        y, m = collect._int(g("dealYear")), collect._int(g("dealMonth"))
        deposit, monthly, area, name = collect._int(g("deposit")), collect._int(g("monthlyRent"), 0), g("excluUseAr"), g("aptNm")
        if not (y and m and deposit is not None and area and name):
            continue
        rows.append({"sgg_cd": sgg_cd, "umd": g("umdNm"), "apt_name": name, "area": float(area),
                     "deal_ym": f"{y:04d}{m:02d}", "deposit": deposit, "monthly": monthly, "renewal": g("contractType") == "갱신"})
    return rows, collect._int(root.findtext(".//totalCount") or "0", 0)


def _home(sgg, umd, apt, area):
    return sgg, umd, apt, round(area, 1)


def aggregate(rows: list[dict], sales: list, yms: list[str]) -> dict:
    """구별 집계. sales: curiosity._rows() 형식 (sgg_cd, umd, apt_name, area, price, ...)."""
    sold = defaultdict(list)
    for r in sales:
        sold[_home(r[0], r[1], r[2], r[3])].append(r[4])
    rows = [r for r in rows if r["deal_ym"] in yms]
    renewals = sum(r["renewal"] for r in rows)
    rows = [r for r in rows if not r["renewal"]]
    per_gu = Counter(r["sgg_cd"] for r in rows)
    per_apt = Counter((r["sgg_cd"], r["umd"], r["apt_name"]) for r in rows)
    per_apt_wolse = Counter((r["sgg_cd"], r["umd"], r["apt_name"]) for r in rows if r["monthly"])
    big = {k for k, n in per_apt.items() if (n >= BIG_MIN and n > per_gu[k[0]] * BIG_SHARE)
           or (n >= RENTAL_MIN and per_apt_wolse[k] >= n * RENTAL_SHARE)}
    ppp, wolse, homes = defaultdict(list), defaultdict(int), defaultdict(list)
    for r in rows:
        if (r["sgg_cd"], r["umd"], r["apt_name"]) in big:
            continue
        if r["monthly"]:
            wolse[r["sgg_cd"]] += 1
        elif r["deposit"] > 0:
            ppp[r["sgg_cd"]].append(r["deposit"] / r["area"] * PYEONG)
            homes[_home(r["sgg_cd"], r["umd"], r["apt_name"], r["area"])].append(r["deposit"])
    ratio = defaultdict(list)
    for k, v in homes.items():
        if k in sold:
            ratio[k[0]].append(statistics.median(v) / statistics.median(sold[k]) * 100)
    gus = {}
    for code, (name, _) in SEOUL.items():
        if ppp[code]:
            gus[name] = {"jeonse_n": len(ppp[code]), "wolse_n": wolse[code], "jeonse_ppp": round(statistics.median(ppp[code]), 1),
                         "ratio": round(statistics.median(ratio[code]), 2) if ratio[code] else None, "ratio_homes": len(ratio[code])}
    # 점검용: 구마다 계약이 가장 많은 단지 (뺀 단지는 excluded)
    top = {}
    for (code, umd, apt), n in per_apt.most_common():
        top.setdefault(SEOUL[code][0], []).append([f"{umd} {apt}", n, per_apt_wolse[(code, umd, apt)], round(n / per_gu[code] * 100, 1)])
    return {"rule": RULE, "gus": gus, "top_complexes": {g: v[:3] for g, v in top.items()},
            "excluded": [f"{SEOUL[c][0]} {u} {a} {per_apt[(c, u, a)]}건" for c, u, a in sorted(big)],
            "contracts": sum(len(v) for v in ppp.values()) + sum(wolse.values()), "renewals": renewals}


def load(end_ym: str) -> dict | None:
    if not FILE.exists():
        return None
    data = json.loads(FILE.read_text(encoding="utf-8"))
    return data if data.get("end_ym") == end_ym and data.get("rule") == RULE else None


def ensure(conn, cfg: dict, end_ym: str, yms: list[str], log=print) -> dict | None:
    """그 기간 집계가 있으면 그대로, 없으면 모은다. 키가 없거나 한 요청이라도 실패하면 None (다음 실행이 다시 시도)."""
    have = load(end_ym)
    if have or not os.environ.get("DATA_GO_KR_KEY"):
        return have
    from .curiosity import _rows
    s, rows, t0 = requests.Session(), [], time.time()
    for code in SEOUL:
        for ym in yms:
            try:
                rows += collect.fetch_month(cfg["collect"]["endpoint_rent"], code, ym, session=s, parse=parse_items)
            except collect.CollectError as e:       # 구 하나가 비면 순위가 틀리므로 저장하지 않는다
                log(f"  전월세 수집 실패 {code}/{ym}: {str(e)[:80]}")
                return None
    data = aggregate(rows, _rows(conn, yms), yms)
    if len(data["gus"]) < len(SEOUL):
        log(f"  전월세 집계에 구가 모자람 ({len(data['gus'])}개) → 저장하지 않음")
        return None
    data.update(end_ym=end_ym, months=yms, collected_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    FILE.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    log(f"  전월세 수집 {time.time() - t0:.0f}초: 새 계약 {data['contracts']:,}건, 갱신 {data['renewals']:,}건 제외")
    return data


def main():
    from . import db
    from .config import DB_PATH, load_config
    from .curiosity import _period
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", required=True)
    a = ap.parse_args()
    d = ensure(db.connect(DB_PATH), load_config(), a.end, _period(a.end)[0])
    print("자료 없음" if d is None else json.dumps(d, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
