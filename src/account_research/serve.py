"""`acct serve`: a local page where a rep enters an account, reads the report and reviews drafts.

Local only (127.0.0.1), no accounts, no hosting. The CLI stays the engine: a run started here
is `acct draft` in a child process. Nothing is ever sent to a prospect.

Reviewing goes draft by draft, so a rep acts on one person without touching the rest:
  - Looks good / Save my edits / Don't send: a verdict for that person, stored as feedback
    (an edit keeps the rep's version) and counted in the run's score.
  - Redraft with my note: rewrites only that person's drafts from the note.
Overall feedback (how the set reads, rules, signals not to pitch) is separate: it's what
`acct learn` turns into lessons, and it can redraft the whole account.

Styling follows devin.ai's public design tokens (light page, white panels, #317CFF accent,
8% borders, small radii, bracketed monospace labels); its licensed typeface isn't loaded.
"""

from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from markdown_it import MarkdownIt

from . import report as report_mod
from . import store
from .config import get_settings
from .models import AccountReport, MessageDraft, clean_domain
from .stages import learn as learn_stage
from .stages import messaging

JOBS: dict[str, dict] = {}
REVIEWER = "rep"
ACCOUNT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\- &]{0,80}$")
RUN_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
MAX_BODY = 200_000  # a form with one person's email and note is a few KB
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
MD = MarkdownIt("commonmark", {"html": False}).enable("table")
# Wide tables scroll inside the card on a narrow window instead of running off it.
MD.add_render_rule("table_open", lambda *a: '<div class="scroll"><table>\n')
MD.add_render_rule("table_close", lambda *a: "</table></div>\n")
VERDICTS = {"send": ("Send as is", "ok"), "edit": ("Sending my edits", "ok"), "dont": ("Don't send", "bad")}

