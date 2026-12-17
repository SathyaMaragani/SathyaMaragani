#!/usr/bin/env python3
"""
GitHub Profile README Dynamic Updater
======================================
Fetches GitHub data via REST/GraphQL API, generates futuristic SVG assets,
and regenerates dynamic sections of the profile README.md.

Zero external dependencies — uses only Python standard library.

This script is intended to live in the GitHub *profile* repository, which
GitHub requires to be named exactly after the account:

    github.com/<username>/<username>        e.g. SathyaMaragani/SathyaMaragani

REPOSITORY INCLUSION / EXCLUSION RULES
--------------------------------------
Fetched     : every public repo *owned* by the user, via `type=owner`, walking
              ALL pagination pages (per_page=100) until a short page arrives.
              The fetched count is cross-checked against `user.public_repos`
              and the run aborts if repos are missing.
Not fetched : organization repos the user only contributes to (`type=member`),
              and private repos (invisible to the public API; visible with a
              token but deliberately skipped — a profile README is public).
Statistics  : "Total Repositories" is GitHub's own `public_repos` count, so it
              includes forks and archived repos. "Total Stars"/"Total Forks"
              sum only non-fork repos, so credit is not taken for upstream work.
Featured    : forks excluded (`include_forks_in_featured`), archived excluded
              (`include_archived_in_featured`), plus anything in
              `exclude_repositories`. The profile repo (named after the user)
              is ALWAYS excluded — it is this repo, not a project.
Tech stack  : non-fork, non-excluded repos only.

FAILURE POLICY
--------------
Fetch -> validate -> generate -> validate output -> only then write.
Any failure at any stage aborts with a non-zero exit and leaves README.md and
assets/ untouched. The README is never replaced by partial or empty content.
"""

import json
import os
import sys
import re
import math
import random
import time
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter, defaultdict

# Fix encoding for Windows terminals
if hasattr(sys.stdout, "reconfigure"):
    try:
        if sys.stdout.encoding != "utf-8":
            sys.stdout.reconfigure(encoding="utf-8")
        if sys.stderr.encoding != "utf-8":
            sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# ============================================================
# PATHS & CONSTANTS
# ============================================================

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
CONFIG_FILE = ROOT_DIR / "profile.config.json"
README_FILE = ROOT_DIR / "README.md"
ASSETS_DIR = ROOT_DIR / "assets"

# Repo-card text budgets, in SVG user units (px), not characters — character
# counts overflow on wide glyphs (CAPS, CJK, emoji). See fit_text().
REPO_NAME_PX = 280   # name sits left of the visibility pill
REPO_DESC_PX = 344   # 18px left margin -> 362px usable, leave a hair
TOPIC_MAX_PX = 90

# ============================================================
# COLOR PALETTE — Futuristic dark theme
# ============================================================

P = {
    # Ground — the unlit glass of a monochrome tube
    "void":           "#010A06",
    "panel":          "#04140C",
    "surface":        "#030E08",
    "pill":           "#061A10",
    "track":          "#082115",
    "edge":           "#10402A",
    "edge_glow":      "#00FF9C",
    "band":           "#010805",
    "pill_hero":      "#05170E",
    "pill_edge":      "#00FF9C",
    # One phosphor, burning at different intensities
    "phos":           "#00FF9C",
    "phos_soft":      "#35D68A",
    "phos_pale":      "#BFFFE0",
    "phos_deep":      "#0A8F55",
    "phos_cool":      "#00E5C0",
    # Chroma error on a monochrome tube is a misregistered beam, not a
    # second hue: the ghosts are a warmer and a cooler green.
    "ghost":          "#B6FF4A",
    "ghost_warm":     "#D4FF8A",
    # Hologram scene
    "grid":           "#0E6B45",
    "grid_hot":       "#00FF9C",
    "sun_hi":         "#8CFF6A",
    "sun_lo":         "#046B3C",
    "horizon":        "#00FF9C",
    "star":           "#CFFFE6",
    "scan":           "#04140C",
    # Type — phosphor decay, brightest at the front
    "phos_white":     "#E4FFF1",
    "text_bright":    "#D8FFE9",
    "text_primary":   "#8FD9B0",
    "text_secondary": "#69AE88",
    "text_muted":     "#4C8467",
    "text_dim":       "#355F4A",
    # Contribution heat — beam intensity, dark glass up to full burn
    "contrib_0":      "#0A1F14",
    "contrib_1":      "#0E5A34",
    "contrib_2":      "#12A862",
    "contrib_3":      "#00FF9C",
    "contrib_4":      "#DFFF7A",
}



# Technology detection: maps language/topic names to display info
TECH_DB = {
    # Languages (from GitHub's language detection)
    "JavaScript":  {"cat": "Languages",   "color": "#F7DF1E", "icon": "JS"},
    "TypeScript":  {"cat": "Languages",   "color": "#3178C6", "icon": "TS"},
    "Python":      {"cat": "Languages",   "color": "#3776AB", "icon": "PY"},
    "HTML":        {"cat": "Languages",   "color": "#E34F26", "icon": "HT"},
    "CSS":         {"cat": "Languages",   "color": "#1572B6", "icon": "CS"},
    "Java":        {"cat": "Languages",   "color": "#ED8B00", "icon": "JV"},
    "C++":         {"cat": "Languages",   "color": "#00599C", "icon": "C+"},
    "C#":          {"cat": "Languages",   "color": "#239120", "icon": "C#"},
    "C":           {"cat": "Languages",   "color": "#A8B9CC", "icon": "C"},
    "Go":          {"cat": "Languages",   "color": "#00ADD8", "icon": "GO"},
    "Rust":        {"cat": "Languages",   "color": "#DEA584", "icon": "RS"},
    "Ruby":        {"cat": "Languages",   "color": "#CC342D", "icon": "RB"},
    "PHP":         {"cat": "Languages",   "color": "#777BB4", "icon": "PH"},
    "Swift":       {"cat": "Languages",   "color": "#FA7343", "icon": "SW"},
    "Kotlin":      {"cat": "Languages",   "color": "#7F52FF", "icon": "KT"},
    "Dart":        {"cat": "Languages",   "color": "#0175C2", "icon": "DT"},
    "Shell":       {"cat": "Languages",   "color": "#89E051", "icon": "SH"},
    "Lua":         {"cat": "Languages",   "color": "#2C2D72", "icon": "LU"},
    "Scala":       {"cat": "Languages",   "color": "#DC322F", "icon": "SC"},
    "Vue":         {"cat": "Frameworks",  "color": "#4FC08D", "icon": "VU"},
    "Svelte":      {"cat": "Frameworks",  "color": "#FF3E00", "icon": "SV"},
    "SCSS":        {"cat": "Languages",   "color": "#CF649A", "icon": "SS"},
    "Sass":        {"cat": "Languages",   "color": "#CF649A", "icon": "SA"},
    "EJS":         {"cat": "Languages",   "color": "#A91E50", "icon": "EJ"},
    "Jupyter Notebook": {"cat": "Languages", "color": "#F37626", "icon": "JN"},
    "PowerShell":  {"cat": "Languages",   "color": "#5391FE", "icon": "PS"},
    "Batchfile":   {"cat": "Languages",   "color": "#C1F12E", "icon": "BT"},
    # Frameworks/tools (from repo topics)
    "react":       {"cat": "Frameworks",  "color": "#61DAFB", "icon": "RE", "name": "React"},
    "nextjs":      {"cat": "Frameworks",  "color": "#EEEEEE", "icon": "NX", "name": "Next.js"},
    "next":        {"cat": "Frameworks",  "color": "#EEEEEE", "icon": "NX", "name": "Next.js"},
    "nodejs":      {"cat": "Frameworks",  "color": "#339933", "icon": "ND", "name": "Node.js"},
    "node":        {"cat": "Frameworks",  "color": "#339933", "icon": "ND", "name": "Node.js"},
    "express":     {"cat": "Frameworks",  "color": "#CCCCCC", "icon": "EX", "name": "Express"},
    "django":      {"cat": "Frameworks",  "color": "#092E20", "icon": "DJ", "name": "Django"},
    "flask":       {"cat": "Frameworks",  "color": "#CCCCCC", "icon": "FL", "name": "Flask"},
    "fastapi":     {"cat": "Frameworks",  "color": "#009688", "icon": "FA", "name": "FastAPI"},
    "angular":     {"cat": "Frameworks",  "color": "#DD0031", "icon": "NG", "name": "Angular"},
    "tailwindcss": {"cat": "Frameworks",  "color": "#06B6D4", "icon": "TW", "name": "Tailwind"},
    "tailwind":    {"cat": "Frameworks",  "color": "#06B6D4", "icon": "TW", "name": "Tailwind"},
    "bootstrap":   {"cat": "Frameworks",  "color": "#7952B3", "icon": "BS", "name": "Bootstrap"},
    "flutter":     {"cat": "Frameworks",  "color": "#02569B", "icon": "FL", "name": "Flutter"},
    "vite":        {"cat": "Frameworks",  "color": "#646CFF", "icon": "VI", "name": "Vite"},
    "electron":    {"cat": "Frameworks",  "color": "#47848F", "icon": "EL", "name": "Electron"},
    "three":       {"cat": "Frameworks",  "color": "#049EF4", "icon": "3D", "name": "Three.js"},
    "threejs":     {"cat": "Frameworks",  "color": "#049EF4", "icon": "3D", "name": "Three.js"},
    # Databases
    "postgresql":  {"cat": "Databases",   "color": "#4169E1", "icon": "PG", "name": "PostgreSQL"},
    "postgres":    {"cat": "Databases",   "color": "#4169E1", "icon": "PG", "name": "PostgreSQL"},
    "mongodb":     {"cat": "Databases",   "color": "#47A248", "icon": "MG", "name": "MongoDB"},
    "mysql":       {"cat": "Databases",   "color": "#4479A1", "icon": "MY", "name": "MySQL"},
    "redis":       {"cat": "Databases",   "color": "#DC382D", "icon": "RD", "name": "Redis"},
    "sqlite":      {"cat": "Databases",   "color": "#003B57", "icon": "SQ", "name": "SQLite"},
    "firebase":    {"cat": "Databases",   "color": "#FFCA28", "icon": "FB", "name": "Firebase"},
    "supabase":    {"cat": "Databases",   "color": "#3ECF8E", "icon": "SB", "name": "Supabase"},
    "prisma":      {"cat": "Databases",   "color": "#2D3748", "icon": "PR", "name": "Prisma"},
    # Tools
    "docker":      {"cat": "Tools",       "color": "#2496ED", "icon": "DK", "name": "Docker"},
    "kubernetes":  {"cat": "Tools",       "color": "#326CE5", "icon": "K8", "name": "Kubernetes"},
    "git":         {"cat": "Tools",       "color": "#F05032", "icon": "GT", "name": "Git"},
    "github-actions": {"cat": "Tools",    "color": "#2088FF", "icon": "GA", "name": "GitHub Actions"},
    "aws":         {"cat": "Tools",       "color": "#FF9900", "icon": "AW", "name": "AWS"},
    "vercel":      {"cat": "Tools",       "color": "#CCCCCC", "icon": "VC", "name": "Vercel"},
    "netlify":     {"cat": "Tools",       "color": "#00C7B7", "icon": "NT", "name": "Netlify"},
    "linux":       {"cat": "Tools",       "color": "#FCC624", "icon": "LX", "name": "Linux"},
    "automation":  {"cat": "Tools",       "color": "#9333EA", "icon": "AU", "name": "Automation"},
}

# ============================================================
# HELPERS
# ============================================================

def log(msg):
    print(f"  > {msg}")

def log_section(title):
    print(f"\n{'='*50}")
    print(f"  {title}")
    print(f"{'='*50}")

def fmt_num(n):
    """Format number: 1234 -> '1.2k', 12345 -> '12.3k'."""
    if n is None:
        return "0"
    if n >= 1000:
        return f"{n/1000:.1f}k"
    return str(n)

def truncate(text, max_len, suffix="..."):
    """Truncate text to max_len characters, adding suffix if truncated."""
    if not text:
        return ""
    text = str(text)
    if len(text) <= max_len:
        return text
    if max_len <= len(suffix):
        return text[:max_len]
    return text[:max_len - len(suffix)] + suffix

# Per-character advance width as a fraction of font-size, for the
# system-ui / Helvetica stack used throughout. Rough but conservative.
_NARROW = set("ijltfrI.,:;'`|!()[]{}/\\ ")
_WIDE = set("mwMW@%")

def char_width(ch, bold=False, mono=False):
    """Approximate advance width of one character, in em units."""
    cp = ord(ch)
    if mono:
        # One advance for every glyph, full-width ranges excepted.
        return 1.0 if (cp > 0x2E80 or 0x2190 <= cp <= 0x2BFF) else 0.60
    # Emoji, CJK, and other full-width glyphs occupy roughly a full em (or more).
    if cp > 0x2E80 or 0x2190 <= cp <= 0x2BFF:
        return 1.15
    if ch in _NARROW:
        w = 0.30
    elif ch in _WIDE:
        w = 0.90
    elif ch.isupper() or ch.isdigit():
        w = 0.62
    else:
        w = 0.53
    return w * (1.06 if bold else 1.0)

def text_width(text, font_size, bold=False, mono=False):
    """Approximate rendered pixel width of `text` at `font_size`."""
    return sum(char_width(c, bold, mono) for c in str(text)) * font_size

def fit_text(text, max_px, font_size, bold=False, suffix="…", mono=False):
    """
    Trim `text` so it renders within `max_px` at `font_size`, appending an
    ellipsis when trimmed. Width-based, so CAPS/CJK/emoji cannot overflow the
    card the way a fixed character count does.
    """
    if not text:
        return ""
    text = str(text)
    if text_width(text, font_size, bold, mono) <= max_px:
        return text
    budget = max_px - text_width(suffix, font_size, bold, mono)
    if budget <= 0:
        return ""
    out, used = [], 0.0
    for ch in text:
        w = char_width(ch, bold, mono) * font_size
        if used + w > budget:
            break
        out.append(ch)
        used += w
    return "".join(out).rstrip() + suffix

