"""One instance of the self-hosted skill and its private owner panel."""

from datetime import datetime, timedelta, timezone
from functools import wraps
import hmac
import os
import secrets
import sqlite3
import threading
import time

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for

import content_policy
from provider import XAIKey
from settings import Config, PRESETS, skill_settings, system_settings
from skill import Skill, greeting, response, system_prompt
from storage import Storage


def create_app(config=None):
    config = config or Config.from_env()
    os.umask(0o077)
    app = Flask(__name__)
    app.config.update(SECRET_KEY=config.session_key, MAX_CONTENT_LENGTH=32768, MAX_FORM_MEMORY_SIZE=32768,
                      SESSION_COOKIE_NAME="alice_owner", SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Strict", PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
                      TRUSTED_HOSTS=["127.0.0.1", "localhost", "[::1]"] + ([config.domain] if config.domain else []))
    storage = Storage(config.database)
    key = XAIKey(config.database.parent / "xai.key", config.xai_key)
    skill = Skill(config, storage, key)
    last_cleanup = 0.0
    cleanup_lock = threading.Lock()
    app.extensions["alice"] = {"storage": storage, "skill": skill}

    def prune(days):
        nonlocal last_cleanup
        if time.monotonic() - last_cleanup < 900 or not cleanup_lock.acquire(blocking=False):
            return
        try:
            storage.prune(days)
            last_cleanup = time.monotonic()
        finally:
            cleanup_lock.release()

    @app.after_request
    def protect(reply):
        reply.headers["Cache-Control"] = "no-store"
        reply.headers["X-Content-Type-Options"] = "nosniff"
        reply.headers["Referrer-Policy"] = "no-referrer"
        reply.headers["Content-Security-Policy"] = ("default-src 'none'; style-src 'self'; script-src 'self'; "
                                                  "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        return reply

    @app.before_request
    def private_admin():
        if request.path.startswith("/admin"):
            if not local_host():
                abort(404)
            if request.method == "POST":
                issued = session.get("csrf", "")
                sent = request.form.get("csrf", "")
                if not issued or not hmac.compare_digest(sent.encode(), issued.encode()):
                    abort(403)

    def local_host():
        host = request.host.partition("]")[0] + "]" if request.host.startswith("[") else request.host.partition(":")[0]
        return host in {"127.0.0.1", "localhost", "[::1]"}

    def csrf():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(24)
        return session["csrf"]

    def owner(handler):
        @wraps(handler)
        def guarded(*args, **kwargs):
            if not session.get("owner"):
                return redirect(url_for("login"), 303)
            return handler(*args, **kwargs)
        return guarded

    @app.get("/")
    def index():
        return render_template("landing.html", repository_url=config.repository_url, owner_access=local_host())

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.post("/alice/<token>")
    def webhook(token):
        if not hmac.compare_digest(token.encode(), config.webhook_token.encode()):
            abort(404)
        try:
            settings = storage.settings()
            answer = skill.handle(request.get_json(silent=True), settings)
            prune(settings["retention_days"])
            return jsonify(answer)
        except PermissionError:
            return jsonify(error="wrong skill"), 403
        except ValueError:
            return jsonify(error="invalid Alice request"), 400
        except sqlite3.Error:
            app.logger.warning("Local database temporarily unavailable")
            return jsonify(response("Memory is temporarily unavailable. Please try again."))

    @app.route("/admin/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            password = request.form.get("password", "")
            if not hmac.compare_digest(password.encode(), config.admin_password.encode()):
                return render_template("login.html", csrf=csrf(), error="Incorrect password."), 401
            session.clear()
            session["owner"] = True
            session.permanent = True
            return redirect(url_for("admin"), 303)
        return render_template("login.html", csrf=csrf(), error="")

    @app.post("/admin/logout")
    @owner
    def logout():
        session.clear()
        return redirect(url_for("login"), 303)

    @app.get("/admin")
    @owner
    def admin():
        return render_template("overview.html", csrf=csrf())

    @app.route("/admin/skill", methods=["GET", "POST"])
    @owner
    def edit_skill():
        settings, error = storage.settings(), ""
        if request.method == "POST":
            try:
                storage.save_settings(skill_settings(request.form))
                flash("The new settings apply from the next turn.")
                return redirect(url_for("edit_skill"), 303)
            except ValueError as exc:
                error = str(exc)
        sliders = [(field, label, list(content_policy.CHOICES[field].values()),
                    list(options).index(settings["prompt"][field]))
                   for field, (label, options) in content_policy.SLIDERS.items()]
        prompt = system_prompt(settings)
        return render_template("skill.html", csrf=csrf(), settings=settings, presets=PRESETS, sliders=sliders,
            countries=content_policy.JURISDICTIONS, greeting=greeting(settings), prompt=prompt, error=error)

    @app.route("/admin/system", methods=["GET", "POST"])
    @owner
    def system():
        settings, error = storage.settings(), ""
        has_grok = bool(key.get())
        if request.method == "POST":
            try:
                updated = storage.save_settings(system_settings(request.form, has_grok, config.xai_calls_per_day))
                storage.prune(updated["retention_days"])
                flash("System settings saved.")
                return redirect(url_for("system"), 303)
            except ValueError as exc:
                error = str(exc)
        host = f"https://{config.domain}" if config.domain else request.host_url.rstrip("/")
        quota = settings["daily_limit"] if settings["daily_limit"] is not None else config.xai_calls_per_day
        return render_template("system.html", csrf=csrf(), settings=settings, has_grok=has_grok,
            used=storage.calls_today(), quota=quota, error=error, domain=config.domain,
            webhook_url=host + url_for("webhook", token=config.webhook_token), skill_id=config.skill_id)

    @app.post("/admin/xai-key")
    @owner
    def update_xai_key():
        action = request.form.get("action")
        try:
            if action == "save":
                value = request.form.get("xai_api_key", "").strip()
                if not value:
                    raise ValueError("Enter an xAI key.")
                key.put(value)
                flash("The xAI key has been saved on this server.")
            elif action == "clear":
                key.put("")
                flash("The xAI key has been disconnected.")
            else:
                abort(400)
        except ValueError as exc:
            flash(str(exc), "error")
        except OSError:
            flash("The server could not update the key.", "error")
        return redirect(url_for("system", _anchor="provider"), 303)

    def check_profile(profile):
        if len(profile) != 64 or any(c not in "0123456789abcdef" for c in profile):
            abort(404)

    @app.get("/admin/history")
    @owner
    def history():
        profile = request.args.get("profile") or None
        if profile:
            check_profile(profile)
        view = "calls" if request.args.get("view") == "calls" else "messages"
        page = request.args.get("page", 1, type=int)
        page = min(max(page, 1), 200)
        settings = storage.settings()
        days = settings["retention_days"]
        prune(days)
        if view == "calls":
            rows = storage.recent_calls(days, profile, page)
        else:
            rows = storage.recent_messages(days, profile, page)
        return render_template("history.html", csrf=csrf(), settings=settings, profile=profile, view=view, page=page,
            rows=rows[:50], more=len(rows) > 50 and page < 200, profiles=storage.profiles(days))

    @app.get("/admin/calls/<turn>")
    @owner
    def call_detail(turn):
        check_profile(turn)
        settings = storage.settings()
        record = storage.get_call(turn, settings["retention_days"])
        if record is None:
            abort(404)
        return render_template("call.html", csrf=csrf(), call=record)

    @app.get("/admin/profiles/<profile>/export")
    @owner
    def export(profile):
        check_profile(profile)
        data = storage.export_profile(profile, storage.settings()["retention_days"])
        reply = jsonify(data)
        reply.headers["Content-Disposition"] = f'attachment; filename="alice-{profile[:12]}.json"'
        return reply

    @app.post("/admin/profiles/<profile>/delete")
    @owner
    def delete(profile):
        check_profile(profile)
        if request.form.get("confirm") != "yes":
            abort(400)
        storage.delete_profile(profile)
        flash("The local profile records have been deleted.")
        return redirect(url_for("history", _anchor="profiles"), 303)

    @app.template_filter("msk")
    def format_msk(ts):
        return datetime.fromtimestamp(ts, timezone(timedelta(hours=3))).strftime("%Y-%m-%d %H:%M UTC+3")

    @app.template_filter("call_status")
    def call_status(status):
        return {"pending": "Pending", "completed": "Completed", "empty": "Empty reply",
                "incomplete": "Incomplete reply", "http_error": "HTTP error",
                "transport_error": "Connection error", "invalid_response": "Invalid response",
                "internal_error": "Processing error"}.get(status, status)

    return app