CSS = """
:root{--page:#fcfcfc;--panel:#fff;--wash:#f8f8f8;--text:#191919;--muted:rgba(25,25,25,.56);
--line:rgba(0,0,0,.08);--line2:rgba(0,0,0,.06);--accent:#317cff;--accent-dark:#005fcc;--accent-bg:#e2efff;
--green-bg:#dff7ea;--green:#17652b;--red-bg:#ffe5e5;--red:#b00020;--orange-bg:#fff0dc;
--mono:"Geist Mono","JetBrains Mono",ui-monospace,"SF Mono",Menlo,monospace;
--sans:-apple-system,BlinkMacSystemFont,"Inter","Segoe UI",system-ui,sans-serif}
*{box-sizing:border-box} html{background:var(--page)}
body{font:15px/1.55 var(--sans);margin:0;color:var(--text);background:var(--page);-webkit-font-smoothing:antialiased}
main{max-width:1040px;margin:0 auto;padding:32px 24px 96px} a{color:var(--accent-dark);text-decoration:none} a:hover{text-decoration:underline}
header.top{position:sticky;top:0;z-index:5;background:rgba(252,252,252,.94);backdrop-filter:blur(8px);
border-bottom:1px solid var(--line);padding:14px 24px;display:flex;gap:24px;align-items:center}
header.top a{color:var(--text);font-weight:500} header.top .brand{font-weight:600;letter-spacing:-.01em}
header.top .note{margin-left:auto;font:12px var(--mono);color:var(--muted)}
h1{font-size:34px;line-height:1.15;font-weight:500;letter-spacing:-.02em;margin:4px 0 6px}
h2{font-size:22px;font-weight:500;letter-spacing:-.01em;margin:40px 0 12px}
h3{font-size:17px;font-weight:600;margin:0 0 4px} h4{font-size:15px;font-weight:600;margin:18px 0 4px}
.label{font:12px var(--mono);color:var(--muted);letter-spacing:.02em;text-transform:uppercase}
.label:before{content:"[ "} .label:after{content:" ]"}
.muted{color:var(--muted);font-size:13px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:20px 22px;margin:14px 0;
scroll-margin-top:84px}
.scroll{overflow-x:auto;max-width:100%}
.reason{margin:6px 0 0;color:var(--muted);font-size:13px}
.report{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:6px 26px 18px}
.report h2{font-size:20px;margin:28px 0 8px;padding-top:14px;border-top:1px solid var(--line2)} .report h2:first-child{border-top:0}
.report h3{font:12px var(--mono);text-transform:uppercase;letter-spacing:.02em;color:var(--muted);margin:22px 0 6px}
.report h3:before{content:"[ "} .report h3:after{content:" ]"} .report h4{font-size:16px}
.report blockquote,.report ul li{color:#3a3a3a}
.warn{background:var(--orange-bg);border-radius:6px;padding:10px 14px;margin:10px 0;font-size:14px}
.err{background:var(--red-bg);color:var(--red);border-radius:6px;padding:10px 14px;margin:12px 0;font-size:14px}
.ok{background:var(--green-bg);color:var(--green);border-radius:6px;padding:10px 14px;margin:12px 0;font-size:14px}
.badge{display:inline-block;font:12px var(--mono);padding:2px 8px;border-radius:4px;margin-left:8px;vertical-align:2px}
.badge.ok{background:var(--green-bg);color:var(--green);margin:0 0 0 8px;padding:2px 8px}
.badge.bad{background:var(--red-bg);color:var(--red)} .badge.new{background:var(--accent-bg);color:var(--accent-dark)}
label{display:block;font:12px var(--mono);color:var(--muted);text-transform:uppercase;letter-spacing:.02em;margin:14px 0 6px}
input[type=text],textarea{width:100%;font:14px/1.5 var(--sans);color:var(--text);padding:9px 11px;border:1px solid var(--line);
border-radius:6px;background:var(--wash)} input[type=text]:focus,textarea:focus{outline:2px solid var(--accent-bg);border-color:var(--accent);background:#fff}
.row{display:flex;gap:16px;flex-wrap:wrap} .row>div{flex:1;min-width:240px}
.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px;align-items:center}
button{font:500 14px var(--sans);border-radius:6px;padding:8px 14px;cursor:pointer;border:1px solid var(--line);background:#fff;color:var(--text)}
button:hover{background:var(--wash)} button.primary{background:var(--text);color:#fff;border-color:var(--text)} button.primary:hover{background:#000}
button.accent{background:var(--accent);border-color:var(--accent);color:#fff} button.accent:hover{background:var(--accent-dark)}
button.danger{color:var(--red)}
.checks label{display:flex;gap:8px;align-items:flex-start;font:14px var(--sans);text-transform:none;letter-spacing:0;color:var(--text);margin:8px 0}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0} th{font:12px var(--mono);text-transform:uppercase;color:var(--muted);font-weight:400}
th,td{border-bottom:1px solid var(--line2);padding:8px 8px 8px 0;text-align:left;vertical-align:top}
pre.log{background:#141414;color:#e0e0e0;padding:14px;border-radius:8px;white-space:pre-wrap;font:12px var(--mono);max-height:480px;overflow:auto}
.score{font-size:40px;font-weight:500;letter-spacing:-.02em} details>summary{cursor:pointer;font-weight:500;margin:12px 0}
.steps{list-style:none;padding:0;margin:0} .steps li{font:14px var(--mono);padding:6px 0;color:var(--muted)}
.steps li.done{color:var(--green)} .steps li.now{color:var(--text);font-weight:600}
.bar{height:8px;background:var(--wash);border:1px solid var(--line);border-radius:4px;overflow:hidden}
.bar>div{height:100%;background:var(--accent);transition:width .6s ease}
.steps ul.sub{list-style:none;margin:6px 0 4px 18px;padding:0} .steps ul.sub li{font:13px var(--mono);color:var(--muted);padding:2px 0;font-weight:400}
.summary{display:flex;gap:28px;align-items:baseline;flex-wrap:wrap}
"""


def _e(x) -> str:
    return html.escape(str(x if x is not None else ""), quote=True)


def _page(title: str, body: str, refresh: int | None = None) -> bytes:
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{_e(title)}</title>{meta}'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head>'
            f'<body><header class="top"><a class="brand" href="/">Account research</a><a href="/scores">Scores</a>'
            f'<span class="note">drafts only · nothing is sent</span></header>'
            f"<main>{body}</main></body></html>").encode()


# ---------- runs ----------

def _load(run_id: str) -> AccountReport | None:
    p = get_settings().runs_dir / run_id / "report.json"
    return AccountReport.model_validate_json(p.read_text()) if RUN_RE.match(run_id) and p.exists() else None


def _recent(limit: int = 15) -> list[AccountReport]:
    out = []
    for p in sorted(get_settings().runs_dir.glob("*/report.json"), reverse=True):
        r = AccountReport.model_validate_json(p.read_text())
        if r.messages:
            out.append(r)
        if len(out) >= limit:
            break
    return out


