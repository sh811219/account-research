"""The local review page: per-draft actions, overall feedback, escaping, input checks."""

import io
from urllib.parse import parse_qs, unquote

from account_research import llm, report, serve, store
from account_research.models import (Account, AccountReport, Confidence, Contact, MessageDraft, Signal,
                                     UseCase)
from account_research.stages import learn as learn_stage
from account_research.stages import messaging

RUN = "20261216-120000-abcdef"
SIG = Signal(claim="Data Platform is moving ETL to Iceberg", why_it_matters="w", use_case=UseCase.data_migration)


def _save(run_id=RUN):
    msgs = []
    for name in ("Ann", "<script>Bo</script>"):
        common = dict(contact_name=name, role_in_deal="Champion", signals_used=[1], customer_story="Nubank",
                      checks=["The email is 140 words"] if name == "Ann" else [])
        msgs += [MessageDraft(channel="email", subject="Hello", body="Hi.\n\nLine two.", **common),
                 MessageDraft(channel="linkedin", body="Hi there.", **common)]
    for m in msgs:
        m.draft_id = store.save_draft(run_id, m)
    contacts = [Contact(name=n, title="Director", role_in_deal="Champion", signals=[1], confidence=Confidence.high)
                for n in ("Ann", "<script>Bo</script>")]
    report.save(AccountReport(account=Account(query="toasttab.com", domain="toasttab.com"), run_id=run_id,
                              signals=[SIG, SIG], contacts=contacts, messages=msgs, later=["Pia: waits"]))


def _act(name="Ann", action="send", **fields):
    form = {"name": name, "action": action, "subject": "Hello", "email": "Hi.\r\n\r\nLine two.",
            "linkedin": "Hi there.", "note": "", **fields}
    return serve.draft_action(RUN, {k: [v] for k, v in form.items()})


def _feedback(name, channel="email"):
    return [x for x in store.undistilled_feedback() if x["contact_name"] == name and x["channel"] == channel]


def test_run_page_renders_per_draft_actions_and_escapes():
    _save()
    page = serve.run_page(RUN)[1].decode()
    assert "<script>Bo" not in page and "&lt;script&gt;Bo" in page
    assert page.count('value="redraft"') == 2 and "Check before sending" in page
    assert page.index("Drafts") < page.index("Next wave") < page.index("Overall feedback")
    assert "#317cff" in page  # Devin's accent
    assert serve.run_page("../../etc")[0] == 404


def test_looks_good_counts_only_reviewed_drafts():
    _save()
    code, _, loc = _act(action="send")
    assert code == 303 and "#p-ann" in loc and "action=send" in loc
    row = store.reviews()[0]
    assert (row["send"], row["people"], row["score"]) == (1, 2, 100.0)
    assert _feedback("Ann")[0]["rating"] == 5 and _feedback("Ann")[0]["edited_body"] is None
    assert "1 of 2 people reviewed" in serve.run_page(RUN)[1].decode()


def test_editing_saves_their_version_and_shows_it():
    _save()
    _act(action="send", email="Hi Ann.\n\nShorter.")  # changed text, so it counts as an edit
    assert store.verdicts(RUN, "rep") == {"Ann": "edit"}
    assert _feedback("Ann")[0]["edited_body"] == "Hi Ann.\n\nShorter."
    assert _feedback("Ann", "linkedin")[0]["edited_body"] is None  # line endings alone aren't an edit
    assert "Hi Ann.\n\nShorter." in serve.run_page(RUN)[1].decode()
    code, _, loc = _act(action="edit", email="Hi Ann.\n\nShorter.")
    assert "Nothing+changed" in loc.replace("%20", "+") or "Nothing changed" in unquote(loc)


def test_dont_send_and_redraft_need_a_note():
    _save()
    for action in ("dont", "redraft"):
        _, _, loc = _act(action=action)
        assert "error=" in loc and store.verdicts(RUN, "rep") == {}
    _act(action="dont", note="Wrong person")
    assert store.verdicts(RUN, "rep") == {"Ann": "dont"} and store.reviews()[0]["score"] == 0


