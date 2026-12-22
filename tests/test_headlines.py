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


def test_noun_phrase_is_replaced_by_a_complete_sentence():
    summary = "The Haifa fire service evacuated 12 residents after a fire broke out in an apartment."
    assert generate_factual_headline("Fire in Haifa: 12 evacuations", summary) == summary.rstrip(".")


def test_hebrew_headline_can_have_a_subject_after_the_verb():
    sentence = "אושרה חלוקת הוועדות בכנסת"
    assert generate_factual_headline(sentence) == sentence


def test_hebrew_statement_keeps_the_parties_identified_in_its_attribution():
    title = 'צה"ל ושב"כ: השמדנו שני אתרים לייצור אמצעי לחימה'
    assert generate_factual_headline(title) == title


def test_adjacent_main_points_are_readable_together():
    title = "Jerusalem approved a housing plan"
    summary = "Jerusalem approved a housing plan. The plan will add 1,200 apartments in East Jerusalem."
    assert generate_factual_headline(title, summary) == summary.rstrip(".")


def test_truncated_and_dependent_clauses_are_not_headlines():
    assert generate_factual_headline("After the court approved the deal") == ""
    assert generate_factual_headline("Police arrested") == ""
    assert generate_factual_headline("Fire in Haifa: 12 injuries") == ""


def test_unrelated_article_page_content_is_not_used():
    title = "An update on the Netanyahu appointment"
    unrelated = "The city approved a plan to build 1,200 homes in Jerusalem."
    assert generate_factual_headline(title, "", (unrelated,)) == ""


def test_whatsapp_inheritance_story_keeps_amount_mechanism_and_actor():
    title = "ירשה דירה ב-2.4 מיליון שקל - והודעת וואטסאפ אחת ביטלה הכול"
    summary = (
        "את המילים הללו כתבה אישה בקבוצת הוואטסאפ המשותפת לה ולשני אחיה, במהלך דיונים על חלוקת הירושה. "
        "אלא שכאשר ביקשה לחזור בה מההסכמות, פנו אחיה לבית המשפט."
    )
    headline = generate_factual_headline(title, summary)
    assert headline.startswith("אישה ירשה דירה ב-2.4 מיליון שקל")
    assert "וואטסאפ" in headline
    assert not headline.startswith("אלא")


def test_standalone_excerpt_cannot_drop_concrete_facts_in_a_nominal_title():
    title = "A $2.4 million apartment inheritance and a WhatsApp dispute"
    summary = "The siblings filed a petition in court after discussing their father's will."
    assert generate_factual_headline(title, summary) == title
