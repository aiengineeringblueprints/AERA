import importlib

import requests


def test_package_imports() -> None:
    assert importlib.import_module("aera") is not None
    assert importlib.import_module("aera.grader") is not None
    assert importlib.import_module("aera.analysis") is not None


def test_mock_server_roundtrip(mock_server) -> None:
    mock_server.set("GET", "/ping", 200, {"ok": True})
    response = requests.get(mock_server.url + "/ping", timeout=2)
    assert response.json() == {"ok": True}
    assert mock_server.request_log[-1][:2] == ("GET", "/ping")
