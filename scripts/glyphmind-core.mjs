/**
 * Shared GLYPHMIND sequence + stimulus constants (mirrors index.html).
 */
export const TOTAL_TRIALS = 70;
export const MATCH_COUNT = 30;
export const NON_MATCH_PAINTING_COUNT = TOTAL_TRIALS - MATCH_COUNT;

export const GLYPHS = [
  { ch: "\u{13080}", id: "D010", name: "Eye (D10)", u: "U+13080" },
  { ch: "\u{1308B}", id: "D021", name: "Mouth (D21)", u: "U+1308B" },
  { ch: "\u{1309D}", id: "D036", name: "Hand (D36)", u: "U+1309D" },
  { ch: "\u{13153}", id: "G017", name: "Owl (G17)", u: "U+13153" },
  { ch: "\u{13184}", id: "H006", name: "Feather (H6)", u: "U+13184" },
  { ch: "\u{13191}", id: "I009", name: "Horned viper (I9)", u: "U+13191" },
  { ch: "\u{13193}", id: "I010", name: "Cobra (I10)", u: "U+13193" },
  { ch: "\u{13216}", id: "N035", name: "Water (N35)", u: "U+13216" },
  { ch: "\u{131FC}", id: "N014", name: "Star (N14)", u: "U+131FC" },
  { ch: "\u{133CF}", id: "X001", name: "Loaf (X1)", u: "U+133CF" },
  { ch: "\u{131F3}", id: "N005", name: "Sun (N5)", u: "U+131F3" },
  { ch: "\u{132BD}", id: "R011", name: "Djed pillar (R11)", u: "U+132BD" },
];

export const N_GLYPHS = GLYPHS.length;

export const GLYPH_ID_TO_INDEX = Object.fromEntries(GLYPHS.map((g, i) => [g.id, i]));
export const GLYPH_INDEX_TO_ID = GLYPHS.map((g) => g.id);

export function hashSeed(seed) {
  const s = String(seed || "glyphmind");
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0 || 0x6d2b79f5;
}