def test_redraft_changes_only_that_person(monkeypatch):
    _save()
    _act(action="send")
    seen = []

    def fake(r, name, note, current):
        seen.append((name, note, current[0].body))
        return [MessageDraft(channel="email", subject="New", body="Rewritten.", contact_name=name,
                             role_in_deal="Champion", signals_used=[1]),
                MessageDraft(channel="linkedin", body="New note.", contact_name=name, role_in_deal="Champion")]
    monkeypatch.setattr(messaging, "redraft", fake)
    code, _, loc = _act(action="redraft", note="Lead with their COBOL work", email="Hi.\n\nMy edit.")
    assert code == 303 and "action=redraft" in loc
    assert seen == [("Ann", "Lead with their COBOL work", "Hi.\n\nMy edit.")]  # redrafts from what they see
    r = serve._load(RUN)
    assert [m.body for m in r.messages if m.contact_name == "Ann"] == ["Rewritten.", "New note."]
    assert [m.body for m in r.messages if m.contact_name != "Ann"] == ["Hi.\n\nLine two.", "Hi there."]
    assert store.verdicts(RUN, "rep") == {}  # a new draft needs a new verdict
    assert any("COBOL" in (x["comment"] or "") for x in _feedback("Ann"))


def test_overall_feedback_learns_and_can_redraft_everything(monkeypatch):
    _save()
    monkeypatch.setattr(learn_stage, "run_with_diff", lambda: (["Tie each email to work they've done"], []))
    started = []
    monkeypatch.setattr(serve, "start_job", lambda *a: started.append(a) or "deadbeef")
    form = {"comment": ["reads too much like AI"], "rules": ["Rule one\n\nRule two"], "reject": ["2"],
            "redraft_all": ["on"]}
    page = serve.overall(RUN, form)[1].decode()
    assert "Tie each email" in page and "/job/deadbeef" in page
    assert started == [("toasttab.com", [2], False, False)]
    comments = [x["comment"] for x in store.undistilled_feedback() if x["comment"]]
    assert any("reads too much like AI" in c for c in comments) and any("Rule: Rule two" in c for c in comments)


def test_redraft_one_person_keeps_colleagues_as_context(monkeypatch):
    seen = []

    def structured(prompt, schema, *, system=None, **kw):
        if schema is messaging._Breaches:
            return schema(breaches=[])
        seen.append(prompt)
        return messaging.Draft(email_subject="s", email_body="Hi.\nNew.", linkedin_body="Hi.",
                               signals_used=[1], customer_story="")
    monkeypatch.setattr(llm, "structured", structured)
    contacts = [Contact(name="Ann", title="Director", role_in_deal="Champion", signals=[1]),
                Contact(name="Bo", title="Director", role_in_deal="Champion", signals=[2])]
    msgs = [MessageDraft(channel="email", subject="s", body=f"Hi {n}.\nOld.", contact_name=n,
                         role_in_deal="Champion", signals_used=[i]) for i, n in ((1, "Ann"), (2, "Bo"))]
    r = AccountReport(account=Account(query="a.com"), run_id="r", signals=[SIG, SIG], contacts=contacts,
                      messages=msgs)
    new = messaging.redraft(r, "Ann", "Too formal", [msgs[0]])
    assert len(seen) == 1 and [m.contact_name for m in new] == ["Ann", "Ann"]
    assert "Note: Too formal" in seen[0] and "Hi Ann.\nOld." in seen[0] and "To Bo:\nHi Bo.\nOld." in seen[0]


def test_account_input_is_validated_and_runs_as_a_child_process(monkeypatch):
    started = []
    monkeypatch.setattr(serve, "start_job", lambda *a: started.append(a) or "deadbeef")

    class H(serve.Handler):
        def __init__(self, body):
            self.path, self.sent = "/run", []
            self.headers = {"Content-Length": str(len(body)), "Host": "127.0.0.1:8765"}
            self.server = type("S", (), {"server_address": ("127.0.0.1", 8765)})()
            self.rfile, self.wfile = io.BytesIO(body), io.BytesIO()

        def _send(self, code, body=b"", location=None):
            self.sent.append((code, location, body))

    h = H(b"account=https%3A%2F%2FToastTab.com%2Fabout&skip=4%2C+x5&replay=on")
    h.do_POST()
    assert h.sent[0][:2] == (303, "/job/deadbeef")
    assert started == [("toasttab.com", [4, 5], False, True)]
    h = H(b"account=%3Bevil+%60rm%60")
    h.do_POST()
    assert b"Enter a company domain" in h.sent[0][2] and len(started) == 1
    assert parse_qs("a=1")


