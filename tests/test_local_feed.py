from headlines import pack_summary
from local_feed import merge_articles


def test_stale_local_excerpt_cannot_hide_a_refreshed_public_headline():
    article = {
        "url": "https://example.test/story",
        "published_at": "2026-12-22T13:27:00Z",
        "title": "A court ruling on an inheritance",
    }
    local = {**article, "id": "local:1", "_local_only": True, "summary": pack_summary("", "", ("Opening",))}
    remote = {**article, "id": "supabase-id", "summary": pack_summary("", "", ("Opening", "Ruling"))}
    assert merge_articles([remote], [local], 1) == [remote]

    local["summary"] = pack_summary("", "", ("Opening", "Ruling", "Costs"))
    assert merge_articles([remote], [local], 1) == [{**local, "id": "supabase-id", "_local_only": False}]
