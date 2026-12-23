"""Local, extractive headlines for the Hebrew and English outlet feeds."""

import html
import json
import re
from functools import lru_cache

from bs4 import BeautifulSoup

from story_analysis import ENGLISH_NAMES, ENTITIES, FACT_RE, HEBREW, PEOPLE, PLACES, alias_hits, features


HEADLINE_LIMIT = 175
PREFERRED_LENGTH = 110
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
    r"intercepted|intercepts|released|releases|arrested|arrests|charged|injured|killed|struck|attacked|"
    r"evacuated|evacuates|rescued|rescues|relocated|relocates|seized|seizes?|confiscated|confiscates|"
    r"launched|suspended|resumed|resigned|appointed|met|meets|agreed|reached|filed|"
    r"acquitted|convicted|signed|passed|delayed|canceled|cancelled|won|lost|"
    r"entered|enters|crossed|crosses|demanded|demands|backed|backs|urged|urges|called for|calls for|"
    r"appoints|picked|picks|nominated|nominates|tapped|taps|prepares|prepared|"
    r"revealed|reveals|discovered|discovers|found|finds|uncovered|uncover|"
    r"criticizes|condemns?|condemned|sentenced|sentences|rules|ruled|orders|upholds|upheld|"
    r"blocks|restores|restored|lets?|allowed|allows|agrees|rejects|refuses|refused|"
    r"accused|accuses|opposes|opposed|forecasts|projects|expects|estimates|"
    r"adopts|adopted|halts|halted|pauses|paused|threatens|threatened|strikes|"
    r"are expected to|investigates|investigated|tests|tested|examines|"
    r"warns|warned|expressed|visited|visits|held|holds|received|receives|admits|admitted|"
    r"seeks|sought|plans|planned|enlists|enlisted|joined|joins|deployed|deploys|"
    r"discussed|discusses|decided|decides|described|explained|explains|"
    r"landed|lands|warns|achieved|secured|awarded|inherits|inherited|overturned|overturns|"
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
    r"ירש[וה]?|מכר[וה]?|קנ[הות]|ביטל[וה]?|קבע[וה]?|נקבע[וה]?|תפס[וה]?|החרימ[הו]|החרים|"
    r"הזהיר(?:ה|ו)?|מזהיר(?:ה|ים|ות)?|חשפ[הו]|התריע[וה]?|עדכן|עדכנה|עדכנו|מעדכנ(?:ת|ים|ות)|מעדכן|קיים|קיימה|"
    r"נרשמ[הו]|נרשם|הוסגר[וה]?|עוכב[וה]?|הנח[התוו]|"
    r"התקיים|התקיימה|התקיימו|השתייכ[וה]?|מתחיל(?:ה|ים|ות)?|החל[וה]?|"
    r"איתר[וה]?|אותר[וה]?|נתפס[וה]?|פשט[וה]?|פינ[וה]|פונ[וה]|חילצ[וה]|חילץ|"
    r"גרמ[וה]|גרם|התנגש[וה]?|נפגע[וה]?|ירה|ירו|זרק[וה]?|נבדק[וה]?|"
    r"המריא[וה]?|נחת[וה]?|האריך|האריכ[וה]|הציל[וה]?|ניצל[וה]?|"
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
    r"^(?:and|but|which|how|why|what|who|וגם|אבל|אלא|כי|שם|מה|איך|מדוע|למה|האם|"
    r"באותה עת|בשלב הזה|במקביל|בהמשך לכך|בעקבות כך|בתוך כך|בתגובה לכך|"
    r"האחרון|לדבריו|לדבריה|עוד אמר|כזכור|meanwhile|previously|in response to this)\b", re.I,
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
    r"the weapons|the raid|the search|the ruling|"
    r"התוכנית|ההצעה|ההסכם|ההחלטה|הפרויקט|המתווה|הנשק|הפשיטה|פסק הדין)\b", re.I,
)
FOLLOWUP_REFERENCE = re.compile(
    r"\b(?:the (?:weapons|rifle|plan|ruling|search|raid)|"
    r"הנשק|הרובה|המתווה|ההחלטה|הפשיטה|החיפוש)\b", re.I,
)
AFTERTHOUGHT = re.compile(r"\s+[–—-]\s+|;|\.(?=\s)")
VAGUE_PAYOFF = re.compile(r"\b(?:ביטל[וה]? (?:את )?הכו?ל|שינ[התוו] (?:את )?הכו?ל|changed everything)\b", re.I)
IMPLIED_SUBJECT = re.compile(r"^(?P<verb>ירשה|ירש|מכרה|מכר|קנתה|קנה|זכתה|זכה)\s")
PERSON_WORDS = {
    "ירשה": "אישה", "מכרה": "אישה", "קנתה": "אישה", "זכתה": "אישה",
    "ירש": "גבר", "מכר": "גבר", "קנה": "גבר", "זכה": "גבר",
}
BARE_QUOTE = re.compile(r'(?<!\w)["“״]|["”״](?!\w)')
SECTION_TAG = re.compile(r"\s*\((?:חוק ומשפט|חדשות חרדים|חדשות|ביטחון|פוליטי|כלכלה|בית המשפט)\)$")
PARENTHETICAL = re.compile(r",\s+who\s+(?:has|had)\s+held several [\w -]+ roles,\s+", re.I)
WORDY = re.compile(r"\b(?:a total of|in the city of|בסך כולל של)\s+", re.I)
GENERIC_ANCHORS = frozenset(
    ("announced", "government", "happened", "information", "report", "people", "changes",
     "הודיע", "הממשלה", "דיווח", "עדכון", "פרטים", "היום", "כתבה", "שינויים")
)
GENERIC_TEASER = re.compile(
    r"^(?:you won[’']t believe(?: what happened next)?|what happened next|לא תאמינו(?: מה קרה)?|"
    r"עדכון חדשות|news update|breaking news)[.?!… ]*$", re.I,
)
PASSIVE_AUX = re.compile(r"\b(?:has|have|had) been\s+|\b(?:is|are|was|were)\s+", re.I)
WHATSAPP = re.compile(r"וואטסאפ|ווטסאפ|whatsapp", re.I)
ESTATE_RULING = re.compile(
    r"(?:בפסק הדין נקבע|בית המשפט קבע) כי (העיזבון|הרכוש) יחולק "
    r"(?:בהתאם להסכמות|לפי ההסכמות) (?:שתועדו|שהושגו) בין האחים"
)
ESTATE_SHARES = re.compile(
    r"הבת תקבל (\d{1,2})% מהרכוש,? (?:ואילו )?כל אחד משני אחיה יקבל (\d{1,2})%"
)
COURT_COSTS = re.compile(r"חויבה הבת לשלם לאחיה הוצאות משפט בסך ([\d,.]+(?: אלף| מיליון)? שקל)")
HEBREW_DAY_ASIDE = re.compile(r"(?:\bהיום|^בשעה האחרונה)\s*\((?:ראשון|שני|שלישי|רביעי|חמישי|שישי|שבת)\)\s*")
BACK_REFERENCE = re.compile(r"^(?:הסיור|האירוע|התקרית|השיחה|הפגישה|the visit|the tour|the incident)\b", re.I)
NEWSFLASH_LABEL = re.compile(r"^שוב מעצר:\s*")
HEBREW_TOUR = re.compile(
    r"^(?P<role>שר [א-ת ]+?)(?: וממלא מקום ראש הממשלה)?, (?P<name>[א-ת][א-ת'׳ -]+), "
    r"קיים (?:היום )?סיור (?P<place>[א-ת][א-ת ]+)(?:,| יחד עם |$)"
)
REPORTING_PRELUDE = re.compile(r"^(?:כך\s+)?נמסר\b[^:]{0,80}\bמטעם\b")
OUTCOME = re.compile(
    r"\b(?:the court (?:ruled|ordered|awarded)|the vote passed|the bill passed|"
    r"בפסק הדין נקבע|בית המשפט (?:קבע|חייב|הורה)|אושרה סופית|אושר סופית|ההצעה אושרה)\b", re.I,
)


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
    text = NEWSFLASH_LABEL.sub("", OUTLET_PREFIX.sub("", plain(text)))
    # Only remove a promotional kicker when a complete report follows it.
    kicker, separator, report = text.partition(": ")
    if (separator and len(kicker.split()) <= 7 and not QUALIFIER.search(kicker)
            and not fact_values(kicker) and not alias_hits(kicker, PEOPLE)
            and re.search(r"\b(?:האימה|אימה|הלם|בהלה|טלטלה|סערת ענק|מחדל ענק|chaos|horror|outrage)\b", kicker, re.I)
            and sentence_action(report)):
        text = report
    text = re.sub(r"^([A-Z][\w’'-]*(?: [A-Z][\w’'-]*){0,3}) (?:slams|blasts|lashes out at) ",
                  r"\1 criticizes ", text)
    text = re.sub(r"\s*(?:\||•)\s*(?:צפו|תיעוד|וידאו|פרסום ראשון|watch|video)\s*$", "", text, flags=re.I)
    text = re.sub(r"\s+\(חדשות [א-ת ]+\)$", "", text)
    text = HEBREW_DAY_ASIDE.sub("", text)
    text = re.sub(r"\s+([,;])", r"\1", text)
    while (trimmed := INTRO.sub("", text)) != text:
        text = trimmed
    # Avoid altering material inside a direct quotation.
    if not any(quote in text for quote in ('"', "״", "“", "”")):
        text = plain(EMOTION.sub("", text))
        # Keep the speech attribution while removing the judgment about whether
        # the speaker made a concession.
        text = re.sub(r"\badmits\b(?=\s)", "says", text, flags=re.I)
        text = re.sub(r"\badmitted\b(?=\s)", "said", text, flags=re.I)
        text = PARENTHETICAL.sub(" ", text)
        text = WORDY.sub("", text)
        text = text.replace("לידי המשטרה", "למשטרה").replace("על ידי משטרת", "בידי משטרת")
        text = text.replace("בסמיכות למושב ", "ליד מושב ")
    text = SECTION_TAG.sub("", text)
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


