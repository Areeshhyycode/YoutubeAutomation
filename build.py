"""Evil Mango: turns 9 scene images + a script into a captioned vertical draft video.

Run:  tools\\venv\\Scripts\\python.exe build.py
Edit SCENES below to change dialogue, voices or timing.
"""
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro
from PIL import Image, ImageDraw, ImageFont
from scipy.signal import butter, resample, sosfilt

ROOT = Path(__file__).resolve().parent
TOOLS, OUT = ROOT / "tools", ROOT / "output"
OUT.mkdir(exist_ok=True)
W, H, FPS, SR = 1080, 1920, 24, 48000
rng = np.random.default_rng(9)

# voice, kokoro speed, pitch factor (<1 deeper), caption colour
CAST = {
    "Mango": ("bm_george", 1.0, 0.86, (255, 255, 255)),
    "Pudding": ("af_bella", 1.0, 1.10, (170, 220, 255)),
    "Duke": ("am_michael", 1.0, 0.97, (255, 236, 150)),
}

# image, speaker, spoken text, caption, pause before, pause after, zoom start/end, focus x/y, effect
SCENES = [
    (1, "Pudding", "You never loved me!", "You NEVER loved me!", .35, .45, 1.00, 1.14, .50, .48, ""),
    (2, "Mango", "Of course not.", "Of course not.", .75, .55, 1.00, 1.20, .52, .42, ""),
    (3, "Pudding", "Then why did you marry me?", "Then why did you MARRY me?", .25, .35, 1.00, 1.10, .50, .45, ""),
    (4, "Mango", "For your... automatic feeder.", "For your... AUTOMATIC FEEDER.", .70, .30, 1.00, 1.18, .50, .45, "thunder"),
    (5, None, "", "", 2.6, 0, 1.00, 1.22, .50, .42, "heaven"),
    (6, "Duke", "Stop this wedding!", "STOP THIS WEDDING!", .60, .45, 1.12, 1.00, .50, .40, "crash"),
    (7, "Mango", "That was last year, Duke.", "That was last year, Duke.", 1.50, .70, 1.00, 1.05, .50, .55, "awkward"),
    (8, "Duke", "Is there still cake?", "...Is there still cake?", .80, .40, 1.00, 1.10, .50, .40, ""),
    (9, "Mango", "What cake?", "...What cake?", 1.10, 1.50, 1.00, 1.24, .45, .48, "sting"),
]


def filt(x, kind, freq):
    return sosfilt(butter(4, freq, kind, fs=SR, output="sos"), x)


def t_axis(sec):
    return np.arange(int(sec * SR)) / SR


def thunder(sec=2.6):
    t = t_axis(sec)
    rumble = filt(rng.normal(size=t.size), "low", 140) * np.exp(-t * 1.5) * 7
    crack = filt(rng.normal(size=t.size), "high", 900) * np.exp(-t * 16) * .5
    return rumble + crack


def crash(sec=1.6):
    t = t_axis(sec)
    out = np.sin(2 * np.pi * 62 * t) * np.exp(-t * 7) * 1.1
    for d in (0, .05, .11, .19, .30, .44):
        s = int(d * SR)
        n = t[: t.size - s]
        out[s:] += filt(rng.normal(size=n.size), "band", (350, 2800)) * np.exp(-n * 24) * (1 - d)
    return out


def chord(freqs, sec, attack=.4, bright=4):
    t = t_axis(sec)
    x = sum(np.sin(2 * np.pi * f * k * t * (1 + d)) / k ** 1.6
            for f in freqs for k in range(1, bright + 1) for d in (-.0015, .0015))
    env = np.minimum(t / attack, 1) * np.minimum((sec - t) / min(.7, sec / 2), 1)
    return x * env / len(freqs) / 3


def pluck(f, sec=.7):
    t = t_axis(sec)
    return (np.sin(2 * np.pi * f * t) + .4 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 9)