def start_job(account: str, skip: list[int], devin_customer: bool, replay: bool) -> str:
    job = uuid.uuid4().hex[:8]
    logs = get_settings().data_dir / "serve"
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / f"{job}.log"
    args = [sys.executable, "-m", "account_research.cli"] + (["--replay"] if replay else [])
    args += ["draft", account] + [a for n in skip for a in ("--skip", str(n))]
    args += ["--devin-customer"] if devin_customer else []
    with open(log, "w") as f:
        proc = subprocess.Popen(args, stdout=f, stderr=subprocess.STDOUT,
                                env={**os.environ, "COLUMNS": "110", "NO_COLOR": "1"})
    JOBS[job] = {"proc": proc, "log": log, "account": account, "started": time.time()}
    return job


def _skip_list(text: str) -> list[int]:
    return sorted({int(x) for x in re.findall(r"\d+", text or "") if 0 < int(x) < 50})


# Stages as `acct draft` runs them (the STEP lines it prints), in plain words for a rep, with a
# typical duration in seconds: it weights the progress bar and paces it when a step is quiet.
STEPS = [("signals", "Researching: job posts and the web", 200), ("brief", "Writing the brief", 45),
         ("contacts", "Finding the buying center", 60),
         ("messages", "Drafting an email and LinkedIn note per person", 160)]
OF = re.compile(r"\((\d+) of (\d+)\)|read (\d+) of (\d+)")


def _progress(log: str, job: dict | None = None) -> tuple[int, str, list[tuple[str, str, list[str]]]]:
    """(percent, time-left text, [(key, state, recent progress lines)]) from the run's log."""
    now = time.time()
    stamps = (job or {}).setdefault("stamps", {})
    current, lines_by = None, {k: [] for k, _, _ in STEPS}
    for line in log.splitlines():
        if line.startswith("STEP "):
            key = line[5:].strip()
            if key in lines_by:
                current = key
                stamps.setdefault(key, now)
        elif line.startswith("PROGRESS ") and current:
            lines_by[current].append(line[9:].strip())
    current = current or "signals"
    stamps.setdefault(current, (job or {}).get("started", now))
    keys = [k for k, _, _ in STEPS]
    total = sum(d for _, _, d in STEPS)
    done = sum(d for k, _, d in STEPS if keys.index(k) < keys.index(current))
    expected = dict((k, d) for k, _, d in STEPS)[current]
    frac = min(0.95, (now - stamps[current]) / expected)  # paced by time when the step is quiet
    seen = lines_by[current]
    if current == "signals":
        posts = [OF.search(x) for x in seen if x.startswith("Job posts: read")]
        posts_frac = (int(posts[-1].group(3)) / int(posts[-1].group(4))) if posts and posts[-1] else 0
        web = sum(x.startswith("Web: ") for x in seen)
        counted = 0.35 * posts_frac + 0.55 * min(1, web / 30)
        frac = 0.95 if any(x.startswith("Weighing") for x in seen) else max(frac * 0.8, counted)
    elif seen and (m := OF.search(seen[-1])) and m.group(1):
        frac = max(frac * 0.5, (int(m.group(1)) - 0.5) / int(m.group(2)))
    pct = int(100 * (done + expected * min(frac, 0.97)) / total)
    left = max(0, (total - done - expected * frac))
    left_txt = "about a minute left" if left < 90 else f"about {round(left / 60)} minutes left"
    steps = [(k, "done" if keys.index(k) < keys.index(current) else "now" if k == current else "", lines_by[k])
             for k in keys]
    return pct, left_txt, steps


def _summary(key: str, lines: list[str]) -> list[str]:
    """The few lines worth showing for a step: running counts, then the latest activity."""
    if key != "signals":
        return lines[-3:]
    out = [x for x in lines if x.startswith("Job posts: found")][-1:]
    out += [x for x in lines if x.startswith("Job posts: read")][-1:]
    web = [x[5:] for x in lines if x.startswith("Web: ")]
    if web:
        searches = sum(x.startswith("Searching") for x in web)
        pages = sum(x.startswith("Reading") for x in web)
        kept = [int(m.group(1)) for x in web if (m := re.match(r"Kept a quote \((\d+)", x))]
        out.append(f"Web: {searches} searches, {pages} pages read" + (f", {kept[-1]} quotes kept" if kept else ""))
        latest = next((x for x in reversed(web) if not x.startswith("Kept")), "")
        if latest:
            out.append(latest)
    company = [x[9:] for x in lines if x.startswith("Company: ")]
    if company:
        searches = sum(x.startswith("Searching") for x in company)
        pages = sum(x.startswith("Reading") for x in company)
        out.append(f"Company research: {searches} searches, {pages} pages read")
    out += [x for x in lines if x.startswith("Weighing")][-1:]
    return out


