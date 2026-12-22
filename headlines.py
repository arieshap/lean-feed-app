"""Local, extractive headlines for the Hebrew and English outlet feeds."""

import html
import json
import re

from bs4 import BeautifulSoup

from story_analysis import ENGLISH_NAMES, ENTITIES, FACT_RE, HEBREW, PEOPLE, PLACES, alias_hits, features


HEADLINE_LIMIT = 175
METADATA_PREFIX = "[lean-feed:headline:v1]"
OUTLET_PREFIX = re.compile(
    r"^(?:ynet|n12|mako|kan\s*11|kan news|reshet\s*13|channel\s*14|times of israel|"
    r"the times of israel|arutz sheva|israel national news|i24\s*news|"
    r"israel hayom|globes|davar|kikar hashabbat|shakuf|the seventh eye|"
    r"וויינט|ידיעות אחרונות|חדשות\s*12|כאן חדשות|חדשות\s*13|עכשיו\s*14|ערוץ\s*7|"
    r"ישראל היום|גלובס|דבר|כיכר השבת|שקוף|העין השביעית)"
    r"\s*(?:[-–—:|]\s*)",
    re.I,
)
TEASER = re.compile(
    r"(?<!\w)(?:צפו|תיעוד|דרמה|סערה|לא תאמינו|כך|זה מה|"
    r"you won[’']t believe|watch|what happened next|here(?:[’']s| is) (?:what|why|how)|"
    r"what you need to know|shocking|breaking|dramatic|outrageous)(?!\w)|[?？]",
    re.I,
)
INTRO = re.compile(
    r"^(?:(?:צפו|תיעוד(?:\s+[^\s:|–—]+){0,4}|דרמה(?:\s+[^\s:|–—]+){0,4}|סערה(?:\s+[^\s:|–—]+){0,4}|"
    r"לא תאמינו(?:\s+מה)?|מרגש|מפתיע|מזעזע|watch|video|breaking(?: news)?|"
    r"exclusive|dramatic footage)\s*[:|–—-]\s*|"
    r"(?:צפו(?:\s+כיצד)?|כך|זה מה ש|watch(?:\s+(?:how|as))?|here(?:[’']s| is) (?:what|why|how))\s+)",
    re.I,
)
EMOTION = re.compile(
    r"(?<!\w)(?:מדהים|מדהימה|מדהימים|מטלטל|מטלטלת|מזעזע|מזעזעת|מרגש|מרגשת|"
    r"מסעיר|מסעירה|שערורייתי|שערורייתית|shocking|stunning|jaw-dropping|incredible|unbelievable|outrageous)(?!\w)",
    re.I,
)
BOILERPLATE = re.compile(
    r"^(?:subscribe|sign up|join our|get the latest|read more|watch now|download the app|"
    r"click here|follow us|all rights reserved|cookie|advertisement|this website|the post |"
    r"להצטרפות|להורדה|עקבו אחרינו|כל הזכויות שמורות|הירשמו|הרשמו|פרסומת|"
    r"לקריאה נוספת|לכתבה המלאה|לתגובות|בשיתוף|לצפייה בתכני|עדכונים שוטפים|טלגרם|וואטסאפ)"
    r"\b",
    re.I,
)
SENTENCE_BREAK = re.compile(
    r"(?<=[.!?…])\s+(?=[\"“״'׳\w])|\s+[•|▪]\s+|\n+"
)
ABBREVIATION = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Prof|Gen|Lt|Col|St|[A-Z])\.(?=\s|[A-Z]\.)")
UNRESOLVED = re.compile(
    r"^(?:הוא|היא|הם|הן|זה|זאת|אלה|כך|כאן|לכן|he|she|they|it|this|that|here|therefore)\b",
    re.I,
)
INCOMPLETE = re.compile(
    r"(?:\.\.\.+|…|[,;:–—-]|(?<!\w)(?:and|or|to|the|a|of|for|with|in|by|"
    r"של|על|את|עם|לפי|בגלל|ועל|או|וגם|כי|אשר|אלא))$",
    re.I,
)
QUALIFIER = re.compile(
    r"(?:\b(?:according|said|says|claim(?:s|ed)?|report(?:s|ed|edly)?|alleged(?:ly)?|but|however|not|"
    r"may|could|expected|proposed|denied|pending|subject to)\b|"
    r"טרם|לא\b|אבל|אולם|לכאורה|לטענת|לדברי|לפי|נמסר|דווח|דיווח|עשוי|צפוי|הכחיש|בכפוף)",
    re.I,
)
ACTION = re.compile(
    r"(?<!\w)(?:said|says|reported|reports|announced|confirmed|denied|"
    r"approved|approves|rejected|rejects|voted|ordered|blocked|opened|opens|closed|"
    r"cut|cuts|raised|raises|fell|falls|rose|rises|increased|increases|reduced|"
    r"kept|keeps|maintained|maintains|extends|extended|adds|added|expands|expanded|"
    r"released|releases|arrested|arrests|charged|injured|killed|struck|attacked|"
    r"evacuated|evacuates|rescued|rescues|relocated|relocates|"
    r"launched|suspended|resumed|resigned|appointed|met|meets|agreed|reached|filed|"
    r"acquitted|convicted|signed|passed|delayed|canceled|cancelled|won|lost|"
    r"entered|enters|crossed|crosses|demanded|demands|backed|backs|urged|urges|called for|calls for|"
    r"appoints|picked|picks|nominated|nominates|tapped|taps|prepares|prepared|"
    r"revealed|reveals|discovered|discovers|found|finds|uncovered|uncover|"
    r"condemns?|condemned|sentenced|sentences|rules|ruled|orders|upholds|upheld|"
    r"blocks|restores|restored|lets?|allowed|allows|agrees|rejects|refuses|refused|"
    r"accused|accuses|opposes|opposed|forecasts|projects|expects|estimates|"
    r"adopts|adopted|halts|halted|pauses|paused|threatens|threatened|strikes|"
    r"are expected to|investigates|investigated|tests|tested|examines|"
    r"warns|warned|expressed|visited|visits|held|holds|received|receives|admits|admitted|"
    r"seeks|sought|plans|planned|enlists|enlisted|joined|joins|deployed|deploys|"
    r"discussed|discusses|decided|decides|described|explained|explains|"
    r"will\s+\w+|was\s+\w+|were\s+\w+|has\s+\w+|have\s+\w+|is\s+\w+|are\s+\w+|"
    r"[וב]?(?:נהרגו?|נפצעו?|נעצרו?|הודיע[וה]?|מסר[וה]?|דיווח[וה]?|אישר[וה]?|אושר[וה]?|"
    r"החליט[וה]?|דחה|דחתה|דחו|נדח[התו]|התקבל[וה]?|הצביע[וה]?|הורה|הורתה|הורו|"
    r"פתח[וה]?|סגר[וה]?|נפתח[וה]?|נסגר[וה]?|על[והת]|ירד[וה]?|העל[התוה]+|"
    r"הפחית[וה]?|קיצ[ץצו]+|שחרר[וה]?|שוחרר[וה]?|עצר[וה]?|תקפ[הו]?|תקף|הותקפ[וה]?|"
    r"שיגר[וה]?|יורט[וה]?|אירע[הו]?|פרצ[הו]|פרץ|זכ[התוו]+|הפסיד[וה]?|התפטר[וה]?|"
    r"מונה|מונתה|מונו|נפגש[וה]?|חתמ[הו]|חתם|הושג[וה]?|הוגש[וה]?|"
    r"הוגדר[וה]?|הכריז[וה]?|נחת[וה]?|יתקיים|תתקיים|תיפתח|תיסגר|"
    r"ישלם|תשלם|יפוצה|תפוצה|יואשם|יואשמו|ייחקר|ייחקרו|דורש[ת]?|"
    r"מקדם|מקדמת|הקפיא[וה]?|מתנגד[ת]?|מחדש[ת]?|שוחח[וה]?|הסכימ[הו]|הסכים|"
    r"אמר[וה]?|איימ[הו]|איים|מינ[הוו]|מינה|התגייס[וה]?|מתגייס[ת]?|"
    r"נכנס[וה]?|חצ[התוו]|חצה|יצא[וה]?|הגיע[וה]?|ביקר[וה]?|"
    r"התייחס[וה]?|קרא[וה]?|הדגיש[וה]?|הזהיר[וה]?|הכחיש[וה]?|"
    r"נמסר|הושע[התוו]|בוטל[וה]?|הוקפא[וה]?|חשד[וה]?|נחשד[וה]?|"
    r"חזר[וה]?|נדחתה|הוסר[וה]?|הוסרה|תוגבר[וה]?|תוגברה|היו|החל[וה]?|"
    r"יזומן|נועד[וה]?|נערכ[הו]|נערך|כינס[וה]?|השליכ[וה]|"
    r"זוהה|זוהו|זויפ[הו]|זויף|מזויף|הסיר[וה]?|סיכל[וה]?|חיסל[וה]?|"
    r"השמדנו|השמיד[וה]?|תקפנו|הותקף|פגע[וה]?|פגעה|חשפ[הו]|חשף|חושפ[ת]?|"
    r"חודש[וה]?|הופסק[וה]?|מופסק[ת]?|נסגרו|סוגר(?:ת|ים|ות)?|נאסר[וה]?|"
    r"הציג[וה]?|מציג(?:ת|ים|ות)?|הציע[וה]?|מציע(?:ה|ים|ות)?|המליצ[הו]|המליץ|"
    r"צופ[הות]|צופים|צפוי(?:ה|ים|ות)?|מעל[הות]|מעלים|עלו|אמד[וה]?|"
    r"בוחנ(?:ת|ים|ות)|בוחן|בדק[וה]?|שוקל(?:ת|ים|ות)?|מתכננ(?:ת|ים|ות)|מתכנן|"
    r"מאיימ(?:ת|ים|ות)|מאיים|מעיד(?:ה|ים|ות)?|הושמע[וה]?|הושעה|הושעו|"
    r"דורש(?:ת|ים|ות)?|מגנה|מגנים|גינ[הוו]|התנגד[וה]?|מתריע(?:ה|ים|ות)?|"
    r"מאשים|מאשימ(?:ה|ים|ות)|האשימ[הו]|נחקר[וה]?|הושפע[וה]?|"
    r"הותיר[וה]?|מאריך|האריך|האריכה|הוארך|הוסיף|הוסיפה|מרחיב|הרחיב[וה]?|"
    r"קבע[וה]?|סייר[וה]?|פנה|פנתה|פנו|חוסל[וה]?|דיבר[וה]?|הסביר[וה]?|פינו|פינתה|פונו|חילצו|חולצו|"
    r"ירש[וה]?|מכר[וה]?|קנ[הות]|ביטל[וה]?|"
    r"התקיים|התקיימה|התקיימו|השתייכ[וה]?|מתחיל(?:ה|ים|ות)?|החל[וה]?|"
    r"נתן|נתנה|נתנו|יקבל[וה]?|תתקבל|יוביל|תוביל|יובילו|יבנה|ייבנו|תבנה|יבנו))"
    r"(?!\w)",
    re.I,
)
ROLE = re.compile(
    r"(?<!\w)(?:(?:the )?(?:court|government|police|army|ministry|president|prime minister|foreign minister)|"
    r"(?:ראש הממשלה|שר הביטחון|שר החוץ|שר האוצר|המשטרה|הממשלה|הכנסת|הרמטכ[\"״]ל|"
    r"הוועדה|בית המשפט|משרד הבריאות|משרד המשפטים|כוחות הביטחון|מפקד המשטרה|דובר צה[\"״]ל))(?!\w)",
    re.I,
)
OPENING_FRAGMENT = re.compile(
    r"^(?:and|but|which|וגם|אבל|אלא|כי|שם|באותה עת|בשלב הזה)\b", re.I,
)
DEPENDENT_OPENING = re.compile(
    r"^(?:while|although|because|when|after|before|unless|if|בזמן ש|משום ש|לאחר ש|אחרי ש|כאשר|כשה|אם)\b",
    re.I,
)
TRAILING_VERB = re.compile(
    r"(?<!\w)(?:said|says|announced|reported|confirmed|revealed|launched|signed|plans|"
    r"approved|rejected|arrested|appointed|denied|ordered|filed|"
    r"אמר|אמרה|הודיע|הודיעה|מסר|דיווח|הכריז|אישר|אישרה|תקף|השליכו)$", re.I
)
FOOTER = re.compile(
    r"\s+(?:the post\b|subscribe to our\b|follow us\b|לצפייה בתכני\b|עקבו אחרינו\b|"
    r"עדכונים שוטפים בערוץ\b|הישארו מעודכנים\b|להורדת האפליקציה\b|להצטרפות\b|#[\w]+)",
    re.I,
)
UNSTRIPPED_HOOK = re.compile(
    r"^(?:צפו|תיעוד|דרמה|סערה|לא תאמינו|כך|זה מה|watch|breaking|dramatic|"
    r"what happened|what you need|here(?:['’]s| is)|you won['’]t believe)\b",
    re.I,
)
FEED_PLACEHOLDER = re.compile(r"^(?:story details unavailable|פרטי הידיעה אינם זמינים|untitled)$", re.I)
GENERIC_OUTCOME = re.compile(
    r"^(?:(?:a|the|its|an|new|major|important|significant)\s+)*"
    r"(?:changes?|measures?|development|decision|plan|proposal|update|announcement|next steps)$|"
    r"^(?:על\s+)?(?:את\s+)?(?:שינויים?|צעדים?|התפתחות|החלטה|תוכנית|מתווה|עדכון)"
    r"(?:\s+(?:חדש(?:ה|ים|ות)?|משמעותי(?:ת|ים|ות)?|חשוב(?:ה|ים|ות)?))?$",
    re.I,
)
ELLIPTICAL_PASSIVE = re.compile(
    r"\b(?:tapped|picked|selected|appointed|nominated|charged|accused|arrested|sentenced|injured|killed)\s+"
    r"(?:for|to|as|by|with|in)\b", re.I,
)
HEBREW_NO_SUBJECT = re.compile(r"^(?:את|על|אל|של|לפי|בעניין|בגלל|בעקבות|מטעם)\b")
UNSPECIFIED_ACTOR = re.compile(
    r"^(?:there|someone|something|somebody|a source|גורם|משהו|מישהו)$", re.I,
)
BRIEFING_CUE = re.compile(
    r"^(?:the plan|the proposal|the bill|the deal|the decision|the project|"
    r"התוכנית|ההצעה|ההסכם|ההחלטה|הפרויקט|המתווה)\b", re.I,
)
AFTERTHOUGHT = re.compile(r"\s+[–—-]\s+|;|\.(?=\s)")
VAGUE_PAYOFF = re.compile(r"\b(?:ביטל[וה]? (?:את )?הכו?ל|שינ[התוו] (?:את )?הכו?ל|changed everything)\b", re.I)
IMPLIED_SUBJECT = re.compile(r"^(?P<verb>ירשה|ירש|מכרה|מכר|קנתה|קנה|זכתה|זכה)\s")
PERSON_WORDS = {
    "ירשה": "אישה", "מכרה": "אישה", "קנתה": "אישה", "זכתה": "אישה",
    "ירש": "גבר", "מכר": "גבר", "קנה": "גבר", "זכה": "גבר",
}


