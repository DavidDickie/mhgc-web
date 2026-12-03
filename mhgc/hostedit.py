"""The host's editor for ships, fleets, systems and a race's technologies (Dave 2026-12-03,
DECISIONS W-34).

Pure functions on a GameState: each validates, applies the edit in place and returns
`(changes, warnings)`, where `changes` is {field: [old, new]} for the audit line (empty = no
change) and `warnings` are notes for the host (nothing refused).  A bad request raises
`EditError` with a message for the host; nothing has been changed when it does.  The web layer
(app/main.py) does the host check, the save, the audit line and the chat notice.

Coordinates are relative to the race that owns the ship or fleet: exactly what that race sees,
and what the host sees with View as that race (geometry.to_rel / to_abs).  The board does not
wrap for an edit: 0..board-1 on each axis, anything else is refused.

What follows from an edit, here:
- A moved ship or fleet stops: order STAND, destination its new square, no target, and its
  start-of-turn position is the new square too (no movement trail is drawn for a host move).
  A ship moved away from its fleet's square leaves the fleet (an empty fleet is disbanded at
  the end of the turn as usual, G-18).  A fleet moves with every member; troops aboard go with
  their ships.
- The owner's scan history gets the scan box around the new square (an edited system that now
  has population gets its own box), so the map's grey "seen before" tint stays a superset of
  what the race has scanned.  This turn's scans are what each race saw when the turn ran and
  are not re-run: other races see the change at their next scan.
Everything else (the views, the production preview, Check orders) is computed from the state
on demand, so it follows by itself.
"""
from __future__ import annotations

import math
from typing import Optional

from . import geometry as G
from . import scanmask
from .data import constants as K
from .data.artifacts import ARTIFACTS, DISPLAY_ORDER
from .data.techs import BASIC_SPACEFLIGHT, FUTURE_TECH, TECHS, missing_prereqs
from .engine.scans import mark_area_scans
from .model import DEAD, HUMAN, NPR, STAND, Fleet, GameState, Ship, System

MIN_POP = 0.5          # below this a system loses its population at the end of the turn (B-43)


class EditError(ValueError):
    pass


# ---- helpers ------------------------------------------------------------------------------
def _race(st: GameState, eid: int, *, allow_zero: bool = False):
    e = st.empires.get(eid)
    if e is None or (eid == 0 and not allow_zero) or \
            (eid != 0 and e.kind not in (HUMAN, NPR, DEAD)):
        raise EditError("No such race")
    return e


def race_label(st: GameState, eid: int) -> str:
    return "Unowned and Rebels" if eid == 0 else st.empires[eid].name


def _count(v, what: str) -> Optional[int]:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
            or v != int(v):
        raise EditError(f"{what} must be a whole number")
    if v < 0:
        raise EditError(f"{what} can't be negative")
    return int(v)


def _xy(st: GameState, eid: int, x, y) -> tuple[int, int]:
    hi = st.board - 1
    for v, axis in ((x, "x"), (y, "y")):
        if v is None:
            raise EditError("Give both x and y")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                or v != int(v):
            raise EditError(f"{axis} must be a whole number")
        if not 0 <= v <= hi:
            raise EditError(f"The coordinates must be from 0 to {hi} ({axis} = {int(v)} is off "
                            f"the board)")
    e = st.empires[eid]
    return G.to_abs(int(x), int(y), e.home_x, e.home_y, st.board)


def _rel(st: GameState, eid: int, x: int, y: int) -> list[int]:
    e = st.empires[eid]
    return list(G.to_rel(x, y, e.home_x, e.home_y, st.board))


def _mark_scans(st: GameState, eid: int, ships=(), systems=()) -> None:
    e = st.empires.get(eid)
    if e is None or e.kind not in (HUMAN, NPR):
        return
    rows = scanmask.decode(e.scan_history, st.board)
    mark_area_scans(rows, list(ships), [s for s in systems if s.pop > 0], st.board)
    e.scan_history = scanmask.encode(rows, st.board)


def _stop(o, x: int, y: int) -> None:
    o.x, o.y, o.ox, o.oy, o.dx, o.dy = x, y, x, y, x, y
    o.order, o.target, o.dest_system = STAND, None, None


def max_pop(s: System, artifacts=None) -> Optional[float]:
    """A system's population cap: 10 without the EUS artifact (rules:432), none with it."""
    arts = s.artifacts if artifacts is None else artifacts
    return None if "EUS" in arts else K.POP_CAP


