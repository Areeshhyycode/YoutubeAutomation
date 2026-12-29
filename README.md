# YoutubeAutomation

Makes short, silent cat comedies for the **Evil Mano and Lilu Show**, from idea to finished vertical video.

1. `trends.py` finds current topics and turns them into ideas (Claude with web search).
2. `story.py` writes stories, has a second reviewer score them and keeps the best (Claude, with Groq as backup).
3. `images.py` draws the 8 scenes (FLUX.2 klein on Cloudflare Workers AI).
4. `clips.py` animates them (Wan 2.2 on Hugging Face), or `kaggle_clips.py` does it on Kaggle.
5. `render.py` joins the clips and adds music, sound effects and captions.
6. `seo.py` writes the title, description and tags.
7. `youtube.py` uploads through the official YouTube API, at most one video a day.

`Dashboard.bat` opens the control panel on this computer at http://127.0.0.1:8765. The autopilot makes one video a day; every automatic step can be switched off there.

## Setup (Windows)

    python -m venv tools\venv
    tools\venv\Scripts\pip install -r requirements.txt

Copy `KEYS.example.txt` to `KEYS.txt` and add your own keys. Story writing uses the Claude Code extension for VS Code.