def _steps(log: str, job: dict | None = None) -> str:
    pct, left, steps = _progress(log, job)
    labels = {k: label for k, label, _ in STEPS}
    items = []
    for key, state, lines in steps:
        mark = "✓" if state == "done" else "→" if state == "now" else "·"
        sub = "".join(f"<li>{_e(x)}</li>" for x in _summary(key, lines)) if state == "now" else ""
        items.append(f'<li class="{state}">{mark} {labels[key]}{f"<ul class=sub>{sub}</ul>" if sub else ""}</li>')
    return (f'<div class="card"><div class="bar"><div style="width:{pct}%"></div></div>'
            f'<div class="muted" style="margin:8px 0 14px">{pct}% · {left}</div>'
            f'<ul class="steps">{"".join(items)}</ul></div>')


# ---------- pages ----------

def home(error: str = "", entered: dict | None = None) -> bytes:
    entered = entered or {}
    running = "".join(
        f'<li><a href="/job/{j}">{_e(v["account"])}</a> · running for {int(time.time() - v["started"])}s</li>'
        for j, v in JOBS.items() if v["proc"].poll() is None)
    scores: dict[str, list[dict]] = {}
    for row in store.reviews():
        scores.setdefault(row["run_id"], []).append(row)
    runs = "".join(
        f'<tr><td><a href="/run/{_e(r.run_id)}">{_e(r.account.domain or r.account.query)}</a></td>'
        f'<td class="muted">{_e(r.run_id)}</td><td>{len({m.contact_name for m in r.messages})}</td>'
        f'<td>{", ".join(f"{_e(s["reviewer"])}: {s["score"]:.0f}" for s in scores.get(r.run_id, [])) or "—"}</td></tr>'
        for r in _recent())
    body = f"""
<div class="label">Account research</div>
<h1>Research an account</h1>
<p class="muted">Evidence they could use Devin, the buying center, and an email and LinkedIn note per person.
A live run takes a few minutes and calls Claude and Sumble (it costs money). Replay re-uses a past run's
recordings for free.</p>
{f'<div class="err">{_e(error)}</div>' if error else ''}
<form class="card" method="post" action="/run">
  <label for="account">Company domain</label>
  <input type="text" id="account" name="account" placeholder="toasttab.com" required value="{_e(entered.get('account', ''))}">
  <div class="checks row"><div>
    <label><input type="checkbox" name="devin_customer"{' checked' if entered.get('devin_customer') else ''}> CRM confirms they use Devin</label></div><div>
    <label><input type="checkbox" id="replay" name="replay"{' checked' if entered.get('replay') else ''}> Replay (free, needs a past run)</label></div></div>
  <div class="actions"><button class="primary" id="go">{'Replay research and drafts' if entered.get('replay') else 'Run live (costs credits)'}</button></div>
</form>
<script>
document.getElementById('replay').addEventListener('change', e => {{
  document.getElementById('go').textContent = e.target.checked ? 'Replay research and drafts' : 'Run live (costs credits)';
}});
</script>
{f'<h2>Running</h2><ul>{running}</ul>' if running else ''}
<h2>Recent runs</h2>
{f'<table><tr><th>Account</th><th>Run</th><th>People</th><th>Score</th></tr>{runs}</table>' if runs else '<p class="muted">None yet.</p>'}
"""
    return _page("Account research", body)


def job_page(job: str) -> tuple[int, bytes, str | None]:
    j = JOBS.get(job)
    if not j:
        return 404, _page("Not found", "<p>No such run in progress.</p>"), None
    log = ANSI.sub("", j["log"].read_text(errors="replace"))
    if j["proc"].poll() is None:
        body = (f"<div class='label'>Running</div><h1>Researching {_e(j['account'])}</h1><p class='muted'>Started "
                f"{int(time.time() - j['started'])}s ago. A live run takes a few minutes; this page "
                f"refreshes itself.</p>{_steps(log, j)}")
        return 200, _page("Running", body, refresh=3), None
    m = re.findall(r"runs/(\d{8}-\d{6}-[0-9a-f]{6})/report\.md", log.replace("\n", ""))
    if m and _load(m[-1]):
        return 303, b"", f"/run/{m[-1]}"
    hint = ("<div class='warn'>Replay found no recording for part of this run: the account hasn't been "
            "run live with the current version of the tool. Run it again with Replay unticked.</div>"
            if "replay mode: no recording" in log else "")
    body = (f"<h1>The run didn't finish</h1>{hint}<details><summary>Technical details</summary>"
            f"<pre class='log'>{_e(log[-6000:])}</pre></details><p><a href='/'>Back</a></p>")
    return 200, _page("Run failed", body), None


