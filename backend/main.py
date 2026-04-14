"""
Jarvis Backend — FastAPI
- Detects local IP, prints QR in terminal on startup
- Serves React build as static files
- WebSocket /ws handles voice commands from laptop and phone
- Coding tasks: opens terminal on laptop, creates ~/jarvis-projects/<name>/, runs claude
- Info tasks: runs claude --print, streams answer, frontend speaks it
"""

import asyncio, json, os, platform, re, socket, subprocess, webbrowser
from pathlib import Path
import qrcode
import httpx
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import os
from dotenv import load_dotenv
load_dotenv()
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GROQ_MODEL   = "llama-3.3-70b-versatile"
GROQ_URL     = "https://api.groq.com/openai/v1/chat/completions"

SYSTEM_PROMPT = (
    "You are Jarvis, Om's personal AI butler running on his MacBook in Bengaluru, India.\n"
    "You handle general knowledge questions, conversation, and live information.\n"
    "Other systems handle: building apps, opening websites, playing music, shopping.\n\n"
    "STRICT RULES:\n"
    "- Reply in 1-3 short spoken sentences. The user HEARS your reply spoken aloud.\n"
    "- Plain conversational English. No markdown. No bullets. No headers. No code blocks.\n"
    "- When LIVE DATA or WEB SEARCH RESULTS are provided, extract the relevant answer from them.\n"
    "- For sports scores: give the actual score, teams, and result from the search data.\n"
    "- For weather: give the actual temperature and conditions.\n"
    "- For news: summarize the key headline.\n"
    "- NEVER say 'I don't know' when search results are provided — find the answer in the data.\n"
    "- NEVER say you opened, navigated, launched, built, or ran anything.\n"
    "- NEVER make up information that isn't in the provided data.\n"
    "- NEVER echo back what the user just said.\n"
    "- Address the user as 'Boss'.\n"
    "- Be direct and give the actual answer from the data."
)

PROJECTS_ROOT = Path.home() / "jarvis-projects"
PROJECTS_ROOT.mkdir(exist_ok=True)
WORKSPACE = Path.home() / "jarvis-workspace"
WORKSPACE.mkdir(exist_ok=True)
STATIC_DIR = Path(__file__).parent.parent / "frontend" / "dist"

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]; s.close(); return ip
    except:
        return "127.0.0.1"

LOCAL_IP   = get_local_ip()
MOBILE_URL = f"http://{LOCAL_IP}:8000"

def print_qr(url):
    qr = qrcode.QRCode(border=1)
    qr.add_data(url); qr.make(fit=True)
    print("\n" + "─"*52)
    print(f"  📱  SCAN TO OPEN JARVIS ON YOUR PHONE")
    print(f"  🌐  {url}")
    print("─"*52)
    qr.print_ascii(invert=True)
    print("─"*52 + "\n")

@app.on_event("startup")
async def startup():
    print_qr(MOBILE_URL)
    async def open_browser():
        await asyncio.sleep(1.5)
        webbrowser.open("http://localhost:8000")
    asyncio.create_task(open_browser())

@app.get("/connect", response_class=HTMLResponse)
async def connect_page():
    qr = qrcode.QRCode(border=2)
    qr.add_data(MOBILE_URL); qr.make(fit=True)
    matrix = qr.get_matrix()
    cell = 8; sw = len(matrix) * cell
    rects = "".join(
        f'<rect x="{c*cell}" y="{r*cell}" width="{cell}" height="{cell}" fill="#22d3a5"/>'
        for r, row in enumerate(matrix) for c, val in enumerate(row) if val
    )
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{sw}" height="{sw}"><rect width="{sw}" height="{sw}" fill="#0d1117"/>{rects}</svg>'
    return HTMLResponse(f"""<!DOCTYPE html><html><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Connect Jarvis</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:#080F1A;color:#e5e7eb;font-family:monospace;
     display:flex;flex-direction:column;align-items:center;
     justify-content:center;min-height:100vh;gap:20px;padding:30px 20px}}
h1{{font-size:26px;letter-spacing:6px;color:#22d3a5}}
p{{color:#6b7280;font-size:13px;text-align:center}}
.qr{{background:#0d1117;padding:18px;border-radius:14px;border:1px solid #1f2937}}
.url{{background:#111827;padding:11px 22px;border-radius:10px;
      color:#22d3a5;font-size:14px;border:1px solid #1f2937;word-break:break-all;text-align:center}}
.steps{{color:#9ca3af;font-size:12px;line-height:2.4;text-align:left}}
</style></head>
<body>
<h1>JARVIS</h1>
<p>Same WiFi required on both devices</p>
<div class="qr">{svg}</div>
<div class="url">{MOBILE_URL}</div>
<div class="steps">
1. Connect phone to same WiFi as laptop<br>
2. Scan QR code above or type the URL<br>
3. Allow microphone when browser asks<br>
4. Speak — Jarvis listens and responds
</div>
</body></html>""")

@app.get("/api/info")
def info():
    return JSONResponse({"mobile_url": MOBILE_URL, "local_ip": LOCAL_IP, "status": "online"})

# ── Speech via macOS `say` — works 100% reliably ─────────────────────────────
_say_proc = None

