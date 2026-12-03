// The host's editor (DECISIONS W-34), in Host controls: pick a race (every empire, plus Unowned
// and Rebels for systems), then one of its systems, fleets or ships, or its technologies, and
// edit it.  Edits apply to the current turn's state at once (POST /api/games/{gid}/host/edit/*).
// Coordinates are the chosen race's own (what View as that race shows).
"use strict";
import { S, api, el, clear, $, toast, byName, emit } from "./core.js";

let cat = null;            // the server's catalogue for the chosen race
let pick = "";             // the chosen item: "sys:<id>", "fleet:<n>", "ship:<n>", "techs"

export function initHostEdit() {
  $("editRace").addEventListener("change", () => { pick = ""; loadRace(Number($("editRace").value)); });
  $("editPick").addEventListener("change", () => { pick = $("editPick").value; renderForm(); });
  $("editForm").addEventListener("submit", ev => { ev.preventDefault(); save(); });
}

// called by openHostControls with the host/races list
export async function renderHostEdit(races, finished) {
  const box = $("editBox");
  box.hidden = !!finished;
  if (finished) return;
  const sel = $("editRace");
  const prev = sel.value;
  const opts = byName(races.filter(r => r.kind !== "dead"), r => r.race).map(r => el("option", { value: r.id }, `The ${r.race}${r.human ? "" : " (computer)"}`));
  opts.push(el("option", { value: 0 }, "Unowned and Rebels (systems)"));
  clear(sel, opts);
  if (prev !== "" && [...sel.options].some(o => o.value === prev)) sel.value = prev;
  await loadRace(Number(sel.value));
}

async function loadRace(eid) {
  $("editErr").textContent = ""; $("editWarn").textContent = "";
  try { cat = await api(`/api/games/${S.gid}/host/edit/${eid}`, { gid: S.gid }); }
  catch (e) { cat = null; $("editErr").textContent = e.message; clear($("editPick")); clear($("editForm")); return; }
  const groups = [];
  const og = (label, items) => { if (items.length) groups.push(el("optgroup", { label }, items)); };
  og("Systems", byName(cat.systems, s => s.name).map(s => el("option", { value: `sys:${s.id}` }, `${s.name}${cat.race ? ` (${s.x},${s.y})` : s.kind === "rebels" ? " (Rebels)" : ""} · pop ${s.pop}`)));
  og("Fleets", byName(cat.fleets, f => f.name).map(f => el("option", { value: `fleet:${f.number}` }, `Fleet ${f.name} (${f.x},${f.y}) · ${f.ships.length} ship${f.ships.length === 1 ? "" : "s"}`)));
  og("Ships", [...cat.ships].sort((a, b) => a.number - b.number).map(s => el("option", { value: `ship:${s.number}` }, `${s.number} ${s.class} (${s.x},${s.y})${s.fleet ? ` in ${s.fleet}` : ""}`)));
  if (cat.techs) groups.push(el("optgroup", { label: "Race" }, [el("option", { value: "techs" }, `Technologies of the ${cat.name}`)]));
  const ps = $("editPick");
  clear(ps, [el("option", { value: "" }, "Choose a system, fleet or ship…"), ...groups]);
  if (pick && [...ps.options].some(o => o.value === pick)) ps.value = pick; else pick = "";
  renderForm();
}

const num = (name, label, value, attrs = {}) => el("label", {}, `${label} `, el("input", { name, type: "number", min: 0, step: 1, value, required: true, ...attrs }));
const coords = (x, y) => [num("x", "x", x, { max: cat.board - 1 }), num("y", "y", y, { max: cat.board - 1 })];

