import asyncio
from collections import defaultdict
from collections.abc import Sequence
import hashlib
import html
import json
import os
import re
import sys
import traceback
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from math import isfinite
from typing import Any, Awaitable, Callable
from urllib.parse import urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import feedparser
import httpx
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from dotenv import load_dotenv

from headlines import (
    extract_lead,
    generate_factual_headline,
    needs_lead,
    pack_summary,
    unpack_summary,
)
from local_feed import mark_synced, pending_articles, save_articles
from story_analysis import OUTLETS, phrase_pattern


ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/rss+xml, application/xml, application/json, text/html;q=0.9, */*;q=0.8",
    "Accept-Language": "he-IL,he;q=0.9,en;q=0.7",
}
MAX_ITEMS_PER_CHANNEL = 60
LEAD_CONCURRENCY = 12
LEAD_TIMEOUT = 3.0
MAX_HTML_BYTES = 1_200_000
ARTICLE_HOSTS = {
    "ynet": ("ynet.co.il", "ynetnews.com"),
    "times_of_israel": ("timesofisrael.com",),
    "arutz_sheva": ("israelnationalnews.com", "inn.co.il"),
    "kan_11": ("kan.org.il",),
    "n12": ("mako.co.il", "n12.co.il"),
    "reshet_13": ("13tv.co.il", "13news.co.il"),
    "channel_14": ("c14.co.il", "now14.co.il"),
    "i24_15": ("i24news.tv", "i24news.co.il"),
    "israel_hayom": ("israelhayom.co.il",),
    "globes": ("globes.co.il",),
    "davar": ("davar1.co.il",),
    "kikar_hashabbat": ("kikar.co.il",),
    "shakuf": ("shakuf.co.il",),
    "the7eye": ("the7eye.org.il",),
}
VIDEO_SOURCES = {"times_of_israel", "reshet_13", "i24_15"}

RSS_CHANNELS = {
    "ynet": "https://www.ynet.co.il/Integration/StoryRss1854.xml",
    "times_of_israel": "https://www.timesofisrael.com/feed/",
    "arutz_sheva": "https://www.israelnationalnews.com/Rss.aspx",
    "n12": "https://rcs.mako.co.il/rss/news-israel.xml",
    "channel_14": "https://www.c14.co.il/feed/",
    "israel_hayom": "https://www.israelhayom.co.il/rss.xml",
    "globes": "https://www.globes.co.il/webservice/rss/rssfeeder.asmx/FeederNode?iID=2",
    "davar": "https://www.davar1.co.il/feed/",
    "kikar_hashabbat": "https://a.kikar.co.il/v1/rss/articles/latest/rss2",
    "shakuf": "https://shakuf.co.il/feed",
    "the7eye": "https://www.the7eye.org.il/feed",
}

GOOGLE_NEWS_FALLBACKS = {
    "channel_14": "https://news.google.com/rss/search?q=site:c14.co.il&hl=he&gl=IL&ceid=IL:he",
    "israel_hayom": "https://news.google.com/rss/search?q=site:israelhayom.co.il&hl=he&gl=IL&ceid=IL:he",
    "davar": "https://news.google.com/rss/search?q=site:davar1.co.il&hl=he&gl=IL&ceid=IL:he",
    "the7eye": "https://news.google.com/rss/search?q=site:the7eye.org.il&hl=he&gl=IL&ceid=IL:he",
}

SCORE_KEYWORDS: dict[str, dict[str, float]] = {
    "score_security": {
        "idf": 2.0, "israel defense forces": 3.0, "gaza": 2.0, "lebanon": 1.5,
        "hezbollah": 2.5, "iran": 2.0, "houthis": 2.5, "missile": 1.5,
        "missiles": 1.5, "hostage": 2.5, "hostages": 2.5, "ceasefire": 2.5,
        "terror": 2.0, "terrorist": 2.0, "defense": 1.0, "shin bet": 2.5,
        "mossad": 2.5, "צה\"ל": 2.0, "צה״ל": 2.0, "עזה": 2.0, "לבנון": 1.5,
        "חמאס": 2.5, "חיזבאללה": 2.5, "איראן": 2.0, "חות'ים": 2.5,
        "ביטחון": 1.5, "חטוף": 2.5, "חטופים": 2.5, "הפסקת אש": 2.5,
        "פיקוד העורף": 3.0, "טיל": 1.5, "טילים": 1.5, "ירי": 1.0,
        "טרור": 2.0, "מחבל": 2.0, "שב\"כ": 2.5, "שב״כ": 2.5, "מוסד": 2.5,
    },
    "score_nationalism": {
        "sovereignty": 2.5, "settlement": 2.0, "settlements": 2.0,
        "judicial reform": 3.0, "zionism": 2.5, "zionist": 2.0,
        "basic law": 2.5, "basic laws": 2.5, "annexation": 2.5,
        "diaspora": 1.5, "immigration": 1.5, "supreme court": 2.5,
        "judea and samaria": 3.0, "national identity": 2.5,
        "ריבונות": 2.5, "התיישבות": 2.0, "התנחלות": 2.0, "זהות": 1.5,
        "ציונות": 2.5, "ציוני": 2.0, "בג\"ץ": 2.5, "בג״ץ": 2.5,
        "רפורמה": 2.0, "רפורמה משפטית": 3.0, "חוק יסוד": 2.5,
        "סיפוח": 2.5, "עלייה": 1.5, "לאום": 2.0, "יהודה ושומרון": 3.0,
        "בית המשפט העליון": 2.5,
    },
    "score_religion_state": {
        "haredi draft": 3.0, "ultra-orthodox draft": 3.0, "rabbinate": 2.5,
        "shabbat": 2.0, "sabbath": 2.0, "kashrut": 2.0, "kosher": 1.5,
        "conversion": 2.0, "western wall": 2.5, "yeshiva funding": 3.0,
        "civil marriage": 3.0, "religion and state": 3.0,
        "חרדים": 2.0, "חרדי": 2.0, "גיוס חרדים": 3.0, "גיוס": 1.0,
        "רבנות": 2.5, "שבת": 2.0, "כשרות": 2.0, "גיור": 2.0,
        "הכותל": 2.5, "דת ומדינה": 3.0, "ישיבה": 1.5, "ישיבות": 1.5,
        "תקציב הישיבות": 3.0, "נישואים אזרחיים": 3.0,
        "תחבורה ציבורית בשבת": 3.5,
    },
    "score_money": {
        "shekel": 1.5, "bank of israel": 3.0, "interest rate": 2.5,
        "inflation": 2.5, "budget": 1.5, "tax": 1.5, "taxes": 1.5,
        "cost of living": 3.0, "startup exit": 2.5, "tech exit": 2.5,
        "housing prices": 2.5, "real estate": 2.0, "strike": 1.5,
        "economy": 1.5, "economic": 1.5, "high-tech": 2.0, "startup": 1.5,
        "שקל": 1.5, "בנק ישראל": 3.0, "ריבית": 2.5, "אינפלציה": 2.5,
        "תקציב": 1.5, "מס": 1.0, "מסים": 1.5, "יוקר המחיה": 3.0,
        "מחירי הדיור": 2.5, "נדל\"ן": 2.0, "נדל״ן": 2.0,
        "הייטק": 2.0, "סטארטאפ": 1.5, "אקזיט": 2.5, "שביתה": 1.5,
        "כלכלה": 1.5, "כלכלי": 1.5,
    },
}
SCORE_SATURATION = 8.0

OUTLET_FOCUS = {
    "israel_hayom": "center-right",
    "globes": "economy / free-market",
    "davar": "labor / social-democratic",
    "kikar_hashabbat": "Haredi / Religion & State",
    "shakuf": "investigations / accountability",
    "the7eye": "media criticism",
}

TOPIC_FRAMING_LEXICON: dict[str, dict[str, dict[str, float]]] = {
    "security": {
        "De-escalation & Diplomacy": {
            "diplomacy": 1.5, "diplomatic solution": 2.5, "ceasefire": 2.0,
            "hostage deal": 2.5, "prisoner exchange": 2.0, "negotiations": 1.5,
            "de-escalation": 2.0, "humanitarian aid": 1.5, "political solution": 2.5,
            "דיפלומטיה": 1.5, "פתרון מדיני": 2.5, "הפסקת אש": 2.0,
            "עסקת חטופים": 2.5, "עסקה להשבת החטופים": 2.5, "משא ומתן": 1.5,
            "מו\"מ": 1.5, "סיוע הומניטרי": 1.5,
            "ceasefire talks": 2.0, "diplomatic breakthrough": 2.5,
            "הסדרה מדינית": 2.5, "הרגעת המתיחות": 2.0,
        },
        "Offensive & Deterrence": {
            "military pressure": 2.5, "deterrence": 2.0, "decisive victory": 3.0,
            "total victory": 3.0, "eliminate hamas": 2.5, "destroy hamas": 2.5,
            "strike iran": 2.0, "military solution": 2.0, "use of force": 1.5,
            "לחץ צבאי": 2.5, "הרתעה": 2.0, "ניצחון מוחלט": 3.0,
            "ניצחון מכריע": 3.0, "חיסול חמאס": 2.5, "מיטוט חמאס": 2.5,
            "תקיפה באיראן": 2.0, "military deterrence": 2.0, "preemptive strike": 2.5,
            "targeted strike": 2.0, "סיכול ממוקד": 2.0, "המשך הלחימה": 2.0,
        },
    },
    "nationalism": {
        "Civic & Pluralist": {
            "civic equality": 2.5, "equal citizenship": 2.5, "minority rights": 2.0,
            "checks and balances": 2.5, "judicial independence": 2.5,
            "supreme court oversight": 2.5, "rule of law": 2.0, "liberal democracy": 2.0,
            "שוויון אזרחי": 2.5, "אזרחות שווה": 2.5, "זכויות מיעוטים": 2.0,
            "בלמים ואיזונים": 2.5, "עצמאות מערכת המשפט": 2.5,
            "ביקורת שיפוטית": 2.5, "שלטון החוק": 2.0, "דמוקרטיה ליברלית": 2.0,
            "constitutional safeguards": 2.5, "shared citizenship": 2.0,
            "דמוקרטיה פלורליסטית": 2.5, "אזרחות משותפת": 2.0,
        },
        "National Sovereignty": {
            "sovereignty": 2.5, "settlement expansion": 2.5, "restore governance": 2.0,
            "judicial reform": 2.5, "jewish state": 2.0, "national camp": 2.0,
            "annexation": 2.5, "judea and samaria": 2.5,
            "ריבונות": 2.5, "הרחבת ההתיישבות": 2.5, "משילות": 2.0,
            "רפורמה משפטית": 2.5, "מדינה יהודית": 2.0, "המחנה הלאומי": 2.0,
            "סיפוח": 2.5, "יהודה ושומרון": 2.5,
            "apply sovereignty": 2.5, "החלת ריבונות": 2.5,
        },
    },
    "religion_state": {
        "Separation & Civic Access": {
            "separation of religion and state": 3.0, "universal draft": 2.5,
            "public transport on shabbat": 3.0, "civil marriage": 2.5,
            "religious pluralism": 2.0, "freedom of religion": 2.0, "core curriculum": 2.0,
            "הפרדת דת ומדינה": 3.0, "גיוס לכולם": 2.5, "שוויון בנטל": 2.5,
            "תחבורה ציבורית בשבת": 3.0, "נישואים אזרחיים": 2.5,
            "פלורליזם דתי": 2.0, "חופש דת": 2.0, "לימודי ליבה": 2.0,
            "end draft exemptions": 2.5, "equal military service": 2.5, "שירות שווה": 2.5,
        },
        "Halakhic & Tradition": {
            "religious status quo": 2.5, "torah world": 2.5, "jewish public character": 3.0,
            "yeshiva funding": 2.0, "preserve shabbat": 2.5, "chief rabbinate": 2.0,
            "סטטוס קוו": 2.5, "עולם התורה": 2.5, "צביון יהודי": 3.0,
            "תקציב הישיבות": 2.0, "שמירת שבת": 2.5, "הרבנות הראשית": 2.0,
            "תורתו אומנותו": 2.5,
            "protect torah study": 2.5, "halakhic standards": 2.0, "לומדי התורה": 2.0,
            "שמירה על הצביון היהודי": 3.0, "שמירה על ההלכה": 2.0,
        },
    },
    "money": {
        "Welfare & Redistribution": {
            "welfare state": 2.5, "labor unions": 2.0, "trade unions": 2.0,
            "public spending": 2.0, "wealth tax": 2.5, "minimum wage": 2.0,
            "workers' rights": 2.0, "workers rights": 2.0, "public housing": 2.0,
            "מדינת רווחה": 2.5, "איגודי עובדים": 2.0, "הסתדרות": 2.0,
            "הוצאה ציבורית": 2.0, "מס עושר": 2.5, "שכר מינימום": 2.0,
            "זכויות עובדים": 2.0, "דיור ציבורי": 2.0,
            "expand social services": 2.5, "income redistribution": 2.5,
            "הגדלת תקציב הרווחה": 2.5, "חלוקה מחדש של ההכנסות": 2.5,
        },
        "Market & Fiscal Discipline": {
            "free market": 2.5, "tax cuts": 2.5, "deregulation": 2.5,
            "privatization": 2.0, "free competition": 2.0, "reduce regulation": 2.5,
            "fiscal restraint": 2.0, "small government": 2.0,
            "שוק חופשי": 2.5, "הפחתת מסים": 2.5, "קיצוץ מסים": 2.5,
            "דה רגולציה": 2.5, "הפרטה": 2.0, "תחרות חופשית": 2.0,
            "הפחתת רגולציה": 2.5, "ריסון תקציבי": 2.0, "ממשלה קטנה": 2.0,
            "fiscal discipline": 2.5, "cut red tape": 2.5, "משמעת תקציבית": 2.5,
        },
    },
}


@dataclass
class ChannelResult:
    channel: str
    fetched: int = 0
    upserted: int = 0
    saved_locally: int = 0
    error: str | None = None
    fallback: str | None = None


def clean_text(value: Any, limit: int) -> str:
    text = article_text_without_markup(html.unescape(str(value or "")))
    text = re.sub(r"\s+", " ", BYLINE_PATTERN.sub("\n", text)).strip()
    return text[:limit]


def canonical_url(value: str) -> str:
    parts = urlsplit(value.strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, parts.query, ""))


def unique_fallback_url(base: str, title: str, published_at: str) -> str:
    digest = hashlib.sha256(f"{title}|{published_at}".encode("utf-8")).hexdigest()[:20]
    return f"{base.rstrip('/')}#item-{digest}"


def utc_iso(value: Any) -> str:
    if isinstance(value, datetime):
        parsed = value
    elif value:
        parsed = date_parser.parse(str(value))
    else:
        parsed = datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ISRAEL_TZ)
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


SOURCE_NAMES = (
    *ARTICLE_HOSTS, *OUTLETS, "the times of israel", "i24news he", "i24 news he",
    "i24", "now14", "ynetnews", "haaretz", "הארץ", "ישראל היום", "כיכר שבת",
    "ערוץ 11", "ערוץ 12", "ערוץ 13", "ערוץ 15",
)
SOURCE_PATTERN = re.compile(
    r"(?<!\w)@?(?:" + "|".join(
        r"[\s_־-]+".join(re.escape(part) for part in re.split(r"[\s_־-]+", name))
        for name in sorted(set(SOURCE_NAMES), key=lambda name: (-len(name), name))
    ) + r")(?!\w)",
    re.IGNORECASE,
)
URL_PATTERN = re.compile(
    r"(?:https?://|www\.)[^\s<>\"|]+|"
    r"(?<![\w@])(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s<>\"|]*)?(?![\w@])",
    re.IGNORECASE,
)
BYLINE_PATTERN = re.compile(
    r"(?:^|[|\n•]|[—–]\s+|\s+-\s+)\s*"
    r"(?:(?i:written by|reported by|byline|reporter|author)(?:\s*[:：]\s*|\s+)|"
    r"(?i:by)\s+(?=[A-Z])|(?:כתבה מאת|מאת|כתב(?:ת|/ת)?|דיווח(?:ה)?)(?:\s*[:：]\s*|\s+))"
    r"[^\n|•:;—–.!?]{2,80}?(?=\s*(?:[:：|•—–]|\n|$)|\s+-\s+)"
    r"(?:\s*[:：|•—–]|\s+-\s+)?",
    re.MULTILINE,
)
HANDLE_PATTERN = re.compile(r"(?<!\w)@[\w.]+")
CLAUSE_BREAK = re.compile(
    r"([.!?…,:;|\n—–]+|(?<!\w)(?:but|however|אבל|אולם|אך|אלא)(?!\w))", re.I
)
NEGATION_PATTERN = re.compile(
    r"(?<!\w)(?:(?:"
    r"not(?!\s+(?:only|just|merely)\b)|no(?!\s+(?:doubt|wonder)\b)|"
    r"without|lack(?:s|ed|ing)?\s+of|lack(?:s|ed|ing)?|avoid(?:s|ed|ing)?|"
    r"\w+n['’]t|rules?\s+out|reject(?:s|ed|ing)?|"
    r"[ובש]{0,2}(?:לא(?!\s+רק\b)|אין|אינו|אינה|אינם|אינן|בלי|ללא)"
    r")(?!\w)|[ובש]{0,2}(?:הימנעות|נמנע[הו]?|נמנעים)\s+מ)",
    re.IGNORECASE,
)
WORD_PATTERN = re.compile(r"(?u)\b[^\W_]+\b")
NEUTRAL_FRAMING = "Neutral / Unclassified"
NEGATION_WINDOW = 4
MIN_DIRECTIONAL_WEIGHT = 4.0


@lru_cache(maxsize=12000)
def article_text_without_markup(text: str) -> str:
    if not re.search(r"</?[a-z][^>]*>", text, re.IGNORECASE):
        return text
    document = BeautifulSoup(text, "html.parser")
    for element in document.select(
        "script, style, [rel~=author], [itemprop=author], .byline, .author, .author-name, .article-author, .reporter"
    ):
        if element.parent is not None:
            element.decompose()
    for line_break in document.select("br"):
        line_break.replace_with("\n")
    return document.get_text(" ", strip=False)


@lru_cache(maxsize=12000)
def sanitize_for_scoring(text: str) -> str:
    """Remove publication metadata while preserving punctuation and clause boundaries."""
    text = article_text_without_markup(html.unescape(text))
    text = unicodedata.normalize("NFKC", text)
    text = "".join(char for char in text if unicodedata.category(char) not in {"Cf", "Mn"})
    text = text.translate(str.maketrans({"״": '"', "׳": "'", "’": "'", "\r": "\n"}))
    text = URL_PATTERN.sub("\n", text)
    text = BYLINE_PATTERN.sub("\n", text)
    text = SOURCE_PATTERN.sub("\n", text)
    text = HANDLE_PATTERN.sub("\n", text)
    lines = (re.sub(r"[^\S\n]+", " ", line).strip(" \t|•:–—-") for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def scoring_text(title: str, summary: str) -> str:
    """Keep title and excerpt distinct so negation cannot spill between fields."""
    return "\n".join(dict.fromkeys(filter(None, map(sanitize_for_scoring, (title, summary)))))


@dataclass(frozen=True)
class FramingEvidence:
    text: str
    start: int
    end: int
    pole: str
    weight: float
    contribution: float
    negation: str = ""


@dataclass(frozen=True)
class FramingScore:
    label: str
    coordinate: float
    evidence: tuple[FramingEvidence, ...]
    source_prior: str = "ignored"


def framing_label(topic: str, coordinate: float) -> str:
    negative, positive = TOPIC_FRAMING_LEXICON[topic]
    if coordinate == 0:
        return NEUTRAL_FRAMING
    return negative if coordinate < 0 else positive


def preceding_negation(prefix: str) -> str:
    matches = tuple(NEGATION_PATTERN.finditer(prefix))
    if not matches:
        return ""
    match = matches[-1]
    return match.group() if len(WORD_PATTERN.findall(prefix[match.end():])) <= NEGATION_WINDOW else ""


@lru_cache(maxsize=16000)
def _score_topic_framing(text: str, topic: str) -> FramingScore:
    lexicon = TOPIC_FRAMING_LEXICON[topic]
    matched = []
    counts = defaultdict(int)
    offset = 0
    for index, clause in enumerate(CLAUSE_BREAK.split(text)):
        if index % 2 == 0:
            candidates = [
                (match.start(1), match.end(1), phrase, pole, weight, sign)
                for sign, (pole, phrases) in zip((-1, 1), lexicon.items())
                for phrase, weight in phrases.items()
                for match in phrase_pattern(phrase).finditer(clause)
            ]
            selected = []
            for candidate in sorted(candidates, key=lambda found: (found[0], found[0] - found[1])):
                start, end, phrase, pole, weight, sign = candidate
                if selected and start < selected[-1][1]:
                    continue
                selected.append(candidate)
                negation = preceding_negation(clause[:start])
                if not negation:
                    if counts[phrase] >= 2:
                        continue
                    counts[phrase] += 1
                matched.append(FramingEvidence(
                    clause[start:end], offset + start, offset + end,
                    pole, weight, 0.0 if negation else sign * weight, negation,
                ))
        offset += len(clause)

    net_weight = sum(item.contribution for item in matched)
    total_weight = sum(abs(item.contribution) for item in matched)
    coordinate = round(2 * net_weight / max(total_weight, MIN_DIRECTIONAL_WEIGHT), 4)
    return FramingScore(framing_label(topic, coordinate), coordinate, tuple(matched))


def score_topic_framing(text: str, topic: str) -> FramingScore:
    """Score bilingual phrases from the article alone. Spans index the sanitized text."""
    return _score_topic_framing(sanitize_for_scoring(text), topic)


def content_metrics(title: str, summary: str) -> dict[str, float]:
    """Compute relevance and maintain the stored −1..1 alignment format."""
    text = scoring_text(title, summary)
    metrics = {}
    for column, phrases in SCORE_KEYWORDS.items():
        topic = column.removeprefix("score_")
        framing = _score_topic_framing(text, topic)
        topic_weight = sum(
            weight * min(2, len(phrase_pattern(phrase).findall(text)))
            for phrase, weight in phrases.items()
        )
        framing_weight = sum(match.weight for match in framing.evidence)
        metrics[column] = round(min((topic_weight + 0.5 * framing_weight) / SCORE_SATURATION, 1.0), 4)
        metrics[f"lean_{topic}"] = framing.coordinate / 2
    return metrics


def normalize_item(channel: str, raw: dict[str, Any], base_url: str) -> dict[str, Any] | None:
    title = clean_text(raw.get("title"), 500)
    if not title:
        return None
    summary = clean_text(raw.get("summary") or raw.get("description") or title, 2_000)
    published_at = utc_iso(raw.get("published_at") or raw.get("published") or raw.get("updated"))
    url = canonical_url(str(raw.get("url") or raw.get("link") or ""))
    if not url.startswith(("http://", "https://")):
        url = unique_fallback_url(base_url, title, published_at)
    return {
        "channel_name": channel,
        "title": title,
        "summary": summary,
        "url": url,
        "published_at": published_at,
        **content_metrics(title, summary),
    }


def normalize_many(channel: str, rows: list[dict[str, Any]], base_url: str) -> list[dict[str, Any]]:
    deduped: dict[str, dict[str, Any]] = {}
    for raw in rows:
        try:
            item = normalize_item(channel, raw, base_url)
        except (TypeError, ValueError, OverflowError):
            continue
        if item:
            deduped[item["url"]] = item
    return list(deduped.values())[:MAX_ITEMS_PER_CHANNEL]


def article_url_allowed(url: str, channel: str) -> bool:
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or parts.port not in (None, 443) or parts.username or parts.password:
            return False
    except ValueError:
        return False
    # Feed URLs are external input. Only contact the known outlet's domains,
    # and recheck each redirect. Synthetic listing-page links have no article body.
    if not parts.path.strip("/") or parts.fragment.startswith("item-"):
        return False
    allowed = ARTICLE_HOSTS.get(channel, ())
    if channel in VIDEO_SOURCES:
        allowed += ("youtube.com", "youtu.be")
    return any(host == root or host.endswith("." + root) for root in allowed)


async def fetch_article_lead(
    client: httpx.AsyncClient, url: str, channel: str, semaphore: asyncio.Semaphore
) -> tuple[str, ...]:
    if not article_url_allowed(url, channel):
        return ()
    try:
        async with semaphore:
            async with asyncio.timeout(LEAD_TIMEOUT):
                for _ in range(4):
                    if not article_url_allowed(url, channel):
                        return ()
                    async with client.stream(
                        "GET", url, follow_redirects=False, timeout=LEAD_TIMEOUT,
                        headers={"Accept": "text/html, application/xhtml+xml"},
                    ) as response:
                        if response.is_redirect:
                            location = response.headers.get("location")
                            if not location:
                                return ()
                            url = urljoin(url, location)
                            continue
                        response.raise_for_status()
                        media = response.headers.get("content-type", "").lower()
                        if media and "html" not in media:
                            return ()
                        page = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=32_768):
                            page.extend(chunk[:MAX_HTML_BYTES - len(page)])
                            if len(page) >= MAX_HTML_BYTES:
                                break
                        text = page.decode(response.encoding or "utf-8", errors="replace")
                        break
                else:
                    return ()
            return await asyncio.to_thread(extract_lead, text)
    except (httpx.HTTPError, TimeoutError, LookupError, ValueError):
        return ()


async def enrich_items(
    client: httpx.AsyncClient, items: Sequence[dict[str, Any]], semaphore: asyncio.Semaphore
) -> int:
    async def enrich(item):
        title, summary = item["title"], item["summary"]
        lead = ()
        headline = generate_factual_headline(title, summary)
        if needs_lead(title, summary, headline):
            lead = await fetch_article_lead(client, item["url"], item["channel_name"], semaphore)
            if lead:
                headline = generate_factual_headline(title, summary, lead)
        item["summary"] = pack_summary(summary, headline, lead)
        return bool(lead)

    return sum(await asyncio.gather(*(enrich(item) for item in items)))


async def fetch_rss(client: httpx.AsyncClient, channel: str, url: str) -> list[dict[str, Any]]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml,application/atom+xml,application/xml,text/xml;q=0.9,text/html;q=0.8,*/*;q=0.7",
    }
    response = await client.get(url, headers=headers, timeout=12)
    if response.status_code in {502, 503, 504}:
        await asyncio.sleep(1)
        response = await client.get(url, headers=headers, timeout=12)
    response.raise_for_status()
    feed = feedparser.parse(response.content)
    if feed.bozo and not feed.entries:
        raise RuntimeError(f"invalid RSS: {feed.bozo_exception}")
    google_news = url == GOOGLE_NEWS_FALLBACKS.get(channel)
    rows = []
    for entry in feed.entries:
        title = entry.get("title") or ""
        summary = entry.get("summary") or entry.get("description")
        link = entry.get("link")
        if google_news:
            if not link or not link.startswith("https://"):
                continue
            publisher = entry.get("source", {}).get("title")
            if publisher:
                title = title.removesuffix(f" - {publisher}")
            # Google typically repeats the headline with a publisher link in the description.
            summary = title
        rows.append({
            "title": title, "summary": summary, "url": link,
            "published_at": entry.get("published") or entry.get("updated"),
        })
    return normalize_many(channel, rows, url)


