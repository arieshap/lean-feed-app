from datetime import datetime, timezone

import pytest

from collector import (
    ARTICLE_HOSTS,
    NEUTRAL_FRAMING,
    normalize_item,
    sanitize_for_scoring,
    score_topic_framing,
    scoring_text,
)


@pytest.mark.parametrize(
    ("headline", "topic", "label", "sign"),
    [
        ("The cabinet called for a ceasefire", "security", "De-escalation & Diplomacy", -1),
        ("השרים קראו ללחץ צבאי ולהרתעה", "security", "Offensive & Deterrence", 1),
        ("ההצעה קראה לשוויון אזרחי ולזכויות מיעוטים", "nationalism", "Civic & Pluralist", -1),
        ("The cabinet backed applying sovereignty", "nationalism", "National Sovereignty", 1),
        ("The bill would allow civil marriage", "religion_state", "Separation & Civic Access", -1),
        ("הסיעה קראה לשמירה על ההלכה", "religion_state", "Halakhic & Tradition", 1),
        ("The plan raises the minimum wage", "money", "Welfare & Redistribution", -1),
        ("הממשלה מקדמת שוק חופשי ותחרות חופשית", "money", "Market & Fiscal Discipline", 1),
        ("The committee met on Monday", "money", NEUTRAL_FRAMING, 0),
    ],
)
def test_source_swap_leaves_framing_and_relevance_identical(headline, topic, label, sign):
    assert len(ARTICLE_HOSTS) == 14
    expected = score_topic_framing(headline, topic)
    assert expected.label == label
    assert ((expected.coordinate > 0) - (expected.coordinate < 0)) == sign
    assert -2 <= expected.coordinate <= 2
    assert expected.source_prior == "ignored"
    raw = {"title": headline, "published_at": datetime(2026, 12, 22, tzinfo=timezone.utc)}
    relevance = set()

    for channel, hosts in ARTICLE_HOSTS.items():
        base_url = f"https://{hosts[0]}/"
        row = normalize_item(channel, {**raw, "url": base_url + "example"}, base_url)
        assert row["channel_name"] == channel
        actual = score_topic_framing(scoring_text(row["title"], row["summary"]), topic)
        assert actual.label == expected.label
        assert actual.coordinate == expected.coordinate == row[f"lean_{topic}"] * 2
        relevance.add(row[f"score_{topic}"])

        decorated = f"@{channel} | By Staff Reporter: {headline} | {base_url}example"
        assert score_topic_framing(decorated, topic) == expected

    assert len(relevance) == 1


@pytest.mark.parametrize(
    ("text", "topic", "marker"),
    [
        ("The cabinet did not endorse a ceasefire", "security", "not"),
        ("The cabinet isn't endorsing a ceasefire", "security", "isn't"),
        ("A plan without military pressure", "security", "without"),
        ("Officials cited a lack of deterrence", "security", "lack of"),
        ("The cabinet discussed avoiding military pressure", "security", "avoiding"),
        ("הממשלה לא אישרה הפסקת אש", "security", "לא"),
        ("אין הסכמה על הפסקת אש", "security", "אין"),
        ("המתווה יצא לדרך בלי לחץ צבאי", "security", "בלי"),
        ("תוכנית ללא לחץ צבאי", "security", "ללא"),
        ("הימנעות מלחץ צבאי", "security", "הימנעות מ"),
    ],
)
def test_negated_terms_remain_visible_but_add_no_directional_weight(text, topic, marker):
    score = score_topic_framing(text, topic)
    assert score.label == NEUTRAL_FRAMING
    assert score.coordinate == 0
    assert len(score.evidence) == 1
    match = score.evidence[0]
    assert match.negation == marker
    assert match.contribution == 0
    assert sanitize_for_scoring(text)[match.start:match.end] == match.text


def test_negation_stays_in_its_clause_and_title():
    headline = "No ceasefire today, but military pressure will continue"
    result = score_topic_framing(headline, "security")
    assert result.label == "Offensive & Deterrence"
    assert [match.negation for match in result.evidence] == ["No", ""]

    text = scoring_text("The minister did not agree", "Talks focused on a ceasefire.")
    assert score_topic_framing(text, "security").label == "De-escalation & Diplomacy"
    assert score_topic_framing("Not only a ceasefire but also talks", "security").coordinate < 0


def test_balanced_and_overlapping_phrases():
    result = score_topic_framing("They discussed ceasefire and deterrence", "security")
    assert result.label == NEUTRAL_FRAMING and result.coordinate == 0
    result = score_topic_framing("Ceasefire talks resumed", "security")
    assert [item.text for item in result.evidence] == ["Ceasefire talks"]


@pytest.mark.parametrize(
    "metadata",
    [
        "<span class='byline'>Military Pressure</span>",
        "By Military Pressure - ",
        "Reporter: Military Pressure | ",
        "מאת לחץ צבאי: ",
        "הארץ | https://example.org/military-pressure | @ynet ",
    ],
)
def test_reporter_and_url_text_cannot_cast_a_framing_vote(metadata):
    headline = "The committee met on Monday."
    clean = sanitize_for_scoring(metadata + headline)
    assert clean == headline
    assert sanitize_for_scoring(clean) == clean
    assert score_topic_framing(clean, "security").evidence == ()


@pytest.mark.parametrize(
    "headline",
    [
        "<span class='byline'>Military Pressure</span><b>The committee met on Monday</b>",
        "By Military Pressure<br>The committee met on Monday",
        "מאת לחץ צבאי\nThe committee met on Monday",
    ],
)
def test_ingestion_removes_byline_markup_before_flattening(headline):
    row = normalize_item("ynet", {"title": headline, "url": "https://www.ynet.co.il/example"}, "https://www.ynet.co.il/")
    assert row["title"] == "The committee met on Monday"
    assert row["score_security"] == row["lean_security"] == 0
