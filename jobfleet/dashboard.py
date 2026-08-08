"""Local control panel: what the bot did, and a big red stop button.

Stdlib http.server on localhost only. No framework, no build step, no account.
Nothing here is exposed to the network -- it binds 127.0.0.1 and serves one page.
"""
from __future__ import annotations

import html
import json
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs

from . import analytics, board, cache, config, db, llm

_CSS = """
:root{--bg:#fbfaf7;--fg:#1a1a1a;--dim:#666;--line:#e3e0d8;--ok:#1f7a4d;--bad:#a8321f}
@media(prefers-color-scheme:dark){:root{--bg:#14140f;--fg:#eee;--dim:#999;--line:#2e2e28}}
*{box-sizing:border-box}body{margin:0;padding:2rem;background:var(--bg);color:var(--fg);
font:15px/1.55 ui-sans-serif,system-ui,sans-serif;max-width:60rem;margin-inline:auto}
h1{font-size:1.4rem;margin:0 0 .2rem}h2{font-size:1rem;margin:2rem 0 .6rem;color:var(--dim);
text-transform:uppercase;letter-spacing:.06em}
.bar{display:flex;gap:.8rem;align-items:center;padding:1rem;border:1px solid var(--line);
border-radius:8px;margin:1rem 0}
.stop{background:var(--bad);color:#fff;border:0;padding:.6rem 1.4rem;border-radius:6px;
font-size:1rem;cursor:pointer}.go{background:var(--ok)}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{text-align:left;padding:.4rem .6rem;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--dim);font-weight:600}code{font-size:13px;color:var(--dim)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(11rem,1fr));gap:.8rem}
.card{border:1px solid var(--line);border-radius:8px;padding:.8rem}
.n{font-size:1.6rem;font-weight:600}.wrap{overflow-x:auto}
.act{white-space:nowrap}.act form{display:inline}
.act button{font-size:11px;padding:.15rem .4rem;margin-right:.15rem;border:1px solid var(--line);
background:transparent;color:var(--dim);border-radius:4px;cursor:pointer}
.act button:hover{color:var(--fg);border-color:var(--fg)}
a{color:inherit}.hint{color:var(--dim);font-size:13px;margin:.4rem 0 0}
"""


def _rows_html(rows, cols, actions: str = "") -> str:
    """actions: 'email' or 'resume' adds one-click outcome buttons per row."""
    head = "".join(f"<th>{c}</th>" for c in cols) + ("<th>mark</th>" if actions else "")
    body = ""
    for r in rows:
        cells = "".join(
            f"<td>{html.escape(str(r[c] if r[c] is not None else ''))[:160]}</td>" for c in cols
        )
        if actions:
            keys = r.keys()
            jid = r["job_id"] if "job_id" in keys else ""
            cells += "<td class=act>" + "".join(
                f'<form method=post action=/mark>'
                f'<input type=hidden name=job_id value="{html.escape(str(jid))}">'
                f'<input type=hidden name=kind value="{actions}">'
                f'<input type=hidden name=outcome value="{o}">'
                f'<button title="mark {o}">{o[:4]}</button></form>'
                for o in ("sent", "reply", "interview", "offer")
            ) + "</td>"
        body += f"<tr>{cells}</tr>"
    if not rows:
        body = f'<tr><td colspan={len(cols) + 1}><em>nothing yet</em></td></tr>'
    return f'<div class="wrap"><table><tr>{head}</tr>{body}</table></div>'


