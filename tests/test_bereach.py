import pytest

from account_research import http
from account_research.sources import all_tools, bereach


def test_write_endpoints_are_unreachable():
    with pytest.raises(PermissionError):
        bereach._post("/message/linkedin", {"text": "hi"})
    with pytest.raises(PermissionError):
        bereach._post("/connect/linkedin/profile", {})


def test_employees_shapes_request(monkeypatch):
    seen = {}

    def fake(url, body, headers=None, namespace=""):
        seen.update(url=url, body=body, headers=headers)
        return {"items": [{"name": "Ada", "currentTitle": "VP Eng", "headline": "",
                           "location": "", "profileUrl": "u", "imageUrl": ""}]}

    monkeypatch.setattr(http, "post_json", fake)
    monkeypatch.setenv("BEREACH_API_KEY", "brc_test")
    out = bereach.employees("acme.com", ["VP Engineering"])
    assert seen["url"].endswith("/public/employees")
    assert seen["body"] == {"company": "acme.com", "keywords": ["VP Engineering"], "count": 25}
    assert seen["headers"] == {"Authorization": "Bearer brc_test"}
    assert out[0]["name"] == "Ada" and "imageUrl" not in out[0]


def test_tools_registered():
    names = {t.name for t in all_tools()}
    assert {"linkedin_people_at_company", "linkedin_company_posts", "company_events"} <= names