def plain(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(str(value or ""))).strip()


def is_teaser(title: str) -> bool:
    return bool(TEASER.search(title) or EMOTION.search(title) or re.search(r"(?:\.\.\.+|…)\s*$", title))


def needs_lead(title: str, summary: str, headline: str) -> bool:
    return (
        len(summary) < 120 or is_teaser(title) or is_teaser(summary)
        or bool(VAGUE_PAYOFF.search(title)) or not headline or not fact_values(headline)
    )


def clean_clause(text: str) -> str:
    text = OUTLET_PREFIX.sub("", plain(text))
    while (trimmed := INTRO.sub("", text)) != text:
        text = trimmed
    # Avoid altering material inside a direct quotation.
    if not any(quote in text for quote in ('"', "״", "“", "”")):
        text = plain(EMOTION.sub("", text))
        # Keep the speech attribution while removing the judgment about whether
        # the speaker made a concession.
        text = re.sub(r"\badmits\b(?=\s)", "says", text, flags=re.I)
        text = re.sub(r"\badmitted\b(?=\s)", "said", text, flags=re.I)
    return text.strip(" \t:;,.–—-") if not text.endswith(("...", "…")) else text


def clauses(text: str):
    text = FOOTER.split(text, maxsplit=1)[0]
    protected = ABBREVIATION.sub(lambda match: match.group().replace(".", "\u2024"), text)
    for sentence in SENTENCE_BREAK.split(protected):
        sentence = sentence.replace("\u2024", ".").strip()
        if sentence and not sentence.endswith(("?", "？")):
            yield sentence
        elif sentence:
            # A factual lead can precede a separate question after a dash.
            head, separator, tail = sentence.partition(" - ")
            if separator and ACTION.search(head) and not QUALIFIER.search(tail):
                yield head