def page(profile: str = "") -> str:
    stopped = config.stopped()
    apps = db.rows(
        "SELECT a.job_id, a.status, j.company, j.title, a.detail FROM applications a "
        "JOIN jobs j ON j.id=a.job_id ORDER BY a.at DESC LIMIT 25"
    )
    drafts = db.rows(
        "SELECT d.job_id, c.name, c.email, d.subject, d.status, d.variant FROM drafts d "
        "LEFT JOIN contacts c ON c.id=d.contact_id ORDER BY d.at DESC LIMIT 15"
    )
    top = db.rows(
        "SELECT j.id AS job_id, j.company, j.title, j.score, j.reason FROM jobs j "
        "LEFT JOIN applications a ON a.job_id=j.id WHERE a.id IS NULL "
        "ORDER BY j.score DESC LIMIT 15"
    )
    counts = {
        "jobs found": db.rows("SELECT COUNT(*) n FROM jobs")[0]["n"],
        "submitted": db.rows("SELECT COUNT(*) n FROM applications WHERE status='submitted'")[0]["n"],
        "filled, awaiting you": db.rows("SELECT COUNT(*) n FROM applications WHERE status='filled'")[0]["n"],
        "drafts waiting": db.rows("SELECT COUNT(*) n FROM drafts WHERE status='drafted'")[0]["n"],
        "contacts found": db.rows("SELECT COUNT(*) n FROM contacts")[0]["n"],
    }
    cards = "".join(f'<div class="card"><div class="n">{v}</div>{k}</div>' for k, v in counts.items())
    spend, cstats = llm.spend_report(), cache.stats()

    return f"""<!doctype html><meta charset=utf-8><title>jobfleet</title>
<meta name=viewport content="width=device-width,initial-scale=1"><style>{_CSS}</style>
<h1>jobfleet</h1><code>{html.escape(profile or 'all profiles')} &middot; {time.strftime('%Y-%m-%d %H:%M')}</code>
<form method=post action="/{'resume' if stopped else 'stop'}" class=bar>
  <button class="stop {'go' if stopped else ''}">{'RESUME' if stopped else 'STOP EVERYTHING'}</button>
  <span>{'Halted. Nothing will run until you resume.' if stopped else 'Running. This button stops every loop immediately.'}</span>
</form>
<div class=grid>{cards}</div>
<h2>Applications</h2>{_rows_html(apps, ['status','company','title','detail'], actions='resume')}
<p class=hint>A row stuck on <code>filled</code> usually names a required question your profile
does not cover. Add it to <code>answers:</code> and re-run.
Screenshots: <code>{html.escape(str(config.home() / 'screenshots'))}</code></p>
<h2>Drafts waiting for you</h2>{_rows_html(drafts, ['name','email','subject','status','variant'], actions='email')}
<p class=hint>Open them in Gmail drafts or <code>{html.escape(str(config.home() / 'drafts'))}</code>,
send the ones you like, then press <b>sent</b> above. That is what teaches it which angle works.</p>
<h2>Best matches not yet applied to</h2>{_rows_html(top, ['score','company','title','reason'])}
<h2>Cost and cache</h2>
<div class=grid>
 <div class=card><div class="n">${spend['estimated_usd']}</div>estimated spend this session</div>
 <div class=card><div class="n">{spend['served_from_disk_cache']}</div>calls served from cache</div>
 <div class=card><div class="n">{cstats['entries']}</div>cache entries</div>
 <div class=card><div class="n">{spend['cache_read_tokens']}</div>prompt-cache tokens read</div>
</div>
<h2>Shared board</h2><pre><code>{html.escape(json.dumps(board.summary(), indent=1))}</code></pre>
<h2>What is working</h2><pre><code>{html.escape(json.dumps(analytics.report(), indent=1))}</code></pre>
"""


class Handler(BaseHTTPRequestHandler):
    profile = ""

    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8") -> None:
        raw = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path.startswith("/api"):
            self._send(200, json.dumps(analytics.report(), indent=1), "application/json")
        else:
            self._send(200, page(self.profile))

    def do_POST(self) -> None:
        if self.path == "/stop":
            config.stop()
            db.log("kill_switch", self.profile, action="stop")
        elif self.path == "/resume":
            config.resume()
            db.log("kill_switch", self.profile, action="resume")
        elif self.path == "/mark":
            form = self._form()
            if form.get("job_id"):
                analytics.mark(form.get("kind", "email"), form["job_id"], form.get("outcome", "reply"))
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def _form(self) -> dict[str, str]:
        size = int(self.headers.get("Content-Length", 0) or 0)
        raw = self.rfile.read(size).decode("utf-8", "replace")
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def log_message(self, *args) -> None:  # quiet
        pass


def serve(profile: str = "", port: int = 8787, open_browser: bool = True) -> None:
    Handler.profile = profile
    srv = HTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"dashboard: {url}  (ctrl-c to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.server_close()
