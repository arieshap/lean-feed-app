"""Deterministic comparison of the headlines and summaries available in the feed."""

import html
import math
import re
import unicodedata
from collections import Counter
from datetime import timedelta
from functools import lru_cache


HEBREW = re.compile(r"[א-ת]")
STOP_WORDS = set("""
    a an and are as at be been but by for from had has have he her his in into is it its of on or said
    she that the their them they this to was were will with would about after amid before over more
    new news report reports says israel israeli today video breaking watch update latest live first
    של על את עם אל גם בין או כי אם אך כל לא כן רק לפי נגד עוד הוא היא הם הן היה היו תהיה כך למה
    זה זו זאת אלה אלו בהם בהן אשר תוך לאחר לפני בעקבות לקראת במהלך היום חדשות ישראל ישראלי
    בישראל כאן מבזק מבזקים דיווח דיווחים עדכון צפו כתבה וידאו
""".split())
OUTLETS = (
    "times of israel", "israel national news", "arutz sheva", "ynet", "kan 11", "kan news",
    "n12", "mako", "reshet 13", "channel 13", "channel 14", "i24news", "i24 news", "c14",
    "ידיעות אחרונות", "טיימס אוף ישראל", "ערוץ שבע", "ערוץ 7", "כאן חדשות", "כאן 11",
    "חדשות 12", "חדשות 13", "עכשיו 14", "ערוץ 14", "רשת 13", "וויינט", "מאקו",
    "israel hayom", "globes", "davar", "kikar hashabbat", "shakuf", "the seventh eye",
    "ישראל היום", "גלובס", "דבר ראשון", "אתר החדשות דבר", "כיכר השבת", "שקוף", "העין השביעית",
)
PLACES = (
    ("gaza strip", "gaza", "רצועת עזה", "עזה"), ("west bank", "judea and samaria", "יהודה ושומרון"),
    ("jerusalem", "ירושלים"), ("tel aviv", "תל אביב"), ("beirut", "ביירות"),
    ("lebanon", "לבנון"), ("iran", "איראן"), ("tehran", "טהראן"), ("syria", "סוריה"),
    ("damascus", "דמשק"), ("egypt", "מצרים"), ("cairo", "קהיר"), ("rafah", "רפיח"),
    ("khan yunis", "khan younis", "חאן יונס"), ("haifa", "חיפה"), ("ramallah", "רמאללה"),
    ("jenin", "ג'נין", "ג׳נין"), ("jericho", "יריחו"), ("washington", "וושינגטון"),
    ("ben gurion airport", "נתב״ג", 'נתב"ג'), ("red sea", "ים סוף"),
    ("beersheba", "beer sheva", "באר שבע"), ("eilat", "אילת"), ("ashkelon", "אשקלון"),
    ("sderot", "שדרות"), ("nablus", "שכם"), ("hebron", "חברון"), ("golan heights", "רמת הגולן"),
    ("saudi arabia", "סעודיה"), ("yemen", "תימן"), ("qatar", "קטר", "קטאר"),
    ("france", "צרפת"), ("paris", "פריז"), ("united states", "ארצות הברית", "ארה״ב", 'ארה"ב'),
)
ENTITIES = (
    ("idf", "israel defense forces", "צה״ל", 'צה"ל', "צהל"),
    ("hamas", "חמאס"), ("hezbollah", "חיזבאללה", "חזבאללה"), ("houthis", "חות'ים", "חות׳ים"),
    ("shin bet", "שב״כ", 'שב"כ'), ("mossad", "המוסד"), ("magen david adom", "מד״א", 'מד"א'),
    ("supreme court", "high court", "בג״ץ", 'בג"ץ', "בית המשפט העליון"),
    ("bank of israel", "בנק ישראל"), ("knesset", "כנסת"), ("united nations", "או״ם", 'או"ם'),
    ("netanyahu", "נתניהו"), ("eisenkot", "איזנקוט", "אייזנקוט"), ("trump", "טראמפ"),
    ("liberman", "lieberman", "ליברמן"), ("lapid", "לפיד"), ("el sisi", "sisi", "א סיסי", "סיסי"),
    ("yair golan", "יאיר גולן"), ("ben gvir", "בן גביר"), ("smotrich", "סמוטריץ"),
    ("gantz", "גנץ"), ("israel katz", "ישראל כץ"), ("tony blair", "טוני בלייר"),
)
EVENT_TERMS = (
    ("ceasefire", "truce", "הפסקת אש"), ("hostage deal", "עסקת חטופים"),
    ("hostage", "hostages", "חטופים", "חטוף"), ("airstrike", "airstrikes", "תקיפה אווירית"),
    ("strike", "strikes", "struck", "attacked", "תקף", "תקפה", "תקיפה", "תקיפות", "הותקף"),
    ("missile", "missiles", "rocket", "rockets", "טיל", "טילים", "רקטות"),
    ("shooting", "ירי"), ("arrest", "arrested", "מעצר", "נעצר", "נעצרו"),
    ("budget", "תקציב", "התקציב"), ("interest rate", "שיעור הריבית", "ריבית"),
    ("tax cuts", "הפחתת מסים"), ("haredi draft", "גיוס חרדים"), ("judicial reform", "רפורמה משפטית"),
    ("protest", "protests", "demonstration", "demonstrations", "הפגנה", "הפגנות", "מחאה"),
    ("earthquake", "רעידת אדמה"), ("explosion", "blast", "פיצוץ"),
    ("injured", "wounded", "פצועים", "נפצעו"), ("killed", "נהרגו", "הרוגים"),
    ("demilitarization", "פירוז"), ("appointment", "appoints", "מינוי"),
)
EVENT_KEYS = {"@" + names[0] for names in EVENT_TERMS}
LOADED = (
    "outrageous", "shocking", "devastating", "massacre", "betrayal", "chaos", "slammed",
    "condemned", "blasted", "furious", "outrage", "מזעזע", "מחריד", "כאוס", "טבח", "בגידה",
    "שערורייה", "סערה", "זעם", "זועם", "תקף בחריפות", "השתולל",
)
PROCEDURAL = (
    "said", "stated", "reported", "confirmed", "announced", "approved", "reviewed", "investigated",
    "voted", "filed", "agreed", "אמר", "מסר", "דיווח", "אישר", "הודיע", "הצביע", "בדק",
    "הגיש", "סיכם", "נמסר",
)
ATTRIBUTIONS = (
    "idf spokesperson", "military spokesperson", "police spokesperson", "prime minister",
    "defense minister", "finance minister", "foreign minister", "senior official", "officials",
    "official familiar with the matter", "sources familiar with the matter", "diplomatic source",
    "security official", "government source", "anonymous source", "unnamed official", "sources said",
    "גורם מדיני", "גורמים מדיניים", "גורם ביטחוני", "בכיר במערכת הביטחון", "גורם המעורה בפרטים",
    "בכיר", "בכירים", "דובר צה״ל", 'דובר צה"ל', "דובר המשטרה", "ראש הממשלה", "שר הביטחון",
    "שר החוץ", "שר האוצר", "לפי גורמים", "מקור אנונימי", "גורמים המעורים בפרטים",
)
GENERIC_LABELS = (
    "צעירים", "תושבים", "מפגינים", "פעילים", "גורמים", "אנשים", "חשודים",
    "young people", "youths", "residents", "protesters", "activists", "people", "suspects",
)
IDENTITY_LABELS = (
    "ערבים", "פלסטינים", "יהודים", "ישראלים", "מתנחלים", "פעילי שמאל", "פעילי ימין",
    "מחבלים", "חמושים", "חמאס", "חיזבאללה", "חרדים",
    "arabs", "palestinians", "jews", "israelis", "settlers", "left-wing activists",
    "right-wing activists", "terrorists", "militants", "hamas", "hezbollah", "haredim",
)
OFFICIAL_TITLES = (
    "ראש הממשלה", "השר", "השרה", "שר הביטחון", "שר האוצר", "שר החוץ", "הרמטכ״ל", 'הרמטכ"ל',
    "הרמטכל", "הנשיא", "השופט", "השופטת", "שופטי בג״ץ", 'שופטי בג"ץ',
    "prime minister", "president", "defense minister", "chief of staff", "judge",
    "justice", "minister", "supreme court justices",
)
DISMISSIVE_LABELS = (
    "הנאשם", "הדיקטטור", "הקיצוני", "radical", "dictator", "extremist", "the accused",
)
ANONYMOUS_ATTRIBUTIONS = (
    "גורם מדיני", "גורמים מדיניים", "גורם ביטחוני", "בכיר במערכת הביטחון",
    "גורם המעורה בפרטים", "גורמים המעורים בפרטים", "מקור אנונימי",
    "senior official", "unnamed official", "officials", "security official", "government source",
    "anonymous source", "sources familiar with the matter",
)
FRAMING_PAIRS = (
    ("Military wording", ("חיסל", "חוסל", "סיכל", "סוכל", "neutralized", "eliminated", "foiled"),
     ("הרג", "נהרג", "תקף", "killed", "struck", "attacked")),
    ("Judicial wording", ("רפורמה", "רפורמה משפטית", "judicial reform"),
     ("מהפכה משפטית", "הפיכה משטרית", "judicial overhaul", "judicial coup")),
    ("Speech wording", ("הסתה", "מסית", "incitement", "incited"), ("ביקורת", "ביקר", "criticism", "criticized")),
)
PEOPLE = tuple(group for group in ENTITIES if group[0] in {
    "netanyahu", "eisenkot", "trump", "liberman", "lapid", "el sisi",
    "yair golan", "ben gvir", "smotrich", "gantz", "israel katz", "tony blair",
}) + (("baharav miara", "בהרב מיארה", "מיארה"), ("isaac amit", "יצחק עמית", "עמית"))


