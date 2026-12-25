"""관점 특집의 움직임·효과음·움직이는 배경 (12-13, 조사 근거는 docs/RESEARCH.md).

  - 움직임: 넘쳤다 돌아오는 등장(spring), 숫자·막대 상승, 빛 훑기, 1위 공개 때 화면 확대·꽃가루
  - 배경: 직접 그린 아파트 야경(2겹이 다른 속도로 흐르고 창문이 깜빡임) / 무료 스톡 영상 / 구 사진
  - 효과음: 전부 numpy 로 합성한다 (외부 음원 없음 → 저작권·Content ID 걱정 없음)
효과는 장면이 바뀌는 순간에만 쓰고, 글을 읽는 동안에는 배경만 천천히 움직인다.
"""
import math
import random
import re
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .motion import counting, ease
from .render import H, W

SR = 44100


def clamp(p: float) -> float:
    return max(0.0, min(1.0, p))


def spring(p: float) -> float:
    """0→1 로 가며 1을 8%쯤 넘었다가 돌아온다."""
    p = clamp(p)
    return 1.0 if p >= 1 else 1 - math.exp(-5.2 * p) * math.cos(6.4 * p) * (1 - p)


def pop(fr: Image.Image, sp: Image.Image, y: int, t: float, delay: float = 0.0, dur: float = 0.5, s0: float = 0.7):
    """가운데를 기준으로 커지며 튀어 오르는 등장. s0>1 이면 큰 글씨가 내려앉는다(첫 프레임부터 보임)."""
    p = (t - delay) / dur
    if p >= 1:
        fr.paste(sp, (0, y), sp)
        return
    if p <= 0 and s0 <= 1:
        return
    s = s0 + (1 - s0) * (spring(p) if s0 <= 1 else ease(p))
    im = sp.resize((max(1, int(sp.width * s)), max(1, int(sp.height * s))), Image.BILINEAR)
    mask = im.getchannel("A")
    if s0 <= 1 and p < 0.35:
        mask = mask.point(lambda a: int(a * p / 0.35))
    fr.paste(im, ((W - im.width) // 2, y + (sp.height - im.height) // 2), mask)


def faded(sp: Image.Image, k: float) -> Image.Image:
    im = sp.copy()
    im.putalpha(sp.getchannel("A").point(lambda a: int(a * k)))
    return im


def count_value(value: str, p: float) -> str:
    """카드 값의 숫자가 올라가는 중간 모습. 숫자가 하나뿐인 값만(범위·복합 값은 그대로), 자릿수 모양 유지."""
    if p >= 1:
        return value
    c = counting(value, p)
    if c != value:
        return c
    nums = re.findall(r"\d[\d,]*(?:\.\d+)?", value)
    if len(nums) != 1:
        return value
    raw = nums[0]
    dec = len(raw.split(".")[1]) if "." in raw else 0
    return value.replace(raw, f"{float(raw.replace(',', '')) * p:,.{dec}f}")


def sweep(fr: Image.Image, box, p: float):
    """카드 위를 왼쪽에서 오른쪽으로 훑는 빛."""
    if not 0 < p < 1:
        return
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    band, cx = 150, int(-150 + (w + 300) * p)
    xs = np.arange(w)
    a = np.clip(1 - np.abs(xs - cx) / band, 0, 1) * 85
    mask = Image.fromarray(np.repeat(a[None, :], h, 0).astype(np.uint8))
    fr.paste(Image.new("RGB", (w, h), "#ffffff"), (x0, y0), mask)


def punch(fr: Image.Image, t: float, at: float, cy: int, amount: float = 0.05, dur: float = 0.4) -> Image.Image:
    """공개 순간 화면이 살짝 다가왔다 돌아온다. cy 는 확대 중심 높이."""
    p = (t - at) / dur
    if not 0 < p < 1:
        return fr
    s = 1 + amount * math.sin(math.pi * p)
    cw, ch = W / s, H / s
    x0, y0 = (W - cw) / 2, cy - ch * cy / H
    return fr.transform((W, H), Image.AFFINE, (1 / s, 0, x0, 0, 1 / s, y0), Image.BILINEAR)


def confetti(fr: Image.Image, t: float, at: float, cy: int, colors, dur: float = 1.1, n: int = 30):
    """1위 공개 꽃가루. 같은 장면은 늘 같은 모양(난수 고정)."""
    u = t - at
    if not 0 < u < dur:
        return
    r, d = random.Random(7), ImageDraw.Draw(fr)
    for i in range(n):
        side = -1 if i % 2 else 1
        x = W / 2 + side * (W / 2 - 40) - side * r.uniform(60, 620) * u
        y = cy - r.uniform(250, 950) * u + 1100 * u * u
        s = r.uniform(7, 16) * (1 - 0.6 * u / dur)
        a = r.uniform(0, 6) + u * r.uniform(4, 11)
        dx, dy = s * math.cos(a), s * math.sin(a)
        d.polygon([(x - dx, y - dy), (x + dy * .5, y - dx * .5), (x + dx, y + dy), (x - dy * .5, y + dx * .5)],
                  fill=colors[i % len(colors)])


# ---------------------------------------------------------------- 움직이는 배경

class Skyline:
    """직접 그린 아파트 단지 야경. 뒤·앞 두 겹이 다른 속도로 흐르고 창문 몇 개가 켜졌다 꺼진다."""
    SPAN = W * 2          # 이 폭마다 이어 붙는다

    def __init__(self, grad: Image.Image, seed: int = 0, glow: str = "#fbbf24", drop: int = 0):
        self.grad = grad
        r = random.Random(seed)
        self.layers = [self._layer(r, 1330 + drop, 1560 + drop, 0.20, 26, glow), self._layer(r, 1500 + drop, 1740 + drop // 2, 0.36, 44, glow)]

    def _layer(self, r, ytop, ybot, dark, speed, glow):
        im = Image.new("RGBA", (self.SPAN, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        g = tuple(int(glow[i:i + 2], 16) for i in (1, 3, 5))
        wins, x = [], 0
        while x < self.SPAN:
            w = min(r.choice([110, 130, 160, 190]), self.SPAN - x)
            y = r.randint(ytop, ybot)
            body = (4, 8, 20, int(255 * (0.45 + dark)))
            d.rectangle((x, y, x + w - 10, H), fill=body)
            if w > 90:
                d.rectangle((x + w // 2 - 22, y - 18, x + w // 2 + 14, y), fill=body)      # 옥탑
                for wy in range(y + 26, H - 10, 42):
                    for wx in range(x + 14, x + w - 34, 30):
                        k = r.random()
                        if k < 0.34:
                            d.rectangle((wx, wy, wx + 16, wy + 20), fill=g + (int(60 + 110 * dark),))
                        elif k < 0.40:
                            wins.append((wx, wy, r.uniform(0, 6.28), r.uniform(0.8, 2.0)))
            x += w
        return im, wins, speed, g, int(90 + 150 * dark)

    def at(self, t: float) -> Image.Image:
        fr = self.grad.copy()
        for im, wins, speed, g, alpha in self.layers:
            off = int(t * speed) % self.SPAN
            part = im.crop((off, 1250, off + W, H)) if off + W <= self.SPAN else None
            if part is None:
                part = Image.new("RGBA", (W, H - 1250))
                part.paste(im.crop((off, 1250, self.SPAN, H)), (0, 0))
                part.paste(im.crop((0, 1250, W - (self.SPAN - off), H)), (self.SPAN - off, 0))
            d = ImageDraw.Draw(part)
            for wx, wy, ph, sp in wins:
                x = (wx - off) % self.SPAN
                if x < W and math.sin(t * sp + ph) > 0.1:
                    d.rectangle((x, wy - 1250, x + 16, wy - 1230), fill=g + (alpha,))
            fr.paste(part, (0, 1250), part)
        return fr


class PhotoBackdrop:
    """어둡게 덮은 구 사진이 천천히 옆으로 흐르며 다가온다."""

    def __init__(self, photo: Image.Image, total: float = 40.0):
        self.im, self.total = photo, max(total, 1.0)

    def at(self, t: float) -> Image.Image:
        p = clamp(t / self.total)
        s = 1 + 0.10 * p
        x0 = (self.im.width - W / s) * p
        return self.im.transform((W, H), Image.AFFINE, (1 / s, 0, x0, 0, 1 / s, (H - H / s) / 2), Image.BILINEAR)


def _veil(im: Image.Image, top, least: float, bright: float) -> Image.Image:
    """글자가 읽히게 어둡게 덮는다. 하얀 사진일수록 더 덮어 평균 밝기를 bright 근처로 맞춘다."""
    mean = float(np.asarray(im.resize((32, 57)).convert("L")).mean())
    return Image.blend(im, Image.new("RGB", im.size, top), max(least, min(0.8, 1 - bright / max(mean, 1.0))))


class StagePhoto:
    """장면 하나의 배경: 그 장면이 말하는 곳의 실제 사진 (12-25 운영자 의견 '영상이 단조롭다, 실제 사진이 들어가야 한다').
    화면 전체에는 같은 사진을 흐리고 어둡게 깔고, cut 초 동안은 가운데에 선명한 사진을 크게 보여 준 뒤 어둡게 물러난다."""
    Y, HEIGHT = 560, 1000        # 선명한 사진이 놓이는 자리 (3D 지도와 같은 자리)

    def __init__(self, photo: Image.Image, top, secs: float, cut: float = 0.0, start: float = 0.0, rest: float = 0.3):
        self.secs, self.cut, self.start, self.rest = max(secs, 0.5), cut, start, rest
        im = photo.convert("RGB")
        s = max(W / im.width, H / im.height)
        full = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.BILINEAR)
        x = (full.width - W) // 2
        full = full.crop((x, 0, x + W, H)).filter(ImageFilter.GaussianBlur(22 if cut else 3))
        self.base = _veil(full, top, 0.6 if cut else 0.52, 60)
        s = max(W * 1.15 / im.width, self.HEIGHT * 1.06 / im.height)
        self.panel = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
        edge = np.minimum(1.0, np.minimum(np.arange(self.HEIGHT), np.arange(self.HEIGHT)[::-1]) / 60.0)      # 위아래 가장자리를 배경에 녹인다
        self.mask = np.repeat((edge * 255)[:, None], W, axis=1)

    def at(self, t: float) -> Image.Image:
        fr = self.base.copy()
        if not self.cut or t < self.start:
            return fr
        k = clamp((t - self.start) / 0.18)
        out = clamp((t - self.start - self.cut) / 0.35)
        k = k * (1 - out) + self.rest * out
        q = clamp((t - self.start) / max(self.secs - self.start, 0.5))
        room = min(self.panel.width - W, 260)        # 가운데를 중심으로 천천히 옆으로 흐른다
        x = (self.panel.width - W) // 2 - room / 2 + room * q
        y = (self.panel.height - self.HEIGHT) / 2
        crop = self.panel.transform((W, self.HEIGHT), Image.AFFINE, (1, 0, x, 0, 1, y), Image.BILINEAR)
        fr.paste(crop, (0, self.Y), Image.fromarray((self.mask * k).astype(np.uint8)))
        return fr


class Montage:
    """첫 화면 배경: 서울 여러 곳의 실제 사진이 EVERY 초마다 바뀐다. 사진마다 천천히 다가온다."""
    EVERY, FADE = 1.5, 0.2

    def __init__(self, photos: list, top):
        self.ims = []
        for im in photos:
            im = im.convert("RGB")
            s = max(W / im.width, H / im.height)
            im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
            x = (im.width - W) // 2
            self.ims.append(_veil(im.crop((x, 0, x + W, H)), top, 0.45, 80))

    def _one(self, i: int, t: float) -> Image.Image:
        s = 1.02 + 0.05 * t
        return self.ims[i % len(self.ims)].transform(
            (W, H), Image.AFFINE, (1 / s, 0, (W - W / s) / 2, 0, 1 / s, (H - H / s) / 2), Image.BILINEAR)

    def at(self, t: float) -> Image.Image:
        i, u = int(t // self.EVERY), t % self.EVERY
        fr = self._one(i, u)
        if i and u < self.FADE:
            fr = Image.blend(self._one(i - 1, self.EVERY + u), fr, u / self.FADE)
        return fr


class ClipBackdrop:
    def __init__(self, clip):
        self.clip = clip

    def at(self, t: float) -> Image.Image:
        return self.clip.next()

    def close(self):
        self.clip.close()


# ---------------------------------------------------------------- 효과음 (전부 합성)

def _env(n, attack, decay):
    t = np.arange(n) / SR
    return np.minimum(1, t / attack) * np.exp(-t / decay)


def _tone(freqs, secs, decay):
    n = int(SR * secs)
    t = np.arange(n) / SR
    return sum(np.sin(2 * np.pi * f * t) * a for f, a in freqs) * _env(n, 0.004, decay)


def _whoosh(secs=0.38):
    n = int(SR * secs)
    x = np.random.default_rng(3).standard_normal(n)
    k = 24
    x = np.convolve(x, np.ones(k) / k, "same")          # 거친 고음을 깎은 바람 소리
    return x * np.sin(np.pi * np.arange(n) / n) ** 2 * 1.6


def _rise(secs=0.7):
    n = int(SR * secs)
    f = np.linspace(260, 780, n)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * (np.arange(n) / n) ** 2 * 0.6


SFX = {"whoosh": (_whoosh, 0.16),
       "pop": (lambda: _tone([(620, 1), (930, .35)], 0.16, 0.035), 0.15),
       "tick": (lambda: _tone([(1500, 1), (2250, .3)], 0.05, 0.012), 0.09),
       "rise": (_rise, 0.10),
       "ding": (lambda: _tone([(1046.5, 1), (1568, .6), (2093, .3)], 1.0, 0.28), 0.15)}


def sfx_track(events, seconds: float, out: Path) -> Path | None:
    """[(시각, 종류)] → 장면 길이의 wav. 소리가 겹쳐도 말소리를 덮지 않는 크기로 제한."""
    if not events:
        return None
    buf = np.zeros(int(SR * seconds) + 1)
    for at, kind in events:
        make, vol = SFX[kind]
        i = int(max(0.0, at) * SR)
        s = make()[: max(0, len(buf) - i)] * vol
        buf[i:i + len(s)] += s
    pcm = (np.clip(buf, -0.3, 0.3) * 32767).astype("<i2")
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out