def load_config():
    """Load profile configuration."""
    if not CONFIG_FILE.exists():
        log("Warning: No profile.config.json found, using defaults")
        return {}
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def safe_text(text):
    """Escape text for SVG XML. Handles None, special chars, and emoji."""
    if text is None:
        return ""
    return (str(text)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&apos;"))

# ============================================================
# GITHUB API
# ============================================================

class APIError(Exception):
    """Raised when GitHub API returns an unrecoverable error."""
    pass

def _rate_limit_note(headers):
    """Human-readable rate-limit hint from response headers, or ''."""
    try:
        remaining = headers.get("X-RateLimit-Remaining")
        reset = headers.get("X-RateLimit-Reset")
        if remaining is None:
            return ""
        note = f" (rate limit remaining: {remaining}"
        if reset:
            when = datetime.fromtimestamp(int(reset), timezone.utc)
            note += f", resets {when.strftime('%H:%M:%SZ')}"
        return note + ")"
    except (ValueError, TypeError, AttributeError):
        return ""

def github_request(url, token=None, attempts=3):
    """
    Make a GitHub API request. Returns parsed JSON, or None on failure.

    Retries transient failures (network errors, 5xx, secondary rate limits)
    with backoff. Does NOT retry 404 — a deleted/renamed/private repo is a
    real answer, not a blip.
    """
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "GitHubProfileUpdater/1.0",
    }
    if token:
        headers["Authorization"] = f"token {token}"

    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            note = _rate_limit_note(e.headers)
            if e.code == 404:
                log(f"Not found (404): {url}")
                return None
            if e.code in (401,):
                log(f"Auth rejected (401) — check the token: {url}")
                return None
            if e.code == 403 and "remaining: 0" in note:
                log(f"Rate limited{note} — cannot continue: {url}")
                return None  # waiting out a primary rate limit is not viable
            log(f"HTTP {e.code}{note} on attempt {attempt}/{attempts}: {url}")
        except json.JSONDecodeError as e:
            log(f"Malformed JSON from {url}: {e}")
            return None  # a bad body will not fix itself
        except (urllib.error.URLError, OSError) as e:
            log(f"Request failed on attempt {attempt}/{attempts}: {url} -- {e}")

        if attempt < attempts:
            time.sleep(2 ** attempt)  # 2s, 4s

    return None

def github_graphql(query, variables, token):
    """Make a GitHub GraphQL request with parameterized variables."""
    if not token:
        return None
    headers = {
        "Authorization": f"bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": "GitHubProfileUpdater/1.0",
    }
    payload = {"query": query}
    if variables:
        payload["variables"] = variables
    data = json.dumps(payload).encode("utf-8")
    try:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=data, headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            if "errors" in result:
                log(f"Warning: GraphQL errors: {result['errors']}")
                return None
            return result.get("data")
    except Exception as e:
        log(f"Warning: GraphQL request failed: {e}")
        return None

def fetch_user(username, token=None):
    """Fetch and validate user profile data. Returns dict or None."""
    log(f"Fetching user profile: {username}")
    data = github_request(f"https://api.github.com/users/{username}", token)
    if not isinstance(data, dict) or not data.get("login"):
        log("User response missing or malformed (no 'login' field)")
        return None
    return data

PER_PAGE = 100

def fetch_all_repos(username, token=None, max_pages=100):
    """
    Fetch ALL public repos owned by `username`, walking every pagination page.

    Returns (repos, complete). `complete` is False if ANY page failed —
    a truncated list would silently understate stars/repo counts, so the
    caller must abort rather than publish it.

    `type=owner` returns the user's own repos (forks included, which the
    ranking layer filters). Org repos the user is only a member of are
    intentionally out of scope for a personal profile.
    """
    log(f"Fetching repositories for: {username}")
    repos = []
    for page in range(1, max_pages + 1):
        url = (f"https://api.github.com/users/{username}/repos"
               f"?per_page={PER_PAGE}&page={page}&type=owner&sort=full_name")
        batch = github_request(url, token)

        if batch is None:
            log(f"Pagination failed on page {page} after retries — data is incomplete")
            return repos, False
        if not isinstance(batch, list):
            log(f"Page {page} was not a list (got {type(batch).__name__}) — malformed response")
            return repos, False

        repos.extend(r for r in batch if isinstance(r, dict) and r.get("name"))
        log(f"  Page {page}: {len(batch)} repos (running total: {len(repos)})")

        if len(batch) < PER_PAGE:
            log(f"Total repositories fetched: {len(repos)} ({page} page(s))")
            return repos, True

    log(f"Hit the {max_pages}-page safety cap — raise max_repo_pages in config")
    return repos, False

def fetch_repo_languages(repos, token):
    """
    Fetch the full language breakdown per repo (not just the primary language).

    One extra request per repo, so it only runs with a token — 60 anonymous
    requests/hour would not survive it. Returns {repo_name: {lang: bytes}}.
    Failures degrade to the primary language rather than aborting the run.
    """
    if not token:
        log("Skipping per-repo language breakdown (no token; using primary language only)")
        return {}
    out = {}
    for repo in repos:
        url = repo.get("languages_url")
        if not url:
            continue
        data = github_request(url, token, attempts=2)
        if isinstance(data, dict):
            out[repo["name"]] = data
    log(f"Language breakdown fetched for {len(out)}/{len(repos)} repos")
    return out

def fetch_contributions(username, token):
    """Fetch contribution calendar data via GraphQL.
    Requires authentication token (GITHUB_TOKEN works in Actions).
    Permission needed: default GITHUB_TOKEN scope (no extra scopes required).
    """
    if not token:
        log("Skipping contributions (no auth token)")
        return None
    log("Fetching contribution data via GraphQL")
    query = """
    query($username: String!) {
      user(login: $username) {
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                contributionCount
                date
                weekday
              }
            }
          }
        }
      }
    }
    """
    data = github_graphql(query, {"username": username}, token)
    if data and "user" in data and data["user"]:
        return data["user"]["contributionsCollection"]
    return None

# ============================================================
# REPOSITORY RANKING
# ============================================================

def repo_age_days(repo, now=None):
    """Days since the repo was last pushed to. Large number if unknown."""
    now = now or datetime.now(timezone.utc)
    stamp = repo.get("pushed_at") or repo.get("updated_at") or ""
    try:
        dt = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, (now - dt).days)
    except (ValueError, AttributeError, TypeError):
        return 10_000  # unknown/malformed date sorts as ancient, never crashes

def excluded_repo_names(config, username):
    """Names never eligible for featuring: config list + the profile repo."""
    names = set(config.get("exclude_repositories", []) or [])
    if username:
        # GitHub requires the profile README repo to be named after the account.
        # It is this repository — never feature it as a project.
        names.add(username)
    return {n.lower() for n in names if n}

def is_featurable(repo, config, excluded):
    """Whether a repo may appear in Featured Repositories."""
    if repo.get("name", "").lower() in excluded:
        return False
    if repo.get("fork") and not config.get("include_forks_in_featured", False):
        return False
    if repo.get("archived") and not config.get("include_archived_in_featured", False):
        return False
    if repo.get("private"):
        return False  # a public profile must not advertise private work
    return True

def rank_repos(repos, config, username="", now=None):
    """
    Rank repositories by a weighted, recency-aware score.

        days      = days since last push
        freshness = 0.5 ** (days / half_life_days)    # slow decay of old credit
        activity  = max(0, 1 - days / recency_days)   # fast "worked on lately"

        score = (stars*stars + forks*forks)                  # popularity
                  * (stars_floor + (1-stars_floor)*freshness)  ... decayed
              + recency  * activity
              + size     * min(size_kb/5000, 1)
              + description * (1 if described else 0)
              + topics   * min(len(topics)/3, 1)
              + 10000 if listed in featured_repositories

    Two separate time terms on purpose. `freshness` (half-life 180d) stops a
    repo that earned stars years ago from permanently squatting on the profile
    — it keeps only `stars_floor` of that credit once ancient. `activity`
    (linear over 90d) is what actually reorders a set of repos that all have
    similar star counts, and it is weighted high enough to beat every static
    bonus combined, so pushing to a repo visibly promotes it.

    Every weight is configurable under `ranking_weights`. Set stars_floor to
    1.0 and recency to 0 for pure popularity ordering.

    Exclusions: see is_featurable() — forks, archived, private, the profile
    repo itself, and anything in `exclude_repositories`.
    """
    w = config.get("ranking_weights", {}) or {}
    w_stars = w.get("stars", 5)
    w_forks = w.get("forks", 3)
    w_recency = w.get("recency", 25)
    w_size = w.get("size", 3)
    w_desc = w.get("description", 3)
    w_topics = w.get("topics", 4)
    recency_days = max(w.get("recency_days", 90), 1)
    half_life = max(w.get("half_life_days", 180), 1)
    stars_floor = min(max(w.get("stars_floor", 0.4), 0.0), 1.0)

    featured_names = {n.lower() for n in (config.get("featured_repositories") or [])}
    excluded = excluded_repo_names(config, username)
    max_repos = max(int(config.get("max_featured_repos", 6) or 0), 0)
    now = now or datetime.now(timezone.utc)

    scored = []
    for repo in repos:
        if not is_featurable(repo, config, excluded):
            continue

        days = repo_age_days(repo, now)
        freshness = 0.5 ** (days / half_life)
        activity = max(0.0, 1 - days / recency_days)

        popularity = (repo.get("stargazers_count", 0) or 0) * w_stars \
                   + (repo.get("forks_count", 0) or 0) * w_forks

        score = (popularity * (stars_floor + (1 - stars_floor) * freshness)
                 + w_recency * activity
                 + w_size * min((repo.get("size", 0) or 0) / 5000, 1)
                 + w_desc * (1 if repo.get("description") else 0)
                 + w_topics * min(len(repo.get("topics") or []) / 3, 1))

        if repo.get("name", "").lower() in featured_names:
            score += 10000

        # Tie-break on recency then name so equal scores stay stable run to run
        scored.append((score, -days, repo.get("name", ""), repo))

    scored.sort(key=lambda t: (-t[0], -t[1], t[2]))
    return [t[3] for t in scored[:max_repos]]

# ============================================================
# TECH STACK DETECTION
# ============================================================

def detect_tech_stack(repos, config, languages_by_repo=None):
    """
    Detect technologies from real repository data only.

    Evidence accepted, in order of strength:
      1. GitHub Linguist language breakdown (`/repos/:o/:r/languages`) — every
         language in the repo, not only the primary one. Languages under
         `language_min_share` of the repo's bytes are dropped so a stray
         config file does not become a claimed skill.
      2. The repo's primary `language` field (fallback when 1 is unavailable).
      3. Repo topics the owner set, matched against TECH_DB.
      4. `tech_stack_overrides` in profile.config.json (explicit human claim).

    Deliberately NOT inferred: frameworks guessed from a manifest's mere
    existence. "Has package.json" is not evidence of React. A framework only
    appears if the owner topic-tagged it or listed it in overrides.

    Forks are excluded — upstream code is not the owner's stack.
    """
    languages_by_repo = languages_by_repo or {}
    min_share = config.get("language_min_share", 0.05)
    tech_counts = Counter()
    counted_repos = 0

    for repo in repos:
        if repo.get("fork"):
            continue
        counted_repos += 1

        breakdown = languages_by_repo.get(repo.get("name"))
        if breakdown:
            total = sum(breakdown.values()) or 1
            for lang, byte_count in breakdown.items():
                if lang in TECH_DB and byte_count / total >= min_share:
                    tech_counts[lang] += 1
        else:
            lang = repo.get("language")
            if lang and lang in TECH_DB:
                tech_counts[lang] += 1

        for topic in (repo.get("topics") or []):
            topic_lower = str(topic).lower()
            if topic_lower in TECH_DB:
                tech_counts[topic_lower] += 1

    # Git: true by construction if the account has any repo at all.
    if counted_repos:
        tech_counts["git"] = max(tech_counts.get("git", 0), 1)

    # Manual overrides from config (explicitly claimed by the profile owner)
    for tech in (config.get("tech_stack_overrides") or []):
        if tech in TECH_DB and tech not in tech_counts:
            tech_counts[tech] = 1
        elif tech not in TECH_DB:
            log(f"Warning: tech_stack_overrides entry '{tech}' is not in TECH_DB — ignored")

    # Build categorized output, deduplicating by display name
    categories = defaultdict(list)
    seen_names = set()

    for tech_key, count in tech_counts.most_common():
        info = TECH_DB.get(tech_key, {})
        if not info:
            continue
        display_name = info.get("name", tech_key)
        if display_name in seen_names:
            continue
        seen_names.add(display_name)
        categories[info["cat"]].append({
            "name": display_name,
            "color": info["color"],
            "icon": info["icon"],
            "count": count,
        })

    return dict(categories)

# ============================================================
# SHARED SVG PIECES
# ============================================================

SANS = "-apple-system,BlinkMacSystemFont,Segoe UI,Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Consolas,Monaco,monospace"
HAND = "Segoe Script,Bradley Hand,Brush Script MT,Snell Roundhand,cursive"