def direction(text):
    return "rtl" if HEBREW.search(text) else "ltr"


def article_language(text):
    letters = [char for char in text if char.isalpha()]
    return "he" if sum(bool(HEBREW.match(char)) for char in letters) * 2 > len(letters) else "en"


def article_text(row):
    values = (str(row.get(field) or "").strip() for field in ("title", "summary"))
    return "\n".join(dict.fromkeys(value for value in values if value))


@lru_cache(maxsize=512)
def phrase_pattern(phrase):
    # Hebrew conjunctions/articles commonly attach to named entities.
    prefix = r"[ובכלמהש]{0,2}" if HEBREW.search(phrase) else ""
    parts = re.split(r"[\s\-־]+", phrase)
    body = r"[\s\-־]+".join(re.escape(part) for part in parts)
    return re.compile(rf"(?<!\w){prefix}({body})(?!\w)", re.IGNORECASE)


def phrase_hits(text, phrases):
    return sorted(
        {match.group(1) for phrase in phrases for match in phrase_pattern(phrase).finditer(text)},
        key=str.casefold,
    )


def alias_hits(text, groups):
    hits = {}
    for names in groups:
        for name in names:
            match = phrase_pattern(name).search(text)
            if match:
                hits[names[0]] = match.group(1)
                break
    return hits


