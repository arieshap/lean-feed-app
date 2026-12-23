from headlines import extract_lead, generate_factual_headline, needs_lead


def test_extra_numbers_cannot_swap_the_actor_or_append_another_event():
    title = "Haifa approved a housing project near the port"
    assert generate_factual_headline(title, "Ashdod approved a housing project near the port for 300 residents.") == title
    assert generate_factual_headline(title, title + ". Haifa police arrested 12 protesters near the port.") == title


def test_article_context_is_required_for_a_teaser_replacement():
    assert not generate_factual_headline("What happened to the airport expansion?", "Police arrested two suspects in Tel Aviv.")


def test_removes_video_prompt_without_changing_the_report():
    assert generate_factual_headline("המשטרה עצרה שלושה חשודים בחיפה | צפו") == "המשטרה עצרה שלושה חשודים בחיפה"


def test_removes_an_emotional_kicker_but_preserves_speaker_and_quotation():
    assert generate_factual_headline("לילה של אימה: שני בני אדם נפצעו בחיפה") == "שני בני אדם נפצעו בחיפה"
    assert generate_factual_headline('Cohen blasts Levy: "The budget is too high"') == (
        'Cohen criticizes Levy: "The budget is too high"'
    )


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


def test_latest_case_preserves_the_apartment_and_explains_the_whatsapp_ruling():
    title = "ירשה דירה ב-2.4 מיליון שקל - והודעת וואטסאפ אחת ביטלה הכול"
    summary = "אישה כתבה לאחיה בקבוצת הוואטסאפ המשותפת להם, במהלך דיונים על חלוקת הירושה."
    conclusion = "בפסק הדין נקבע כי העיזבון יחולק בהתאם להסכמות שתועדו בין האחים."
    assert generate_factual_headline(title, summary, (conclusion,)) == (
        "אישה ירשה דירה ב-2.4 מיליון שקל. בית המשפט קבע שהעיזבון יחולק לפי הסכמות האחים בוואטסאפ"
    )
    shares = "במסגרת השיחות התגבשה חלוקה שלפיה הבת תקבל 40% מהרכוש, ואילו כל אחד משני אחיה יקבל 30%."
    costs = "בנוסף, חויבה הבת לשלם לאחיה הוצאות משפט בסך 50 אלף שקל בתוך 30 יום."
    complete = generate_factual_headline(title, summary, (shares, conclusion, costs))
    assert ": 40% לה ו-30% לכל אח. היא חויבה ב-50 אלף שקל הוצאות משפט" in complete


def test_unrelated_cached_recommendation_does_not_override_rss_topic():
    title = "אשדוד ואשקלון התייקרו - ומה עם גוש דן? כך השתנו מחירי החניה"
    summary = "בעשר הערים המובילות בחניה בכחול-לבן נרשמה ירידה של 6% לעומת 2025."
    unrelated = '״המוגבלות היא רק במחשבה״: כך תמיר דודי חזר לגלוש ועלה לפודיום.'
    headline = generate_factual_headline(title, summary, (unrelated,))
    assert "6%" in headline and "חניה" in headline
    assert "דודי" not in headline


def test_question_fragment_without_punctuation_is_not_a_headline():
    assert generate_factual_headline("מה ראה בעלה כשיצא למרפסת ואיזו עצה קיבל בטלפון") == ""


def test_amount_with_wrong_currency_cannot_replace_the_headline():
    title = "The court awarded the driver 20,000 shekels after the dispute"
    summary = "The court awarded the driver $20,000 after the dispute in Haifa."
    assert generate_factual_headline(title, summary) == title


def test_related_actions_with_same_actor_share_one_grammatical_sentence():
    title = "Police seized weapons in Anata"
    summary = "Police seized 12 weapons in Anata. Police arrested two suspects in the weapons raid in Anata."
    assert generate_factual_headline(title, summary) == (
        "Police seized 12 weapons in Anata and arrested two suspects in the weapons raid in Anata"
    )


def test_long_aside_is_removed_without_dropping_main_result():
    title = "Shilo Adler tapped for Home Front Command advancement"
    summary = (
        "Reserve Col. Shilo Adler, who has held several senior public service roles, "
        "was selected to lead the Home Front Command's Ya'ara Division."
    )
    assert generate_factual_headline(title, summary) == (
        "Reserve Col. Shilo Adler was selected to lead the Home Front Command's Ya'ara Division"
    )


def test_extracts_article_outcome_and_ignores_recommendation_articles():
    paragraphs = "".join(f"<p>The court heard evidence from witness number {i} at the hearing.</p>" for i in range(1, 9))
    result = "The court ordered the agency to repay 12 million shekels by June."
    page = (
        f"<main><article>{paragraphs}<p>{result}</p>"
        "<article><p>An unrelated recommendation headline about surfing.</p></article>"
        "</article></main>"
    )
    lead = extract_lead(page)
    assert len(lead) == 6 and result in lead
    assert not any("surfing" in paragraph for paragraph in lead)


def test_tour_headline_names_liberman_and_keeps_the_briefing():
    title = 'בזמן שהוא מ"מ ראש הממשלה: ליברמן בעזה; "לחמאס אין עתיד ברצועה"'
    summary = 'שר הביטחון קיבל סקירה מבצעית על פירוק נשק חמאס • הנחה את הרמטכ"ל להיערך לתרחיש כישלון'
    lead = (
        'שר הביטחון וממלא מקום ראש הממשלה, אביגדור ליברמן, קיים היום (שלישי) סיור ברצועת עזה, '
        'יחד עם הרמטכ"ל רא"ל אייל זמיר ומפקדים נוספים. הסיור התקיים בזמן שראש הממשלה גדי איזנקוט '
        'שוהה בדרכו לוושינגטון, שם הוא צפוי להיפגש עם נשיא ארצות הברית דונלד טראמפ.'
    )
    assert generate_factual_headline(title, summary, (lead,)) == (
        'שר הביטחון אביגדור ליברמן סייר ברצועת עזה וקיבל סקירה מבצעית על פירוק נשק חמאס '
        'והנחה את הרמטכ"ל להיערך לתרחיש כישלון'
    )


def test_arrest_headline_describes_the_arrest_not_the_geography_aside():
    title = "שוב מעצר: אברך עריק הוסגר למשטרה הצבאית בדרום הארץ"
    summary = "משטרת התנועה עיכבה את האברך סמוך למושב בית עזרא • ארגוני הסיוע מעניקים סיוע משפטי וליווי למשפחה"
    lead = (
        "בשעה האחרונה (שלישי) הוסגר אברך בן תורה, הרב בניהו ב', לידי המשטרה הצבאית, "
        "לאחר שעוכב על ידי משטרת התנועה בסמיכות למושב בית עזרא שבדרום הארץ.",
        "כך נמסר הצהריים מטעם 'צבע שחור', המפעיל מערך התרעות על מעצרי בני ישיבות ברחבי הארץ, "
        "מושב בית עזרא נמצא קרוב לערים אשדוד ואשקלון.",
    )
    headline = generate_factual_headline(title, summary, lead)
    assert "הוסגר" in headline and "למשטרה הצבאית" in headline
    assert "בית עזרא" in headline
    assert "נמצא קרוב" not in headline
