import html
import logging
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import exp, isfinite
from statistics import fmean
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
import streamlit as st
from dotenv import dotenv_values
from streamlit.errors import StreamlitSecretNotFoundError

from collector import (
    NEUTRAL_FRAMING,
    OUTLET_FOCUS,
    content_metrics,
    framing_label,
    score_topic_framing,
    scoring_text,
)
from headlines import generate_factual_headline, plain, unpack_summary
from local_feed import last_collection, load_articles, merge_articles, pending_count
from media_radar import RULES, article_flags, comparison_flags, has_counterpoint, matches_filter
from story_analysis import (
    article_language,
    cluster_stories,
    direction,
    evidence,
    materiality,
    phrase_pattern,
)


APP_DIR = Path(__file__).resolve().parent
LOGGER = logging.getLogger(__name__)
SYNC_FILE = APP_DIR / ".last_synced"
ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")

CHANNELS = [
    "ynet",
    "times_of_israel",
    "arutz_sheva",
    "kan_11",
    "n12",
    "reshet_13",
    "channel_14",
    "i24_15",
    "israel_hayom",
    "globes",
    "davar",
    "kikar_hashabbat",
    "shakuf",
    "the7eye",
]
CHANNEL_GROUPS = {
    "All 14": CHANNELS,
    "TV 11-15": ["kan_11", "n12", "reshet_13", "channel_14", "i24_15"],
    "Mainstream & Right/Left Dailies": ["ynet", "times_of_israel", "arutz_sheva", "israel_hayom", "davar"],
    "Economy & Watchdog": ["globes", "davar", "shakuf", "the7eye"],
    "Haredi": ["kikar_hashabbat"],
}
CHANNEL_LABELS = {
    "ynet": "ynet",
    "times_of_israel": "Times of Israel",
    "arutz_sheva": "Arutz Sheva",
    "kan_11": "Kan 11",
    "n12": "N12",
    "reshet_13": "Reshet 13",
    "channel_14": "Channel 14",
    "i24_15": "i24 / 15",
    "israel_hayom": "Israel Hayom",
    "globes": "Globes",
    "davar": "Davar",
    "kikar_hashabbat": "Kikar HaShabbat",
    "shakuf": "Shakuf",
    "the7eye": "The Seventh Eye",
}
CHANNEL_COLORS = {
    "ynet": "#d71920",
    "times_of_israel": "#2f5f8f",
    "arutz_sheva": "#e57b25",
    "kan_11": "#7c3aed",
    "n12": "#193e8f",
    "reshet_13": "#e11d48",
    "channel_14": "#15396b",
    "i24_15": "#14a3b8",
    "israel_hayom": "#9f1239",
    "globes": "#3f3f46",
    "davar": "#075985",
    "kikar_hashabbat": "#4338ca",
    "shakuf": "#047857",
    "the7eye": "#92400e",
}
TIME_PRESETS = {
    "Morning (06:00–10:00)": (360, 600),
    "Afternoon (10:00–16:00)": (600, 960),
    "Evening (16:00–22:00)": (960, 1320),
    "Last 24h": (0, 1440),
    "Last 3 days": (0, 1440),
    "Last 7 days": (0, 1440),
}
LOOKBACK_PRESETS = {"Last 24h": 1, "Last 3 days": 3, "Last 7 days": 7}
MIXER_CATEGORIES = {
    "security": ("Security", "score_security", "lean_security", "#dc2626"),
    "nationalism": (
        "Nationalism & Identity", "score_nationalism", "lean_nationalism", "#2563eb"
    ),
    "religion_state": (
        "Religion & State", "score_religion_state", "lean_religion_state", "#7c3aed"
    ),
    "money": ("Money", "score_money", "lean_money", "#059669"),
}
DIAL_STOPS = {
    -2: ("Strong Left (-2)", -1.0),
    -1: ("Center-Left (-1)", -0.5),
    0: ("Balanced (0)", 0.0),
    1: ("Center-Right (+1)", 0.5),
    2: ("Strong Right (+2)", 1.0),
}
RELEVANCE_THRESHOLD = 0.05
DEFAULT_DIFF_THRESHOLD = 30
RADAR_TOGGLE = "🔍 מצב הנדסת תודעה (הסדנה)"
RADAR_FILTER_LABELS = {
    "all": "All articles",
    "hide_high": "Hide high-spin articles (3+ flags)",
    **{key: f"{english} · {hebrew}" for key, (hebrew, english, _) in RULES.items()},
}
FRAMING_LABELS = {
    -2: "Left −2", -1: "Center-Left −1", 0: "Neutral 0", 1: "Center-Right +1", 2: "Right +2",
}
ISSUES = {
    "Wrong Topic": "wrong_topic",
    "Wrong Left/Right Lean": "wrong_lean",
    "Incorrect Story Match": "bad_cluster",
}
PROFILES = {
    "Morning Commute": ({"security", "money"}, "Custom", (390, 570)),
    "Policy & Debate": ({"nationalism", "religion_state"}, "Last 24h", (0, 1440)),
    "Calm Mode": ({"money", "religion_state"}, "Last 24h", (0, 1440)),
    "Full Live Feed": (set(MIXER_CATEGORIES), "Last 24h", (0, 1440)),
}

st.set_page_config(page_title="Lean Feed", page_icon="📰", layout="wide", initial_sidebar_state="auto")

