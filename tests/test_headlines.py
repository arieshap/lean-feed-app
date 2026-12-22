from headlines import generate_factual_headline, needs_lead


def test_vague_summary_yields_to_named_actor_action_and_count():
    title = "The government announced major changes"
    lead = "Jerusalem approved a plan to build 1,200 homes in the city’s east."
    assert generate_factual_headline(title, "", (lead,)) == lead.rstrip(".")


def test_existing_hebrew_headline_gains_the_article_figure():
    title = 'בנק ישראל הותיר את הריבית ללא שינוי'
    summary = 'בנק ישראל הותיר את הריבית ללא שינוי ברמה של 4.5%'
    assert generate_factual_headline(title, summary) == summary


def test_related_lead_can_add_a_plain_count_and_location():
    title = "The city approved a housing plan"
    summary = "Jerusalem approved a housing plan for 1,200 apartments in the east of the city."
    assert generate_factual_headline(title, summary) == summary.rstrip(".")


def test_unrelated_background_statistic_does_not_replace_the_news():
    title = "The Bank of Israel kept its interest rate unchanged"
    summary = "The Bank of Israel kept its interest rate unchanged. The Finance Ministry cut the housing budget by 12%."
    assert generate_factual_headline(title, summary) == title


def test_conflicting_report_does_not_override_a_stated_action():
    title = "The Bank of Israel kept its interest rate unchanged"
    summary = "The Bank of Israel cut its interest rate by 0.25 percentage points."
    assert generate_factual_headline(title, summary) == title


def test_detailed_lead_preserves_attribution_and_negation():
    lead = "Police said they did not block traffic in Jerusalem after the 6:30 protest."
    assert generate_factual_headline("Did police block traffic?", "", (lead,)) == lead.rstrip(".")


def test_unsupported_teaser_is_not_promoted_and_can_request_a_lead():
    title = "You won’t believe what happened next"
    headline = generate_factual_headline(title, "")
    assert headline == ""
    assert needs_lead(title, "", headline)
