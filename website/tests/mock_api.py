#!/usr/bin/env python3
"""A small in-memory stand-in for the Candela accounts server, for website tests and screenshots.

It serves a built site (website/dist, built with --api) and implements the accounts API contract of the real
server (docs in website/README.md): session cookie, CSRF cookie + header, registration with email confirmation,
sign-in with "remember me", password reset, profile, plan / waiting list, data export and deletion, rate limiting.
Nothing is stored on disk and no email is sent: the "emails" are kept in memory and listed at GET /__mock/outbox
(with their links), so a test can open the confirmation link like a person would.

Test hooks (not part of the contract):
    GET  /__mock/outbox                 → the emails sent so far
    POST /__mock/fail {"path", "status", "error", "times"?}   → the next call(s) of that API path fail like that
    POST /__mock/reset                  → forget every account, session and email

    python3 website/tests/mock_api.py --dist website/dist --port 8765

Standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import functools
import hashlib
import http.server
import json
import secrets
import sys
import threading
import time
import urllib.parse
from pathlib import Path

WEBSITE = Path(__file__).resolve().parent.parent
COMMON_PASSWORDS = {"1234567890", "qwertyuiop", "password12", "password123", "1q2w3e4r5t", "iloveyou12", "qwerty1234"}
SESSION_DAYS = 30
VERIFY_HOURS = 48
RESET_HOURS = 1
LOGIN_ATTEMPTS = 5
LOCKOUT_SECONDS = 300


def now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def iso(moment: datetime.datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    """Accounts, sessions, tokens and the outbox, guarded by one lock."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.users: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.tokens: dict[str, dict] = {}  # sha256(token) → {kind, user, expires}
        self.outbox: list[dict] = []
        self.failures: dict[str, dict] = {}
        self.attempts: dict[str, list[float]] = {}

    def by_email(self, email: str) -> dict | None:
        email = email.strip().lower()
        return next((u for u in self.users.values() if u["email"].lower() == email), None)

    def issue(self, kind: str, user: dict, hours: int) -> str:
        token = secrets.token_urlsafe(32)  # 256 bits
        self.tokens[digest(token)] = {"kind": kind, "user": user["id"], "expires": now() + datetime.timedelta(hours=hours)}
        return token

    def public(self, user: dict) -> dict:
        return {
            "id": user["id"],
            "email": user["email"],
            "name": user["name"],
            "lang": user["lang"],
            "emailVerified": user["emailVerified"],
            "createdAt": user["createdAt"],
            "plan": dict(user["plan"]),
            "waitlist": [dict(entry) for entry in user["waitlist"]],
        }


