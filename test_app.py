import pytest
from app import create_app


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def tick(self, s):
        self.t += s


@pytest.fixture
def clk():
    return Clock()


@pytest.fixture
def c(tmp_path, clk):
    return create_app(str(tmp_path / "t.db"), clock=clk).test_client()


def key(c, name="app"):
    return c.post("/api/keys", json={"name": name})


def test_health_and_root(c):
    assert c.get("/api/health").json["service"] == "rategate"
    assert "rategate" in c.get("/").json["service"]


def test_create_key_starts_full(c):
    r = key(c)
    assert r.status_code == 201 and r.json["tokens"] == 5.0 and len(r.json["key"]) == 24


def test_duplicate_and_validation(c):
    key(c)
    assert key(c).status_code == 409
    assert c.post("/api/keys", json={"name": ""}).status_code == 400
    assert c.post("/api/keys", json={"name": "x" * 41}).status_code == 400


def test_bucket_drains_and_blocks(c):
    key(c)
    for _ in range(5):
        assert c.post("/api/keys/app/hit").status_code == 200
    r = c.post("/api/keys/app/hit")
    assert r.status_code == 429 and r.json["retry_after_seconds"] == 2.0


def test_refill_after_time(c, clk):
    key(c)
    for _ in range(5):
        c.post("/api/keys/app/hit")
    assert c.post("/api/keys/app/hit").status_code == 429
    clk.tick(2)
    assert c.post("/api/keys/app/hit").status_code == 200


def test_refill_caps_at_capacity(c, clk):
    key(c)
    c.post("/api/keys/app/hit")
    clk.tick(1000)
    stats = c.get("/api/keys/app").json
    c.post("/api/keys/app/hit")
    assert c.get("/api/keys/app").json["tokens"] == 4.0


def test_stats_and_delete(c):
    key(c)
    c.post("/api/keys/app/hit")
    for _ in range(4):
        c.post("/api/keys/app/hit")
    c.post("/api/keys/app/hit")
    s = c.get("/api/keys/app").json
    assert s["allowed"] == 5 and s["blocked"] == 1
    assert c.delete("/api/keys/app").status_code == 200
    assert c.get("/api/keys/app").status_code == 404
    assert c.delete("/api/keys/app").status_code == 404


def test_key_names_must_work_as_route_segments(c):
    for payload in [["demo"], {"name": None}, {"name": "a/b"}, {"name": ".."}]:
        assert c.post("/api/keys", json=payload).status_code == 400
    assert c.post("/api/keys", json={"name": "Demo-App"}).status_code == 201
    assert c.get("/api/keys/demo-app").status_code == 200