def add(track, sound, at, gain):
    s = int(at * SR)
    n = min(sound.size, track.size - s)
    if n > 0:
        track[s:s + n] += sound[:n] * gain


# ---------- voices ----------
kokoro = Kokoro(str(TOOLS / "kokoro-v1.0.int8.onnx"), str(TOOLS / "voices-v1.0.bin"))


def speak(who, text):
    voice, speed, pitch, _ = CAST[who]
    x, sr = kokoro.create(text, voice=voice, speed=speed, lang="en-gb" if voice[0] == "b" else "en-us")
    x = resample(x, int(x.size * SR / sr / pitch))
    loud = np.flatnonzero(np.abs(x) > .02 * np.abs(x).max())
    x = x[max(loud[0] - 600, 0): loud[-1] + 3000]
    return x / np.abs(x).max() * .85


plan, now = [], 0.0
for sc in SCENES:
    voice = speak(sc[1], sc[2]) if sc[1] else np.zeros(0)
    dur = round((sc[4] + voice.size / SR + sc[5]) * FPS) / FPS
    plan.append({"sc": sc, "voice": voice, "start": now, "dur": dur})
    print(f"scene {sc[0]}: {now:5.2f}s  +{dur:.2f}s  voice {voice.size / SR:.2f}s")
    now += dur
total = now

# ---------- audio mix ----------
talk, fx = np.zeros(int(total * SR)), np.zeros(int(total * SR))
at = {p["sc"][0]: p for p in plan}
for p in plan:
    add(talk, p["voice"], p["start"] + p["sc"][4], 1.0)

t = t_axis(total)[: fx.size]
rain = filt(rng.normal(size=fx.size), "band", (500, 6000)) * .05
rain *= np.where((t > at[5]["start"]) & (t < at[6]["start"]), .1, np.where(t > at[7]["start"], .45, 1))
fx += rain
drama_end = at[5]["start"]
for i, notes in enumerate([(110, 220, 261.6, 329.6), (87.3, 174.6, 220, 261.6), (73.4, 146.8, 220, 293.7), (82.4, 164.8, 207.7, 247)]):
    step = drama_end / 4
    add(fx, chord(notes, step + .5), i * step, .20)
add(fx, thunder(), at[2]["start"] - .1, .40)
add(fx, thunder(), at[4]["start"] + .05, .75)
add(fx, chord((261.6, 329.6, 392, 523.3, 659.3), at[5]["dur"] + .2, .25, 3), at[5]["start"], .55)
for i, f in enumerate((1046.5, 1318.5, 1568, 2093)):
    add(fx, pluck(f, 1.2), at[5]["start"] + .25 + i * .13, .10)
add(fx, crash(), at[6]["start"], .75)
add(fx, thunder(), at[6]["start"] + .1, .45)
for i in range(3):  # lonely clock during the awkward silence
    add(fx, pluck(1900 if i % 2 else 1500, .08), at[7]["start"] + .25 + i * .45, .22)
end = at[9]["start"] + at[9]["dur"] - 1.35
for i, f in enumerate((196, 185, 174.6, 130.8)):
    add(fx, pluck(f, .8), end + i * .2, .35)

duck = np.convolve(np.abs(talk), np.ones(4800) / 4800, "same")
mix = talk + fx * (1 - .55 * np.clip(duck / .08, 0, 1))
mix = np.tanh(mix * 1.1) * .89
mix[-int(.15 * SR):] *= np.linspace(1, 0, int(.15 * SR))
sf.write(OUT / "audio.wav", mix, SR)

# ---------- captions ----------
font = ImageFont.truetype("C:/Windows/Fonts/ariblk.ttf", 74)


def caption(text, colour):
    layer = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(layer)
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if d.textlength(trial, font=font) > W - 220 and cur:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    lines.append(cur)
    y = 1430 - len(lines) * 46
    for line in lines:
        d.text((W / 2, y), line, font=font, fill=colour, anchor="ma", stroke_width=9, stroke_fill=(0, 0, 0))
        y += 96
    return layer