async def fetch_kan(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    page_url = "https://www.kan.org.il/newsflash"
    page = await client.get(page_url)
    page.raise_for_status()
    soup = BeautifulSoup(page.text, "html.parser")
    flash_page = soup.select_one(".flash-page[data-page-id]")
    if not flash_page:
        raise RuntimeError("Kan page did not expose data-page-id")

    endpoint = urljoin(page_url, "/umbraco/surface/NewsFlashSurface/GetNews")
    response = await client.get(
        endpoint,
        params={
            "timeZone": "Asia/Jerusalem",
            "currentPageId": flash_page["data-page-id"],
            "isMobileApp": "false",
        },
        headers={"Referer": page_url},
    )
    response.raise_for_status()
    fragment = BeautifulSoup(response.text, "html.parser")
    rows: list[dict[str, Any]] = []
    for block in fragment.select(".flashes-item"):
        date_text = block.select_one(".block-title span:last-child")
        date_match = re.search(r"(\d{2}\.\d{2}\.\d{4})", date_text.get_text(" ") if date_text else "")
        date_token = date_match.group(1) if date_match else datetime.now(ISRAEL_TZ).strftime("%d.%m.%Y")
        for element in block.select(".f-news__item"):
            title_element = element.select_one(".accordion-header .d-flex.flex-grow-1 > span")
            time_element = element.select_one(".time")
            title = clean_text(title_element.get_text(" ") if title_element else "", 500)
            time_text = clean_text(time_element.get_text(" ") if time_element else "00:00", 20)
            link = element.select_one("a.card-link[href]")
            rows.append(
                {
                    "title": title,
                    "summary": title,
                    "url": urljoin(page_url, link["href"]) if link else "",
                    "published_at": datetime.strptime(
                        f"{date_token} {time_text}", "%d.%m.%Y %H:%M"
                    ).replace(tzinfo=ISRAEL_TZ),
                }
            )
    if not rows:
        raise RuntimeError("Kan endpoint returned no newsflash items")
    return normalize_many("kan_11", rows, page_url)


def jsonld_articles(soup: BeautifulSoup, base_url: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    def visit(value: Any) -> None:
        if isinstance(value, list):
            for child in value:
                visit(child)
            return
        if not isinstance(value, dict):
            return
        kind = value.get("@type")
        kinds = set(kind if isinstance(kind, list) else [kind])
        if kinds.intersection({"Article", "NewsArticle", "ReportageNewsArticle"}):
            rows.append(
                {
                    "title": value.get("headline") or value.get("name"),
                    "summary": value.get("description"),
                    "url": urljoin(base_url, str(value.get("url") or value.get("mainEntityOfPage") or "")),
                    "published_at": value.get("datePublished") or value.get("dateModified"),
                }
            )
        for child in value.values():
            if isinstance(child, (dict, list)):
                visit(child)

    for script in soup.select('script[type="application/ld+json"]'):
        try:
            visit(json.loads(script.string or ""))
        except (json.JSONDecodeError, TypeError):
            continue
    return rows


async def fetch_reshet_html(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    url = "https://13tv.co.il/news/newsfeed/"
    response = await client.get(url)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    rows = jsonld_articles(soup, url)
    if not rows:
        for article in soup.select("article"):
            link = article.select_one("a[href]")
            heading = article.select_one("h1, h2, h3, [class*=title], [class*=headline]")
            timestamp = article.select_one("time[datetime]")
            if link and heading:
                rows.append(
                    {
                        "title": heading.get_text(" ", strip=True),
                        "summary": article.get_text(" ", strip=True),
                        "url": urljoin(url, link["href"]),
                        "published_at": timestamp.get("datetime") if timestamp else None,
                    }
                )
    if not rows:
        raise RuntimeError("Reshet 13 page returned no parseable articles")
    return normalize_many("reshet_13", rows, url)


async def fetch_i24_api(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    endpoint = "https://api.i24news.tv/v2/he/news"
    response = await client.get(endpoint, headers={"Accept": "application/json, text/plain, */*"})
    if response.status_code == 204:
        return []
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise RuntimeError("i24 endpoint returned an unexpected response")
    rows = []
    for entry in payload:
        content = entry.get("content") if isinstance(entry, dict) else {}
        rows.append(
            {
                "title": entry.get("title"),
                "summary": entry.get("title"),
                "url": content.get("frontendUrl") if isinstance(content, dict) else "",
                "published_at": entry.get("startedAt"),
            }
        )
    return normalize_many("i24_15", rows, "https://www.i24news.tv/he")


async def with_fallback(
    primary: Callable[[], Awaitable[list[dict[str, Any]]]],
    fallback: Callable[[], Awaitable[list[dict[str, Any]]]],
) -> tuple[list[dict[str, Any]], str | None]:
    try:
        items = await primary()
        if items:
            return items, None
        reason = "primary returned no items"
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
    try:
        items = await fallback()
    except Exception as exc:
        raise RuntimeError(f"Primary failed ({reason}). Fallback failed ({type(exc).__name__}: {exc}).") from exc
    return items, reason


def setting_value(name: str) -> str:
    return os.getenv(name, "").strip(" \t\r\n\v\f\"'")


def supabase_config() -> tuple[str, str] | None:
    key = setting_value("SUPABASE_COLLECTOR_KEY") or setting_value("SUPABASE_SERVICE_ROLE_KEY")
    if not key:
        if any(os.getenv(name, "").strip() for name in ("SUPABASE_COLLECTOR_KEY", "SUPABASE_SERVICE_ROLE_KEY")):
            raise ValueError("SUPABASE_COLLECTOR_KEY or SUPABASE_SERVICE_ROLE_KEY contains no key after trimming.")
        return None
    if any(not (33 <= ord(char) <= 126) or char in "\"'" for char in key):
        raise ValueError("The Supabase collector key contains whitespace, quotes, or non-ASCII characters.")

    url = setting_value("SUPABASE_URL").rstrip("/")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError("SUPABASE_URL is malformed.") from exc
    if (
        parts.scheme not in {"http", "https"} or not parts.hostname
        or parts.username is not None or parts.password is not None
        or parts.path or parts.query or parts.fragment
        or any(char.isspace() or ord(char) < 32 for char in url)
        or port == 0
    ):
        raise ValueError("SUPABASE_URL must be the full project origin, such as https://project.supabase.co.")
    return url, key


def log_sync_traceback(context: str, exc: BaseException) -> None:
    report = "".join(traceback.format_exception(exc))
    secret_values = {
        value for name in ("SUPABASE_URL", "SUPABASE_COLLECTOR_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_PUBLISHABLE_KEY")
        for value in (os.getenv(name, ""), setting_value(name)) if value.strip()
    }
    for secret in sorted(secret_values, key=len, reverse=True):
        report = report.replace(secret, "[redacted]").replace(repr(secret)[1:-1], "[redacted]")
    print(f"{context}\n{report}", file=sys.stderr, end="")


async def upsert_items(client: httpx.AsyncClient, items: list[dict[str, Any]], config: tuple[str, str]) -> int:
    if not items:
        return 0
    supabase_url, key = config
    headers = {
        "apikey": key,
        "User-Agent": "LeanFeedCollector/1.0",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    try:
        response = await client.post(
            f"{supabase_url}/rest/v1/channel_items",
            params={"on_conflict": "url"},
            headers=headers,
            json=items,
            follow_redirects=False,
        )
    except ValueError as exc:
        for index, item in enumerate(items, start=1):
            fields = [field for field, value in item.items() if isinstance(value, float) and not isfinite(value)]
            if fields:
                exc.add_note(f"Non-finite JSON number in batch row {index}, field(s): {', '.join(fields)}")
        raise
    if not response.is_success:
        if response.status_code == 403:
            try:
                error = response.json()
            except ValueError:
                error = {}
            if isinstance(error, dict) and error.get("code") == "42501":
                raise RuntimeError("Supabase denied channel_items access. Check table grants for the collector role.")
        if response.status_code in {401, 403}:
            raise RuntimeError(f"Supabase refused the collector credential (HTTP {response.status_code}).")
        raise RuntimeError(f"Supabase could not save articles (HTTP {response.status_code}).")
    return len(items)


async def backfill_existing_scores(client: httpx.AsyncClient, config: tuple[str, str]) -> int:
    """Recompute relevance and content framing for every existing channel_items row."""
    supabase_url, _ = config
    key = setting_value("SUPABASE_PUBLISHABLE_KEY")
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"}
    existing: list[dict[str, Any]] = []
    page_size = 1_000
    offset = 0
    while True:
        response = await client.get(
            f"{supabase_url}/rest/v1/channel_items",
            params={
                "select": "channel_name,title,summary,url,published_at",
                "limit": str(page_size),
                "offset": str(offset),
                "order": "id.asc",
            },
            headers=headers,
            follow_redirects=False,
        )
        response.raise_for_status()
        page = response.json()
        if not isinstance(page, list):
            raise RuntimeError("Supabase backfill query returned an unexpected response")
        existing.extend(page)
        if not page:
            break
        offset += len(page)

    rescored = []
    for row in existing:
        title = clean_text(row.get("title"), 500)
        original_summary, _, lead = unpack_summary(row.get("summary"))
        summary = clean_text(original_summary or title, 2_000)
        headline = generate_factual_headline(title, summary, lead)
        rescored.append({
            **row,
            "summary": pack_summary(original_summary, headline, lead),
            **content_metrics(title, summary),
        })
    for start in range(0, len(rescored), 100):
        await upsert_items(client, rescored[start : start + 100], config)
    return len(rescored)


async def process_channel(
    channel: str,
    fetcher: Callable[[], Awaitable[list[dict[str, Any]] | tuple[list[dict[str, Any]], str | None]]],
    client: httpx.AsyncClient,
    lead_slots: asyncio.Semaphore,
) -> ChannelResult:
    result = ChannelResult(channel)
    try:
        fetched = await asyncio.wait_for(fetcher(), timeout=35)
        if isinstance(fetched, tuple):
            items, result.fallback = fetched
        else:
            items = fetched
        result.fetched = len(items)
        if not items:
            raise RuntimeError("Feed returned no usable articles.")
        await enrich_items(client, items, lead_slots)
        result.saved_locally = await asyncio.to_thread(save_articles, items)
    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
    return result


async def sync_saved_articles(client: httpx.AsyncClient, results: list[ChannelResult], config: tuple[str, str]) -> None:
    by_channel = defaultdict(list)
    for channel, url, payload in await asyncio.to_thread(pending_articles):
        by_channel[channel].append((url, payload))

    async def sync_channel(result: ChannelResult) -> None:
        articles = by_channel[result.channel]
        for start in range(0, len(articles), 100):
            batch = articles[start : start + 100]
            try:
                result.upserted += await upsert_items(client, [json.loads(payload) for _, payload in batch], config)
                await asyncio.to_thread(mark_synced, batch)
            except (RuntimeError, httpx.HTTPError, ValueError, OSError) as exc:
                if isinstance(exc, ValueError):
                    log_sync_traceback(f"Cloud sync ValueError for {result.channel}, rows {start + 1}–{start + len(batch)}", exc)
                error = f"Cloud sync: {exc}" if isinstance(exc, RuntimeError) else f"Cloud sync: {type(exc).__name__}"
                result.error = f"{result.error}; {error}" if result.error else error
                break

    await asyncio.gather(*(sync_channel(result) for result in results))


TELEGRAM_CHANNELS = {"tg_idf": "idf_telegram", "tg_police": "israelpoliceforce"}


async def fetch_telegram(client: httpx.AsyncClient, channel: str, handle: str) -> list[dict]:
    url = f"https://t.me/s/{handle}"
    response = await client.get(url)
    response.raise_for_status()
    soup = BeautifulSoup(response.content, "html.parser", from_encoding="utf-8")
    posts = []
    now = datetime.now(timezone.utc)
    for message in soup.select(".tgme_widget_message[data-post]"):
        owner, _, number = message["data-post"].partition("/")
        body = message.select_one(".tgme_widget_message_text")
        stamp = message.select_one("time[datetime]")
        if owner.lower() != handle or not number.isdigit() or not body or not stamp:
            continue
        if message.select_one(".tgme_widget_message_forwarded_from"):
            continue
        try:
            published = datetime.fromisoformat(stamp["datetime"])
        except ValueError:
            continue
        if not published.tzinfo or not now - timedelta(days=7) <= published <= now:
            continue
        for br in body.find_all("br"):
            br.replace_with("\n")
        text = re.sub(r"https?://\S+", "", body.get_text()).strip()
        text = re.sub(r'^דובר צה["״]ל:\s*', "", text)
        if not text or re.search(r"להצטרפות|הצטרפו לערוץ|תוכן ממומן", text):
            continue
        title = text.splitlines()[0]
        if len(title) > 175:
            title = re.split(r"(?<=\.)\s+", title, maxsplit=1)[0]
        if not generate_factual_headline(title, text):
            continue
        posts.append({"title": title, "summary": text, "published_at": stamp["datetime"],
                      "url": f"https://t.me/{handle}/{number}"})
    items = normalize_many(channel, posts, url)

    def relevance(item):
        return max(item[key] for key in SCORE_KEYWORDS)

    ranked = sorted(items, key=lambda item: (relevance(item), item["published_at"]), reverse=True)
    return [item for item in ranked if relevance(item) > 0][:5]


def source_jobs(client: httpx.AsyncClient):
    jobs: dict[str, Callable[[], Awaitable[Any]]] = {
        channel: (lambda channel=channel, url=url: fetch_rss(client, channel, url))
        for channel, url in RSS_CHANNELS.items()
    }
    for channel in GOOGLE_NEWS_FALLBACKS:
        jobs[channel] = lambda channel=channel: with_fallback(
            lambda: fetch_rss(client, channel, RSS_CHANNELS[channel]),
            lambda: fetch_rss(client, channel, GOOGLE_NEWS_FALLBACKS[channel]),
        )
    jobs["times_of_israel"] = lambda: with_fallback(
        lambda: fetch_rss(client, "times_of_israel", RSS_CHANNELS["times_of_israel"]),
        lambda: fetch_rss(
            client,
            "times_of_israel",
            "https://www.youtube.com/feeds/videos.xml?channel_id=UCKM3VQFIITaRegPDkLlLeKA",
        ),
    )
    jobs["kan_11"] = lambda: fetch_kan(client)
    jobs["reshet_13"] = lambda: with_fallback(
        lambda: fetch_reshet_html(client),
        lambda: fetch_rss(
            client,
            "reshet_13",
            "https://www.youtube.com/feeds/videos.xml?channel_id=UCvQmPpU20hw1Trss_CVwaew",
        ),
    )
    jobs["i24_15"] = lambda: with_fallback(
        lambda: fetch_i24_api(client),
        lambda: fetch_rss(
            client,
            "i24_15",
            "https://www.youtube.com/feeds/videos.xml?channel_id=UCisowXt5wZkp2sR3rFh9lnQ",
        ),
    )

    for channel, handle in TELEGRAM_CHANNELS.items():
        jobs[channel] = lambda channel=channel, handle=handle: fetch_telegram(client, channel, handle)
    return jobs


async def live_articles() -> dict[str, list[dict]]:
    """Fetch a bounded, read-only snapshot without starting the database writer."""
    async with httpx.AsyncClient(headers=DEFAULT_HEADERS, follow_redirects=True, timeout=5) as client:
        slots = asyncio.Semaphore(LEAD_CONCURRENCY)

        async def read(channel, fetch):
            try:
                result = await asyncio.wait_for(fetch(), timeout=9)
                items = result[0] if isinstance(result, tuple) else result
            except Exception as exc:
                print(f"Live refresh {channel}: {type(exc).__name__}")
                return channel, []
            # Give the newest teasers a chance to resolve, keeping the feed on timeout.
            if channel not in TELEGRAM_CHANNELS:
                teasers = [item for item in items[:8] if not generate_factual_headline(
                    item["title"], item["summary"]
                )][:2]
                try:
                    await asyncio.wait_for(enrich_items(client, teasers, slots), timeout=3)
                except (TimeoutError, httpx.HTTPError, ValueError):
                    pass
            return channel, items

        return dict(await asyncio.gather(*(read(key, job) for key, job in source_jobs(client).items())))


async def main() -> int:
    try:
        config = supabase_config()
    except ValueError as exc:
        log_sync_traceback("Supabase writer configuration error", exc)
        return 1
    print("STORAGE: Supabase + local cache" if config else "STORAGE: local cache")
    backfilled, backfill_error = 0, None
    sync_error = None

    timeout = httpx.Timeout(20.0, connect=8.0)
    limits = httpx.Limits(max_connections=20, max_keepalive_connections=10)
    async with httpx.AsyncClient(
        headers=DEFAULT_HEADERS, follow_redirects=True, timeout=timeout, limits=limits
    ) as client:
        jobs = source_jobs(client)
        lead_slots = asyncio.Semaphore(LEAD_CONCURRENCY)
        results = await asyncio.gather(
            *(process_channel(channel, fetcher, client, lead_slots) for channel, fetcher in jobs.items())
        )
        if config:
            try:
                await sync_saved_articles(client, results, config)
            except Exception as exc:
                if isinstance(exc, ValueError):
                    log_sync_traceback("Cloud sync queue error", exc)
                sync_error = f"Local sync queue could not be read or updated ({type(exc).__name__})."
        if config and any(result.upserted for result in results) and setting_value("SUPABASE_PUBLISHABLE_KEY"):
            try:
                backfilled = await backfill_existing_scores(client, config)
            except Exception as exc:
                if isinstance(exc, ValueError):
                    log_sync_traceback("Cloud score backfill error", exc)
                backfill_error = type(exc).__name__

    total = sum(result.upserted for result in results)
    for result in results:
        suffix = f" (fallback after: {result.fallback})" if result.fallback else ""
        counts = f"{result.channel}: fetched={result.fetched}, local={result.saved_locally}, upserted={result.upserted}"
        if result.error:
            print(f"{counts} - {result.error}{suffix}")
        else:
            print(f"{counts}{suffix}")
    saved = sum(result.saved_locally for result in results)
    print(
        f"TOTAL: fetched={sum(result.fetched for result in results)}, local={saved}, upserted={total} "
        f"across {sum(bool(result.saved_locally) for result in results)}/{len(results)} collected channels"
    )
    if backfill_error:
        print(f"BACKFILL: FAILED - {backfill_error}")
    elif backfilled:
        print(f"BACKFILL: rescored={backfilled} existing rows")
    if sync_error:
        print(f"CLOUD SYNC: {sync_error}")
    if not config:
        print("CLOUD SYNC: local mode. Saved articles will upload when a private writer is configured.")
    if all(not result.error for result in results) and not (sync_error or backfill_error):
        return 0
    return 2 if saved or total or backfilled else 1


if __name__ == "__main__":
    load_dotenv()
    raise SystemExit(asyncio.run(main()))
