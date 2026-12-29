"""Draw every scene of a video with FLUX.2 klein on Cloudflare's free tier, using the two cats as references.

Usage: python images.py 0003 [seed]     (safe to re-run: images that passed the check are skipped)
"""
import base64, io, json, shutil, sys, tempfile, time
from pathlib import Path

import httpx
from PIL import Image

from animate import ROOT, key

MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
GOOD = 7  # out of 10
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


def check(scene, path, logline):
    """A Claude reviewer looks at the picture. Returns None when it cannot, for example when the daily limit is used up."""
    from story import ask, text
    schema = {"type": "object", "additionalProperties": False, "required": ["score", "problem", "better_description"], "properties": {
        "score": {"type": "integer", "minimum": 1, "maximum": 10}, "problem": text, "better_description": text}}
    system = """You check pictures for a cat comedy before they are published. Open the image file with the Read tool and look carefully.
score 7 to 10: a viewer understands the scene, and nothing important is wrong. 5 or 6: a clear mistake. 1 to 4: broken or misleading.
Always a clear mistake: the wrong number of cats, the white cat wearing a bandana, a cat wearing clothes, two white-cat eyes of the same colour when both are clearly visible,
extra limbs or tails, readable text or logos, photographs of real-looking people, a key object missing or drawn as something else (for example a snow sculpture that looks like a living cat).
Ignore small differences in pose, background and light.
problem: one short sentence in simple Roman Urdu, empty if fine.
better_description: the scene rewritten for the image model so that the mistake does not happen again: short, plain and literal, positions left and right, the most important thing first. Never describe what should be absent; describe what should be there."""
    with tempfile.TemporaryDirectory() as tmp:
        small = Path(tmp) / "scene.jpg"
        im = Image.open(path).convert("RGB")
        im.thumbnail((720, 1260))
        im.save(small, quality=90)
        try:
            return ask(system, f"Image file: {small}\nStory: {logline}\nThis scene should show: {scene['image']}\nCats in it: {scene['cats']}\n"
                       f"Characters: {LOOK['mano']} {LOOK['lilu']}\nNext the scene moves like this: {scene['motion']}", schema, tools="Read", model="sonnet")
        except SystemExit as e:
            print(f"Tasveer check nahi ho saki: {e}", flush=True)
            return None


def remember(folder, n, verdict, description=None):
    f = folder / "story.json"
    s = json.loads(f.read_text(encoding="utf-8"))  # read again: the owner may have edited it meanwhile
    s.setdefault("image_check", {})[str(n)] = verdict
    if description:
        s["scenes"][n - 1]["image"] = description
    f.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


def main(vid, seed=7):
    if not (key("CLOUDFLARE_ACCOUNT_ID") and key("CLOUDFLARE_API_TOKEN")):
        raise SystemExit("KEYS.txt mein Cloudflare ka Account ID aur Token dalein")
    folder = ROOT / "videos" / vid
    story = json.loads((folder / "story.json").read_text(encoding="utf-8"))
    if story["status"] != "approved":
        raise SystemExit("Yeh kahani abhi OK nahi hui")
    (folder / "tries").mkdir(exist_ok=True)
    for i, scene in enumerate(story["scenes"], 1):
        dest = folder / "images" / f"s{i}.png"
        if dest.exists() and (story.get("image_check", {}).get(str(i)) == "ok" or list((folder / "clips").glob(f"s{i}_s*.mp4"))):
            continue
        best = None
        for attempt in range(3):
            if attempt or not dest.exists():
                draw(scene, dest, seed + 14 * attempt)
            result = check(scene, dest, story["logline"])
            if result is None:
                remember(folder, i, "not checked")
                break
            copy = folder / "tries" / f"auto_s{i}_{attempt}.png"
            shutil.copy(dest, copy)
            if best is None or result["score"] > best[0]:
                best = (result["score"], copy, scene["image"], result["problem"])
            print(f"tasveer {i}: {result['score']}/10 {result['problem']}", flush=True)
            if result["score"] >= GOOD:
                break
            scene = {**scene, "image": result["better_description"]}
        if best:
            shutil.copy(best[1], dest)
            remember(folder, i, "ok" if best[0] >= GOOD else best[3] or "kamzor", best[2])


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7)