function renderForm() {
  const f = $("editForm");
  $("editErr").textContent = "";
  if (!cat || !pick) { clear(f); return; }
  const [kind, id] = pick.split(":");
  const kids = [];
  if (kind === "sys") {
    const s = cat.systems.find(x => x.id === Number(id));
    if (!s) { clear(f); return; }
    kids.push(el("p", { class: "hint" }, `${s.name}: habitability ${s.hab}. ${s.max_pop ? `At most ${s.max_pop} pop without the EUS artifact; ` : "Has EUS, so no population limit; "}0, or ${cat.min_pop} and up.`));
    kids.push(el("div", { class: "fields2" }, num("pop", "Pop", s.pop, { step: "any" }), num("iu", "IU stockpile", s.iu), num("au", "AU stockpile", s.au), num("infra", "Infrastructure (IF)", s.infra)));
    kids.push(el("fieldset", {}, el("legend", {}, "Artifacts"), el("div", { class: "checks" },
      cat.all_artifacts.map(a => el("label", { title: a.name }, el("input", { type: "checkbox", name: "art", value: a.key, checked: s.artifacts.includes(a.key) }), a.key)))));
  } else if (kind === "fleet") {
    const fl = cat.fleets.find(x => x.number === Number(id));
    if (!fl) { clear(f); return; }
    kids.push(el("p", { class: "hint" }, `Fleet ${fl.name}: ships ${fl.ships.join(", ") || "none"}. Moving the fleet moves every ship in it; they stop there.`));
    kids.push(el("div", { class: "fields2" }, ...coords(fl.x, fl.y)));
  } else if (kind === "ship") {
    const s = cat.ships.find(x => x.number === Number(id));
    if (!s) { clear(f); return; }
    kids.push(el("p", { class: "hint" }, `Ship ${s.number}, ${s.class}${s.fleet ? `, in fleet ${s.fleet}` : ""}. A moved ship stops there${s.fleet ? " and leaves its fleet unless it is on the fleet's square" : ""}.`));
    kids.push(el("div", { class: "fields2" }, ...coords(s.x, s.y)));
    if (s.cargo_capacity) {
      kids.push(el("p", { class: "hint" }, `Cargo: ${s.cargo_capacity} points; 1 pop or 1 combat troop a point, ${cat.cargo_units_per_point} IU/AU a point.${s.ct ? ` ${s.ct} combat troop${s.ct === 1 ? "" : "s"} aboard (not edited here).` : ""}`));
      kids.push(el("div", { class: "fields2" }, num("pop", "Pop aboard", s.pop), num("iu", "IU aboard", s.iu), num("au", "AU aboard", s.au)));
    }
  } else if (kind === "techs") {
    const owned = new Set(cat.techs.owned);
    kids.push(el("p", { class: "hint" }, `Tick the technologies the ${cat.name} have. Prerequisites are shown but not enforced. Basic Spaceflight is always kept; Future Technology (×${cat.techs.future_tech}) isn't changed here.`));
    kids.push(el("div", { class: "checks techs" }, cat.all_techs.map(t => el("label", { title: `${t.cost} EU` }, el("input", { type: "checkbox", name: "tech", value: t.id, checked: owned.has(t.id) }), `${t.id} ${t.name}`, t.prereqs.length ? el("span", { class: "need" }, ` (needs ${t.prereqs.join(", ")})`) : ""))));
  }
  kids.push(el("div", { class: "row-end gap" },
    el("label", { class: "inline", title: "A game-wide chat line such as \"The host edited system X.\", without the details" }, el("input", { type: "checkbox", name: "notice", id: "editNotice", checked: true }), "Post a notice in the chat"),
    el("button", { type: "submit", class: "primary", id: "editSave" }, "Save edit")));
  clear(f, kids);
}

async function save() {
  const f = $("editForm"), [kind, id] = pick.split(":");
  const v = n => f.elements.namedItem(n) ? Number(f.elements.namedItem(n).value) : undefined;
  const notice = f.elements.namedItem("notice").checked;
  let path, body;
  if (kind === "sys") {
    path = "system";
    body = { system: Number(id), pop: v("pop"), iu: v("iu"), au: v("au"), infra: v("infra"), artifacts: [...f.querySelectorAll("input[name=art]:checked")].map(i => i.value) };
  } else if (kind === "fleet") { path = "fleet"; body = { race: cat.race, fleet: Number(id), x: v("x"), y: v("y") }; }
  else if (kind === "ship") { path = "ship"; body = { race: cat.race, ship: Number(id), x: v("x"), y: v("y"), pop: v("pop"), iu: v("iu"), au: v("au") }; }
  else { path = "techs"; body = { race: cat.race, techs: [...f.querySelectorAll("input[name=tech]:checked")].map(i => Number(i.value)) }; }
  body.notice = notice;
  $("editErr").textContent = ""; $("editWarn").textContent = "";
  let res;
  try { res = await api(`/api/games/${S.gid}/host/edit/${path}`, { gid: S.gid, body }); }
  catch (e) { $("editErr").textContent = e.message; return; }
  S.summary = res.game;
  toast(res.changed ? `Saved.${notice ? " Everyone sees a notice in the chat." : ""}` : "Nothing changed.", "good", 5000);
  await loadRace(cat.race);
  $("editWarn").textContent = (res.warnings || []).join(" ");
  if (res.changed) emit("stateEdited");
}