def features(value):
    value = re.sub(r"https?://\S+|#[\w]+", " ", html.unescape(value))
    value = unicodedata.normalize("NFKC", value).casefold()
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    for outlet in OUTLETS:
        value = phrase_pattern(outlet).sub(" ", value)
    entities = alias_hits(value, (*PLACES, *ENTITIES))
    event_terms = alias_hits(value, EVENT_TERMS)
    tokens = set(re.findall(r"[^\W\d_]{3,}", value)) - STOP_WORDS
    return tokens | {"@" + name for name in (*entities, *event_terms)}


def cluster_stories(rows):
    """Greedy complete-link clustering. Every pair must fit the four-hour window."""
    def order(row):
        return row["_published_local"].timestamp(), str(row["id"])

    recent = sorted((row for row in rows if row.get("_published_local") is not None), key=order)
    feature_pairs = []
    for row in recent:
        headline = row.get("_display_headline", ("",))[0]
        headline_terms = features(row["title"])
        if headline and headline != row["title"]:
            headline_terms |= features(headline)
        feature_pairs.append((headline_terms, headline_terms | features(article_text(row)[:900])))
    frequencies = Counter(token for _, full in feature_pairs for token in full)
    weights = {token: 1 / math.sqrt(count) for token, count in frequencies.items()}
    text_weights = [math.fsum(weights[token] for token in full) for _, full in feature_pairs]
    window = timedelta(hours=4).total_seconds()
    groups = []
    active = []

    def similarity(a, b):
        head_a, text_a = feature_pairs[a]
        head_b, text_b = feature_pairs[b]
        shared = text_a & text_b
        headline_shared = head_a & head_b
        if len(shared) < 3 or len(headline_shared) < 2:
            return 0.0
        entities = {token for token in shared if token.startswith("@")}
        lexical = (shared - entities)
        # Aliases cover cross-language matches. Require a specific multi-term overlap,
        # and discount generic terms that recur throughout the current feed.
        if len(entities) < 3 and len(lexical) < 2:
            return 0.0
        weight = math.fsum(weights[token] for token in shared)
        size = math.sqrt(text_weights[a] * text_weights[b])
        headline_overlap = len(headline_shared) / max(1, min(len(head_a), len(head_b)))
        shared_headline_aliases = {token for token in headline_shared if token.startswith("@")}
        alias_match = 0.0
        if (len(shared_headline_aliases & EVENT_KEYS) >= 1
                and len(shared_headline_aliases - EVENT_KEYS) >= 2):
            alias_count = min(
                sum(token.startswith("@") for token in head_a),
                sum(token.startswith("@") for token in head_b),
            )
            alias_match = 0.66 * len(shared_headline_aliases) / alias_count
        return max(weight / size, 0.7 * headline_overlap, alias_match)

    timestamps = [row["_published_local"].timestamp() for row in recent]
    for index, timestamp in enumerate(timestamps):
        active = [
            group for group in active
            if timestamp - timestamps[group[0]] <= window
        ]
        best_group, best_match = None, 0.40
        for group in active:
            match = min(similarity(previous, index) for previous in group)
            if match > best_match:
                best_group, best_match = group, match
        if best_group is None:
            best_group = []
            groups.append(best_group)
            active.append(best_group)
        best_group.append(index)

    result = [(row,) for row in rows if row.get("_published_local") is None]
    result.extend(tuple(recent[index] for index in group) for group in groups)
    return result