def compact_clause(clause: str) -> str:
    if len(clause) <= HEADLINE_LIMIT:
        return clause
    # Keep a complete leading clause only when the suffix is separable.
    # An attribution, qualification, or negation in the tail stays attached.
    for separator in re.finditer(r";|\s+[–—]\s+", clause):
        head = clause[:separator.start()].strip()
        if 24 <= len(head) <= HEADLINE_LIMIT and ACTION.search(head):
            tail = clause[separator.end():]
            if not QUALIFIER.search(tail) and not fact_values(tail) and not INCOMPLETE.search(head) and not TRAILING_VERB.search(head):
                return head
    return ""


def fact_values(text: str) -> set[str]:
    return {match.group().replace(",", "") for match in FACT_RE["Number"].finditer(text)}


def sentence_action(clause: str) -> re.Match[str] | None:
    """Find a predicate with a readable subject, including Hebrew verb-first sentences."""
    subject_start = 0
    if DEPENDENT_OPENING.search(clause):
        comma = clause.find(",")
        if comma < 0:
            return None
        subject_start = comma + 1
    hebrew = bool(HEBREW.search(clause))
    for action in ACTION.finditer(clause, subject_start):
        end = clause[action.end():].strip()
        subject = clause[subject_start:action.start()].strip(" –—-")
        if not subject:
            # For example, “אושרה חלוקת הוועדות בכנסת” has a post-verbal subject.
            if hebrew and end and not HEBREW_NO_SUBJECT.search(end):
                return action
            return None
        if subject.endswith(":"):
            # A named speaker can introduce a complete Hebrew verb-first statement.
            if hebrew and end and (
                action.group().endswith("נו") or not HEBREW_NO_SUBJECT.search(end)
            ):
                return action
            continue
        if UNSPECIFIED_ACTOR.fullmatch(subject):
            continue
        if not hebrew and ELLIPTICAL_PASSIVE.match(clause, action.start()):
            continue
        return action
    return None


