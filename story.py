"""Write tonight's story: Claude writes 3, a second Claude judges them, the best good one is approved automatically.

Usage: python story.py ["optional idea"]
Result: videos/<id>/story.json and story.md
"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path

import httpx

from animate import key
from render import FX

ROOT = Path(__file__).resolve().parent
BRAIN, VIDEOS = ROOT / "brain", ROOT / "videos"
MODEL, PASS_MARK, ROUNDS = "opus", 7, 3  # every mark must reach PASS_MARK (7 = good)

text = {"type": "string"}
SCENE = {"type": "object", "additionalProperties": False, "required": ["cats", "image", "motion", "sound", "caption", "fx", "no_music"], "properties": {
    "cats": {"enum": ["mano", "lilu", "both", "none"]}, "image": text, "motion": text, "sound": text, "caption": text,
    "no_music": {"type": "boolean"}, "fx": {"type": "array", "maxItems": 3, "items": {
        "type": "object", "additionalProperties": False, "required": ["name", "at"], "properties": {
            "name": {"enum": list(FX)}, "at": {"type": "number", "minimum": 0, "maximum": 3}}}}}}
STORY = {"type": "object", "additionalProperties": False, "required": ["title", "logline", "summary_roman_urdu", "scenes"], "properties": {
    "title": text, "logline": text, "summary_roman_urdu": text, "scenes": {"type": "array", "minItems": 8, "maxItems": 8, "items": SCENE}}}
def many(name, item, n):
    return {"type": "object", "additionalProperties": False, "required": [name], "properties": {
        name: {"type": "array", "minItems": n, "maxItems": n, "items": item}}}



MARKS = ["hook", "funny", "clear_without_words", "surprise_ending", "different_from_past"]
REVIEW = {"type": "object", "additionalProperties": False,
          "required": MARKS + ["follows_rules", "weakest_point", "fix", "comment_roman_urdu"], "properties": {
              **{m: {"type": "integer", "minimum": 1, "maximum": 10} for m in MARKS},
              "follows_rules": {"type": "boolean"}, "weakest_point": text, "fix": text, "comment_roman_urdu": text}}

WRITER = """You write silent 30-second comedies about two cats for YouTube Shorts. Your work is specific, visual and genuinely surprising.
For every scene give: image (a self-contained description of the opening frame: who, where, pose, expression, objects, light; refer to them as "the orange cat" and "the white cat"),
motion (what physically moves in the next 3-4 seconds and how the camera behaves), sound (sound effects and music mood, no speech),
fx (the closest sounds from the allowed list and the second they start), no_music (true only for a tense or silent moment),
caption (at most three funny English words on screen; leave it empty in at least five scenes).
summary_roman_urdu is 3-4 simple sentences in Roman Urdu for the channel owner. Everything else is in English."""
CRITIC = """You are a hard-to-please comedy editor. You did not write these stories. Score each from 1 to 10 on every mark; 7 is good, 9 is rare.
hook: does scene 1 stop a scrolling thumb. funny: would a stranger actually laugh. clear_without_words: understood with the sound off.
surprise_ending: unpredictable yet earned. different_from_past: compared with the past stories.
follows_rules is false if any rule is broken, including safety, kindness and originality. Name the weakest point and one concrete fix. comment_roman_urdu: one honest sentence in Roman Urdu."""


def claude_exe():
    found = sorted((Path.home() / ".vscode/extensions").glob("anthropic.claude-code-*/resources/native-binary/claude.exe"),
                   key=lambda p: p.stat().st_mtime)
    if not found:
        raise RuntimeError("Claude nahi mila: VS Code mein Claude Code extension check karein")
    return str(found[-1])


used_backup = False


def ask(system, prompt, schema, tools="", model=MODEL):
    """One AI call that returns data matching the schema. Groq steps in when Claude cannot answer."""
    global used_backup
    if not used_backup and os.environ.get("AI") != "groq":
        try:
            return ask_claude(system, prompt, schema, tools, model)
        except RuntimeError as e:
            if tools or not key("GROQ_API_KEY"):  # Groq's web search returned years-old "trends", so it only writes stories
                raise SystemExit(f"Claude se jawab nahi mila: {e}")
            print(f"Claude se jawab nahi mila ({e}). Backup: Groq", flush=True)
    used_backup = True
    return ask_groq(system, prompt, schema)


def ask_claude(system, prompt, schema, tools, model):
    """Claude has no tools unless they are named."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    cmd = [claude_exe(), "-p", "--model", model, "--tools", tools, *(["--allowedTools", tools] if tools else []), "--strict-mcp-config", "--setting-sources", "",
           "--no-session-persistence", "--system-prompt", system, "--output-format", "json", "--json-schema", json.dumps(schema)]
    error = ""
    for attempt in range(3):
        try:
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", env=env,
                               cwd=tempfile.gettempdir(), timeout=600)
            data = json.loads(r.stdout)
            if data.get("structured_output") and not data.get("is_error"):
                return data["structured_output"]
            error = str(data.get("result"))[:300]
        except json.JSONDecodeError:
            error = (r.stderr or r.stdout)[:300]
        except (subprocess.TimeoutExpired, OSError) as e:
            error = type(e).__name__
        if "limit" in error.lower():
            break
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(error)


