"""무엇을 쓸지 정하고(plan), 쓰고, 검수하고, 저장한다(produce)."""
import json
import re
from datetime import date

from . import analyze, db, qa
from .regions import get_group


def gu_slug(group_slug: str, gu_slug_: str, ym: str) -> str:
    return f"{group_slug}-{gu_slug_}-{ym[:4]}-{ym[4:]}"


def is_early(post, min_day: int) -> bool:
    """신고가 충분히 모이기 전(다음 달 min_day 일 전) 자료로 쓴 구 리포트인지."""
    if post is None:
        return False
    ym = json.loads(post["charts"])[0]["ym"]
    y, m = int(ym[:4]), int(ym[4:])
    ready = date(y + m // 12, m % 12 + 1, min_day)
    try:
        return date.fromisoformat(json.loads(post["facts_json"])["as_of"][:10]) < ready
    except (KeyError, ValueError):
        return False


def _num(text) -> float | None:
    m = re.search(r"-?\d[\d,]*\.?\d*", str(text or ""))
    return float(m.group().replace(",", "")) if m else None


def _won(text) -> float | None:
    """'14억 3,500만원' → 143500 (만원)."""
    m = re.fullmatch(r"(?:(\d[\d,]*)억)?\s*(?:(\d[\d,]*)만)?원", str(text or "").strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    return float((m.group(1) or "0").replace(",", "")) * 10000 + float((m.group(2) or "0").replace(",", ""))


def drift(old: dict, new: dict) -> list[str]:
    """이미 쓴 구 리포트의 숫자가 지금 자료와 '읽는 결론이 달라질 만큼' 벌어졌는지. 벌어진 항목 이름을 돌려준다.

    12-25 점검: 9·10월분 48편 중 30여 편이 해당 — 늦게 신고된 거래(10월분은 11-15에 84%만 모임)와
    일괄 매각(은평 9월 45건, 강서 36건, 도봉 10월 29건)이 원인. 은평 9월은 중위가 -18.7% → +2.3%로 뒤집힘."""
    out = []
    a, b = _num(old.get("trade_count")), _num(new.get("trade_count"))
    if a and b and abs(b - a) / a >= 0.15:
        out.append("거래 건수")
    a, b = _won(old.get("median_price")), _won(new.get("median_price"))
    if a and b and abs(b - a) / a >= 0.03:
        out.append("중위가")
    for key, gap, name in (("median_change", 2, "중위가 방향"), ("count_change", 10, "거래량 방향")):
        a, b = _num(old.get(key)), _num(new.get(key))
        if a is not None and b is not None and a * b < 0 and abs(a - b) > gap:
            out.append(name)
    if old.get("top_price") != new.get("top_price"):
        out.append("최고가")
    return out


def stale_jobs(conn, regions: dict, skip: set, as_of: str = "") -> list[dict]:
    """숫자가 벌어진 옛 구 리포트(모든 달)를 다시 쓸 작업으로. 많이 틀린 글부터."""
    jobs = []
    for post in conn.execute("SELECT * FROM posts WHERE kind = 'gu_monthly'").fetchall():
        if post["slug"] in skip or post["region_code"] not in regions:
            continue
        ym = json.loads(post["charts"])[0]["ym"]
        name = regions[post["region_code"]][0]
        m = analyze.gu_monthly(conn, post["region_code"], name, ym, as_of)
        if m is None:
            continue
        why = drift(json.loads(post["facts_json"]), m["facts"])
        if why:
            jobs.append({"kind": "gu_monthly", "slug": post["slug"], "sgg": post["region_code"], "gu": name,
                         "ym": ym, "count": m["trade_count"], "why": why, "rank": (-len(why), ym)})
    jobs.sort(key=lambda j: j["rank"])
    return jobs


def plan(conn, cfg, today: date) -> list[dict]:
    gname, gslug, regions = get_group(cfg["collect"]["regions"])
    g = cfg["generate"]
    cur = f"{today.year:04d}{today.month:02d}"
    jobs = []

    def status(slug: str, count: int) -> int | None:
        """None=건너뜀, 0=신규, 1=갱신."""
        post = db.get_post(conn, slug)
        if post is None:
            rejected = conn.execute("SELECT COUNT(*) FROM rejections WHERE slug = ?", (slug,)).fetchone()[0]
            return None if rejected >= 3 else 0
        if count >= post["trade_count"] * (1 + g["regenerate_growth"]):
            return 1
        return None

    # 1) 구별 월간 리포트: 지난달, 지지난달 (이번 달은 신고가 덜 들어와 제외)
    #    지난달도 신고 기한(계약 후 30일)이 막 시작된 월초에는 거래가 절반도 안 잡혀 '거래 급감'으로 잘못 읽힌다
    #    (12-01 노원 -55%) → 이번 달 prev_month_min_day 일부터 쓴다. 15일에도 약 16%가 덜 잡혀 '거래 감소'로 잘못
    #    읽혔다 (12-15, 10월분은 11-15에 84%·11-24에 97%가 모임) → 25일. 그 전에 쓴 글은 그날 새로 쓴다.
    min_day = g.get("prev_month_min_day", 25)
    yms = [analyze.prev_ym(cur, 2)]
    if today.day >= min_day:
        yms.insert(0, analyze.prev_ym(cur, 1))
    for ym in yms:
        for sgg, (name, slug_) in regions.items():
            n = len(analyze.gu_rows(conn, sgg, ym))   # 글의 trade_count와 같은 기준 (일괄 매각 제외)
            if n < 10:
                continue
            slug = gu_slug(gslug, slug_, ym)
            st = status(slug, n)
            if ym == analyze.prev_ym(cur, 1) and is_early(db.get_post(conn, slug), min_day):
                st = 0    # 신고가 덜 모였을 때 쓴 글은 새 글과 같은 순위로 다시 쓴다
            if st is not None:
                jobs.append({"kind": "gu_monthly", "slug": slug, "sgg": sgg, "gu": name, "ym": ym,
                             "count": n, "rank": (st * 2, ym != analyze.prev_ym(cur, 1), -n)})

    # 2) 단지 페이지: 최근 3개월 내 거래가 있고 거래가 충분한 단지
    since = analyze.prev_ym(cur, 3)
    for sgg, (name, _) in regions.items():
        for c in analyze.list_complexes(conn, sgg, g["min_trades_for_complex"], since):
            slug = analyze.complex_slug(sgg, c["key"])
            st = status(slug, c["count"])
            if st is not None:
                jobs.append({"kind": "complex", "slug": slug, "sgg": sgg, "gu": name, "key": c["key"],
                             "count": c["count"], "rank": (st * 2 + 1, False, -c["count"])})

    jobs.sort(key=lambda j: j["rank"])
    # 3) 숫자가 벌어진 옛 구 리포트: 실행마다 몇 편씩 자리를 떼어 다시 쓴다 (새 글에 밀려 영영 안 고쳐지지 않게).
    #    지난달분은 위 1)의 규칙(25일·거래 증가)이 맡는다.
    limit = g["max_new_posts_per_run"]
    stale = stale_jobs(conn, regions, {j["slug"] for j in jobs} | {
        gu_slug(gslug, s_, analyze.prev_ym(cur, 1)) for _, s_ in regions.values()})
    keep = min(len(stale), max(int(g.get("stale_refresh_per_run", 2)), limit - len(jobs)))
    return jobs[: limit - keep] + stale[:keep]


def build_material(conn, job: dict, as_of: str) -> dict | None:
    if job["kind"] == "gu_monthly":
        m = analyze.gu_monthly(conn, job["sgg"], job["gu"], job["ym"], as_of)
        if m:
            m["chart"] = {"type": "gu_trend", "sgg": job["sgg"], "gu": job["gu"], "ym": job["ym"]}
            m["chart_alt"] = f"{job['gu']} 월별 아파트 거래량과 중위 거래가 추이"
    else:
        m = analyze.complex_page(conn, job["sgg"], job["gu"], job["key"], as_of)
        if m:
            m["chart"] = {"type": "complex", "sgg": job["sgg"], "gu": job["gu"], "key": job["key"]}
            m["chart_alt"] = f"{m['facts']['apt']} 거래 시점별 실거래가 분포"
    return m


def produce(conn, cfg, writer, job: dict, as_of: str) -> tuple[bool, list[str]]:
    """글 한 편 생성. (성공 여부, 문제 목록) 반환. 검사·검수 지적을 피드백으로 주고 최대 2번 재작성한다."""
    m = build_material(conn, job, as_of)
    if m is None:
        return False, ["데이터 없음"]
    facts = m["facts"]
    feedback = None
    for _ in range(int(cfg["generate"].get("max_attempts", 3))):
        draft = writer.write(job["kind"], facts, feedback)
        problems = qa.check(job["kind"], draft, facts, cfg)
        if not problems:
            final = qa.render(draft, facts, m["tables"], f"/charts/{job['slug']}.png", m["chart_alt"])
            if cfg["generate"]["llm_review"]:
                verdict = writer.review(final["body_md"], facts)
                if not verdict["approved"]:
                    problems = ["2차 검수: " + i for i in verdict["issues"]] or ["2차 검수 반려"]
        if not problems:
            db.save_post(conn, {
                "slug": job["slug"], "kind": job["kind"], "region_code": job["sgg"],
                "title": final["title"], "description": final["description"],
                "body_md": final["body_md"], "tags": final["tags"], "facts": facts,
                "trade_count": m["trade_count"], "charts": [m["chart"]],
            })
            return True, []
        feedback = problems
    db.log_rejection(conn, job["slug"], problems)
    return False, problems