NUMBER = r"\d+(?:[,.]\d+)*"
FACT_PATTERNS = {
    "Date or time": r"\b(?:\d{1,2}:\d{2}|\d{4}-\d{2}-\d{2}|\d{1,2}[/.]\d{1,2}(?:[/.]\d{2,4})?|\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December|בינואר|בפברואר|במרץ|באפריל|במאי|ביוני|ביולי|באוגוסט|בספטמבר|באוקטובר|בנובמבר|בדצמבר))\b",
    "Money": rf"(?:[₪$€£]\s*{NUMBER}(?:\s+(?:million|billion|מיליון|מיליארד))?|\b{NUMBER}\s*(?:(?:million|billion|thousand|מיליון|מיליארד|אלף)\s+)?(?:shekels?|dollars?|euros?|שקלים|שקל|דולרים|דולר|אירו|ש[״\"]ח)\b)",
    "Percentage": rf"\b{NUMBER}\s*(?:%|percent\b|אחוז(?:ים)?\b)",
    "Casualties": rf"\b(?:{NUMBER}\s+(?:(?:people|civilians|soldiers|בני אדם|אנשים|חיילים)\s+)?(?:were\s+)?(?:killed|dead|injured|wounded|הרוגים|פצועים|נהרגו|נפצעו)|(?:killed|injured|wounded|נהרגו|נפצעו)\s+{NUMBER})\b",
    "Number": rf"(?<!\w){NUMBER}(?!\w)",
}
FACT_RE = {kind: re.compile(pattern, re.IGNORECASE) for kind, pattern in FACT_PATTERNS.items()}
QUOTE = re.compile(r'(?<!\w)["“„״]([^"“”„״\n]{5,280})["”״](?!\w)')
ENGLISH_NAMES = re.compile(r"\b(?:[A-Z][a-z]{2,}(?:[-’'][A-Z]?[a-z]+)?\s+){1,2}[A-Z][a-z]{2,}\b")
SPEECH_VERBS = r"(?i:said|told|stated|announced|confirmed|added|אמר|מסר|הודיע|אישר|הוסיף)"
ANONYMOUS_CONTEXT = re.compile(
    r"\b(?:גורמים בסביבת(?:\s+[א-ת]+){0,2}|sources close to(?:\s+[A-Z][a-z]+){0,2})"
)


