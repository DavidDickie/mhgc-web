# MHGC web: version history

The version is shown at the foot of the ☰ menu (top right), by `/api/health`, and in every
export's `manifest.json` (`app_version`). It lives in `mhgc/__init__.py` (`__version__`,
`__version_date__`) and `pyproject.toml`; bump it with every zip rebuild and add a line here.

## 5.0.13 (2026-12-18)
- A-16: aggressive computer empires may run a second war fleet once their first has set out (Dave: "some warlike bots are ok"). Opportunists and builders keep one at a time. Aggressive bots take a few more systems; overall bot strength is unchanged.

## 5.0.12 (2026-12-18)
- Computer empires, after Dave's Test3 game at turn 57 (DECISIONS A-13..A-15). A-13: a war fleet stages at the best-equipped system near the front (starport, IUs) instead of the nearest one, takes transports only from nearby, builds up to 4 a turn (MassTransit once researched): launches +25%, aborted missions -28%, captures +20%. A-14: a bot that is losing a war offers peace even with the enemy's warships near, and after such a peace doesn't declare a proximity war on that race for 15 turns. A-15: a governor whose Management has fallen below 50 (it then costs output) is put on ice; new governors go to the worlds that produce most. Head to head over 80 games the new bots score +2.3 VP at 70 turns and +2.5 at 100, and win 45 games to 35.

## 5.0.11 (2026-12-16)
- W-35: a fleet's panel shows members that aren't on its square yet (a "Not with the fleet" row, and "catching up, at ..." in the ship list). AF adds a ship from anywhere and it flies to catch up. The fleet's Load and Unload now say which cargo ships are away and where, instead of "has no ships with cargo room here" (Dave: two Multirole_CS added to 3Muskatee1 from elsewhere). Rulebook "Add ships to fleet" explains it.

## 5.0.10 (2026-12-15)
- Classic report: "AU EATEN BY n POPULATION" shows the population that produced and ate that turn (before growth). For a system claimed that turn it showed the end-of-turn population (Jeff: 1 pop landed, "2.000" shown). Production itself was right. The turn results now carry each system's `pop` at feeding.

## 5.0.9 (2026-12-15)
- The Report's VP tile shows "4/–" for the host's unranked race (W-28), like the top bar; it showed the win target.

## 5.0.8 (2026-12-03)
- W-34: the host can edit ships, fleets, systems and a race's technologies (☰ → Host controls → Edit ships and systems): pick any race (or Unowned and Rebels), then a system (pop, IU/AU stockpiles, infrastructure, artifacts), a ship (square, pop/IU/AU aboard within its cargo points), a fleet (square) or the race's technologies. Applies to the current turn at once; audited with old and new values; a chat notice without details unless "Post a notice in the chat" is unticked. Coordinates are the race's own (as View as shows them). Open pages reload their view after an edit.

## 5.0.7 (2026-11-28)
- W-33: the host can change a running game's win target (☰ → Host controls → Win target, 50-250 VP, above the leader's VP; from the next turn). Audited and announced in the chat. `POST /api/games/{gid}/host/vp-target`. Older games (90 VP) can be raised to 100 this way.
- The Report, the classic report and the Final standings show the game's current target.
- Remove ships from fleet (LF) and Add ships (AF) list fleet members as the draft leaves them, so ships a drafted Merge fleets or Add ships puts into a fleet can be removed (the fleet list said "26 ships" but offered only its 3 start-of-turn ships).

## 5.0.6 (2026-11-28)
- B-49: `TTNPR ANY <price>` no longer crashes the turn when the price band includes the Farcaster Portal or Warp Tunnel techs (it blocked Submit and Force turn).

## 5.0.5 (2026-11-27)
- "Grand Poohba of the Universe" (Dave's spelling, as in the 2008 C code) in the rulebook and the victory message; it was "Poobah".

## 5.0.4 (2026-11-27)
- Renumbered as "big" version 5 (Dave 2026-11-27): MHGC web is the fifth major version of the game. Same code as 1.0.4; earlier builds 1.0.0-1.0.4 correspond to 5.0.0-5.0.4 (exports made with them still say 1.0.x).

## 1.0.4 (2026-11-24)
- G-30 two new game sizes on a 5x5 grid of bins (125x125): 25 empires, and 20 empires with five open bins a knight's move apart, so every empire has exactly two open bins beside it (one side-on, one corner-on).
- Up to 25 empires a game: nine more default race names with their own system names; order coordinates accepted up to 124 (each game still checks its own board).
- The New game dialog shows seven sizes with their bins and board ("5×5, 125×125"); the map's axis labels no longer crowd the seam on the 125 board.
- DEPLOY.md: the full size list, and forced turns play unsubmitted seats by AOMT (W-30).

## 1.0.3 (2026-11-22)
- G-28 the win target is back to 100 VP for new games (supersedes G-26); it is now stored per game, and games created before this version keep 90.
- G-29 transports (Transport, MassTransit) start in the Ground Combat role, when built without a role and at the start of a game; existing ships keep theirs.
- W-32 every dropdown of systems, fleets and races is alphabetical (case-insensitive, natural: Fleet2 before Fleet10); the Production tab stays by population, largest first.

## 1.0.2 (2026-11-21)
- G-27 amended: merging a fleet transfers its admiral to the merged fleet when that fleet has none; a leader on the way to the merged-away fleet goes on to the merged fleet.

## 1.0.1 (2026-11-21)
- G-27 new order `MGF <fleet> <into fleet>`: merge two of your fleets on the same square; "Merge into…" on a fleet's card.
- W-31 the Load and Unload dialogs count the cargo orders already in your draft, so a transport can unload and then load on the same turn (new loads go after the unloads).

## 1.0.0 (2026-11-20)
First numbered build. Everything up to and including:
- A-11 bots set up CTT trade routes with any race they are not at war with.
- A-12 bots declare war when another race's warships come within one move of their worlds.
- W-30 AOMT on by default; an unsubmitted draft runs before the stand-in bot.
- Balanced production preset confirmed at 20/40/40.