def head_action(text: str) -> str:
    action = sentence_action(text)
    return action.group().casefold()[:3] if action else ""


def candidate(text: str) -> tuple[str, bool, int] | None:
    clause = clean_clause(text)
    if not clause or len(clause.split()) < 3 or BOILERPLATE.search(clause):
        return None
    if (FEED_PLACEHOLDER.fullmatch(clause) or UNSTRIPPED_HOOK.search(clause) or "?" in clause or "？" in clause
            or INCOMPLETE.search(clause) or UNRESOLVED.search(clause) or OPENING_FRAGMENT.search(clause)):
        return None
    clause = compact_clause(clause)
    if not clause:
        return None
    action = sentence_action(clause)
    if not action or TRAILING_VERB.search(clause):
        return None
    actors = set(alias_hits(clause, (*ENTITIES, *PEOPLE, *PLACES)))
    named = bool(actors or ROLE.search(clause) or ENGLISH_NAMES.search(clause))
    concrete = 2 * min(len(fact_values(clause)), 2)
    concrete += sum(bool(pattern.search(clause)) for kind, pattern in FACT_RE.items() if kind != "Number")
    if GENERIC_OUTCOME.fullmatch(clause[action.end():].strip(" :")):
        return None
    # A short declarative sentence is a valid fallback even when its actor
    # isn't in the local entity vocabulary. Prefer a supported named actor.
    return clause, named, concrete + bool(actors)


