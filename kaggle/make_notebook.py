"""Builds a self-contained Kaggle notebook: one scene image -> one animated clip."""
import ast, base64, io, json, sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
W, H = 544, 960
scene = sys.argv[1] if len(sys.argv) > 1 else "png9"
PROMPT = ("Cute 3D animated film. The chubby orange cat with cream on his mouth freezes in guilt, his eyes dart left "
          "and right, he slowly licks the cream off his lips, gulps, then gives a nervous fake smile. His round cheeks "
          "and belly jiggle slightly. Static camera, warm cinematic light, smooth expressive character animation.")
NEG = ("static image, frozen, blurry, low quality, distorted face, deformed, extra limbs, extra paws, extra tail, "
       "morphing, flickering, text, subtitles, watermark, color shift, overexposed, talking")

im = Image.open(ROOT / "scenes" / f"{scene}.png").convert("RGB")
s = max(W / im.width, H / im.height)
im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
x, y = (im.width - W) // 2, (im.height - H) // 2
im = im.crop((x, y, x + W, y + H))
buf = io.BytesIO(); im.save(buf, "JPEG", quality=95)
b64 = base64.b64encode(buf.getvalue()).decode()

cells = []
def code(src): ast.parse(src.replace("!pip", "#pip").replace("!df", "#df")); cells.append(("code", src.strip()))
def md(src): cells.append(("markdown", src.strip()))

md("# Evil Mango: animation test\nKuch badalne ki zaroorat nahi. Aakhir mein `mango_test.mp4` banegi.")
code('''
import os, torch, urllib.request
os.environ["HF_HOME"] = "/tmp/hf"
if not torch.cuda.is_available():
    raise SystemExit("GPU OFF HAI: Settings > Accelerator > GPU T4 x2 chunein, phir dobara Run karein")
for i in range(torch.cuda.device_count()):
    print(torch.cuda.get_device_name(i), round(torch.cuda.get_device_properties(i).total_memory / 1e9, 1), "GB")
if "T4" not in torch.cuda.get_device_name(0):
    print("Note: yeh file T4 x2 ke liye bani hai")
try:
    urllib.request.urlopen("https://huggingface.co", timeout=15)
    print("Internet theek hai")
except Exception as e:
    raise SystemExit(f"INTERNET OFF HAI: Settings > Internet > On karein ({e})")
!df -h /tmp /kaggle/working
!pip install -q -U diffusers accelerate ftfy imageio imageio-ffmpeg
''')
code(f'''
import base64, io
from PIL import Image
image = Image.open(io.BytesIO(base64.b64decode("{b64}"))).convert("RGB")
PROMPT = {PROMPT!r}
NEG = {NEG!r}
W, H, FRAMES, STEPS = {W}, {H}, 81, 30
image
''')
code('''
import gc, time, torch
from transformers import UMT5EncoderModel
from diffusers import WanImageToVideoPipeline
MODEL = "Wan-AI/Wan2.2-TI2V-5B-Diffusers"
t0 = time.time()

# Step 1: text encoder alone, then free it (it does not fit beside the video model)
enc = UMT5EncoderModel.from_pretrained(MODEL, subfolder="text_encoder", torch_dtype=torch.bfloat16)
pipe = WanImageToVideoPipeline.from_pretrained(MODEL, text_encoder=enc, transformer=None, vae=None)
def encode(dev):
    enc.to(dev)
    with torch.no_grad():
        return pipe.encode_prompt(PROMPT, NEG, True, max_sequence_length=512, device=torch.device(dev))
try:
    pos, neg = encode("cuda:0")
except torch.cuda.OutOfMemoryError:
    print("GPU memory kam, CPU par kar raha hai (slow)")
    torch.cuda.empty_cache()
    pos, neg = encode("cpu")
pos, neg = pos.float().cpu(), neg.float().cpu()
assert torch.isfinite(pos).all() and torch.isfinite(neg).all(), "text encoder ne ghalat values deen"
enc.to("cpu"); del enc, pipe; gc.collect(); torch.cuda.empty_cache()
print(f"Step 1 done: {(time.time() - t0) / 60:.1f} min")
''')
code('''
from diffusers import AutoencoderKLWan, WanTransformer3DModel
t0 = time.time()
vae = AutoencoderKLWan.from_pretrained(MODEL, subfolder="vae", torch_dtype=torch.float32)
dit = WanTransformer3DModel.from_pretrained(MODEL, subfolder="transformer", torch_dtype=torch.float16)
pipe = WanImageToVideoPipeline.from_pretrained(MODEL, text_encoder=None, tokenizer=None, vae=vae, transformer=dit)
# Stream the model through the GPU a few blocks at a time so it fits in 16 GB
dit.enable_group_offload(onload_device=torch.device("cuda:0"), offload_device=torch.device("cpu"),
                         offload_type="block_level", num_blocks_per_group=2, use_stream=True)
vae.to("cuda:0"); vae.enable_tiling()
print(f"Step 2 done: {(time.time() - t0) / 60:.1f} min")
''')
code('''
import numpy as np
from diffusers.utils import export_to_video
from IPython.display import Video, display
t0 = time.time()
frames = pipe(image=image, prompt_embeds=pos.to("cuda:0", torch.float16), negative_prompt_embeds=neg.to("cuda:0", torch.float16),
              height=H, width=W, num_frames=FRAMES, num_inference_steps=STEPS, guidance_scale=5.0,
              generator=torch.Generator("cpu").manual_seed(7)).frames[0]
assert np.isfinite(frames).all() and np.std(frames) > 0.01, "video kaali ya kharab bani"
export_to_video(frames, "/kaggle/working/mango_test.mp4", fps=24, quality=9)
print(f"HO GAYA! {(time.time() - t0) / 60:.1f} min, max GPU {torch.cuda.max_memory_allocated() / 1e9:.1f} GB")
display(Video("/kaggle/working/mango_test.mp4", embed=True, width=360))
''')

nb = {"nbformat": 4, "nbformat_minor": 4,
      "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                   "language_info": {"name": "python"},
                   "kaggle": {"accelerator": "nvidiaTeslaT4", "dataSources": [], "isInternetEnabled": True,
                              "isGpuEnabled": True, "language": "python", "sourceType": "notebook"}},
      "cells": [{"cell_type": t, "metadata": {}, "source": s.splitlines(True),
                 **({"execution_count": None, "outputs": []} if t == "code" else {})} for t, s in cells]}
out = ROOT / "kaggle" / "mango_test.ipynb"
out.write_text(json.dumps(nb), encoding="utf-8")
print(out, out.stat().st_size, "bytes", len(cells), "cells")