def _people(r: AccountReport) -> list[dict]:
    out: dict[str, dict] = {}
    for m in r.messages:
        p = out.setdefault(m.contact_name, {"name": m.contact_name, "role": m.role_in_deal,
                                            "signals": m.signals_used, "story": m.customer_story,
                                            "checks": m.checks, "subject": "", "email": "", "linkedin": "",
                                            "email_id": None, "linkedin_id": None})
        if m.channel == "email":
            p["subject"], p["email"], p["email_id"] = m.subject or "", m.body, m.draft_id
        else:
            p["linkedin"], p["linkedin_id"] = m.body, m.draft_id
    return list(out.values())


def _anchor(name: str) -> str:
    return "p-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _card(r: AccountReport, p: dict, names: dict[int, str], verdict: str | None, flash: str, error: str) -> str:
    checks = "".join(f"<li>{_e(report_mod.with_names(c, names))}</li>" for c in p["checks"])
    about = ", ".join(names.get(n, str(n)) for n in p["signals"]) or (
        "how Devin fits their AI tools" if p["role"].startswith("Technical") else "company level")
    badge = (f'<span class="badge {VERDICTS[verdict][1]}">{VERDICTS[verdict][0]}</span>' if verdict else "")
    if flash == "redraft":
        badge += '<span class="badge new">Redrafted from your note</span>'
    reason = ""
    if verdict == "dont":  # show what they typed, after the "[reviewer] role, verdict dont." prefix
        said = (store.last_comment(p["email_id"]) or "").split("verdict dont.", 1)[-1].strip()
        reason = f'<p class="reason">Why not: {_e(said)}</p>' if said else ""
    return f"""
<form class="card" id="{_anchor(p['name'])}" method="post" action="/run/{_e(r.run_id)}/draft">
  <div class="label">{_e(p['role'])}</div>
  <h3>{_e(p['name'])}{badge}</h3>{reason}
  <div class="muted">{_e(about)}{' · story: ' + _e(p['story']) if p['story'] else ''}</div>
  {f'<div class="err">{_e(error)}</div>' if error else ''}
  {f'<div class="warn"><b>Check before sending</b><ul>{checks}</ul></div>' if checks else ''}
  <input type="hidden" name="name" value="{_e(p['name'])}">
  <label>Subject</label><input type="text" name="subject" value="{_e(p['subject'])}">
  <label>Email</label><textarea name="email" rows="12">{_e(p['email'])}</textarea>
  <label>LinkedIn note</label><textarea name="linkedin" rows="3">{_e(p['linkedin'])}</textarea>
  <label>Your note (what's off, or why not)</label>
  <input type="text" name="note" placeholder="e.g. too formal; lead with their COBOL work; wrong person">
  <div class="actions">
    <button class="primary" name="action" value="send">Looks good</button>
    <button name="action" value="edit">Save my edits</button>
    <button class="accent" name="action" value="redraft">Redraft with my note</button>
    <button class="danger" name="action" value="dont">Don't send</button>
    <span class="muted">Only this person's drafts change.</span>
  </div>
</form>"""


