"""Animate missing clips on Kaggle's free weekly GPU hours. About 20 minutes per clip; the laptop may be off meanwhile.

Usage: python kaggle_clips.py submit 0007 [0004 ...]     send every missing clip of these videos as one private job
       python kaggle_clips.py fetch                      collect the clips when the job has finished
"""
import base64, io, json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path

from PIL import Image

from animate import NEG, ROOT, key
from clips import STYLE

W, H, FRAMES = 544, 960, 85
LIMIT, MAX_BYTES = 22, 900_000      # one Kaggle session, and Kaggle refuses scripts over 1 MB
PENDING = ROOT / "videos" / "kaggle_job.json"

REMOTE = '''
import base64, gc, io, os, subprocess, sys, time, traceback
os.environ["HF_HOME"] = "/tmp/hf"
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers", "accelerate", "ftfy", "imageio", "imageio-ffmpeg"], check=True)
import numpy as np, torch
from PIL import Image
from diffusers import AutoencoderKLWan, WanImageToVideoPipeline, WanTransformer3DModel
from diffusers.utils import export_to_video
from transformers import UMT5EncoderModel
MODEL, GPU, START = "Wan-AI/Wan2.2-TI2V-5B-Diffusers", torch.device("cuda:0"), time.time()

# The text encoder does not fit beside the video model, so it runs first and is then freed
enc = UMT5EncoderModel.from_pretrained(MODEL, subfolder="text_encoder", torch_dtype=torch.bfloat16)
pipe = WanImageToVideoPipeline.from_pretrained(MODEL, text_encoder=enc, transformer=None, vae=None)
def encode(dev):
    enc.to(dev)
    with torch.no_grad():
        return [[e.float().cpu() for e in pipe.encode_prompt(j["prompt"], NEG, True, max_sequence_length=512, device=torch.device(dev))] for j in JOBS]
try:
    embeds = encode("cuda:0")
except torch.cuda.OutOfMemoryError:
    torch.cuda.empty_cache()
    embeds = encode("cpu")
enc.to("cpu"); del enc, pipe; gc.collect(); torch.cuda.empty_cache()

vae = AutoencoderKLWan.from_pretrained(MODEL, subfolder="vae", torch_dtype=torch.float32)
dit = WanTransformer3DModel.from_pretrained(MODEL, subfolder="transformer", torch_dtype=torch.float16)
pipe = WanImageToVideoPipeline.from_pretrained(MODEL, text_encoder=None, tokenizer=None, vae=vae, transformer=dit)
dit.enable_group_offload(onload_device=GPU, offload_device=torch.device("cpu"), offload_type="block_level", num_blocks_per_group=1, use_stream=True)
vae.to(GPU); vae.enable_tiling()
for job, (pos, neg) in zip(JOBS, embeds):
    t = time.time()
    if t - START > 7.5 * 3600:
        print("TIME UP"); break
    try:
        image = Image.open(io.BytesIO(base64.b64decode(job["image"]))).convert("RGB")
        frames = pipe(image=image, prompt_embeds=pos.to(GPU, torch.float16), negative_prompt_embeds=neg.to(GPU, torch.float16), height=H, width=W,
                      num_frames=FRAMES, num_inference_steps=30, guidance_scale=5.0, generator=torch.Generator("cpu").manual_seed(7)).frames[0]
        assert np.isfinite(frames).all() and np.std(frames) > 0.01, "black or broken video"
        export_to_video(frames, f"/kaggle/working/{job['name']}.mp4", fps=24, quality=9)
        print(f"DONE {job['name']} {(time.time() - t) / 60:.1f} min", flush=True)
    except Exception:
        print("FAILED", job["name"], flush=True); traceback.print_exc()
    gc.collect(); torch.cuda.empty_cache()
'''


