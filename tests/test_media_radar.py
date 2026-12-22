from media_radar import article_flags


def flags(title, summary="", lead=(), url="https://example.test/news/item"):
    return article_flags(title, summary, lead, url)


def test_metadata_alone_does_not_confirm_a_flag():
    assert not flags("Humiliating defeat", "Humiliating defeat.")


def test_body_wording_confirms_an_editorial_cue_found_in_metadata():
    result = flags(
        "A humiliating defeat for the government",
        lead=("The government suffered a humiliating defeat on the budget vote.",),
    )
    assert result["emotional"] == ("humiliating defeat",)


def test_quote_negation_and_literal_context_do_not_count_as_editorial_framing():
    assert "emotional" not in flags(
        "A catastrophic failure",
        'The minister called the outage a "catastrophic failure" in an interview.',
    )
    assert "emotional" not in flags("A collapse in Haifa", "The bridge collapse blocked traffic for two hours.")
    assert "emotional" not in flags("Disaster", "Officials said there was no disaster.")


def test_anonymous_attribution_requires_a_reported_claim():
    assert "anonymous" not in flags("Officials attend meeting", "Officials arrived at the meeting on Monday.")
    assert "anonymous" in flags("Officials confirm agreement", "Officials said the two sides had reached an agreement.")


def test_campaign_mention_needs_an_unattributed_promotional_claim():
    assert "advocacy" not in flags("New campaign starts", "The campaign began on Monday.")
    assert "advocacy" in flags("New campaign starts", "The campaign is a groundbreaking breakthrough for the sector.")
    assert "advocacy" not in flags(
        "New campaign starts", "The group said its campaign was a groundbreaking breakthrough.",
    )


def test_information_question_and_labeled_opinion_do_not_flag():
    assert "opinion" not in flags("When do trains resume?", "Trains will resume tomorrow at noon.")
    assert "opinion" not in flags(
        "The worst decision", "It was the worst decision on record.", url="https://example.test/opinion/item",
    )


def test_hebrew_context_distinguishes_attribution_and_emotional_wording():
    assert "anonymous" in flags("גורם מדיני", "גורם מדיני אמר כי הושג הסכם.")
    assert "emotional" not in flags("כישלון מהדהד", 'השר אמר כי מדובר ב"כישלון מהדהד".')
    assert "emotional" in flags("כישלון מהדהד", "המהלך הסתיים בכישלון מהדהד של הקואליציה.")
