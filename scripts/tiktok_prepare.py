"""TikTok 업로드 대기열 준비 (이 PC에서 예약 작업이 실행).

1) git pull 로 최신 DB를 받고
2) 최근 N일 영상 중 아직 TikTok에 올리지 않았고 GitHub Pages에 파일이 있는 것을 골라
3) tiktok_upload/ 에 mp4를 내려받고 queue.json 에 캡션과 함께 적는다.

올린 뒤에는  python scripts/tiktok_prepare.py --done <slug>  로 기록한다 (tiktok_upload/posted.json).
"""
import json
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tiktok_upload"
POSTED = OUT / "posted.json"
BASE = "https://silgeorae-report.github.io"
# 한 번에 한 편만 (하루 08:10·19:10 두 번 실행). 같은 시각에 2~4편을 올리면 한 편만 노출되고
# 나머지는 0회였다 (11-24 4편 중 1편, 11-27·11-28 2편 중 1편 — 11-29 성과 평가)
MAX_PER_DAY = 1
DAYS_BACK = 3
# 구 리포트(지역) 영상은 TikTok에 올리지 않는다 (12-11 결정, 측정 12-25).
# 12-02 이후 TikTok 구 리포트 8편 중 7편 0회·1편 9회 vs 같은 기간 특집 6편 중 5편 83~357회.
# 0회 영상을 계속 올리면 계정 반응률만 떨어뜨린다. 되돌리려면 True.
TIKTOK_REGIONAL = False


def caption(title: str, tags: list[str]) -> str:
    title = title.replace("#Shorts", "").strip()
    hashtags = " ".join("#" + t.replace(" ", "") for t in tags[:5])
    return (f"{title} — 국토교통부 공개 자료로 만든 통계 정리이며 투자 권유가 아닙니다. "
            f"여러분이 아는 단지도 나왔나요? 댓글로 알려 주세요. {hashtags} #실거래가")


def load_posted() -> dict:
    return json.loads(POSTED.read_text(encoding="utf-8")) if POSTED.exists() else {}


def _kind(slug: str) -> str:
    """기간을 뗀 영상 종류. seoul-q-budget-1-202610 → seoul-q-budget-1, seoul-3d-202610 → seoul-3d."""
    import re
    return re.sub(r"-\d{4}(-\d{2}|\d{2})$", "", slug)


def _priority(row) -> int:
    """하루 2편뿐인 TikTok에서 특집(호기심·3D 타임랩스)이 매일 4~6편 나오는 지역 리포트에 밀려 영영 안 올라가던 문제(12-03) 해결.
    특집은 YouTube에서 채널 중앙값보다 높게 나온다(1억 특집 4.6배, 3D 1.7배)."""
    try:
        fmt = json.loads(row["variant"] or "{}").get("format")
    except (ValueError, TypeError):
        fmt = None
    return 0 if fmt in ("curiosity", "timelapse3d", "map") else 1


def _eligible(row) -> bool:
    return TIKTOK_REGIONAL or _priority(row) == 0


def main():
    OUT.mkdir(exist_ok=True)
    posted = load_posted()
    if len(sys.argv) == 3 and sys.argv[1] == "--done":
        posted[sys.argv[2]] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        POSTED.write_text(json.dumps(posted, ensure_ascii=False, indent=1), encoding="utf-8")
        (OUT / f"{sys.argv[2]}.mp4").unlink(missing_ok=True)
        print("기록 완료:", sys.argv[2])
        return
    if len(sys.argv) >= 2 and sys.argv[1] == "--list":
        # 올린 영상의 slug 와 제목 (TikTok 화면의 영상과 짝짓기용)
        conn = sqlite3.connect(ROOT / "data" / "pipeline.db")
        for slug in posted:
            row = conn.execute("SELECT title FROM videos WHERE slug = ?", (slug,)).fetchone()
            print(slug, "|", row[0] if row else "")
        return
    if len(sys.argv) >= 3 and sys.argv[1] == "--metrics":
        # 사용: --metrics slug=조회수[,좋아요[,댓글]] ...  → data/tiktok_metrics.json 에 날짜별로 쌓고 저장소에 올림
        path = ROOT / "data" / "tiktok_metrics.json"
        subprocess.run(["git", "-C", str(ROOT), "pull", "-q", "--rebase", "--autostash"], check=False)
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        for pair in sys.argv[2:]:
            slug, vals = pair.split("=", 1)
            nums = [int(x) for x in vals.split(",")] + [None, None]
            data.setdefault(slug, {})[day] = {"views": nums[0], "likes": nums[1], "comments": nums[2]}
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        git = ["git", "-C", str(ROOT), "-c", "user.name=pipeline-bot",
               "-c", "user.email=pipeline-bot@users.noreply.github.com"]
        subprocess.run(git + ["add", "data/tiktok_metrics.json"], check=False)
        subprocess.run(git + ["commit", "-q", "-m", f"data: tiktok metrics {day}"], check=False)
        subprocess.run(["git", "-C", str(ROOT), "push", "-q", "origin", "main"], check=False)
        print("성과 기록 완료:", len(sys.argv) - 2, "편")
        return

    subprocess.run(["git", "-C", str(ROOT), "pull", "-q", "--rebase", "--autostash"], check=False)
    conn = sqlite3.connect(ROOT / "data" / "pipeline.db")
    conn.row_factory = sqlite3.Row
    since = (datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)).strftime("%Y-%m-%d")
    rows = conn.execute("SELECT slug, title, tags, variant FROM videos WHERE created_at >= ? ORDER BY created_at DESC",
                        (since,)).fetchall()
    rows = sorted(rows, key=_priority)        # 특집 형식 먼저, 같은 순위 안에서는 최신순 (sorted는 안정 정렬)
    done_kinds = {_kind(s) for s in posted}
    queue = []
    for r in rows:
        if len(queue) >= MAX_PER_DAY:
            break
        if r["slug"] in posted or not _eligible(r):
            continue
        if _priority(r) == 0 and _kind(r["slug"]) in done_kinds:   # 같은 특집(기간만 다른 것)은 다시 앞세우지 않음
            continue
        url = f"{BASE}/media/{r['slug']}.mp4"
        resp = requests.get(url, timeout=60)
        if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("video"):
            continue
        path = OUT / f"{r['slug']}.mp4"
        path.write_bytes(resp.content)
        queue.append({"slug": r["slug"], "file": str(path),
                      "caption": caption(r["title"], json.loads(r["tags"] or "[]"))})
    (OUT / "queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(queue, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
