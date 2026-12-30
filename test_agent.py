"""Tests that need no internet and no API key. Run: python -m pytest"""

import datetime as dt
import json
from types import SimpleNamespace as NS

import pytest

import agent
import chart
import tools


def fake_weather(monkeypatch, temperature, last="2026-12-24"):
    """Made-up weather: temperature(day) gives the value for each day since 1950."""
    first, end = dt.date(1950, 1, 1), dt.date.fromisoformat(last)
    days = [first + dt.timedelta(days=i) for i in range((end - first).days + 1)]
    data = {d: temperature(d) for d in days}
    monkeypatch.setattr(tools, "load_temperatures", lambda place: data)


def warm_2026(day):
    """Normal years alternate between -1 and 1, so normal is 0. 2026 is 3 degrees."""
    return 3.0 if day.year == 2026 else (1.0 if day.year % 2 else -1.0)


def test_warm_month(monkeypatch):
    fake_weather(monkeypatch, warm_2026)
    result = tools.compare_month_with_normal("Uppsala", 2026, 11)
    assert (result["average_temperature"], result["normal_temperature"], result["difference"]) == (3.0, 0.0, 3.0)
    assert result["warmer_than"] == "30 of the 30 normal years"
    assert result["verdict"] == "unusually warm"
    assert result["month_is_complete"]


def test_normal_and_cold_month(monkeypatch):
    fake_weather(monkeypatch, warm_2026)
    assert tools.compare_month_with_normal("Uppsala", 2025, 1)["verdict"] == "within the normal range"
    fake_weather(monkeypatch, lambda d: -warm_2026(d))
    assert tools.compare_month_with_normal("Uppsala", 2026, 1)["verdict"] == "unusually cold"


def test_unfinished_month_uses_the_same_days(monkeypatch):
    # Every year is 0 degrees until 24 December and 10 degrees after it.
    fake_weather(monkeypatch, lambda d: 10.0 if (d.month, d.day) > (12, 24) else 0.0)
    result = tools.compare_month_with_normal("Uppsala", 2026, 12)
    assert result["days_used"] == "1 to 24"
    assert not result["month_is_complete"]
    assert result["difference"] == 0


def test_month_with_many_missing_days_is_refused(monkeypatch):
    fake_weather(monkeypatch, warm_2026)
    data = tools.load_temperatures("Uppsala")
    for day in range(5, 20):
        del data[dt.date(2025, 10, day)]
    with pytest.raises(ValueError, match="Too many missing"):
        tools.compare_month_with_normal("Uppsala", 2025, 10)


def test_download_reads_smhi_files(monkeypatch):
    archive = "Station;Number\nUppsala;1\n\nx;y;Date;Temp;Quality;;Notes\na;b;2026-08-31;17.2;Y;;some text\n"
    recent = {"value": [{"ref": "2026-08-31", "value": "99"}, {"ref": "2026-09-01", "value": "-1.5"}]}

    def fake_get(url, timeout):
        return NS(status_code=200, raise_for_status=lambda: None, content=archive.encode(), json=lambda: recent)

    monkeypatch.setattr(tools.requests, "get", fake_get)
    assert tools._download(1) == {"2026-08-31": 17.2, "2026-09-01": -1.5}  # checked data wins


def test_trend(monkeypatch):
    # 0.05 degrees warmer every year is 0.5 per 10 years. The periods are 40 years apart.
    fake_weather(monkeypatch, lambda d: 0.05 * (d.year - 1950))
    result = tools.get_long_term_trend("Uppsala", 12)
    assert result["trend"] == "0.50 degrees C per 10 years"
    assert result["change_between_periods"] == 2.0
    assert result["years_used"] == "1950 to 2025"  # December 2026 is not complete


def test_bad_requests_are_refused(monkeypatch):
    with pytest.raises(ValueError, match="Unknown place"):
        tools.load_temperatures("Atlantis")
    fake_weather(monkeypatch, warm_2026)
    with pytest.raises(ValueError, match="No data"):
        tools.compare_month_with_normal("Uppsala", 2027, 1)
    with pytest.raises(ValueError, match="between 1 and 12"):
        tools.compare_month_with_normal("Uppsala", 2026, 13)


def test_number_check():
    evidence = '{"difference": -2.1, "average_temperature": 3.4, "normal_period": "1991 to 2020"}'
    assert agent.unsupported_numbers("It was 2.1 colder than in 1991-2020, at 3.4.", evidence) == []
    assert agent.unsupported_numbers("It was -3.4, or 5.5 below normal.", evidence) == ["-3.4", "5.5"]


class FakeClient:
    """Plays back prepared model replies instead of calling Groq."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.chat = NS(completions=NS(create=lambda **k: NS(choices=[NS(message=self.replies.pop(0))])))


def tool_call(name, **arguments):
    return NS(content=None, tool_calls=[NS(id="1", function=NS(name=name, arguments=json.dumps(arguments)))])


def text(content):
    return NS(content=content, tool_calls=None)


def test_agent_uses_tool_and_fixes_invented_number(monkeypatch):
    fake_weather(monkeypatch, warm_2026)
    client = FakeClient(tool_call("compare_month_with_normal", place="Uppsala", year=2026, month=11),
                        text("It was 9.9 degrees warmer."), text("It was 3.0 degrees warmer."))
    summary, log, checked = agent.run_agent(client, "model", "Was November 2026 in Uppsala warm?")
    assert checked and "3.0" in summary
    assert log[1]["unsupported_numbers"] == ["9.9"]
    assert agent.find_month(log) == ("Uppsala", 2026, 11)


def test_agent_stops_after_max_steps(monkeypatch):
    fake_weather(monkeypatch, warm_2026)
    call = tool_call("get_long_term_trend", place="Uppsala", month=11)
    _, _, checked = agent.run_agent(FakeClient(*[call] * agent.MAX_STEPS), "model", "Is it warm?")
    assert not checked


def test_tool_error_goes_back_to_model():
    assert "error" in agent.run_tool("no_such_tool", "{}")
    assert "error" in agent.run_tool("get_long_term_trend", "not json")


def test_chart_is_saved(monkeypatch, tmp_path):
    fake_weather(monkeypatch, warm_2026)
    chart.draw_chart("Uppsala", 2026, 12, tmp_path / "chart.png")
    assert (tmp_path / "chart.png").stat().st_size > 10_000


def test_service_follows_the_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("GROQ_API_KEY", "abc")
    assert agent.choose_service()[0] == "Groq"
    monkeypatch.setenv("GEMINI_API_KEY", "abc")
    assert agent.choose_service()[0] == "Gemini"


def test_gemini_signature_is_kept():
    call = tool_call("get_long_term_trend").tool_calls[0]
    assert "extra_content" not in agent.copy_call(call)
    call.extra_content = {"google": {"thought_signature": "abc"}}
    assert agent.copy_call(call)["extra_content"]["google"]["thought_signature"] == "abc"

def test_warmest_years(monkeypatch):
    def made_up_weather(day):
        if day.year == 2006:
            return 8.0
        if day.year == 2015:
            return 6.0
        return 1.0

    fake_weather(monkeypatch, made_up_weather)
    result = tools.get_warmest_years("Uppsala", 11, 2)
    assert result["warmest_years"] == ["2006: 8.0", "2015: 6.0"]