def run_page(run_id: str, flash: dict | None = None) -> tuple[int, bytes]:
    r = _load(run_id)
    if not r:
        return 404, _page("Not found", "<p>No such run.</p>")
    flash = flash or {}
    md = report_mod.to_markdown(r)
    top = md.split("## Messages")[0].split("\n", 2)[-1]  # the page has its own title
    rest = md.split("## Left out")[1] if "## Left out" in md else ""
    names = report_mod.signal_names(r)
    verdicts = store.verdicts(run_id, REVIEWER)
    people = _people(r)
    row = next((x for x in store.reviews() if x["run_id"] == run_id and x["reviewer"] == REVIEWER), None)
    summary = (f'<div class="summary"><span class="score">{row["score"]:.0f}</span><span class="muted">score from '
               f'{row["send"] + row["edit"] + row["dont"]} of {len(people)} people reviewed · {row["send"]} send · '
               f'{row["edit"]} with edits · {row["dont"]} don\'t send</span></div>' if row else
               '<p class="muted">Go draft by draft: each button acts on that person only. Unreviewed drafts '
               "don't count toward the score.</p>")
    cards = "".join(_card(r, p, names, verdicts.get(p["name"]),
                          flash.get("action", "") if flash.get("who") == p["name"] else "",
                          flash.get("error", "") if flash.get("who") == p["name"] else "") for p in people)
    later = "".join(f"<li>{_e(report_mod.with_names(x, names))}</li>" for x in r.later)
    sig_boxes = "".join(
        f'<label><input type="checkbox" name="reject" value="{n}"> <span><b>{_e(names[n])}</b> '
        f'<span class="muted">{_e(s.claim[:120])}{"…" if len(s.claim) > 120 else ""}</span></span></label>'
        for n, s in enumerate(r.signals, 1) if n not in r.skipped)
    left_out = ", ".join(names.get(n, str(n)) for n in r.skipped)
    body = f"""
<div class="label">Run {_e(run_id)}</div>
<h1>{_e(r.account.domain or r.account.query)}</h1>
<p class="muted">{' · '.join(x for x in (('Headquarters: ' + _e(r.account.hq_country)) if r.account.hq_country else '', ('Left out: ' + _e(left_out)) if left_out else '') if x)}</p>
<details open><summary>Research: brief, evidence, buying center</summary><div class="report">{MD.render(top)}</div></details>

<h2>Drafts</h2>
{summary}
{cards}
{f'<div class="card"><div class="label">Next wave</div><p class="muted">Not drafted yet, so colleagues don\'t get the same pitch. Reach them after this round.</p><ul>{later}</ul></div>' if later else ''}

<h2>Overall feedback</h2>
<form class="card" method="post" action="/run/{_e(run_id)}/overall">
  <p class="muted">For anything about the whole set. It's what the tool learns from for every later account.</p>
  <label>How does the set read?</label>
  <textarea name="comment" rows="3" placeholder="e.g. reads too much like AI; tie it to work they've done or proof points we've seen"></textarea>
  <label>Rules the tool should always follow (one per line)</label>
  <textarea name="rules" rows="3"></textarea>
  <label>Signals you wouldn't pitch</label><div class="checks">{sig_boxes or '<span class="muted">None left.</span>'}</div>
  <div class="checks"><label><input type="checkbox" name="redraft_all"> Redraft this account with the updated lessons</label></div>
  <div class="actions"><button class="primary">Save overall feedback</button>
  <span class="muted">Runs one short Claude call to update the lessons.</span></div>
</form>
<details><summary>What was left out and what was read</summary><div class="report">{MD.render('## Left out' + rest) if rest else ''}</div></details>
"""
    return 200, _page(f"{r.account.query} · review", body)


def _norm(t: str) -> str:
    return "\n".join(line.rstrip() for line in (t or "").replace("\r\n", "\n").strip().split("\n"))


def _score(r: AccountReport) -> None:
    people = _people(r)
    store.refresh_review(r.run_id, REVIEWER, r.account.domain or r.account.query, len(people),
                         sum(bool(p["checks"]) for p in people))