def name_treatment(text, entities):
    """Find role/name adjacency for the same person across differently worded articles."""
    treatment = {}
    roles = (*OFFICIAL_TITLES, *DISMISSIVE_LABELS)
    role_matches = [
        (role, match) for role in roles for match in phrase_pattern(role).finditer(text)
    ]
    for names in entities:
        mentions = []
        for name in names:
            for mention in phrase_pattern(name).finditer(text):
                nearby = [
                    (role, marker) for role, marker in role_matches
                    if 0 <= mention.start() - marker.end() <= 18
                    and len(text[marker.end():mention.start()].strip().split()) <= 2
                    and not re.search(r"[.!?,;:\n]", text[marker.end():mention.start()])
                ]
                if nearby:
                    role, marker = min(nearby, key=lambda entry: (mention.start() - entry[1].end(), entry[1].start()))
                    style = "Dismissive label" if role in DISMISSIVE_LABELS else "With title"
                    mentions.append((style, text[marker.start():mention.end()]))
                else:
                    mentions.append(("Name only", mention.group(1)))
        if mentions:
            # Prefer a title anywhere in the excerpt over later surname shorthand.
            treatment[names[0]] = min(mentions, key=lambda item: (
                item[0] == "Name only", -len(item[1]), item[1]
            ))
    return treatment


def quote_weights(text, speakers):
    """Count only quoted words with an adjacent, explicit speech attribution."""
    weights = Counter()
    people = {observed.casefold(): canonical for canonical, observed in alias_hits(text, PEOPLE).items()}
    unattributed = 0
    for quote in QUOTE.finditer(text):
        before, after = text[max(0, quote.start() - 110):quote.start()], text[quote.end():quote.end() + 110]
        word_count = len(re.findall(r"\b\w+\b", quote.group(1)))
        for speaker in sorted(speakers, key=lambda value: (-len(value), value.casefold())):
            person = re.escape(speaker)
            if re.search(rf"(?<!\w)(?:(?:{person}\s+{SPEECH_VERBS}|{SPEECH_VERBS}\s+{person})\s*[:,—\-]?|{person}\s*:)\s*$", before, re.I) or re.match(
                rf"^[\s,.:—\-]*(?:{person}\s+{SPEECH_VERBS}|{SPEECH_VERBS}\s+{person})(?!\w)", after, re.I
            ):
                weights[(people.get(speaker.casefold(), speaker.casefold()), speaker)] += word_count
                break
        else:
            unattributed += word_count
    return dict(weights), unattributed