# One stylesheet, inlined into every asset.
#
# NOTE ON prefers-reduced-motion: this profile deliberately does NOT honour
# it. That is the owner's explicit decision — the profile should animate for
# every visitor, the way most animated GitHub READMEs do. Browsers never
# disable CSS animation on their own; the media query an author writes is the
# only thing that would, so there simply isn't one here. Restoring the
# behaviour is one line:
#
#     @media (prefers-reduced-motion:reduce){*{animation:none!important}}
#
# Every animated element is still authored so its *static* state is the
# finished state, so a renderer with no CSS-in-SVG support shows the
# completed image rather than a blank box — the failure mode of the more
# common SMIL pattern, which parks content at opacity="0" and depends on the
# animation to reveal it.
ANIM_CSS = """<style>
    .fade{animation:fade .9s ease-out both}
    .rise{animation:rise .8s cubic-bezier(.2,.75,.3,1) both}
    .grow{animation:grow 1.3s cubic-bezier(.2,.8,.3,1) both;transform-box:fill-box;transform-origin:left center}
    .draw{animation:draw 1.4s cubic-bezier(.25,.8,.3,1) both}
    .letter{animation:letter .75s ease-out both}
    .tick{animation:tick .34s linear both}
    .breathe{animation:breathe 6s ease-in-out infinite}
    .sheen{animation:sheen 6s ease-in-out infinite}
    .glow{animation:glow 4.5s ease-in-out infinite}
    .twinkle{animation:twinkle 4s ease-in-out infinite}
    .blink{animation:blink 5s ease-in-out infinite}
    .shoot{animation:shoot 12s ease-in infinite;opacity:0}
    .flick{animation:flick 7s steps(1,end) infinite}
    .slice{animation:slice 5.5s steps(1,end) infinite}
    .chroma{animation:chroma 3.5s ease-in-out infinite}
    .hum{animation:hum 4s ease-in-out infinite}
    .jitter{animation:jitter 6s steps(1,end) infinite}
    .scanfall{animation:scanfall 7s linear infinite}
    .sweep{animation:sweep 9s linear infinite}
    @keyframes fade{from{opacity:0}}
    @keyframes rise{from{opacity:0;transform:translateY(14px)}}
    @keyframes grow{from{transform:scaleX(0)}}
    @keyframes draw{from{stroke-dashoffset:var(--len,2000)}}
    @keyframes letter{from{fill-opacity:0}}
    @keyframes tick{0%{opacity:0}12%{opacity:1}86%{opacity:1}100%{opacity:0}}
    @keyframes breathe{0%,100%{opacity:.5}50%{opacity:1}}
    @keyframes sheen{0%{transform:translateX(0)}70%,100%{transform:translateX(420px)}}
    @keyframes glow{0%,100%{opacity:.3}50%{opacity:.8}}
    @keyframes twinkle{0%,100%{opacity:1}50%{opacity:.18}}
    @keyframes blink{0%,100%{opacity:1}42%{opacity:.12}}
    @keyframes shoot{0%{opacity:0;transform:translate(0,0)}3%{opacity:1}13%{opacity:0;transform:translate(330px,175px)}100%{opacity:0;transform:translate(330px,175px)}}
    @keyframes flick{0%,95%,100%{opacity:1}96%{opacity:.5}97.5%{opacity:.88}}
    @keyframes slice{0%,90%,100%{transform:translateX(0)}91.5%{transform:translateX(-7px)}94%{transform:translateX(5px)}96%{transform:translateX(0)}}
    @keyframes chroma{0%,100%{transform:translateX(0)}50%{transform:translateX(1.6px)}}
    @keyframes hum{0%,100%{opacity:.82}50%{opacity:1}}
    @keyframes jitter{0%,86%,100%{transform:translate(0,0)}88%{transform:translate(1px,-1px)}91%{transform:translate(-1px,1px)}94%{transform:translate(0,0)}}
    @keyframes scanfall{from{transform:translateY(-120px)}to{transform:translateY(340px)}}
    @keyframes sweep{0%,72%{opacity:0;transform:translateY(0)}74%{opacity:.55}80%{opacity:0;transform:translateY(300px)}100%{opacity:0;transform:translateY(300px)}}
  </style>"""

def _d(seconds):
    """Inline animation-delay attribute fragment."""
    return f' style="animation-delay:{seconds:.2f}s"'

def _drawn(length, delay=0.2):
    """
    Attributes that make a stroke draw itself on load.

    The static state is the *finished* one — dasharray covers the whole path
    at offset 0 — and the keyframe pulls the offset back to the path length,
    carried in a custom property because a shared keyframe cannot know how
    long any given path is. If custom properties are unavailable the rule is
    simply dropped and the stroke renders complete, which is the right
    fallback either way.
    """
    return (f' stroke-dasharray="{length:.0f}" stroke-dashoffset="0" class="draw"'
            f' style="--len:{length:.0f};animation-delay:{delay:.2f}s"')

# Two rects, tiled — not one line element per scan row.
SCAN_DEFS = """<defs>
    <filter id="phosGun" x="-5%" y="-5%" width="110%" height="110%">
      <feColorMatrix type="saturate" values="0"/>
      <feColorMatrix type="matrix" values="0 0 0 0 0.02
                                           0.9 0.9 0.9 0 0.18
                                           0.35 0.35 0.35 0 0.08
                                           0 0 0 1 0"/>
    </filter>
    <pattern id="scanP" width="3" height="3" patternUnits="userSpaceOnUse">
      <rect width="3" height="1.1" fill="#8CFFC4" opacity="0.07"/>
    </pattern>
  </defs>"""

def _panel_seed(name):
    """Delays derived from the asset's name, so panels fall out of sync with
    each other but stay byte-identical between runs — an unseeded offset
    would make the bot commit fresh churn every night."""
    return random.Random(f"holo:{name}")

def _chamfer(x, y, w, h, n=11):
    """
    Notched-corner panel outline — the top-left and bottom-right corners cut
    away, which reads as apparatus rather than as a rounded UI card.
    """
    return (f"M{x + n} {y} H{x + w} V{y + h - n} L{x + w - n} {y + h} "
            f"H{x} V{y + n} Z")

def _chamfer_len(w, h, n=11):
    """Outline length of _chamfer: two corners lose 2n of straight edge each
    and gain a diagonal. The self-drawing stroke needs the real figure — a
    dasharray shorter than its path repeats and shows a second segment."""
    return 2 * (w + h) - 4 * n + 2 * n * 1.41421