def kaggle(*args):
    env = {**os.environ, "KAGGLE_API_TOKEN": key("KAGGLE_API_TOKEN") or "", "PYTHONUTF8": "1"}
    r = subprocess.run([str(Path(sys.executable).with_name("kaggle.exe")), *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    return r.returncode, r.stdout + r.stderr


def picture(path):
    im = Image.open(path).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    buf = io.BytesIO()
    im.crop((x, y, x + W, y + H)).save(buf, "WEBP", quality=90, method=6)
    return base64.b64encode(buf.getvalue()).decode()


def missing(vid):
    folder = ROOT / "videos" / vid
    scenes = json.loads((folder / "story.json").read_text(encoding="utf-8"))["scenes"]
    for i, sc in enumerate(scenes, 1):
        image = folder / "images" / f"s{i}.png"
        if image.exists() and not list((folder / "clips").glob(f"s{i}_s*.mp4")):
            yield {"name": f"{vid}_s{i}", "prompt": sc["motion"] + STYLE, "image": picture(image)}


def submit(vids):
    if not key("KAGGLE_API_TOKEN"):
        raise SystemExit("KEYS.txt mein KAGGLE_API_TOKEN dalein")
    if PENDING.exists():
        raise SystemExit("Kaggle par pehle se kaam chal raha hai. Us ke baad dobara dabayein.")
    jobs = [j for v in vids for j in missing(v)][:LIMIT]
    while len(repr(jobs)) > MAX_BYTES:
        jobs.pop()
    if not jobs:
        raise SystemExit("Koi clip baqi nahi")
    user = re.search(r"username: (\S+)", kaggle("config", "view")[1])
    if not user:
        raise SystemExit("Kaggle token kaam nahi kar raha")
    slug = f"{user[1]}/cat-clips-{time.strftime('%m%d-%H%M')}"
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "main.py").write_text(f"JOBS = {jobs!r}\nNEG = {NEG!r}\nW, H, FRAMES = {W}, {H}, {FRAMES}\n{REMOTE}", encoding="utf-8")
        Path(tmp, "kernel-metadata.json").write_text(json.dumps({
            "id": slug, "title": slug.split("/")[1], "code_file": "main.py", "language": "python", "kernel_type": "script", "is_private": True,
            "enable_gpu": True, "enable_internet": True, "dataset_sources": [], "competition_sources": [], "kernel_sources": [], "model_sources": []}))
        code, out = kaggle("kernels", "push", "-p", tmp, "--accelerator", "NvidiaTeslaT4", "-t", 9 * 3600)
    if code or "error" in out.lower():
        raise SystemExit(f"Kaggle ne kaam nahi liya: {out.strip()[-300:]}")
    PENDING.write_text(json.dumps({"slug": slug, "names": [j["name"] for j in jobs], "sent": time.time()}))
    print(f"{len(jobs)} clips Kaggle ko bhej diye, taqreeban {len(jobs) * 20 // 60 + 1} ghante lagenge")


def fetch():
    """Returns True when the job is over, whatever its outcome."""
    if not PENDING.exists():
        print("Kaggle par koi kaam nahi")
        return True
    job = json.loads(PENDING.read_text())
    _, status = kaggle("kernels", "status", job["slug"])
    if not re.search(r"COMPLETE|ERROR|CANCEL", status):
        print("Kaggle par abhi ban rahe hain:", status.strip()[-120:])
        return False
    got = []
    with tempfile.TemporaryDirectory() as tmp:
        kaggle("kernels", "output", job["slug"], "-p", tmp)
        for name in job["names"]:
            vid, scene = name.split("_")
            src, folder = Path(tmp, f"{name}.mp4"), ROOT / "videos" / vid / "clips"
            if src.exists() and not list(folder.glob(f"{scene}_s*.mp4")):
                shutil.copy(src, folder / f"{scene}_s7.mp4")
                got.append(name)
        for log in Path(tmp).glob("*.log"):
            shutil.copy(log, ROOT / "videos" / "kaggle_last.log")
    PENDING.unlink()
    print(f"Kaggle se {len(got)}/{len(job['names'])} clips aa gaye")
    return True


if __name__ == "__main__":
    submit(sys.argv[2:]) if sys.argv[1] == "submit" else fetch()
