"""`acct positioning`: proposals are checked against the pages and the notes, and nothing is
written until approved."""

import pytest

from account_research import http, knowledge, llm
from account_research.stages import refresh
from account_research.stages.refresh import Change, Changes

NOTES = {
    "positioning.md": "# Devin positioning\n\n## Product line\n- **Devin**: the cloud agent.\n"
                      "- **DeepWiki**: docs over codebases.\n\n## Partners\nRule.\n- **Acme**: partner.\n",
    "use_cases.md": "# Use cases\n",
    "customers.md": "# Customers\n",
}
PAGE = ("Cognition today launched Devin Review, which reviews every pull request before a human does. "
        "DeepWiki now answers questions across many repositories at once. " * 6)


@pytest.fixture
def kb(tmp_path, monkeypatch):
    for name, text in {**NOTES, "sources.md": "# Sources\n- https://devin.ai/\n- https://devin.ai/blank\n"}.items():
        (tmp_path / name).write_text(text)
    monkeypatch.setattr(knowledge, "path", lambda name: tmp_path / name)
    monkeypatch.setattr(http, "try_page", lambda url: {"url": url, "text": PAGE if url == "https://devin.ai/" else
                                                       "<div id=root></div>"})
    agent_calls = []
    monkeypatch.setattr(llm, "agent", lambda prompt, **kw: agent_calls.append(prompt))
    return tmp_path, agent_calls


GOOD_NEW = Change(file="positioning.md", section="Product line", kind="new",
                  new_text="- **Devin Review**: reviews pull requests. ([source](https://devin.ai/))",
                  quote="Cognition today launched Devin Review, which reviews every pull request before a human does.",
                  url="https://devin.ai/", why="New product")
GOOD_CHANGED = Change(file="positioning.md", section="Product line", kind="changed",
                      old_text="- **DeepWiki**: docs over codebases.",
                      new_text="- **DeepWiki**: docs and Q&A across many repositories.",
                      quote="DeepWiki now answers questions across many repositories at once.",
                      url="https://wrong.example/", why="Broader")
INVENTED = Change(file="positioning.md", section="Partners", kind="new", new_text="- **Globex**: partner.",
                  quote="Cognition and Globex announced a partnership today.", url="https://devin.ai/", why="x")
STALE = Change(file="positioning.md", section="Product line", kind="changed", old_text="- **Windsurf**: IDE.",
               new_text="- **Devin Desktop**: IDE.", quote=GOOD_NEW.quote, url="https://devin.ai/", why="x")


def test_propose_keeps_only_checked_changes_and_writes_nothing(kb, monkeypatch):
    tmp, agent_calls = kb
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: Changes(
        changes=[GOOD_NEW, GOOD_CHANGED, INVENTED, STALE]))
    kept, dropped = refresh.propose()
    assert [c.why for c in kept] == ["New product", "Broader"]
    assert kept[1].url == "https://devin.ai/"  # the page that really has the quote
    assert any("Quote not on any page" in d for d in dropped) and any("Old text not found" in d for d in dropped)
    assert agent_calls and "https://devin.ai/blank" in agent_calls[0]  # script-only page: web reader
    assert any("Couldn't read https://devin.ai/blank" in d for d in dropped)
    assert (tmp / "positioning.md").read_text() == NOTES["positioning.md"]  # nothing written yet


def test_apply_writes_approved_and_remembers_rejected(kb, monkeypatch):
    tmp, _ = kb
    refresh.save([GOOD_NEW, GOOD_CHANGED])
    applied, skipped = refresh.apply([1], reject=[2])
    text = (tmp / "positioning.md").read_text()
    assert applied and not skipped
    assert "- **Devin Review**: reviews pull requests." in text.split("## Partners")[0]  # in its section
    assert "- **DeepWiki**: docs over codebases." in text  # rejected, so unchanged
    assert "_Last refreshed " in text and refresh.pending() == []
    assert knowledge.partners() == ["Acme"]  # the partner list still reads
    kept, _ = refresh.check([GOOD_CHANGED], {"https://devin.ai/": PAGE}, NOTES)
    assert kept == []  # a rejected proposal doesn't come back


def test_apply_skips_a_change_whose_text_moved(kb):
    tmp, _ = kb
    refresh.save([GOOD_CHANGED])
    (tmp / "positioning.md").write_text(NOTES["positioning.md"].replace("docs over codebases", "edited by hand"))
    applied, skipped = refresh.apply([1])
    assert not applied and skipped


def test_sources_come_from_the_file():
    assert "https://devin.ai/" in refresh.sources()


def test_page_text_drops_scripts():
    html = "<html><script>var x = {big: 'junk'};</script><style>.a{}</style><h1>Meet Devin</h1><p>Hi</p></html>"
    assert refresh.page_text(html) == "Meet Devin\nHi"


def test_show_with_nothing_waiting_says_when_it_last_checked():
    """Round 2, finding 13: "Positioning is current" was printed though no check had ever run."""
    from typer.testing import CliRunner
    from account_research.cli import app
    from account_research.stages import refresh
    out = CliRunner().invoke(app, ["positioning", "--show"]).output
    assert "last checked: never" in out
    refresh.save([])
    assert "last checked: 20" in CliRunner().invoke(app, ["positioning", "--show"]).output
