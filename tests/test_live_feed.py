import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from collector import fetch_telegram


def test_telegram_keeps_recent_original_posts_and_links_to_the_post():
    now = datetime.now(timezone.utc)

    def post(number, days, owner="idf_telegram"):
        timestamp = (now - timedelta(days=days)).isoformat()
        return f"""
        <div class="tgme_widget_message" data-post="{owner}/{number}">
          <time datetime="{timestamp}"></time>
          <div class="tgme_widget_message_text">The IDF intercepted missiles over Haifa.<br>Police said nobody was injured.</div>
        </div>"""

    page = post(1, 8) + post(2, 1, "another_channel") + post(3, 0)

    async def read():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, text=page))
        async with httpx.AsyncClient(transport=transport) as client:
            return await fetch_telegram(client, "tg_idf", "idf_telegram")

    rows = asyncio.run(read())
    assert [row["url"] for row in rows] == ["https://t.me/idf_telegram/3"]
    assert rows[0]["title"] == "The IDF intercepted missiles over Haifa."