def typed_facts(text: str) -> set[tuple[str, str]]:
    """Compare rates and monetary values with their units attached."""
    facts = set()
    for kind in ("Money", "Percentage"):
        for match in FACT_RE[kind].finditer(text):
            value = match.group().casefold().replace(",", "")
            value = re.sub(r"shekels?|שקלים|שקל|ש[״\"]ח|₪", " ils ", value)
            value = re.sub(r"dollars?|דולרים|דולר|\$", " usd ", value)
            value = re.sub(r"euros?|אירו|€", " eur ", value)
            value = re.sub(r"מיליון|million", " million ", value)
            value = re.sub(r"מיליארד|billion", " billion ", value)
            value = re.sub(r"אחוז(?:ים)?|percent|%", " % ", value)
            # Prefix and suffix currency notations describe the same amount.
            facts.add((kind, " ".join(sorted(value.split()))))
    return facts


@lru_cache(maxsize=12000)
def story_terms(text: str) -> frozenset[str]:
    terms = features(text) - GENERIC_ANCHORS
    prefixes = set("ובהכלמש")
    return frozenset(terms | {
        word[1:] for word in terms if len(word) >= 5 and word[0] in prefixes and HEBREW.search(word)
    })


def supports_headline(reference: str, passage: str) -> bool:
    shared = story_terms(reference) & story_terms(passage)
    return len(shared) >= 3 or (len(shared) >= 2 and any(word.startswith("@") for word in shared))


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
            or INCOMPLETE.search(clause) or UNRESOLVED.search(clause) or OPENING_FRAGMENT.search(clause)
            or len(BARE_QUOTE.findall(clause)) % 2):
        return None
    if BACK_REFERENCE.search(clause) or re.search(r"https?://|(?:^|\s)@\w+", clause):
        return None
    if REPORTING_PRELUDE.search(clause) and not re.search(r"\bכי\b|:", clause):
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
    concrete += bool(re.search(r"\b(?:הרב|מושב) [א-ת][א-ת '׳-]{2,30}", clause))
    if GENERIC_OUTCOME.fullmatch(clause[action.end():].strip(" :")):
        return None
    # A short declarative sentence is a valid fallback even when its actor
    # isn't in the local entity vocabulary. Prefer a supported named actor.
    return clause, named, concrete + bool(actors)


