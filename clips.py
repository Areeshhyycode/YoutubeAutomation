"""Animate every scene image of a video. Safe to re-run: finished clips are skipped, and it stops when the free quota is used up.

Usage: python clips.py 0004 [seed]
"""
import json, sys

from animate import ROOT, animate, token

STYLE = " Realistic cats with natural weight and fur, serious faces, mouths closed, smooth motion, stable room and objects."


def main(vid, seed=7):
    if not token():
        raise SystemExit("KEYS.txt mein HF_TOKEN dalein")
    folder = ROOT / "videos" / vid
    scenes = json.loads((folder / "story.json").read_text(encoding="utf-8"))["scenes"]
    left = []
    for i, scene in enumerate(scenes, 1):
        if list((folder / "clips").glob(f"s{i}_s*.mp4")):
            continue
        if left:
            left.append(i)
            continue
        for attempt in (1, 2):
            try:
                animate(f"s{i}", scene["motion"] + STYLE, seed=seed, folder=folder)
                break
            except Exception as e:
                print(f"s{i} attempt {attempt}: {str(e)[:300]}", flush=True)
                if "quota" in str(e).lower() or "limit" in str(e).lower() or attempt == 2:
                    left.append(i)
                    break
    print("baqi scenes:", left or "koi nahi")
    return not left


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 7)