def draft_action(run_id: str, form: dict) -> tuple[int, bytes, str | None]:
    """One person's verdict or redraft. Returns (code, body, redirect)."""
    r = _load(run_id)
    if not r:
        return 404, _page("Not found", "<p>No such run.</p>"), None
    f = lambda k: form.get(k, [""])[0]  # noqa: E731
    name, action, note = f("name"), f("action"), f("note").strip()
    p = next((x for x in _people(r) if x["name"] == name), None)
    if p is None or action not in ("send", "edit", "dont", "redraft"):
        return 400, _page("Bad request", "<p>Unknown draft or action.</p>"), None
    back = lambda **q: f"/run/{run_id}?who={quote(name)}&" + "&".join(f"{k}={quote(v)}" for k, v in q.items()) \
        + f"#{_anchor(name)}"  # noqa: E731
    subject, email, li = _norm(f("subject")), _norm(f("email")), _norm(f("linkedin"))
    changed = (subject != _norm(p["subject"]), email != _norm(p["email"]), li != _norm(p["linkedin"]))
    if action in ("dont", "redraft") and not note:
        return 303, b"", back(error="Add a note: " + ("why not send it?" if action == "dont" else
                                                         "what should the redraft change?"))
    if action == "send" and any(changed):
        action = "edit"  # they changed it, so it's their version that counts
    if action == "edit" and not any(changed) and not note:
        return 303, b"", back(error="Nothing changed. Edit the draft, or add a note on what you'd change.")

    if action == "redraft":
        store.add_feedback(draft_id=p["email_id"], run_id=run_id, rating=2,
                           comment=f"[{REVIEWER}] Asked for a redraft of {p['role']} draft: {note}")
        current = [m for m in r.messages if m.contact_name == name]
        if any(changed):  # redraft from what they see, including their edits
            current = [m.model_copy(update={"subject": subject or m.subject, "body": email})
                       if m.channel == "email" else m.model_copy(update={"body": li}) for m in current]
        try:
            new = messaging.redraft(r, name, note, current)
        except Exception as e:
            return 303, b"", back(error=f"The redraft failed: {e}")
        for m in new:
            m.draft_id = store.save_draft(run_id, m)
        r.messages = _replace(r.messages, name, new)
        store.set_verdict(run_id, name, REVIEWER, None)
    else:
        rating = {"send": 5, "edit": 3, "dont": 1}[action]
        comment = f"[{REVIEWER}] {p['role']}, verdict {action}." + (f" {note}" if note else "")
        email_text = (f"Subject: {subject}\n\n{email}" if changed[0] else email) if (changed[0] or changed[1]) else None
        store.add_feedback(draft_id=p["email_id"], run_id=run_id, rating=rating, comment=comment,
                           edited_body=email_text)
        if p["linkedin_id"]:
            store.add_feedback(draft_id=p["linkedin_id"], run_id=run_id, rating=rating, comment=comment,
                               edited_body=li if changed[2] else None)
        if action == "edit":  # the page shows their version from now on
            r.messages = [m.model_copy(update={"subject": subject, "body": email}) if m.contact_name == name
                          and m.channel == "email" else m.model_copy(update={"body": li})
                          if m.contact_name == name and m.channel == "linkedin" else m for m in r.messages]
        store.set_verdict(run_id, name, REVIEWER, action)
    report_mod.save(r)
    _score(r)
    return 303, b"", back(action=action)


def _replace(messages: list[MessageDraft], name: str, new: list[MessageDraft]) -> list[MessageDraft]:
    out, done = [], False
    for m in messages:
        if m.contact_name != name:
            out.append(m)
        elif not done:
            out += new
            done = True
    return out


def overall(run_id: str, form: dict) -> tuple[int, bytes]:
    r = _load(run_id)
    if not r:
        return 404, _page("Not found", "<p>No such run.</p>")
    f = lambda k: form.get(k, [""])[0]  # noqa: E731
    comment = f("comment").strip()
    rules = [x.strip() for x in f("rules").splitlines() if x.strip()]
    reject = _skip_list(" ".join(form.get("reject", [])))
    if comment:
        store.add_feedback(run_id=run_id, comment=f"[{REVIEWER}] Account-level: {comment}")
    for rule in rules:
        store.add_feedback(run_id=run_id, comment=f"[{REVIEWER}] Rule: {rule}")
    names = report_mod.signal_names(r)
    for n in reject:
        store.add_feedback(run_id=run_id, comment=f"[{REVIEWER}] Wouldn't pitch \"{names.get(n, n)}\": "
                                                  f"{r.signals[n - 1].claim if n <= len(r.signals) else ''}")
    try:
        diff = learn_stage.run_with_diff()
        learned = ("<p class='muted'>No new feedback to learn from.</p>" if diff is None else
                   "<ul>" + "".join(f"<li style='color:var(--green)'>+ {_e(x)}</li>" for x in diff[0])
                   + "".join(f"<li style='color:var(--red)'>− {_e(x)}</li>" for x in diff[1]) + "</ul>"
                   + ("" if any(diff) else "<p class='muted'>Lessons unchanged.</p>"))
    except Exception as e:  # the feedback is saved either way
        learned = f"<div class='err'>Saved, but updating the lessons failed: {_e(e)}. Run `acct learn` later.</div>"
    skip = sorted(set(r.skipped) | set(reject))
    job = start_job(r.account.query, skip, r.devin_customer, False) if "redraft_all" in form else None
    next_step = (f"<div class='card'><div class='label'>Redrafting</div><p>Drafting {_e(r.account.query)} again "
                 f"with these lessons. <a href='/job/{job}'>Follow the run</a>.</p></div>" if job else
                 f"<form class='card' method='post' action='/run'><input type='hidden' name='account' "
                 f"value='{_e(r.account.query)}'><input type='hidden' name='skip' value='{_e(','.join(map(str, skip)))}'>"
                 f"{'<input type=hidden name=devin_customer value=on>' if r.devin_customer else ''}"
                 f"<div class='actions'><button class='primary'>Redraft {_e(r.account.query)} with these lessons"
                 f"</button></div></form>")
    body = f"""
<div class="label">Overall feedback saved</div>
<h1>What the tool learned</h1>
<div class="card">{learned}<p class="muted">Every later draft reads these lessons (knowledge/lessons.md).</p></div>
{next_step}
<p><a href="/run/{_e(run_id)}">Back to this run</a> · <a href="/scores">Scores</a></p>"""
    return 200, _page("Feedback saved", body)