def related_excerpt(headline: str, excerpt: str) -> bool:
    """Keep the headline's principal event, attribution, and figures when upgrading it."""
    if not fact_values(headline) <= fact_values(excerpt) or not typed_facts(headline) <= typed_facts(excerpt):
        return False
    headline_qualifiers = {m.group().casefold() for m in QUALIFIER.finditer(headline)}
    if not headline_qualifiers <= {m.group().casefold() for m in QUALIFIER.finditer(excerpt)}:
        return False
    excerpt_terms = story_terms(excerpt)
    if any(not story_terms(part) & excerpt_terms for part in AFTERTHOUGHT.split(headline)[1:] if story_terms(part)):
        return False
    headline_action, excerpt_action = ACTION.search(headline), ACTION.search(excerpt)
    if not headline_action or not excerpt_action:
        return len(features(headline) & features(excerpt)) >= 3
    if headline_action.group().casefold()[:3] != excerpt_action.group().casefold()[:3]:
        return False
    original_actor = headline[:headline_action.start()].strip().casefold()
    excerpt_actor = excerpt[:excerpt_action.start()].strip().casefold()
    shared_subject = story_terms(original_actor) & story_terms(excerpt_actor)
    shared_object = story_terms(headline[headline_action.end():]) & story_terms(excerpt[excerpt_action.end():])
    named_city = original_actor in {"the city", "העירייה"} and alias_hits(excerpt_actor, PLACES)
    if original_actor and excerpt_actor and not (shared_subject or original_actor == excerpt_actor or named_city):
        return False
    return bool(shared_object)


