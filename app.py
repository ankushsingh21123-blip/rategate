"""RateGate: backend rate-limiting service (Flask API + SQLite).

Issue an API key, spend tokens from a token bucket per key, get 429 with a
retry-after when the bucket is empty, and read usage stats. Clock is injectable
so the refill logic is testable. Synthetic demo only. AI-assisted practice project.
"""
import os
import secrets
import sqlite3
import time
from flask import Flask, g, jsonify, request


def create_app(db_path=None, clock=time.time, capacity=5, refill_per_sec=0.5):
    app = Flask(__name__)
    app.config.update(DB_PATH=db_path or os.environ.get("RATEGATE_DB", "/tmp/rategate.db"),
                      CLOCK=clock, CAPACITY=capacity, REFILL=refill_per_sec)

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DB_PATH"])
            g.db.row_factory = sqlite3.Row
            g.db.executescript(
                "CREATE TABLE IF NOT EXISTS keys(name TEXT PRIMARY KEY, key TEXT NOT NULL UNIQUE, tokens REAL NOT NULL, updated REAL NOT NULL, allowed INTEGER NOT NULL DEFAULT 0, blocked INTEGER NOT NULL DEFAULT 0);")
        return g.db

    @app.teardown_appcontext
    def close(_e):
        c = g.pop("db", None)
        if c is not None:
            c.close()

    def err(m, code=400, **extra):
        body = {"error": m}
        body.update(extra)
        return jsonify(body), code

    def view(row):
        return {"name": row["name"], "key": row["key"], "tokens": round(row["tokens"], 3),
                "capacity": app.config["CAPACITY"], "allowed": row["allowed"], "blocked": row["blocked"]}

    @app.get("/")
    def index():
        return jsonify({"service": "rategate", "endpoints": ["/api/health", "/api/keys", "/api/keys/<name>", "/api/keys/<name>/hit"]})

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "service": "rategate"})

    @app.post("/api/keys")
    def create_key():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or not isinstance(payload.get("name"), str):
            return err("name must be a string")
        name = payload["name"].strip().lower()
        if "/" in name or name in (".", ".."):
            return err("name must be a single URL path segment")
        if not name or len(name) > 40:
            return err("name required (max 40 chars)")
        now = app.config["CLOCK"]()
        try:
            db().execute("INSERT INTO keys(name,key,tokens,updated) VALUES (?,?,?,?)",
                         (name, secrets.token_hex(12), float(app.config["CAPACITY"]), now))
            db().commit()
        except sqlite3.IntegrityError:
            return err("key already exists", 409)
        return jsonify(view(db().execute("SELECT * FROM keys WHERE name=?", (name,)).fetchone())), 201

    @app.get("/api/keys/<name>")
    def get_key(name):
        row = db().execute("SELECT * FROM keys WHERE name=?", (name.lower(),)).fetchone()
        return jsonify(view(row)) if row else err("not found", 404)

    @app.post("/api/keys/<name>/hit")
    def hit(name):
        row = db().execute("SELECT * FROM keys WHERE name=?", (name.lower(),)).fetchone()
        if not row:
            return err("not found", 404)
        now = app.config["CLOCK"]()
        cap, rate = app.config["CAPACITY"], app.config["REFILL"]
        tokens = min(cap, row["tokens"] + max(0.0, now - row["updated"]) * rate)
        if tokens >= 1:
            db().execute("UPDATE keys SET tokens=?,updated=?,allowed=allowed+1 WHERE name=?",
                         (tokens - 1, now, row["name"]))
            db().commit()
            fresh = db().execute("SELECT * FROM keys WHERE name=?", (row["name"],)).fetchone()
            return jsonify({"allowed": True, "remaining": round(fresh["tokens"], 3)}), 200
        db().execute("UPDATE keys SET tokens=?,updated=?,blocked=blocked+1 WHERE name=?", (tokens, now, row["name"]))
        db().commit()
        wait = (1 - tokens) / rate if rate else 0
        return err("rate limit exceeded", 429, retry_after_seconds=round(wait, 2))

    @app.delete("/api/keys/<name>")
    def delete_key(name):
        cur = db().execute("DELETE FROM keys WHERE name=?", (name.lower(),))
        db().commit()
        return (jsonify({"deleted": name.lower()}) if cur.rowcount else err("not found", 404))

    return app


app = create_app()

if __name__ == "__main__":
    app.run()