def related_excerpt(headline: str, excerpt: str) -> bool:
    """Keep the headline's principal event, attribution, and figures when upgrading it."""
    if not fact_values(headline) <= fact_values(excerpt):
        return False
    headline_qualifiers = {m.group().casefold() for m in QUALIFIER.finditer(headline)}
    if not headline_qualifiers <= {m.group().casefold() for m in QUALIFIER.finditer(excerpt)}:
        return False
    excerpt_terms = features(excerpt)
    if any(not features(part) & excerpt_terms for part in AFTERTHOUGHT.split(headline)[1:] if features(part)):
        return False
    headline_action, excerpt_action = ACTION.search(headline), ACTION.search(excerpt)
    if not headline_action or not excerpt_action:
        return len(features(headline) & features(excerpt)) >= 3
    if headline_action.group().casefold()[:3] != excerpt_action.group().casefold()[:3]:
        return False
    original_actor = headline[:headline_action.start()].strip().casefold()
    excerpt_actor = excerpt[:excerpt_action.start()].strip().casefold()
    shared_subject = features(original_actor) & features(excerpt_actor)
    shared_object = features(headline[headline_action.end():]) & features(excerpt[excerpt_action.end():])
    return bool(shared_object and (shared_subject or original_actor == excerpt_actor or len(shared_object) >= 2))