# ---- the picker ---------------------------------------------------------------------------
def catalogue(st: GameState, eid: int) -> dict:
    """What the host can edit for race `eid` (0 = Unowned and Rebels: systems only)."""
    e = _race(st, eid, allow_zero=True)
    systems = []
    for s in st.systems:
        if s.owner != eid:
            continue
        d = {"id": s.id, "name": s.name, "pop": round(s.pop, 3), "iu": s.iu, "au": s.au,
             "infra": s.infra, "artifacts": sorted(s.artifacts), "hab": K.HAB_NAMES[s.hab],
             "max_pop": max_pop(s)}
        if eid:
            d["x"], d["y"] = _rel(st, eid, s.x, s.y)
        else:
            d["kind"] = "rebels" if s.pop > 0 else "unowned"
        systems.append(d)
    systems.sort(key=lambda d: d["name"].casefold())
    ships, fleets = [], []
    techs = None
    if eid:
        fnames = {f.number: f.name for f in st.fleets.values() if f.alive and f.owner == eid}
        for sh in sorted(st.live_ships(), key=lambda s: s.number):
            if sh.owner != eid:
                continue
            x, y = _rel(st, eid, sh.x, sh.y)
            ships.append({"number": sh.number, "type": sh.type, "class": sh.stype.name,
                          "x": x, "y": y, "fleet": fnames.get(sh.fleet), "order": sh.order,
                          "cargo_capacity": sh.stype.cargo, "pop": sh.cargo_pop,
                          "iu": sh.cargo_iu, "au": sh.cargo_au, "ct": st.cargo_ct(sh)})
        for f in st.fleets.values():
            if f.alive and f.owner == eid:
                x, y = _rel(st, eid, f.x, f.y)
                fleets.append({"number": f.number, "name": f.name, "x": x, "y": y,
                               "ships": sorted(s.number for s in st.fleet_ships(f.number))})
        fleets.sort(key=lambda d: d["name"].casefold())
        techs = {"owned": sorted(t for t in e.techs if t not in (BASIC_SPACEFLIGHT, FUTURE_TECH)),
                 "future_tech": e.future_tech}
    return {"race": eid, "name": race_label(st, eid), "kind": e.kind, "board": st.board,
            "systems": systems, "ships": ships, "fleets": fleets, "techs": techs,
            "cargo_units_per_point": K.CARGO_UNITS_PER_POINT, "pop_cap": K.POP_CAP,
            "min_pop": MIN_POP}


def reference() -> dict:
    """The tech and artifact lists for the editor (static)."""
    return {"all_techs": [{"id": t.id, "name": t.name, "cost": t.cost, "prereqs": list(t.prereqs)}
                      for t in sorted(TECHS.values(), key=lambda t: t.id)
                      if t.id not in (BASIC_SPACEFLIGHT, FUTURE_TECH)],
            "all_artifacts": [{"key": k, "name": ARTIFACTS[k].name} for k in DISPLAY_ORDER]}


# ---- ships and fleets ---------------------------------------------------------------------
def _ship(st: GameState, eid: int, number: int) -> Ship:
    _race(st, eid)
    sh = st.ship(number)
    if sh is None or sh.owner != eid:
        raise EditError(f"The {st.empires[eid].name} have no ship {number}")
    return sh


