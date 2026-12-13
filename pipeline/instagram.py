"""Instagram 릴스 게시. 토큰 종류에 따라 두 방식을 지원한다.

1) 비즈니스 포트폴리오의 시스템 사용자 토큰 (권장, 만료 없음) → graph.facebook.com
   GitHub Secrets: IG_ACCESS_TOKEN, IG_USER_ID (게시할 Instagram 계정 ID)
2) Instagram 로그인 토큰 ("IG"로 시작, 60일 만료) → graph.instagram.com
   GitHub Secrets: IG_ACCESS_TOKEN, IG_STATE_KEY. 갱신된 토큰은 공개 저장소에 그대로 둘 수 없으므로
   IG_STATE_KEY 로 암호화해 data/ig_state.enc 에 저장한다.

영상은 GitHub Pages(public/media/)에 먼저 배포된 뒤 그 URL로 게시한다 (Instagram이 URL에서 가져감).
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests

from .config import DATA_DIR

GRAPH = "https://graph.instagram.com"
FB_GRAPH = "https://graph.facebook.com"
STATE = DATA_DIR / "ig_state.enc"
REFRESH_AFTER = timedelta(days=3)  # 갱신은 발급 24시간 이후 가능, 60일 안에 해야 함


class InstagramError(RuntimeError):
    pass


def _clean(value: str) -> str:
    """Windows에서 등록한 비밀값의 끝 줄바꿈·BOM·따옴표를 없앤다 (str.strip은 BOM을 못 지움)."""
    return value.strip().strip("﻿").strip().strip("'\"").strip()


def _shape(tok: str) -> str:
    """토큰 값을 드러내지 않고 모양만 설명한다 (진단용)."""
    odd = sum(1 for ch in tok if not ch.isascii() or not ch.isalnum())
    return f"길이 {len(tok)}자, 영숫자 아닌 문자 {odd}개"


def _business_mode() -> bool:
    """시스템 사용자(페이스북 그래프) 토큰이면 True. Instagram 로그인 토큰은 'IG'로 시작한다."""
    tok = _clean(os.environ.get("IG_ACCESS_TOKEN", ""))
    return bool(tok) and not tok.startswith("IG") and bool(os.environ.get("IG_USER_ID", "").strip())


def configured() -> bool:
    if _business_mode():
        return True
    return bool(os.environ.get("IG_STATE_KEY")) and (STATE.exists() or bool(os.environ.get("IG_ACCESS_TOKEN")))


def _fernet():
    from cryptography.fernet import Fernet
    return Fernet(os.environ["IG_STATE_KEY"].encode())


def _load() -> dict:
    if STATE.exists():
        return json.loads(_fernet().decrypt(STATE.read_bytes()))
    return {"token": os.environ["IG_ACCESS_TOKEN"], "refreshed_at": "2000-01-01T00:00:00+00:00"}


def _save(state: dict):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_bytes(_fernet().encrypt(json.dumps(state).encode()))


def _err(r) -> str:
    try:
        e = r.json().get("error", {})
        # 공개 저장소의 DB에 들어가므로 계정·객체 ID(긴 숫자)는 가린다
        msg = re.sub(r"\d{8,}", "<ID>", e.get("message", ""))[:200]
        return f"HTTP {r.status_code} {e.get('type', '')} {e.get('code', '')}: {msg}"
    except ValueError:
        return f"HTTP {r.status_code}"


def token() -> str:
    """유효한 토큰을 반환하고, 오래됐으면 갱신해 암호화 저장한다."""
    state = _load()
    last = datetime.fromisoformat(state["refreshed_at"])
    if datetime.now(timezone.utc) - last > REFRESH_AFTER:
        r = requests.get(f"{GRAPH}/refresh_access_token", timeout=30,
                         params={"grant_type": "ig_refresh_token", "access_token": state["token"]})
        if r.status_code == 200:
            state = {"token": r.json()["access_token"],
                     "refreshed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
            _save(state)
        elif not STATE.exists():
            # 막 발급한 토큰(24시간 이내)은 갱신이 거절될 수 있음 → 그대로 저장하고 다음에 갱신
            state["refreshed_at"] = (datetime.now(timezone.utc) - REFRESH_AFTER + timedelta(days=1)).isoformat()
            _save(state)
        else:
            raise InstagramError(f"토큰 갱신 실패 ({_err(r)}). 토큰을 다시 발급해 IG_ACCESS_TOKEN을 갱신하고 data/ig_state.enc를 지우세요.")
    return state["token"]


def publish_reel(video_url: str, caption: str, wait_seconds: int = 600) -> str:
    if _business_mode():
        # Windows에서 등록한 비밀값에는 끝에 \r\n 이 붙을 수 있음
        graph, tok, ig_id = FB_GRAPH, _clean(os.environ["IG_ACCESS_TOKEN"]), _clean(os.environ["IG_USER_ID"])
    else:
        graph, tok = GRAPH, token()
        me = requests.get(f"{GRAPH}/me", params={"fields": "user_id,username", "access_token": tok}, timeout=30)
        if me.status_code != 200:
            raise InstagramError(f"계정 조회 실패: {_err(me)}")
        ig_id = me.json()["user_id"]

    # is_ai_generated: 내레이션이 사람 목소리처럼 들리는 합성 음성이라 Meta의 AI 표시 대상이다. 2026-12-02부터
    # 표시가 없으면 탐색·릴스 추천에서 빠진다(표시 자체는 불이익 없음). 게시할 때만 넣을 수 있고 나중에 고칠 수 없다.
    body = {"media_type": "REELS", "video_url": video_url, "caption": caption[:2200],
            "share_to_feed": "true", "is_ai_generated": "true", "access_token": tok}
    c = requests.post(f"{graph}/{ig_id}/media", timeout=60, data=body)
    if c.status_code != 200:
        raise InstagramError(f"컨테이너 생성 실패: {_err(c)} (토큰 {_shape(tok)})")
    cid = c.json()["id"]

    deadline = time.time() + wait_seconds
    while True:
        s = requests.get(f"{graph}/{cid}", params={"fields": "status_code,status", "access_token": tok}, timeout=30)
        code = s.json().get("status_code") if s.status_code == 200 else None
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise InstagramError(f"영상 처리 실패: {s.json().get('status', code)}")
        if time.time() > deadline:
            raise InstagramError("영상 처리 시간 초과")
        time.sleep(30)

    p = requests.post(f"{graph}/{ig_id}/media_publish", timeout=60,
                      data={"creation_id": cid, "access_token": tok})
    if p.status_code != 200:
        raise InstagramError(f"게시 실패: {_err(p)}")
    mid = p.json()["id"]
    _log_ai_label(graph, mid, tok)
    return mid


def _log_ai_label(graph: str, mid: str, tok: str) -> None:
    """AI 표시가 실제로 붙었는지 실행 기록에 남긴다 (확인만, 실패해도 게시는 성공)."""
    try:
        r = requests.get(f"{graph}/{mid}", params={"fields": "is_ai_generated", "access_token": tok}, timeout=30)
        print(f"  Instagram AI 표시: {r.json().get('is_ai_generated', '응답에 없음') if r.status_code == 200 else _err(r)}",
              flush=True)
    except Exception as e:  # noqa: BLE001 - 오류 글에 토큰이 든 주소가 섞일 수 있어 종류만 남긴다
        print(f"  Instagram AI 표시 확인 실패: {type(e).__name__}", flush=True)


def caption_for(video: dict, post_url: str) -> str:
    title = video["title"].replace(" #Shorts", "").strip()
    tags = " ".join("#" + t.replace(" ", "") for t in json.loads(video["tags"]))
    return (f"{title}\n\n국토교통부 실거래가 공개 자료로 정리했습니다. "
            f"단지별 상세 표는 프로필 링크의 블로그에서 확인하세요.\n{post_url}\n\n"
            f"※ 투자 권유가 아닌 통계 정리입니다.\n\n{tags} #실거래가 #부동산 #아파트")