def same_story_words(first: str, second: str) -> bool:
    shared = features(first) & features(second)
    return len(shared) >= 2 and (any(term.startswith("@") for term in shared) or len(shared) >= 3)


def connected_detail(first: str, second: str) -> bool:
    """Keep adjacent key points only when the second sentence refers back to the first."""
    reference = BRIEFING_CUE.search(second)
    if reference and features(reference.group()) & features(first):
        return True
    first_entities = alias_hits(first, (*ENTITIES, *PEOPLE))
    second_entities = alias_hits(second, (*ENTITIES, *PEOPLE))
    return bool(first_entities.keys() & second_entities.keys()) and same_story_words(first, second)


def generate_factual_headline(title: str, summary: str = "", lead_text: tuple[str, ...] = ()) -> str:
    """Return a source-grounded headline, or an empty string when evidence is insufficient."""
    source_title = clean_clause(title)
    # Even when the outlet title is a fragment, a concrete amount, result, or
    # date is part of the story. A fluent excerpt that drops it is a downgrade.
    concrete_title = bool(
        source_title and not is_teaser(title) and not INCOMPLETE.search(source_title)
        and any(pattern.search(source_title) for kind, pattern in FACT_RE.items() if kind != "Number")
    )
    original = candidate(title)
    if original and is_teaser(title) and original[0] == plain(title):
        original = None
    # Restore a subject only when the article supplies an unambiguous noun for
    # the actor. Keep the original outcome, numbers, and mechanism intact.
    if original and (implied := IMPLIED_SUBJECT.match(original[0])):
        person = PERSON_WORDS[implied.group("verb")]
        context = " ".join((summary, *lead_text))
        other = "גבר" if person == "אישה" else "אישה"
        if re.search(rf"\b(?:ה)?{person}\b", context) and not re.search(rf"\b(?:ה)?{other}\b", context):
            restored = f"{person} {original[0]}"
            if len(restored) <= HEADLINE_LIMIT:
                original = (restored, original[1], original[2])
    summary_candidates = [found for sentence in clauses(summary) if (found := candidate(sentence))]
    if original and not summary_candidates and not lead_text:
        return original[0]
    options = []
    hebrew = bool(HEBREW.search(title))
    for priority, source in enumerate(dict.fromkeys((summary, *lead_text, title))):
        text = str(source or "").strip()
        if BOILERPLATE.search(text):
            continue
        sentences = tuple(clauses(text))
        for order, sentence in enumerate(sentences):
            found = candidate(sentence)
            if found:
                clause, structured, facts = found
                same_language = bool(HEBREW.search(clause)) == hebrew
                related = same_story_words(title, clause)
                # Scraped pages can put an unrelated next story in an <article> block.
                if source not in (title, summary) and not related:
                    if summary_candidates and not same_story_words(summary_candidates[0][0], clause):
                        continue
                    if not summary_candidates and (alias_hits(title, (*ENTITIES, *PEOPLE)) or ENGLISH_NAMES.search(title)):
                        continue
                if order + 1 < len(sentences) and (detail := candidate(sentences[order + 1])):
                    follow_up = detail[0]
                    if (len(clause) + len(follow_up) + 2 <= HEADLINE_LIMIT
                            and connected_detail(clause, follow_up)
                            and (fact_values(follow_up) - fact_values(clause)
                                 or head_action(clause) != head_action(follow_up))):
                        clause = f"{clause}. {follow_up}"
                        facts += max(1, detail[2])
                if concrete_title and not fact_values(source_title) <= fact_values(clause):
                    continue
                if original:
                    if not same_language or not related_excerpt(original[0], clause):
                        continue
                    if facts <= original[2]:
                        continue
                primary = bool(original) or order == 0 or related
                options.append((
                    same_language, primary, structured, -order, facts, -priority, -len(clause), clause,
                ))
    if options:
        return max(options)[-1]
    if original:
        return original[0]
    return source_title if concrete_title and len(source_title) <= HEADLINE_LIMIT else ""