st.markdown(
    """
    <style>
      [data-testid="stApp"], [data-testid="stHeader"] { background:#FAFAFA; color:#111827; color-scheme:light; }
      [data-testid="stApp"] *, [data-testid="stApp"] *::before, [data-testid="stApp"] *::after {
        animation:none !important; transition:none !important; scroll-behavior:auto !important;
      }
      .block-container { box-sizing:border-box; max-width:720px; padding:3rem clamp(1rem,3vw,2rem) 3rem; margin-inline:auto; }
      [data-testid="stSidebar"] { border-right:1px solid #E5E7EB; }
      h1.hero-title { color:#111827; font:700 34px/1.12 Georgia,serif; letter-spacing:-.035em; margin:0; padding:0 0 .55rem; border-bottom:1px solid #E5E7EB; }
      .knob-shell { display:flex; align-items:center; gap:.55rem; padding:.1rem 0; }
      .knob { width:30px; height:30px; border-radius:50%; position:relative; background:radial-gradient(circle at 42% 35%,#fff 0,#e2e8f0 55%,#94a3b8 100%); box-shadow:inset 0 0 0 1px rgba(15,23,42,.2); }
      .knob::after { content:""; position:absolute; width:3px; height:6px; border-radius:4px; background:var(--knob-color); left:13.5px; top:2px; transform-origin:1.5px 13px; transform:rotate(var(--knob-angle)); }
      .knob-value { position:absolute; inset:0; display:grid; place-items:center; font-size:1rem; font-weight:850; color:#172033; padding-top:3px; }
      .dial-readout { font-size:.76rem; font-weight:700; }
      .article-card { padding:0; overflow-wrap:anywhere; }
      .topic-kicker { color:#4B5563; font-size:12px; font-weight:650; line-height:1.3; margin-bottom:.28rem; }
      .card-meta { color:#4B5563; display:flex; flex-wrap:wrap; align-items:baseline; column-gap:.55rem; row-gap:.22rem; margin-top:.42rem; font-size:13px; line-height:1.5; }
      .source-line strong { font-weight:700; }
      .radar-score { display:inline-flex; background:#f4ebe0; color:#6b370c; padding:0 .35rem; border-radius:.25rem; }
      .radar-evidence { display:grid; gap:.65rem; font-size:.84rem; }
      .radar-evidence p { margin:.25rem 0; }
      .channel-pill { display:inline-flex; align-items:center; gap:.32rem; font-size:.76rem; font-weight:750; }
      .channel-pill::before { content:""; width:.42rem; height:.42rem; background:var(--outlet-color); border-radius:50%; }
      .time-label { white-space:nowrap; font-variant-numeric:tabular-nums; }
      h2.story-title { padding:0; margin:0; font:inherit; }
      .headline { display:block; color:#111827 !important; text-decoration:none !important; font:700 19px/1.35 Georgia,serif; margin:0; text-align:start; text-wrap:pretty; }
      .headline[dir="rtl"] { font-family:Arial,"Noto Sans Hebrew",sans-serif; }
      .headline:hover { text-decoration:underline !important; text-underline-offset:3px; }
      .headline:focus-visible { outline:2px solid #14746f; outline-offset:4px; border-radius:2px; }
      .lean-pill { display:inline-flex; font-weight:650; padding:0 .32rem; border:1px solid #E5E7EB; border-radius:.25rem; }
      .perspective-pill { color:#6b370c; font-weight:650; }
      .rank-caption { margin:.55rem 0 0; opacity:.82; font-size:.8rem; }
      .framing-spans { font-size:13px; color:#4B5563; }
      .framing-spans q { overflow-wrap:anywhere; }
      .comparison-scroll { overflow-x:auto; }
      .comparison-table { width:100%; border-collapse:collapse; table-layout:fixed; }
      .comparison-table th,.comparison-table td { min-width:13rem; padding:.65rem .75rem; border-bottom:1px solid #E5E7EB; vertical-align:top; overflow-wrap:anywhere; }
      .comparison-table ul { padding-inline-start:1.15rem; margin:.25rem 0; }
      .comparison-table p { margin:.25rem 0; }
      .comparison-table mark { color:#513200; background:#fef3c7; padding:0 .12rem; border-radius:3px; }
      .comparison-table mark.blue { color:#1e3a8a; background:#dbeafe; }
      .comparison-table mark.rose { color:#881337; background:#ffe4e6; }
      .comparison-table mark.green { color:#14532d; background:#dcfce7; }
      .comparison-table .evidence-gap { opacity:.76; font-size:.78rem; }
      .comparison-table th[scope=row] { background:rgba(100,116,139,.08); min-width:10rem; width:10rem; text-align:start; }
      [class*="st-key-story_"] { padding:.66rem 0; border-bottom:1px solid #E5E7EB; }
      [class*="st-key-story_"] [data-testid="stExpander"] details { border:0; border-radius:0; }
      [class*="st-key-story_"] [data-testid="stExpander"] summary { color:#4B5563; padding:.2rem 0; }
      [class*="st-key-story_"] [data-testid="stExpander"] summary p { font-size:13px; }
      [class*="st-key-story_"] [data-testid="stExpander"] summary:focus-visible {
        outline:2px solid #14746f; outline-offset:2px;
      }
      .source-links { margin:.15rem 0; padding-inline-start:1.2rem; font-size:14px; }
      .source-links li + li { margin-top:.45rem; }
      .source-links a { color:#0B635B; margin-inline-start:.25rem; }
      .score-evidence { font-size:14px; line-height:1.45; }
      .score-evidence p { margin:.25rem 0; }
      .score-evidence section { border-top:1px solid #E5E7EB; padding:.45rem 0; }
    </style>
    """,
    unsafe_allow_html=True,
)


class SupabaseQueryError(RuntimeError):
    """A safe, user-facing error returned by the Supabase REST API."""


def setting(name: str) -> str:
    trim = " \t\r\n\"'"
    value = os.getenv(name, "").strip(trim)
    if value:
        return value
    try:
        value = str(st.secrets.get(name) or "").strip(trim)
    except StreamlitSecretNotFoundError:
        value = ""
    return value or (dotenv_values(APP_DIR / ".env").get(name) or "").strip(trim)


def require_setting(name: str) -> str:
    value = setting(name)
    if not value:
        raise SupabaseQueryError(f"Configure {name} in the environment or Streamlit secrets.")
    return value


def supabase_read_connection() -> tuple[str, dict[str, str]]:
    base = require_setting("SUPABASE_URL").rstrip("/")
    try:
        parts = urlsplit(base)
        valid = parts.scheme in {"https", "http"} and parts.hostname and parts.port != 0
    except ValueError:
        valid = False
    if not valid or parts.username is not None or parts.path or parts.query or parts.fragment:
        raise SupabaseQueryError("SUPABASE_URL must be the project origin, without a REST path.")
    key = require_setting("SUPABASE_PUBLISHABLE_KEY")
    if key.startswith("sb_secret_") or not key.isascii() or any(char.isspace() for char in key):
        raise SupabaseQueryError("SUPABASE_PUBLISHABLE_KEY must contain a public Supabase key.")
    headers = {"apikey": key}
    if not key.startswith("sb_publishable_"):
        headers["Authorization"] = f"Bearer {key}"
    return base, headers


@st.cache_data(ttl=60, show_spinner=False)
def load_channel_items(limit: int, channels: tuple[str, ...]) -> list[dict[str, Any]]:
    supabase_url, headers = supabase_read_connection()
    params = {
        "select": "id,title,summary,url,channel_name,published_at",
        "order": "published_at.desc.nullslast,id.asc",
        "channel_name": f"in.({','.join(channels)})",
    }
    rows = []
    try:
        with httpx.Client(headers=headers, timeout=20) as client:
            while len(rows) < limit:
                response = client.get(
                    f"{supabase_url}/rest/v1/channel_items",
                    params={**params, "offset": len(rows), "limit": min(500, limit - len(rows))},
                )
                response.raise_for_status()
                page = response.json()
                if not isinstance(page, list):
                    raise SupabaseQueryError("Supabase returned an unexpected response.")
                if not page:
                    break
                rows.extend(page)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        try:
            data = exc.response.json()
        except ValueError:
            data = {}
        if isinstance(data, dict) and data.get("code") == "42501":
            raise SupabaseQueryError(f"Supabase denied public SELECT on channel_items (HTTP {status}, 42501).") from exc
        raise SupabaseQueryError(f"Supabase rejected the channel_items read (HTTP {status}).") from exc
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise SupabaseQueryError(f"The channel_items request failed ({type(exc).__name__}).") from exc
    return rows


def set_channel_group(selected: list[str]) -> None:
    for channel in CHANNELS:
        st.session_state[f"channel_{channel}"] = channel in selected


def apply_time_preset() -> None:
    preset = st.session_state.get("time_preset")
    if preset in TIME_PRESETS:
        st.session_state["start_minute"], st.session_state["end_minute"] = TIME_PRESETS[preset]


def sync_preset_from_range() -> None:
    current = st.session_state["start_minute"], st.session_state["end_minute"]
    matching = next(
        (
            label
            for label, hours in TIME_PRESETS.items()
            if label not in LOOKBACK_PRESETS and hours == current
        ),
        "Custom",
    )
    st.session_state["time_preset"] = matching


