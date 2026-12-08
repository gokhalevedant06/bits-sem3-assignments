"""ServiceMate web chat with a live trace panel - LOCAL DEMO ONLY (127.0.0.1, no logins).

    python -m src.web                 # then open http://127.0.0.1:8000
    python -m src.web --port 8001

An extra way into the SAME engine: it creates the normal Manager (Methods 1-4; Method 5 later through the same
switch) and calls greeting() / interrupted_request() / handle(), exactly like the terminal app (src/main.py).
Nothing about the engine's behaviour changes. The trace is the logger's own events for the turn (already masked,
identical to the lines written to logs/web.log). Prayogshala runs and the 42-case tests still use the terminal.

Single-threaded on purpose: one local user, one session at a time, and SQLite connections stay on one thread.
"""
import argparse
import json
import sqlite3
import traceback
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from ..config import Settings
from ..logger import Logger
from ..agents import make_manager as make_engine, model_warning
from ..manager import Manager

PAGE = Path(__file__).with_name("index.html")

# Method number -> settings switches (same as the terminal flags in the README)
METHODS = {
    "1": {"label": "Method 1 · List memory", "ltm_mode": "rows", "agent_mode": "react"},
    "2": {"label": "Method 2 · Paragraph memory", "agent_mode": "react"},
    "3": {"label": "Method 3 · Paragraph + coded pre-checks", "prereq": "on", "agent_mode": "react"},
    "4": {"label": "Method 4 · One-tool baseline", "agent_mode": "baseline"},
    "5": {"label": "Method 5 · LangGraph (default, best of 1–4 + fixes)", "agent_mode": "langgraph"},
}


class Session:
    """The one active chat. 'New session' or a page reload replaces it - like restarting the terminal app."""
    mgr: Manager | None = None
    method: str = "5"


def make_manager(member: str, method: str, day: str, now_time: str) -> Manager:
    opts = {k: v for k, v in METHODS[method].items() if k != "label"}
    s = Settings().override(run_id="web", now_time=now_time or None, **opts)
    log = Logger(s.log_file, s.run_id, s.db_path)
    log.trace = []   # so the SESSION line of the new session is in the first trace too
    return make_engine(s, member, date.fromisoformat(day) if day else date.today(), logger=log)


def pending_of(mgr: Manager):
    p = mgr.state.pending
    return {"tool": p.get("tool"), "summary": p.get("summary")} if p else None


def collect(mgr: Manager, fn, *args):
    """Run one engine call with the logger's trace switched on; return (result, trace events)."""
    mgr.log.trace = []
    try:
        return fn(*args), mgr.log.trace
    finally:
        trace, mgr.log.trace = mgr.log.trace, None


class Handler(BaseHTTPRequestHandler):
    server_version = "ServiceMateWeb/1.0"

    def log_message(self, fmt, *args):   # keep the terminal quiet; the engine has its own log
        pass

    def _send(self, code: int, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE.read_text(encoding="utf-8"), "text/html")
        if self.path == "/members":
            con = sqlite3.connect(Settings().db_path)
            rows = con.execute("SELECT m.member_id, m.name, p.name, m.status FROM members m "
                               "JOIN plans p USING(plan_id) ORDER BY m.member_id").fetchall()
            con.close()
            return self._send(200, {
                "members": [{"id": i, "first_name": n.split()[0], "plan": p, "status": st} for i, n, p, st in rows],
                "methods": {k: v["label"] for k, v in METHODS.items()}})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            body = self._body()
            if self.path == "/start":
                return self._start(body)
            if self.path == "/message":
                return self._message(body)
            self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001 - shown to the user as a friendly error, details in the terminal
            traceback.print_exc()
            self._send(500, {"error": f"Something went wrong on the server ({type(e).__name__}). "
                                      "Is Ollama running and the model pulled? Details are in the terminal."})

    def _start(self, b):
        method = str(b.get("method") or "5")
        if method not in METHODS:
            return self._send(400, {"error": f"Unknown method {method}"})
        if Session.mgr:
            Session.mgr.close()
            Session.mgr = None
        try:
            mgr = make_manager(str(b.get("member") or "").strip(), method, b.get("date") or "", b.get("time") or "")
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        Session.mgr, Session.method = mgr, method
        trace, mgr.log.trace = mgr.log.trace or [], None   # the SESSION line
        messages = [{"role": "bot", "text": mgr.greeting()}]
        req = mgr.interrupted_request()
        if req:   # crashed mid-request last time: carry on, like the terminal app does
            reply, more = collect(mgr, mgr.handle, req)
            trace += more
            messages.append({"role": "bot", "text": reply})
        self._send(200, {"session_id": mgr.session_id, "model": mgr.s.model, "method": METHODS[method]["label"],
                         "member": mgr.member_id, "date": mgr.today.isoformat(), "warning": model_warning(mgr.s.model), "time": mgr.now.strftime("%H:%M"),
                         "resumed": mgr.state.resumed, "messages": messages, "pending": pending_of(mgr),
                         "trace": trace})

    def _message(self, b):
        mgr = Session.mgr
        text = str(b.get("text") or "").strip()
        if not mgr:
            return self._send(409, {"error": "No session yet - press New session."})
        if not text:
            return self._send(400, {"error": "Empty message."})
        reply, trace = collect(mgr, mgr.handle, text)
        self._send(200, {"reply": reply, "pending": pending_of(mgr), "trace": trace})


def main():
    ap = argparse.ArgumentParser(description="ServiceMate web chat with live trace (local demo only)")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    srv = HTTPServer(("127.0.0.1", a.port), Handler)   # local only
    print(f"ServiceMate web chat on http://127.0.0.1:{a.port}  (Ctrl+C to stop; log: logs/web.log)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        if Session.mgr:
            Session.mgr.close()
        srv.server_close()


if __name__ == "__main__":
    main()
