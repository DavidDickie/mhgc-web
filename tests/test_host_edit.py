"""The host's editor for ships, fleets, systems and techs (DECISIONS W-34; Dave 2026-12-03)."""
from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.main import create_app
from mhgc import geometry as G
from mhgc import model as M
from mhgc import scanmask


def H(tok):
    return {"X-Seat-Token": tok}


def _game(tmp_path, seed=21):
    """Seat 1 is the host's race (Daves); seat 2 is another human (Twos); 3.. are computers."""
    app = create_app(tmp_path)
    c = TestClient(app)
    r = c.post("/api/games", json={"password": "racepw", "humans": 2, "size": 8, "player": "Dave",
                                   "race": "Daves", "seed": seed, "host_password": "hostpw"})
    assert r.status_code == 200, r.text
    gid, t1 = r.json()["id"], r.json()["token"]
    t2 = c.post(f"/api/games/{gid}/join", json={"seat": 2, "player": "P2", "password": "twopw",
                                                 "race": "Twos"}).json()["token"]
    ht = c.post(f"/api/games/{gid}/host/login", json={"password": "hostpw"}).json()["token"]
    return app, c, gid, t1, t2, ht


def _audit(tmp_path, gid):
    p = tmp_path / "games" / gid / "host_audit.jsonl"
    return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []


def _chat(c, gid, tok):
    return [m["text"] for m in c.get(f"/api/games/{gid}/chat", headers=H(tok)).json()["messages"]
            if m.get("system")]


def _ship(g, seat, type_):
    return next(s for s in g.state.live_ships() if s.owner == seat and s.type == type_)


def _home(g, seat):
    return next(s for s in g.state.systems if s.owner == seat)


