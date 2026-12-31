"""Tests for the API. They need no internet and no API key."""

from fastapi.testclient import TestClient

from api import app
from test_agent import fake_weather, warm_2026

client = TestClient(app)


def test_small_letters_work(monkeypatch):
    fake_weather(monkeypatch, warm_2026)
    response = client.get("/compare?place=uppsala&year=2026&month=11")
    assert response.status_code == 200
    assert response.json()["place"] == "Uppsala"
    assert response.json()["verdict"] == "unusually warm"


def test_wrong_month(monkeypatch):
    fake_weather(monkeypatch, warm_2026)
    response = client.get("/warmest?place=uppsala&month=13")
    assert response.status_code == 400