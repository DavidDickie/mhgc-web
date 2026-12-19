"""Computer empires after Dave's Test3 game at turn 57 (Dave 2026-12-18, DECISIONS A-13..A-15):
war fleets stage where they can build (A-13), a losing bot can make peace with enemy warships
near (A-14), and governors who cost output are retired (A-15)."""
from __future__ import annotations

from types import SimpleNamespace as NS

from mhgc.npr import diplo, econ, memory, war
from mhgc.npr.memory import race
from mhgc.npr.plan import Plan
from mhgc.npr.world import build
from mhgc.rng import Rng
from mhgc.view import view
from tests.conftest import add_leader, add_ship, contact, make_state, sysn
from tests.test_npr_ctt_proximity import NPR_ID, _codes, _near, _results


def _w(st, results=None):
    return build(view(st, results, NPR_ID), memory(st, NPR_ID))


def _at_war_with_ships_near(st, **r_fields):
    contact(st, 1, NPR_ID, "W")
    mem = memory(st, NPR_ID)
    r = race(mem, 1, st.turn)
    r.update(war_since=st.turn - 3, last_fight=st.turn, **r_fields)
    return r


# ================================================================= A-14 proximity peace
def test_a_losing_bot_offers_peace_with_enemy_warships_near():
    st = make_state()
    _at_war_with_ships_near(st, w_lost=1)                # lost a system in this war
    w = _w(st, results=_results(st, NPR_ID, _near(st, 3)))
    p = Plan(w)
    diplo.plan(w, p, Rng(1, 1, "t"))
    assert "EWA" in _codes(p) and 1 in w.making_peace
    assert race(w.mem, 1, st.turn)["beaten_t"] == st.turn


def test_a_bot_that_is_not_losing_still_refuses_peace_with_their_ships_near():
    st = make_state()
    _at_war_with_ships_near(st, peace_req=st.turn)       # asked, but we aren't losing
    w = _w(st, results=_results(st, NPR_ID, _near(st, 3)))
    p = Plan(w)
    diplo.plan(w, p, Rng(1, 1, "t"))
    assert "EWA" not in _codes(p)


def test_no_new_proximity_war_after_suing_for_peace():
    st = make_state()
    contact(st, 1, NPR_ID)                               # peace now
    mem = memory(st, NPR_ID)
    r = race(mem, 1, st.turn)
    r.update(peace_t=st.turn - 3, yield_until=st.turn - 3 + diplo.YIELD_TURNS)
    w = _w(st, results=_results(st, NPR_ID, _near(st, 3)))
    p = Plan(w)
    diplo.plan(w, p, Rng(1, 1, "t"))
    assert "DW" not in _codes(p)                         # their ships may stay a while
    r["yield_until"] = st.turn - 1
    w = _w(st, results=_results(st, NPR_ID, _near(st, 3)))
    p = Plan(w)
    diplo.plan(w, p, Rng(1, 1, "t"))
    assert "DW" in _codes(p)                             # then A-12 again


def test_a_peace_made_while_beaten_starts_the_yield():
    st = make_state()
    st.turn = 30
    contact(st, 1, NPR_ID)                               # the war is over this turn
    mem = memory(st, NPR_ID)
    r = race(mem, 1, st.turn)
    r.update(war_since=st.turn - 10, beaten_t=st.turn - 1)
    w = _w(st)
    diplo.learn(w)
    assert r["peace_t"] == st.turn and r["yield_until"] == st.turn + diplo.YIELD_TURNS
    st2 = make_state()                                   # a peace made while not beaten: none
    st2.turn = 30
    contact(st2, 1, NPR_ID)
    r2 = race(memory(st2, NPR_ID), 1, st2.turn)
    r2.update(war_since=st2.turn - 10)
    diplo.learn(_w(st2))
    assert "yield_until" not in r2


# ================================================================= A-15 governors
def _leaders(st):
    w = _w(st)
    p = Plan(w)
    econ.leaders(w, p, None)
    return [(o.code, o.leader, getattr(o, "system", None)) for o in p.orders]