def ask_groq(system, prompt, schema):
    if "stories" in schema["properties"]:  # three stories do not fit in Groq's free per-minute allowance
        schema = many("stories", STORY, 1)
        prompt += "\n\nGive only your single best story. Keep each description to one or two sentences."
    def call(**extra):
        error = ""
        for attempt in range(5):
            try:
                r = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=180, headers={"Authorization": f"Bearer {key('GROQ_API_KEY')}"},
                               json={"model": "openai/gpt-oss-120b", "reasoning_effort": "low", "max_completion_tokens": 4500, **extra})
            except httpx.HTTPError as e:
                error = type(e).__name__
                continue
            if r.status_code == 200:
                return r.json()["choices"][0]["message"]["content"]
            error = f"{r.status_code}: {r.text[:300]}"
            if r.status_code in (401, 403, 413):
                break
            wait = float(r.headers.get("retry-after") or 10)
            if wait > 120:
                break
            time.sleep(wait + 1)
        raise SystemExit(f"Groq se bhi jawab nahi mila: {error}")

    return json.loads(call(messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                           response_format={"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}))


def judge(base, stories):
    reviews = ask(CRITIC, base + "\n\n# Stories to judge, in order\n" + json.dumps(stories, ensure_ascii=False),
                  many("reviews", REVIEW, len(stories)))["reviews"]
    for s, r in zip(stories, reviews):
        r["total"] = sum(r[m] for m in MARKS)
        print(f"  {r['total']}/50 {'ok ' if r['follows_rules'] else 'RULE BROKEN '}{s['title']}", flush=True)
    return reviews


def good(review):
    return review["follows_rules"] and min(review[m] for m in MARKS) >= PASS_MARK


def polish(base, story, review):
    """Apply the editor's fix; keep the new version only if it judges at least as well."""
    new = ask(WRITER, f"{base}\n\n# Story\n{json.dumps(story, ensure_ascii=False)}\n\n# Editor's note\nWeakest point: {review['weakest_point']}\n"
              f"Fix: {review['fix']}\n\nReturn the whole story with this fixed. Leave what already works alone.", STORY)
    old_r, new_r = judge(base, [story, new])  # judged side by side, because separate scores drift
    return (new, new_r) if new_r["follows_rules"] and new_r["total"] >= old_r["total"] else (story, review)


def save(vid, story, review):
    approved = good(review) and not used_backup  # the backup AI marks itself too kindly, so the owner decides
    folder = VIDEOS / vid
    for d in ("images", "clips"):
        (folder / d).mkdir(parents=True, exist_ok=True)
    record = {"id": vid, "status": "approved" if approved else "needs_owner", "approved_by": "claude" if approved else None, "written_by": "groq" if used_backup else "claude", "review": review, **story}
    (folder / "story.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# {story['title']}", f"**Number:** {review['total']}/50 | **Halat:** {'Claude ne OK kiya' if approved else 'Kamzor hai, aap dekhein'}",
             story["summary_roman_urdu"], f"**Editor:** {review['comment_roman_urdu']}", "## Scenes"]
    lines += [f"{i}. **{s['cats']}**: {s['image']}\n   - Harkat: {s['motion']}\n   - Awaz: {s['sound']}" for i, s in enumerate(story["scenes"], 1)]
    (folder / "story.md").write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    history = [h for h in load_history() if h["id"] != vid] + [{"id": vid, "title": story["title"], "logline": story["logline"]}]
    (BRAIN / "history.json").write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{record['status']}: {folder / 'story.md'}")
    return approved


def load_history():
    f = BRAIN / "history.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def context(skip=None):
    past = [h for h in load_history() if h["id"] != skip][-40:]
    return "\n\n".join([(BRAIN / "characters.md").read_text(encoding="utf-8"), (BRAIN / "rules.md").read_text(encoding="utf-8"),
                        "# Past stories (do not repeat)\n" + json.dumps(past, ensure_ascii=False)])


def main():
    idea = " ".join(sys.argv[1:]).strip()
    base, best, feedback = context(), None, ""
    for n in range(1, ROUNDS + 1):
        print(f"round {n}", flush=True)
        stories = ask(WRITER, base + (f"\n\n# Idea from the channel owner\n{idea}" if idea else "") + feedback +
                      ("\n\nWrite 3 different versions of the channel owner's idea. Keep its situation, goal and surprise recognisable in all three, whatever the editor said."
                       if idea else "\n\nWrite 3 stories that are very different from each other."), many("stories", STORY, 3))["stories"]
        reviews = judge(base, stories)
        for s, r in zip(stories, reviews):
            if r["follows_rules"] and (best is None or (good(r), r["total"]) > (good(best[1]), best[1]["total"])):
                best = (s, r)
        if best and good(best[1]):
            break
        feedback = "\n\n# Editor's notes on the last attempt. " + ("Fix these.\n" if idea else "Fix these, or replace the idea entirely.\n") + json.dumps(
            [{"title": s["title"], "logline": s["logline"], "weakest_point": r["weakest_point"], "fix": r["fix"]} for s, r in zip(stories, reviews)], ensure_ascii=False)
    if best is None:
        raise SystemExit("Koi kahani rules par poori nahi utri. Dobara chalayein.")
    story, review = best
    if not used_backup:
        print("polish", flush=True)
        story, review = polish(base, *best)
    vid = f"{max([int(p.name) for p in VIDEOS.iterdir() if p.name.isdigit()] + [0]) + 1:04d}"
    return vid, save(vid, story, review)


if __name__ == "__main__":
    main()
