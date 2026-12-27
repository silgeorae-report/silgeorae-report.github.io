"""문장 → 음성(mp3). 공급자는 config [shorts].tts_provider 로 선택."""
import asyncio
import json
import re
import subprocess
from pathlib import Path

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


class TTSError(RuntimeError):
    pass


def duration(path) -> float:
    """ffmpeg 출력에서 길이(초)를 읽는다."""
    proc = subprocess.run([FFMPEG, "-i", str(path)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", proc.stderr)
    if not m:
        raise TTSError(f"길이를 읽을 수 없음: {path}")
    h, mnt, s = m.groups()
    return int(h) * 3600 + int(mnt) * 60 + float(s)


def _edge(text: str, voice: str, path):
    import edge_tts

    async def go():
        marks = []
        with open(path, "wb") as f:
            async for c in edge_tts.Communicate(text, voice, rate="+8%", boundary="WordBoundary").stream():
                if c["type"] == "audio":
                    f.write(c["data"])
                elif c["type"] == "WordBoundary":       # 낱말이 시작되는 시각 (단위 100나노초)
                    marks.append([c["offset"] / 1e7, c["duration"] / 1e7, c["text"]])
        _marks_file(path).write_text(json.dumps(marks, ensure_ascii=False), encoding="utf-8")
    asyncio.run(go())


def _marks_file(path) -> Path:
    return Path(path).with_suffix(".marks.json")


def _letters(s: str) -> str:
    return re.sub(r"[\W_]", "", s)


def cue_times(caps: list[str], path, spoken=lambda s: s) -> list[float] | None:
    """자막 구절마다 실제로 읽기 시작하는 시각(초). 낱말 시각이 없거나(gTTS 대체 음성) 글과 맞지 않으면 None.

    spoken: 자막을 음성 합성에 넣은 글로 바꾸는 함수('㎡' → '제곱미터' 등)."""
    try:
        marks = json.loads(_marks_file(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    full = "".join(_letters(spoken(c)) for c in caps)
    # 음성 서버가 낱말을 겹치거나 조사를 빼고 돌려주기도 해서('문', '제 1. 도', '1. 도봉구') 글 안의 위치를 차례로 찾는다
    words, pos, missed = [], 0, 0            # words: (글 안의 위치, 글자 수, 시각, 길이)
    for at, dur, w in marks:
        w = _letters(w)
        if not w:
            continue
        i = full.find(w, pos, pos + len(w) + 30)
        if i < 0:
            missed += 1
            continue
        words.append((i, len(w), at, dur))
        pos = i + 1
    if not words or missed > len(words) * 0.2:
        return None
    out, pos, k = [], 0, 0
    for c in caps:
        while k < len(words) - 1 and words[k + 1][0] <= pos:
            k += 1
        i, n, at, dur = words[k]
        out.append(max(out[-1] if out else 0.0, at + dur * min(1.0, max(0, pos - i) / n)))
        pos += len(_letters(spoken(c)))
    out[0] = 0.0
    return out


def _gtts(text: str, voice: str, path):
    from gtts import gTTS

    gTTS(text, lang="ko").save(str(path))


def _silent(text: str, voice: str, path):
    secs = max(2.0, len(text) / 7)  # 한국어 낭독 속도 근사
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=24000:cl=mono", "-t", f"{secs:.2f}", "-q:a", "9", str(path)], check=True)


# 모두 무료. auto = edge 실패 시 gtts로 대체
PROVIDERS = {"edge": _edge, "gtts": _gtts, "silent": _silent}
CHAINS = {"auto": ["edge", "gtts"]}


def trim_tail(path, keep: float) -> float:
    """말이 끝난 뒤 남는 무음을 keep초만 남기고 자른다(edge 음성은 끝에 약 0.85초 무음이 붙음).

    앞부분은 건드리지 않아 낱말 시각(.marks.json)은 그대로 맞는다. 자른 뒤 길이(초)를 돌려준다."""
    total = duration(path)
    if keep <= 0:
        return total
    proc = subprocess.run([FFMPEG, "-i", str(path), "-af", "silencedetect=n=-45dB:d=0.1", "-f", "null", "-"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", proc.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", proc.stderr)]
    if not starts:
        return total
    last = starts[-1]
    # 마지막 무음이 파일 끝까지 이어지고(끝이 없거나 끝 시각이 길이와 같음), 말소리 뒤에 있어야 자른다
    reaches_end = len(ends) < len(starts) or ends[-1] >= total - 0.05
    if not reaches_end or last < 0.5 or total - last <= keep + 0.05:
        return total
    tmp = Path(path).with_name(Path(path).stem + ".trim" + Path(path).suffix)
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(path), "-t", f"{last + keep:.3f}",
                    "-c:a", "libmp3lame", "-q:a", "2", str(tmp)], check=True)
    tmp.replace(path)
    return duration(path)


def speak(text: str, path, provider: str, voice: str, tail: float = 0.0) -> float:
    """음성을 만들고 길이(초)를 돌려준다. tail>0 이면 끝 무음을 그만큼만 남긴다(config [shorts] tail_silence)."""
    chain = CHAINS.get(provider, [provider])
    errors = []
    for name in chain:
        fn = PROVIDERS.get(name)
        if not fn:
            raise TTSError(f"알 수 없는 TTS 공급자: {name}")
        _marks_file(path).unlink(missing_ok=True)      # 앞 공급자가 남긴 낱말 시각을 다른 음성에 쓰지 않게
        try:
            fn(text, voice, path)
            if tail > 0 and name != "silent":
                try:
                    return trim_tail(path, tail)
                except Exception:  # noqa: BLE001 - 자르기에 실패하면 원래 음성을 그대로 쓴다
                    Path(path).with_name(Path(path).stem + ".trim" + Path(path).suffix).unlink(missing_ok=True)
            return duration(path)
        except Exception as e:  # noqa: BLE001 - 다음 공급자로 넘어감
            errors.append(f"{name}: {e}")
    raise TTSError("; ".join(errors))