def extract_lead(page: str) -> tuple[str, ...]:
    soup = BeautifulSoup(page, "html.parser")
    description = soup.find("meta", property="og:description")
    meta = plain(description.get("content", "")) if description else ""
    lead = [meta[:600]] if meta and not BOILERPLATE.search(meta) else []

    containers = soup.select("[itemprop='articleBody'], .article-body, .article-content")
    containers += soup.select("article") + soup.select("main, [role='main']")
    for container in containers:
        paragraphs = []
        for paragraph in container.select("p"):
            if paragraph.find_parent(["aside", "footer", "header", "nav", "figcaption"]):
                continue
            if any(
                re.search(r"cookie|newsletter|related[-_]|advertis|sidebar|share[-_]|caption", marker, re.I)
                for parent in (paragraph, *paragraph.parents)
                for marker in [str(parent.get("id", "")), " ".join(parent.get("class", ()))]
            ):
                continue
            text = plain(paragraph.get_text(" ", strip=True))
            if len(text) < 25 or BOILERPLATE.search(text):
                continue
            links = sum(len(a.get_text(" ", strip=True)) for a in paragraph.find_all("a"))
            if links > len(text) / 2 or text[:600] in paragraphs:
                continue
            paragraphs.append(text[:600])
            if len(paragraphs) == 2:
                break
        if paragraphs:
            lead.extend(paragraphs)
            break
    return tuple(dict.fromkeys(lead))


def pack_summary(summary: str, headline: str, lead: tuple[str, ...]) -> str:
    if not headline and not lead:
        return summary
    metadata = json.dumps({"headline": headline, "lead": lead}, ensure_ascii=False, separators=(",", ":"))
    return f"{METADATA_PREFIX}{metadata}\n{summary}"


def unpack_summary(value: str) -> tuple[str, str, tuple[str, ...]]:
    value = str(value or "")
    if not value.startswith(METADATA_PREFIX):
        return value, "", ()
    line, separator, summary = value.partition("\n")
    if separator:
        try:
            metadata = json.loads(line[len(METADATA_PREFIX):])
            headline, lead = metadata["headline"], metadata["lead"]
            if isinstance(headline, str) and isinstance(lead, list) and all(isinstance(x, str) for x in lead):
                return summary, headline, tuple(lead)
        except (TypeError, ValueError, KeyError):
            pass
    return value, "", ()
