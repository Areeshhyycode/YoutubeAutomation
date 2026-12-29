"""Draw every scene of a video with FLUX.2 klein on Cloudflare's free tier, using the two cats as references.

Usage: python images.py 0003 [seed]     (safe to re-run: finished images are skipped)
"""
import base64, io, json, sys, time
from pathlib import Path

import httpx
from PIL import Image

from animate import ROOT, key

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
REF = ROOT / "characters" / "realistic"
LOOK = {
    "mano": "The orange cat: very chubby orange tabby British Shorthair, heavy round cheeks, amber half-closed smug eyes, black bandana around the neck.",
    "lilu": "The white cat: chubby round pure white British Shorthair, slightly smaller, the eye on the left side of the image is blue, the eye on the right side is golden amber, both clearly lit; thin pearl collar, no bandana.",
}


def references(cats):
    """Small crops of the approved cats (the model takes inputs up to 512 px)."""
    out = []
    if cats in ("mano", "both"):
        out.append(("mano", Image.open(REF / "both.png").convert("RGB").crop((95, 440, 525, 1460))))
    if cats in ("lilu", "both"):
        out.append(("lilu", Image.open(REF / "pudding.png").convert("RGB").crop((190, 320, 770, 1470))))
    for _, im in out:
        im.thumbnail((512, 512), Image.LANCZOS)
    return out


def draw(scene, dest, seed):
    refs = references(scene["cats"])
    who = " ".join(f"{LOOK[n]} Copy this cat exactly from image {i}." for i, (n, _) in enumerate(refs, 1))
    count = {"both": "Exactly two cats.", "none": "No cats."}.get(scene["cats"], "Exactly one cat.")
    prompt = (f"Photorealistic film still. {scene['image']} {who} {count} Real cat anatomy, one tail each, natural fur, deadpan serious faces, "
              "cat eye level camera, natural light, vertical composition. The cats are bare animals wearing only the bandana or the pearl collar; "
              "any garment in the scene is an object, never worn by a cat. No text, no logo.")
    form = [("prompt", (None, prompt)), ("width", (None, "768")), ("height", (None, "1344")), ("seed", (None, str(seed)))]
    for i, (n, im) in enumerate(refs):
        buf = io.BytesIO()
        im.save(buf, "PNG")
        form.append((f"input_image_{i}", (f"{n}.png", buf.getvalue(), "image/png")))
    url = f"https://api.cloudflare.com/client/v4/accounts/{key('CLOUDFLARE_ACCOUNT_ID')}/ai/run/{MODEL}"
    error = ""
    for attempt in range(3):
        try:
            r = httpx.post(url, headers={"Authorization": f"Bearer {key('CLOUDFLARE_API_TOKEN')}"}, files=form, timeout=180)
            if r.status_code == 200:
                data = r.json()
                Image.open(io.BytesIO(base64.b64decode((data.get("result") or data)["image"]))).convert("RGB").save(dest)
                return
            error = f"{r.status_code}: {r.text[:300]}"
            if r.status_code in (400, 401, 403):
                break
        except httpx.HTTPError as e:
            error = type(e).__name__
        time.sleep(10 * (attempt + 1))
    raise SystemExit(f"{dest.stem} nahi bani. {error}")


def main(vid, seed=7):
    if not (key("CLOUDFLARE_ACCOUNT_ID") and key("CLOUDFLARE_API_TOKEN")):
        raise SystemExit("KEYS.txt mein Cloudflare ka Account ID aur Token dalein")
    folder = ROOT / "videos" / vid
    story = json.loads((folder / "story.json").read_text(encoding="utf-8"))
    if story["status"] != "approved":
        raise SystemExit("Yeh kahani abhi OK nahi hui")
    for i, scene in enumerate(story["scenes"], 1):
        dest = folder / "images" / f"s{i}.png"
        if not dest.exists():
            draw(scene, dest, seed)
            print("ban gayi:", dest.name, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7)
