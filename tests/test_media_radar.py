from media_radar import article_flags, comparison_flags, matches_filter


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


def test_statistical_gap_requires_a_claim_in_context():
    assert "stat_context" not in flags("Prices rose by 40%")
    assert "stat_context" in flags("Prices rose by 40%", "The cost of bus travel rose by 40% this year.")
    assert "stat_context" not in flags(
        "Prices rose by 40%", "The cost of bus travel rose by 40% from 10 shekels to 14 shekels.",
    )
    assert "stat_context" in flags("תמיכה של 40% בסקר", "בסקר נמצא כי 40% תומכים בהצעה.")
    assert "stat_context" not in flags(
        "תמיכה של 40% בסקר", "בסקר נמצא כי 40% תומכים בהצעה. המדגם כלל 600 משיבים.",
    )


def test_peer_caveat_must_apply_to_the_same_figure_and_claim():
    first = ("Outlet A", "Poll gives the draft bill 42% support", "The poll puts support for the draft bill at 42%.", ())
    peer = ("Outlet B", "Poll on draft bill", "According to preliminary poll results, support for the draft bill is 42%.", ())
    a, b = comparison_flags((first, peer))
    assert a["caveat_gap"][0].startswith("Context in Outlet B")
    assert "caveat_gap" not in b
    different = (*peer[:2], peer[2].replace("42%", "37%"), ())
    assert "caveat_gap" not in comparison_flags((first, different))[0]
    assert "caveat_gap" not in comparison_flags((first, (*peer[:2], "Officials estimated 42% of residents had lost internet access.", ())))[0]


def test_peer_reply_counts_only_when_subject_and_allegation_match():
    first = ("Outlet A", "Netanyahu accused of concealing the budget report",
             "The committee accused Netanyahu of concealing the budget report until the vote.", ())
    peer = ("Outlet B", "Netanyahu responds to budget allegation",
            "Netanyahu denied concealing the budget report until the vote.", ())
    assert comparison_flags((first, peer))[0]["reply_gap"][0].startswith("Response in Outlet B")
    assert "reply_gap" not in comparison_flags((first, (*peer[:2], peer[2].replace("Netanyahu", "Lapid"), ())))[0]
    attempted = (*first[:2], first[2] + " Netanyahu declined to comment.", ())
    assert "reply_gap" not in comparison_flags((attempted, peer))[0]


def test_peer_can_name_an_actor_left_out_of_passive_wording():
    first = ("Outlet A", "Protesters were arrested in Jerusalem", "Three protesters were arrested in Jerusalem after the protest.", ())
    peer = ("Outlet B", "Police arrested protesters", "Police arrested three protesters in Jerusalem after the protest.", ())
    assert comparison_flags((first, peer))[0]["agent_gap"][0].startswith("Actor named in Outlet B")
    attributed = (*first[:2], "Three protesters were arrested by police in Jerusalem after the protest.", ())
    assert "agent_gap" not in comparison_flags((attributed, peer))[0]
    assert "agent_gap" not in comparison_flags((first, ("Outlet A", *peer[1:])))[0]


def test_omission_counts_do_not_trigger_the_high_spin_filter():
    assert matches_filter(dict.fromkeys(("stat_context", "caveat_gap", "reply_gap"), ("cue",)), "hide_high")


def test_absolute_causal_claim_needs_context_and_is_suppressed_if_attributed():
    title = "The sole cause of the outage"
    assert "certainty" in flags(title, "The server upgrade was the sole cause of the outage.")
    assert "certainty" not in flags(title, "Investigators said the upgrade was the sole cause of the outage.")