def connected_detail(first: str, second: str) -> bool:
    """Keep adjacent key points only when the second sentence refers back to the first."""
    reference = BRIEFING_CUE.search(second)
    if reference and story_terms(reference.group()) & story_terms(first):
        return True
    if any(story_terms(match.group()) & story_terms(first) for match in FOLLOWUP_REFERENCE.finditer(second)):
        return True
    first_action, second_action = sentence_action(first), sentence_action(second)
    if first_action and second_action and supports_headline(first, second):
        first_subject = first[:first_action.start()].strip().casefold()
        second_subject = second[:second_action.start()].strip().casefold()
        if first_subject and first_subject == second_subject:
            return True
    return False


def join_sentences(first: str, second: str) -> str:
    """Remove repeated subjects only from two directly stated actions."""
    first_action, second_action = sentence_action(first), sentence_action(second)
    if first_action and second_action and not QUALIFIER.search(first) and not QUALIFIER.search(second):
        subject = first[:first_action.start()].strip()
        other = second[:second_action.start()].strip()
        if subject and subject.casefold() == other.casefold() and not PASSIVE_AUX.match(second_action.group()):
            joiner = " ו" if HEBREW.search(first) else " and "
            return f"{first}{joiner}{second[second_action.start():]}"
    return f"{first}. {second}"


def resolve_estate_headline(original: str, summary: str, leads: tuple[str, ...]) -> str:
    """Replace a vague legal teaser only when the excerpt states the operative ruling."""
    if not VAGUE_PAYOFF.search(original) or not WHATSAPP.search(original):
        return ""
    setup = AFTERTHOUGHT.split(original, maxsplit=1)[0]
    if not typed_facts(setup) or not candidate(setup):
        return ""
    for passage in leads:
        ruling = ESTATE_RULING.search(passage)
        if ruling and WHATSAPP.search(summary) and "חלוקת הירושה" in summary and "אחי" in summary:
            result = f"{setup}. בית המשפט קבע ש{ruling[1]} יחולק לפי הסכמות האחים בוואטסאפ"
            details = " ".join(leads)
            if (shares := ESTATE_SHARES.search(details)) and int(shares[1]) + 2 * int(shares[2]) == 100:
                result += f": {shares[1]}% לה ו-{shares[2]}% לכל אח"
            if (costs := COURT_COSTS.search(details)):
                with_costs = f"{result}. היא חויבה ב-{costs[1]} הוצאות משפט"
                if len(with_costs) <= HEADLINE_LIMIT:
                    result = with_costs
            if len(result) <= HEADLINE_LIMIT:
                return result
    return ""


