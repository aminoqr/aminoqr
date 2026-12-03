#!/usr/bin/env python3
"""Pixel Studio: draws the SVG art for the aminoqr profile README.

Run from anywhere:

    python scripts/generate.py

It needs network access (GitHub API, the public contribution calendar and
Open-Meteo for the weather). GITHUB_TOKEN is optional and only raises the API
rate limits; the GitHub Action passes its own. Pillow is optional: with it the
avatar is redrawn as real pixel blocks, without it the avatar is embedded and
scaled up with nearest-neighbour rendering.

Set PIXEL_CACHE=/some/dir to cache API responses while you tweak the art.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html
import io
import json
import math
import os
import random
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------------------
# What to draw. Edit this block; everything below reads from it.
# ---------------------------------------------------------------------------

USER = "aminoqr"
SIGN = "AMIN ASYLBYEK"
CITY = "Warsaw"
LAT, LON, TZ = 52.2297, 21.0122, "Europe/Warsaw"

# {current} is the public repo you pushed to most recently.
ABOUT = [
    "Computer Science student at SWPS University and 42 Warsaw. C close to the "
    "metal, Python around small LLMs, and graph algorithms for fun.",
    "Open to software engineering internships: remote, hybrid or on-site.",
]

PROJECTS = [
    {
        "repo": "pac-man",
        "blurb": "A playable Pac-Man in Python, built as a pair: four ghost "
        "personalities, BFS / DFS / A* pathfinding and generated mazes.",
        "tag": "4 ghost AIs · A*",
        "short": "a playable Pac-Man with ghost AI",
    },
    {
        "repo": "agent-smith",
        "blurb": "An LLM agent that writes Python instead of JSON tool calls, run "
        "in a process-isolated sandbox built from scratch.",
        "tag": "MBPP 9/10 · 279 tests",
        "short": "an LLM agent that writes Python",
    },
    {
        "repo": "RAG-against-the-machine",
        "blurb": "Ask the vLLM codebase questions in plain English. BM25 + "
        "Qwen3-0.6B, grounded answers with citations, CPU only.",
        "tag": "Recall@5 86%",
        "short": "RAG over the vLLM codebase",
    },
    {
        "repo": "call-me-maybe",
        "blurb": "Function calling for Qwen3-0.6B. Illegal logits are masked "
        "while decoding, so output can't leave the JSON schema.",
        "tag": "18% → 100% correct",
        "short": "constrained decoding for a 0.6B model",
    },
    {
        "repo": "fly-in",
        "blurb": "Routes a drone fleet through capacity-limited zones with "
        "hand-rolled Dijkstra and Yen's k-shortest paths.",
        "tag": "hardest map ~111 ms",
        "short": "a drone-routing simulator",
    },
    {
        "repo": "codexion",
        "blurb": "Dining Philosophers in C, reskinned: threads race for shared "
        "dongles under FIFO and earliest-deadline-first.",
        "tag": "burnout logged ≤10 ms",
        "short": "a concurrency simulator in C",
    },
]

NOW = [
    ("building", "{current}{current_note}"),
    ("learning", "graph algorithms · ML fundamentals · Polish"),
    ("practice", "LeetCode + NeetCode, auto-synced to GitHub"),
    ("commute", "coding on the way in, personal growth on the way back"),
]

STACK = [
    ("languages", ["C", "Python", "Shell"]),
    ("ai / llm", ["LLM agents", "RAG", "constrained decoding", "PyTorch", "NumPy", "Pandas"]),
    ("backend / infra", ["FastAPI", "httpx", "Pydantic", "Docker", "NGINX", "MariaDB"]),
    ("tools", ["Git", "Linux", "Make", "pytest", "mypy", "GitHub Actions", "VS Code"]),
]
STACK_COLORS = {"ai / llm": "#a371f7", "backend / infra": "#58a6ff", "tools": "#f0883e"}

# Repos kept off the profile entirely: not on the monitor, never "building".
HIDDEN = {"intern-net"}

# Repos that never count as "what I'm building right now".
NOT_CURRENT = {USER, "leetcode-solutions", "neetcode-submissions"} | HIDDEN

# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
README = ROOT / "README.md"
RAW = f"https://raw.githubusercontent.com/{USER}/{USER}/main/assets"
CACHE = os.environ.get("PIXEL_CACHE")

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, 'Liberation Mono', monospace"

LANG_COLORS = {
    "Python": "#3572A5", "C": "#555555", "C++": "#f34b7d", "Shell": "#89e051",
    "Jupyter Notebook": "#DA5B0B", "Dockerfile": "#384d54", "Makefile": "#427819",
    "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "HTML": "#e34c26", "CSS": "#663399",
    "PHP": "#4F5D95", "Go": "#00ADD8", "Rust": "#dea584", "Java": "#b07219",
    "Roff": "#ecdebe", "PowerShell": "#012456", "Batchfile": "#C1F12E",
}

PALETTES = {
    "dark": {
        "card": "#161b22", "border": "#30363d", "text": "#e6edf3", "text2": "#c9d1d9",
        "muted": "#8b949e", "accent": "#3fb950", "chip": "#21262d", "frame": "#e6edf3",
        "levels": ["#21262d", "#0e4429", "#006d32", "#26a641", "#39d353"],
        "icon_alpha": 0.20, "tint": ("#ffffff", 0.25),
    },
    "light": {
        "card": "#f6f8fa", "border": "#d0d7de", "text": "#1f2328", "text2": "#32383f",
        "muted": "#59636e", "accent": "#1a7f37", "chip": "#ffffff", "frame": "#1f2328",
        "levels": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
        "icon_alpha": 0.14, "tint": ("#000000", 0.12),
    },
}

WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog",
    48: "rime fog", 51: "light drizzle", 53: "drizzle", 55: "dense drizzle",
    56: "freezing drizzle", 57: "freezing drizzle", 61: "light rain", 63: "rain",
    65: "heavy rain", 66: "freezing rain", 67: "freezing rain", 71: "light snow",
    73: "snow", 75: "heavy snow", 77: "snow grains", 80: "rain showers",
    81: "rain showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# 5x7 pixel font. Lowercase is drawn as uppercase.
FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "J": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."],
    "X": ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
    "Y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
    "3": ["#####", "...#.", "..#..", "...#.", "....#", "#...#", ".###."],
    "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": ["..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
    ">": [".#...", "..#..", "...#.", "....#", "...#.", "..#..", ".#..."],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    ",": [".....", ".....", ".....", ".....", ".##..", "..#..", ".#..."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
    ":": [".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."],
    "/": ["....#", "....#", "...#.", "..#..", ".#...", "#....", "#...."],
    "%": ["##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    "'": ["..#..", "..#..", ".....", ".....", ".....", ".....", "....."],
    "_": [".....", ".....", ".....", ".....", ".....", ".....", "#####"],
    "·": [".....", ".....", ".....", ".##..", ".##..", ".....", "....."],
    "°": [".##..", "#..#.", ".##..", ".....", ".....", ".....", "....."],
    "★": ["..#..", "..#..", "#####", ".###.", ".#.#.", "#...#", "....."],
}


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def esc(s: str) -> str:
    return html.escape(str(s), quote=True)


def mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def wrap(text: str, max_px: float, size: float, factor: float, max_lines: int = 0) -> list[str]:
    limit = max(8, int(max_px / (size * factor)))
    lines: list[str] = []
    line = ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > limit:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: limit - 1].rstrip() + "…"
    return lines


def text(x, y, s, size, fill, font=SANS, weight=None, anchor=None, extra="") -> str:
    attrs = f' font-weight="{weight}"' if weight else ""
    attrs += f' text-anchor="{anchor}"' if anchor else ""
    return (f'<text x="{fmt(x)}" y="{fmt(y)}" font-family="{font}" font-size="{fmt(size)}" '
            f'fill="{fill}"{attrs}{extra}>{html.escape(str(s), quote=False)}</text>')


def pixel_path(s: str, x: float, y: float, px: float) -> str:
    d = []
    cx = x
    for ch in s.upper():
        rows = FONT.get(ch)
        if rows:
            for ry, row in enumerate(rows):
                i = 0
                while i < 5:
                    if row[i] != "#":
                        i += 1
                        continue
                    j = i
                    while j < 5 and row[j] == "#":
                        j += 1
                    w = (j - i) * px
                    d.append(f"M{fmt(cx + i * px)} {fmt(y + ry * px)}h{fmt(w)}v{fmt(px)}h{fmt(-w)}z")
                    i = j
        cx += 6 * px
    return "".join(d)


def pixel_text(s: str, x: float, y: float, px: float, fill: str, extra: str = "") -> str:
    return f'<path d="{pixel_path(s, x, y, px)}" fill="{fill}"{extra}/>'


def pixel_width(s: str, px: float) -> float:
    return (len(s) * 6 - 1) * px if s else 0


def svg(w: int, h: int, label: str, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-label="{esc(label)}">\n{body}\n</svg>\n')


def card_rect(x: float, w: float, h: float, p: dict) -> str:
    return (f'<rect x="{fmt(x + 0.5)}" y="0.5" width="{fmt(w - 1)}" height="{fmt(h - 1)}" rx="12" '
            f'fill="{p["card"]}" stroke="{p["border"]}"/>')


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------

def http(url: str, *, data: bytes | None = None, headers: dict | None = None, raw: bool = False):
    key = None
    if CACHE and data is None:
        key = Path(CACHE) / hashlib.sha1(url.encode()).hexdigest()
        if key.exists():
            body = key.read_bytes()
            return body if raw else json.loads(body)
    h = {"User-Agent": "pixel-studio-readme"}
    h.update(headers or {})
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com"):
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read()
    if key:
        key.parent.mkdir(parents=True, exist_ok=True)
        key.write_bytes(body)
    return body if raw else json.loads(body)


def api(path: str, **params):
    url = "https://api.github.com" + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return http(url, headers={"Accept": "application/vnd.github+json"})


def attempt(label: str, fn, fallback):
    try:
        return fn()
    except Exception as exc:  # one flaky source shouldn't stop the redraw
        print(f"warning: {label}: {exc}", file=sys.stderr)
        return fallback


def search_count(kind: str, q: str) -> int:
    return int(api(f"/search/{kind}", q=q, per_page=1)["total_count"])


def language_totals(repos: list[dict]) -> list[str]:
    totals: dict[str, int] = {}
    for r in repos:
        if not r.get("size"):
            continue
        for lang, n in api(f"/repos/{USER}/{r['name']}/languages").items():
            totals[lang] = totals.get(lang, 0) + n
    return sorted(totals, key=totals.get, reverse=True)


LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
GQL = ("query($login: String!) { user(login: $login) { contributionsCollection { "
       "contributionCalendar { weeks { contributionDays { date contributionCount "
       "contributionLevel } } } } } }")


def calendar_graphql() -> list[dict]:
    body = json.dumps({"query": GQL, "variables": {"login": USER}}).encode()
    res = http("https://api.github.com/graphql", data=body, headers={"Content-Type": "application/json"})
    if res.get("errors"):
        raise RuntimeError(res["errors"][0].get("message", "graphql error"))
    weeks = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [{"date": d["date"], "count": d["contributionCount"], "level": LEVELS.get(d["contributionLevel"], 0)}
            for w in weeks for d in w["contributionDays"]]


def calendar_scrape() -> list[dict]:
    page = http(f"https://github.com/users/{USER}/contributions", raw=True,
                headers={"Accept": "text/html"}).decode("utf-8", "replace")
    tips = {}
    for m in re.finditer(r'<tool-tip\b[^>]*\bfor="([^"]+)"[^>]*>([^<]*)</tool-tip>', page):
        n = re.match(r"\s*([\d,]+) contribution", m.group(2))
        tips[m.group(1)] = int(n.group(1).replace(",", "")) if n else 0
    days = []
    for m in re.finditer(r'<td\b[^>]*\bdata-date="[^"]+"[^>]*>', page):
        tag = m.group(0)
        date = re.search(r'data-date="([^"]+)"', tag).group(1)
        lv = re.search(r'data-level="(\d)"', tag)
        ident = re.search(r'\bid="([^"]+)"', tag)
        level = int(lv.group(1)) if lv else 0
        count = tips.get(ident.group(1), level) if ident else level
        days.append({"date": date, "count": count, "level": level})
    if not days:
        raise RuntimeError("no calendar cells found")
    days.sort(key=lambda d: d["date"])
    return days


def calendar() -> list[dict]:
    if os.environ.get("GITHUB_TOKEN"):
        days = attempt("graphql calendar", calendar_graphql, None)
        if days:
            return days
    return calendar_scrape()


def streaks(days: list[dict]) -> tuple[int, int]:
    best = run = 0
    for d in days:
        run = run + 1 if d["count"] > 0 else 0
        best = max(best, run)
    i = len(days) - 1
    if i >= 0 and days[i]["count"] == 0:  # today isn't over yet
        i -= 1
    current = 0
    while i >= 0 and days[i]["count"] > 0:
        current += 1
        i -= 1
    return current, best


def recent_commits(repos: list[dict], limit: int = 10) -> list[tuple[str, str]]:
    items = []
    for r in [r for r in repos if r["name"] != USER and r["name"] not in HIDDEN][:5]:
        # three per repo, so one busy repo can't fill the whole screen
        commits = attempt(f"commits {r['name']}",
                          lambda r=r: api(f"/repos/{USER}/{r['name']}/commits", author=USER, per_page=3), [])
        for c in commits:
            msg = c["commit"]["message"].strip().splitlines()[0].strip()
            items.append((c["commit"]["author"]["date"], r["name"], msg))
    items.sort(reverse=True)
    return [(repo, msg) for _, repo, msg in items[:limit]]


def weather_kind(code: int) -> str:
    if code in (0, 1):
        return "clear"
    if code in (45, 48):
        return "fog"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "storm"
    return "cloudy"


def weather(now: dt.datetime) -> dict:
    def fetch():
        q = urllib.parse.urlencode({"latitude": LAT, "longitude": LON, "timezone": TZ,
                                    "current": "temperature_2m,weather_code,is_day"})
        cur = http(f"https://api.open-meteo.com/v1/forecast?{q}")["current"]
        code = int(cur["weather_code"])
        return {"kind": weather_kind(code), "is_day": bool(cur["is_day"]),
                "temp": round(cur["temperature_2m"]), "desc": WMO.get(code, "weather")}
    return attempt("weather", fetch, {"kind": "clear", "is_day": 7 <= now.hour < 17, "temp": None, "desc": "clear sky"})


def avatar_fragment(url: str, size: int = 112, grid: int = 28) -> str:
    sep = "&" if "?" in url else "?"
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        raw = http(f"{url}{sep}s=168", raw=True)
        img = Image.open(io.BytesIO(raw)).convert("RGB").resize((grid, grid), Image.Resampling.BOX)
        img = img.quantize(colors=32).convert("RGB")
        cell = size / grid
        rects = []
        for j in range(grid):
            i = 0
            while i < grid:
                c = img.getpixel((i, j))
                k = i
                while k < grid and img.getpixel((k, j)) == c:
                    k += 1
                rects.append(f'<rect x="{fmt(i * cell)}" y="{fmt(j * cell)}" width="{fmt((k - i) * cell)}" '
                             f'height="{fmt(cell)}" fill="#{c[0]:02x}{c[1]:02x}{c[2]:02x}"/>')
                i = k
        return f'<g shape-rendering="crispEdges">{"".join(rects)}</g>'
    raw = http(f"{url}{sep}s={grid}", raw=True)
    mime = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"
    b64 = base64.b64encode(raw).decode()
    return (f'<image width="{size}" height="{size}" href="data:{mime};base64,{b64}" '
            f'style="image-rendering:pixelated" image-rendering="optimizeSpeed"/>')


def collect() -> dict:
    now = dt.datetime.now(ZoneInfo(TZ))
    user = api(f"/users/{USER}")
    repos = [r for r in api(f"/users/{USER}/repos", per_page=100, type="owner", sort="pushed")
             if not r["fork"] and not r.get("private")]
    days = attempt("calendar", calendar, [])
    current, best = streaks(days)
    this_year = sum(d["count"] for d in days if d["date"].startswith(str(now.year)))
    current_repo = next((r["name"] for r in repos if r["name"] not in NOT_CURRENT), "")
    note = next((p.get("short") for p in PROJECTS if p["repo"] == current_repo), None)
    if note is None:
        note = next((r.get("description") for r in repos if r["name"] == current_repo), None)
    return {
        "now": now,
        "name": user.get("name") or USER,
        "location": user.get("location") or CITY,
        "followers": user.get("followers", 0),
        "public_repos": user.get("public_repos", len(repos)),
        "repos": {r["name"]: r for r in repos},
        "stars": sum(r["stargazers_count"] for r in repos),
        "commits": attempt("commit count", lambda: search_count("commits", f"author:{USER}"), 0),
        "prs": attempt("pr count", lambda: search_count("issues", f"author:{USER} type:pr"), 0),
        "languages": attempt("languages", lambda: language_totals(repos), []),
        "days": days,
        "streak": current,
        "best": best,
        "this_year": this_year,
        "commit_lines": attempt("recent commits", lambda: recent_commits(repos), []),
        "weather": weather(now),
        "avatar": attempt("avatar", lambda: avatar_fragment(user["avatar_url"]), ""),
        "current": current_repo,
        "current_note": f" · {note}" if note else "",
    }


# ---------------------------------------------------------------------------
# the room
# ---------------------------------------------------------------------------

SKY = {
    ("clear", True): "#7cc0ef", ("clear", False): "#121a30",
    ("cloudy", True): "#9fb4c9", ("cloudy", False): "#1b2337",
    ("rain", True): "#7d8fa3", ("rain", False): "#182030",
    ("snow", True): "#b7c4d3", ("snow", False): "#222b3f",
    ("fog", True): "#a9b3bf", ("fog", False): "#2a3142",
    ("storm", True): "#56647a", ("storm", False): "#131927",
}


def draw_room(d: dict) -> str:
    W, H, U = 840, 440, 4
    now = d["now"]
    rnd = random.Random(now.strftime("%Y-%m-%d"))
    out: list[str] = []
    add = out.append

    def R(x, y, w, h, c, extra=""):
        add(f'<rect x="{fmt(x * U)}" y="{fmt(y * U)}" width="{fmt(w * U)}" height="{fmt(h * U)}" fill="{c}"{extra}/>')

    # wall, baseboard, floor
    R(0, 0, 210, 86, "#232a3d")
    for x in range(4, 210, 8):
        R(x, 0, 2, 84, "#262f45")
    R(0, 84, 210, 3, "#3a2718")
    R(0, 87, 210, 23, "#5b3b23")
    R(0, 87, 210, 1, "#6b4629")
    for y in (93, 99, 105):
        R(0, y, 210, 1, "#452c19")
    for row, (y0, y1) in enumerate(((88, 93), (94, 99), (100, 105), (106, 110))):
        for x in range((row * 17) % 40 + 6, 210, 40):
            R(x, y0, 1, y1 - y0, "#452c19")

    # window and the weather behind it
    gx, gy, gw, gh = 14, 12, 44, 38
    w = d["weather"]
    kind, day = w["kind"], w["is_day"]
    sky = SKY[(kind, day)]
    R(12, 10, 48, 42, "#11151f")
    add(f'<clipPath id="glass"><rect x="{gx * U}" y="{gy * U}" width="{gw * U}" height="{gh * U}"/></clipPath>')
    add('<g clip-path="url(#glass)">')
    R(gx, gy, gw, gh, sky)
    if day and kind == "clear":
        sun = "#ffd75e"
        R(45, 15, 4, 6, sun)
        R(44, 16, 6, 4, sun)
        add('<g><animate attributeName="opacity" values="1;.3;1" dur="3s" repeatCount="indefinite"/>')
        for x, y, ww, hh in ((46, 12, 2, 1), (46, 23, 2, 1), (41, 17, 1, 2), (52, 17, 1, 2),
                             (42, 13, 1, 1), (51, 13, 1, 1), (42, 22, 1, 1), (51, 22, 1, 1)):
            R(x, y, ww, hh, sun)
        add('</g>')
    if not day and kind in ("clear", "cloudy"):
        for _ in range(16 if kind == "clear" else 6):
            sx, sy = rnd.randrange(gx + 1, gx + gw - 1), rnd.randrange(gy + 1, gy + gh - 6)
            if 42 <= sx <= 53 and 12 <= sy <= 22:
                continue
            add(f'<rect x="{sx * U}" y="{sy * U}" width="{U}" height="{U}" fill="#f4f1e6">'
                f'<animate attributeName="opacity" values="1;.2;1" dur="{rnd.uniform(2, 5):.1f}s" '
                f'begin="{rnd.uniform(0, 3):.1f}s" repeatCount="indefinite"/></rect>')
        moon = "#f1e9d2"
        for x, y, ww in ((46, 14, 3), (45, 15, 5), (44, 16, 7), (44, 17, 7), (44, 18, 7), (45, 19, 5), (46, 20, 3)):
            R(x, y, ww, 1, moon)
        for x, y, ww in ((48, 13, 3), (47, 14, 5), (46, 15, 7), (46, 16, 7), (46, 17, 7), (47, 18, 5), (48, 19, 3)):
            R(x, y, ww, 1, sky)
    if kind in ("cloudy", "rain", "snow", "storm"):
        if day:
            cc = {"cloudy": "#eef2f7", "snow": "#e6ebf1"}.get(kind, "#c3ccd6")
        else:
            cc = {"cloudy": "#3a4358", "snow": "#414b60"}.get(kind, "#2c3445")
        add('<g><animateTransform attributeName="transform" type="translate" '
            'values="-20 0;20 0;-20 0" dur="30s" repeatCount="indefinite"/>')
        spots = [(14, 14), (38, 19)] + ([] if kind == "cloudy" else [(22, 25), (44, 30)])
        for x, y in spots:
            R(x + 3, y, 5, 2, cc)
            R(x + 1, y + 2, 10, 2, cc)
            R(x, y + 4, 13, 2, cc)
        add('</g>')
    if kind in ("rain", "storm"):
        add(f'<g opacity=".75"><animateTransform attributeName="transform" type="translate" '
            f'from="0 0" to="0 {gh * U}" dur="0.8s" repeatCount="indefinite"/>')
        for _ in range(18):
            x, y = rnd.randrange(gx, gx + gw), rnd.randrange(gy, gy + gh)
            R(x, y, 1, 3, "#9cc3f0")
            R(x, y - gh, 1, 3, "#9cc3f0")
        add('</g>')
    if kind == "snow":
        add(f'<g><animateTransform attributeName="transform" type="translate" '
            f'from="0 0" to="0 {gh * U}" dur="9s" repeatCount="indefinite"/>')
        for _ in range(24):
            x, y = rnd.randrange(gx, gx + gw), rnd.randrange(gy, gy + gh)
            R(x, y, 1, 1, "#ffffff")
            R(x, y - gh, 1, 1, "#ffffff")
        add('</g>')
    if kind == "fog":
        for i, y in enumerate((20, 30, 40)):
            a, b = (-24, 24) if i % 2 else (24, -24)
            add(f'<g opacity=".45"><animateTransform attributeName="transform" type="translate" '
                f'values="{a} 0;{b} 0;{a} 0" dur="{18 + i * 4}s" repeatCount="indefinite"/>')
            R(gx - 8, y, gw + 16, 3, "#d5dbe3")
            add('</g>')
    if kind == "storm":
        add(f'<rect x="{gx * U}" y="{gy * U}" width="{gw * U}" height="{gh * U}" fill="#ffffff" opacity="0">'
            f'<animate attributeName="opacity" values="0;0;0;0;0;.8;0;.5;0;0" dur="6s" '
            f'repeatCount="indefinite"/></rect>')
    add('</g>')
    R(35, 12, 2, 38, "#11151f")
    R(14, 30, 44, 2, "#11151f")
    R(16, 14, 1, 4, "#ffffff", ' opacity=".10"')
    R(17, 14, 1, 2, "#ffffff", ' opacity=".10"')
    R(10, 52, 52, 3, "#6e4a2b")
    R(10, 52, 52, 1, "#86603e")
    R(11, 55, 50, 1, "#1b2131")
    label = CITY.upper() + (f" {w['temp']}°C" if w["temp"] is not None else "")
    add(pixel_text(label, 48, 16, 2, "#8b93a7"))

    # name sign
    tw = pixel_width(SIGN, 3)
    sw, sh = tw + 32, 21 + 20
    sx, sy = round((W - sw) / 2), 24
    add(f'<rect x="{sx + 6}" y="{sy + 6}" width="{sw}" height="{sh}" fill="#141824" opacity=".55"/>')
    add(f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" fill="#f1e9d2" stroke="#141824" stroke-width="4"/>')
    add(pixel_text(SIGN, sx + 16, sy + 10, 3, "#1b1f2a"))

    # clock: hands show the time of the last redraw, the second hand keeps going
    cx, cy, r = 768, 72, 26
    hour_a = (now.hour % 12 + now.minute / 60) * 30
    min_a = (now.minute + now.second / 60) * 6

    def hand(angle, length, width, color="#141824", extra=""):
        x2 = cx + length * math.sin(math.radians(angle))
        y2 = cy - length * math.cos(math.radians(angle))
        return (f'<line x1="{cx}" y1="{cy}" x2="{fmt(x2)}" y2="{fmt(y2)}" stroke="{color}" '
                f'stroke-width="{width}" stroke-linecap="square"{extra}/>')

    add('<g shape-rendering="geometricPrecision">')
    add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#efe6cf" stroke="#141824" stroke-width="4"/>')
    for k in range(12):
        a = math.radians(k * 30)
        inner = r - (8 if k % 3 == 0 else 5)
        add(f'<line x1="{fmt(cx + inner * math.sin(a))}" y1="{fmt(cy - inner * math.cos(a))}" '
            f'x2="{fmt(cx + (r - 3) * math.sin(a))}" y2="{fmt(cy - (r - 3) * math.cos(a))}" '
            f'stroke="#141824" stroke-width="{2 if k % 3 == 0 else 1}"/>')
    add(hand(hour_a, 12, 4))
    add(hand(min_a, 18, 3))
    sec = now.second * 6
    add(f'<line x1="{cx}" y1="{cy + 4}" x2="{cx}" y2="{cy - 20}" stroke="#d1495b" stroke-width="1.5">'
        f'<animateTransform attributeName="transform" type="rotate" from="{sec} {cx} {cy}" '
        f'to="{sec + 360} {cx} {cy}" dur="60s" repeatCount="indefinite"/></line>')
    add(f'<circle cx="{cx}" cy="{cy}" r="3" fill="#141824"/>')
    add('</g>')

    # shelves: one book per language, plus a 42 plaque
    wood, wood_dark = "#6e4a2b", "#4e3420"
    for y in (44, 62):
        R(150, y, 48, 2, wood)
        R(150, y + 2, 48, 1, wood_dark)
        R(154, y + 2, 2, 3, wood_dark)
        R(192, y + 2, 2, 3, wood_dark)
    x = 152
    heights = [15, 13, 14, 12, 15, 11, 13, 12, 14]
    for i, lang in enumerate(d["languages"][:9]):
        bw = 4 if i % 2 == 0 else 3
        bh = heights[i]
        color = LANG_COLORS.get(lang, "#8b949e")
        R(x, 44 - bh, bw, bh, color)
        R(x, 44 - bh + 2, bw, 1, "#ffffff", ' opacity=".28"')
        R(x, 44 - 3, bw, 1, "#000000", ' opacity=".22"')
        x += bw + 1
    R(154, 54, 12, 8, "#141824")
    add(pixel_text("42", 154 * U + (48 - pixel_width("42", 2)) / 2, 54 * U + 9, 2, "#f1e9d2"))
    R(172, 59, 18, 3, "#3572A5")
    R(172, 59, 18, 1, "#ffffff", ' opacity=".2"')
    R(174, 56, 14, 3, "#d1b35a")
    R(174, 56, 14, 1, "#ffffff", ' opacity=".2"')

    # lamp light, desk, lamp
    add(f'<polygon points="{65 * U},{36 * U} {77 * U},{36 * U} {92 * U},{66 * U} {50 * U},{66 * U}" '
        f'fill="#f5c451" opacity=".07"><animate attributeName="opacity" values=".07;.09;.06;.07" '
        f'dur="5s" repeatCount="indefinite"/></polygon>')
    R(64, 66, 88, 3, "#7c5232")
    R(64, 69, 88, 1, "#5e3d24")
    R(67, 70, 3, 17, "#5e3d24")
    R(146, 70, 3, 17, "#5e3d24")
    R(70, 78, 76, 1, "#4b301c")
    R(54, 66, 32, 1, "#f5c451", ' opacity=".18"')
    R(68, 64, 9, 2, "#4a5163")
    R(71, 36, 2, 28, "#8b93a7")
    R(69, 30, 4, 1, "#c99a2e")
    R(67, 31, 8, 2, "#f5c451")
    R(65, 33, 12, 3, "#f5c451")
    R(66, 36, 10, 1, "#fff2b8")

    # monitor scrolling recent commits
    R(80, 26, 56, 36, "#3c4456")
    R(82, 28, 52, 32, "#0b0f17")
    R(105, 62, 6, 2, "#3c4456")
    R(100, 64, 16, 2, "#3c4456")
    R(131, 60, 1, 1, "#3fb950")
    sx0, sy0, sw0, sh0 = 82 * U, 28 * U, 52 * U, 32 * U
    add(text(sx0 + 8, sy0 + 14, "$ git log --oneline", 8, "#e6edf3", font=MONO))
    add(f'<rect x="{sx0 + 102}" y="{sy0 + 7}" width="5" height="8" fill="#7ee787">'
        f'<animate attributeName="opacity" values="1;0" calcMode="discrete" dur="1s" repeatCount="indefinite"/></rect>')
    lines = d["commit_lines"] or [("profile", "no public commits yet")]
    lh = 11
    add(f'<clipPath id="screen"><rect x="{sx0}" y="{sy0 + 20}" width="{sw0}" height="{sh0 - 22}"/></clipPath>')
    add(f'<g clip-path="url(#screen)"><g><animateTransform attributeName="transform" type="translate" '
        f'from="0 0" to="0 {-len(lines) * lh}" dur="{len(lines) * 1.8:.1f}s" repeatCount="indefinite"/>')
    for i in range(len(lines) * 2):
        repo, msg = lines[i % len(lines)]
        repo = repo if len(repo) <= 14 else repo[:13] + "…"
        rest = f" {msg}"
        room = 40 - len(repo) - 1
        if len(rest) > room:
            rest = rest[: room - 1] + "…"
        add(f'<text x="{sx0 + 8}" y="{sy0 + 32 + i * lh}" font-family="{MONO}" font-size="8">'
            f'<tspan fill="#79c0ff">{esc(repo)}:</tspan><tspan fill="#7ee787">{esc(rest)}</tspan></text>')
    add('</g></g>')

    # mug + steam
    mug = "#e9e4d8"
    R(140, 60, 6, 6, mug)
    R(141, 60, 4, 1, "#5b3b23")
    R(146, 61, 2, 1, mug)
    R(147, 62, 1, 2, mug)
    R(146, 64, 2, 1, mug)
    for i, x in enumerate((141, 143, 142)):
        add(f'<rect x="{x * U}" y="{56 * U}" width="{U}" height="{2 * U}" fill="#c9d1d9" opacity="0">'
            f'<animate attributeName="opacity" values="0;.6;0" dur="2.4s" begin="{i * 0.8:.1f}s" repeatCount="indefinite"/>'
            f'<animateTransform attributeName="transform" type="translate" values="0 8;0 -16" dur="2.4s" '
            f'begin="{i * 0.8:.1f}s" repeatCount="indefinite"/></rect>')

    # office chair, pulled out in front of the desk; its back rises above the desktop
    chair, chair_dark, chair_edge = "#343b4e", "#232838", "#4a536b"
    R(123, 60, 10, 1, chair_edge)
    R(122, 61, 12, 12, chair)
    R(122, 61, 1, 11, chair_edge)
    R(124, 63, 8, 1, chair_dark)
    R(118, 73, 20, 2, "#3d4559")
    R(118, 75, 20, 1, chair_dark)
    R(127, 76, 2, 8, chair_dark)
    R(120, 84, 16, 1, chair_dark)
    for x in (120, 127, 134):
        R(x, 85, 2, 2, "#151a26")

    # plant, swaying a little
    R(19, 76, 14, 2, "#c96a3e")
    R(20, 78, 12, 8, "#b5562f")
    R(21, 86, 10, 1, "#9a4524")
    add(f'<g><animateTransform attributeName="transform" type="rotate" '
        f'values="-2 {26 * U} {76 * U};2 {26 * U} {76 * U};-2 {26 * U} {76 * U}" dur="7s" repeatCount="indefinite"/>')
    R(25, 55, 2, 21, "#2b7d38")
    for i, (x, y, ww) in enumerate(((17, 60, 8), (27, 63, 8), (18, 67, 7), (27, 56, 7), (21, 52, 6), (27, 70, 6))):
        R(x, y, ww, 3, "#3aa24a" if i % 2 == 0 else "#2f8f3f")
        R(x, y, ww, 1, "#57c05f")
    add('</g>')

    # sleeping cat
    cat, cat_dark, cat_light = "#e8a04a", "#c97f2e", "#f3c27a"
    R(158, 87, 24, 1, "#3f2817", ' opacity=".7"')
    add(f'<g><animateTransform attributeName="transform" type="rotate" '
        f'values="0 {160 * U} {86 * U};-7 {160 * U} {86 * U};0 {160 * U} {86 * U}" dur="3s" repeatCount="indefinite"/>')
    R(152, 85, 8, 2, cat)
    R(151, 85, 2, 2, cat_dark)
    add('</g>')
    R(161, 80, 11, 1, cat)
    R(160, 81, 14, 6, cat)
    for x, h in ((163, 3), (166, 4), (169, 3)):
        R(x, 81 if h == 3 else 80, 1, h, cat_dark)
    R(161, 86, 10, 1, cat_light)
    R(173, 78, 6, 1, cat)
    R(172, 79, 8, 8, cat)
    R(173, 77, 2, 1, cat)
    R(177, 77, 2, 1, cat)
    R(174, 82, 2, 1, "#5a3a1a")
    R(177, 82, 2, 1, "#5a3a1a")
    R(176, 84, 1, 1, "#d9707a")
    R(171, 86, 3, 1, cat_light)
    for i in range(3):
        add(f'<g opacity="0"><animateTransform attributeName="transform" type="translate" '
            f'values="728 296;748 256" dur="3.9s" begin="{i * 1.3:.1f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="opacity" values="0;1;1;0" dur="3.9s" begin="{i * 1.3:.1f}s" repeatCount="indefinite"/>'
            f'{pixel_text("Z", 0, 0, 2, "#c9d1d9")}</g>')

    add(text(826, 430, f"github.com/{USER}", 9, "#8b93a7", font=MONO, anchor="end", extra=' opacity=".7"'))

    label = (f"Pixel-art room. A sign reads {SIGN}. The window shows {w['desc']} in {CITY}; "
             f"the monitor scrolls recent commits; the shelf has a book for each language; a cat sleeps on the floor.")
    body = (f'<defs><clipPath id="frame"><rect width="{W}" height="{H}" rx="14"/></clipPath></defs>\n'
            f'<g clip-path="url(#frame)" shape-rendering="crispEdges">\n' + "\n".join(out) + "\n</g>\n"
            f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="#30363d"/>')
    return svg(W, H, label, body)


# ---------------------------------------------------------------------------
# cards
# ---------------------------------------------------------------------------

def header(label: str, p: dict, x: float = 36, y: float = 28) -> str:
    return pixel_text(f"> {label}", x, y, 2, p["accent"])


def draw_about(d: dict, p: dict) -> str:
    W = 840
    lines: list[str] = []
    for para in ABOUT:
        lines += wrap(para.format(current=d["current"]), 590, 15, 0.53)
    parts = [header("ABOUT", p), text(36, 84, d["name"], 28, p["text"], weight="700")]
    y = 118
    for ln in lines:
        parts.append(text(36, y, ln, 15, p["text2"]))
        y += 22
    star_word = "star" if d["stars"] == 1 else "stars"
    meta = (f"{d['location']} · {d['followers']} followers · {d['public_repos']} repositories · "
            f"★ {d['stars']} {star_word}")
    parts.append(text(36, y + 12, meta, 12, p["muted"], font=MONO))
    H = max(y + 42, 200)
    if d["avatar"]:
        av = 112
        ax, ay = W - 36 - av, (H - av) // 2
        parts.append(f'<rect x="{ax - 4}" y="{ay - 4}" width="{av + 8}" height="{av + 8}" fill="{p["frame"]}"/>')
        parts.append(f'<g transform="translate({ax} {ay})">{d["avatar"]}</g>')
    label = f"About {d['name']}: " + " ".join(lines) + f" {meta}"
    return svg(W, H, label, card_rect(0, W, H, p) + "\n" + "\n".join(parts))


def draw_stats(d: dict, p: dict) -> str:
    W, H = 840, 100
    items = [("COMMITS", d["commits"]), ("PULL REQS", d["prs"]), ("STARS", d["stars"]),
             ("BEST STREAK", f"{d['best']}D")]
    parts = []
    for i, (lab, val) in enumerate(items):
        x = 36 + i * 196
        parts.append(pixel_text(str(val), x, 22, 4, p["text"]))
        parts.append(pixel_text(lab, x, 64, 2, p["muted"]))
    label = (f"{d['commits']} commits, {d['prs']} pull requests, {d['stars']} stars, "
             f"best streak {d['best']} days")
    return svg(W, H, label, card_rect(0, W, H, p) + "\n" + "\n".join(parts))


def draw_heading(title: str, p: dict) -> str:
    W, H = 840, 40
    tw = pixel_width(f"> {title}", 3)
    body = (pixel_text(f"> {title}", 4, 9, 3, p["accent"]) +
            f'<line x1="{fmt(tw + 22)}" y1="20" x2="836" y2="20" stroke="{p["border"]}" '
            f'stroke-width="2" stroke-dasharray="6 6"/>')
    return svg(W, H, title.title(), body)


def sprite(name: str, color: str, x0: float, y0: float, cell: float, p: dict) -> str:
    bits = int.from_bytes(hashlib.sha256(name.encode()).digest(), "big")
    light = mix(color, *p["tint"])
    rects = []
    for r in range(9):
        for c in range(5):
            n = r * 5 + c
            on = (bits >> n) & 1 or (c == 4 and r in (2, 3, 4)) or (r == 4 and c >= 2)
            if not on:
                continue
            fill = light if (bits >> (n + 64)) & 1 else color
            for col in {c, 8 - c}:
                rects.append(f'<rect x="{fmt(x0 + col * cell)}" y="{fmt(y0 + r * cell)}" '
                             f'width="{fmt(cell)}" height="{fmt(cell)}" fill="{fill}"/>')
    return f'<g shape-rendering="crispEdges">{"".join(rects)}</g>'


def draw_project(proj: dict, d: dict, p: dict, right: bool) -> str:
    W, H = 420, 156
    ox = 8 if right else 0
    repo = d["repos"].get(proj["repo"], {})
    lang = repo.get("language") or "Code"
    stars = repo.get("stargazers_count", 0)
    color = LANG_COLORS.get(lang, "#8b949e")
    sprite_color = mix(color, "#ffffff", 0.25) if p is PALETTES["dark"] else color
    parts = [card_rect(ox, 412, H, p)]
    parts.append(f'<rect x="{ox + 18}" y="18" width="64" height="64" rx="10" fill="{color}" '
                 f'fill-opacity="{p["icon_alpha"]}"/>')
    parts.append(sprite(proj["repo"], sprite_color, ox + 23, 23, 6, p))
    parts.append(text(ox + 98, 38, proj["repo"], 15, p["text"], font=MONO, weight="700"))
    for i, ln in enumerate(wrap(proj["blurb"], 296, 12.5, 0.53, max_lines=3)):
        parts.append(text(ox + 98, 62 + i * 18, ln, 12.5, p["muted"]))
    parts.append(pixel_text("★", ox + 18, 128, 2, p["accent"]))
    parts.append(text(ox + 34, 140, stars, 13, p["accent"], font=MONO, weight="700"))
    if proj.get("tag"):
        tw = len(proj["tag"]) * 6.7 + 20
        parts.append(f'<rect x="{ox + 98}" y="124" width="{fmt(tw)}" height="22" rx="11" fill="{p["chip"]}" '
                     f'stroke="{p["border"]}"/>')
        parts.append(text(ox + 108, 139, proj["tag"], 11, p["text2"], font=MONO))
    lw = len(lang) * 6.7
    parts.append(f'<circle cx="{fmt(ox + 394 - lw - 10)}" cy="135" r="5" fill="{color}"/>')
    parts.append(text(ox + 394, 139, lang, 11, p["muted"], font=MONO, anchor="end"))
    label = f"{proj['repo']} ({lang}, {stars} stars): {proj['blurb']}"
    return svg(W, H, label, "\n".join(parts))


def draw_stack(p: dict) -> str:
    W = 840
    parts = [header("STACK", p)]
    y = 64
    for row, chips in STACK:
        parts.append(text(36, y + 16, row.upper(), 11, p["muted"], font=MONO, extra=' letter-spacing="1"'))
        x = 176
        for chip in chips:
            cw = 26 + len(chip) * 7.2 + 10
            if x + cw > W - 36:
                x = 176
                y += 32
            color = LANG_COLORS.get(chip) if row == "languages" else STACK_COLORS.get(row, p["accent"])
            color = color or p["accent"]
            if p is PALETTES["dark"] and color == "#555555":
                color = "#9da5b0"
            parts.append(f'<rect x="{fmt(x)}" y="{y}" width="{fmt(cw)}" height="24" rx="6" fill="{p["chip"]}" '
                         f'stroke="{p["border"]}"/>')
            parts.append(f'<rect x="{fmt(x + 10)}" y="{y + 8}" width="8" height="8" rx="2" fill="{color}"/>')
            parts.append(text(x + 26, y + 16.5, chip, 12, p["text2"], font=MONO))
            x += cw + 8
        y += 36
    H = y + 14
    label = "Stack. " + ". ".join(f"{row}: {', '.join(chips)}" for row, chips in STACK)
    return svg(W, H, label, card_rect(0, W, H, p) + "\n" + "\n".join(parts))


def draw_now(d: dict, p: dict) -> str:
    W = 840
    parts = [header("NOW", p), text(36, 72, "$ cat now.txt", 13, p["muted"], font=MONO)]
    y = 100
    rows = []
    for key, val in NOW:
        val = val.format(current=d["current"], current_note=d["current_note"])
        rows.append(f"{key}: {val}")
        parts.append(text(36, y, key, 13, p["accent"], font=MONO, weight="700"))
        parts.append(text(150, y, val, 13, p["text2"], font=MONO))
        y += 26
    parts.append(text(36, y + 4, "$", 13, p["muted"], font=MONO))
    parts.append(f'<rect x="50" y="{y - 7}" width="8" height="14" fill="{p["accent"]}">'
                 f'<animate attributeName="opacity" values="1;0" calcMode="discrete" dur="1.1s" '
                 f'repeatCount="indefinite"/></rect>')
    H = y + 30
    return svg(W, H, "Now. " + ". ".join(rows), card_rect(0, W, H, p) + "\n" + "\n".join(parts))


def draw_activity(d: dict, p: dict) -> str:
    W, H = 840, 228
    weeks: list[list[dict]] = []
    for day in d["days"]:
        date = dt.date.fromisoformat(day["date"])
        if not weeks or date.isoweekday() % 7 == 0:
            weeks.append([])
        weeks[-1].append({**day, "dow": date.isoweekday() % 7, "d": date})
    weeks = weeks[-30:]
    parts = [header("ACTIVITY", p)]
    gx, gy, pitch, size = 36, 72, 16, 13
    last_month = None
    last_label_x = -99
    for wi, week in enumerate(weeks):
        x = gx + wi * pitch
        month = week[0]["d"].month
        if month != last_month:
            if x - last_label_x >= 3 * pitch and wi < len(weeks) - 1:
                parts.append(text(x, gy - 10, MONTHS[month - 1], 10, p["muted"], font=MONO))
                last_label_x = x
            last_month = month
        for day in week:
            y = gy + day["dow"] * pitch
            parts.append(f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="2.5" '
                         f'fill="{p["levels"][min(day["level"], 4)]}"/>')
    if weeks:
        today = weeks[-1][-1]
        x, y = gx + (len(weeks) - 1) * pitch, gy + today["dow"] * pitch
        parts.append(f'<rect x="{x - 2}" y="{y - 2}" width="{size + 4}" height="{size + 4}" rx="4" fill="none" '
                     f'stroke="{p["accent"]}" stroke-width="1.5"><animate attributeName="opacity" '
                     f'values="1;.2;1" dur="2s" repeatCount="indefinite"/></rect>')
    sx = 560
    stats = [("CURRENT STREAK", f"{d['streak']} {'day' if d['streak'] == 1 else 'days'}"),
             ("BEST STREAK", f"{d['best']} days"),
             ("THIS YEAR", f"{d['this_year']} contributions")]
    for i, (lab, val) in enumerate(stats):
        y = 76 + i * 50
        parts.append(text(sx, y, lab, 10.5, p["muted"], font=MONO, extra=' letter-spacing="1.5"'))
        parts.append(text(sx, y + 26, val, 22, p["text"], weight="700"))
    label = (f"Activity over the last {len(weeks)} weeks. Current streak {d['streak']} days, "
             f"best streak {d['best']} days, {d['this_year']} contributions this year.")
    return svg(W, H, label, card_rect(0, W, H, p) + "\n" + "\n".join(parts))


# ---------------------------------------------------------------------------
# README project block
# ---------------------------------------------------------------------------

START, END = "<!-- pixel-studio:projects:start -->", "<!-- pixel-studio:projects:end -->"


def picture(name: str, width: str, alt: str) -> str:
    return (f'<picture><source media="(prefers-color-scheme: light)" srcset="{RAW}/{name}-light.svg">'
            f'<img src="{RAW}/{name}-dark.svg" width="{width}" alt="{esc(alt)}"></picture>')


def update_readme() -> None:
    if not README.exists():
        return
    rows = []
    for i in range(0, len(PROJECTS), 2):
        cells = []
        for proj in PROJECTS[i:i + 2]:
            cells.append(f'<a href="https://github.com/{USER}/{proj["repo"]}">'
                         f'{picture("project-" + proj["repo"].lower(), "50%", proj["repo"] + ": " + proj["blurb"])}</a>')
        rows.append("<p>" + "".join(cells) + "</p>")
    block = START + "\n" + "\n".join(rows) + "\n" + END
    old = README.read_text(encoding="utf-8")
    if START not in old or END not in old:
        print("warning: README has no pixel-studio project markers; left it alone", file=sys.stderr)
        return
    new = re.sub(re.escape(START) + r".*?" + re.escape(END), lambda _: block, old, flags=re.S)
    if new != old:
        README.write_text(new, encoding="utf-8", newline="\n")


def main() -> None:
    d = collect()
    files = {"room.svg": draw_room(d)}
    for mode, p in PALETTES.items():
        files[f"about-{mode}.svg"] = draw_about(d, p)
        files[f"stats-{mode}.svg"] = draw_stats(d, p)
        files[f"heading-projects-{mode}.svg"] = draw_heading("PROJECTS", p)
        files[f"stack-{mode}.svg"] = draw_stack(p)
        files[f"now-{mode}.svg"] = draw_now(d, p)
        files[f"activity-{mode}.svg"] = draw_activity(d, p)
        for i, proj in enumerate(PROJECTS):
            files[f"project-{proj['repo'].lower()}-{mode}.svg"] = draw_project(proj, d, p, right=i % 2 == 1)
    ASSETS.mkdir(exist_ok=True)
    for old in ASSETS.glob("project-*.svg"):
        if old.name not in files:
            old.unlink()
    for name, content in files.items():
        (ASSETS / name).write_text(content, encoding="utf-8", newline="\n")
    update_readme()
    print(f"drew {len(files)} files: {d['weather']['desc']} in {CITY}, {len(d['commit_lines'])} commits on screen, "
          f"{len(d['languages'])} books, streak {d['streak']}/{d['best']}")


if __name__ == "__main__":
    main()
