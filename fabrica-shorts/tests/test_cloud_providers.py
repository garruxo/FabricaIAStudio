"""Pruebas de los adaptadores cloud de MASTER STUDIO AI."""

import maestro


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
        self.text = ""

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError("fake provider error")

    def json(self):
        return self.payload


def test_openai_cloud_adapter(monkeypatch):
    calls = []
    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse({"choices": [{"message": {"content": "respuesta OpenAI"}}]})
    monkeypatch.setattr(maestro.requests, "post", fake_post)
    result = maestro._cloud_completion({
        "provider": "openai", "enabled": True, "api_key": "test-key",
        "base_url": "https://api.openai.com/v1", "model": "gpt-test"
    }, "gpt-test", "system", "prompt")
    assert result == "respuesta OpenAI"
    assert calls[0][0] == "https://api.openai.com/v1/chat/completions"
    assert calls[0][1]["headers"]["Authorization"] == "Bearer test-key"


def test_anthropic_claude_cloud_adapter(monkeypatch):
    calls = []
    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse({"content": [{"type": "text", "text": "respuesta Claude"}]})
    monkeypatch.setattr(maestro.requests, "post", fake_post)
    result = maestro._cloud_completion({
        "provider": "anthropic", "enabled": True, "api_key": "test-key",
        "base_url": "https://api.anthropic.com", "model": "claude-test"
    }, "claude-test", "system", "prompt")
    assert result == "respuesta Claude"
    assert calls[0][0] == "https://api.anthropic.com/v1/messages"
    assert calls[0][1]["headers"]["x-api-key"] == "test-key"
    assert calls[0][1]["json"]["system"] == "system"


def test_gemini_cloud_adapter(monkeypatch):
    calls = []
    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": "respuesta Gemini"}]}}]})
    monkeypatch.setattr(maestro.requests, "post", fake_post)
    result = maestro._cloud_completion({
        "provider": "gemini", "enabled": True, "api_key": "test-key",
        "base_url": "https://generativelanguage.googleapis.com/v1beta", "model": "gemini-test"
    }, "gemini-test", "system", "prompt")
    assert result == "respuesta Gemini"
    assert calls[0][0].endswith("/models/gemini-test:generateContent")
    assert calls[0][1]["headers"]["x-goog-api-key"] == "test-key"
    assert calls[0][1]["json"]["systemInstruction"]["parts"][0]["text"] == "system"


def test_cloud_adapter_rejects_disabled_or_unconfigured_provider():
    from fastapi import HTTPException
    import pytest
    with pytest.raises(HTTPException) as error:
        maestro._cloud_completion({
            "provider": "openai", "enabled": False, "api_key": "",
            "model": "gpt-test"
        }, "gpt-test", "", "prompt")
    assert error.value.status_code == 503
