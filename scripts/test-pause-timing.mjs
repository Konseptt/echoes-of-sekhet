/**
 * Runs the real pause, timer, recovery and EEG-gate functions out of index.html,
 * because my first version tested a copy of the math while the real one was broken.
 *
 * Run: node scripts/test-pause-timing.mjs
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");

/** Source of one function. Naive brace count, fine for these. */
function grab(name) {
  const start = html.indexOf(`function ${name}(`);
  assert(start >= 0, `${name} not found in index.html`);
  let depth = 0;
  for (let i = html.indexOf(") {", start) + 2; i < html.length; i++) {
    if (html[i] === "{") depth++;
    else if (html[i] === "}" && --depth === 0) return html.slice(start, i + 1);
  }
  throw new Error(`unterminated ${name}`);
}
const load = (names, setup, result) =>
  new Function(`${setup}\n${names.map(grab).join("\n")}\nreturn ${result};`)();

// Hidden tab time must leave the reaction time exactly once, with or without a pause.
function creditedMs({ hideAt, returnAt, pauseAt = 0 }) {
  const t = load(["onVisibilityChange"], `
    let now = 0; const performance = { now: () => now }, document = { hidden: false };
    const panel = { revealTime: 500 };
    const game = { phase: "corridor", _pauseStart: 0, world: { panels: [panel] }, currentTrialIdx: 0, lastEventTime: 0 };`,
  "{ game, panel, document, onVisibilityChange, set: (v) => (now = v) }");
  const pause = () => Object.assign(t.game, { phase: "paused", _pauseStart: pauseAt });
  if (pauseAt && pauseAt < hideAt) pause();
  t.set(hideAt); t.document.hidden = true; t.onVisibilityChange();
  if (pauseAt >= hideAt) pause();
  t.set(returnAt); t.document.hidden = false; t.onVisibilityChange();
  return t.panel.revealTime - 500;
}
assert.equal(creditedMs({ hideAt: 2000, returnAt: 5000 }), 3000, "hidden time counted as reaction time");
assert.equal(creditedMs({ hideAt: 2000, returnAt: 5000, pauseAt: 1000 }), 0, "pause already covers this");
assert.equal(creditedMs({ hideAt: 2000, returnAt: 5000, pauseAt: 3000 }), 1000, "only the part before the pause");

// Restarting right after the last answer must not let the old timer end the new block.
const timers = load(["safeTimeout", "cancelSafeTimeout", "cancelAllSafeTimeouts", "pauseAllTimers", "resumeAllTimers"],
  "const _safeTimers = new Set();", "{ safeTimeout, cancelAllSafeTimeouts, pauseAllTimers, resumeAllTimers }");
let fired = 0;
timers.safeTimeout(() => fired++, 20);
timers.pauseAllTimers();
timers.cancelAllSafeTimeouts();
timers.resumeAllTimers();
timers.safeTimeout(() => (fired += 10), 20);
await new Promise((done) => setTimeout(done, 80));
assert.equal(fired, 10, "a cancelled timer came back from the dead");
assert.equal(html.split("cancelAllSafeTimeouts();").length - 1, 3, "practice restart, block restart and title must cancel timers");

// Recovering a sham session must not make the next participant sham.
const condition = load(["restoreMarkerLog", "downloadLostSessionData"], `
  const logger = { condition: "anodal", trials: [], exportXLSX() { this.exportedAs = this.condition; return true; } };
  const markerLog = [], BLOCK_ORDERS = { 13: [1, 3] };
  let selectedOrderKey = "13", sessionPerfOrigin = 0;
  const applyOrderKey = () => {}, clearSessionSnapshot = () => {}, showExportToast = () => {};
  const readSessionSnapshot = () => ({ condition: "sham", trials: [{}], markerLog: [] });`,
"(downloadLostSessionData(), [logger.exportedAs, logger.condition])");
assert.deepEqual(condition, ["sham", "anodal"], "stimulation leaked into the next session");

// The game only unlocks when the bridge is on, EEG arrives, the file grows, and that news is fresh.
const problem = (bridge, enabled = true) => load(["eegProblem"], `
  const SHOT_MODE = null, performance = { now: () => 10000 };
  const accessibility = { eegmarkers: ${enabled} }, eegBridge = ${JSON.stringify(bridge)};`, "eegProblem()");
const good = { connected: true, status: { eeg: true, recording: true, at: 9000 } };
assert.equal(problem(good), "");
assert.equal(problem({}, false), "", "EEG switched off on purpose");
assert.match(problem({ connected: false }), /bridge/);
assert.match(problem({ connected: true, status: null }), /waiting/);
assert.match(problem({ connected: true, status: { ...good.status, at: 5000 } }), /waiting/);
assert.match(problem({ connected: true, status: { ...good.status, eeg: false } }), /no EEG data/);
assert.match(problem({ connected: true, status: { ...good.status, recording: false } }), /not recording/);

console.log("pause timing, timers, recovery and EEG gate: passed.");
