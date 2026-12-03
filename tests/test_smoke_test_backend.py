from scripts import smoke_test_backend


def test_device_assessment_smoke_request_uses_a_longer_timeout(monkeypatch):
    observed = {}

    def fake_get_json(url, timeout):
        observed["url"] = url
        observed["timeout"] = timeout
        return 200, {"hardware": {}}

    monkeypatch.setattr(smoke_test_backend, "get_json", fake_get_json)

    status, payload = smoke_test_backend.get_device_assessment("http://127.0.0.1:8123")

    assert status == 200
    assert payload == {"hardware": {}}
    assert observed == {
        "url": "http://127.0.0.1:8123/api/device-assessment",
        "timeout": 30.0,
    }
