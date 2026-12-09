# RateGate

Backend rate-limiting service: Flask API + SQLite. Issue an API key, spend tokens from a per-key token bucket, get a 429 with `retry_after_seconds` when the bucket is empty, and read allowed/blocked counters. The clock is injectable, so refill and cap behaviour are covered by tests.

AI-assisted practice project with synthetic data only. Built for a backend development internship application.

API: `GET /api/health`, `POST /api/keys`, `GET/DELETE /api/keys/<name>`, `POST /api/keys/<name>/hit`.

Run tests: `pip install flask pytest && pytest -q` (7 tests).