def test_host_only_and_not_after_the_game(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    sid = _home(g, 2).id
    body = {"system": sid, "iu": 500}
    assert c.post(f"/api/games/{gid}/host/edit/system", headers=H(t2), json=body).status_code == 403
    assert c.post(f"/api/games/{gid}/host/edit/system", json=body).status_code == 401
    assert c.get(f"/api/games/{gid}/host/edit/2", headers=H(t2)).status_code == 403
    for tok, by in ((ht, "host"), (t1, "seat 1")):              # host login, the host's race
        r = c.post(f"/api/games/{gid}/host/edit/system", headers=H(tok),
                   json={**body, "iu": 500 if by == "host" else 600})
        assert r.status_code == 200 and r.json()["changed"], r.text
    assert [a["by"] for a in _audit(tmp_path, gid) if a["action"] == "host_edit"] == \
        ["host", "seat 1"]
    g.state.winner = 3
    r = c.post(f"/api/games/{gid}/host/edit/system", headers=H(ht), json={**body, "iu": 1})
    assert r.status_code == 409 and "over" in r.json()["detail"]


def test_the_picker_lists_every_race_and_unowned(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    d = c.get(f"/api/games/{gid}/host/edit/3", headers=H(ht)).json()    # a computer empire
    assert d["name"] == g.state.empires[3].name and d["ships"] and d["systems"]
    assert [s["number"] for s in d["ships"]] == sorted(s["number"] for s in d["ships"])
    names = [s["name"].casefold() for s in d["systems"]]
    assert names == sorted(names)
    home = _home(g, 3)
    hs = next(s for s in d["systems"] if s["id"] == home.id)
    assert (hs["x"], hs["y"]) == (g.state.board // 2,) * 2           # relative to the race
    assert {t["id"] for t in d["all_techs"]}.isdisjoint({0, 51})
    assert "EUS" in {a["key"] for a in d["all_artifacts"]}
    d0 = c.get(f"/api/games/{gid}/host/edit/0", headers=H(ht)).json()
    assert d0["name"] == "Unowned and Rebels" and not d0["ships"] and d0["techs"] is None
    assert len(d0["systems"]) == sum(1 for s in g.state.systems if s.owner == 0)
    assert c.get(f"/api/games/{gid}/host/edit/99", headers=H(ht)).status_code == 404


def test_system_fields_and_validation(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    s = _home(g, 2)

    def ed(**kw):
        return c.post(f"/api/games/{gid}/host/edit/system", headers=H(ht),
                      json={"system": s.id, **kw})

    r = ed(pop=7.25, iu=321, au=45, infra=6, artifacts=["CB", "VRB", "BF"])
    assert r.status_code == 200, r.text
    assert (s.pop, s.iu, s.au, s.infra, s.artifacts) == (7.25, 321, 45, 6, {"CB", "VRB", "BF"})
    ch = r.json()["changes"]
    assert ch["iu"][1] == 321 and ch["artifacts"][1] == ["BF", "CB", "VRB"]
    for bad, msg in (({"iu": -1}, "negative"), ({"infra": 2.5}, "whole number"),
                     ({"pop": -3}, "negative"), ({"pop": 0.2}, "at least 0.5"),
                     ({"pop": 12}, "EUS"), ({"artifacts": ["XYZ"]}, "Unknown artifact")):
        r = ed(**bad)
        assert r.status_code == 400 and msg in r.json()["detail"], (bad, r.text)
    assert (s.pop, s.iu, s.infra) == (7.25, 321, 6)                 # nothing changed
    assert ed(pop=25, artifacts=["EUS"]).status_code == 200 and s.pop == 25
    r = ed(artifacts=[])
    assert r.status_code == 400 and "EUS" in r.json()["detail"]     # 25 pop needs EUS
    r = ed(pop=0)
    assert r.status_code == 200 and "unowned at the end of the turn" in r.json()["warnings"][0]
    r = ed(pop=0)                                                    # the same again: no-op
    assert r.status_code == 200 and not r.json()["changed"]
    # the owner's view shows the edit at once
    v = c.get(f"/api/games/{gid}/view", headers=H(t2)).json()
    vs = next(x for x in v["systems"] if x["id"] == s.id)
    assert (vs["iu"], vs["infra"], vs["artifacts"]) == (321, 6, ["EUS"])


def test_unowned_system_becomes_rebels(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    s = next(x for x in g.state.systems if x.owner == 0 and x.pop == 0)
    r = c.post(f"/api/games/{gid}/host/edit/system", headers=H(ht),
               json={"system": s.id, "pop": 3})
    assert r.status_code == 200 and "Rebels" in r.json()["warnings"][0]
    d0 = c.get(f"/api/games/{gid}/host/edit/0", headers=H(ht)).json()
    assert next(x for x in d0["systems"] if x["id"] == s.id)["kind"] == "rebels"


def test_ship_location_and_cargo(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    st = g.state
    t = _ship(g, 2, "T")
    e2 = st.empires[2]
    c0 = st.board // 2

    def ed(**kw):
        return c.post(f"/api/games/{gid}/host/edit/ship", headers=H(ht),
                      json={"race": 2, "ship": t.number, **kw})

    t.order, t.dx, t.dy = M.MOVE, t.x + 5, t.y
    r = ed(x=c0 + 3, y=c0 - 2)                     # relative to the Twos (home at the centre)
    assert r.status_code == 200, r.text
    assert (t.x, t.y) == G.to_abs(c0 + 3, c0 - 2, e2.home_x, e2.home_y, st.board)
    assert (t.order, (t.dx, t.dy), (t.ox, t.oy)) == (M.STAND, (t.x, t.y), (t.x, t.y))
    assert r.json()["changes"]["xy"] == [[c0, c0], [c0 + 3, c0 - 2]]
    rows = scanmask.decode(e2.scan_history, st.board)
    assert rows[t.y] >> t.x & 1                    # the new square is in the scan history
    v = c.get(f"/api/games/{gid}/view", headers=H(t2)).json()
    vt = next(x for x in v["ships"] if x["number"] == t.number)
    assert (vt["x"], vt["y"]) == (c0 + 3, c0 - 2)
    # cargo: a Transport has 3 points, 20 IU/AU a point
    assert ed(pop=1, iu=20, au=20).status_code == 200
    assert (t.cargo_pop, t.cargo_iu, t.cargo_au) == (1, 20, 20)
    r = ed(au=21)                                   # 41 goods = 3 points + 1 pop = 4 > 3
    assert r.status_code == 400 and "need 4" in r.json()["detail"]
    st.troops[777] = M.Troop(number=777, owner=2, type="M", ship=t.number)
    r = ed(pop=2)                                   # 2 pop + 1 troop + 2 goods points
    assert r.status_code == 400 and "1 combat troop" in r.json()["detail"]
    assert ed(pop=0, iu=0, au=0).status_code == 200
    assert len(st.troops_aboard(t.number)) == 1     # the troops are not touched
    for bad, msg in (({"x": -1, "y": 5}, "off the board"), ({"x": st.board, "y": 5}, "0 to"),
                     ({"x": 5}, "both x and y"), ({"pop": -1}, "negative"),
                     ({"iu": 1.5}, "whole number")):
        r = ed(**bad)
        assert r.status_code == 400 and msg in r.json()["detail"], (bad, r.text)
    scout = _ship(g, 2, "S")
    r = c.post(f"/api/games/{gid}/host/edit/ship", headers=H(ht),
               json={"race": 2, "ship": scout.number, "iu": 5})
    assert r.status_code == 400 and "carries no cargo" in r.json()["detail"]
    r = c.post(f"/api/games/{gid}/host/edit/ship", headers=H(ht),
               json={"race": 3, "ship": t.number, "iu": 5})      # not the Twos' ship
    assert r.status_code == 400 and "have no ship" in r.json()["detail"]


def test_moving_a_ship_off_its_fleet_leaves_it_and_fleet_moves(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    st = g.state
    a, b = _ship(g, 2, "T"), _ship(g, 2, "S")
    st.fleets[50] = M.Fleet(number=50, owner=2, name="Alpha", x=a.x, y=a.y)
    a.fleet = b.fleet = 50
    c0 = st.board // 2
    r = c.post(f"/api/games/{gid}/host/edit/fleet", headers=H(ht),
               json={"race": 2, "fleet": 50, "x": c0 + 4, "y": c0 + 4})
    assert r.status_code == 200, r.text
    f = st.fleets[50]
    assert (a.x, a.y) == (b.x, b.y) == (f.x, f.y) and f.order == M.STAND
    assert "fleet Alpha of the Twos" in _chat(c, gid, t2)[-1]
    # moving a member to the fleet's own square keeps it; moving it away leaves the fleet
    r = c.post(f"/api/games/{gid}/host/edit/ship", headers=H(ht),
               json={"race": 2, "ship": a.number, "x": c0 + 4, "y": c0 + 4, "iu": 10})
    assert r.status_code == 200 and a.fleet == 50
    r = c.post(f"/api/games/{gid}/host/edit/ship", headers=H(ht),
               json={"race": 2, "ship": a.number, "x": c0, "y": c0})
    assert r.status_code == 200 and a.fleet is None and b.fleet == 50
    assert r.json()["changes"]["fleet"] == ["Alpha", None]


def test_techs(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    e = app.state.games[gid].state.empires[3]
    e.future_tech = 2
    r = c.post(f"/api/games/{gid}/host/edit/techs", headers=H(ht),
               json={"race": 3, "techs": [1, 2, 18]})
    assert r.status_code == 200, r.text
    assert e.techs == {0, 1, 2, 18} and e.future_tech == 2
    assert any("missing its prerequisite" in w and "8 Improved Engines I" in w
               for w in r.json()["warnings"])
    assert r.json()["changes"]["added"] == [1, 2, 18]
    for bad in ([99], [51]):
        assert c.post(f"/api/games/{gid}/host/edit/techs", headers=H(ht),
                      json={"race": 3, "techs": bad}).status_code == 400
    assert c.post(f"/api/games/{gid}/host/edit/techs", headers=H(ht),
                  json={"race": 3, "techs": []}).json()["changes"]["removed"] == [1, 2, 18]
    assert e.techs == {0}


def test_audit_notice_and_silent_option(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    s = _home(g, 2)
    v0 = c.get(f"/api/games/{gid}").json()["state_edits"]
    c.post(f"/api/games/{gid}/host/edit/system", headers=H(ht), json={"system": s.id, "iu": 999})
    assert _chat(c, gid, t2)[-1] == f"The host edited system {s.name}."
    a = [x for x in _audit(tmp_path, gid) if x["action"] == "host_edit"][-1]
    assert a["kind"] == "system" and a["system"] == s.name and a["changes"]["iu"][1] == 999
    assert a["notice"] is True
    assert c.get(f"/api/games/{gid}").json()["state_edits"] == v0 + 1
    n = len(_chat(c, gid, t2))
    c.post(f"/api/games/{gid}/host/edit/system", headers=H(ht),
           json={"system": s.id, "iu": 5, "notice": False})
    assert len(_chat(c, gid, t2)) == n                       # silent: no notice, still audited
    assert [x for x in _audit(tmp_path, gid) if x["action"] == "host_edit"][-1]["notice"] is False
    t = _ship(g, 2, "T")
    c.post(f"/api/games/{gid}/host/edit/ship", headers=H(ht),
           json={"race": 2, "ship": t.number, "pop": 1})
    assert _chat(c, gid, t2)[-1] == f"The host edited ship {t.number} of the Twos."


def test_persists_across_a_reload_and_a_turn_runs(tmp_path):
    app, c, gid, t1, t2, ht = _game(tmp_path)
    g = app.state.games[gid]
    s = _home(g, 2)
    t = _ship(g, 2, "T")
    c0 = g.state.board // 2
    c.post(f"/api/games/{gid}/host/edit/system", headers=H(ht),
           json={"system": s.id, "pop": 9, "iu": 400, "infra": 8, "artifacts": ["CB"]})
    c.post(f"/api/games/{gid}/host/edit/ship", headers=H(ht),
           json={"race": 2, "ship": t.number, "x": c0 + 2, "y": c0 + 1, "pop": 1, "iu": 20})
    c.post(f"/api/games/{gid}/host/edit/techs", headers=H(ht), json={"race": 2, "techs": [1, 8]})
    num = t.number
    # a fresh app reads the game from disk
    app2 = create_app(tmp_path)
    c2 = TestClient(app2)
    v = c2.get(f"/api/games/{gid}/view", headers=H(t2)).json()
    g2 = app2.state.games[gid]
    s2 = g2.state.systems[s.id]
    assert (s2.pop, s2.iu, s2.infra, s2.artifacts) == (9, 400, 8, {"CB"})
    t2s = g2.state.ships[num]
    assert (t2s.cargo_pop, t2s.cargo_iu) == (1, 20) and g2.state.empires[2].techs == {0, 1, 8}
    vt = next(x for x in v["ships"] if x["number"] == num)
    assert (vt["x"], vt["y"]) == (c0 + 2, c0 + 1)
    # the production preview follows the edit
    p = c2.post(f"/api/games/{gid}/production/preview", headers=H(t2), json={})
    assert p.status_code == 200, p.text
    # the turn runs cleanly after the edits
    r = c2.post(f"/api/games/{gid}/force", headers=H(ht))
    assert r.status_code == 200, r.text
    assert g2.state.turn == 1 and g2.state.ships[num].cargo_pop == 1
    assert g2.state.empires[2].techs >= {0, 1, 8}