export function rngFromSeed(seed) {
  let a = hashSeed(seed);
  return function () {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t ^= t + Math.imul(t ^ (t >>> 7), 61 | t);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function randInt(n, rng = Math.random) {
  return Math.floor(rng() * n);
}

export function randPick(arr, rng = Math.random) {
  return arr[randInt(arr.length, rng)];
}

export function shuffle(arr, rng = Math.random) {
  for (let i = arr.length - 1; i > 0; i--) {
    const j = randInt(i + 1, rng);
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

export function scoredCountForN(N, totalTrials = TOTAL_TRIALS) {
  return totalTrials - N;
}

/** Match count scales with block length (practice blocks are shorter). */
export function matchCountForBlock(N, totalTrials = TOTAL_TRIALS) {
  const scored = scoredCountForN(N, totalTrials);
  const fullScored = scoredCountForN(N, TOTAL_TRIALS);
  if (scored <= 0 || fullScored <= 0) return 0;
  return Math.max(1, Math.min(scored, Math.round((MATCH_COUNT * scored) / fullScored)));
}

export function scoredNonMatchCountForN(N, totalTrials = TOTAL_TRIALS) {
  return scoredCountForN(N, totalTrials) - matchCountForBlock(N, totalTrials);
}

export function isSessionTrialType(trialType) {
  return trialType !== "practice" && trialType !== "practice_warmup";
}

export function glyphLogFields(gi) {
  const g = GLYPHS[gi];
  return { StimulusName: g.name, StimulusChar: g.ch };
}

export function pickNonMatchGlyph(refGlyph, rng = Math.random) {
  const pool = [];
  for (let g = 0; g < N_GLYPHS; g++) if (g !== refGlyph) pool.push(g);
  return randPick(pool, rng);
}

/** Longest run of consecutive `true` in a boolean array. */
export function maxConsecutiveTrue(flags) {
  let max = 0;
  let run = 0;
  for (const f of flags) {
    if (f) {
      run++;
      if (run > max) max = run;
    } else run = 0;
  }
  return max;
}

/** Longest run of the same glyph index in a sequence. */
export function maxConsecutiveSameGlyph(seq) {
  if (!seq.length) return 0;
  let max = 1;
  let run = 1;
  for (let i = 1; i < seq.length; i++) {
    if (seq[i] === seq[i - 1]) {
      run++;
      if (run > max) max = run;
    } else run = 1;
  }
  return max;
}

/** Observe-phase glyphs: distinct when N > 1 (N is only 1 or 3 in this app). */
export function pickObserveGlyphs(N, rng = Math.random) {
  if (N <= 1) return [randInt(N_GLYPHS, rng)];
  const pool = shuffle(
    Array.from({ length: N_GLYPHS }, (_, i) => i),
    rng,
  );
  return pool.slice(0, N);
}

/**
 * Place exactly matchTarget match flags among scored trials, spreading matches
 * so we avoid long 1-back streaks (e.g. six identical glyphs in a row).
 */
export function buildIsMatchFlags(scoredN, rng = Math.random, matchTarget = MATCH_COUNT) {
  const limits = [4, 5, 6, scoredN];
  for (const maxConsecutive of limits) {
    for (let inner = 0; inner < 48; inner++) {
      const order = shuffle(
        Array.from({ length: scoredN }, (_, j) => j),
        rng,
      );
      const isMatch = new Array(scoredN).fill(false);
      let placed = 0;
      for (const j of order) {
        if (placed >= matchTarget) break;
        isMatch[j] = true;
        if (maxConsecutiveTrue(isMatch) > maxConsecutive) {
          isMatch[j] = false;
        } else {
          placed++;
        }
      }
      if (placed === matchTarget && maxConsecutiveTrue(isMatch) <= maxConsecutive) {
        return isMatch;
      }
    }
  }
  const isMatch = new Array(scoredN).fill(false);
  const matchable = shuffle(
    Array.from({ length: scoredN }, (_, j) => j),
    rng,
  );
  for (let i = 0; i < matchTarget; i++) isMatch[matchable[i]] = true;
  return isMatch;
}

export const MAX_CONSECUTIVE_SAME_GLYPH = 5;
export const SEQUENCE_SEED_VERSION = "v2";

/** New blocks use spread match placement; legacy `gm-...` seeds replay the old algorithm. */
export function sequenceSeedUsesSpreadAlgorithm(seed) {
  const parts = String(seed || "").split("-");
  return parts[0] === "gm" && parts[1] === SEQUENCE_SEED_VERSION;
}

export function countScoredMatches(sequence, N) {
  let matches = 0;
  for (let i = N; i < sequence.length; i++) {
    if (sequence[i] !== undefined && sequence[i - N] !== undefined && sequence[i] === sequence[i - N]) {
      matches++;
    }
  }
  return matches;
}

export function countNonMatchPaintings(sequence, N) {
  return sequence.length - countScoredMatches(sequence, N);
}

export function genSeqBlockLegacy(N, seed, totalTrials = TOTAL_TRIALS) {
  const matchTarget = matchCountForBlock(N, totalTrials);
  const rng = rngFromSeed(seed);
  for (let tryNum = 0; tryNum < 16; tryNum++) {
    const seq = new Array(totalTrials).fill(-1);
    const scoredN = scoredCountForN(N, totalTrials);
    for (let i = 0; i < N; i++) seq[i] = randInt(N_GLYPHS, rng);
    const isMatch = new Array(scoredN).fill(false);
    const matchable = Array.from({ length: scoredN }, (_, j) => j);
    shuffle(matchable, rng);
    for (let i = 0; i < matchTarget; i++) isMatch[matchable[i]] = true;
    for (let j = 0; j < scoredN; j++) {
      const i = N + j;
      const ref = seq[i - N];
      seq[i] = isMatch[j] ? ref : pickNonMatchGlyph(ref, rng);
    }
    for (let k = 0; k < 32; k++) {
      if (countScoredMatches(seq, N) === matchTarget) break;
      for (let j = 0; j < scoredN; j++) {
        const i = N + j;
        const ref = seq[i - N];
        seq[i] = isMatch[j] ? ref : pickNonMatchGlyph(ref, rng);
      }
    }
    const allAssigned = seq.every((v) => Number.isInteger(v) && v >= 0 && v < N_GLYPHS);
    if (countScoredMatches(seq, N) === matchTarget && allAssigned) {
      validateBlockSequence(N, seq, totalTrials);
      return seq;
    }
  }
  throw new Error(`Could not build a valid ${N}-back sequence (${totalTrials} trials)`);
}

export function genSeqBlockSpread(N, seed, totalTrials = TOTAL_TRIALS) {
  const matchTarget = matchCountForBlock(N, totalTrials);
  const rng = rngFromSeed(seed);
  const observeGlyphs = pickObserveGlyphs(N, rng);
  for (let tryNum = 0; tryNum < 64; tryNum++) {
    const seq = new Array(totalTrials).fill(-1);
    const scoredN = scoredCountForN(N, totalTrials);
    for (let i = 0; i < N; i++) seq[i] = observeGlyphs[i];
    const isMatch = buildIsMatchFlags(scoredN, rng, matchTarget);
    for (let j = 0; j < scoredN; j++) {
      const i = N + j;
      const ref = seq[i - N];
      seq[i] = isMatch[j] ? ref : pickNonMatchGlyph(ref, rng);
    }
    for (let k = 0; k < 32; k++) {
      if (countScoredMatches(seq, N) === matchTarget) break;
      for (let j = 0; j < scoredN; j++) {
        const i = N + j;
        const ref = seq[i - N];
        seq[i] = isMatch[j] ? ref : pickNonMatchGlyph(ref, rng);
      }
    }
    const allAssigned = seq.every((v) => Number.isInteger(v) && v >= 0 && v < N_GLYPHS);
    if (
      countScoredMatches(seq, N) === matchTarget &&
      allAssigned &&
      maxConsecutiveSameGlyph(seq) <= MAX_CONSECUTIVE_SAME_GLYPH
    ) {
      validateBlockSequence(N, seq, totalTrials);
      return seq;
    }
  }
  throw new Error(`Could not build a valid ${N}-back sequence (${totalTrials} trials)`);
}

export function genSeqBlock(N, seed, totalTrials = TOTAL_TRIALS) {
  if (sequenceSeedUsesSpreadAlgorithm(seed)) return genSeqBlockSpread(N, seed, totalTrials);
  return genSeqBlockLegacy(N, seed, totalTrials);
}

export function glyphIdForIndex(gi) {
  return GLYPH_INDEX_TO_ID[gi];
}

export function indexForGlyphId(id) {
  const idx = GLYPH_ID_TO_INDEX[id];
  if (idx === undefined) throw new Error(`Unknown Stimulus id: ${id}`);
  return idx;
}

export function validateBlockSequence(N, seq, totalTrials = TOTAL_TRIALS) {
  const matchTarget = matchCountForBlock(N, totalTrials);
  const nonMatchTarget = totalTrials - matchTarget;
  if (!Array.isArray(seq) || seq.length !== totalTrials) {
    throw new Error(`Block sequence must have ${totalTrials} paintings (got ${seq ? seq.length : 0})`);
  }
  if (countScoredMatches(seq, N) !== matchTarget) {
    throw new Error(`Block sequence must have ${matchTarget} scored N-back matches (got ${countScoredMatches(seq, N)})`);
  }
  if (N + scoredNonMatchCountForN(N, totalTrials) !== nonMatchTarget) {
    throw new Error(
      `Block must account for ${nonMatchTarget} non-match paintings (${N} observe + ${scoredNonMatchCountForN(N, totalTrials)} scored non-match)`,
    );
  }
}

export function expectedCresp(stimulusId, targetId) {
  return stimulusId === targetId ? 1 : 2;
}

/**
 * Cumulative scored accuracy (%) through each answered trial in a block, written
 * onto each row's `runningAccuracy`. Mirrors index.html's refreshRunningAccuracy
 * (index.html cannot import this module over file://). One source of truth for the
 * Node side; the browser copy is kept identical by hand.
 */
export function refreshRunningAccuracy(trials, block) {
  const scored = trials
    .filter((t) => t.block === block && t.trialType === "scored")
    .sort((a, b) => a.trial - b.trial);
  let correct = 0;
  let answered = 0;
  for (const t of scored) {
    if (t.Resp !== 1 && t.Resp !== 2) {
      t.runningAccuracy = "";
      continue;
    }
    answered++;
    if (t.ACC === 1) correct++;
    t.runningAccuracy = Math.round((correct / answered) * 1000) / 10;
  }
  trials
    .filter((t) => t.block === block && t.trialType !== "scored")
    .forEach((t) => {
      t.runningAccuracy = "";
    });
}