def test_progress_bar_moves_with_mini_steps():
    import time
    log = ("STEP signals\nPROGRESS Job posts: found greenhouse/toast with 306 open roles\n"
           "PROGRESS Job posts: read 65 of 65\nPROGRESS Web: Searching: Toast migration\n"
           "PROGRESS Web: Reading: careers.toasttab.com\nPROGRESS Web: Kept a quote (3 so far)\n")
    job = {"started": time.time()}
    pct, left, steps = serve._progress(log, job)
    assert 5 < pct < 50 and "minutes left" in left
    lines = serve._summary("signals", steps[0][2])
    assert "Web: 1 searches, 1 pages read, 3 quotes kept" in lines and "Reading: careers.toasttab.com" in lines
    later = serve._progress(log + "STEP brief\nSTEP contacts\nSTEP messages\nPROGRESS Drafting for CTO (3 of 4)\n",
                            job)[0]
    assert pct < later < 100
    page = serve._steps(log, job)
    assert 'class="bar"' in page and "3 quotes kept" in page


def test_cards_clear_the_header_show_why_not_and_tables_scroll():
    """Round 2, findings 12 and 13: the sticky header hid the card and its new status; the reason
    typed for Don't send vanished; wide tables ran off the card; a stray dot after the country."""
    _save()
    _act(action="dont", note="Runs the customer product, not dev tools")
    page = serve.run_page(RUN)[1].decode()
    assert "scroll-margin-top" in page
    assert "Why not: Runs the customer product, not dev tools" in page
    assert '<div class="scroll"><table>' in serve.MD.render("|a|\n|-|\n|1|")
    r = serve._load(RUN)
    r.account.hq_country = "Germany"
    report.save(r)
    assert "Germany ·" not in serve.run_page(RUN)[1].decode()


def test_shorter_note_gives_the_model_a_word_target(monkeypatch):
    from datetime import datetime
    seen = []
    monkeypatch.setattr(messaging._Writer, "write", lambda self, c, own, feedback: seen.append(feedback) or [])
    c = Contact(name="Ann", title="CTO", role_in_deal="Economic buyer", confidence=Confidence.high)
    body = " ".join(["word"] * 101)
    r = AccountReport(account=Account(query="brex.com", domain="brex.com"), run_id=RUN, contacts=[c],
                      created_at=datetime(2026, 12, 15))
    current = [MessageDraft(channel="email", subject="s", body=body, contact_name="Ann", role_in_deal="Economic buyer")]
    messaging.redraft(r, "Ann", "Lead with their post, and shorter", current)
    assert "The draft is 101 words" in seen[0] and "at most 67 words" in seen[0]
    messaging.redraft(r, "Ann", "Lead with their post", current)
    assert "words. The rep wants it shorter" not in seen[1]


def test_only_local_hosts_and_small_forms_are_served():
    """A site pointing its name at 127.0.0.1 (DNS rebinding) sends its own Host and Origin; it
    must not read reports or start paid runs."""
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    server = ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def status(path, host, data=None, origin=None, length=None):
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, headers={"Host": host})
        if origin:
            req.add_header("Origin", origin)
        if length is not None:
            req.add_header("Content-Length", str(length))
        try:
            return urllib.request.urlopen(req).status
        except urllib.error.HTTPError as e:
            return e.code
    try:
        assert status("/", f"127.0.0.1:{port}") == 200
        assert status("/", f"localhost:{port}") == 200
        assert status("/", f"evil.example:{port}") == 403
        assert status("/run", f"evil.example:{port}", b"account=brex.com", f"http://evil.example:{port}") == 403
        assert status("/run", f"127.0.0.1:{port}", b"x=1", length=10_000_000) == 413
    finally:
        server.shutdown()