def test_a_governor_who_costs_output_goes_on_ice():
    st = make_state()
    h3 = sysn(st, "H3")
    ld = add_leader(st, NPR_ID, system=h3.id, mgmt=36, social=40)
    assert ("PLOI", ld.name, None) in _leaders(st)
    ld.mgmt = 50                                         # factor 1.0: harmless, kept
    assert not _leaders(st)


def test_a_high_social_governor_is_kept_on_an_unhappy_world():
    st = make_state()
    h3 = sysn(st, "H3")
    h3.happy = 0.3
    ld = add_leader(st, NPR_ID, system=h3.id, mgmt=36, social=85)
    assert ("PLOI", ld.name, None) not in _leaders(st)
    h3.happy = 0.7
    assert ("PLOI", ld.name, None) in _leaders(st)


def test_new_governors_go_where_output_is_biggest_and_social_alone_is_not_enough():
    st = make_state()
    h3 = sysn(st, "H3")
    big = sysn(st, "E1")
    big.owner, big.pop, big.infra, big.starport, big.happy = NPR_ID, 6.0, 6, 3, 0.6
    weak = add_leader(st, NPR_ID, mgmt=40, social=95)
    weak.status, weak.system = "limbo", None
    assert not _leaders(st)                              # Social 95 but Management 40
    good = add_leader(st, NPR_ID, mgmt=80, social=40)
    good.status, good.system = "limbo", None
    assert _leaders(st) == [("ML", good.name, "E1")]     # E1 out-produces the 4-pop home
    assert h3.pop < big.pop


# ================================================================= A-13 war fleet stages
def _stage(name, x, y, starport, iu):
    return NS(name=name, id=hash(name) % 1000, x=x, y=y, starport=starport, iu=iu)


def test_the_stage_is_the_best_equipped_system_near_the_front():
    target = NS(x=50, y=50)
    near = _stage("Frontier", 45, 50, 1, 20)             # 5 squares, starport 1, few IUs
    hub = _stage("Hub", 42, 50, 5, 600)                  # 8 squares: 3 further, well equipped
    far = _stage("Capital", 30, 50, 9, 3000)             # 20 squares: too far
    assert war._best_stage([near, hub, far], target) is hub
    assert war._best_stage([near, far], target) is near
    twin = _stage("Twin", 55, 50, 1, 20)                 # equal: the nearer, then by id
    assert war._best_stage([near, twin], target) in (near, twin)


def test_only_transports_near_the_stage_join_a_war_fleet():
    st = make_state()
    h3 = sysn(st, "H3")
    close = add_ship(st, NPR_ID, "T", h3.x + 4, h3.y)    # one turn away
    distant = add_ship(st, NPR_ID, "T", h3.x + 20, h3.y + 20)   # five turns away
    w = _w(st)
    p = Plan(w)
    stage = next(s for s in w.systems if s.name == "H3")
    target = next(s for s in w.known.values() if s.name == "H1")
    m = {"id": 1, "target": target.id, "race": 1, "why": "conquest", "stage": stage.id,
         "state": "gather", "start": w.turn, "fleet": "", "ships": [], "transports": [],
         "troop": "S", "troops": 6, "need": 0.8, "space": 1.0}
    war._gather(w, p, m, target, stage)
    assert close.number in m["transports"] and distant.number not in m["transports"]


# ================================================================= A-16 warlike bots
def test_an_aggressive_bot_may_gather_a_second_fleet_once_the_first_has_set_out():
    def cap(persona, states, ramp=True):
        w = NS(mem={"persona": {"name": persona}}, persona={"name": persona})
        return war.mission_cap(w, [{"state": x} for x in states], ramp)
    assert cap("aggressive", ["move"]) == 2                 # the first has set out
    assert cap("aggressive", ["gather"]) == 1               # still gathering: one at a time
    assert cap("aggressive", ["move", "siege"]) == 2        # never more than two
    assert cap("aggressive", ["move"], ramp=False) == 1     # not before the ramp
    assert cap("opportunist", ["move"]) == 1
    assert cap("builder", ["move"]) == 1
