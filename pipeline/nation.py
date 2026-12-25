"""서울 밖(경기·인천·광역시·세종) 아파트 매매 실거래를 특집용으로만 모아 동별 평당 중위가를 만든다.

서울 수집(collect.py → trades 표)과 섞지 않는다. 매일 수집하지 않고, 서울 밖 주제의 특집을 만들 차례이고
data/nation_dong.json 이 그 기간(최근 3개월)이 아닐 때만 한 번 모은다 (약 100개 코드 × 3개월 ≈ 300회 호출,
매매 상세 API 하루 한도 10,000회).

  python -m pipeline.nation --end 202609      # DATA_GO_KR_KEY 가 있을 때만 동작
"""
import argparse
import json
import os
import statistics
import time
from collections import defaultdict
from datetime import datetime, timezone

import requests

from . import collect
from .analyze import PYEONG
from .config import DATA_DIR
from .regions import NATION

FILE = DATA_DIR / "nation_dong.json"
MIN_KEEP = 5            # 파일 크기를 줄이려고 3개월 거래 5건 미만인 동은 저장하지 않는다


def load(end_ym: str) -> dict | None:
    if not FILE.exists():
        return None
    data = json.loads(FILE.read_text(encoding="utf-8"))
    if data.get("end_ym") != end_ym:
        return None
    # 코드 목록(regions.NATION)이 바뀌었으면(행정구역 개편 반영) 같은 기간이라도 다시 모은다
    if set(data.get("codes_with_data", []) + data.get("codes_empty", [])) != {c for c, _, _ in NATION}:
        return None
    if "areas" not in data:       # 시·구 단위 집계(12-25 추가, 수도권 비교 특집용)가 없는 옛 파일은 다시 모은다
        return None
    return data


def aggregate(rows_by_code: dict, yms: list[str]) -> dict:
    """{code: [row,...]} → 동별 평당 중위가. 같은 거래가 두 코드로 잡히면(행정구역 개편 후보 코드) 한 번만 센다."""
    names = {c: (s, n) for c, s, n in NATION}
    seen, per = set(), defaultdict(list)
    area_ppp, area_84 = defaultdict(list), defaultdict(list)       # 시·구 단위: 평당가, 국민평형(전용 80~86㎡) 거래가
    empty, with_data = [], []
    from collections import Counter
    bulk = Counter((r["apt_name"], r["deal_date"]) for rows in rows_by_code.values() for r in rows
                   if r.get("dealing_type") == "직거래")
    for code, rows in rows_by_code.items():
        (with_data if rows else empty).append(code)
        # 일괄 매각(같은 단지·같은 날 직거래 5건 이상)은 시장 거래가 아니므로 뺀다 (curiosity.BULK와 같은 기준)
        rows = [r for r in rows if not (r.get("dealing_type") == "직거래" and bulk[(r["apt_name"], r["deal_date"])] >= 5)]
        sido, name = names.get(code, ("?", code))
        for r in rows:
            if r["canceled"] or r["deal_ym"] not in yms:
                continue
            key = (sido, name.split()[0], r["umd"], r["apt_name"], r["area"], r["floor"], r["deal_date"], r["price"])
            if key in seen:
                continue
            seen.add(key)
            per[(sido, name, r["umd"])].append(r["price"] / r["area"] * PYEONG)
            area_ppp[(sido, name)].append(r["price"] / r["area"] * PYEONG)
            if 80.0 <= r["area"] <= 86.0:
                area_84[(sido, name)].append(r["price"])
    dongs = [{"sido": s, "name": n, "umd": u, "ppp": round(statistics.median(v)), "n": len(v)}
             for (s, n, u), v in per.items() if len(v) >= MIN_KEEP]
    dongs.sort(key=lambda d: -d["ppp"])
    areas = [{"sido": s, "name": n, "ppp": round(statistics.median(v)), "n": len(v),
              "p84": round(statistics.median(area_84[(s, n)])) if area_84[(s, n)] else None, "n84": len(area_84[(s, n)])}
             for (s, n), v in area_ppp.items() if len(v) >= MIN_KEEP]
    areas.sort(key=lambda d: -d["ppp"])
    return {"areas": areas, "dongs": dongs, "trades": len(seen), "codes_with_data": sorted(with_data), "codes_empty": sorted(empty)}


def collect_nation(cfg: dict, end_ym: str, yms: list[str], log=print) -> dict | None:
    """키가 없으면 None. 일부 코드가 실패해도 나머지로 만든다 (실패 코드는 기록)."""
    if not os.environ.get("DATA_GO_KR_KEY"):
        return None
    endpoint = cfg["collect"]["endpoint"]
    s = requests.Session()
    rows_by_code, failed = {}, []
    t0 = time.time()
    for code, _, _ in NATION:
        got = []
        for ym in yms:
            try:
                got += collect.fetch_month(endpoint, code, ym, session=s)
            except collect.CollectError as e:
                failed.append(f"{code}/{ym}: {str(e)[:60]}")
        rows_by_code[code] = got
    if len(failed) > len(NATION):          # 절반 넘게 실패하면 포털 장애로 보고 파일을 만들지 않는다
        log(f"  서울 밖 수집 실패가 많아 중단 ({len(failed)}건): {failed[:3]}")
        return None
    data = aggregate(rows_by_code, yms)
    data.update(end_ym=end_ym, months=yms, failed=failed[:20],
                collected_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    FILE.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    log(f"  서울 밖 수집 {len(NATION)}개 코드 {time.time() - t0:.0f}초: 거래 {data['trades']:,}건, "
        f"동 {len(data['dongs'])}곳, 거래 없는 코드 {len(data['codes_empty'])}개 {data['codes_empty'][:12]}, "
        f"실패 {len(failed)}")
    return data


def ensure(cfg: dict, end_ym: str, yms: list[str], log=print) -> dict | None:
    return load(end_ym) or collect_nation(cfg, end_ym, yms, log)


def main():
    from .config import load_config
    from .curiosity import _period
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", required=True)
    a = ap.parse_args()
    d = ensure(load_config(), a.end, _period(a.end)[0])
    print("키 없음" if d is None else json.dumps(d["dongs"][:10], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
