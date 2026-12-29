"""Mano Studio: a control panel that runs only on this computer.

Usage: double-click Dashboard.bat (or: python dashboard/server.py), then open http://127.0.0.1:8765
"""
import json, os, random, re, shutil, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from animate import key  # noqa: E402

VIDEOS, IDEAS, SETTINGS = ROOT / "videos", ROOT / "brain" / "ideas.json", ROOT / "brain" / "settings.json"
PORT = 8765
URL = f"http://127.0.0.1:{PORT}"
lock = threading.RLock()
wake = threading.Condition(lock)
queue, recent = [], []          # jobs waiting, jobs finished
current = None                  # job running now


def load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def store(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def settings():
    return {"autopilot": True, "auto_upload": True, "auto_trends": True, "auto_story": True, "auto_ok": True, "auto_make": False, **load(SETTINGS, {})}


def story_path(vid):
    p = VIDEOS / vid / "story.json"
    if not re.fullmatch(r"\d{4}", vid) or not p.exists():
        raise ValueError("Yeh video nahi mili")
    return p


def change_story(vid, **fields):
    data = load(story_path(vid), {})
    data.update(fields)
    store(story_path(vid), data)
    return data


def newest(folder, pattern):
    found = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def media(vid, path):
    return f"/media/{vid}/{path.relative_to(VIDEOS / vid).as_posix()}?v={int(path.stat().st_mtime)}" if path else None


PENDING = VIDEOS / "kaggle_job.json"


def on_kaggle(vid):
    return sum(n.startswith(vid) for n in load(PENDING, {"names": []})["names"])


def describe(vid):
    folder, s = VIDEOS / vid, load(story_path(vid), {})
    scenes, made = [], 0
    for i, sc in enumerate(s["scenes"], 1):
        image, clip = folder / "images" / f"s{i}.png", newest(folder / "clips", f"s{i}_s*.mp4")
        made = max(made, clip.stat().st_mtime if clip else 0)
        scenes.append({"n": i, "image_text": sc["image"], "motion": sc["motion"], "caption": sc.get("caption") or "",
                       "image": media(vid, image if image.exists() else None), "clip": media(vid, clip)})
    images, clips = sum(bool(x["image"]) for x in scenes), sum(bool(x["clip"]) for x in scenes)
    final, draft = folder / "video.mp4", folder / "draft.mp4"
    fresh = final.exists() and clips == 8 and final.stat().st_mtime >= max(made, s.get("edited_at", 0))
    if s.get("youtube"):
        stage = "posted"
    elif s["status"] != "approved":
        stage = s["status"]
    elif images < 8:
        stage = "images"
    elif clips < 8:
        stage = "clips"
    elif not fresh:
        stage = "render"
    else:
        stage = "ready" if s.get("publish_ok") else "final_ok"
    return {"id": vid, "title": s["title"], "summary": s["summary_roman_urdu"], "idea": s.get("idea", ""), "stage": stage,
            "approved_by": s.get("approved_by"), "backup": s.get("written_by") == "groq", "score": s["review"].get("total"), "comment": s["review"].get("comment_roman_urdu", ""),
            "images": images, "clips": clips, "scenes": scenes, "seo": s.get("seo"), "auto": s.get("auto", False), "youtube": s.get("youtube"),
            "problems": {k: p for k, p in s.get("image_check", {}).items() if p != "ok"}, "checked": len(s.get("image_check", {})) == 8, "on_kaggle": on_kaggle(vid),
            "video": media(vid, final if fresh else draft if draft.exists() else None), "is_draft": not fresh}


def connected():
    return (ROOT / "youtube_token.json").exists()


def state():
    videos = []
    for p in sorted(VIDEOS.glob("[0-9][0-9][0-9][0-9]/story.json"), reverse=True):
        try:
            videos.append(describe(p.parent.name))
        except (KeyError, json.JSONDecodeError):
            pass  # being written right now
    show = lambda j: {k: j[k] for k in ("id", "kind", "vid", "label", "log", "result", "started")}
    return {"ideas": load(IDEAS, []), "videos": videos, "settings": settings(), "current": show(current) if current else None,
            "queue": [show(j) for j in queue], "recent": [show(j) for j in recent[-6:]][::-1], "now": time.time(),
            "keys": {"tasveerein": bool(key("CLOUDFLARE_ACCOUNT_ID") and key("CLOUDFLARE_API_TOKEN")), "clips": bool(key("HF_TOKEN")), "backup (Groq)": bool(key("GROQ_API_KEY")), "YouTube": connected()}}


# ---------- jobs, one at a time ----------
LABEL = {"youtube": "YouTube ka kaam ho raha hai", "kaggle": "Clips Kaggle ko bheje ja rahe hain", "seo": "Title aur description likhe ja rahe hain", "trends": "Trending topics dhunde ja rahe hain", "story": "Kahani likhi ja rahi hai", "images": "Tasveerein ban rahi hain", "clips": "Clips ban rahe hain", "render": "Video jud rahi hai"}


def enqueue(kind, vid=None, idea=None, seed=None, daily=False):
    for j in queue + ([current] if current else []):
        if (j["kind"], j["vid"], j["idea"] and j["idea"]["id"]) == (kind, vid, idea and idea["id"]) and not (seed and j is current):
            return
    queue.append({"id": random.randrange(10**9), "kind": kind, "vid": vid, "idea": idea, "seed": seed, "label": LABEL[kind],
                  "log": [], "result": "", "started": None, "proc": None, "stopped": False, "daily": daily})
    wake.notify_all()


def set_idea(idea, **fields):
    if idea:
        ideas = load(IDEAS, [])
        for i in ideas:
            if i["id"] == idea["id"]:
                i.update(fields)
        store(IDEAS, ideas)


def finish(job, code):
    """Decide what a finished job means and what comes next."""
    kind, vid, text = job["kind"], job["vid"], "\n".join(job["log"])
    if job["stopped"]:
        job["result"] = "Aap ne rok diya"
        return set_idea(job["idea"], status="new")
    if code:
        job["result"] = "Masla aaya: " + (job["log"][-1] if job["log"] else "wajah maloom nahi")
        return set_idea(job["idea"], status="new")
    if kind == "story":
        found = re.search(r"(\d{4})[\\/]story\.md", text)
        if not found:
            job["result"] = "Masla aaya: kahani save nahi hui"
            return set_idea(job["idea"], status="new")
        vid = job["vid"] = found[1]
        data = change_story(vid, idea=job["idea"]["text"] if job["idea"] else "")
        if not settings()["auto_ok"] and data["status"] == "approved":
            data = change_story(vid, status="needs_owner", approved_by=None)
        set_idea(job["idea"], status="done", video=vid)
        job["result"] = "Kahani tayyar: " + data["title"]
    if kind == "trends":
        found = load(ROOT / "brain" / "trends.json", {})["topics"]
        new = [{"id": random.randrange(10**9), "text": t["idea"], "status": "new", "video": None, "topic": t["topic"], "why": t["why_now"],
                "source": t["source_url"], "found": time.time()} for t in found]
        # untouched trending ideas go stale after three days; the owner's own ideas never expire
        kept = [i for i in load(IDEAS, []) if not (i.get("found") and i["status"] == "new" and time.time() - i["found"] > 3 * 86400)]
        store(IDEAS, new + kept)
        job["result"] = f"{len(new)} naye topics mile"
        if job["daily"] and new and settings()["auto_story"]:
            enqueue("story", idea=new[0])
        return
    if kind in ("kaggle", "seo", "youtube"):
        job["result"] = job["log"][-1] if job["log"] else "Ho gaya"
        return
    d = describe(vid)
    if kind == "render" and not d["seo"]:
        enqueue("seo", vid)
    if kind == "images":
        job["result"] = f"{d['images']}/8 tasveerein tayyar"
    elif kind == "clips":
        job["result"] = f"{d['clips']}/8 clips tayyar" + ("" if d["clips"] == 8 else ". Aaj ki free limit khatam, kal dobara dabayein" if "quota" in text.lower() else ". Baqi nahi bane, dobara dabayein")
    elif kind == "render":
        job["result"] = "Draft tayyar" if d["is_draft"] else "Video tayyar"
    follow = {"images": "story", "clips": "images", "render": "clips"}
    if settings()["auto_make"] and follow.get(d["stage"]) == kind:
        enqueue(d["stage"], vid)


def worker():
    global current
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    while True:
        with lock:
            while not queue:
                wake.wait()
            job = current = queue.pop(0)
            job["started"] = time.time()
            args = [job["idea"]["text"] if job["idea"] else ""] if job["kind"] == "story" else [] if job["kind"] == "trends" else [job["vid"] or "connect"] + ([str(job["seed"])] if job["seed"] else [])
            script = "kaggle_clips.py" if job["kind"] == "kaggle" else f"{job['kind']}.py"
            if job["kind"] == "kaggle":
                args = ["submit", job["vid"]]
            set_idea(job["idea"], status="writing")
        code = 1
        try:
            if job["kind"] == "render":
                with lock:
                    change_story(job["vid"], publish_ok=False)
            job["proc"] = subprocess.Popen([sys.executable, str(ROOT / script), *args], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if job["stopped"]:
                kill(job)
            for line in job["proc"].stdout:
                if line.strip():
                    job["log"] = (job["log"] + [line.strip()[:300]])[-60:]
            code = job["proc"].wait()
        except Exception as e:
            job["log"].append(str(e)[:300])
        with lock:
            current = None
            try:
                finish(job, code)
            except Exception as e:
                job["result"] = f"Masla aaya: {e}"
            recent.append(job)


tried = {}  # (day, video, step) -> how often the autopilot started it


def autopilot(today):
    """Take the next step of today's video. Nothing the owner rejected or the picture check failed goes further by itself."""
    videos = [describe(p.parent.name) for p in VIDEOS.glob("[0-9][0-9][0-9][0-9]/story.json")]

    def start(step, v, limit):
        n = tried.get((today, v["id"], step), 0)
        if n >= limit:
            return False
        tried[today, v["id"], step] = n + 1
        enqueue(step, v["id"])
        return True

    # at most one upload a day; a video the owner approved goes first
    if connected() and not any(v["youtube"] and v["youtube"]["date"] == today for v in videos):
        for v in sorted(videos, key=lambda v: (v["stage"] != "ready", v["id"])):
            if v["seo"] and (v["stage"] == "ready" or v["stage"] == "final_ok" and settings()["auto_upload"] and v["checked"] and not v["problems"]):
                if start("youtube", v, 2):
                    return
    for v in videos:
        if not v["auto"]:
            continue
        if v["stage"] == "images" or v["stage"] == "clips" and not v["checked"]:
            if start("images", v, 2):
                return
        elif v["problems"]:
            continue  # waits for the owner
        elif v["stage"] == "clips" and not v["on_kaggle"]:
            if start("clips", v, 1) or not PENDING.exists() and start("kaggle", v, 2):
                return
        elif v["stage"] == "render":
            if start("render", v, 2):
                return
        elif v["stage"] == "final_ok" and not v["seo"]:
            if start("seo", v, 2):
                return
    # one good new video a day: the furthest along, then the best score
    chosen = settings().get("chosen", {})
    if chosen.get("day") != today:
        chosen = {"day": today, "ids": []}
    if any(not describe(i)["problems"] for i in chosen["ids"] if (VIDEOS / i / "story.json").exists()) or len(chosen["ids"]) >= 3:
        return
    free = [v for v in videos if not v["auto"] and not v["problems"]]
    pool = [v for v in free if v["stage"] in ("images", "clips", "render")] or [v for v in free if v["stage"] == "needs_owner" and not v["backup"]]
    if pool:
        v = max(pool, key=lambda v: (v["clips"], v["images"], v["score"] or 0))
        change_story(v["id"], auto=True, **({"status": "approved", "approved_by": "autopilot"} if v["stage"] == "needs_owner" else {}))
        store(SETTINGS, {**settings(), "chosen": {"day": today, "ids": chosen["ids"] + [v["id"]]}})


def daily():
    """Once a day, while the dashboard is open, look for new topics."""
    while True:
        with lock:
            s, today = settings(), time.strftime("%Y-%m-%d")
            if s["auto_trends"] and s.get("last_trends") != today:
                store(SETTINGS, {**s, "last_trends": today})
                enqueue("trends", daily=True)
            if s["autopilot"] and not queue and not current:
                try:
                    autopilot(today)
                except Exception as e:
                    print("autopilot:", e, flush=True)
        time.sleep(60)


def collect():
    """Every ten minutes, bring home clips that Kaggle has finished, then join the videos that became complete."""
    while True:
        if PENDING.exists():
            names = load(PENDING, {"names": []})["names"]
            subprocess.run([sys.executable, str(ROOT / "kaggle_clips.py"), "fetch"], cwd=ROOT, capture_output=True, stdin=subprocess.DEVNULL,
                           env={**os.environ, "PYTHONUTF8": "1"}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if not PENDING.exists():
                with lock:
                    for vid in sorted({n.split("_")[0] for n in names}):
                        if describe(vid)["stage"] == "render":
                            enqueue("render", vid)
        time.sleep(600)


def kill(job):
    """Stop our own job and the programs it started."""
    if job["proc"] and job["proc"].poll() is None:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(job["proc"].pid)], capture_output=True)


# ---------- buttons ----------
def act(name, d):
    vid = str(d.get("vid", ""))
    if name == "idea_add":
        text = " ".join(str(d["text"]).split())[:600]
        if not text:
            raise ValueError("Pehle idea likhein")
        idea = {"id": random.randrange(10**9), "text": text, "status": "new", "video": None}
        store(IDEAS, load(IDEAS, []) + [idea])
        if d.get("run"):
            enqueue("story", idea=idea)
    elif name in ("idea_run", "idea_delete"):
        idea = next((i for i in load(IDEAS, []) if i["id"] == d["id"]), None)
        if idea is None:
            raise ValueError("Yeh idea nahi mila")
        if any(j["idea"] and j["idea"]["id"] == idea["id"] for j in queue + ([current] if current else [])):
            raise ValueError("Is idea par kaam chal raha hai")
        if name == "idea_run":
            enqueue("story", idea=idea)
        else:
            store(IDEAS, [i for i in load(IDEAS, []) if i["id"] != idea["id"]])
    elif name == "trends":
        enqueue("trends")
    elif name == "yt_connect":
        enqueue("youtube")
    elif name == "surprise":
        enqueue("story")
    elif name == "status":
        if d["status"] not in ("approved", "rejected", "needs_owner"):
            raise ValueError("Ghalat halat")
        change_story(vid, status=d["status"], approved_by="owner" if d["status"] == "approved" else None, publish_ok=False)
        stage = describe(vid)["stage"]
        if d["status"] == "approved" and settings()["auto_make"] and stage in ("images", "clips", "render"):
            enqueue(stage, vid)
    elif name == "publish_ok":
        if d["ok"] and describe(vid)["stage"] not in ("final_ok", "ready"):
            raise ValueError("Pehle poori video banni chahiye")
        change_story(vid, publish_ok=bool(d["ok"]))
    elif name == "run":
        v = describe(vid)
        if d["step"] not in ("images", "clips", "render", "kaggle", "seo") or v["stage"] in ("needs_owner", "rejected"):
            raise ValueError("Pehle kahani OK karein")
        if d["step"] not in ("images", "seo") and v["images"] < 8:
            raise ValueError("Pehle 8 tasveerein banni chahiye")
        enqueue(d["step"], vid)
    elif name == "redo":
        n, kind = int(d["scene"]), d["kind"]
        if kind not in ("images", "clips") or not 1 <= n <= 8:
            raise ValueError("Ghalat scene")
        if describe(vid)["stage"] in ("needs_owner", "rejected"):
            raise ValueError("Pehle kahani OK karein")
        if current and current["vid"] == vid:
            raise ValueError("Is video par kaam chal raha hai, thora intezar karein")
        folder = VIDEOS / vid
        old = list((folder / "clips").glob(f"s{n}_s*.mp4")) + ([folder / "images" / f"s{n}.png"] if kind == "images" else [])
        (folder / "tries").mkdir(exist_ok=True)
        for f in old:  # kept, never deleted
            if f.exists():
                shutil.move(f, folder / "tries" / f"{int(time.time())}_{f.name}")
        change_story(vid, publish_ok=False, edited_at=time.time())
        enqueue(kind, vid, seed=random.randrange(10, 99999))
    elif name == "scene":
        data = load(story_path(vid), {})
        sc = data["scenes"][int(d["scene"]) - 1]
        for field in ("image", "motion", "caption"):
            sc[field] = str(d[field]).strip()[:2000]
        if not sc["image"] or not sc["motion"]:
            raise ValueError("Tasveer aur harkat khali nahi ho sakti")
        change_story(vid, scenes=data["scenes"], publish_ok=False, edited_at=time.time())
    elif name == "setting":
        if d["name"] not in ("autopilot", "auto_upload", "auto_trends", "auto_story", "auto_ok", "auto_make"):
            raise ValueError("Ghalat setting")
        store(SETTINGS, {**settings(), d["name"]: bool(d["value"])})
    elif name == "stop":
        job = next((j for j in queue if j["id"] == d["id"]), None)
        if job:
            queue.remove(job)
        elif current and current["id"] == d["id"]:
            current["stopped"] = True
            kill(current)
    else:
        raise ValueError("Yeh button nahi pehchana")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def reply(self, code, body, kind="application/json", extra=()):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store"), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Other websites open in the browser must not be able to read or press anything here."""
        return self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def do_GET(self):
        path = self.path.split("?")[0]
        if not self.local():
            return self.reply(403, {"error": "no"})
        if path == "/":
            return self.reply(200, (Path(__file__).parent / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/state":
            with lock:
                data = state()
            return self.reply(200, data)
        m = re.fullmatch(r"/media/(\d{4})/((?:images/s\d\.png)|(?:clips/s\d_s\d+\.mp4)|draft\.mp4|video\.mp4)", path)
        f = VIDEOS / m[1] / m[2] if m else None
        if not f or not f.exists():
            return self.reply(404, {"error": "nahi mila"})
        data, kind = f.read_bytes(), "image/png" if f.suffix == ".png" else "video/mp4"
        r = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if r and int(r[1]) < len(data):
            a, b = int(r[1]), min(int(r[2] or len(data) - 1), len(data) - 1)
            return self.reply(206, data[a:b + 1], kind, [("Accept-Ranges", "bytes"), ("Content-Range", f"bytes {a}-{b}/{len(data)}")])
        self.reply(200, data, kind, [("Accept-Ranges", "bytes")])

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(size, 100_000))
        origin = self.headers.get("Origin")
        if (not self.local() or size > 100_000 or self.headers.get("Content-Type") != "application/json"
                or origin not in (None, URL, f"http://localhost:{PORT}")):
            return self.reply(403, {"error": "no"})
        try:
            with lock:
                act(self.path.removeprefix("/api/"), json.loads(body))
                data = state()
            self.reply(200, data)
        except (ValueError, KeyError, TypeError, IndexError, OSError) as e:
            self.reply(400, {"error": str(e) if type(e) is ValueError else "Yeh nahi ho saka, dobara koshish karein"})


class Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


if __name__ == "__main__":
    quiet = "--no-browser" in sys.argv
    try:
        server = Server(("127.0.0.1", PORT), Handler)
    except OSError:
        print("Dashboard pehle se chal raha hai:", URL)
        quiet or webbrowser.open(URL)
        raise SystemExit
    store(IDEAS, [{**i, "status": "new" if i["status"] == "writing" else i["status"]} for i in load(IDEAS, [])])
    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=collect, daemon=True).start()
    if "--no-daily" not in sys.argv:
        threading.Thread(target=daily, daemon=True).start()
    print(f"Mano Studio chal raha hai: {URL}\nYeh window khuli rakhein. Band karne se kaam ruk jayega.", flush=True)
    quiet or webbrowser.open(URL)
    server.serve_forever()