def scores_page() -> bytes:
    rows = store.reviews()
    trs = "".join(f'<tr><td><a href="/run/{_e(x["run_id"])}">{_e(x["account"])}</a></td><td class="muted">{_e(x["run_id"])}</td>'
                  f'<td>{_e(x["reviewer"])}</td><td>{x["send"] + x["edit"] + x["dont"]} of {x["people"]}</td>'
                  f'<td>{x["send"]}</td><td>{x["edit"]}</td><td>{x["dont"]}</td><td>{x["flagged"]}</td>'
                  f'<td><b>{x["score"]:.0f}</b></td></tr>' for x in rows)
    body = ("<div class='label'>Scores</div><h1>Scores by round</h1><p class='muted'>Send as is = 1, with edits = 0.5, "
            "don't send = 0, averaged over the people reviewed. Flagged = people whose drafts code had flagged.</p>"
            + (f"<table><tr><th>Account</th><th>Run</th><th>Reviewer</th><th>Reviewed</th><th>Send</th><th>Edit</th>"
               f"<th>Don't</th><th>Flagged</th><th>Score</th></tr>{trs}</table>" if trs else "<p>No reviews yet.</p>"))
    return _page("Scores", body)


# ---------- server ----------

class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes = b"", location: str | None = None) -> None:
        self.send_response(code)
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a) -> None:  # keep the terminal quiet
        pass

    def _local(self) -> bool:
        """Only this machine's own addresses. Checking Host blocks DNS rebinding: a site that points
        its name at 127.0.0.1 could otherwise read reports (real names) or start paid runs."""
        port = self.server.server_address[1]
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self._send(403, _page("Forbidden", "<p>Open this page at 127.0.0.1.</p>"))
            return False
        return True

    def do_GET(self) -> None:
        if not self._local():
            return
        url = urlparse(self.path)
        if url.path == "/":
            return self._send(200, home())
        if url.path == "/scores":
            return self._send(200, scores_page())
        if m := re.fullmatch(r"/job/([0-9a-f]{8})", url.path):
            code, body, loc = job_page(m.group(1))
            return self._send(code, body, loc)
        if m := re.fullmatch(r"/run/([0-9a-f-]+)", url.path):
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            return self._send(*run_page(m.group(1), q))
        self._send(404, _page("Not found", "<p>Not found.</p>"))

    def do_POST(self) -> None:
        if not self._local():
            return
        if self.headers.get("Origin") not in (None, f"http://{self.headers.get('Host')}"):
            return self._send(403, _page("Forbidden", "<p>Cross-site request refused.</p>"))
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            return self._send(413, _page("Too large", "<p>That form is too large.</p>"))
        form = parse_qs(self.rfile.read(n).decode(), keep_blank_values=True)
        path = urlparse(self.path).path
        if path == "/run":
            typed = form.get("account", [""])[0]
            account = clean_domain(typed)
            if not ACCOUNT_RE.match(account) or "." not in account:
                return self._send(200, home("Enter a company domain like toasttab.com.", {
                    "account": typed, "replay": "replay" in form, "devin_customer": "devin_customer" in form}))
            job = start_job(account, _skip_list(form.get("skip", [""])[0]), "devin_customer" in form,
                            "replay" in form)
            return self._send(303, b"", f"/job/{job}")
        if m := re.fullmatch(r"/run/([0-9a-f-]+)/draft", path):
            code, body, loc = draft_action(m.group(1), form)
            return self._send(code, body, loc)
        if m := re.fullmatch(r"/run/([0-9a-f-]+)/overall", path):
            return self._send(*overall(m.group(1), form))
        self._send(404, _page("Not found", "<p>Not found.</p>"))


def serve(port: int = 8765, open_browser: bool = True) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"Serving on {url} (local only). Ctrl-C to stop.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        for j in JOBS.values():
            if j["proc"].poll() is None:
                j["proc"].terminate()
