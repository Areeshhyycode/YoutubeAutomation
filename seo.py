"""Write the title, description, tags and thumbnail text for one video.

Usage: python seo.py 0004     ->  saved as "seo" in videos/0004/story.json
"""
import json, sys

from story import BRAIN, VIDEOS, ask, text

SEO = {"type": "object", "additionalProperties": False, "required": ["titles", "best", "description", "tags", "thumbnail_text"], "properties": {
    "titles": {"type": "array", "minItems": 10, "maxItems": 10, "items": text}, "best": text, "description": text,
    "tags": {"type": "array", "maxItems": 15, "items": text}, "thumbnail_text": text}}
SYSTEM = """You package YouTube Shorts for the "Evil Mano and Lilu Show": silent comedies about Mano, a chubby orange cat who thinks he is a criminal mastermind, and Lilu, the white cat who judges him.
Write in simple, funny English for viewers in any country. Follow the rules you are given. best is the strongest of your ten titles, copied exactly; do not give the ending away.
description: two or three short lines about the story, then the line "The visuals are made with AI.", then a last line with exactly three hashtags, one of them #shorts."""


def main(vid):
    path = VIDEOS / vid / "story.json"
    s = json.loads(path.read_text(encoding="utf-8"))
    story = {"title": s["title"], "logline": s["logline"], "scenes": [[c["image"], c["motion"], c.get("caption")] for c in s["scenes"]]}
    seo = ask(SYSTEM, (BRAIN / "title_rules.md").read_text(encoding="utf-8") + "\n\n# The finished video\n" + json.dumps(story, ensure_ascii=False), SEO)
    if len(seo["best"]) > 100:
        seo["best"] = min(seo["titles"], key=len)[:100]
    s = json.loads(path.read_text(encoding="utf-8"))  # read again: the owner may have edited it meanwhile
    s["seo"] = seo
    path.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Title:", seo["best"])


if __name__ == "__main__":
    main(sys.argv[1])
