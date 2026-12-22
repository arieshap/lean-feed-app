"""Deterministic cues in outlet excerpts, with evidence for each flag."""

import re
from functools import lru_cache
from math import isfinite
from urllib.parse import unquote, urlsplit

from story_analysis import phrase_hits


RULES = {
    "anonymous": (
        "מקור אנונימי", "Anonymous Source",
        "An attribution phrase appears without naming its source in that phrase.",
    ),
    "emotional": (
        "מסגור רגשי", "Emotional / Demoralizing Framing",
        "The original headline or excerpt contains a loaded or alarmist expression.",
    ),
    "advocacy": (
        "הדהוד קמפיין", "Campaign / Advocacy Echo",
        "Advocacy or promotional wording appears without nearby attribution or a counter-perspective in the excerpt.",
    ),
    "opinion": (
        "פרשנות כחדשות", "Opinion-as-News",
        "A question, superlative, or value judgment appears in a headline without an apparent opinion label.",
    ),
    "exclusion": (
        "סיקור חד־צדדי", "One-Sided Coverage",
        "Every topic-relevant excerpt in the cluster uses the same non-neutral framing across multiple outlets.",
    ),
}

ANONYMOUS = (
    "גורם מדיני", "גורם בכיר", "גורמים בסביבת", "בכיר במערכת הביטחון",
    "גורם המעורה בפרטים", "גורמים המעורים בפרטים", "מקור אנונימי",
    "officials", "senior official", "unnamed official", "anonymous source",
    "sources familiar with the matter",
)
EMOTIONAL = (
    "קריסה", "כישלון מהדהד", "כשלון מהדהד", "דרמה", "סערה", "בידוד", "אסון",
    "התרסקות", "מחדל היסטורי", "קרס", "התרסק",
    "collapse", "disaster", "catastrophe", "catastrophic failure", "shocking failure",
    "humiliating defeat", "outrage", "dramatic collapse", "devastating blow",
)
ADVOCACY = (
    "מחקר חדש קובע", "ארגוני חברה אזרחית", "קמפיין", "עמותת", "יוזמה פורצת דרך",
    "new study finds", "new study shows", "civil society organizations",
    "campaign", "advocacy group", "groundbreaking initiative",
)
ATTRIBUTED = (
    "לפי", "לדברי", "לטענת", "על פי", "נמסר", "מסרה", "מסרו", "מסר",
    "אמר", "אמרו", "אמרה", "פורסם מטעם", "בהודעה מטעם", "פרסמה", "פרסמו",
    "according to", "said", "stated", "published by", "press release from",
    "a statement from", "commissioned by",
)
COUNTERPOINT = (
    "מנגד", "לעומת זאת", "עם זאת", "מטעמו נמסר", "מטעמה נמסר", "בתגובה",
    "דחה את הטענות", "דחתה את הטענות", "חולקים על", "חולקות על",
    "in response", "by contrast", "however", "pushback", "disputed the claim", "disagreed",
)
JUDGMENT = (
    "הכי", "חסר תקדים", "חסרת תקדים", "שערורייה", "שערורייתי", "מביש",
    "מזעזע", "מדהים", "מקומם", "בלתי נתפס", "מופתי", "כישלון מהדהד",
    "worst", "best ever", "unprecedented", "outrageous", "shameful", "disgraceful",
    "unbelievable", "most shocking", "the only solution",
)
OPINION_LABEL = re.compile(
    r"^\s*(?:דעה|טור דעה|פרשנות|מאמר מערכת|טור אישי|opinion|op-ed|editorial|commentary|analysis)"
    r"(?:\s*[:|–—-]|\s*[\[(])|"
    r"[\[(]\s*(?:דעה|פרשנות|opinion|op-ed|editorial|analysis)\s*[\])]",
    re.IGNORECASE,
)
OPINION_PATH = re.compile(
    r"/(?:opinions?|op-eds?|editorials?|commentary|analysis|deot|דעה|דעות|פרשנות)(?:/|$)",
    re.IGNORECASE,
)
SENTENCES = re.compile(r"(?<=[.!?؟])\s+|[•\n]+")


@lru_cache(maxsize=6000)
def article_flags(title: str, summary: str, lead: tuple[str, ...], url: str) -> dict[str, tuple[str, ...]]:
    """Expose the matched original wording for each rule, even on rewritten cards."""
    excerpts = tuple(dict.fromkeys(part.strip() for part in (title, summary, *lead) if part and part.strip()))
    text = "\n".join(excerpts)
    flags = {}
    for name, phrases in (("anonymous", ANONYMOUS), ("emotional", EMOTIONAL)):
        if matches := phrase_hits(text, phrases):
            flags[name] = tuple(matches)

    if not phrase_hits(text, COUNTERPOINT):
        uncredited = set()
        for sentence in SENTENCES.split(text):
            if not phrase_hits(sentence, ATTRIBUTED):
                uncredited.update(phrase_hits(sentence, ADVOCACY))
        if uncredited:
            flags["advocacy"] = tuple(sorted(uncredited, key=lambda value: (value.casefold(), value)))

    try:
        path = unquote(urlsplit(url).path)
    except ValueError:
        path = ""
    if not (OPINION_PATH.search(path) or OPINION_LABEL.search(title) or OPINION_LABEL.search(summary)):
        cues = phrase_hits(title, JUDGMENT)
        cues.extend(mark for mark in ("?", "？") if mark in title)
        if cues:
            flags["opinion"] = tuple(cues)
    return flags


def one_sided_coverage(topic_leans: tuple[tuple[str, float | None], ...]) -> str | None:
    """Require different outlets and comparable scores for every cluster member."""
    if len({channel for channel, _ in topic_leans}) < 2:
        return None
    scores = [lean for _, lean in topic_leans if lean is not None and isfinite(lean)]
    if len(scores) != len(topic_leans):
        return None
    if min(scores) > 0.2:
        return f"All observed topic leans are right of +0.20 ({min(scores):+.2f} to {max(scores):+.2f})."
    if max(scores) < -0.2:
        return f"All observed topic leans are left of −0.20 ({min(scores):+.2f} to {max(scores):+.2f})."
    return None


def matches_filter(flags: dict, selection: str) -> bool:
    if selection == "all":
        return True
    if selection == "hide_high":
        return len(flags) < 3
    return selection in flags
