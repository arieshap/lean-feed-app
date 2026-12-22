"""Deterministic cues in outlet excerpts, with evidence for each flag."""

import re
from functools import lru_cache
from math import isfinite
from urllib.parse import unquote, urlsplit

from story_analysis import QUOTE, phrase_hits, phrase_pattern


RULES = {
    "anonymous": (
        "מקור אנונימי", "Anonymous Source",
        "The surrounding sentence attributes a claim to an unnamed source.",
    ),
    "emotional": (
        "מסגור רגשי", "Emotional / Demoralizing Framing",
        "The excerpt uses loaded wording in the outlet’s own voice.",
    ),
    "advocacy": (
        "הדהוד קמפיין", "Campaign / Advocacy Echo",
        "Advocacy or promotional wording appears without nearby attribution or a counter-perspective in the excerpt.",
    ),
    "opinion": (
        "פרשנות כחדשות", "Opinion-as-News",
        "A value judgment in the headline is supported by editorial wording in an excerpt with no opinion label.",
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
NEGATED = re.compile(r"\b(?:not|no|never|without|לא|אין|בלי|ללא)\b(?:\s+[\w'’-]+){0,3}\s*$", re.I)
LITERAL_EVENT = re.compile(
    r"\b(?:building|bridge|aircraft|plane|roof|wall|crane|earthquake|flood|landslide|"
    r"מבנה|בניין|גשר|מטוס|גג|קיר|עגורן|רעידת אדמה|שיטפון)\b", re.I,
)
AMBIGUOUS_EMOTION = frozenset(
    ("קריסה", "קרס", "התרסק", "התרסקות", "אסון", "collapse", "disaster", "catastrophe")
)
PROMOTIONAL_CLAIM = (
    "groundbreaking", "breakthrough", "record-breaking", "unprecedented", "proves",
    "new study finds", "new study shows", "מחקר חדש קובע", "פורצת דרך", "פורץ דרך", "חסר תקדים",
)


def contextual_uses(cue: str, sentences: tuple[str, ...]):
    for sentence in sentences:
        for match in phrase_pattern(cue).finditer(sentence):
            if NEGATED.search(sentence[:match.start()]):
                continue
            quoted = any(quote.start() <= match.start(1) < quote.end() for quote in QUOTE.finditer(sentence))
            yield sentence, quoted or bool(phrase_hits(sentence, ATTRIBUTED))


def has_counterpoint(text: str) -> bool:
    return bool(phrase_hits(text, COUNTERPOINT))


@lru_cache(maxsize=6000)
def article_flags(title: str, summary: str, lead: tuple[str, ...], url: str) -> dict[str, tuple[str, ...]]:
    """Use feed metadata to nominate cues and independent excerpts to verify them."""
    try:
        path = unquote(urlsplit(url).path)
    except ValueError:
        path = ""
    metadata = f"{title}\n{summary}\n{re.sub(r'[_/-]+', ' ', path)}"
    context = "\n".join(dict.fromkeys(
        part.strip() for part in (summary, *lead)
        if part and part.strip().rstrip(".") != title.strip().rstrip(".")
    ))
    sentences = tuple(SENTENCES.split(context))
    flags = {}
    anonymous = [
        cue for cue in phrase_hits(metadata, ANONYMOUS)
        if any(phrase_hits(sentence, ATTRIBUTED) for sentence, _ in contextual_uses(cue, sentences))
    ]
    emotional = [
        cue for cue in phrase_hits(metadata, EMOTIONAL)
        if any(not attributed and not (cue.casefold() in AMBIGUOUS_EMOTION and LITERAL_EVENT.search(sentence))
               for sentence, attributed in contextual_uses(cue, sentences))
    ]
    advocacy = [
        cue for cue in phrase_hits(metadata, ADVOCACY)
        if not has_counterpoint(context)
        and any(not attributed and phrase_hits(sentence, PROMOTIONAL_CLAIM)
                for sentence, attributed in contextual_uses(cue, sentences))
    ]
    opinion = []
    if not (OPINION_PATH.search(path) or any(OPINION_LABEL.search(part) for part in (title, summary, *lead))):
        opinion = [
            cue for cue in phrase_hits(title, JUDGMENT)
            if any(not attributed for _, attributed in contextual_uses(cue, sentences))
        ]
    for rule, matches in (("anonymous", anonymous), ("emotional", emotional), ("advocacy", advocacy), ("opinion", opinion)):
        if matches:
            flags[rule] = tuple(matches)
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