def evidence(row):
    text = re.sub(r"https?://\S+", " ", article_text(row))
    facts = {}
    occupied = set()
    for kind, pattern in FACT_RE.items():
        for match in pattern.finditer(text):
            span = set(range(*match.span()))
            if occupied & span:
                continue
            occupied.update(span)
            value = match.group().strip()
            normalized = re.sub(r"(?<=\d),(?=\d{3}\b)", "", value.casefold())
            if kind == "Percentage":
                normalized = re.search(NUMBER, normalized).group()
            if kind == "Casualties":
                quantity = re.search(NUMBER, normalized).group()
                outcome = "injured" if re.search(r"injured|wounded|פצועים|נפצעו", normalized) else "killed"
                normalized = f"{quantity} {outcome}"
            facts.setdefault((kind, normalized), value)
    for canonical, observed in alias_hits(text, PLACES).items():
        facts[("Location", canonical)] = observed
    names = alias_hits(text, (*ENTITIES, *PLACES))
    removed = text
    for outlet in OUTLETS:
        removed = phrase_pattern(outlet).sub(" ", removed)
    named_entities = set(names.values())
    named_entities.update(ENGLISH_NAMES.findall(removed))
    speakers = set()
    for name in named_entities:
        subject = re.escape(name)
        if re.search(
            rf'(?<!\w)(?:{subject}\s+{SPEECH_VERBS}(?!\w)|{SPEECH_VERBS}\s+{subject}(?!\w)|{subject}\s*:\s*["“„״])',
            removed,
        ):
            speakers.add(name)
    people = list(PEOPLE)
    aliases = {name.casefold() for group in PEOPLE for name in group}
    for name in sorted(named_entities, key=lambda value: (value.casefold(), value)):
        if " " in name and name.casefold() not in aliases and name in speakers:
            people.append((name.casefold(), name))
    attributed_words, other_quoted_words = quote_weights(removed, speakers)
    return {
        "facts": facts,
        "loaded": phrase_hits(text, LOADED),
        "procedural": phrase_hits(text, PROCEDURAL),
        "attributions": phrase_hits(text, ATTRIBUTIONS),
        "speakers": sorted(speakers, key=str.casefold),
        "quotes": list(dict.fromkeys(QUOTE.findall(text))),
        "entities": sorted(named_entities, key=str.casefold),
        "generic_labels": phrase_hits(text, GENERIC_LABELS),
        "identity_labels": phrase_hits(text, IDENTITY_LABELS),
        "titles": phrase_hits(text, OFFICIAL_TITLES),
        "name_treatment": name_treatment(text, people),
        "quote_weights": attributed_words,
        "unattributed_words": other_quoted_words,
        "framing_pairs": {
            label: (phrase_hits(text, first), phrase_hits(text, second))
            for label, first, second in FRAMING_PAIRS
        },
        "anonymous": sorted(set(phrase_hits(text, ANONYMOUS_ATTRIBUTIONS)) | set(ANONYMOUS_CONTEXT.findall(text))),
    }


MATERIALITY_SECTIONS = {
    "identity": "Identity labels",
    "naming": "Titles and quote weight",
    "framing": "Contrasting wording",
    "facts": "Figures and attribution",
}
POLL_TERMS = ("poll", "polling", "survey", "סקר", "סקרים")
BUDGET_TERMS = ("budget", "תקציב")
SOURCE_TERMS = frozenset(("officials", "sources said", "בכיר", "בכירים"))


def comparable_figures(row, signals):
    """Use a single figure per metric to avoid treating unrelated figures as conflicts."""
    text = article_text(row)
    figures = {}
    for (kind, normalized), surface in signals["facts"].items():
        if kind == "Casualties":
            quantity, outcome = normalized.split()
            figures.setdefault(outcome, set()).add(quantity)
        elif kind == "Percentage" and phrase_hits(text, POLL_TERMS):
            figures.setdefault("poll percentage", set()).add(normalized)
        elif kind == "Money" and phrase_hits(text, BUDGET_TERMS):
            # Normalize common currency and scale spellings before comparing.
            number = re.search(NUMBER, surface)
            if not number:
                continue
            try:
                amount = float(number.group().replace(",", ""))
            except ValueError:
                continue
            currencies = (
                ("ILS", r'₪|shekels?|שקלים|שקל|ש[״"]ח'),
                ("USD", r'\$|dollars?|דולרים|דולר'),
                ("EUR", r'€|euros?|אירו'),
                ("GBP", r'£'),
            )
            currency = next((code for code, pattern in currencies if re.search(pattern, surface, re.I)), None)
            for scale, pattern in (
                (10**9, r"billion|מיליארד"), (10**6, r"million|מיליון"), (10**3, r"thousand|אלף")
            ):
                if re.search(pattern, surface, re.I):
                    amount *= scale
                    break
            if currency:
                figures.setdefault(f"{currency} budget amount", set()).add(amount)
    return {kind: next(iter(values)) for kind, values in figures.items() if len(values) == 1}