class Handler(http.server.SimpleHTTPRequestHandler):
    """Serves the site and the API."""

    store: Store
    plans_path: Path

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - signature of the base class
        if getattr(self.server, "verbose", False):
            super().log_message(format, *args)

    # -- plumbing -------------------------------------------------------------------------------------------------
    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def cookies(self) -> dict[str, str]:
        result: dict[str, str] = {}
        for part in (self.headers.get("Cookie") or "").split(";"):
            if "=" in part:
                name, value = part.strip().split("=", 1)
                result[name] = urllib.parse.unquote(value)
        return result

    def reply(self, status: int, body: object = None, headers: dict[str, str] | None = None,
              cookies: list[str] | None = None) -> None:
        data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        for cookie in cookies or []:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if data:
            self.wfile.write(data)

    def error(self, status: int, code: str, headers: dict[str, str] | None = None) -> None:
        self.reply(status, {"error": code}, headers)

    def body(self) -> dict | None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 64 * 1024:
            return None
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def session_user(self) -> tuple[str | None, dict | None]:
        sid = self.cookies().get("candela_session")
        session = self.store.sessions.get(digest(sid)) if sid else None
        if not session or session["expires"] < now():
            return None, None
        session["expires"] = now() + datetime.timedelta(days=SESSION_DAYS)
        return sid, self.store.users.get(session["user"])

    def start_session(self, user: dict, remember: bool) -> str:
        sid = secrets.token_urlsafe(32)
        self.store.sessions[digest(sid)] = {"user": user["id"], "expires": now() + datetime.timedelta(days=SESSION_DAYS)}
        cookie = f"candela_session={sid}; Path=/; HttpOnly; SameSite=Lax"
        if remember:
            cookie += f"; Max-Age={SESSION_DAYS * 86400}"
        return cookie

    def mail(self, to: str, subject: str, link: str | None = None) -> None:
        self.store.outbox.append({"to": to, "subject": subject, "link": link, "at": iso(now())})

    def link(self, path: str, token: str) -> str:
        host = self.headers.get("Host") or "127.0.0.1"
        # Like the real server: the token rides in the fragment, so it never reaches server logs or a Referer header.
        return f"http://{host}/account/{path}/#token={token}"

    # -- routing --------------------------------------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        self.route("GET")

    def do_POST(self) -> None:  # noqa: N802
        self.route("POST")

    def do_PATCH(self) -> None:  # noqa: N802
        self.route("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self.route("DELETE")

    def route(self, method: str) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/__mock/"):
            with self.store.lock:
                return self.mock(method, path)
        if not path.startswith("/api/"):
            if method == "GET":
                return super().do_GET()
            return self.error(405, "method_not_allowed")
        api_path = path[4:]
        with self.store.lock:
            failure = self.store.failures.get(api_path)
            if failure:
                failure["times"] -= 1
                if failure["times"] <= 0:
                    del self.store.failures[api_path]
                headers = {"Retry-After": "120"} if failure["status"] == 429 else None
                return self.error(failure["status"], failure["error"], headers)
            if method != "GET":
                token = self.cookies().get("candela_csrf")
                if not token or self.headers.get("X-CSRF-Token") != token:
                    return self.error(403, "csrf")
            handler = getattr(self, f"api_{method.lower()}_{api_path.strip('/').replace('/', '_')}", None)
            if handler is None:
                return self.error(404, "not_found")
            body = self.body() if method != "GET" else {}
            if body is None:
                return self.error(400, "invalid_request")
            return handler(body)

    def mock(self, method: str, path: str) -> None:
        if path == "/__mock/outbox" and method == "GET":
            return self.reply(200, self.store.outbox)
        if path == "/__mock/reset" and method == "POST":
            self.store.reset()
            return self.reply(204)
        if path == "/__mock/fail" and method == "POST":
            data = self.body() or {}
            self.store.failures[str(data.get("path"))] = {
                "status": int(data.get("status", 500)), "error": str(data.get("error", "server")),
                "times": int(data.get("times", 1)),
            }
            return self.reply(204)
        return self.error(404, "not_found")

    # -- API ------------------------------------------------------------------------------------------------------
    def api_get_health(self, _: dict) -> None:
        self.reply(200, {"status": "ok", "version": "mock"})

    def api_get_plans(self, _: dict) -> None:
        self.reply(200, json.loads(self.plans_path.read_text(encoding="utf-8")))

    def api_get_csrf(self, _: dict) -> None:
        token = secrets.token_urlsafe(24)
        self.reply(204, cookies=[f"candela_csrf={token}; Path=/; SameSite=Strict"])

    def weak(self, password: object, email: str) -> bool:
        return (not isinstance(password, str) or len(password) < 10 or password.lower() in COMMON_PASSWORDS
                or password.strip().lower() == email.strip().lower())

    def rate_limited(self, key: str) -> bool:
        recent = [t for t in self.store.attempts.get(key, []) if t > time.time() - LOCKOUT_SECONDS]
        self.store.attempts[key] = recent
        return len(recent) >= LOGIN_ATTEMPTS

    def api_post_auth_register(self, data: dict) -> None:
        email = str(data.get("email") or "").strip()
        if "@" not in email or "." not in email.rsplit("@", 1)[-1] or " " in email:
            return self.error(400, "invalid_email")
        if not str(data.get("name") or "").strip():
            return self.error(400, "name_required")
        if self.weak(data.get("password"), email):
            return self.error(400, "weak_password")
        if data.get("acceptTerms") is not True:
            return self.error(400, "terms_required")
        existing = self.store.by_email(email)
        if existing:
            self.mail(email, "You already have a Candela account")
            return self.reply(202, {"status": "verification_sent"})
        user = {
            "id": secrets.token_hex(8), "email": email, "name": str(data["name"]).strip()[:100],
            "lang": "en" if data.get("lang") == "en" else "ru", "emailVerified": False, "createdAt": iso(now()),
            "password": digest(str(data["password"])), "plan": {"id": "free", "billing": None}, "waitlist": [],
        }
        plan, billing = data.get("plan"), data.get("billing") or "monthly"
        if plan in ("pro", "studio") and billing in ("monthly", "yearly"):
            user["waitlist"].append({"plan": plan, "billing": billing, "createdAt": iso(now())})
        self.store.users[user["id"]] = user
        token = self.store.issue("verify", user, VERIFY_HOURS)
        self.mail(email, "Confirm your email", self.link("verify", token))
        self.reply(202, {"status": "verification_sent"})

    def take(self, kind: str, token: object) -> tuple[dict | None, str | None]:
        record = self.store.tokens.get(digest(str(token or "")))
        if not record or record["kind"] != kind:
            return None, "invalid_token"
        del self.store.tokens[digest(str(token))]
        if record["expires"] < now():
            return None, "expired_token"
        return self.store.users.get(record["user"]), None

    def api_post_auth_verify(self, data: dict) -> None:
        user, problem = self.take("verify", data.get("token"))
        if problem or not user:
            return self.error(400, problem or "invalid_token")
        user["emailVerified"] = True
        self.reply(200, {"status": "verified"})

    def api_post_auth_resend(self, data: dict) -> None:
        user = self.store.by_email(str(data.get("email") or ""))
        if user and not user["emailVerified"]:
            self.mail(user["email"], "Confirm your email", self.link("verify", self.store.issue("verify", user, VERIFY_HOURS)))
        self.reply(202, {"status": "verification_sent"})

    def api_post_auth_login(self, data: dict) -> None:
        email = str(data.get("email") or "")
        key = email.strip().lower()
        if self.rate_limited(key):
            return self.error(429, "rate_limited", {"Retry-After": str(LOCKOUT_SECONDS)})
        user = self.store.by_email(email)
        if not user or user["password"] != digest(str(data.get("password") or "")):
            self.store.attempts.setdefault(key, []).append(time.time())
            return self.error(401, "invalid_credentials")
        if not user["emailVerified"]:
            return self.error(403, "email_not_verified")
        old, _ = self.session_user()
        if old:
            self.store.sessions.pop(digest(old), None)
        cookie = self.start_session(user, bool(data.get("remember")))
        self.reply(200, {"user": self.store.public(user)}, cookies=[cookie])

    def api_post_auth_logout(self, _: dict) -> None:
        sid, _user = self.session_user()
        if sid:
            self.store.sessions.pop(digest(sid), None)
        self.reply(204, cookies=["candela_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"])

    def api_post_auth_forgot(self, data: dict) -> None:
        user = self.store.by_email(str(data.get("email") or ""))
        if user:
            self.mail(user["email"], "Reset your password", self.link("reset", self.store.issue("reset", user, RESET_HOURS)))
        self.reply(202, {"status": "reset_sent"})

    def api_post_auth_reset(self, data: dict) -> None:
        record = self.store.tokens.get(digest(str(data.get("token") or "")))
        if record and record["kind"] == "reset":
            user = self.store.users.get(record["user"])
            if user and self.weak(data.get("password"), user["email"]):
                return self.error(400, "weak_password")
        user, problem = self.take("reset", data.get("token"))
        if problem or not user:
            return self.error(400, problem or "invalid_token")
        user["password"] = digest(str(data["password"]))
        self.store.sessions = {k: s for k, s in self.store.sessions.items() if s["user"] != user["id"]}
        self.reply(200, {"status": "password_changed"})

    def signed_in(self) -> dict | None:
        _, user = self.session_user()
        if not user:
            self.error(401, "unauthenticated")
        return user

    def api_get_me(self, _: dict) -> None:
        user = self.signed_in()
        if user:
            self.reply(200, {"user": self.store.public(user)})

    def api_patch_me(self, data: dict) -> None:
        user = self.signed_in()
        if not user:
            return
        if "name" in data:
            name = str(data.get("name") or "").strip()
            if not name:
                return self.error(400, "name_required")
            user["name"] = name[:100]
        if data.get("lang") in ("ru", "en"):
            user["lang"] = data["lang"]
        self.reply(200, {"user": self.store.public(user)})

    def api_delete_me(self, data: dict) -> None:
        user = self.signed_in()
        if not user:
            return
        if user["password"] != digest(str(data.get("password") or "")):
            return self.error(401, "invalid_credentials")
        del self.store.users[user["id"]]
        self.store.sessions = {k: s for k, s in self.store.sessions.items() if s["user"] != user["id"]}
        self.reply(204, cookies=["candela_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"])

    def api_post_me_password(self, data: dict) -> None:
        user = self.signed_in()
        if not user:
            return
        if user["password"] != digest(str(data.get("current") or "")):
            return self.error(401, "invalid_credentials")
        if self.weak(data.get("password"), user["email"]):
            return self.error(400, "weak_password")
        user["password"] = digest(str(data["password"]))
        sid, _ = self.session_user()
        self.store.sessions = {k: s for k, s in self.store.sessions.items() if s["user"] != user["id"] or k == digest(sid or "")}
        self.reply(204)

    def api_post_me_plan(self, data: dict) -> None:
        user = self.signed_in()
        if not user:
            return
        plan, billing = data.get("plan"), data.get("billing")
        if plan not in ("free", "pro", "studio") or billing not in ("monthly", "yearly"):
            return self.error(400, "invalid_plan")
        if plan == "free":
            user["plan"] = {"id": "free", "billing": None}
        else:
            entry = next((w for w in user["waitlist"] if w["plan"] == plan), None)
            if entry:
                entry["billing"] = billing
            else:
                user["waitlist"].append({"plan": plan, "billing": billing, "createdAt": iso(now())})
        self.reply(200, {"user": self.store.public(user)})

    def api_get_me_export(self, _: dict) -> None:
        user = self.signed_in()
        if user:
            self.reply(200, {"exportedAt": iso(now()), "user": self.store.public(user)},
                       headers={"Content-Disposition": 'attachment; filename="candela-account.json"'})


def make_server(dist: Path, port: int, plans: Path = WEBSITE / "plans.json", verbose: bool = False) -> http.server.ThreadingHTTPServer:
    """A server on 127.0.0.1:port (0 = any free port) serving `dist` and the mock API."""
    handler = type("BoundHandler", (Handler,), {"store": Store(), "plans_path": plans})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), functools.partial(handler, directory=str(dist)))
    server.verbose = verbose  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mock_api.py", description="Serves a built site with an in-memory accounts API.")
    parser.add_argument("--dist", default=str(WEBSITE / "dist"), help="the built site (default: website/dist)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--verbose", action="store_true", help="log every request")
    args = parser.parse_args(argv)
    server = make_server(Path(args.dist), args.port, verbose=args.verbose)
    print(f"Mock accounts server on http://127.0.0.1:{server.server_address[1]}/ (outbox: /__mock/outbox)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
