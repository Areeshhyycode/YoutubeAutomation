"""Animate one scene image with a free Wan 2.2 Hugging Face Space.

Usage: python animate.py png9 "prompt" [seconds] [seed]
Put a Hugging Face "Read" token in KEYS.txt to use an account's larger daily quota.
"""
import shutil, sys, tempfile, time
from pathlib import Path
from PIL import Image
from gradio_client import Client, handle_file

ROOT = Path(__file__).resolve().parent
SPACE = "Upsampler/wan-2-2-14b-image-to-video"
NEG = ("static, frozen, blurry, low quality, deformed face, extra limbs, extra paws, extra tail, morphing, "
       "flickering, text, subtitles, watermark, talking")


def key(name):
    """Read one NAME=value line from KEYS.txt."""
    f = ROOT / "KEYS.txt"
    for line in f.read_text(encoding="utf-8-sig").splitlines() if f.exists() else []:
        k, _, v = line.partition("=")
        if k.strip() == name:
            return v.strip().strip('"') or None
    return None


def token():
    f = ROOT / "HF_TOKEN.txt"
    t = key("HF_TOKEN") or (f.read_text(encoding="utf-8-sig").strip() if f.exists() else "")
    return t if t.startswith("hf_") else None


def animate(scene, prompt, seconds=3.5, seed=7, neg=NEG, folder=None):
    # A resized, metadata-free copy is all that leaves this machine
    im = Image.open((folder / "images" if folder else ROOT / "scenes") / f"{scene}.png").convert("RGB")
    im.thumbnail((832, 1248), Image.LANCZOS)
    tmp = Path(tempfile.mkdtemp()) / "input.png"
    im.save(tmp)
    client = Client(SPACE, token=token(), verbose=False)
    t = time.time()
    video, used = client.predict(
        input_image=handle_file(str(tmp)), prompt=prompt, steps=6, negative_prompt=neg, duration_seconds=seconds,
        guidance_scale=1, guidance_scale_2=1, seed=seed, randomize_seed=False, end_image=None,
        api_name="/generate_video")
    if isinstance(video, dict):
        video = video.get("video") or video["path"]
    out = (folder or ROOT) / "clips" / f"{scene}_s{int(used)}.mp4"
    shutil.copy(video, out)
    print(f"{out}  ({time.time() - t:.0f}s)")
    return out


if __name__ == "__main__":
    animate(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 3.5,
            int(sys.argv[4]) if len(sys.argv) > 4 else 7)