def edit_ship(st: GameState, eid: int, number: int, *, x=None, y=None, pop=None, iu=None,
              au=None) -> tuple[dict, list[str]]:
    sh = _ship(st, eid, number)
    changes: dict = {}
    warnings: list[str] = []
    # validate everything before changing anything
    move = None
    if x is not None or y is not None:
        ax, ay = _xy(st, eid, x, y)
        if (ax, ay) != (sh.x, sh.y):
            move = (ax, ay)
    pop, iu, au = (_count(pop, "Population aboard"), _count(iu, "IU aboard"),
                   _count(au, "AU aboard"))
    new = (sh.cargo_pop if pop is None else pop, sh.cargo_iu if iu is None else iu,
           sh.cargo_au if au is None else au)
    if new != (sh.cargo_pop, sh.cargo_iu, sh.cargo_au):
        cap = sh.stype.cargo
        if not cap:
            raise EditError(f"Ship {sh.number} ({sh.stype.name}) carries no cargo")
        ct = st.cargo_ct(sh)
        goods = -(-(new[1] + new[2]) // K.CARGO_UNITS_PER_POINT)
        need = new[0] + ct + goods
        if need > cap:
            raise EditError(
                f"Ship {sh.number} ({sh.stype.name}) has {cap} cargo points: {new[0]} pop, "
                f"{ct} combat troop{'s' if ct != 1 else ''} and {new[1] + new[2]} IU/AU "
                f"({goods} point{'s' if goods != 1 else ''}, {K.CARGO_UNITS_PER_POINT} a "
                f"point) need {need}")
        for k, old, v in (("pop", sh.cargo_pop, new[0]), ("iu", sh.cargo_iu, new[1]),
                          ("au", sh.cargo_au, new[2])):
            if old != v:
                changes[k] = [old, v]
        sh.cargo_pop, sh.cargo_iu, sh.cargo_au = new
    if move is not None:
        changes["xy"] = [_rel(st, eid, sh.x, sh.y), _rel(st, eid, *move)]
        changes["order"] = [sh.order, STAND]
        _stop(sh, *move)
        f = st.fleets.get(sh.fleet) if sh.fleet is not None else None
        if f is not None and (f.x, f.y) != move:
            changes["fleet"] = [f.name, None]
            sh.fleet = None
            if not st.fleet_ships(f.number):
                warnings.append(f"Fleet {f.name} has no ships left; it is disbanded at the end "
                                f"of the turn.")
        _mark_scans(st, eid, ships=[sh])
    return changes, warnings


def edit_fleet(st: GameState, eid: int, number: int, *, x=None, y=None) -> tuple[dict, list[str]]:
    _race(st, eid)
    f = st.fleets.get(number)
    if f is None or not f.alive or f.owner != eid:
        raise EditError(f"The {st.empires[eid].name} have no fleet {number}")
    ax, ay = _xy(st, eid, x, y)
    if (ax, ay) == (f.x, f.y):
        return {}, []
    members = st.fleet_ships(f.number)
    changes = {"xy": [_rel(st, eid, f.x, f.y), _rel(st, eid, ax, ay)], "order": [f.order, STAND],
               "ships": [s.number for s in members]}
    _stop(f, ax, ay)
    for sh in members:
        _stop(sh, ax, ay)
    _mark_scans(st, eid, ships=members)
    return changes, []


# ---- systems ------------------------------------------------------------------------------
def edit_system(st: GameState, sid: int, *, pop=None, iu=None, au=None, infra=None,
                artifacts=None) -> tuple[dict, list[str]]:
    if isinstance(sid, bool) or not isinstance(sid, int) or not 0 <= sid < len(st.systems):
        raise EditError("No such system")
    s = st.systems[sid]
    warnings: list[str] = []
    arts = None
    if artifacts is not None:
        bad = sorted({str(a) for a in artifacts} - set(ARTIFACTS))
        if bad:
            raise EditError(f"Unknown artifact{'s' if len(bad) > 1 else ''}: {', '.join(bad)} "
                            f"(known: {', '.join(DISPLAY_ORDER)})")
        arts = {str(a) for a in artifacts}
    if pop is not None:
        if isinstance(pop, bool) or not isinstance(pop, (int, float)) or not math.isfinite(pop):
            raise EditError("Population must be a number")
        if pop < 0:
            raise EditError("Population can't be negative")
        pop = round(float(pop), 3)
        if 0 < pop < MIN_POP:
            raise EditError(f"Population must be 0 or at least {MIN_POP:g}: below that a system "
                            f"loses its population at the end of the turn")
        cap = max_pop(s, s.artifacts if arts is None else arts)
        if cap is not None and pop > cap:
            raise EditError(f"Without the EUS artifact a system holds at most {cap:g} pop "
                            f"(add EUS to go higher)")
    elif arts is not None and "EUS" not in arts and s.pop > K.POP_CAP:
        raise EditError(f"{s.name} has {round(s.pop, 3):g} pop: it needs the EUS artifact "
                        f"above {K.POP_CAP:g}. Lower the population to remove EUS")
    iu, au, infra = _count(iu, "The IU stockpile"), _count(au, "The AU stockpile"), \
        _count(infra, "Infrastructure")
    changes: dict = {}
    for k, v in (("pop", pop), ("iu", iu), ("au", au), ("infra", infra)):
        old = getattr(s, k)
        if v is not None and v != old:
            changes[k] = [round(old, 3) if k == "pop" else old, v]
            setattr(s, k, v)
    if arts is not None and arts != s.artifacts:
        changes["artifacts"] = [sorted(s.artifacts), sorted(arts)]
        s.artifacts = arts
    if "pop" in changes:
        if s.pop == 0 and s.owner and not any(t.owner == s.owner for t in st.troops_at(s.id)):
            warnings.append(f"With no population and none of the {st.empires[s.owner].name}' "
                            f"troops there, {s.name} becomes unowned at the end of the turn.")
        if s.owner == 0 and (changes["pop"][0] > 0) != (s.pop > 0):
            warnings.append(f"{s.name} now shows as {'Rebels' if s.pop > 0 else 'Unowned'}.")
    if changes and s.owner:
        _mark_scans(st, s.owner, systems=[s])
    return changes, warnings


# ---- a race's technologies ----------------------------------------------------------------
def edit_techs(st: GameState, eid: int, techs) -> tuple[dict, list[str]]:
    """Set the race's technologies to `techs` (Basic Spaceflight is always kept; the Future
    Technology count is not touched).  Prerequisites are not enforced: a missing one is a
    warning."""
    e = _race(st, eid)
    want: set[int] = set()
    for t in techs or ():
        if isinstance(t, bool) or not isinstance(t, int) or t not in TECHS:
            raise EditError(f"No such technology: {t}")
        if t == FUTURE_TECH:
            raise EditError("Future Technology isn't edited here (it is a count, not a tech)")
        want.add(t)
    want.add(BASIC_SPACEFLIGHT)
    if FUTURE_TECH in e.techs:
        want.add(FUTURE_TECH)
    if want == e.techs:
        return {}, []
    added, removed = sorted(want - e.techs), sorted(e.techs - want)
    changes = {"added": added, "removed": removed}
    e.techs = want
    warnings = []
    for t in sorted(want - {BASIC_SPACEFLIGHT, FUTURE_TECH}):
        miss = missing_prereqs(want, t)
        if miss:
            warnings.append(f"{t} {TECHS[t].name} is missing its prerequisite"
                            f"{'s' if len(miss) > 1 else ''} "
                            f"{', '.join(f'{m} {TECHS[m].name}' for m in miss)}.")
    return changes, warnings