def read_last_synced() -> datetime | None:
    try:
        if collected := last_collection():
            return collected.astimezone(ISRAEL_TZ)
    except sqlite3.Error:
        pass
    try:
        return datetime.fromisoformat(SYNC_FILE.read_text(encoding="utf-8").strip()).astimezone(ISRAEL_TZ)
    except (FileNotFoundError, ValueError, OSError):
        return None


def run_collector() -> tuple[int, str]:
    collector_env = dict(os.environ)
    for name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_COLLECTOR_KEY"):
        if value := setting(name):
            collector_env[name] = value
    try:
        completed = subprocess.run(
            [sys.executable, "-X", "utf8", str(APP_DIR / "collector.py")],
            cwd=APP_DIR,
            env=collector_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        st.cache_data.clear()
        return 1, f"Refresh did not finish ({type(exc).__name__}). Already saved local articles are available."
    output = "\n".join(part.strip() for part in (completed.stdout, completed.stderr) if part.strip())
    if completed.returncode in {0, 2}:
        st.cache_data.clear()
    return completed.returncode, output


def set_all_topics() -> None:
    enabled = bool(st.session_state.get("all_topics"))
    for category in MIXER_CATEGORIES:
        st.session_state[f"topic_{category}"] = enabled
        if enabled and st.session_state[f"topic_weight_{category}"] == 0:
            st.session_state[f"topic_weight_{category}"] = 100
    mixer_changed()


def sync_all_topics() -> None:
    st.session_state["all_topics"] = all(
        st.session_state.get(f"topic_{category}", False) for category in MIXER_CATEGORIES
    )


def dial_markup(label: str, position: int, color: str, active: bool) -> str:
    angle = position * 67.5
    opacity = 1.0 if active else 0.38
    position_label = DIAL_STOPS[position][0]
    return f"""
    <div class="knob-shell" aria-label="{html.escape(label)} · {html.escape(position_label)}" style="opacity:{opacity}">
      <div class="knob" style="--knob-angle:{angle:.1f}deg;--knob-color:{color}">
        <div class="knob-value">{f"{position:+d}" if position else "0"}</div>
      </div>
      <div class="dial-readout">{html.escape(position_label)}</div>
    </div>
    """


def safe_url(value: Any) -> str:
    url = str(value or "").strip()
    try:
        parts = urlsplit(url)
    except ValueError:
        return "#"
    return url if parts.scheme in {"http", "https"} and parts.hostname else "#"


def apply_profile(name: str) -> None:
    topics, time_preset, minute_range = PROFILES[name]
    for topic in MIXER_CATEGORIES:
        st.session_state[f"topic_{topic}"] = topic in topics
        st.session_state[f"topic_weight_{topic}"] = 100 if topic in topics else 0
        st.session_state[f"dial_{topic}"] = 0
    sync_all_topics()
    st.session_state["time_preset"] = time_preset
    st.session_state["start_minute"], st.session_state["end_minute"] = minute_range
    st.session_state["policy_contrast"] = name == "Policy & Debate"
    st.session_state["strict_framing"] = False
    st.session_state["has_directional_dial"] = False
    st.session_state["include_unclassified"] = name == "Full Live Feed"
    st.session_state["sort_mode"] = "Newest"
    if name == "Full Live Feed":
        set_channel_group(CHANNELS)
        st.session_state["language"] = "All"
        st.session_state["sort_mode"] = "Newest"


def finish_contrast() -> None:
    st.session_state["policy_contrast"] = False
    st.session_state["include_unclassified"] = False


def topic_changed(topic: str) -> None:
    if st.session_state[f"topic_{topic}"] and st.session_state[f"topic_weight_{topic}"] == 0:
        st.session_state[f"topic_weight_{topic}"] = 100
    sync_all_topics()
    finish_contrast()
    update_strict_default()


def update_strict_default() -> None:
    directional = any(
        st.session_state.get(f"topic_{topic}")
        and st.session_state.get(f"topic_weight_{topic}")
        and st.session_state.get(f"dial_{topic}")
        for topic in MIXER_CATEGORIES
    )
    if directional != st.session_state.get("has_directional_dial", False):
        st.session_state["strict_framing"] = directional
    st.session_state["has_directional_dial"] = directional


def mixer_changed() -> None:
    finish_contrast()
    update_strict_default()


def minute_label(value: int) -> str:
    return f"{value // 60:02d}:{value % 60:02d}"


def local_timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(ISRAEL_TZ)


def score_value(value: Any) -> float:
    try:
        score = float(value or 0)
        return min(1.0, max(0.0, score)) if isfinite(score) else 0.0
    except (TypeError, ValueError):
        return 0.0


def article_framing(row: dict, topic: str):
    return score_topic_framing(row["_scoring_text"], topic)


def story_framing(members: tuple, topic: str) -> tuple:
    field = MIXER_CATEGORIES[topic][1]
    distinct = {
        row["_scoring_text"]: row
        for row in members if score_value(row[field]) >= RELEVANCE_THRESHOLD
    }
    return tuple(article_framing(row, topic) for row in distinct.values())


def story_coordinate(reports: tuple) -> float:
    return round(fmean(report.coordinate for report in reports), 4) if reports else 0.0


def rank_article(row: dict, weights: dict, targets: dict, leans: dict, strict: bool = False) -> dict | None:
    matches = []
    directional_scores = []
    has_opposing_topic = False
    for topic, weight in weights.items():
        _, score_column, _, _ = MIXER_CATEGORIES[topic]
        relevance = score_value(row.get(score_column))
        if relevance < RELEVANCE_THRESHOLD:
            continue
        lean = leans[topic]
        target = targets[topic]
        if strict and lean * target < 0:
            has_opposing_topic = True
            continue
        alignment = exp(-((lean - target) ** 2) / 0.18)
        contribution = weight * relevance * alignment
        matches.append((contribution, relevance, topic, alignment, lean))
        if target:
            directional_scores.append(contribution)
    if not matches or (has_opposing_topic and not directional_scores):
        return None
    _, relevance, topic, alignment, lean = max(
        matches, key=lambda match: (bool(targets[match[2]]), match)
    )
    return {
        "row": row, "total": sum(match[0] for match in matches),
        "directional_total": sum(directional_scores),
        "topic": topic, "relevance": relevance, "alignment": alignment, "lean": lean,
    }


def channel_pill(channel: str) -> str:
    label = html.escape(CHANNEL_LABELS.get(channel, channel))
    return f'<span class="channel-pill" style="--outlet-color:{CHANNEL_COLORS.get(channel, "#475569")}">{label}</span>'


def isolated(text: str) -> str:
    return f'<bdi dir="{direction(text)}">{html.escape(text)}</bdi>'


def headline_link(row: dict, highlighted_title: str | None = None, *, label: str | None = None) -> str:
    title = row["title"] if label is None else label
    reading_direction = "rtl" if article_language(title) == "he" else "ltr"
    content = highlighted_title if highlighted_title is not None else html.escape(title)
    return (
        f'<a class="headline" href="{html.escape(safe_url(row["url"]), quote=True)}" '
        f'target="_blank" rel="noopener noreferrer" dir="{reading_direction}">'
        f'<bdi dir="{reading_direction}">{content}</bdi></a>'
    )


@lru_cache(maxsize=5000)
def display_headline(original: str, summary: str, lead: tuple[str, ...]) -> tuple[str, bool]:
    generated = generate_factual_headline(original, summary, lead)
    return generated, bool(generated and generated != plain(original).rstrip("."))


def framing_badge(label: str) -> str:
    return "" if label == NEUTRAL_FRAMING else f'<span class="lean-pill">{html.escape(label)}</span>'


def radar_evidence(flags: dict) -> str:
    return "".join(
        f'<p><strong>{isolated(hebrew)}</strong> · {", ".join(isolated(match) for match in flags[key])}</p>'
        for key, (hebrew, _, _) in RULES.items() if key in flags
    )


def cluster_topic(members: tuple) -> str:
    return max(MIXER_CATEGORIES, key=lambda topic: sum(
        score_value(row[MIXER_CATEGORIES[topic][1]]) for row in members
    ))


def coverage_flag(members: tuple) -> dict:
    if not radar_enabled or len({row["channel_name"] for row in members}) < 2:
        return {}
    topic = cluster_topic(members)
    field = MIXER_CATEGORIES[topic][1]
    if any(score_value(row[field]) < RELEVANCE_THRESHOLD for row in members):
        return {}
    labels = {article_framing(row, topic).label for row in members}
    excerpts = [(row["summary"], *row["_lead_text"]) for row in members]
    if (len(labels) == 1 and NEUTRAL_FRAMING not in labels
            and all(any(part.strip() and part.strip() != row["title"].strip() for part in parts)
                    for row, parts in zip(members, excerpts))
            and not any(has_counterpoint(part) for parts in excerpts for part in parts)):
        return {"exclusion": (f"Available excerpts emphasize {labels.pop()}. No counterpoint detected in the excerpts.",)}
    return {}


def row_radar(row: dict) -> dict:
    return article_flags(row["title"], row["summary"], row["_lead_text"], row["url"] or "") if radar_enabled else {}


def story_radar(members: tuple) -> tuple[dict, ...]:
    if not radar_enabled or len(members) < 2:
        return tuple(row_radar(row) for row in members)
    entries = tuple(
        (CHANNEL_LABELS[row["channel_name"]], row["title"], row["summary"], row["_lead_text"])
        for row in members
    )
    return tuple({**row_radar(row), **gaps} for row, gaps in zip(members, comparison_flags(entries)))


def cluster_radar(members: tuple, coverage: dict) -> dict:
    flags = dict(coverage)
    for report in story_radar(members):
        for key, cues in report.items():
            flags[key] = tuple(dict.fromkeys((*flags.get(key, ()), *cues)))
    return flags


def radar_breakdown(members: tuple) -> str:
    coverage = coverage_flag(members)
    items = []
    for row, flags in zip(members, story_radar(members)):
        items.append(
            f'<div>{channel_pill(row["channel_name"])} <span>{len(flags)} article flags</span>'
            f'{radar_evidence(flags)}</div>'
        )
    if coverage:
        items.append(f'<div><strong>Cluster-level cue</strong>{radar_evidence(coverage)}</div>')
    return f'<div class="radar-evidence">{"".join(items)}</div>'


def coverage_framing(members: tuple, topic: str) -> str:
    category, field, _, _ = MIXER_CATEGORIES[topic]
    labels = {}
    for row in members:
        if score_value(row[field]) >= RELEVANCE_THRESHOLD:
            label = article_framing(row, topic).label
            if label != NEUTRAL_FRAMING:
                labels[f'{CHANNEL_LABELS[row["channel_name"]]} · {label}'] = None
    if not labels:
        return ""
    return (
        f'<div class="score-evidence"><strong>Coverage framing · {html.escape(category)}</strong>'
        f'<ul>{"".join(f"<li>{html.escape(label)}</li>" for label in labels)}</ul></div>'
    )


def marked(text: str, terms: list[tuple[str, str]]) -> str:
    matches = [
        (match.start(1), match.end(1), color)
        for term, color in terms if term
        for match in phrase_pattern(term).finditer(text)
    ]
    output, end = [], 0
    for start, stop, color in sorted(matches, key=lambda item: (item[0], -item[1])):
        if start < end:
            continue
        output.extend((html.escape(text[end:start]), f'<mark class="{color}">{isolated(text[start:stop])}</mark>'))
        end = stop
    output.append(html.escape(text[end:]))
    return "".join(output)


def comparison_markup(members: tuple, topic: str, details: tuple, families: set | None = None) -> str:
    category, score_column, _, _ = MIXER_CATEGORIES[topic]

    def group(label, values, color=""):
        if not values:
            return ""
        chips = " ".join(f'<mark class="{color}">{isolated(value)}</mark>' for value in values)
        return f"<p><strong>{html.escape(label)}</strong> · {chips}</p>"

    def or_empty(content):
        return content or '<p class="evidence-gap">No cues detected in this excerpt.</p>'

    headers, identity, naming, phrasing, facts = [], [], [], [], []
    channel_ids = [row["channel_name"] for row in members]
    for index, (row, signals) in enumerate(zip(members, details)):
        peers = [detail for channel, detail in zip(channel_ids, details) if channel != channel_ids[index]]
        generic, explicit = signals["generic_labels"], signals["identity_labels"]
        label_shift = (generic and any(peer["identity_labels"] for peer in peers)) or (
            explicit and any(peer["generic_labels"] for peer in peers)
        )
        identity.append(or_empty(
            ('<p><strong>Different label specificity across outlets</strong></p>' if label_shift else "")
            + group("General labels", generic, "blue")
            + group("Explicit identities", explicit, "rose")
        ))

        titles = []
        for person, (style, mention) in signals["name_treatment"].items():
            other_styles = sorted({
                peer["name_treatment"][person][0] for peer in peers
                if person in peer["name_treatment"] and peer["name_treatment"][person][0] != style
            })
            contrast = f" · Elsewhere: {', '.join(other_styles)}" if other_styles else ""
            titles.append(group(style + contrast, [mention], "blue" if style == "With title" else "rose"))
        word_counts = []
        for (person, speaker), count in signals["quote_weights"].items():
            other_counts = [
                sum(words for (name, _), words in peer["quote_weights"].items() if name == person)
                for peer in peers
            ]
            alternate = f' · Elsewhere: {", ".join(str(n) for n in sorted(set(other_counts)))} words' if other_counts else ""
            word_counts.append(f"<p>{isolated(speaker)} · {count} quoted words{alternate}</p>")
        if signals["unattributed_words"]:
            word_counts.append(f'<p class="evidence-gap">{signals["unattributed_words"]} quoted words without a locally matched speaker</p>')
        naming.append(or_empty(
            "".join(titles or [group("Formal roles", signals["titles"], "blue")])
            + "".join(word_counts)
        ))

        choices = [("Loaded or emotional", signals["loaded"], "rose")]
        for label, (first, second) in signals["framing_pairs"].items():
            choices.extend(((label, first, "rose"), (label, second, "blue")))
        choices.append(("Procedural", signals["procedural"], "green"))
        phrasing.append(or_empty("".join(group(*choice) for choice in choices)))
        highlights = (
            [(term, "blue") for term in generic]
            + [(term, "rose") for term in explicit]
            + [(term, color) for _, terms, color in choices for term in terms]
        )
        headers.append(
            f'<th scope="col" dir="ltr">{channel_pill(row["channel_name"])}'
            f' <span class="time-label">{row["_published_local"]:%d/%m %H:%M %Z}</span>'
            f'<p>{html.escape(category)} · {framing_badge(article_framing(row, topic).label) if score_value(row[score_column]) >= RELEVANCE_THRESHOLD else "Low topic match"}</p>'
            f'{headline_link(row, marked(row["title"], highlights))}</th>'
        )

        differences = []
        for key, mention in signals["facts"].items():
            missing = [
                CHANNEL_LABELS[channel] for channel in dict.fromkeys(channel_ids)
                if channel != row["channel_name"] and not any(
                    key in detail["facts"] for name, detail in zip(channel_ids, details) if name == channel
                )
            ]
            if missing:
                differences.append(
                    f'<li>{key[0]} · <mark>{isolated(mention)}</mark><br>'
                    f'<small>Exact mention absent from {html.escape(", ".join(missing))}</small></li>'
                )
        facts.append(or_empty(
            ("<ul>" + "".join(differences) + "</ul>" if differences else "")
            + group("Anonymous attribution", signals["anonymous"], "rose")
            + group("Named speakers", signals["speakers"], "green")
            + group("Quoted passages", signals["quotes"])
            + group("Other attribution", [value for value in signals["attributions"] if value not in signals["anonymous"]], "blue")
        ))

    sections = (
        ("identity", "Identity & Label Asymmetry", identity),
        ("naming", "Honorifics, Titles & Naming Weight", naming),
        ("framing", "Loaded Verbs & Emotional Framing", phrasing),
        ("facts", "Facts, Numbers & Cited Sources", facts),
    )
    visible_sections = [(title, cells) for family, title, cells in sections if families is None or family in families]
    radar_column = '<th scope="col"><bdi dir="rtl">הנדסת תודעה</bdi><br>Rule Breakdown</th>' if radar_enabled else ""
    radar_cell = (
        f'<td dir="ltr" rowspan="{len(visible_sections)}">{radar_breakdown(members)}</td>'
        if radar_enabled else ""
    )
    body = "".join(
        f'<tr><th scope="row">{html.escape(title)}</th>'
        + "".join(f'<td dir="ltr">{cell}</td>' for cell in cells)
        + (radar_cell if index == 0 else "") + "</tr>"
        for index, (title, cells) in enumerate(visible_sections)
    )
    return (
        f'<div class="comparison-scroll"><table class="comparison-table" dir="ltr" '
        f'aria-label="Editorial differences by outlet" style="min-width:{10 + 13 * len(members) + (14 if radar_enabled else 0)}rem">'
        f'<thead><tr><th scope="col">Editorial choices</th>{"".join(headers)}{radar_column}</tr></thead>'
        f'<tbody>{body}</tbody></table></div>'
    )


def submit_feedback(row: dict, issue_type: str, note: str) -> None:
    base, headers = supabase_read_connection()
    try:
        response = httpx.post(
            f"{base}/rest/v1/item_feedback",
            headers={**headers, "Prefer": "return=minimal"},
            json={
                "item_id": row["id"], "channel_name": row["channel_name"],
                "title": row["title"], "issue_type": issue_type,
                "suggested_note": note.strip() or None,
            },
            timeout=15,
        )
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        if code in {401, 403}:
            raise SupabaseQueryError("Supabase denied this insert. Check the anonymous feedback INSERT policy.") from exc
        raise SupabaseQueryError(f"Supabase rejected the feedback (HTTP {code}).") from exc
    except httpx.HTTPError as exc:
        raise SupabaseQueryError("The feedback request could not be confirmed. Check the connection before retrying.") from exc


def source_articles(members: tuple) -> str:
    items = []
    for member in members:
        title = member["title"]
        link = html.escape(safe_url(member["url"]), quote=True)
        label = html.escape(CHANNEL_LABELS[member["channel_name"]])
        items.append(
            f'<li><strong>{label}</strong>'
            f'<a href="{link}" target="_blank" rel="noopener noreferrer">{isolated(title)}</a></li>'
        )
    return f'<ul class="source-links">{"".join(items)}</ul>'


def framing_preview(reports: tuple, label: str) -> str:
    matches = [match for report in reports for match in report.evidence]
    matches.sort(key=lambda match: (bool(match.negation), match.pole != label))
    spans = list(dict.fromkeys((match.text, bool(match.negation)) for match in matches))[:2]
    if not spans:
        return ""
    quotes = " · ".join(
        f'<q>{isolated(span)}</q>' + (" (negated)" if negated else "") for span, negated in spans
    )
    return f'<span class="framing-spans">{quotes}</span>'


def framing_explanation(members: tuple, topic: str, label: str) -> str:
    category, field, _, _ = MIXER_CATEGORIES[topic]
    prior = article_framing(members[0], topic).source_prior
    content = [
        f'<p><strong>{html.escape(category)} · {html.escape(label)}</strong></p>',
        f'<p>Source prior: {html.escape(prior)}</p>',
    ]
    if len(members) > 1:
        content.append(
            f'<p>The story averages each distinct excerpt with at least {RELEVANCE_THRESHOLD:.0%} topic relevance.</p>'
        )
    for row in members:
        report = article_framing(row, topic)
        source = html.escape(CHANNEL_LABELS[row["channel_name"]])
        outcome = html.escape(report.label) if score_value(row[field]) >= RELEVANCE_THRESHOLD else "Low topic match"
        content.append(f"<section><p><strong>{source} · {outcome}</strong></p>")
        if not report.evidence:
            content.append("<p>No framing phrases matched.</p>")
        for match in report.evidence:
            effect = (
                f' · Neutralized by {isolated(match.negation)}'
                if match.negation else f' · Weight {match.weight:g}'
            )
            content.append(f'<p><q>{isolated(match.text)}</q> · {html.escape(match.pole)}{effect}</p>')
        content.append("</section>")
    return f'<div class="score-evidence">{"".join(content)}</div>'


@st.fragment
def render_story(members: tuple, ranked: dict, badge: str = "", *, view: str = "feed") -> None:
    row, topic = ranked["row"], ranked["topic"]
    headline, rewritten = row["_display_headline"]
    category = MIXER_CATEGORIES[topic][0]
    channels = dict.fromkeys(member["channel_name"] for member in members)
    reports = story_framing(members, topic)
    framing_label_text = framing_label(topic, story_coordinate(reports))
    timestamp = row["_published_local"].strftime("%d %b · %H:%M %Z")
    tag = f'<span class="perspective-pill">{html.escape(badge)}</span>' if badge else ""
    category_html = category if reports else "Unclassified"
    names = " • ".join(html.escape(CHANNEL_LABELS[channel]) for channel in channels)
    sources = f"<strong>Covered by {len(channels)} sources</strong> · {names}" if len(channels) > 1 else names
    indicator = '<span class="auto-headline" title="Headline drawn from article text">Auto-headline</span>' if rewritten else ""
    flags = cluster_radar(members, coverage_flag(members)) if radar_enabled else {}
    radar = f'<span class="radar-score" title="Radar cues found in the available excerpts">Radar · {len(flags)}</span>' if flags else ""
    framing = framing_badge(framing_label_text)
    spans = framing_preview(reports, framing_label_text) if framing else ""
    markup = f"""
        <article class="article-card" dir="ltr">
        <div class="topic-kicker">{html.escape(category_html)}</div>
        <h2 class="story-title">{headline_link(row, label=headline)}</h2>
        <div class="card-meta"><span class="source-line">{sources}</span>
        <time class="time-label" datetime="{row["_published_local"].isoformat()}">{timestamp}</time>
        {framing}{spans}{radar}{tag}{indicator}</div>
        </article>
    """
    story_key = f'{view}_{min(str(member["id"]) for member in members)}'
    card = st.container(key=f"story_{story_key}", gap=None)
    card.html(markup)
    if framing:
        why = card.expander("Why this framing?", key=f"score_{story_key}", on_change="rerun")
        if why.open:
            why.html(framing_explanation(members, topic, framing_label_text))
    panel_label = "Sources & outlet comparison" if len(channels) > 1 else "Source & details"
    panel = card.expander(panel_label, key=f"details_{story_key}", on_change="rerun")
    if panel.open:
        panel.html(source_articles(members))
        if radar_enabled and len(channels) >= 3:
            missing = [CHANNEL_LABELS[channel] for channel in selected_channels
                       if channel in observed_channels and channel not in channels]
            if missing:
                panel.caption("No matching story in the loaded feed · " + " • ".join(missing))
                panel.caption("This comparison uses the selected outlets and time window. Unmatched stories may be covered elsewhere.")
        if len(channels) > 1:
            details, (score, reasons, _) = story_comparison(members)
            if score >= diff_threshold and reasons:
                panel.caption(f"Meaningful editorial differences · {score}/100")
                if coverage := coverage_framing(members, topic):
                    panel.html(coverage)
                panel.html(comparison_markup(members, topic, details, {family for family, _, _ in reasons}))
            else:
                panel.caption(f"Comparison significance · {score}/100. Threshold · {diff_threshold}/100.")
        if row.get("_local_only"):
            panel.caption("Headline source saved on this computer.")
        if flags:
            panel.caption("Radar cues in the available excerpts")
            if len(channels) > 1:
                panel.html(radar_breakdown(members))
            else:
                panel.html(radar_evidence(flags))
        summary = str(row.get("summary") or "").strip()
        lead = row["_lead_text"] or ((summary,) if summary and summary != row["title"].strip() else ())
        if lead:
            panel.html("".join(f'<p dir="{direction(text)}" style="text-align:start">{isolated(text)}</p>' for text in lead))
        else:
            panel.caption("No separate summary in the source feed.")
        if ranked["relevance"]:
            panel.caption(f'Why ranked here · {ranked["relevance"]:.0%} topic match · {ranked["alignment"]:.0%} dial alignment')
        if show_developer_details:
            with panel.expander("Rendered HTML"):
                st.code(markup, language="html")
        synced_members = tuple(member for member in members if not member.get("_local_only"))
        if not synced_members:
            panel.caption("Feedback becomes available after this article syncs to Supabase.")
            return
        if len(synced_members) < len(members):
            panel.caption("Feedback is available for the synced articles in this story.")
        with panel.expander("Flag / Feedback"), st.form(f"feedback_{story_key}", clear_on_submit=True):
            selected = row if row in synced_members else synced_members[0]
            if len(synced_members) > 1:
                selected = st.selectbox(
                    "Article", synced_members, index=synced_members.index(selected),
                    format_func=lambda item: f'{CHANNEL_LABELS[item["channel_name"]]} · {item["title"]}',
                )
            issue = st.selectbox("Issue", list(ISSUES), index=None, placeholder="Choose an issue")
            note = st.text_area("Optional note", max_chars=1000)
            if st.form_submit_button("Send feedback"):
                if issue is None:
                    st.warning("Choose an issue before submitting.")
                else:
                    try:
                        submit_feedback(selected, ISSUES[issue], note)
                    except SupabaseQueryError as exc:
                        st.error(str(exc))
                    else:
                        st.success("Feedback sent.")


for channel in CHANNELS:
    st.session_state.setdefault(f"channel_{channel}", True)
for category in MIXER_CATEGORIES:
    st.session_state.setdefault(f"topic_{category}", True)
    st.session_state.setdefault(f"topic_weight_{category}", 100)
    st.session_state.setdefault(f"dial_{category}", 0)
st.session_state.setdefault("all_topics", True)
st.session_state.setdefault("time_preset", "Last 24h")
st.session_state.setdefault("start_minute", 0)
st.session_state.setdefault("end_minute", 1440)
st.session_state.setdefault("policy_contrast", False)
st.session_state.setdefault("include_unclassified", False)
st.session_state.setdefault("language", "All")
st.session_state.setdefault("strict_framing", False)
st.session_state.setdefault("has_directional_dial", False)
st.session_state.setdefault("show_extreme_preview", False)
st.session_state.setdefault("radar_enabled", True)
st.session_state.setdefault("sort_mode", "Newest")

local_sync_enabled = bool(setting("SUPABASE_COLLECTOR_KEY"))

with st.sidebar:
    st.header("Your mix")
    view = st.radio(
        "View", ["Unified Feed", "Outlet Compare"], horizontal=True, label_visibility="collapsed",
        key="editorial_view",
    )
    if local_sync_enabled:
        if st.button("Refresh sources", key="refresh_sources", type="primary", width="stretch"):
            status = st.empty()
            status.caption("Refreshing sources…")
            st.session_state["refresh_result"] = run_collector()
            status.empty()
        last_collected = read_last_synced()
        if last_collected:
            st.caption(last_collected.strftime("Last collected %d %b at %H:%M %Z"))
        with st.expander("Source sync status"):
            try:
                queued = pending_count()
            except sqlite3.Error:
                st.warning("The local sync queue could not be read.")
            else:
                if queued:
                    st.caption(f"{queued:,} locally saved articles are awaiting upload.")
                if queued:
                    st.caption("Refresh sources retries pending uploads.")
                else:
                    st.caption("All locally saved articles have synced.")
            if result := st.session_state.get("refresh_result"):
                return_code, collector_output = result
                st.caption({0: "Refresh complete.", 2: "Some sources or uploads were unavailable."}.get(
                    return_code, "Refresh could not complete."
                ))
                if collector_output:
                    st.code(collector_output, language="text")
    radar_enabled = st.toggle(RADAR_TOGGLE, key="radar_enabled")
    radar_filter = st.selectbox(
        "Filter by Manipulation Rule",
        options=list(RADAR_FILTER_LABELS), format_func=RADAR_FILTER_LABELS.__getitem__,
        key="radar_filter", disabled=not radar_enabled,
        help="Rule filters match an outlet within the story. Hide high-spin excludes articles with three or more flags.",
    )
    language = st.pills("Language", ["All", "עברית", "English"], key="language") or "All"
    with st.expander("Presets"):
        for name in PROFILES:
            st.button(name, on_click=apply_profile, args=(name,), width="stretch")

    with st.expander("Sources"):
        for label, channels in CHANNEL_GROUPS.items():
            st.button(label, on_click=set_channel_group, args=(channels,), width="stretch")
        for channel in CHANNELS:
            st.checkbox(CHANNEL_LABELS[channel], key=f"channel_{channel}", help=OUTLET_FOCUS.get(channel))

    with st.expander("Time · Asia/Jerusalem"):
        st.pills(
            "Time preset", options=[*TIME_PRESETS, "Custom"], key="time_preset",
            on_change=apply_time_preset, label_visibility="collapsed",
        )
        start_minute = st.selectbox(
            "Start", options=range(0, 1440, 30), format_func=minute_label,
            key="start_minute", on_change=sync_preset_from_range,
        )
        end_minute = st.selectbox(
            "End", options=range(30, 1441, 30), format_func=minute_label,
            key="end_minute", on_change=sync_preset_from_range,
            help="End time is exclusive. A range such as 22:00–06:00 continues across midnight.",
        )

    with st.expander("Topics & dials", expanded=True):
        st.toggle("All Topics", key="all_topics", on_change=set_all_topics)
        st.caption("−2 Left · 0 Balanced · +2 Right")
        topic_weights: dict[str, int] = {}
        dial_positions: dict[str, int] = {}
        for category, (label, _, _, color) in MIXER_CATEGORIES.items():
            active = st.checkbox(label, key=f"topic_{category}", on_change=topic_changed, args=(category,))
            topic_weights[category] = st.slider(
                f"{label} weight", 0, 100, key=f"topic_weight_{category}",
                disabled=not active, on_change=mixer_changed,
            )
            st.html(dial_markup(label, st.session_state[f"dial_{category}"] or 0, color, active))
            dial_positions[category] = st.segmented_control(
                f"{label} framing", options=list(DIAL_STOPS),
                format_func=lambda value: f"{value:+d}" if value else "0",
                key=f"dial_{category}", disabled=not active,
                label_visibility="collapsed", on_change=mixer_changed,
            ) or 0

    perspective_check = st.toggle(
        "Perspective Check", help="Bring up to two opposing takes into the feed when directional dials are set."
    )
    with st.expander("Outlet Compare settings"):
        diff_threshold = st.slider(
            "Minimum diff significance", 1, 100, DEFAULT_DIFF_THRESHOLD, key="min_diff_significance",
            help="On a 100-point scale. The score uses the strongest pair of outlets and counts each kind of difference once.",
        )
        show_low_significance = st.toggle("Show low-significance clusters", key="show_low_significance")
    with st.expander("More feed controls"):
        strict_framing = st.toggle(
            "Strict Framing Match", key="strict_framing",
            help="Hide opposing coverage for directional dials. Perspective Check can still surface opposing picks.",
        )
        st.toggle("Compare −2 vs. +2 preview", key="show_extreme_preview")
        sort_mode = st.selectbox("Sort by", ["Newest", "Best relevance"], key="sort_mode")
        query_limit = st.select_slider("Maximum articles to query", [100, 250, 500, 1_000, 2_500], value=1_000)
        show_developer_details = st.toggle("Developer details", value=False)
    with st.expander("How this mixer works"):
        st.caption("Choose topics, tune the dials, or open Outlet Compare to inspect shared stories.")
        st.caption("Framing comes from matched Hebrew and English phrases. Nearby negation cancels a phrase’s directional weight.")
        st.caption("Source prior: ignored")
        st.caption("The radar checks wording, sourcing, and context visible in the loaded excerpts. A gap marks what the feed could see.")
        st.markdown(
            "[Reuters reporting standards](https://reutersagency.com/about/standards-values/) · "
            "[SPJ ethics](https://www.spj.org/spj-code-of-ethics/) · "
            "[Statistics guidance](https://osr.statisticsauthority.gov.uk/guidance/regulatory-guidance-on-intelligent-transparency/pages/2/)"
        )
        for hebrew, english, explanation in RULES.values():
            st.html(f'<p><strong>{isolated(hebrew)} · {html.escape(english)}</strong><br>{html.escape(explanation)}</p>')

st.html(f'<h1 class="hero-title">{html.escape("Lean Feed" if view == "Unified Feed" else view)}</h1>')
if not radar_enabled:
    radar_filter = "all"
mix_summary = st.sidebar.empty()

selected_channels = tuple(
    channel for channel in CHANNELS if st.session_state.get(f"channel_{channel}")
)
if not selected_channels:
    st.info("Choose at least one outlet under Sources in the sidebar.")
    st.stop()

active_weights = {
    category: topic_weights[category] / 100
    for category in MIXER_CATEGORIES
    if st.session_state.get(f"topic_{category}") and topic_weights[category] > 0
}
local_articles = []
if local_sync_enabled:
    try:
        local_articles = load_articles(query_limit, selected_channels)
    except (sqlite3.Error, ValueError):
        st.sidebar.warning("The local article cache could not be read.")

try:
    remote_articles = load_channel_items(query_limit, selected_channels)
except SupabaseQueryError as exc:
    LOGGER.error("Feed unavailable. %s", exc)
    if not local_articles:
        st.error(str(exc) if local_sync_enabled else "The news feed is temporarily unavailable.")
        st.stop()
    remote_articles = []
    st.sidebar.warning("Supabase is unavailable. Showing the local feed.")

rows = merge_articles(remote_articles, local_articles, query_limit)

days = LOOKBACK_PRESETS.get(st.session_state["time_preset"])
cutoff = datetime.now(timezone.utc) - timedelta(days=days) if days else None
scope = []
for row in rows:
    row["title"] = row["title"] or "Untitled"
    timestamp = local_timestamp(row["published_at"])
    if timestamp is None:
        continue
    minute = timestamp.hour * 60 + timestamp.minute
    if cutoff is not None:
        if timestamp < cutoff:
            continue
    elif start_minute <= end_minute:
        if not start_minute <= minute < end_minute:
            continue
    elif not (minute >= start_minute or minute < end_minute):
        continue
    row["summary"], _, row["_lead_text"] = unpack_summary(row.get("summary"))
    row["_scoring_text"] = scoring_text(row["title"], row["summary"])
    row.update(content_metrics(row["title"], row["summary"]))
    row["_display_headline"] = display_headline(row["title"], row["summary"], row["_lead_text"])
    row["_published_local"] = timestamp
    scope.append(row)

targets = {topic: DIAL_STOPS[dial_positions[topic]][1] for topic in active_weights}


def rank_key(match):
    return match.get("directional_total", 0.0), match["total"], chronological_key(match)


def chronological_key(match):
    return match["row"]["_published_local"].timestamp(), str(match["row"]["id"])


@st.cache_data(ttl=60, max_entries=24, show_spinner=False)
def group_feed(scoped_rows: list) -> list:
    return cluster_stories(scoped_rows)


groups = group_feed(scope)
observed_channels = {row["channel_name"] for row in scope}


def story_id(members):
    return tuple(sorted(str(row["id"]) for row in members))


def unranked(row, topic=None):
    if topic is None:
        topic = max(MIXER_CATEGORIES, key=lambda name: score_value(row[MIXER_CATEGORIES[name][1]]))
    return {"row": row, "topic": topic, "total": 0.0, "alignment": 0.0, "relevance": 0.0}


def can_display(row: dict) -> bool:
    headline = row["_display_headline"][0]
    return bool(headline) and (
        language == "All" or article_language(headline) == ("he" if language == "עברית" else "en")
    )


def rank_groups(weights, dial_targets, strict=False, *, newest=False, include_unclassified=False):
    entries = []
    key = chronological_key if newest else rank_key

    for members in groups:
        matches = []
        leans = {topic: story_coordinate(story_framing(members, topic)) / 2 for topic in weights}
        coverage = coverage_flag(members) if radar_filter != "all" else {}
        reports = story_radar(members) if radar_filter != "all" else ({},) * len(members)
        for row, report in zip(members, reports):
            if not can_display(row):
                continue
            if radar_filter != "all" and not matches_filter({**report, **coverage}, radar_filter):
                continue
            ranked = rank_article(row, weights, dial_targets, leans, strict)
            if ranked:
                matches.append(ranked)
            elif include_unclassified and not strict:
                matches.append(unranked(row))
        if matches:
            entries.append((members, max(matches, key=key), ""))
    return sorted(entries, key=lambda entry: key(entry[1]), reverse=True)


def directional_picks(signed_targets, badge, count, reserved):
    candidates = []
    for members in groups:
        key = story_id(members)
        if key in reserved:
            continue
        coverage = coverage_flag(members) if radar_filter != "all" else {}
        reports = story_radar(members) if radar_filter != "all" else ({},) * len(members)
        leans = {topic: story_coordinate(story_framing(members, topic)) / 2 for topic in signed_targets}
        opposing_weights = {
            topic: active_weights[topic] for topic, target in signed_targets.items()
            if leans[topic] * target > 0
        }
        for row, report in zip(members, reports):
            if not can_display(row):
                continue
            if radar_filter != "all" and not matches_filter({**report, **coverage}, radar_filter):
                continue
            match = rank_article(row, opposing_weights, signed_targets, leans)
            if match:
                candidates.append((key, members, match))
    candidates.sort(key=lambda result: rank_key(result[2]), reverse=True)
    picks = []
    for key, members, match in candidates:
        if key in reserved:
            continue
        reserved.add(key)
        picks.append((members, match, badge))
        if len(picks) == count:
            break
    return picks


def show_mix_summary(count_label: str) -> None:
    mix = " · ".join(
        f'{MIXER_CATEGORIES[topic][0]} {FRAMING_LABELS[dial_positions[topic]]}'
        + (f' at {topic_weights[topic]}%' if topic_weights[topic] != 100 else "")
        for topic in active_weights
    )
    mix_summary.caption(f"{count_label} · {len(selected_channels)} outlets · {language}\n\n{mix or 'No active topics'}")


def render_feed():
    entries = rank_groups(
        active_weights, targets, strict_framing, newest=sort_mode == "Newest",
        include_unclassified=st.session_state["include_unclassified"],
    )
    promoted = set()
    policy_picks = []
    if st.session_state["policy_contrast"]:
        for side, label in ((-1.0, "Policy & Debate · −2"), (1.0, "Policy & Debate · +2")):
            policy_picks.extend(directional_picks(dict.fromkeys(active_weights, side), label, 1, promoted))

    perspective_picks = []
    if perspective_check:
        mirrored = {topic: -target for topic, target in targets.items() if target}
        perspective_picks = directional_picks(mirrored, "Perspective Check", 2, promoted)
        if not mirrored:
            st.sidebar.caption("Perspective Check needs a dial away from Balanced.")
        elif not perspective_picks:
            st.sidebar.caption("No opposing takes under the current filters.")

    feed = policy_picks + [entry for entry in entries if story_id(entry[0]) not in promoted]
    for index, entry in enumerate(perspective_picks):
        feed.insert(min(1 + index * 3, len(feed)), entry)
    if sort_mode == "Newest":
        feed.sort(key=lambda entry: chronological_key(entry[1]), reverse=True)

    show_mix_summary(f"{len(feed)} stories")
    if st.session_state["show_extreme_preview"] and active_weights:
        with st.sidebar.expander("Framing preview", expanded=True):
            for target, label in ((-1.0, "−2 Strong Left"), (1.0, "+2 Strong Right")):
                st.markdown(f"**{label}**")
                picks = directional_picks(dict.fromkeys(active_weights, target), "", 3, set())
                if not picks:
                    st.caption("No coverage with this direction under the current filters.")
                for _, ranked, _ in picks:
                    row = ranked["row"]
                    st.html(headline_link(row, label=row["_display_headline"][0]))
    if not feed:
        st.info(
            "Activate at least one topic with a weight above zero." if not active_weights
            else "No headlines match the current mix. Try a broader time window or adjust the framing or radar filters."
        )
    with st.container(key="headline_list", gap=None):
        for members, ranked, badge in feed:
            render_story(members, ranked, badge)


@st.cache_data(ttl=120, max_entries=200, show_spinner=False)
def compare_evidence(excerpts: tuple) -> tuple:
    details = tuple(evidence(row) for row in excerpts)
    return details, materiality(tuple(zip(excerpts, details)))


def story_comparison(members: tuple) -> tuple:
    excerpts = tuple({field: row.get(field) for field in ("title", "summary", "channel_name")} for row in members)
    return compare_evidence(excerpts)


def render_outlet_compare():
    comparisons = []
    for members in groups:
        outlet_count = len({row["channel_name"] for row in members})
        if outlet_count < 2:
            continue
        if radar_filter != "all":
            coverage = coverage_flag(members)
            matches = [matches_filter({**report, **coverage}, radar_filter) for report in story_radar(members)]
            if not (all(matches) if radar_filter == "hide_high" else any(matches)):
                continue
        topic = cluster_topic(members)
        score_column = MIXER_CATEGORIES[topic][1]
        labels = {report.label for report in story_framing(members, topic)} - {NEUTRAL_FRAMING}
        candidates = [row for row in members if can_display(row)]
        if not candidates:
            continue
        lead = max(candidates, key=lambda row: (score_value(row[score_column]), row["_published_local"]))
        _, (score, reasons, _) = story_comparison(members)
        comparisons.append((score, outlet_count, len(labels), lead, members, topic, bool(reasons)))
    comparisons.sort(key=lambda entry: (*entry[:3], entry[3]["_published_local"]), reverse=True)
    visible = [entry for entry in comparisons if entry[0] >= diff_threshold and entry[-1]]
    low = [entry for entry in comparisons if entry[0] < diff_threshold or not entry[-1]]
    show_mix_summary(f"{len(visible)} material · {len(low)} below threshold")
    if not comparisons:
        st.info("No multi-outlet clusters match the current time, channel, language and radar filters.")
    elif not visible:
        st.info(f"No clusters reach {diff_threshold}/100. Adjust the threshold in Outlet Compare settings.")
    with st.container(gap=None):
        for score, _, _, lead, members, topic, _ in visible:
            render_story(members, unranked(lead, topic), f"Diff {score}/100", view="compare")

    if show_low_significance and low:
        st.caption(f"Below threshold ({len(low)})")
        with st.container(gap=None):
            for score, _, _, lead, members, topic, _ in low:
                render_story(members, unranked(lead, topic), f"Diff {score}/100", view="low_compare")


if view == "Unified Feed":
    render_feed()
else:
    render_outlet_compare()

