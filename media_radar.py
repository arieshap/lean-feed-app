"""Deterministic cues in outlet excerpts, with evidence for each flag."""

import re
from functools import lru_cache
from math import isfinite
from urllib.parse import unquote, urlsplit

from story_analysis import ENTITIES, FACT_RE, PEOPLE, QUOTE, alias_hits, features, phrase_hits, phrase_pattern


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
    "stat_context": (
        "הקשר מספרי חסר", "Missing Statistical Context",
        "The excerpt reports a relative change without a starting value, or a poll result without sample size or field dates.",
    ),
    "certainty": (
        "ודאות ללא ייחוס", "Certainty Without Attribution",
        "The outlet asserts proof or exclusive causation in an excerpt without citing supporting evidence.",
    ),
    "reply_gap": (
        "תגובה חסרה", "Response Missing in Excerpt",
        "Another outlet quotes or reports a response from the named subject of the same allegation.",
    ),
    "caveat_gap": (
        "הסתייגות חסרה", "Qualification Missing in Excerpt",
        "Another outlet qualifies the same figure or explicitly attributes it to a source.",
    ),
    "agent_gap": (
        "מבצע הפעולה חסר", "Actor Missing in Excerpt",
        "Another outlet identifies an actor for the same action described in the passive voice.",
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
POLL = ("poll", "polls", "polling", "survey", "סקר", "סקרים")
PERCENT = FACT_RE["Percentage"]
RELATIVE_CHANGE = re.compile(
    r"\b(?:rose|fell|increased|decreased|jumped|dropped|grew|declined|על[התוו]|ירד[הוו]?|זינק[הוו]?|צנח[הוו]?|גדל[הוו]?)\s+"
    r"(?:by\s+|ב[-־ ]?|כ[-־ ]?)?\d+(?:[.,]\d+)?\s*(?:%|percent\b|אחוז(?:ים)?\b)", re.I,
)
BASELINE = re.compile(
    r"\b(?:from|previously|starting at|baseline|לעומת|מבסיס של)\s+(?:[\w₪$'-]+\s+){0,3}\d|"
    r"\bמ[-־]\d|\b\d+(?:[.,]\d+)?\s*(?:to|ל[-־])\s*\d", re.I,
)
POLL_METHOD = re.compile(
    r"\b(?:sample size|field(?:work|ed)|margin of error|conducted between|"
    r"נשאלים|משיבים|גודל המדגם|טעות הדגימה|נערך בין|נערך בימים)\b|"
    r"\b\d[\d,]*\s+(?:respondents|adults|voters|participants)\b", re.I,
)
ALLEGATION = (
    "accused", "accuses", "alleged", "alleges", "allegations", "האשימו", "האשים", "האשימה", "מאשים", "טען נגד",
)
REPLY = (
    "denied", "denies", "said in response", "declined to comment", "did not respond", "did not reply",
    "הכחיש", "הכחישה", "מסר בתגובה", "מסרה בתגובה", "לא הגיב", "לא הגיבה", "סירב להגיב",
)
QUALIFICATION = (
    "preliminary", "estimated", "estimate", "not independently verified", "could not verify",
    "according to", "ראשוני", "ראשונית", "לפי הערכה", "טרם אומת", "לא ניתן לאמת", "על פי", "לפי",
)
CERTAINTY = (
    "proves that", "the sole cause", "the only cause", "caused entirely by", "there is no doubt that",
    "מוכיח כי", "מוכיחה כי", "הגורם היחיד", "הסיבה היחידה", "אין ספק כי",
)
SUPPORTING_EVIDENCE = (
    "the study", "the analysis", "the investigation found", "court records", "published data",
    "המחקר", "הניתוח", "ממצאי התחקיר", "מסמכי בית המשפט", "הנתונים שפורסמו",
)
ACTIONS = (
    (r"\b(?:was|were) killed\b|\bנהרג[וו]?\b", r"\b(?:killed|הרג[וה]?)\b"),
    (r"\b(?:was|were) arrested\b|\bנעצר[וה]?\b", r"\b(?:arrested|עצר[וה]?)\b"),
    (r"\b(?:was|were) attacked\b|\bהותקפ[הו]?\b|\bהותקף\b", r"\b(?:attacked|תקף|תקפה|תקפו)\b"),
)
ACTION_PATTERNS = tuple((re.compile(p, re.I), re.compile(a, re.I)) for p, a in ACTIONS)
KNOWN_AGENT = re.compile(r"\b(?:police|troops|soldiers|military|officers|forces|המשטרה|שוטרים|חיילים|צה[״\"]ל|כוחות)\b", re.I)


def article_excerpts(title: str, summary: str, lead: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(
        sentence.strip() for excerpt in (summary, *lead) for sentence in SENTENCES.split(excerpt or "")
        if sentence.strip() and sentence.strip().rstrip(".") != title.strip().rstrip(".")
    ))


def evidence_text(sentence: str) -> str:
    return sentence if len(sentence) <= 210 else sentence[:207].rsplit(" ", 1)[0] + "…"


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
    sentences = article_excerpts(title, summary, lead)
    context = "\n".join(sentences)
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
    certainty = [
        cue for cue in phrase_hits(metadata, CERTAINTY)
        if any(not attributed and not phrase_hits(sentence, SUPPORTING_EVIDENCE)
               for sentence, attributed in contextual_uses(cue, sentences))
    ]
    for rule, matches in (
        ("anonymous", anonymous), ("emotional", emotional), ("advocacy", advocacy), ("opinion", opinion),
        ("certainty", certainty),
    ):
        if matches:
            flags[rule] = tuple(matches)
    if PERCENT.search(metadata):
        missing_context = []
        for sentence in sentences:
            if RELATIVE_CHANGE.search(sentence) and not BASELINE.search(context):
                missing_context.append(f"No starting value found for the relative change · {evidence_text(sentence)}")
                break
        if phrase_hits(metadata, POLL) and not POLL_METHOD.search(context):
            for sentence in sentences:
                if PERCENT.search(sentence) and phrase_hits(sentence, POLL):
                    missing_context.append(f"No poll methodology found in the available excerpt · {evidence_text(sentence)}")
                    break
        if missing_context:
            flags["stat_context"] = tuple(missing_context)
    return flags


def named_entities(text: str) -> set[str]:
    return set(alias_hits(text, (*PEOPLE, *ENTITIES)))


def same_claim(first: str, second: str) -> bool:
    shared = features(first) & features(second)
    return len(shared) >= 3 and (len(shared) >= 4 or any(word.startswith("@") for word in shared))


def comparable_number(text: str) -> set[tuple[str, str]]:
    figures = set()
    for kind in ("Percentage", "Casualties", "Money"):
        for match in FACT_RE[kind].finditer(text):
            entry = match.group(0).replace(",", "").casefold()
            if kind != "Money":
                value = FACT_RE["Number"].search(entry).group()
                if kind == "Casualties":
                    outcome = "injured" if re.search(r"injured|wounded|פצועים|נפצעו", entry) else "killed"
                    value = f"{value} {outcome}"
                entry = value
            figures.add((kind, entry))
    return figures


@lru_cache(maxsize=10000)
def comparison_flags(entries: tuple[tuple[str, str, str, tuple[str, ...]], ...]) -> tuple[dict, ...]:
    """Confirm a possible gap with evidence from a different outlet in the same story."""
    contexts = [article_excerpts(title, summary, lead) for _, title, summary, lead in entries]
    results = []
    for index, (source, title, summary, _) in enumerate(entries):
        flags = {}
        sentences = contexts[index]
        metadata = f"{title}\n{summary}"
        if not sentences:
            results.append(flags)
            continue
        for peer_index, (peer, _, _, _) in enumerate(entries):
            if peer == source:
                continue
            for other in contexts[peer_index]:
                if ("reply_gap" not in flags and phrase_hits(metadata, ALLEGATION)
                        and phrase_hits(other, REPLY) and not any(phrase_hits(line, REPLY) for line in sentences)):
                    for line in sentences:
                        if (phrase_hits(line, ALLEGATION) and same_claim(line, other)
                                and named_entities(line) & named_entities(other)):
                            flags["reply_gap"] = (f"Response in {peer} · {evidence_text(other)}",)
                            break
                if ("caveat_gap" not in flags and comparable_number(metadata)
                        and phrase_hits(other, QUALIFICATION)):
                    for line in sentences:
                        overlap = comparable_number(line) & comparable_number(other)
                        if (overlap and same_claim(line, other)
                                and not any(comparable_number(local) & overlap and phrase_hits(local, QUALIFICATION)
                                            for local in sentences)):
                            flags["caveat_gap"] = (f"Context in {peer} · {evidence_text(other)}",)
                            break
                if "agent_gap" not in flags:
                    for passive, active in ACTION_PATTERNS:
                        if not passive.search(metadata) or passive.search(other):
                            continue
                        action = active.search(other)
                        if not action:
                            continue
                        subject = other[:action.start()].rsplit(",", 1)[-1]
                        if not (named_entities(subject) or KNOWN_AGENT.search(subject)):
                            continue
                        if any(passive.search(line) and same_claim(line, other) for line in sentences):
                            if not any(active.search(line) and (not passive.search(line) or re.search(r"\bby\b|על ידי", line))
                                       for line in sentences):
                                flags["agent_gap"] = (f"Actor named in {peer} · {evidence_text(other)}",)
        results.append(flags)
    return tuple(results)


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
        return len(flags.keys() & {"anonymous", "emotional", "advocacy", "opinion", "exclusion"}) < 3
    return selection in flags