# ---------- video ----------
def frame(img, zoom, fx_, fy_, dx=0, dy=0):
    iw, ih = img.size
    s = min(iw / W, ih / H) / zoom
    vw, vh = W * s, H * s
    x = np.clip(iw * fx_ - vw / 2 + dx, 0, iw - vw)
    y = np.clip(ih * fy_ - vh / 2 + dy, 0, ih - vh)
    return img.transform((W, H), Image.AFFINE, (s, 0, x, 0, s, y), Image.BICUBIC)


def load_clip(num):
    """Frames of the animated clip for this scene at full size and FPS, or None if it is not animated yet."""
    found = sorted((ROOT / "clips").glob(f"png{num}_s*.mp4"))
    if not found:
        return None
    vf = (f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:vsbmc=1,"
          f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},unsharp=5:5:0.6")
    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-i", str(found[-1]), "-vf", vf,
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    size = W * H * 3
    return [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]


video = OUT / "video.mp4"
cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
       "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
       "-i", str(OUT / "audio.wav"), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
       "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(video)]
pipe = subprocess.Popen(cmd, stdin=subprocess.PIPE)
dust = rng.random((45, 4))
for p in plan:
    num, who, _, cap, pre, _, z0, z1, cx, cy, effect = p["sc"]
    img = Image.open(ROOT / "scenes" / f"png{num}.png").convert("RGB")
    layer = caption(cap, CAST[who][3]) if who else None
    clip = load_clip(num)
    print(f"scene {num}: {'animated' if clip else 'still image'}")
    if clip:  # the clip already moves, so keep the camera move small
        z0, z1 = 1 + (z0 - 1) * .3, 1 + (z1 - 1) * .3
    n = round(p["dur"] * FPS)
    for i in range(n):
        sec, k = i / FPS, i / max(n - 1, 1)
        if clip:
            img = Image.frombytes("RGB", (W, H), clip[min(i, len(clip) - 1)])
        k = k * k * (3 - 2 * k)
        dx = dy = 0
        if effect in ("crash", "thunder"):
            amp = (26 if effect == "crash" else 12) * np.exp(-sec * 5)
            dx, dy = rng.normal(size=2) * amp
        zoom = max(z0 + (z1 - z0) * k, 1.0 + (.05 if effect in ("crash", "thunder") else 0))
        f = frame(img, zoom, cx, cy, dx, dy)
        flash = 0
        if effect == "thunder":
            flash = .85 * np.exp(-sec * 9) + (.5 * np.exp(-(sec - .22) * 10) if sec > .22 else 0)
        elif effect == "crash":
            flash = .7 * np.exp(-sec * 10)
        if flash > .02:
            f = Image.blend(f, Image.new("RGB", (W, H), (235, 240, 255)), min(flash, .9))
        if effect == "heaven":
            glow = Image.new("RGB", (W, H))
            d = ImageDraw.Draw(glow)
            for a, b, c, e in dust:
                x, y, r = a * W + 30 * np.sin(sec + e * 6), ((b - sec * .05 * (1 + c)) % 1) * H, 2 + 4 * c
                v = .5 + .5 * np.sin(sec * 3 + e * 9)
                d.ellipse((x - r, y - r, x + r, y + r), fill=tuple(int(q * v) for q in (255, 225, 140)))
            f = Image.fromarray(np.minimum(np.asarray(f, np.uint16) + np.asarray(glow, np.uint16), 255).astype(np.uint8))
        if layer and pre - .05 <= sec:
            f.paste(layer, (0, 0), layer)
        pipe.stdin.write(f.tobytes())
pipe.stdin.close()
if pipe.wait():
    raise SystemExit("ffmpeg failed")
print(f"done: {video}  {total:.1f}s")
