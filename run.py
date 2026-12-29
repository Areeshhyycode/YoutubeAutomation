"""One command: write a story, let Claude approve it, then draw its 8 images.

Usage: python run.py ["optional idea"]
If an approved story still needs images, that one is finished first.
"""
import utils.clients
import utils.http_session
import utils.transport
import utils.session
import json

import images, story


def unfinished():
    for f in sorted(story.VIDEOS.glob("*/story.json")):
        if json.loads(f.read_text(encoding="utf-8"))["status"] == "approved" and len(list((f.parent / "images").glob("s*.png"))) < 8:
            return f.parent.name


if __name__ == "__main__":
    vid, ok = unfinished(), True
    if not vid:
        vid, ok = story.main()
    print("video", vid, flush=True)
    if ok:
        images.main(vid)
