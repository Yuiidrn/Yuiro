import json
from datetime import UTC, date, datetime

import pytest

from yuiro.agent.first_response import current_search_query
from yuiro.context.search_evidence import compact_briefing, is_generic_briefing, requested_day
from yuiro.tools.web_tool import SearchUnavailable, WebSearchTool


def test_day_window_respects_shanghai_midnight_and_explicit_history():
    now = datetime(2026, 11, 25, 16, 1, tzinfo=UTC)
    assert requested_day("今天有什么大事", now) == date(2026, 11, 26)
    assert requested_day("昨天有什么大事", now) == date(2026, 11, 25)
    assert requested_day("2026年11月20日发生什么", now) == date(2026, 11, 20)
    assert requested_day("2026-11-20到2026-11-26的新闻", now) is None
    assert requested_day("2026年11月20日至26日有哪些新闻", now) is None
    assert current_search_query("2026年11月20日发生了什么大事") == "2026年11月20日发生了什么大事"
    assert current_search_query('最新Python版本') == '最新Python版本'
    assert current_search_query('最近一周有什么新闻') == '最近一周有什么新闻'
    with pytest.raises(ValueError):
        requested_day("2026-13-40的新闻", now)


@pytest.mark.parametrize(
    "query,expected",
    [
        ("今天发生了什么大事", True),
        ("昨天有什么趣事", True),
        ("2026-11-20有什么大事", True),
        ("今天AI发生了什么大事", False),
        ("今天北京有什么新闻", False),
        ("今日新闻", False),
    ],
)
def test_briefing_never_discards_named_topic(query, expected):
    assert is_generic_briefing(query) is expected


def test_compact_evidence_keeps_five_dates_and_ids_as_valid_json():
    rows = [
        {
            "source_id": f"S{i}",
            "title": "标题" * 100,
            "snippet": "内容" * 400,
            "url": "https://example.org/" + "x" * 4000,
            "published_at": "2026-11-26",
            "freshness": "fresh",
        }
        for i in range(1, 6)
    ]
    data = {
        "status": "ok",
        "note": "x" * 10000,
        "as_of": "2026-11-26",
        "retrieval": {"mode": "daily_briefing"},
        "results": rows,
    }
    output = compact_briefing(json.dumps(data, ensure_ascii=False))
    assert len(output) <= 1950
    result = json.loads(output)
    assert [r["source_id"] for r in result["results"]] == ["S1", "S2", "S3", "S4", "S5"]
    assert all(r["published_at"] == "2026-11-26" for r in result["results"])
    assert result["event_time_verified"] is False
    assert all(r["snippet"] for r in result["results"])


@pytest.mark.asyncio
async def test_briefing_failure_and_empty_keep_request_contract():
    class Provider:
        async def search(self, query, top_k):
            raise SearchUnavailable("fixture")

    result = json.loads(
        await WebSearchTool(provider=Provider()).run({"query": "今天有什么大事"}, "test")
    )
    assert result["status"] == "error"
    assert result["retrieval"]["mode"] == "daily_briefing"

    class Empty:
        async def search(self, query, top_k):
            return {"results": []}

    result = json.loads(
        await WebSearchTool(provider=Empty()).run({"query": "昨天有什么趣事"}, "test")
    )
    assert result["status"] == "empty"
    assert result["retrieval"]["mode"] == "daily_briefing"


@pytest.mark.asyncio
async def test_explicit_day_publication_match_is_not_event_verification():
    class Provider:
        async def search(self, query, top_k):
            return {
                "results": [
                    {
                        "url": "https://a.test/1",
                        "published_at": "2026-11-20",
                        "title": "历史报道",
                        "snippet": "当日文章",
                    }
                ]
            }

    result = json.loads(
        await WebSearchTool(provider=Provider()).run({"query": "2026年11月20日的科技新闻"}, "test")
    )
    assert result["as_of"] == "2026-11-20"
    assert result["freshness"] == "fresh"
    assert result["event_time_verified"] is False


@pytest.mark.asyncio
async def test_named_date_query_keeps_topic_and_requires_evidence():
    calls = []

    class Provider:
        async def search(self, query, top_k):
            calls.append(query)
            return {"results": [{"title": "AI", "url": "https://a.test/1"}]}

    result = json.loads(await WebSearchTool(provider=Provider()).run(
        {"query": "今天AI发生了什么大事"}, "test"))
    assert calls == ["今天AI发生了什么大事"]
    assert result["retrieval"]["mode"] == "dated_query"
    assert json.loads(compact_briefing(json.dumps(result)))["results"][0]["source_id"] == "S1"