def materiality(records):
    """Score the strongest pair of different outlets against explicit evidence rules.

    Stored excerpts are incomplete. An unmatched mention, a raw text difference or
    an outlet's framing baseline alone earns no points.
    """
    prepared = []
    for row, signals in records:
        quotes = Counter()
        for (person, _), words in signals["quote_weights"].items():
            quotes[person] += words
        anonymous = {term.casefold() for term in signals["anonymous"]} - SOURCE_TERMS
        named = {
            canonical for canonical, spelling in alias_hits(" ".join(signals["speakers"]), PEOPLE).items()
            if spelling
        }
        if not named:
            named = {speaker.casefold() for speaker in signals["speakers"]}
        prepared.append((row["channel_name"], signals, quotes, anonymous, named, comparable_figures(row, signals)))

    best_score, best_reasons, best_pair = 0, (), ()
    for index, (channel, signals, quotes, anonymous, named, figures) in enumerate(prepared):
        for other, peer, peer_quotes, peer_anonymous, peer_named, peer_figures in prepared[index + 1:]:
            if channel == other:
                continue
            reasons = []
            vague = signals["generic_labels"] and not signals["identity_labels"]
            peer_vague = peer["generic_labels"] and not peer["identity_labels"]
            if (vague and peer["identity_labels"]) or (peer_vague and signals["identity_labels"]):
                reasons.append(("identity", 35, "General vs explicit group labels"))

            names = signals["name_treatment"]
            peer_names = peer["name_treatment"]
            title_changes = [
                {style, peer_names[person][0]} for person, (style, _) in names.items()
                if person in peer_names and style != peer_names[person][0]
            ]
            if title_changes:
                dismissive = any("Dismissive label" in styles for styles in title_changes)
                reasons.append(("naming", 40 if dismissive else 30, "Different titles for the same person"))
            # Compare quote weighting only where both excerpts have attributable speech.
            if quotes and peer_quotes and any(
                abs(quotes[person] - peer_quotes[person]) >= 12
                and max(quotes[person], peer_quotes[person]) >= 2 * min(quotes[person], peer_quotes[person])
                for person in quotes.keys() | peer_quotes.keys()
            ):
                reasons.append(("naming", 30, "Substantially different quoted word counts"))

            for label, (first, second) in signals["framing_pairs"].items():
                peer_first, peer_second = peer["framing_pairs"][label]
                if (first and not second and peer_second and not peer_first) or (
                    second and not first and peer_first and not peer_second
                ):
                    reasons.append(("framing", 35, f"Different {label.lower()}"))

            changed_figures = sorted({
                metric for metric in figures.keys() & peer_figures.keys()
                if figures[metric] != peer_figures[metric]
            })
            if changed_figures:
                reasons.append(("facts", 45, "Differing figures for " + ", ".join(changed_figures)))
            if (anonymous and not named and peer_named and not peer_anonymous) or (
                peer_anonymous and not peer_named and named and not anonymous
            ):
                reasons.append(("facts", 35, "Named vs anonymous attribution"))
            elif named and peer_named and named.isdisjoint(peer_named):
                reasons.append(("facts", 20, "Different named speakers"))

            # Count each evidence family once. Several phrasings of the same
            # contrast should not push a near-duplicate across the threshold.
            family_scores = {}
            for family, points, _ in reasons:
                family_scores[family] = max(points, family_scores.get(family, 0))
            score = min(100, sum(family_scores.values()))
            if score > best_score:
                best_score, best_reasons, best_pair = score, tuple(reasons), (channel, other)
    return best_score, best_reasons, best_pair
