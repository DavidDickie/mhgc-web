"""The host changes a running game's win target (DECISIONS W-33; Dave 2026-11-28)."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.main import create_app
from mhgc import model as M
from mhgc.engine import stats, turn as turn_mod


def H(tok):
    return {"X-Seat-Token": tok}


def _game(c, seed=21):
    """Seat 1 is the host's race (Daves); seat 2 is another human (Twos)."""
    r = c.post("/api/games", json={"password": "racepw", "humans": 2, "size": 8, "player": "Dave",
                                   "race": "Daves", "seed": seed, "host_password": "hostpw"})
    assert r.status_code == 200, r.text
    gid, t1 = r.json()["id"], r.json()["token"]
    t2 = c.post(f"/api/games/{gid}/join", json={"seat": 2, "player": "P2", "password": "twopw",
                                                 "race": "Twos"}).json()["token"]
    ht = c.post(f"/api/games/{gid}/host/login", json={"password": "hostpw"}).json()["token"]
    return gid, t1, t2, ht


def _audit(tmp_path, gid):
    p = tmp_path / "games" / gid / "host_audit.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _set(c, gid, tok, vp):
    return c.post(f"/api/games/{gid}/host/vp-target", headers=H(tok), json={"vp": vp})


def test_only_the_host_may_change_it(tmp_path):
    c = TestClient(create_app(tmp_path))
    gid, t1, t2, ht = _game(c)
    assert _set(c, gid, t2, 120).status_code == 403             # another player
    assert c.post(f"/api/games/{gid}/host/vp-target", json={"vp": 120}).status_code == 401
    assert c.get(f"/api/games/{gid}").json()["vp_to_win"] == 100
    r = _set(c, gid, ht, 120)                                    # the host login
    assert r.status_code == 200 and r.json()["vp_to_win"] == 120 and r.json()["changed"]
    r = _set(c, gid, t1, 130)                                    # the host's own race
    assert r.status_code == 200 and r.json()["game"]["vp_to_win"] == 130
    assert [a["by"] for a in _audit(tmp_path, gid) if a["action"] == "vp_target"] == \
        ["host", "seat 1"]


def test_bounds_and_the_game_over(tmp_path):
    app = create_app(tmp_path)
    c = TestClient(app)
    gid, t1, t2, ht = _game(c)
    for bad in (49, 251, 0, -5, 1000):
        r = _set(c, gid, ht, bad)
        assert r.status_code == 400 and "between 50 and 250" in r.json()["detail"], bad
    assert _set(c, gid, ht, 50).status_code == 200
    assert _set(c, gid, ht, 250).status_code == 200
    r = _set(c, gid, ht, 250)                                    # unchanged: no notice
    assert r.status_code == 200 and not r.json()["changed"]
    assert c.post(f"/api/games/{gid}/host/vp-target", headers=H(ht),
                  json={"vp": "lots"}).status_code in (400, 422)
    app.state.games[gid].state.winner = 2
    r = _set(c, gid, ht, 120)
    assert r.status_code == 409 and "over" in r.json()["detail"]


def test_refused_at_or_below_the_leader(tmp_path):
    app = create_app(tmp_path)
    c = TestClient(app)
    gid, t1, t2, ht = _game(c)
    g = app.state.games[gid]
    for e in g.state.empires.values():
        if e.kind in (M.HUMAN, M.NPR):
            e.vp = 10
    g.state.empires[3].vp = 60                                   # a computer empire leads
    for vp in (55, 60):
        r = _set(c, gid, ht, vp)
        assert r.status_code == 400, vp
        msg = r.json()["detail"]
        assert "above the leader's VP" in msg and f"have 60 VP" in msg and "at least 61" in msg
        assert g.state.empires[3].name in msg
    assert g.state.vp_to_win == 100
    assert _set(c, gid, ht, 61).status_code == 200
    # the host's handicapped race (W-28) can't win, so its VP don't block the change
    g.state.empires[1].vp = 200
    assert g.handicapped() == [1]
    assert _set(c, gid, ht, 150).status_code == 200


def test_audit_line_chat_notice_and_reload(tmp_path):
    c = TestClient(create_app(tmp_path))
    gid, t1, t2, ht = _game(c)
    p = tmp_path / "games" / gid / "turns" / "0" / "state.json"
    d = json.loads(p.read_text())
    d.pop("vp_to_win")                                           # an old game: loads as 90
    p.write_text(json.dumps(d))
    c = TestClient(create_app(tmp_path))
    assert c.get(f"/api/games/{gid}").json()["vp_to_win"] == 90
    assert _set(c, gid, ht, 100).status_code == 200
    a = [x for x in _audit(tmp_path, gid) if x["action"] == "vp_target"]
    assert len(a) == 1 and a[0]["old"] == 90 and a[0]["new"] == 100 and a[0]["by"] == "host"
    assert a[0]["turn"] == 0 and "leader_vp" in a[0]
    chat = c.get(f"/api/games/{gid}/chat", headers=H(t2)).json()["messages"]
    assert chat[-1]["system"] and chat[-1]["to"] is None
    assert chat[-1]["text"] == "The host changed the win target from 90 to 100 VP."
    assert json.loads(p.read_text())["vp_to_win"] == 100           # the turn's state rewritten
    assert c.get(f"/api/games/{gid}/view", headers=H(t2)).json()["game"]["vp_to_win"] == 100
    c2 = TestClient(create_app(tmp_path))                        # a restart keeps it
    assert c2.get(f"/api/games/{gid}").json()["vp_to_win"] == 100
    assert c2.get(f"/api/games/{gid}/view", headers=H(t1)).json()["game"]["vp_to_win"] == 100
    c2.post(f"/api/games/{gid}/force", headers=H(ht))            # and a turn carries it on
    assert c2.app.state.games[gid].state.vp_to_win == 100
    c3 = TestClient(create_app(tmp_path))
    assert c3.get(f"/api/games/{gid}").json()["turn"] == 1
    assert c3.get(f"/api/games/{gid}").json()["vp_to_win"] == 100


def test_the_next_victory_check_uses_the_new_target(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    c = TestClient(app)
    gid, t1, t2, ht = _game(c)
    g = app.state.games[gid]
    want = {"vp": 0}
    seen = []
    orig = stats.compute_stats

    def fixed_vp(ctx):                       # the Twos (seat 2, not the host) on a set VP
        orig(ctx)
        ctx.state.empires[2].vp = want["vp"]
        seen.append(ctx.state.vp_to_win)
    monkeypatch.setattr(turn_mod.stats, "compute_stats", fixed_vp)
    assert _set(c, gid, ht, 120).status_code == 200
    want["vp"] = 110                         # enough at 100, not at 120
    assert c.post(f"/api/games/{gid}/force", headers=H(ht)).status_code == 200
    assert seen[-1] == 120 and g.state.winner is None
    want["vp"] = 120
    r = c.post(f"/api/games/{gid}/force", headers=H(ht)).json()
    assert r["finished"] and g.state.winner == 2
    assert _set(c, gid, ht, 150).status_code == 409              # over now