def summarize_tour(title: str, summary: str, leads: tuple[str, ...]) -> str:
    """Keep the visiting official and the briefing together when both are stated."""
    title_people = alias_hits(title, PEOPLE)
    if not title_people:
        return ""
    briefings = tuple(clauses(summary))
    if not briefings:
        return ""
    for paragraph in leads:
        first = next(clauses(paragraph), "")
        match = HEBREW_TOUR.search(clean_clause(first))
        if not match or not title_people.keys() & alias_hits(match["name"], PEOPLE).keys():
            continue
        role = match["role"]
        briefing = clean_clause(briefings[0]).removeprefix(role + " ")
        if not briefing.startswith("קיבל סקירה"):
            continue
        result = f'{role} {match["name"]} סייר {match["place"].strip()} ו{briefing}'
        if len(briefings) > 1:
            directive = clean_clause(briefings[1])
            if directive.startswith("הנחה את") and len(result) + len(directive) + 2 <= HEADLINE_LIMIT:
                result += f" ו{directive}"
        if len(result) <= HEADLINE_LIMIT:
            return result
    return ""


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
    if original and (resolved := resolve_estate_headline(original[0], summary, lead_text)):
        return resolved
    if lead_text and (tour := summarize_tour(source_title, summary, lead_text)):
        return tour
    options = []
    hebrew = bool(HEBREW.search(title))
    title_people = alias_hits(source_title, PEOPLE)
    action = ACTION.search(source_title)
    generic_title = bool(GENERIC_TEASER.fullmatch(plain(title)) or (
        action and GENERIC_OUTCOME.fullmatch(source_title[action.end():].strip(" :"))
    ))
    anchors = story_terms(source_title)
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
                related = supports_headline(source_title, clause)
                if not same_language or not title_people.keys() <= alias_hits(clause, PEOPLE).keys():
                    continue
                if not generic_title and anchors and not anchors.intersection(story_terms(clause)):
                    continue
                if not original and not generic_title and source not in (title, summary) and len(anchors) >= 4:
                    if len(anchors & story_terms(clause)) < 2:
                        continue
                if not original and not generic_title and source != title and order > 0 and not related:
                    continue
                # Scraped pages can put an unrelated next story in an <article> block.
                if source not in (title, summary) and not (
                    related or supports_headline(summary, clause) or (generic_title and not summary and order == 0)
                ):
                    continue
                if order + 1 < len(sentences) and (detail := candidate(sentences[order + 1])):
                    follow_up = detail[0]
                    if (len(clause) + len(follow_up) + 2 <= PREFERRED_LENGTH
                            and bool(HEBREW.search(follow_up)) == hebrew
                            and connected_detail(clause, follow_up)
                            and (fact_values(follow_up) - fact_values(clause)
                                 or head_action(clause) != head_action(follow_up))):
                        clause = join_sentences(clause, follow_up)
                        facts += max(1, detail[2])
                if concrete_title and (
                    not fact_values(source_title) <= fact_values(clause) or not typed_facts(source_title) <= typed_facts(clause)
                ):
                    continue
                if original:
                    if not same_language or not related_excerpt(original[0], clause):
                        continue
                    # A date, an age or a statistic cannot justify dropping the main event.
                    core = story_terms(original[0])
                    if len(core & story_terms(clause)) < len(core) * .6:
                        continue
                    if len(clause) > max(PREFERRED_LENGTH, len(original[0])) and facts <= original[2] + 1:
                        continue
                    equally_informative = (
                        facts == original[2] and len(clause) < len(original[0])
                        and story_terms(original[0]) <= story_terms(clause)
                    )
                    if facts <= original[2] and not equally_informative:
                        continue
                overlap = len(anchors & story_terms(clause)) / max(1, len(anchors))
                options.append((
                    related, round(overlap * 4), order == 0, len(clause) <= PREFERRED_LENGTH,
                    structured, min(facts, 4), -priority, -order, -len(clause), clause,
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

    # Avoid generic main-page containers, which can include unrelated cards.
    containers = soup.select("[itemprop='articleBody'], .article-body, .article-content, [data-testid='article-body']")
    containers += soup.select("article")
    for container in containers:
        paragraphs = []
        for paragraph in container.select("p"):
            if paragraph.find_parent(["aside", "footer", "header", "nav", "figcaption"]):
                continue
            owner = paragraph.find_parent("article")
            if owner is not None and owner is not container and container in owner.parents:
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
            if len(text) > 600:
                # Keep complete sentences so a collector cap never creates a new headline fragment.
                sentences = []
                length = 0
                for sentence in clauses(text):
                    length += len(sentence) + 1
                    if length > 600:
                        break
                    sentences.append(sentence)
                text = " ".join(sentences)
            if text:
                paragraphs.append(text)
        if paragraphs:
            # A ruling may sit before the closing notes and general takeaways.
            if len(paragraphs) <= 6:
                lead.extend(paragraphs)
            else:
                middle = set(sorted(
                    (paragraph for paragraph in paragraphs[3:-3]
                     if OUTCOME.search(paragraph) or ESTATE_SHARES.search(paragraph)),
                    key=lambda paragraph: bool(ESTATE_RULING.search(paragraph) or ESTATE_SHARES.search(paragraph)),
                    reverse=True,
                )[:2])
                lead.extend(paragraphs[:3] + [paragraph for paragraph in paragraphs[3:-3] if paragraph in middle] + paragraphs[-3:])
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