def _holo_frame(x, y, w, h, fill, stroke, sw=0.9, delay=None, n=11):
    """One chamfered panel, optionally drawing its own outline on load."""
    drawn = "" if delay is None else _drawn(_chamfer_len(w, h, n), delay)
    d = _chamfer(x, y, w, h, n)
    return (f'<path d="{d}" fill="{fill}"/>'
            f'<path d="{d}" fill="url(#scanP)"/>'
            f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{sw}"{drawn}/>')

def _rule(x1, y, x2, color, delay=0.2, width=1, loop=True, period=7.0):
    """
    A hairline that draws itself left to right, then breathes.

    The loop lives on a wrapper rather than the line itself: the `animation`
    shorthand is one property, so two classes on one element would mean the
    later rule silently wins and the draw never runs.
    """
    line = (f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{color}" '
            f'stroke-width="{width}"{_drawn(abs(x2 - x1), delay)}/>')
    if not loop:
        return line
    return (f'<g class="breathe" style="animation-duration:{period}s;'
            f'animation-delay:{delay + 1.2:.2f}s">{line}</g>')

def _letters(text, base=0.18, step=0.045):
    """
    Per-letter reveal, as tspans inside one <text>.

    Staggering `fill-opacity` rather than a transform means the browser still
    lays the line out normally — no per-glyph x positions to guess, so
    proportional fonts and long names cannot end up mis-spaced.
    """
    out = ""
    for i, ch in enumerate(str(text)):
        glyph = "&#160;" if ch == " " else safe_text(ch)
        out += (f'<tspan class="letter" style="animation-delay:'
                f'{base + i * step:.2f}s">{glyph}</tspan>')
    return out

def _count_up(value, x, y, size, fill, anchor="start", weight="700",
              delay=0.25, family=None):
    """
    A number that counts up once on load, then holds.

    Steps are stacked at the same spot and cross-dissolved; each intermediate
    carries opacity="0" as an attribute, so with animation switched off only
    the final value is visible. Anything under ten just appears — a
    three-frame count to 2 is fidgeting, not polish.
    """
    family = family or MONO
    attrs = (f'x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
             f'font-weight="{weight}" fill="{fill}" font-family="{family}"')
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = 0
    final = fmt_num(n)
    if n < 10:
        return f'<text {attrs} class="fade"{_d(delay)}>{safe_text(final)}</text>'

    steps = []
    for frac in (0.0, 0.28, 0.58, 0.82, 0.94):
        label = fmt_num(int(round(n * frac)))
        if label not in steps and label != final:
            steps.append(label)
    out = "".join(
        f'<text {attrs} opacity="0" class="tick" '
        f'style="animation-delay:{delay + i * 0.11:.2f}s">{safe_text(label)}</text>'
        for i, label in enumerate(steps))
    return out + (f'<text {attrs} class="fade" '
                  f'style="animation-delay:{delay + len(steps) * 0.11:.2f}s">'
                  f'{safe_text(final)}</text>')

# ============================================================
# ICONS — vendored from real icon sets, never drawn by hand and never
# emoji. `scripts/fetch-icons.py` writes assets/icons/*.json from Simple
# Icons (CC0), Devicon (MIT) and Octicons (MIT); see assets/icons/NOTICE.md.
#
# A README image renders with the *viewer's* fonts, so an emoji codepoint is
# a coin toss between colour, monochrome and tofu — and a hand-drawn
# approximation of a brand mark is worse than no mark at all. Anything the
# icon sets do not carry falls back to a clean text label.
# ============================================================

ICON_DIR = ROOT_DIR / "assets" / "icons"

def _load_icons(filename):
    path = ICON_DIR / filename
    if not path.exists():
        log(f"Warning: {path.name} missing — run scripts/fetch-icons.py; "
            f"labels will stand in for icons")
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        log(f"Warning: {path.name} unreadable ({e}); labels will stand in for icons")
        return {}

TECH_ICONS = _load_icons("tech-icons.json")
UI_ICONS = _load_icons("ui-icons.json")

def _place(icon, size, color=None, opacity=None):
    """Render a vendored icon scaled into a `size`x`size` box at the origin.

    Monochrome sets (Simple Icons, Octicons) are painted in `color`;
    multi-colour Devicon originals keep their own fills.
    """
    if not icon:
        return ""
    try:
        _, _, vw, vh = (float(v) for v in icon["viewBox"].split())
    except (KeyError, ValueError):
        vw = vh = 24.0
    scale = size / max(vw, vh, 1)
    fill = f' fill="{color}"' if icon.get("mono", True) and color else ""
    op = f' opacity="{opacity}"' if opacity else ""
    return (f'<g transform="scale({scale:.4f})"{fill}{op}>{icon["body"]}</g>'
            if scale != 1 else f'<g{fill}{op}>{icon["body"]}</g>')

def ui_icon(name, size=16, color=None, opacity=None):
    """One Octicon, sized and coloured. Empty string if the set is missing."""
    return _place(UI_ICONS.get(name), size, color, opacity)

def _text_chip(label, size, color):
    """The fallback when no real mark exists: a clean wordmark, not a
    guessed logo."""
    label = str(label)[:4].upper()
    fs = size * (0.42 if len(label) > 2 else 0.5)
    return (f'<rect x="{size*0.06:.1f}" y="{size*0.06:.1f}" width="{size*0.88:.1f}" '
            f'height="{size*0.88:.1f}" rx="{size*0.22:.1f}" fill="{color}" opacity="0.14"/>'
            f'<rect x="{size*0.06:.1f}" y="{size*0.06:.1f}" width="{size*0.88:.1f}" '
            f'height="{size*0.88:.1f}" rx="{size*0.22:.1f}" fill="none" stroke="{color}" '
            f'stroke-width="1" opacity="0.45"/>'
            f'<text x="{size/2:.1f}" y="{size*0.5 + fs*0.36:.1f}" text-anchor="middle" '
            f'font-size="{fs:.1f}" font-weight="700" fill="{color}" '
            f'font-family="{MONO}">{safe_text(label)}</text>')

def phosphor(color):
    """Re-light a colour on the single green gun, preserving its
    luminance so marks stay distinguishable from one another."""
    try:
        h = str(color).lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except (ValueError, TypeError):
        return color
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    lum = 0.34 + 0.66 * lum                  # keep the dark ones legible
    # Ramp from deep phosphor to pale burn, through the house green.
    rr = int(round(lum * lum * 190))
    gg = int(round(60 + lum * 195))
    bb = int(round(lum * lum * 150 + 20))
    return "#" + "".join(f"{min(255, c):02X}" for c in (rr, gg, bb))

def readable(color, floor=0.30):
    """Lift a brand colour that would vanish into the dark card, keeping its
    hue. Lua's navy and the several pure-black marks are invisible otherwise,
    and colour is never the only carrier of meaning here — every mark is
    labelled — but an unreadable logo is still a broken logo.
    """
    try:
        h = str(color).lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except (ValueError, TypeError):
        return color
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if lum >= floor:
        return color
    t = (floor - lum) / (1 - lum)          # blend toward white, hue preserved
    return "#" + "".join(f"{round((c + (1 - c) * t) * 255):02X}" for c in (r, g, b))

def tech_icon(name, size=32, color=None, fallback_label=""):
    """One technology mark at `size`, or a wordmark chip if none is vendored."""
    icon = TECH_ICONS.get(str(name).strip())
    if not icon:
        return _text_chip(fallback_label or name, size,
                          phosphor(readable(color or P["text_secondary"])))
    # mono=False marks (Devicon originals) carry their own fills, so they
    # are re-lit wholesale rather than tinted.
    tint = phosphor(readable(icon.get("color") or color or P["text_secondary"]))
    body = _place(icon, size, tint)
    if not icon.get("mono", True):
        body = f'<g filter="url(#phosGun)">{body}</g>'
    return body

def tech_color(name, default):
    """The official brand colour for `name`, when the icon set carries one."""
    return phosphor(readable(TECH_ICONS.get(str(name).strip(), {}).get("color") or default))

def _star_icon(x, y, color):
    return f'<g transform="translate({x},{y})">{ui_icon("star-fill", 12, color)}</g>'

def _fork_icon(x, y, color):
    return f'<g transform="translate({x},{y})">{ui_icon("repo-forked", 12, color)}</g>'

# Personality cards -> Octicon names. Chosen for meaning, not decoration.
CARD_ICONS = {
    "focus": "goal",
    "mindset": "flame",
    "interests_card": "telescope",
    "quote": "quote",
}

# ============================================================
# SVG GENERATION — Hero Banner
#
# A retro hologram: a projection standing in a void over a perspective
# grid, carried on a cyan beam with magenta chroma error, cut by
# scanlines and interrupted by occasional signal dropout.
#
# Everything is vector. The noise is feTurbulence rather than a raster
# tile, because validate_svg bans <image> — and a filter also costs no
# bytes. Turbulence repaints every frame, so it stays in this one banner
# and never in the nine panels further down the page.
# ============================================================

def _starfield(count=48, w=840, h=186, seed=42):
    """Dust in the projector beam. Brightness rides on fill-opacity so the
    depth survives with the CSS animation switched off."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        x, y = rng.randint(0, w), rng.randint(4, h)
        r = round(rng.uniform(0.35, 1.15), 2)
        op = round(rng.uniform(0.18, 0.75), 2)
        out.append(
            f'<circle cx="{x}" cy="{y}" r="{r}" fill="{P["star"]}" fill-opacity="{op}" '
            f'class="twinkle" style="animation-duration:{rng.uniform(2.5, 7):.1f}s;'
            f'animation-delay:{rng.uniform(0, 6):.1f}s"/>')
    return "\n    ".join(out)

def _grid_floor(w=840, horizon=188, bottom=258, vx=420):
    """
    The perspective floor. Horizontals bunch towards the horizon on a
    squared falloff; verticals fan from the vanishing point, so the two
    families agree about where infinity is.
    """
    depth = bottom - horizon
    lines = []
    for i in range(1, 13):                       # horizontals, near to far
        t = (i / 12) ** 2
        y = bottom - depth * t
        op = 0.18 + 0.52 * (1 - t)
        lines.append(f'<line x1="0" y1="{y:.1f}" x2="{w}" y2="{y:.1f}" '
                     f'stroke="{P["grid"]}" stroke-width="{0.5 + 0.7*(1-t):.2f}" '
                     f'opacity="{op:.2f}"/>')
    for k in range(-11, 12):                     # verticals, fanned
        spread = k * 86
        lines.append(f'<line x1="{vx}" y1="{horizon}" x2="{vx + spread}" y2="{bottom}" '
                     f'stroke="{P["grid"]}" stroke-width="0.7" '
                     f'opacity="{max(0.10, 0.42 - abs(k) * 0.026):.2f}"/>')
    return "\n    ".join(lines)

def _sun(cx=578, cy=168, r=52):
    """The horizon disc, sliced by widening gaps — the one retro motif the
    whole look hangs on. Clipped to sit behind the horizon line."""
    cuts = []
    for i in range(7):
        y = cy - r + 26 + i * 9 + i * i * 0.8
        if y > cy + r:
            break
        cuts.append(f'<rect x="{cx - r - 2}" y="{y:.1f}" width="{2*r + 4}" '
                    f'height="{2.2 + i * 0.75:.1f}" fill="{P["void"]}" opacity="0.92"/>')
    return (f'<g clip-path="url(#aboveHorizon)">'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#sunGrad)"/>'
            f'{"".join(cuts)}</g>')

def _hud_frame(w=840, h=300, m=13):
    """Corner brackets and a hairline — the projection has an apparatus."""
    arm, out = 26, []
    for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
        x = m if not dx else w - m
        y = m if not dy else h - m
        sx = 1 if not dx else -1
        sy = 1 if not dy else -1
        out.append(f'<path d="M{x} {y + sy*arm} L{x} {y} L{x + sx*arm} {y}" '
                   f'fill="none" stroke="{P["phos"]}" stroke-width="1.4" opacity="0.75"/>')
    out.append(f'<rect x="{m}" y="{m}" width="{w - 2*m}" height="{h - 2*m}" fill="none" '
               f'stroke="{P["phos"]}" stroke-width="0.6" opacity="0.18"/>')
    return "\n    ".join(out)

def _glitch_text(text, x, y, size, weight, family, fill, cls="", delay=0.0):
    """
    One line of type with chroma error: a cyan and a magenta copy drifting
    a pixel or two behind the real glyphs.

    The copies are real <text> elements, not <use> clones — validate_svg
    bans <use> and every href, so the usual RGB-split trick would fail the
    run rather than render.
    """
    common = (f'x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
              f'font-family="{family}"')
    style = f' style="animation-delay:{delay:.2f}s"' if delay else ""
    return (
        f'<g class="chroma" style="animation-delay:0s">'
        f'<text {common} fill="{P["phos"]}" opacity="0.55" transform="translate(-2.2,0)">{text}</text>'
        f'</g>'
        f'<g class="chroma" style="animation-delay:-1.75s">'
        f'<text {common} fill="{P["ghost"]}" opacity="0.5" transform="translate(2.2,0)">{text}</text>'
        f'</g>'
        f'<text {common} fill="{fill}"{(" class=" + chr(34) + cls + chr(34)) if cls else ""}{style}>{text}</text>')

def generate_hero_svg(config):
    """Hero banner: a glitching hologram over a retro grid horizon."""
    W, H = 840, 300

    raw_name = fit_text(config.get("name") or "DEVELOPER", 330, 44, bold=True)
    name = safe_text(raw_name.upper())
    subtitle_raw = fit_text(config.get("hero_subtitle", ""), 500, 11, mono=True)
    subtitle = safe_text(subtitle_raw)
    side_text = config.get("side_text") or []
    interests = config.get("interests") or []

    # Terminal chips along the base band
    tags_svg, tag_x = "", 30
    for i, interest in enumerate(interests):
        label = fit_text(str(interest).upper(), 128, 9.5, mono=True)
        tw = text_width(label, 9.5, mono=True) + 26
        if tag_x + tw > W - 26:
            break
        tags_svg += (
            f'<g transform="translate({tag_x:.1f},{H - 36})">'
            f'<g class="rise"{_d(0.55 + i * 0.08)}>'
            f'<path d="M0 4 L4 0 H{tw - 4:.1f} L{tw:.1f} 4 V18 L{tw - 4:.1f} 22 H4 L0 18 Z" '
            f'fill="{P["pill_hero"]}" stroke="{P["pill_edge"]}" stroke-width="0.9" opacity="0.92"/>'
            f'<text x="{tw/2:.1f}" y="14.6" text-anchor="middle" font-size="9.5" '
            f'letter-spacing="1.1" fill="{P["phos_pale"]}" font-family="{MONO}">'
            f'{safe_text(label)}</text></g></g>\n    ')
        tag_x += tw + 9

    # Right-hand data column, stacked like a readout
    side_svg = ""
    for i, word in enumerate([str(x) for x in side_text[:5]]):
        side_svg += (
            f'<text x="{W - 34}" y="{96 + i * 23}" text-anchor="end" font-size="11.5" '
            f'letter-spacing="2.6" fill="{P["phos_soft"]}" opacity="0.8" '
            f'font-family="{MONO}" class="rise"{_d(0.7 + i * 0.1)}>'
            f'{safe_text(fit_text(word.upper(), 190, 11.5, mono=True))}</text>\n    ')
    if side_svg:
        side_svg += (f'<line x1="{W - 150}" y1="{96 + len(side_text[:5]) * 23 - 12}" '
                     f'x2="{W - 34}" y2="{96 + len(side_text[:5]) * 23 - 12}" '
                     f'stroke="{P["ghost"]}" stroke-width="1" opacity="0.6"/>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <defs>
    <linearGradient id="voidGrad" x1="0" y1="0" x2="0.15" y2="1">
      <stop offset="0%" stop-color="{P["void"]}"/>
      <stop offset="55%" stop-color="#03130B"/>
      <stop offset="100%" stop-color="#05200F"/>
    </linearGradient>
    <linearGradient id="sunGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{P["sun_hi"]}"/>
      <stop offset="55%" stop-color="#1FBF6B"/>
      <stop offset="100%" stop-color="{P["sun_lo"]}"/>
    </linearGradient>
    <linearGradient id="horizonGlow" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{P["horizon"]}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{P["horizon"]}" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="{P["horizon"]}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="beam" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{P["phos"]}" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="{P["phos"]}" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="sweepBar" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{P["phos"]}" stop-opacity="0"/>
      <stop offset="50%" stop-color="{P["phos_pale"]}" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="{P["phos"]}" stop-opacity="0"/>
    </linearGradient>
    <radialGradient id="vignette" cx="0.5" cy="0.5" r="0.75">
      <stop offset="55%" stop-color="{P["void"]}" stop-opacity="0"/>
      <stop offset="100%" stop-color="{P["void"]}" stop-opacity="0.85"/>
    </radialGradient>
    <!-- Scanlines as a tiled pattern: two rects, not 150 elements. -->
    <pattern id="scanlines" width="4" height="4" patternUnits="userSpaceOnUse">
      <rect width="4" height="2" fill="{P["scan"]}" opacity="0.55"/>
    </pattern>
    <clipPath id="aboveHorizon"><rect x="0" y="0" width="{W}" height="188"/></clipPath>
    <filter id="grain" x="0" y="0" width="100%" height="100%">
      <feTurbulence type="fractalNoise" baseFrequency="0.8" numOctaves="2" seed="7"/>
      <feColorMatrix type="saturate" values="0"/>
    </filter>
    <filter id="bloom" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="5"/>
    </filter>
  </defs>

  <rect width="{W}" height="{H}" fill="url(#voidGrad)"/>
  <g>{_starfield(48, W, 186)}</g>

  <!-- Horizon: disc, glow line, floor -->
  <g class="hum">
    <ellipse cx="578" cy="188" rx="250" ry="48" fill="{P["sun_lo"]}" opacity="0.16" filter="url(#bloom)"/>
    {_sun()}
  </g>
  <rect x="0" y="187" width="{W}" height="1.6" fill="url(#horizonGlow)"/>
  <g class="flick">
    {_grid_floor(W)}
  </g>

  <!-- Projector beam rising from the floor behind the type -->
  <path d="M120 300 L300 150 H560 L740 300 Z" fill="url(#beam)" opacity="0.5"/>

  <!-- The projection -->
  <g class="flick">
    <g class="slice">
      <text x="34" y="86" font-size="11.5" letter-spacing="4.2" fill="{P["phos"]}"
            font-family="{MONO}" class="fade">&gt; HI THERE,</text>
    </g>
    <g class="jitter">
      {_glitch_text(f"I&#39;M {name}", 34, 136, 44, "800", SANS, P["phos_white"], "rise", 0.1)}
    </g>
    <rect x="34" y="150" width="300" height="2" fill="{P["ghost"]}" opacity="0.9"
          class="grow"{_d(0.55)}/>
    <text x="34" y="176" font-size="11" letter-spacing="0.5" fill="{P["text_primary"]}"
          font-family="{MONO}" class="rise"{_d(0.4)}>{subtitle}</text>
  </g>

  <!-- Readout column -->
  {side_svg}

  <!-- Base band and terminal chips -->
  <rect x="0" y="{H - 52}" width="{W}" height="52" fill="{P["band"]}" opacity="0.82"/>
  <rect x="0" y="{H - 52}" width="{W}" height="1" fill="{P["phos"]}" opacity="0.35"/>
  {tags_svg}

  <!-- Overlays: scanlines, travelling band, grain, vignette, frame -->
  <rect width="{W}" height="{H}" fill="url(#scanlines)" opacity="0.5"/>
  <g class="scanfall">
    <rect width="{W}" height="90" fill="{P["phos"]}" opacity="0.035"/>
  </g>
  <g class="sweep"><rect width="{W}" height="2.5" fill="url(#sweepBar)"/></g>
  <rect width="{W}" height="{H}" filter="url(#grain)" opacity="0.1"/>
  <rect width="{W}" height="{H}" fill="url(#vignette)"/>
  {_hud_frame(W, H)}
</svg>'''

# ============================================================
# SVG GENERATION — About Cards
# ============================================================

def generate_about_svg(config):
    """Focus / Mindset / Interests / Quote cards, dealt in one by one."""
    cards_cfg = config.get("cards", {})
    quote = config.get("quote", "") or ""   # escaped once, at render time
    W = 840
    card_w = 190
    card_h = 156
    gap = 13
    start_x = (W - (4 * card_w + 3 * gap)) / 2
    H = card_h + 30

    accents = [P["phos"], P["phos_soft"], P["ghost"], P["phos_pale"]]

    def card_frame(x, idx, body):
        accent = accents[idx % len(accents)]
        return f'''
      <g transform="translate({x:.1f},10)">
        <g class="rise"{_d(0.08 * idx)}>
          {_holo_frame(0, 0, card_w, card_h, P["panel"], P["edge"], 0.9, 0.12 + 0.08 * idx)}
          <g class="breathe" style="animation-duration:{6.5 + idx * 0.7}s;
             animation-delay:{1.4 + idx * 0.35}s"><rect x="14" y="0" width="{card_w - 28}"
             height="2" rx="1" fill="{accent}" class="grow"{_d(0.3 + 0.08 * idx)}/></g>
          {body(accent)}
        </g>
      </g>'''

    cards_svg = ""
    for idx, key in enumerate(["focus", "mindset", "interests_card"]):
        card = cards_cfg.get(key, {})
        title = card.get("title") or key.replace("_card", "").title()
        items = card.get("items", [])

        def body(accent, key=key, title=title, items=items, idx=idx):
            icon = ui_icon(CARD_ICONS.get(key, "goal"), 17, accent)
            lines = ""
            for i, item in enumerate(items[:5]):
                lines += (f'<text x="21" y="{74 + i*22}" font-size="12.5" fill="{P["text_primary"]}" '
                          f'font-family="{SANS}" class="fade"{_d(0.45 + 0.08*idx + 0.06*i)}>'
                          f'{safe_text(fit_text(item, card_w - 42, 12.5))}</text>')
            return (f'<g transform="translate(20,26)">{icon}</g>'
                    f'<text x="46" y="38" font-size="12.5" font-weight="700" letter-spacing="1.6" '
                    f'fill="{accent}" font-family="{MONO}">'
                    f'{safe_text(fit_text(str(title).upper(), card_w - 62, 12.5, bold=True, mono=True))}</text>'
                    f'{lines}')

        cards_svg += card_frame(start_x + idx * (card_w + gap), idx, body)

    # Quote card
    quote_lines = []
    line_px = card_w - 52
    line = ""
    for word in quote.split():
        candidate = f"{line} {word}".strip()
        if line and text_width(candidate, 12.5, ) > line_px:
            quote_lines.append(line)
            # A single word wider than the card gets trimmed, not overflowed
            line = fit_text(word, line_px, 12.5)
        else:
            line = candidate
    if line:
        quote_lines.append(line)

    def quote_body(accent):
        out = (f'<text x="20" y="52" font-size="42" fill="{accent}" opacity="0.45" '
               f'font-family="Georgia,Times New Roman,serif">&#8220;</text>')
        for i, ql in enumerate(quote_lines[:5]):
            out += (f'<text x="21" y="{72 + i*20}" font-size="12.5" fill="{P["text_primary"]}" '
                    f'font-style="italic" font-family="{SANS}" class="fade"{_d(0.65 + 0.06*i)}>'
                    f'{safe_text(ql)}</text>')
        out += (f'<text x="{card_w - 20}" y="{card_h - 16}" text-anchor="end" font-size="42" '
                f'fill="{accent}" opacity="0.28" '
                f'font-family="Georgia,Times New Roman,serif">&#8221;</text>')
        return out

    cards_svg += card_frame(start_x + 3 * (card_w + gap), 3, quote_body)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <rect width="{W}" height="{H}" fill="transparent"/>
  {cards_svg}
</svg>'''

# ============================================================
# SVG GENERATION — Section header
# ============================================================

def _upper_safe(markup):
    """Upper-case a caller's note without breaking the entities already in
    it: "&#183;" must not become "&#183;" with an upper-cased name, and a
    future "&amp;" must not become "&AMP;" — which is not an entity at all
    and would fail XML parsing."""
    import re as _re
    return _re.sub(r"&[#A-Za-z0-9]+;|[^&]+",
                   lambda m: m.group(0) if m.group(0).startswith("&")
                   else m.group(0).upper(), str(markup))

def _section_header(icon_name, title, note, w=840, accent=None):
    """Icon + title on the left, a muted note on the right, over a hairline."""
    accent = accent or P["phos"]
    note_svg = ""
    if note:
        note_svg = (f'<text x="{w - 25}" y="26" text-anchor="end" font-size="9.5" '
                    f'letter-spacing="0.8" fill="{P["text_muted"]}" font-family="{MONO}" '
                    f'class="fade"{_d(0.35)}>{_upper_safe(note)}</text>')
    label = safe_text(str(title).upper())
    return (f'<g transform="translate(25,10)">{ui_icon(icon_name, 16, accent)}</g>'
            f'<text x="47" y="26" font-size="13.5" font-weight="700" letter-spacing="2.4" '
            f'fill="{accent}" font-family="{MONO}" opacity="0.55">//</text>'
            f'<text x="72" y="26" font-size="13.5" font-weight="700" letter-spacing="2.4" '
            f'fill="{P["text_bright"]}" font-family="{MONO}" class="fade">{label}</text>'
            f'{note_svg}'
            + _rule(25, 38.5, w - 25, P["edge"], 0.15))

# ============================================================
# SVG GENERATION — Tech Stack
# ============================================================

def generate_tech_svg(tech_stack):
    """Tech grid of brand marks. Order follows evidence strength, not taste."""
    W = 840
    all_techs = []
    for cat in ["Languages", "Frameworks", "Databases", "Tools"]:
        all_techs.extend(tech_stack.get(cat, [])[:12])

    if not all_techs:
        return None

    tile_w, tile_h = 76, 78
    cols = min(len(all_techs), 10)
    rows = math.ceil(len(all_techs) / cols)
    gap_x = gap_y = 8
    grid_w = cols * (tile_w + gap_x) - gap_x
    start_x = (W - grid_w) / 2
    H = 58 + rows * (tile_h + gap_y) + 6

    tiles = ""
    for i, tech in enumerate(all_techs):
        x = start_x + (i % cols) * (tile_w + gap_x)
        y = 54 + (i // cols) * (tile_h + gap_y)
        color = tech_color(tech["name"], tech["color"])
        label = safe_text(fit_text(tech["name"], tile_w - 10, 9.5))
        tiles += f'''
      <g transform="translate({x:.1f},{y})">
        <g class="fade"{_d(0.06 + i * 0.03)}>
          {_holo_frame(0, 0, tile_w, tile_h, P["panel"], P["edge"], 0.8, None, 8)}
          <g transform="translate({(tile_w - 30) / 2},15)">{tech_icon(tech["name"], 30, color, tech["icon"])}</g>
          <text x="{tile_w / 2}" y="66" text-anchor="middle" font-size="8.5"
                letter-spacing="0.4" fill="{P["text_secondary"]}" font-family="{MONO}">{label}</text>
        </g>
      </g>'''

    note = f'{len(all_techs)} detected from repository languages and topics'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <rect width="{W}" height="{H}" fill="transparent"/>
  {_section_header("code", "Tech Stack", note, W, P["phos_soft"])}
  {tiles}
</svg>'''

# ============================================================
# SVG GENERATION — Stats Card
# ============================================================

def generate_stats_svg(user_data, stats):
    """
    Generate the GitHub stats card. Every number comes from the API:
      public_repos / followers / following -> user endpoint
      stars, forks, language mix, fork & archive counts -> repo endpoint
    """
    username = safe_text(fit_text(user_data.get("login", ""), 250, 14, bold=True))

    W, H = 840, 204
    L_X, L_W = 25, 300          # left panel
    R_X, R_W = 345, 470         # right panel
    C_Y, C_H = 50, 145

    rows = [
        ("Public Repositories", user_data.get("public_repos", 0)),
        ("Total Stars Earned",  stats["total_stars"]),
        ("Followers",           user_data.get("followers", 0)),
        ("Following",           user_data.get("following", 0)),
    ]
    rows_svg = ""
    for i, (label, value) in enumerate(rows):
        y = 107 + i * 22        # starts below the divider at y=90 — no overlap
        rows_svg += f'''
      <g>
        <text x="{L_X + 20}" y="{y}" font-size="11" letter-spacing="0.8"
              fill="{P["text_secondary"]}" font-family="{MONO}"
              class="fade"{_d(0.3 + i * 0.09)}>{str(label).upper()}</text>
        {_count_up(value, L_X + L_W - 20, y, 12.5, P["ghost"], anchor="end",
                   delay=0.34 + i * 0.09)}
      </g>'''

    # Language mix — share of non-fork repos whose primary language is X
    langs = stats["top_languages"][:4]
    total_repos_with_lang = sum(c for _, c in stats["top_languages"]) or 1
    max_count = max((c for _, c in langs), default=1) or 1
    bar_x, bar_max = R_X + 118, R_W - 118 - 76
    lang_svg, clips_svg = "", ""
    for i, (lang, count) in enumerate(langs):
        y = 106 + i * 22
        width = max(5, bar_max * count / max_count)
        pct = 100.0 * count / total_repos_with_lang
        color = phosphor(TECH_DB.get(lang, {}).get("color", P["phos"]))
        clips_svg += (f'<clipPath id="barClip{i}"><rect x="{bar_x}" y="{y - 9}" '
                      f'width="{width:.1f}" height="11" rx="5.5"/></clipPath>')
        lang_svg += f'''
      <g class="fade"{_d(0.3 + i * 0.09)}>
        <text x="{R_X + 20}" y="{y}" font-size="12" fill="{P["text_secondary"]}"
              font-family="{SANS}">{safe_text(fit_text(lang, 92, 12))}</text>
        <rect x="{bar_x}" y="{y - 9}" width="{bar_max}" height="11" rx="5.5"
              fill="{P["track"]}"/>
        <rect x="{bar_x}" y="{y - 9}" width="{width:.1f}" height="11" rx="5.5"
              fill="{color}" opacity="0.9" class="grow"{_d(0.45 + i * 0.11)}/>
        <g clip-path="url(#barClip{i})">
          <g class="sheen" style="animation-delay:{1.4 + i * 0.8:.1f}s">
            <rect x="{bar_x - 80}" y="{y - 9}" width="64" height="11" fill="url(#sheenGrad)"/>
          </g>
        </g>
        <text x="{R_X + R_W - 20}" y="{y}" text-anchor="end" font-size="11"
              fill="{P["text_muted"]}" font-family="{SANS}">{pct:.1f}%</text>
      </g>'''

    if not langs:
        clips_svg = ""
        lang_svg = f'''
      <text x="{R_X + 20}" y="114" font-size="12" fill="{P["text_muted"]}"
            font-family="{SANS}">No language data available</text>'''

    def plural(n, word):
        return f"{n} {word}" if n == 1 else f"{n} {word}s"

    composition = " &#183; ".join([
        plural(stats["owned_count"], "source"),
        plural(stats["fork_count"], "fork"),
        f'{stats["archived_count"]} archived',
        f'{fmt_num(stats["total_forks"])} forks received',
    ])

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <defs>
    <linearGradient id="panelEdge" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{P["edge_glow"]}" stop-opacity="0.8"/>
      <stop offset="100%" stop-color="{P["edge"]}" stop-opacity="0.35"/>
    </linearGradient>
    <linearGradient id="sheenGrad" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0"/>
      <stop offset="50%" stop-color="#FFFFFF" stop-opacity="0.34"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0"/>
    </linearGradient>
    {clips_svg}
  </defs>
  <rect width="{W}" height="{H}" fill="transparent"/>
  {_section_header("graph", "GitHub Stats", composition, W, P["phos"])}

  <g class="rise"{_d(0.12)}>
    {_holo_frame(L_X, C_Y, L_W, C_H, P["panel"], "url(#panelEdge)", 0.9, 0.18)}
    <text x="{L_X + 20}" y="{C_Y + 27}" font-size="14" font-weight="700"
          fill="{P["text_bright"]}" font-family="{MONO}" letter-spacing="1">{username}</text>
    <rect x="{L_X + 15}" y="{C_Y + 40}" width="{L_W - 30}" height="1" fill="{P["edge"]}"/>
    {rows_svg}
  </g>

  <g class="rise"{_d(0.2)}>
    {_holo_frame(R_X, C_Y, R_W, C_H, P["panel"], "url(#panelEdge)", 0.9, 0.26)}
    <text x="{R_X + 20}" y="{C_Y + 27}" font-size="14" font-weight="700"
          fill="{P["phos"]}" font-family="{MONO}" letter-spacing="1.6">MOST USED LANGUAGES</text>
    <text x="{R_X + R_W - 20}" y="{C_Y + 27}" text-anchor="end" font-size="10"
          fill="{P["text_dim"]}" font-family="{SANS}">share of repos by primary language</text>
    <rect x="{R_X + 15}" y="{C_Y + 40}" width="{R_W - 30}" height="1" fill="{P["edge"]}"/>
    {lang_svg}
  </g>
</svg>'''

# ============================================================
# SVG GENERATION — Identity Card
# ============================================================

def _joined_label(created_at):
    """'Joined March 2021' from the API's ISO timestamp, or '' if absent."""
    if not created_at:
        return ""
    try:
        dt = datetime.strptime(str(created_at)[:10], "%Y-%m-%d")
    except ValueError:
        return ""
    return f"Joined {dt.strftime('%B %Y')}"

def generate_identity_svg(user_data, config, stats):
    """
    The identity strip: who this is, since when, and where to find them.

    Every field is either GitHub's own answer or the owner's own words from
    profile.config.json. Nothing is inferred: an unset bio, location or
    website simply does not render, rather than being filled in with a guess.
    """
    W, H = 840, 122
    name = safe_text(fit_text(
        user_data.get("name") or config.get("name") or user_data.get("login", ""),
        360, 23, bold=True))
    handle = safe_text(fit_text("@" + (user_data.get("login") or ""), 200, 13))
    tagline = safe_text(fit_text(
        user_data.get("bio") or config.get("tagline") or "", 700, 13))

    # (octicon, text) — only entries GitHub actually has an answer for
    meta = [("repo", f'{fmt_num(user_data.get("public_repos", 0))} public repositories')]
    if stats.get("total_stars"):
        meta.append(("star", f'{fmt_num(stats["total_stars"])} stars earned'))
    if user_data.get("location"):
        meta.append(("location", str(user_data["location"])))
    if user_data.get("blog"):
        meta.append(("link", str(user_data["blog"]).replace("https://", "").replace("http://", "")))
    joined = _joined_label(user_data.get("created_at"))
    if joined:
        meta.append(("calendar", joined))

    meta_svg, mx = "", 50.0
    for i, (icon, label) in enumerate(meta):
        label = fit_text(label, 210, 11.5)
        width = 18 + text_width(label, 11.5)
        if mx + width > W - 40:
            break
        meta_svg += (
            f'<g transform="translate({mx:.1f},92)" class="fade"{_d(0.3 + i * 0.06)}>'
            f'<g transform="translate(0,-10)">{ui_icon(icon, 13, P["text_muted"])}</g>'
            f'<text x="18" y="0" font-size="11.5" fill="{P["text_secondary"]}" '
            f'font-family="{SANS}">{safe_text(label)}</text></g>')
        mx += width + 22

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <defs>
    <linearGradient id="idPanel" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{P["panel"]}"/>
      <stop offset="100%" stop-color="{P["surface"]}"/>
    </linearGradient>
    <linearGradient id="idEdge" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{P["edge_glow"]}" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="{P["edge"]}" stop-opacity="0.3"/>
    </linearGradient>
  </defs>
  <rect width="{W}" height="{H}" fill="transparent"/>
  <g class="rise">
    {_holo_frame(25, 8, W - 50, H - 22, "url(#idPanel)", "url(#idEdge)", 0.9, 0.15, 13)}
    <g class="breathe" style="animation-duration:7s"><rect x="25" y="8" width="4"
          height="{H - 22}" rx="2" fill="{P["ghost"]}" opacity="0.9"/></g>
    <text x="50" y="46" font-size="23" font-weight="700" fill="{P["text_bright"]}"
          font-family="{SANS}">{name}<tspan dx="10" font-size="13" font-weight="400"
          fill="{P["text_muted"]}">{handle}</tspan></text>
    <text x="50" y="70" font-size="13" fill="{P["text_secondary"]}"
          font-family="{SANS}">{tagline}</text>
    {meta_svg}
  </g>
</svg>'''

# ============================================================
# SVG GENERATION — Social Links
# ============================================================

# key -> (label, icon name, icon set). Brand marks for the platforms that
# have one, Octicons for the generic destinations.
SOCIAL_ICONS = {
    "github":    ("GitHub",    "mark-github", "ui"),
    "linkedin":  ("LinkedIn",  "LinkedIn",    "tech"),
    "x":         ("X",         "X",           "tech"),
    "portfolio": ("Website",   "link",        "ui"),
    "email":     ("Email",     "mail",        "ui"),
}

def collect_socials(config, user_data):
    """Real destinations only: the owner's config, plus anything GitHub
    itself knows. Returns [(key, label, url)]."""
    socials = config.get("socials", {}) or {}
    login = str(user_data.get("login") or "").lower()
    out = []
    for key, (label, _, _) in SOCIAL_ICONS.items():
        url = str(socials.get(key) or "").strip()
        # Don't link to the page the reader is already standing on.
        if key == "github" and url.rstrip("/").rsplit("/", 1)[-1].lower() == login:
            continue
        if not url and key == "portfolio" and user_data.get("blog"):
            url = str(user_data["blog"]).strip()
        if not url and key == "x" and user_data.get("twitter_username"):
            url = f'https://x.com/{user_data["twitter_username"]}'
        if not url:
            continue
        if key == "email" and not url.startswith("mailto:"):
            url = f"mailto:{url}"
        if key == "portfolio" and not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        out.append((key, label, url))
    return out

def generate_social_svg(key, label):
    """One link pill: brand mark plus a text label — never the icon alone."""
    icon_name, icon_set = SOCIAL_ICONS[key][1], SOCIAL_ICONS[key][2]
    icon = (ui_icon(icon_name, 15, P["text_primary"]) if icon_set == "ui"
            else tech_icon(icon_name, 15, P["text_primary"], label))
    text_w = text_width(label, 12)
    W, H = 15 + text_w + 42, 34
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H}" width="{W:.0f}" height="{H}">
  <rect x="0.5" y="0.5" width="{W - 1:.0f}" height="{H - 1}" rx="{(H - 1) / 2}"
        fill="{P["pill"]}" stroke="{P["edge_glow"]}" stroke-width="1"/>
  <g transform="translate(15,9.5)">{icon}</g>
  <text x="38" y="22" font-size="12" fill="{P["text_primary"]}"
        font-family="{SANS}">{safe_text(label)}</text>
</svg>'''

# ============================================================
# SVG GENERATION — Activity
# ============================================================

def contribution_streaks(weeks, today=None):
    """
    (current, longest, active_days, counted_days) from the real calendar.

    Today is excluded from breaking a streak — a day that has not finished
    yet is not a gap — but it does extend one if it already has activity.
    """
    today = (today or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    days = []
    for week in weeks:
        for day in week.get("contributionDays", []):
            date_str = day.get("date", "")
            if date_str and date_str <= today:
                days.append((date_str, day.get("contributionCount", 0) or 0))
    days.sort()
    if not days:
        return 0, 0, 0, 0

    longest = run = 0
    for _, count in days:
        run = run + 1 if count else 0
        longest = max(longest, run)

    tail = days[:-1] if days[-1][1] == 0 else days
    current = 0
    for _, count in reversed(tail):
        if not count:
            break
        current += 1

    return current, longest, sum(1 for _, c in days if c), len(days)

def activity_summary(contribution_data):
    """One plain sentence of the same numbers the activity card shows, for
    alt text and for anything that cannot render the image."""
    if not contribution_data:
        return ""
    weeks = (contribution_data.get("contributionCalendar") or {}).get("weeks", [])
    current, longest, active, counted = contribution_streaks(weeks)
    parts = []
    for value, label in ((contribution_data.get("totalCommitContributions", 0), "commits"),
                         (contribution_data.get("totalPullRequestContributions", 0),
                          "pull requests"),
                         (contribution_data.get("totalIssueContributions", 0),
                          "issues opened")):
        if value:
            parts.append(f"{fmt_num(value)} {label}")
    if counted:
        parts.append(f"active on {active} of the last {counted} days")
    def days(n):
        return f"{n} day" if n == 1 else f"{n} days"
    if longest:
        parts.append(f"longest streak {days(longest)}")
    if current:
        parts.append(f"current streak {days(current)}")
    return ", ".join(parts)

def generate_activity_svg(contribution_data):
    """
    Up to four real measures of the rolling year, in priority order, with
    anything sitting at zero left out entirely. Returns None when there is no
    contribution data at all, so the section is dropped rather than shown
    empty — and the caption says plainly that private work is not counted.
    """
    if not contribution_data:
        return None
    calendar = contribution_data.get("contributionCalendar", {})
    weeks = calendar.get("weeks", [])
    if not weeks:
        return None

    current, longest, active, counted = contribution_streaks(weeks)

    # Candidates in priority order; only the ones with something to report
    # are shown. A wall of zeroes says less than three honest numbers, and
    # padding the row out would be advertising an absence.
    candidates = [
        ("git-commit", contribution_data.get("totalCommitContributions", 0),
         "Commits", P["phos"]),
        ("git-pull-request", contribution_data.get("totalPullRequestContributions", 0),
         "Pull requests", P["phos_soft"]),
        ("issue-opened", contribution_data.get("totalIssueContributions", 0),
         "Issues opened", P["phos_cool"]),
        ("flame", current, "Day streak", P["ghost"]),
        ("git-branch", longest, "Longest streak", P["phos_pale"]),
        ("calendar", active, "Active days", P["phos_deep"]),
    ]
    tiles = [c for c in candidates if c[1]][:4]
    if not tiles:
        return None

    W, H = 840, 152
    gap = 10
    span = W - 50
    tile_w = (span - gap * (len(tiles) - 1)) / len(tiles)
    start_x = 25

    tiles_svg = ""
    for i, (icon, value, label, accent) in enumerate(tiles):
        x = start_x + i * (tile_w + gap)
        tiles_svg += f'''
      <g transform="translate({x:.1f},52)">
        <g class="rise"{_d(0.08 * i)}>
          {_holo_frame(0, 0, tile_w, 76, P["panel"], P["edge"], 0.9, 0.14 + 0.08 * i)}
          <g transform="translate(20,22)">{ui_icon(icon, 16, accent)}</g>
          {_count_up(value, 20, 62, 24, P["text_bright"], delay=0.3 + 0.08 * i)}
          <text x="{tile_w - 18:.1f}" y="34" text-anchor="end" font-size="9.5"
                letter-spacing="1" fill="{P["text_secondary"]}" font-family="{MONO}"
                >{str(label).upper()}</text>
        </g>
      </g>'''

    pct = (100.0 * active / counted) if counted else 0.0
    summary = (f'Public contributions GitHub can see &#183; active on {active} of the last '
               f'{counted} days ({pct:.0f}%) &#183; private work is not counted')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <rect width="{W}" height="{H}" fill="transparent"/>
  {_section_header("zap", "Activity", "rolling 12 months", W, P["ghost"])}
  {tiles_svg}
  <text x="{W / 2}" y="145" text-anchor="middle" font-size="11.5" fill="{P["text_muted"]}"
        font-family="{SANS}" class="fade"{_d(0.4)}>{summary}</text>
</svg>'''

# ============================================================
# SVG GENERATION — Contribution Graph
# ============================================================

def _contribution_fallback(reason):
    """
    Honest placeholder when contribution data could not be retrieved.

    Draws no cells at all — an empty grid would read as "no contributions",
    which is a different and misleading claim from "we could not fetch this".
    """
    W = 840
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 56" width="{W}" height="56">
  <rect width="{W}" height="56" fill="transparent"/>
  <text x="{W/2}" y="26" text-anchor="middle" font-size="13" fill="{P["text_secondary"]}"
        font-family="{SANS}">Contribution activity unavailable</text>
  <text x="{W/2}" y="44" text-anchor="middle" font-size="10" fill="{P["text_dim"]}"
        font-family="{SANS}">{safe_text(reason)}</text>
</svg>'''

def generate_contribution_svg(contribution_data):
    """Contribution calendar, filling in as a wave from January outward."""
    W = 840

    if not contribution_data:
        return _contribution_fallback(
            "The GraphQL contributions API needs a token; this runs automatically in GitHub Actions")

    calendar = contribution_data.get("contributionCalendar", {})
    total = calendar.get("totalContributions", 0)
    weeks = calendar.get("weeks", [])

    if not weeks:
        return _contribution_fallback("No calendar data was returned for this account")

    # Calculate quartile-based thresholds for color levels
    all_counts = []
    for week in weeks:
        for day in week.get("contributionDays", []):
            all_counts.append(day.get("contributionCount", 0))

    non_zero = sorted([c for c in all_counts if c > 0])
    if non_zero:
        q1 = non_zero[len(non_zero)//4] if len(non_zero) > 3 else 1
        q2 = non_zero[len(non_zero)//2] if len(non_zero) > 1 else 2
        q3 = non_zero[3*len(non_zero)//4] if len(non_zero) > 3 else 4
    else:
        q1, q2, q3 = 1, 2, 4

    def get_color(count):
        if count == 0: return P["contrib_0"]
        if count <= q1:  return P["contrib_1"]
        if count <= q2:  return P["contrib_2"]
        if count <= q3:  return P["contrib_3"]
        return P["contrib_4"]

    cell_size = 12
    gap = 3
    start_x = 45
    # Three clear bands: header (y<=40), month labels (y=44), then the grid.
    start_y = 56
    cells_svg = ""
    month_labels = {}

    for wi, week in enumerate(weeks):
        for day in week.get("contributionDays", []):
            weekday = day.get("weekday", 0)
            count = day.get("contributionCount", 0)
            date_str = day.get("date", "")
            x = start_x + wi * (cell_size + gap)
            y = start_y + weekday * (cell_size + gap)
            delay = 0.15 + wi * 0.011 + weekday * 0.012
            cls = "fade" if count == 0 else "pop"
            cells_svg += (
                f'<rect x="{x}" y="{y}" width="{cell_size}" height="{cell_size}" '
                f'rx="2.5" fill="{get_color(count)}" class="{cls}" '
                f'style="animation-delay:{delay:.2f}s"/>\n    ')
            if date_str and date_str.endswith("-01"):
                try:
                    dt = datetime.strptime(date_str, "%Y-%m-%d")
                    month_labels[x] = dt.strftime("%b")
                except ValueError:
                    pass

    months_svg = ""
    for mx, label in sorted(month_labels.items()):
        months_svg += (
            f'<text x="{mx}" y="{start_y - 8}" font-size="9" fill="{P["text_muted"]}" '
            f'font-family="{SANS}" class="fade">{label}</text>\n    ')

    day_labels_svg = ""
    for i, dname in enumerate(["", "Mon", "", "Wed", "", "Fri", ""]):
        if dname:
            y = start_y + i * (cell_size + gap) + 10
            day_labels_svg += (
                f'<text x="{start_x - 8}" y="{y}" text-anchor="end" font-size="9" '
                f'fill="{P["text_muted"]}" font-family="{SANS}" class="fade">{dname}</text>\n    ')

    H = start_y + 7 * (cell_size + gap) + 26
    legend = "".join(
        f'<rect x="{W - 140 + i*16}" y="{H - 18}" width="{cell_size}" height="{cell_size}" '
        f'rx="2.5" fill="{P[f"contrib_{i}"]}"/>' for i in range(5))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <rect width="{W}" height="{H}" fill="transparent"/>
  <g transform="translate(25,9)">{ui_icon("calendar", 17, P["phos_pale"])}</g>
  <text x="49" y="25" font-size="15" font-weight="700" fill="{P["text_bright"]}"
        font-family="{MONO}" letter-spacing="1.6" class="fade">{total} CONTRIBUTIONS / 12 MO</text>
  <text x="{W - 25}" y="25" text-anchor="end" font-size="10.5" fill="{P["text_muted"]}"
        font-family="{SANS}" class="fade">public activity, rolling 12 months</text>
  {_rule(25, 36.5, W - 25, P["edge"], 0.2)}
  {months_svg}
  {day_labels_svg}
  {cells_svg}
  <text x="{W - 160}" y="{H - 9}" font-size="9" fill="{P["text_muted"]}"
        font-family="{SANS}">Less</text>
  {legend}
  <text x="{W - 58}" y="{H - 9}" font-size="9" fill="{P["text_muted"]}"
        font-family="{SANS}">More</text>
</svg>'''

# ============================================================
# SVG GENERATION — Repository Cards
# ============================================================

def wrap_text(text, max_px, font_size, max_lines=2, bold=False):
    """
    Greedy word wrap to a pixel budget. The final line is ellipsised if the
    text does not fit in `max_lines`, so nothing ever spills past the card.
    """
    if not text:
        return []
    words, lines, line = str(text).split(), [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if line and text_width(candidate, font_size, bold) > max_px:
            lines.append(line)
            if len(lines) == max_lines:
                break
            line = word
        else:
            line = candidate
    else:
        if line:
            lines.append(line)

    if not lines:
        return []
    # Anything left over gets folded into an ellipsis on the last line
    consumed = len(" ".join(lines).split())
    if consumed < len(words) or text_width(lines[-1], font_size, bold) > max_px:
        lines[-1] = fit_text(lines[-1] + " " + " ".join(words[consumed:]),
                             max_px, font_size, bold)
    return [l for l in lines if l]

def generate_repo_card_svg(repo, index=0, with_topics=True, with_desc=True):
    """
    Generate one repository card.

    Every text run is fitted or wrapped to a pixel budget rather than a
    character count — a 200-char name, a CJK description or an emoji-heavy
    topic all stay inside the box.

    `with_topics` and `with_desc` are decided once for the whole set so all
    cards tile at the same height; when no featured repo has topics (or none
    has a description) that row is dropped entirely rather than leaving a
    band of dead space on every card.
    """
    W = 380
    PAD = 18
    LANG_Y = 100 if with_desc else 66
    TOPIC_Y = LANG_Y + 18
    H = (TOPIC_Y + 32) if with_topics else (LANG_Y + 22)

    raw_name = repo.get("name", "")
    raw_desc = repo.get("description") or "No description provided"
    lang = repo.get("language") or ""
    stars = repo.get("stargazers_count", 0) or 0
    forks = repo.get("forks_count", 0) or 0
    topics = (repo.get("topics") or [])[:3]
    badge = "Archived" if repo.get("archived") else ("Fork" if repo.get("fork") else "Public")

    # One accent for the whole set: six differently-tinted cards read as a
    # colour swatch, not a collection.
    accent = P["phos"]

    badge_w = max(44, text_width(badge, 9) + 18)
    # 0.3px of letter-spacing per glyph is invisible to fit_text, so the
    # budget is reduced by the worst case rather than the measurement
    # being trusted at face value.
    name_budget = W - PAD * 2 - badge_w - 10 - 0.3 * len(raw_name)
    name = safe_text(fit_text(raw_name, name_budget, 13, bold=True, mono=True))

    # Two description lines instead of one truncated line — GitHub blurbs are
    # usually longer than a single 380px row can hold.
    desc_lines = wrap_text(raw_desc, W - PAD * 2, 12, max_lines=2) if with_desc else []
    desc_svg = "".join(
        f'<text x="{PAD}" y="{56 + i * 17}" font-size="12" fill="{P["text_secondary"]}" '
        f'font-family="{SANS}" class="fade"{_d(0.2 + i * 0.07)}>{safe_text(line)}</text>'
        for i, line in enumerate(desc_lines))

    lang_color = phosphor(TECH_DB.get(lang, {}).get("color", P["text_muted"]))
    lang_display = safe_text(fit_text(lang, 150, 11))
    lang_svg = ""
    if lang:
        lang_svg = (
            f'<circle cx="{PAD + 5}" cy="{LANG_Y}" r="5" fill="{lang_color}"/>'
            f'<text x="{PAD + 16}" y="{LANG_Y + 4}" font-size="11" fill="{P["text_secondary"]}" '
            f'font-family="{SANS}">{lang_display}</text>')

    # Stars / forks share the language row, right-aligned — no dead band when
    # a repo has no topics.
    counts_svg = (
        _star_icon(W - 108, LANG_Y - 7, P["ghost"]) +
        f'<text x="{W - 92}" y="{LANG_Y + 4}" font-size="11" fill="{P["text_secondary"]}" '
        f'font-family="{SANS}">{stars}</text>' +
        _fork_icon(W - 60, LANG_Y - 7, P["text_muted"]) +
        f'<text x="{W - 44}" y="{LANG_Y + 4}" font-size="11" fill="{P["text_secondary"]}" '
        f'font-family="{SANS}">{forks}</text>')

    topics_svg = ""
    tx = PAD
    for i, topic in enumerate(topics if with_topics else []):
        label = fit_text(topic, TOPIC_MAX_PX, 9)
        tw = text_width(label, 9) + 16
        if tx + tw > W - PAD:
            break
        topics_svg += (
            f'<g class="fade"{_d(0.4 + i * 0.08)}>'
            f'<rect x="{tx:.1f}" y="{TOPIC_Y}" width="{tw:.1f}" height="19" rx="9.5" '
            f'fill="{P["pill"]}" stroke="{P["edge"]}" stroke-width="0.5"/>'
            f'<text x="{tx + tw / 2:.1f}" y="{TOPIC_Y + 13}" text-anchor="middle" font-size="9" '
            f'fill="{P["text_muted"]}" font-family="{SANS}">{safe_text(label)}</text></g>')
        tx += tw + 5

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <defs>
    <linearGradient id="cardEdge{index}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="{P["edge"]}" stop-opacity="0.25"/>
    </linearGradient>
    <linearGradient id="cardTop{index}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.15"/>
      <stop offset="50%" stop-color="{accent}" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="{accent}" stop-opacity="0.15"/>
    </linearGradient>
  </defs>
  <g class="rise">
    {_holo_frame(1, 1, W - 2, H - 2, P["panel"], f"url(#cardEdge{index})", 0.9, None)}
    <g class="breathe" style="animation-duration:{7 + index * 0.6}s;animation-delay:{0.8 + index * 0.3}s">
      <rect x="1" y="1" width="{W-2}" height="2.5" rx="1.25" fill="url(#cardTop{index})"/>
    </g>

    <text x="{PAD}" y="32" font-size="13" font-weight="700" letter-spacing="0.3"
          fill="{P["text_bright"]}" font-family="{MONO}">{name}</text>
    <rect x="{W - PAD - badge_w:.1f}" y="17" width="{badge_w:.1f}" height="19" rx="9.5"
          fill="{P["pill"]}" stroke="{P["edge"]}" stroke-width="0.5"/>
    <text x="{W - PAD - badge_w / 2:.1f}" y="30" text-anchor="middle" font-size="9"
          fill="{P["text_muted"]}" font-family="{SANS}">{safe_text(badge)}</text>

    {desc_svg}
    {lang_svg}
    {counts_svg}
    {topics_svg}
  </g>
</svg>'''

# ============================================================
# SVG GENERATION — Footer
# ============================================================

def generate_footer_svg(config):
    """Closing band: a hairline that breathes, the message, the motto."""
    W, H = 840, 104
    motto = safe_text(fit_text(config.get("motto", ""), W - 220, 10.5))
    message = safe_text(fit_text(config.get("footer_message", ""), W - 200, 13))

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">
  {ANIM_CSS}
  {SCAN_DEFS}
  <defs>
    <!-- userSpaceOnUse: the rule is a zero-height <line>, and a bounding-box
         gradient on one degenerates to nothing. -->
    <linearGradient id="footerLine" gradientUnits="userSpaceOnUse"
                    x1="90" y1="0" x2="{W - 90}" y2="0">
      <stop offset="0%" stop-color="{P["phos"]}" stop-opacity="0"/>
      <stop offset="35%" stop-color="{P["phos"]}" stop-opacity="0.55"/>
      <stop offset="65%" stop-color="{P["ghost"]}" stop-opacity="0.5"/>
      <stop offset="100%" stop-color="{P["ghost"]}" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect width="{W}" height="{H}" fill="transparent"/>
  <g class="breathe" style="animation-duration:7.5s;animation-delay:1.4s">
    <line x1="90" y1="14.5" x2="{W - 90}" y2="14.5" stroke="url(#footerLine)"
          stroke-width="1.4"{_drawn(W - 180, 0.15)}/>
  </g>
  <g transform="translate({W/2 - 90},32)">{ui_icon("heart", 16, P["phos_pale"])}</g>
  <text x="{W/2 + 10}" y="45" text-anchor="middle" font-size="15" font-weight="700"
        fill="{P["text_bright"]}" font-family="{MONO}" letter-spacing="2.2"
        class="rise">THANKS FOR VISITING</text>
  <text x="{W/2}" y="70" text-anchor="middle" font-size="13" fill="{P["phos"]}"
        font-family="{SANS}" class="rise"{_d(0.12)}>{message}</text>
  <text x="{W/2}" y="92" text-anchor="middle" font-size="10.5" font-style="italic"
        fill="{P["text_muted"]}" font-family="{HAND}" class="fade"{_d(0.3)}>
    &quot;{motto}&quot;</text>
</svg>'''

# ============================================================
# README GENERATION
# ============================================================

SECTION_NAMES = ["HERO", "IDENTITY", "ABOUT", "TECHSTACK", "STATS",
                 "ACTIVITY", "CONTRIBUTIONS", "REPOS", "CONNECT", "FOOTER"]

class MarkerError(Exception):
    """README markers are missing, duplicated, or unbalanced."""

def update_section(readme, section, content):
    """Replace content between PROFILE markers in the README.
    Returns (updated_readme, was_found).
    """
    start_marker = f"<!-- PROFILE:{section}:START -->"
    end_marker = f"<!-- PROFILE:{section}:END -->"
    pattern = re.compile(
        re.escape(start_marker) + r".*?" + re.escape(end_marker),
        re.DOTALL
    )
    replacement = f"{start_marker}\n{content}\n{end_marker}"
    if pattern.search(readme):
        return pattern.sub(replacement, readme), True
    else:
        return readme, False

def check_markers(readme):
    """
    Validate PROFILE marker integrity before touching a single byte.

    Raises MarkerError describing exactly what is wrong. The caller aborts on
    it — a corrupted marker must never cause the whole README (including the
    owner's hand-written content outside the markers) to be regenerated.
    """
    problems = []
    found = re.findall(r"<!--\s*PROFILE:([A-Z_]+):(START|END)\s*-->", readme)

    if not found:
        raise MarkerError(
            "README.md exists but contains no <!-- PROFILE:*:START/END --> markers.\n"
            "  Refusing to overwrite it — hand-written content would be destroyed.\n"
            "  Fix: restore the markers, or delete README.md to regenerate from scratch,\n"
            "  or re-run with --init to deliberately replace it."
        )

    seen = Counter(found)
    for section in {s for s, _ in found}:
        starts = seen[(section, "START")]
        ends = seen[(section, "END")]
        if starts != ends:
            problems.append(f"{section}: {starts} START vs {ends} END marker(s)")
        elif starts > 1:
            problems.append(f"{section}: duplicated {starts} times")
        elif starts == 1:
            si = readme.index(f"<!-- PROFILE:{section}:START -->")
            ei = readme.index(f"<!-- PROFILE:{section}:END -->")
            if ei < si:
                problems.append(f"{section}: END marker appears before START")
        if section not in SECTION_NAMES:
            problems.append(f"{section}: unknown section name")

    if problems:
        raise MarkerError(
            "README.md marker block is corrupted:\n    - "
            + "\n    - ".join(sorted(problems))
            + "\n  Refusing to write. Repair the markers and re-run."
        )

def _alt_about(config):
    """Alt text that carries the cards' actual content, not just their name."""
    cards = config.get("cards", {}) or {}
    parts = []
    for key in ("focus", "mindset", "interests_card"):
        card = cards.get(key) or {}
        items = [str(i) for i in (card.get("items") or [])]
        if items:
            parts.append(f'{card.get("title", key.replace("_card", "").title())}: '
                         + ", ".join(items))
    quote = config.get("quote")
    if quote:
        parts.append(f'Quote: {quote}')
    return " · ".join(parts) or "About"

def build_readme(user_data, all_repos, ranked_repos, config, allow_init=False,
                 has_tech_svg=True, has_identity=False, has_activity=False,
                 stats=None, tech_names=None, socials=None, contribution_total=None,
                 activity_alt=""):
    """
    Build the README. Only the marked sections change; everything outside the
    PROFILE markers is preserved byte for byte.

    Every section is an image plus alt text that repeats the same facts in
    words — a screen reader, a text-only client and GitHub's own search all
    see the content, not just "GitHub Stats".

    Raises MarkerError if an existing README's markers are damaged, rather
    than regenerating over the owner's hand-written content.
    """
    username = user_data.get("login", config.get("github_username", ""))
    name = config.get("name", user_data.get("name") or username)
    full_name = user_data.get("name") or name
    stats = stats or {}
    socials = socials or []

    tagline = config.get("tagline", "")
    subtitle = config.get("hero_subtitle", "") or tagline

    # ── Section content ──
    hero = f'''<div align="center">
  <img src="assets/hero-banner.svg" width="100%"
       alt="Hi there, I&#39;m {safe_text(name)}. {safe_text(subtitle)}"/>
</div>'''

    joined = _joined_label(user_data.get("created_at"))
    id_facts = ", ".join(filter(None, [
        f'{fmt_num(user_data.get("public_repos", 0))} public repositories',
        f'{fmt_num(stats.get("total_stars", 0))} stars earned' if stats.get("total_stars") else "",
        str(user_data.get("location") or ""),
        joined,
    ]))
    if has_identity:
        identity = f'''<div align="center">
  <img src="assets/identity-card.svg" width="100%"
       alt="{safe_text(full_name)} (@{safe_text(username)}) — {safe_text(id_facts)}"/>
</div>'''
    else:
        identity = (f'<div align="center">\n\n'
                    f'**{safe_text(full_name)}** &nbsp;·&nbsp; `@{safe_text(username)}` '
                    f'&nbsp;·&nbsp; {safe_text(id_facts)}\n\n</div>')

    about = f'''<div align="center">
  <img src="assets/about-cards.svg" width="100%"
       alt="{safe_text(_alt_about(config))}"/>
</div>'''

    # No detectable languages/topics -> say so, rather than link a missing image
    tech_list = ", ".join(tech_names or [])
    tech = f'''<div align="center">
  <img src="assets/tech-stack.svg" width="100%"
       alt="Tech stack detected from repository languages and topics{": " + safe_text(tech_list) if tech_list else ""}"/>
</div>''' if has_tech_svg else '''<div align="center">

<em>No language or topic data available yet.</em>

</div>'''

    top_langs = ", ".join(lang for lang, _ in (stats.get("top_languages") or [])[:4])
    stats_alt = ", ".join(filter(None, [
        f'{fmt_num(user_data.get("public_repos", 0))} public repositories',
        f'{fmt_num(stats.get("total_stars", 0))} stars earned',
        f'{fmt_num(user_data.get("followers", 0))} followers',
        f'most used languages: {top_langs}' if top_langs else "",
    ]))
    stats_md = f'''<div align="center">
  <img src="assets/stats-card.svg" width="100%"
       alt="GitHub statistics — {safe_text(stats_alt)}"/>
</div>'''

    activity = f'''<div align="center">
  <img src="assets/activity-card.svg" width="100%"
       alt="Public activity over the last twelve months{" — " + safe_text(activity_alt) if activity_alt else ""}"/>
</div>''' if has_activity else ""

    contrib_alt = (f'Contribution calendar — {contribution_total} contributions in the last year'
                   if contribution_total is not None
                   else "Contribution calendar")
    contrib = f'''<div align="center">
  <img src="assets/contribution-graph.svg" width="100%"
       alt="{safe_text(contrib_alt)}"/>
</div>'''

    repos_md = _build_repos_section(ranked_repos, username)
    connect_md = _build_connect_section(socials)

    footer_msg = config.get("footer_message", "") or "Thanks for visiting"
    footer = f'''<div align="center">
  <img src="assets/footer.svg" width="100%"
       alt="Thanks for visiting — {safe_text(footer_msg)}"/>
</div>'''

    sections = {
        "HERO": hero,
        "IDENTITY": identity,
        "ABOUT": about,
        "TECHSTACK": tech,
        "STATS": stats_md,
        "ACTIVITY": activity,
        "CONTRIBUTIONS": contrib,
        "REPOS": repos_md,
        "CONNECT": connect_md,
        "FOOTER": footer,
    }

    # Update in place when a valid README already exists
    existing = README_FILE.read_text(encoding="utf-8") if README_FILE.exists() else ""
    if existing.strip() and not allow_init:
        check_markers(existing)          # raises MarkerError -> caller aborts
        readme = existing
        missing = []
        for section_name, content in sections.items():
            readme, found = update_section(readme, section_name, content)
            if not found:
                missing.append(section_name)
        if missing:
            # Markers validated above, so these are genuinely absent (e.g. a
            # section added by a newer version of this script). Append them.
            log(f"Appending sections not yet present in README: {missing}")
            for section_name in missing:
                readme += (f"\n\n<!-- PROFILE:{section_name}:START -->\n"
                           f"{sections[section_name]}\n"
                           f"<!-- PROFILE:{section_name}:END -->\n")
        return readme

    # Generate fresh README (file absent/empty, or --init)
    blocks = "\n\n".join(
        f"<!-- PROFILE:{key}:START -->\n{sections[key]}\n<!-- PROFILE:{key}:END -->"
        for key in SECTION_NAMES)
    return f"""<!--
  =====================================================
  {name}'s GitHub Profile
  Auto-updated daily via GitHub Actions
  Content between PROFILE markers is auto-generated.
  You may freely edit content outside of markers.
  =====================================================
-->

{blocks}
"""

def _build_repos_section(repos, username):
    """
    Build the featured repositories section.

    Percentage-width images rather than a fixed 380px <table>: a table of two
    380px cells forces ~800px of horizontal scroll on a phone, while 48%-wide
    images reflow to one card per line inside GitHub's narrow mobile column.
    """
    if not repos:
        return ('<div align="center">\n\n'
                '<h3>Featured Repositories</h3>\n\n'
                '<em>No public repositories to feature yet.</em>\n\n'
                '</div>')

    lines = ['<div align="center">', '', '<h3>Featured Repositories</h3>', '']
    for idx, repo in enumerate(repos):
        repo_name = repo.get("name", "")
        repo_url = repo.get("html_url") or f"https://github.com/{username}/{repo_name}"
        facts = ", ".join(filter(None, [
            repo.get("language") or "",
            f'{repo.get("stargazers_count", 0) or 0} stars',
            f'{repo.get("forks_count", 0) or 0} forks',
        ]))
        desc = (repo.get("description") or "").strip()
        alt = safe_text(" — ".join(filter(None, [repo_name, desc, facts])))
        lines.append(
            f'<a href="{safe_text(repo_url)}">'
            f'<img src="assets/repo-card-{idx}.svg" alt="{alt}" width="48%"/></a>')
    lines += ['', '</div>']
    return '\n'.join(lines)

def _build_connect_section(socials):
    """
    Build the connect row from real destinations only.

    Each badge is a link with a text label baked into the image *and* into
    its alt text, so the row is never a line of unlabelled icons.
    """
    if not socials:
        return ''
    links = [
        f'<a href="{safe_text(url)}">'
        f'<img src="assets/social-{key}.svg" height="34" alt="{safe_text(label)}"/></a>'
        for key, label, url in socials
    ]
    return '\n'.join([
        '<div align="center">',
        '',
        '<h3>Connect</h3>',
        '',
        '&nbsp;\n'.join(links),
        '',
        '</div>',
    ])

# ============================================================
# OUTPUT VALIDATION
# ============================================================

def validate_svg(name, content):
    """
    Validate one generated SVG before it is allowed near the assets dir.

    Checks that it is well-formed XML (so a stray '&' in a repo description
    cannot ship a broken image) and that it carries no active content. GitHub
    serves README images through camo into an <img>, where scripts never run —
    but a malformed or script-bearing SVG is a generator bug either way.
    """
    problems = []
    if not content or not content.strip():
        return [f"{name}: empty"]

    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        return [f"{name}: not well-formed XML ({e})"]

    if not root.tag.endswith("svg"):
        problems.append(f"{name}: root element is <{root.tag}>, expected <svg>")
    if root.get("viewBox") is None:
        problems.append(f"{name}: no viewBox — will not scale on mobile")

    banned = ("script", "foreignObject", "iframe", "use", "image", "a")
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in banned:
            problems.append(f"{name}: contains <{tag}>")
        for attr, value in el.attrib.items():
            attr_local = attr.rsplit("}", 1)[-1]
            if attr_local.startswith("on"):
                problems.append(f"{name}: event handler {attr_local}=")
            if attr_local in ("href", "src"):
                problems.append(f"{name}: external reference {attr_local}={value}")
            if "javascript:" in str(value).lower():
                problems.append(f"{name}: javascript: URI in {attr_local}")

    return problems

def validate_readme(readme, expected_assets):
    """Sanity-check generated README content before it replaces the real one."""
    problems = []
    if not readme or len(readme.strip()) < 200:
        problems.append(f"README is suspiciously short ({len(readme.strip())} chars)")

    for section in SECTION_NAMES:
        if readme.count(f"<!-- PROFILE:{section}:START -->") != 1:
            problems.append(f"section {section}: START marker not present exactly once")
        if readme.count(f"<!-- PROFILE:{section}:END -->") != 1:
            problems.append(f"section {section}: END marker not present exactly once")

    for ref in re.findall(r'src="(assets/[^"]+)"', readme):
        if Path(ref).name not in expected_assets:
            problems.append(f"references {ref}, which was not generated this run")

    return problems

# ============================================================
# WRITING
# ============================================================

def cleanup_stale_assets(generated):
    """
    Remove generated SVGs from previous runs that this run did not produce —
    a repo that dropped out of the featured set, or a social link removed
    from the config. Only files this script owns are considered.
    """
    if not ASSETS_DIR.exists():
        return
    for pattern in ("repo-card-*.svg", "social-*.svg"):
        for f in sorted(ASSETS_DIR.glob(pattern)):
            if f.name not in generated:
                f.unlink()
                log(f"Removed stale asset: {f.name}")

def write_if_changed(path, content):
    """Write only when content differs. Returns True if the file changed."""
    if path.exists():
        try:
            if path.read_text(encoding="utf-8") == content:
                return False
        except (UnicodeDecodeError, OSError):
            pass
    path.write_text(content, encoding="utf-8")
    return True

# ============================================================
# MAIN ORCHESTRATOR
# ============================================================

def collect_stats(user_data, repos):
    """Derive every displayed statistic from fetched API data. No constants."""
    sources = [r for r in repos if not r.get("fork")]
    lang_counts = Counter(r["language"] for r in sources if r.get("language"))
    return {
        "owned_count": len(sources),
        "fork_count": sum(1 for r in repos if r.get("fork")),
        "archived_count": sum(1 for r in repos if r.get("archived")),
        # Stars/forks count only the user's own work, not forked upstream repos
        "total_stars": sum(r.get("stargazers_count", 0) or 0 for r in sources),
        "total_forks": sum(r.get("forks_count", 0) or 0 for r in sources),
        "top_languages": lang_counts.most_common(),
    }

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    allow_init = "--init" in argv
    dry_run = "--dry-run" in argv

    print("\nGitHub Profile README Updater")
    print("=" * 50)

    # -- 1. Configuration --
    log_section("Loading Configuration")
    config = load_config()
    username = (os.environ.get("GITHUB_USERNAME")
                or config.get("github_username", "")).strip()
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")

    if not username:
        print("ERROR: No GitHub username found.")
        print("Set GITHUB_USERNAME env var or github_username in profile.config.json")
        return 1

    log(f"Username: {username}")
    log(f"Profile repo must be named: {username}/{username}")
    # Never log the token itself, only whether one is present.
    log(f"Token: {'present' if token else 'absent (public data only, no contribution graph)'}")

    # -- 2. Fetch --
    log_section("Fetching GitHub Data")

    user_data = fetch_user(username, token)
    if not user_data:
        print("\nERROR: Could not fetch user data. README and assets left untouched.")
        return 1
    log(f"User: {user_data.get('name') or username} "
        f"({user_data.get('public_repos', '?')} public repos per API)")

    repos, complete = fetch_all_repos(
        username, token, max_pages=int(config.get("max_repo_pages", 100)))
    if not complete:
        print("\nERROR: Repository list is incomplete (API failure or page cap).")
        print("       Publishing partial data would understate your stats.")
        print("       README and assets left untouched.")
        return 1

    # -- 3. Validate fetched data --
    api_count = user_data.get("public_repos", 0)
    log(f"Pagination check: fetched {len(repos)}, API reports {api_count} public repos")
    if len(repos) < api_count:
        print(f"\nERROR: Fetched {len(repos)} repos but the API reports {api_count}.")
        print("       Pagination appears to have dropped repositories. Aborting.")
        return 1
    if api_count > 0 and not repos:
        print("\nERROR: API reports repositories but none were returned. Aborting.")
        return 1

    stats = collect_stats(user_data, repos)
    log(f"Sources: {stats['owned_count']}, forks: {stats['fork_count']}, "
        f"archived: {stats['archived_count']}")
    log(f"Stars earned: {stats['total_stars']}, forks of own work: {stats['total_forks']}")

    # -- 4. Rank --
    log_section("Ranking Repositories")
    excluded = excluded_repo_names(config, username)
    log(f"Never featured: {sorted(excluded)} (the profile repo is always excluded)")
    ranked = rank_repos(repos, config, username)
    for i, r in enumerate(ranked):
        log(f"  #{i+1}: {r['name']} "
            f"(stars={r.get('stargazers_count', 0)}, "
            f"forks={r.get('forks_count', 0)}, "
            f"{repo_age_days(r)}d since push)")
    if not ranked:
        log("No repositories eligible for featuring")

    # -- 5. Tech stack --
    log_section("Detecting Tech Stack")
    languages_by_repo = fetch_repo_languages(
        [r for r in repos if not r.get("fork")], token)
    tech_stack = detect_tech_stack(repos, config, languages_by_repo)
    for cat, items in tech_stack.items():
        log(f"  {cat}: {', '.join(t['name'] for t in items)}")

    # -- 6. Contributions --
    log_section("Fetching Contributions")
    contribution_data = fetch_contributions(username, token)
    if contribution_data:
        cal = contribution_data.get("contributionCalendar", {})
        log(f"Total contributions: {cal.get('totalContributions', 0)}")
    else:
        log("Unavailable - the graph will say so rather than show invented data")

    # -- 7. Generate --
    log_section("Generating Assets")
    assets = {
        "hero-banner.svg": generate_hero_svg(config),
        "identity-card.svg": generate_identity_svg(user_data, config, stats),
        "about-cards.svg": generate_about_svg(config),
        "stats-card.svg": generate_stats_svg(user_data, stats),
        "activity-card.svg": generate_activity_svg(contribution_data),
        "contribution-graph.svg": generate_contribution_svg(contribution_data),
        "footer.svg": generate_footer_svg(config),
        "tech-stack.svg": generate_tech_svg(tech_stack),
    }
    for name, why in (("tech-stack.svg", "no language or topic data"),
                      ("activity-card.svg", "contribution data unavailable")):
        if assets.get(name) is None:
            del assets[name]
            log(f"Warning: {why} - {name} not generated")

    socials = collect_socials(config, user_data)
    for key, label, url in socials:
        assets[f"social-{key}.svg"] = generate_social_svg(key, label)
    log(f"Connect row: {[k for k, _, _ in socials] or 'no links configured'}")

    # One height for the whole set, so the cards tile evenly
    with_topics = any(r.get("topics") for r in ranked)
    with_desc = any((r.get("description") or "").strip() for r in ranked)
    if not with_desc and ranked:
        log("No featured repository has a description — that row is dropped from the cards")
    for i, repo in enumerate(ranked):
        assets[f"repo-card-{i}.svg"] = generate_repo_card_svg(
            repo, i, with_topics, with_desc)

    tech_names = [t["name"] for cat in ("Languages", "Frameworks", "Databases", "Tools")
                  for t in tech_stack.get(cat, [])]
    calendar = (contribution_data or {}).get("contributionCalendar") or {}
    try:
        readme_content = build_readme(
            user_data, repos, ranked, config, allow_init,
            has_tech_svg="tech-stack.svg" in assets,
            has_identity="identity-card.svg" in assets,
            has_activity="activity-card.svg" in assets,
            stats=stats, tech_names=tech_names, socials=socials,
            contribution_total=calendar.get("totalContributions"),
            activity_alt=activity_summary(contribution_data))
    except MarkerError as e:
        print(f"\nERROR: {e}")
        return 1

    # -- 8. Validate generated output, before anything is written --
    log_section("Validating Generated Output")
    problems = []
    for filename, content in assets.items():
        problems += validate_svg(filename, content)
    problems += validate_readme(readme_content, set(assets))

    if problems:
        print("\nERROR: Generated output failed validation. Nothing was written.")
        for p in problems:
            print(f"  - {p}")
        return 1
    log(f"{len(assets)} SVGs well-formed, no active content, README markers intact")

    if dry_run:
        print("\nDry run - validation passed, nothing written.")
        return 0

    # -- 9. Write --
    log_section("Writing")
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    changed = [name for name, content in assets.items()
               if write_if_changed(ASSETS_DIR / name, content)]
    cleanup_stale_assets(set(assets))

    if write_if_changed(README_FILE, readme_content):
        changed.append("README.md")

    if not changed:
        print("\nNo changes detected. Profile is already up to date.")
        return 0

    print(f"\nProfile updated. {len(changed)} file(s) changed:")
    for name in changed:
        print(f"  - {name}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
