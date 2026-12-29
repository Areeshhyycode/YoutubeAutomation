"""Join a video's clips into a finished vertical video with music, sound effects and short captions.

Usage: python render.py 0004     ->  videos/0004/video.mp4
Optional per scene in story.json:  "caption": text, "trim": seconds, "fx": [[sound name, second], ...]
A missing clip falls back to clips/draft_s<N>.mp4 (played at half speed), then to the still image with a slow zoom.
"""
import json, subprocess, sys
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont
from scipy.signal import butter, sosfilt

ROOT = Path(__file__).resolve().parent
FF = imageio_ffmpeg.get_ffmpeg_exe()
W, H, FPS, SR = 1080, 1920, 24, 48000
rng = np.random.default_rng(9)


def ts(sec):
    return np.arange(int(sec * SR)) / SR


def noise(sec, kind, freq):
    return sosfilt(butter(4, freq, kind, fs=SR, output="sos"), rng.normal(size=int(sec * SR)))


def pluck(f, sec=.5, decay=9):
    t = ts(sec)
    return sum(np.sin(2 * np.pi * f * k * t) / k ** 1.7 * np.exp(-t * decay * k ** .5) for k in range(1, 6))


def tone(f0, f1, sec, bright=6):
    """Brassy sliding note."""
    t = ts(sec)
    f = np.linspace(f0, f1, t.size) * (1 + .012 * np.sin(2 * np.pi * 5.5 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    return sum(np.sin(k * ph) / k for k in range(1, bright + 1)) * np.minimum(t / .04, 1) * np.minimum((sec - t) / .12, 1) * .5


def seq(parts, sec):
    out = np.zeros(int(sec * SR))
    for at, x, gain in parts:
        s = int(at * SR)
        n = min(x.size, out.size - s)
        out[s:s + n] += x[:n] * gain
    return out


def env(x, up, down):
    t = np.arange(x.size) / SR
    return x * np.minimum(t / up, 1) * np.exp(-t * down)


FX = {
    "sting": lambda: seq([(0, pluck(f, 2, 2), .4) for f in (110, 130.8, 155.6, 220)], 2),
    "brush": lambda: seq([(i * .42, env(noise(.3, "band", (1800, 7000)), .08, 9), 1.2) for i in range(6)], 2.8),
    "whoosh": lambda: env(noise(.5, "band", (400, 2500)), .15, 7) * 1.5,
    "trombone": lambda: seq([(0, tone(233, 220, .35), .6), (.38, tone(220, 208, .35), .6), (.76, tone(208, 165, .9), .7)], 1.8),
    "gasp": lambda: env(noise(.45, "band", (900, 3500)), .25, 3) * 1.3,
    "steps": lambda: seq([(i * .6, env(noise(.2, "low", 180), .004, 26) * 9, 1) for i in range(4)], 2.6),
    "heart": lambda: seq([(i * .5 + d, pluck(52, .3, 14), g) for i in range(5) for d, g in ((0, 1.4), (.16, .9))], 2.9),
    "rustle": lambda: seq([(i * .33, env(noise(.32, "band", (700, 4500)), .06, 9), .9) for i in range(9)], 3.2),
    "tick": lambda: seq([(i * .7, pluck(1500 if i % 2 else 1900, .08, 40), .5) for i in range(4)], 2.9),
    "yowl": lambda: tone(520, 780, .28, 5) * .35,
    "fanfare": lambda: seq([(a, tone(f, f, d), .35) for a, f, d in ((0, 392, .16), (.18, 392, .16), (.36, 523, .8), (.36, 659, .8), (.36, 784, .8))], 1.3),
    "purr": lambda: sosfilt(butter(4, 260, "low", fs=SR, output="sos"), rng.normal(size=int(1.6 * SR))) * (np.sin(2 * np.pi * 12 * ts(1.6)) > 0) * 2.5,
}


def music(total, quiet):
    """Sneaky plucked bass and off-beat notes; silent inside the quiet spans."""
    out, beat, i, at = np.zeros(int((total + 2) * SR)), .3, 0, 0.0
    bass = [110, 0, 130.8, 0, 146.8, 0, 155.6, 164.8, 110, 0, 98, 0, 82.4, 0, 103.8, 0]
    top = [0, 440, 0, 523.3, 0, 440, 0, 0, 0, 440, 0, 392, 0, 415.3, 0, 493.9]
    while at < total - .2:
        if not any(a <= at < b for a, b in quiet):
            for f, g in ((bass[i % 16], .34), (top[i % 16], .13)):
                if f:
                    x = pluck(f, .5)
                    out[int(at * SR):int(at * SR) + x.size] += x * g
        i, at = i + 1, at + beat
    return out[: int(total * SR)]


def caption(text, dest):
    layer = Image.new("RGBA", (W, H))
    if text:
        ImageDraw.Draw(layer).text((W / 2, 250), text, font=ImageFont.truetype("C:/Windows/Fonts/ariblk.ttf", 88),
                                   fill="white", anchor="ma", stroke_width=10, stroke_fill="black")
    layer.save(dest)


def run(*args):
    subprocess.run([FF, "-y", "-loglevel", "error", *map(str, args)], check=True)


def main(vid):
    folder = ROOT / "videos" / vid
    work = folder / "work"
    work.mkdir(exist_ok=True)
    scenes = json.loads((folder / "story.json").read_text(encoding="utf-8"))["scenes"]
    fit = (f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},unsharp=5:5:0.6,"
           f"noise=alls=2:allf=t,setsar=1[v];[v][1]overlay,format=yuv420p")
    smooth = f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:vsbmc=1"
    starts, now, missing = [], 0.0, []
    for i, sc in enumerate(scenes, 1):
        clips = sorted((folder / "clips").glob(f"s{i}_s*.mp4"))
        draft = folder / "clips" / f"draft_s{i}.mp4"
        dur, cap, seg = float(sc.get("trim", 3.4)), work / f"cap{i}.png", work / f"seg{i}.mp4"
        caption(sc.get("caption"), cap)
        if clips:
            src, vf = ["-i", clips[-1]], smooth
        elif draft.exists():
            missing.append(i)
            src, vf = ["-i", draft], f"setpts=2*PTS,{smooth}"
        else:
            missing.append(i)
            src, vf = ["-i", folder / "images" / f"s{i}.png"], f"scale=2160:-2,zoompan=z='1+0.0012*on':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={int(dur * FPS)}:s={W}x{H}:fps={FPS}"
        run(*src, "-i", cap, "-filter_complex", f"[0]{vf},tpad=stop_mode=clone:stop_duration=2,{fit}", "-t", dur, "-r", FPS,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", 19, seg)
        n = round(dur * FPS) / FPS
        starts.append(now)
        now += n
        print(f"scene {i} ok", flush=True)

    track = np.zeros(int((now + 4) * SR))
    quiet = [(s, s + float(sc.get("trim", 3.4))) for s, sc in zip(starts, scenes) if sc.get("no_music")]
    bed = music(now, quiet)
    track[: bed.size] += bed
    for s, sc in zip(starts, scenes):
        for fx in sc.get("fx", []):
            name, at = (fx["name"], fx["at"]) if isinstance(fx, dict) else fx
            x, a = FX[name](), int((s + at) * SR)
            track[a:a + x.size] += x[: track.size - a] * .5
    track = track[: int(now * SR)]
    track = np.tanh(track / np.percentile(np.abs(track), 99.7) * .8) * .85
    track[-int(.2 * SR):] *= np.linspace(1, 0, int(.2 * SR))
    sf.write(work / "audio.wav", track, SR)
    (work / "list.txt").write_text("".join(f"file 'seg{i}.mp4'\n" for i in range(1, len(scenes) + 1)))
    out = folder / ("draft.mp4" if missing else "video.mp4")
    run("-f", "concat", "-safe", 0, "-i", work / "list.txt", "-i", work / "audio.wav", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart", out)
    print(f"{out}  {now:.1f}s  missing clips: {missing or 'none'}")


if __name__ == "__main__":
    main(sys.argv[1])