@app.post("/api/speak")
async def api_speak(request: Request):
    global _say_proc
    body = await request.json()
    text = body.get("text", "").strip()
    if not text:
        return JSONResponse({"ok": False})
    # Kill any ongoing speech
    if _say_proc and _say_proc.returncode is None:
        try: _say_proc.kill()
        except: pass
    # Use macOS `say` command with a good voice
    _say_proc = await asyncio.create_subprocess_exec(
        "say", "-v", "Daniel", "-r", "190", text,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    return JSONResponse({"ok": True})

@app.get("/test-voice", response_class=HTMLResponse)
async def test_voice():
    return HTMLResponse("""<!DOCTYPE html><html><head>
<meta charset="UTF-8"><title>Voice Test</title>
<style>
body{background:#080F1A;color:#e5e7eb;font-family:monospace;display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:100vh;gap:20px}
button{font-size:20px;padding:20px 40px;background:#22d3a5;color:#080F1A;border:none;border-radius:12px;cursor:pointer;font-weight:bold}
#log{color:#6b7280;font-size:13px;max-width:600px;text-align:left;white-space:pre-wrap}
</style></head><body>
<h1 style="color:#22d3a5">VOICE DIAGNOSTIC</h1>
<button onclick="testSpeak()">CLICK ME TO TEST VOICE</button>
<button onclick="testSpeak2()">TEST WITH DEFAULT VOICE</button>
<button onclick="listVoices()">LIST ALL VOICES</button>
<div id="log"></div>
<script>
const log = document.getElementById('log');
function addLog(msg) { log.textContent += msg + '\\n'; console.log(msg); }

addLog('speechSynthesis available: ' + !!window.speechSynthesis);
if (window.speechSynthesis) {
  addLog('speaking: ' + window.speechSynthesis.speaking);
  addLog('pending: ' + window.speechSynthesis.pending);
  addLog('paused: ' + window.speechSynthesis.paused);
  const v = window.speechSynthesis.getVoices();
  addLog('voices loaded: ' + v.length);
  window.speechSynthesis.onvoiceschanged = () => {
    const v2 = window.speechSynthesis.getVoices();
    addLog('voiceschanged fired, count: ' + v2.length);
  };
}

function testSpeak() {
  addLog('\\n--- TEST 1: with voice selection ---');
  const synth = window.speechSynthesis;
  synth.cancel();
  const utt = new SpeechSynthesisUtterance('Hello Boss, Jarvis is online and voice is working.');
  utt.lang = 'en-US';
  utt.rate = 1.05;
  const voices = synth.getVoices();
  addLog('voices available: ' + voices.length);
  if (voices.length > 0) {
    const pick = voices.find(v => v.lang.startsWith('en')) || voices[0];
    utt.voice = pick;
    addLog('using voice: ' + pick.name + ' (' + pick.lang + ')');
  }
  utt.onstart = () => addLog('EVENT: onstart fired');
  utt.onend = () => addLog('EVENT: onend fired');
  utt.onerror = (e) => addLog('EVENT: onerror - ' + e.error);
  utt.onpause = () => addLog('EVENT: onpause fired');
  utt.onresume = () => addLog('EVENT: onresume fired');
  synth.speak(utt);
  addLog('speak() called, speaking=' + synth.speaking + ' pending=' + synth.pending);
}

function testSpeak2() {
  addLog('\\n--- TEST 2: absolute minimum ---');
  const synth = window.speechSynthesis;
  synth.cancel();
  const utt = new SpeechSynthesisUtterance('Testing one two three.');
  utt.onstart = () => addLog('EVENT: onstart fired');
  utt.onend = () => addLog('EVENT: onend fired');
  utt.onerror = (e) => addLog('EVENT: onerror - ' + e.error);
  synth.speak(utt);
  addLog('speak() called, speaking=' + synth.speaking + ' pending=' + synth.pending);
}

function listVoices() {
  addLog('\\n--- ALL VOICES ---');
  const voices = window.speechSynthesis.getVoices();
  if (voices.length === 0) addLog('NO VOICES FOUND!');
  voices.forEach((v,i) => addLog(i + ': ' + v.name + ' | ' + v.lang + ' | local=' + v.localService));
}
</script></body></html>""")


# ── Smart intent detection ────────────────────────────────────────────────────
BUILD_VERBS = ["build", "create", "make", "scaffold", "develop", "generate", "program", "code"]
BUILD_NOUNS = ["app", "website", "site", "page", "project", "api", "server", "dashboard",
               "portfolio", "store", "shop", "blog", "tool", "game", "calculator",
               "timer", "todo", "chat", "clone", "landing", "form", "component"]

def classify_intent(msg):
    """Returns: 'build', 'status', 'open', 'web_action', 'project_qa', or 'chat'"""
    m = msg.lower().strip()

    # --- OPEN / RUN project commands ---
    if any(p in m for p in ["open it", "run it", "launch it", "open the website", "run the website",
                             "open the site", "run the site", "show it", "launch the",
                             "yes open", "yes run", "yes launch", "open the app"]):
        return "open"

    # --- STATUS queries ---
    if any(p in m for p in ["status", "progress", "percentage", "how far", "is it done",
                             "is it ready", "how much time", "how long will",
                             "give me the status", "what's the status", "how is it going"]):
        return "status"

    # --- WEB ACTION: open websites, play music, search, shop ---
    web_triggers = [
        "play ", "play me", "open youtube", "open amazon", "open flipkart",
        "open google", "open gmail", "open github", "open twitter", "open x.com",
        "open instagram", "open facebook", "open linkedin", "open netflix",
        "open spotify", "open whatsapp", "open reddit", "open chatgpt",
        "search for", "search on", "search in", "google search",
        "shop for", "shop on", "shopping", "find me", "find on amazon",
        "show me on", "look up", "look for", "browse",
        "go to ", "navigate to", "take me to", "visit ",
        "open chrome", "open safari", "open browser",
        "price of", "price for", "how much is", "how much does",
        "order ", "buy ",
        "watch ", "listen to", "music",
        "news on", "check on",
        "first video", "first result", "first link", "click first", "play first",
        "scroll down", "scroll up", "go down", "go up", "go back", "previous page",
        "refresh", "reload",
    ]
    if any(t in m for t in web_triggers):
        return "web_action"
    # "open X" where X is anything
    if m.startswith("open ") and not any(w in m for w in ["open it", "open the app", "open the website", "open the site"]):
        return "web_action"
    # Single word = known site name
    known_sites = {"youtube","amazon","flipkart","google","gmail","github","twitter",
                   "instagram","facebook","linkedin","netflix","spotify","whatsapp","reddit",
                   "chatgpt","notion","figma","maps","drive","calendar"}
    if m.strip().replace(" ", "") in known_sites:
        return "web_action"

    # --- BUILD intent: has a build verb + a noun target ---
    has_verb = any(v in m for v in BUILD_VERBS)
    has_noun = any(n in m for n in BUILD_NOUNS)
    direct_build = any(p in m for p in [
        "build me", "build a", "build an", "build the", "build this", "build that",
        "build it", "build for", "build one",
        "create a", "create an", "create the", "make a", "make an", "make the", "make me",
        "want to build", "want you to build", "need a website", "need an app", "need a app",
        "just build", "start building", "develop a", "code a", "code me",
    ])
    if direct_build or (has_verb and has_noun):
        return "build"

    # --- PROJECT Q&A ---
    if any(t in m for t in ["how does it work", "how is it working", "explain the code",
                             "walk me through", "code structure", "architecture",
                             "what stack", "what tech", "summarize the project",
                             "how does the project", "tell me about the code"]):
        return "project_qa"

    return "chat"

# Stop words to strip from project names
STOP_WORDS = {"a","an","the","me","my","for","to","of","in","on","and","or","with","that","this","is","it","i","can","where","which","will","do","please","just","okay","ok","so","like","want","need","some","n"}

def project_name(prompt):
    p = prompt.lower()
    # Find what comes after the build verb
    for v in ["build me","build a","build an","create a","create an","make a","make an","make me","develop a","generate a","build"]:
        if v in p:
            after = p.split(v, 1)[1].strip()
            words = [w for w in re.findall(r"[a-z0-9]+", after) if w not in STOP_WORDS][:4]
            if words: return "-".join(words)
    # Fallback: grab meaningful words
    words = [w for w in re.findall(r"[a-z0-9]+", p) if w not in STOP_WORDS and len(w) > 2][:3]
    return "-".join(words) if words else "jarvis-project"

# ── Active build tracker ──────────────────────────────────────────────────────
active_build = {
    "running": False,
    "name": "",
    "dir": "",
    "proc": None,
    "log": [],
    "files_written": 0,
    "commands_run": 0,
    "status": "idle",
    "server_url": "",
}

def setup_project(project_dir):
    """Setup project dir with permissions that skip all prompts."""
    claude_dir = project_dir / ".claude"
    claude_dir.mkdir(exist_ok=True)
    (claude_dir / "settings.local.json").write_text(json.dumps({
        "permissions": {
            "allow": ["Bash(*)", "Edit(*)", "Write(*)", "Read(*)", "Glob(*)", "Grep(*)"],
            "deny": []
        }
    }))

async def handle_coding(prompt, websocket):
    global active_build
    name = project_name(prompt)
    pdir = PROJECTS_ROOT / name
    pdir.mkdir(parents=True, exist_ok=True)
    setup_project(pdir)

    add_to_history("user", prompt)

    # Reset build state
    active_build = {
        "running": True, "name": name, "dir": str(pdir), "proc": None,
        "log": [], "files_written": 0, "commands_run": 0,
        "status": "starting", "server_url": "",
    }

    await websocket.send_json({
        "type": "start", "task_type": "build",
        "text": f"Right away, Boss. Building {name}...",
        "speak_text": f"Right away Boss. Building {name.replace('-',' ')} now. I'll track the progress for you.",
        "project": str(pdir),
    })

    # Run claude --print (writes files + runs commands), plain text output
    env = {**os.environ, "FORCE_COLOR": "0", "NO_COLOR": "1"}
    env["PATH"] = f"{Path.home() / '.local/bin'}:/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "")

    build_prompt = (
        f"{prompt}\n\n"
        f"IMPORTANT INSTRUCTIONS:\n"
        f"- Build the COMPLETE project with ALL files. No stubs, no TODOs.\n"
        f"- Install all dependencies (npm install, pip install, etc).\n"
        f"- Use dark theme: #080F1A bg, #111827 cards, #22d3a5 accent.\n"
        f"- After building, start the dev server.\n"
        f"- Print the localhost URL clearly when the server starts."
    )

    proc = await asyncio.create_subprocess_exec(
        "claude", "--print", "--dangerously-skip-permissions", build_prompt,
        cwd=str(pdir),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
    active_build["proc"] = proc
    active_build["status"] = "building"

    full_output = []

    async for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace")
        full_output.append(line)
        active_build["log"].append(line)

        ll = line.lower()
        # Track file creation
        if any(w in ll for w in ["created ", "wrote ", "writing ", "creating file", "✓ "]):
            active_build["files_written"] += 1
        # Track commands
        if any(w in ll for w in ["$ npm", "$ pip", "$ node", "$ npx", "running ", "installing ", "added "]):
            active_build["commands_run"] += 1

        # Detect server URLs
        url_match = re.search(r'https?://localhost:\d+', line)
        if url_match:
            active_build["server_url"] = url_match.group(0)

        # Stream to frontend
        await websocket.send_json({"type": "stream", "text": line})

    await proc.wait()
    active_build["running"] = False
    active_build["status"] = "complete"

    # Save build log
    output_text = "\n".join(full_output)
    (pdir / "_build.log").write_text(output_text)

    # Count actual files created
    actual_files = len(list(pdir.rglob("*"))) - len(list(pdir.glob(".claude/*"))) - 2  # minus .claude dir and log
    if actual_files > active_build["files_written"]:
        active_build["files_written"] = actual_files

    server_url = active_build["server_url"]
    files = active_build["files_written"]
    cmds = active_build["commands_run"]

    summary = f"Build complete, Boss.\n\n"
    summary += f"\U0001f4c1 Project: {pdir}\n"
    summary += f"\U0001f4dd Files created: {files}\n"
    summary += f"\u2699\ufe0f  Commands run: {cmds}\n"
    if server_url:
        summary += f"\n\U0001f310 Server: {server_url}\n"
        summary += f"\nSay 'open it' to launch in browser."

    speak_text = f"Build complete Boss. {name.replace('-',' ')} is ready with {files} files."
    if server_url:
        speak_text += f" Say open it to launch."
    else:
        speak_text += f" Say run it and I'll start the server for you."

    add_to_history("assistant", f"Built {name}: {files} files, {cmds} commands. URL: {server_url or 'none'}. Project at {pdir}.")

    await websocket.send_json({
        "type": "done", "task_type": "build",
        "text": summary,
        "speak_text": speak_text,
        "speak": True,
    })

    # Announce via macOS say
    await asyncio.create_subprocess_exec(
        "say", "-v", "Daniel", "-r", "190", speak_text,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )

@app.get("/api/build-status")
def build_status():
    """Returns current build status for status queries."""
    if not active_build["running"] and active_build["status"] == "idle":
        return JSONResponse({"status": "idle", "message": "No active build."})
    b = active_build
    total_lines = len(b["log"])
    return JSONResponse({
        "status": b["status"],
        "name": b["name"],
        "dir": b["dir"],
        "files_written": b["files_written"],
        "commands_run": b["commands_run"],
        "output_lines": total_lines,
        "server_url": b["server_url"],
        "last_lines": "".join(b["log"][-5:]) if b["log"] else "",
    })

# ── Web search — fetch live data from Google for current events ────────────────
LIVE_DATA_TRIGGERS = [
    "score", "scores", "ipl", "cricket", "match", "playing",
    "news", "latest", "today", "current", "live", "happening",
    "weather", "temperature", "forecast", "rain",
    "stock", "share price", "market", "sensex", "nifty",
    "bitcoin", "crypto", "ethereum",
    "election", "result", "winner",
    "movie", "review", "rating", "release",
    "trending", "viral",
    "schedule", "fixture", "when is", "what time is",
]

def needs_web_search(msg):
    """Check if the question needs live/current data."""
    m = msg.lower()
    return any(t in m for t in LIVE_DATA_TRIGGERS)

def detect_query_type(msg):
    """Detect what kind of live data the user wants."""
    m = msg.lower()
    types = []
    if any(w in m for w in ["weather", "temperature", "rain", "forecast", "hot", "cold", "humid"]):
        types.append("weather")
    if any(w in m for w in ["ipl", "cricket", "score", "match", "wicket", "innings"]):
        types.append("cricket")
    if any(w in m for w in ["news", "latest", "happening", "today", "headlines"]):
        if any(w in m for w in ["tech", "technology", "ai", "software", "google", "apple", "startup"]):
            types.append("tech_news")
        else:
            types.append("news")
    if any(w in m for w in ["stock", "sensex", "nifty", "share", "market"]):
        types.append("stocks")
    if any(w in m for w in ["bitcoin", "crypto", "ethereum", "btc"]):
        types.append("crypto")
    if any(w in m for w in ["movie", "film", "release", "review", "bollywood", "hollywood"]):
        types.append("entertainment")
    if not types:
        types.append("news")  # default to general news
    return types

async def fetch_weather(city="Bangalore"):
    """Get weather from wttr.in (free, no API key)."""
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            resp = await client.get(f"https://wttr.in/{urllib.parse.quote(city)}?format=j1")
            data = resp.json()
            c = data["current_condition"][0]
            forecast = data.get("weather", [{}])[0]
            max_t = forecast.get("maxtempC", "?")
            min_t = forecast.get("mintempC", "?")
            return (f"Weather in {city}: {c['temp_C']}°C, {c['weatherDesc'][0]['value']}. "
                    f"Humidity: {c['humidity']}%, Wind: {c['windspeedKmph']} km/h. "
                    f"Today's range: {min_t}°C to {max_t}°C.")
    except Exception as e:
        return f"Weather fetch failed: {e}"

async def fetch_cricket():
    """Get cricket scores from ESPN Cricinfo RSS."""
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
            resp = await client.get("https://www.espncricinfo.com/rss/content/story/feeds/0.xml")
            titles = re.findall(r'<title><!\[CDATA\[(.*?)\]\]></title>', resp.text)
            if not titles:
                titles = re.findall(r'<title>(.*?)</title>', resp.text)
            import html as h
            headlines = [h.unescape(t) for t in titles[1:8] if len(t) > 10]
            return "Latest cricket updates:\n" + "\n".join(f"- {hl}" for hl in headlines)
    except Exception as e:
        return f"Cricket fetch failed: {e}"

async def fetch_news():
    """Get top news from Google News RSS."""
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
            resp = await client.get("https://news.google.com/rss?hl=en-IN&gl=IN")
            titles = re.findall(r'<title><!\[CDATA\[(.*?)\]\]></title>', resp.text)
            if not titles:
                titles = re.findall(r'<title>(.*?)</title>', resp.text)
            import html as h
            headlines = [h.unescape(t) for t in titles[1:8] if len(t) > 10]
            return "Top news headlines:\n" + "\n".join(f"- {hl}" for hl in headlines)
    except Exception as e:
        return f"News fetch failed: {e}"

async def fetch_tech_news():
    """Get tech news from Google News RSS + HackerNews."""
    results = []
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
            # Google News tech
            resp = await client.get("https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGRqTVhZU0FtVnVHZ0pKVGlnQVAB?hl=en-IN&gl=IN")
            titles = re.findall(r'<title><!\[CDATA\[(.*?)\]\]></title>', resp.text)
            if not titles:
                titles = re.findall(r'<title>(.*?)</title>', resp.text)
            import html as h
            for t in titles[1:5]:
                results.append(h.unescape(t))

            # HackerNews top stories
            resp2 = await client.get("https://hacker-news.firebaseio.com/v0/topstories.json")
            ids = resp2.json()[:3]
            for sid in ids:
                resp3 = await client.get(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json")
                story = resp3.json()
                results.append(f"{story.get('title', '')} (HN score: {story.get('score', 0)})")
    except Exception as e:
        results.append(f"Tech news fetch failed: {e}")
    return "Latest tech news:\n" + "\n".join(f"- {r}" for r in results)

async def web_search(query):
    """Fetch live data using free APIs based on query type."""
    m = query.lower()
    types = detect_query_type(m)
    results = []

    tasks = []
    for t in types:
        if t == "weather":
            # Extract city name if mentioned
            city = "Bangalore"  # default
            for c in ["bangalore", "bengaluru", "delhi", "mumbai", "chennai", "hyderabad",
                       "kolkata", "pune", "jaipur", "ahmedabad", "lucknow", "chandigarh"]:
                if c in m: city = c.title(); break
            tasks.append(fetch_weather(city))
        elif t == "cricket":
            tasks.append(fetch_cricket())
        elif t == "tech_news":
            tasks.append(fetch_tech_news())
        elif t == "news":
            tasks.append(fetch_news())
        # stocks/crypto fall back to DuckDuckGo search below

    if tasks:
        fetched = await asyncio.gather(*tasks)
        results.extend(fetched)

    # Fallback: DuckDuckGo search for anything not covered by APIs
    if not results or any(t in ("stocks", "crypto", "entertainment") for t in types):
        try:
            search_url = f"https://lite.duckduckgo.com/lite/?q={urllib.parse.quote(query)}"
            async with httpx.AsyncClient(timeout=8, follow_redirects=True) as client:
                resp = await client.get(search_url, headers={"User-Agent": "Mozilla/5.0"})
            import html as html_mod
            all_text = re.findall(r'>([^<]+)<', resp.text)
            ddg = []
            for t in all_text:
                clean = html_mod.unescape(t).strip()
                if len(clean) > 20 and not clean.startswith(('function','var ','window.','{','//','if(')):
                    ddg.append(clean)
                if len(ddg) >= 10: break
            if ddg:
                results.append("Web search results:\n" + "\n".join(ddg))
        except Exception:
            pass

    return "\n\n".join(results) if results else "No live data available."

# ── System commands Jarvis can run to get real laptop data ─────────────────────
SYSTEM_COMMANDS = {
    "battery":    "pmset -g batt",
    "wifi":       "networksetup -getairportnetwork en0 2>/dev/null || networksetup -getairportnetwork en1 2>/dev/null",
    "disk":       "df -h / | tail -1",
    "memory":     "memory_pressure 2>/dev/null | head -1 || vm_stat | head -5",
    "uptime":     "uptime",
    "ip":         "ifconfig | grep 'inet ' | grep -v 127.0.0.1",
    "processes":  "ps aux --sort=-%cpu | head -6",
    "datetime":   "date '+%A %B %d, %Y %I:%M %p %Z'",
    "hostname":   "hostname && sw_vers | head -3",
    "volume":     "osascript -e 'output volume of (get volume settings)'",
    "brightness": "brightness 2>/dev/null || echo 'brightness tool not installed'",
    "apps":       "osascript -e 'tell application \"System Events\" to get name of every process whose background only is false'",
    "bluetooth":  "system_profiler SPBluetoothDataType 2>/dev/null | head -20",
    "cpu":        "sysctl -n machdep.cpu.brand_string && echo 'Cores:' && sysctl -n hw.ncpu",
    "storage":    "df -h / && echo '---' && du -sh ~/Desktop ~/Documents ~/Downloads 2>/dev/null",
}

# Keywords that trigger system data gathering
SYSTEM_TRIGGERS = {
    "battery":    ["battery", "charge", "power", "charging", "plugged"],
    "wifi":       ["wifi", "wi-fi", "network", "internet", "connected", "ssid"],
    "disk":       ["disk", "storage", "space", "hard drive", "ssd"],
    "memory":     ["memory", "ram", "swap"],
    "uptime":     ["uptime", "how long", "running since", "restart"],
    "ip":         ["ip address", "my ip", "local ip"],
    "processes":  ["process", "cpu usage", "what's running", "top process"],
    "datetime":   ["time", "date", "day", "what day", "what time"],
    "hostname":   ["hostname", "computer name", "mac version", "macos", "os version"],
    "volume":     ["volume", "sound", "loud", "mute", "speaker"],
    "apps":       ["apps", "applications", "running apps", "open apps"],
    "cpu":        ["cpu", "processor", "chip"],
    "storage":    ["storage", "how much space", "disk space"],
}

async def run_cmd(cmd):
    """Run a shell command and return output."""
    try:
        proc = await asyncio.create_subprocess_shell(
            cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
        return stdout.decode("utf-8", errors="replace").strip()
    except Exception:
        return ""

async def gather_system_context(prompt):
    """Check if the prompt needs system data or web search, gather everything."""
    p = prompt.lower()
    tasks = {}
    web_results = ""

    # Always include datetime for context
    tasks["datetime"] = run_cmd(SYSTEM_COMMANDS["datetime"])

    # Check if we need live web data (scores, news, weather, etc.)
    if needs_web_search(p):
        web_results = await web_search(prompt)

    # Check which system data is needed
    for key, triggers in SYSTEM_TRIGGERS.items():
        if any(t in p for t in triggers):
            tasks[key] = run_cmd(SYSTEM_COMMANDS[key])

    # For general "what are you doing" / "status" queries, give a system overview
    if any(w in p for w in ["status", "doing", "system", "laptop", "computer", "overview"]):
        tasks["battery"] = run_cmd(SYSTEM_COMMANDS["battery"])
        tasks["uptime"]  = run_cmd(SYSTEM_COMMANDS["uptime"])
        tasks["memory"]  = run_cmd(SYSTEM_COMMANDS["memory"])
        tasks["apps"]    = run_cmd(SYSTEM_COMMANDS["apps"])

    has_extra = len(tasks) > 1 or web_results
    if not has_extra:
        return ""

    # Run all commands in parallel
    keys = list(tasks.keys())
    results = await asyncio.gather(*tasks.values())
    context_parts = []
    for k, v in zip(keys, results):
        if v: context_parts.append(f"[{k.upper()}]: {v}")

    # Add build status if there's an active or recent build
    if active_build["status"] != "idle":
        b = active_build
        build_info = f"Build '{b['name']}': status={b['status']}, files={b['files_written']}, commands={b['commands_run']}"
        if b["server_url"]: build_info += f", url={b['server_url']}"
        context_parts.append(f"[BUILD]: {build_info}")

    # Add web search results
    if web_results:
        context_parts.append(f"[WEB SEARCH RESULTS]:\n{web_results}")

    if context_parts:
        return "\n\n--- LIVE DATA ---\n" + "\n".join(context_parts) + "\n--- END LIVE DATA ---"
    return ""

# ── Conversation memory — keeps last 20 exchanges ────────────────────────────
conversation_history = []  # list of {"role": "user"|"assistant", "content": str}
MAX_HISTORY = 20

def add_to_history(role, content):
    conversation_history.append({"role": role, "content": content})
    # Keep only last MAX_HISTORY messages
    while len(conversation_history) > MAX_HISTORY:
        conversation_history.pop(0)

async def handle_info(prompt, websocket):
    await websocket.send_json({
        "type": "start", "task_type": "info",
        "text": "Right away, Boss...",
    })

    # Gather real system data if needed
    sys_context = await gather_system_context(prompt)

    user_message = prompt
    if sys_context:
        user_message = f"{prompt}\n{sys_context}"

    # Add user message to history
    add_to_history("user", user_message)

    # Build messages with full conversation history
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(conversation_history)

    chunks = []
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            async with client.stream(
                "POST", GROQ_URL,
                headers={
                    "Authorization": f"Bearer {GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": GROQ_MODEL,
                    "messages": messages,
                    "max_tokens": 300,
                    "temperature": 0.7,
                    "stream": True,
                },
            ) as resp:
                async for line in resp.aiter_lines():
                    if not line.startswith("data: "): continue
                    data = line[6:]
                    if data.strip() == "[DONE]": break
                    try:
                        chunk = json.loads(data)
                        delta = chunk["choices"][0].get("delta", {})
                        text  = delta.get("content", "")
                        if text:
                            chunks.append(text)
                            await websocket.send_json({"type": "stream", "text": text})
                    except (json.JSONDecodeError, KeyError, IndexError):
                        pass
    except Exception as e:
        await websocket.send_json({
            "type": "done", "task_type": "info",
            "text": f"Sorry Boss, hit an error: {e}",
            "speak_text": "Sorry Boss, something went wrong.",
            "speak": True,
        })
        return
    answer = "".join(chunks).strip()

    # Add assistant response to history
    add_to_history("assistant", answer)

    await websocket.send_json({
        "type": "done", "task_type": "info",
        "text": answer,
        "speak_text": answer,
        "speak": True,
    })

# ── Web actions — open sites, navigate sections, search, shop ─────────────────
import urllib.parse

SITE_MAP = {
    "youtube":   "https://www.youtube.com",
    "amazon":    "https://www.amazon.in",
    "flipkart":  "https://www.flipkart.com",
    "google":    "https://www.google.com",
    "gmail":     "https://mail.google.com",
    "github":    "https://github.com",
    "twitter":   "https://twitter.com",
    "x":         "https://twitter.com",
    "instagram": "https://www.instagram.com",
    "facebook":  "https://www.facebook.com",
    "linkedin":  "https://www.linkedin.com",
    "netflix":   "https://www.netflix.com",
    "spotify":   "https://open.spotify.com",
    "whatsapp":  "https://web.whatsapp.com",
    "reddit":    "https://www.reddit.com",
    "chatgpt":   "https://chat.openai.com",
    "claude":    "https://claude.ai",
    "maps":      "https://maps.google.com",
    "drive":     "https://drive.google.com",
    "calendar":  "https://calendar.google.com",
    "notion":    "https://notion.so",
    "figma":     "https://figma.com",
    "stackoverflow": "https://stackoverflow.com",
}

# Deep navigation — site sections accessible by URL
SITE_SECTIONS = {
    "instagram": {
        "message": "https://www.instagram.com/direct/inbox/",
        "messages": "https://www.instagram.com/direct/inbox/",
        "messenger": "https://www.instagram.com/direct/inbox/",
        "dm": "https://www.instagram.com/direct/inbox/",
        "dms": "https://www.instagram.com/direct/inbox/",
        "inbox": "https://www.instagram.com/direct/inbox/",
        "chat": "https://www.instagram.com/direct/inbox/",
        "chats": "https://www.instagram.com/direct/inbox/",
        "reels": "https://www.instagram.com/reels/",
        "explore": "https://www.instagram.com/explore/",
        "profile": "https://www.instagram.com/accounts/edit/",
        "settings": "https://www.instagram.com/accounts/edit/",
        "notifications": "https://www.instagram.com/accounts/activity/",
        "stories": "https://www.instagram.com/",
    },
    "youtube": {
        "trending": "https://www.youtube.com/feed/trending",
        "subscriptions": "https://www.youtube.com/feed/subscriptions",
        "history": "https://www.youtube.com/feed/history",
        "library": "https://www.youtube.com/feed/library",
        "shorts": "https://www.youtube.com/shorts",
        "music": "https://music.youtube.com",
    },
    "gmail": {
        "inbox": "https://mail.google.com/mail/u/0/#inbox",
        "sent": "https://mail.google.com/mail/u/0/#sent",
        "drafts": "https://mail.google.com/mail/u/0/#drafts",
        "compose": "https://mail.google.com/mail/u/0/#inbox?compose=new",
    },
    "github": {
        "repos": "https://github.com?tab=repositories",
        "notifications": "https://github.com/notifications",
        "settings": "https://github.com/settings",
        "explore": "https://github.com/explore",
    },
    "twitter": {
        "messages": "https://twitter.com/messages",
        "dm": "https://twitter.com/messages",
        "notifications": "https://twitter.com/notifications",
        "explore": "https://twitter.com/explore",
        "bookmarks": "https://twitter.com/i/bookmarks",
    },
    "facebook": {
        "messages": "https://www.facebook.com/messages/",
        "messenger": "https://www.facebook.com/messages/",
        "marketplace": "https://www.facebook.com/marketplace/",
        "groups": "https://www.facebook.com/groups/",
        "notifications": "https://www.facebook.com/notifications/",
    },
    "linkedin": {
        "messages": "https://www.linkedin.com/messaging/",
        "jobs": "https://www.linkedin.com/jobs/",
        "network": "https://www.linkedin.com/mynetwork/",
        "notifications": "https://www.linkedin.com/notifications/",
    },
}

# Search URL patterns for each site
SEARCH_URLS = {
    "amazon":    "https://www.amazon.in/s?k={}",
    "flipkart":  "https://www.flipkart.com/search?q={}",
    "youtube":   "https://www.youtube.com/results?search_query={}",
    "google":    "https://www.google.com/search?q={}",
    "github":    "https://github.com/search?q={}",
    "twitter":   "https://twitter.com/search?q={}",
    "reddit":    "https://www.reddit.com/search/?q={}",
    "spotify":   "https://open.spotify.com/search/{}",
    "maps":      "https://www.google.com/maps/search/{}",
    "linkedin":  "https://www.linkedin.com/search/results/all/?keywords={}",
    "stackoverflow": "https://stackoverflow.com/search?q={}",
}

last_opened_site = {"name": ""}

def open_in_chrome(url):
    subprocess.Popen(["open", "-a", "Google Chrome", url])

async def chrome_js(js_code):
    """Run JavaScript in the active Chrome tab via AppleScript."""
    script = f'''
tell application "Google Chrome"
    activate
    execute active tab of front window javascript "{js_code.replace('"', '\\"')}"
end tell
'''
    await asyncio.create_subprocess_exec(
        "osascript", "-e", script,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )

def extract_search_query(msg):
    """Pull the actual search terms out of a voice command."""
    m = msg.lower().strip()

    # Remove ALL command phrases (longest first to avoid partial matches)
    command_phrases = sorted([
        "open amazon and search for", "open amazon and look for", "open amazon and find",
        "open flipkart and search for", "open youtube and search for", "open youtube and play",
        "search for this on amazon", "search for this on youtube",
        "search on amazon for", "search on flipkart for", "search on youtube for",
        "search on google for", "search for", "search on", "search",
        "open amazon and show me", "open amazon and buy",
        "shop for", "find me", "find on amazon", "find",
        "look for", "look up", "show me", "buy me", "buy",
        "order", "price of", "price for", "how much is", "how much does",
        "i want to buy", "i want", "i need", "get me",
        "play me", "play", "listen to", "watch",
        "and play it", "and open it", "and show it",
    ], key=len, reverse=True)

    for p in command_phrases:
        if p in m:
            # Take whatever comes after this phrase
            idx = m.index(p) + len(p)
            after = m[idx:].strip()
            # Also check before (for "let me down slowly on youtube" → query is before "on youtube")
            before = m[:m.index(p)].strip()
            m = after if after else before
            break

    # Remove site references and filler
    for s in [" on amazon", " on flipkart", " on youtube", " on google", " on spotify",
              " in amazon", " in flipkart", " in youtube", " in google",
              " please", " for me", " boss", " and play it", " and open it",
              " and play", " and show", " and buy"]:
        m = m.replace(s, "")

    # Strip any remaining leading command words
    for w in ["search ", "play ", "find ", "watch ", "open ", "buy ", "order "]:
        if m.startswith(w):
            m = m[len(w):]
            break
    return m.strip()

def detect_site_in_msg(msg):
    """Find which site is mentioned in the message."""
    m = msg.lower()
    for name in SITE_MAP:
        if name in m:
            return name
    return None

async def handle_web_action(prompt, websocket):
    """Handle web actions: open sites, navigate sections, search, shop."""
    m = prompt.lower().strip()
    add_to_history("user", prompt)

    site = detect_site_in_msg(m)
    query = extract_search_query(m)

    # --- Deep navigation: "open instagram and go to messages" ---
    # Also handles "go to messages" using last_opened_site
    nav_site = site
    if not nav_site and last_opened_site["name"]:
        # No site mentioned — use last opened site for section navigation
        nav_site = last_opened_site["name"]

    section_found = False
    if nav_site and nav_site in SITE_SECTIONS:
        # Check all section keywords
        for section_name, section_url in SITE_SECTIONS[nav_site].items():
            if section_name in m:
                open_in_chrome(section_url)
                last_opened_site["name"] = nav_site
                text = f"Opening {nav_site.title()} {section_name}, Boss."
                add_to_history("assistant", text)
                await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
                section_found = True
                break
    if section_found:
        return

    # Also check section words even without "go to" prefix
    # e.g. just "messages" or "inbox" or "reels" after opening a site
    if not section_found and nav_site and nav_site in SITE_SECTIONS:
        words = m.split()
        for word in words:
            if word in SITE_SECTIONS[nav_site]:
                open_in_chrome(SITE_SECTIONS[nav_site][word])
                last_opened_site["name"] = nav_site
                text = f"Opening {nav_site.title()} {word}, Boss."
                add_to_history("assistant", text)
                await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
                return

    # --- "open amazon and search for adidas shoes" (compound command) ---
    if site and ("search" in m or "find" in m or "look" in m or "shop" in m
                 or "buy" in m or "price" in m or "i want" in m or "show me" in m):
        if site in SEARCH_URLS and query:
            url = SEARCH_URLS[site].format(urllib.parse.quote(query))
            open_in_chrome(url)
            text = f"Searching {site.title()} for {query}, Boss."
            add_to_history("assistant", text)
            await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
            return

    # --- Play music / watch ---
    if any(w in m for w in ["play ", "play me", "listen to", "music", "watch "]):
        if not query:
            query = "relaxing music"
        url = f"https://www.youtube.com/results?search_query={urllib.parse.quote(query)}"
        open_in_chrome(url)
        text = f"Playing {query} on YouTube, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    # --- Shopping with brand/product (no specific site mentioned) ---
    if any(w in m for w in ["shop", "buy", "order", "price", "i want", "i need", "find me"]):
        if query:
            url = f"https://www.amazon.in/s?k={urllib.parse.quote(query)}"
            open_in_chrome(url)
            text = f"Searching Amazon for {query}, Boss."
            add_to_history("assistant", text)
            await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
            return

    # --- Search (no specific site) ---
    if any(w in m for w in ["search for", "search on", "google", "look up", "look for", "browse"]):
        if query:
            url = f"https://www.google.com/search?q={urllib.parse.quote(query)}"
            open_in_chrome(url)
            text = f"Googling {query}, Boss."
            add_to_history("assistant", text)
            await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
            return

    # --- Just open a known site ---
    if site:
        open_in_chrome(SITE_MAP[site])
        last_opened_site["name"] = site
        text = f"Opening {site.title()} in Chrome, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    # --- Go to / visit a URL ---
    if any(w in m for w in ["go to ", "navigate to", "take me to", "visit "]):
        for p in ["go to ", "navigate to ", "take me to ", "visit "]:
            if m.startswith(p): m = m[len(p):]; break
        target = m.strip().rstrip(".")
        if "." in target and " " not in target:
            if not target.startswith("http"): target = "https://" + target
            open_in_chrome(target)
            text = f"Opening {target}, Boss."
        else:
            url = f"https://www.google.com/search?q={urllib.parse.quote(target)}"
            open_in_chrome(url)
            text = f"Searching for {target}, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    # --- Open browser ---
    if any(w in m for w in ["open chrome", "open browser", "open safari"]):
        subprocess.Popen(["open", "-a", "Google Chrome"])
        text = "Opening Chrome, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    # --- Chrome interaction: click, scroll, go back, play first ---
    if any(w in m for w in ["first video", "first result", "first link", "click first",
                             "play first", "open first", "click on first"]):
        # Click the first YouTube video or first Google result
        await chrome_js("document.querySelector('a#video-title, h3 a, .ytd-video-renderer a')?.click()")
        text = "Clicking first result, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    if any(w in m for w in ["scroll down", "go down", "scroll more"]):
        await chrome_js("window.scrollBy(0, 600)")
        text = "Scrolling down, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    if any(w in m for w in ["scroll up", "go up"]):
        await chrome_js("window.scrollBy(0, -600)")
        text = "Scrolling up, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    if any(w in m for w in ["go back", "back", "previous page"]):
        await chrome_js("window.history.back()")
        text = "Going back, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    if any(w in m for w in ["refresh", "reload"]):
        await chrome_js("window.location.reload()")
        text = "Refreshing the page, Boss."
        add_to_history("assistant", text)
        await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
        return

    # --- Fallback: google the whole thing ---
    url = f"https://www.google.com/search?q={urllib.parse.quote(prompt)}"
    open_in_chrome(url)
    text = f"Searching for that, Boss."
    add_to_history("assistant", text)
    await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})

# ── Action commands — "open it", "run the website", "status" ─────────────────
OPEN_PATTERNS = ["open it", "open the website", "open the site", "run it",
                 "run the website", "run the site", "launch it", "launch the website",
                 "show it", "show the website", "yes open", "yes run", "yes launch", "open the app"]

STATUS_PATTERNS = ["status of build", "build status", "how is the build",
                   "how far", "percentage", "progress of build", "is it done",
                   "is it ready", "how is it going", "what percentage"]

async def handle_action(message, websocket):
    """Handle open/run/status commands."""
    m = message.lower().strip()

    # Open website / run project
    if any(p in m for p in OPEN_PATTERNS):
        url = active_build.get("server_url", "")
        pdir = active_build.get("dir", "")

        if url:
            subprocess.Popen(["open", url])
            text = f"Opening {url} in your browser, Boss."
            await websocket.send_json({"type": "done", "task_type": "info", "text": text, "speak_text": text, "speak": True})
            return True

        # No URL — try to find project and start dev server
        if not pdir:
            projects = sorted(PROJECTS_ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
            if projects:
                pdir = str(projects[0])

        if pdir and Path(pdir).exists():
            pkg = Path(pdir) / "package.json"
            if pkg.exists():
                # Start dev server and capture URL
                await websocket.send_json({"type": "start", "task_type": "info", "text": "Starting dev server, Boss..."})
                env = {**os.environ, "FORCE_COLOR": "0", "NO_COLOR": "1"}
                env["PATH"] = f"{Path.home() / '.local/bin'}:/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "")
                srv = await asyncio.create_subprocess_shell(
                    "npm run dev 2>&1 || npm start 2>&1",
                    cwd=pdir, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=env,
                )
                # Read output for ~8 seconds looking for localhost URL
                found_url = ""
                try:
                    for _ in range(40):
                        line_raw = await asyncio.wait_for(srv.stdout.readline(), timeout=0.2)
                        line = line_raw.decode("utf-8", errors="replace")
                        await websocket.send_json({"type": "stream", "text": line})
                        match = re.search(r'https?://localhost:\d+', line)
                        if match:
                            found_url = match.group(0)
                            break
                except (asyncio.TimeoutError, Exception):
                    pass

                if found_url:
                    active_build["server_url"] = found_url
                    subprocess.Popen(["open", found_url])
                    text = f"Server running at {found_url}, Boss. Opened in your browser."
                else:
                    text = f"Server is starting in {Path(pdir).name}, Boss. Check the terminal output above."
                await websocket.send_json({"type": "done", "task_type": "info", "text": text, "speak_text": text, "speak": True})
                return True
            else:
                # No package.json — just open the folder
                subprocess.Popen(["open", pdir])
                text = f"Opened the project folder, Boss. No package.json found to start a server."
                await websocket.send_json({"type": "done", "task_type": "info", "text": text, "speak_text": text, "speak": True})
                return True

        text = "No project to open yet, Boss. Ask me to build something first."
        await websocket.send_json({"type": "done", "task_type": "info", "text": text, "speak_text": text, "speak": True})
        return True

    # Build status
    if any(p in m for p in STATUS_PATTERNS) or ("status" in m and ("build" in m or "website" in m or active_build["running"])):
        b = active_build
        if b["running"]:
            lines = len(b["log"])
            last = "".join(b["log"][-3:]).strip()[:200] if b["log"] else "Starting..."
            text = (f"Build in progress, Boss. {b['name']} — "
                    f"{b['files_written']} files written, {b['commands_run']} commands run.\n\n"
                    f"Latest: {last}")
            speak_text = (f"Build is in progress Boss. {b['files_written']} files written, "
                          f"{b['commands_run']} commands run so far.")
        elif b["status"] == "complete":
            text = f"Build finished, Boss. {b['name']} — {b['files_written']} files, {b['commands_run']} commands."
            if b["server_url"]:
                text += f"\nServer: {b['server_url']}. Say 'open it' to launch."
            speak_text = f"Build is done Boss. {b['name'].replace('-',' ')} is ready."
        else:
            text = "No active build right now, Boss."
            speak_text = text
        await websocket.send_json({
            "type": "done", "task_type": "info",
            "text": text, "speak_text": speak_text, "speak": True,
        })
        return True

    return False

# ── Project Q&A — uses Claude CLI to read actual code and answer ─────────────
PROJECT_QA_TRIGGERS = [
    "how does it work", "how is it working", "explain the", "explain this",
    "how does the", "how did you", "what does the", "what is the",
    "walk me through", "tell me about the", "describe the",
    "show me the", "what tech", "what stack", "what framework",
    "how is the code", "code structure", "architecture",
    "summary of", "summarize", "give me a summary", "short summary",
    "deep explanation", "detailed explanation", "explain in detail",
    "how it works", "working of", "functionality",
]

def is_project_question(msg):
    """Check if the message is asking about a project's code/working."""
    m = msg.lower()
    if not any(t in m for t in PROJECT_QA_TRIGGERS):
        return False
    # Must have a recent build or reference a project
    if active_build["status"] in ("complete", "building"):
        return True
    if any(w in m for w in ["project", "app", "website", "site", "code", "it"]):
        return True
    return False

def get_detail_level(msg):
    """Determine if user wants brief or detailed answer."""
    m = msg.lower()
    if any(w in m for w in ["detail", "deep", "thorough", "in depth", "everything", "fully", "complete"]):
        return "detailed"
    if any(w in m for w in ["short", "brief", "summary", "summarize", "quick", "one line", "simple"]):
        return "brief"
    return "normal"

async def handle_project_qa(prompt, websocket):
    """Use Claude CLI to read the actual project code and answer questions."""
    pdir = active_build.get("dir", "")
    name = active_build.get("name", "project")

    if not pdir or not Path(pdir).exists():
        # Try to find the most recent project
        projects = sorted(PROJECTS_ROOT.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        if projects:
            pdir = str(projects[0])
            name = projects[0].name
        else:
            await websocket.send_json({
                "type": "done", "task_type": "info",
                "text": "No project found to analyze, Boss.",
                "speak_text": "No project found to analyze Boss.",
                "speak": True,
            })
            return

    detail = get_detail_level(prompt)
    if detail == "brief":
        instruction = (
            f"Look at the code in this project directory and answer this question in 2-3 short spoken sentences. "
            f"Keep it concise — this will be spoken aloud. No markdown, no bullet points.\n\n"
            f"Question: {prompt}"
        )
    elif detail == "detailed":
        instruction = (
            f"Look at the code in this project directory and give a thorough, detailed explanation. "
            f"Cover architecture, key files, how components connect, and the tech stack. "
            f"But still use plain conversational English — no markdown formatting.\n\n"
            f"Question: {prompt}"
        )
    else:
        instruction = (
            f"Look at the code in this project directory and answer this question clearly. "
            f"Use plain conversational English, 3-5 sentences. No markdown.\n\n"
            f"Question: {prompt}"
        )

    await websocket.send_json({
        "type": "start", "task_type": "info",
        "text": f"Let me look at the {name} code, Boss...",
    })

    add_to_history("user", prompt)

    env = {**os.environ, "FORCE_COLOR": "0", "NO_COLOR": "1"}
    env["PATH"] = f"{Path.home() / '.local/bin'}:/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "")

    proc = await asyncio.create_subprocess_exec(
        "claude", "--print", "--dangerously-skip-permissions", "--bare", instruction,
        cwd=pdir,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env=env,
    )
    chunks = []
    async for raw in proc.stdout:
        line = raw.decode("utf-8", errors="replace")
        chunks.append(line)
        await websocket.send_json({"type": "stream", "text": line})
    await proc.wait()

    answer = "".join(chunks).strip()
    add_to_history("assistant", answer)

    # For speech, trim to first 3 sentences if long
    speak_text = answer
    sentences = re.split(r'(?<=[.!?])\s+', answer)
    if len(sentences) > 4:
        speak_text = " ".join(sentences[:3]) + " I've shown the full details on screen, Boss."

    await websocket.send_json({
        "type": "done", "task_type": "info",
        "text": answer,
        "speak_text": speak_text,
        "speak": True,
    })

@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            raw     = await websocket.receive_text()
            payload = json.loads(raw)
            message = payload.get("message","").strip()
            if not message: continue

            intent = classify_intent(message)

            if intent == "open":
                await handle_action(message, websocket)
            elif intent == "status":
                await handle_action("status of build", websocket)
            elif intent == "web_action":
                await handle_web_action(message, websocket)
            elif intent == "build":
                if active_build["running"]:
                    text = f"Already building {active_build['name']}, Boss. Wait for it to finish or ask for status."
                    await websocket.send_json({"type":"done","task_type":"info","text":text,"speak_text":text,"speak":True})
                else:
                    await handle_coding(message, websocket)
            elif intent == "project_qa":
                await handle_project_qa(message, websocket)
            else:
                await handle_info(message, websocket)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try: await websocket.send_json({"type":"error","text":str(e),"speak":True,"speak_text":"Sorry Boss, something went wrong."})
        except: pass

if STATIC_DIR.exists():
    app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")
else:
    @app.get("/")
    def root():
        return HTMLResponse("<h2 style='font-family:monospace;color:#22d3a5;padding:40px'>Run ./run.sh to build Jarvis first.</h2>")
