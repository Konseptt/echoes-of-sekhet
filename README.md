# GLYPHMIND

GLYPHMIND is a browser N-back task in a first-person Egyptian corridor. Each painting shows one hieroglyph in visit order. The first **N** paintings are watch-only. After that, the participant answers **MATCH** or **NO MATCH** by comparing the current glyph to the one from **N paintings back**.

Open **`index.html`** with **`lib/`** (Three.js, SheetJS) and **`fonts/`** in the same folder. No build step. No network at run time.

## What you get per session

- Two scored blocks (70 paintings each, exported).
- One 20-painting practice run before each scored block (on screen only, not in the export file).
- Session 1: cutscene, then slide tutorial, then practice and scored blocks.
- Sessions 2 and 3: skip cutscene and slides; go straight to practice.

Block order is fixed for the run: **1-back then 3-back**, or **3-back then 1-back**.

## Scored block layout

Constants: `TOTAL_TRIALS = 70`, `PRACTICE_TRIALS = 20`, `MATCH_COUNT = 30`.

| Part | Count | Paintings |
|------|------:|-----------|
| Watch-only | N | 1 through N |
| Scored | 70 - N | N+1 through 70 |
| True N-back matches (among all 70) | 30 | set at sequence generation |

The export holds **140 rows** for a full session (70 per block): `warmup` rows for the watch-only paintings, then `scored` rows for the rest.

Practice warm-up accuracy appears on transition screens. It is **not** written to the spreadsheet.

For analysis, use `trialType === "scored"` and `Resp` in {1, 2}. Block accuracy in the HUD is correct answers divided by answered scored trials (watch-only paintings are excluded).

```mermaid
flowchart TD
  B0([Scored block start]) --> O["Paintings 1 to N: watch only"]
  O --> S["Paintings N+1 to 70: MATCH or NO MATCH"]
  S --> E([Block break or session end])
```

## N-back rule

For scored painting index **i** (where **i ≥ N**):

- Current glyph: `seq[i]`
- Compare to: `seq[i - N]`
- Same glyph: **MATCH** (left click). Different: **NO MATCH** (right click).

`CRESP` stores the correct code (1 = match, 2 = no match). `ACC` is 1 when `Resp === CRESP`.

Desktop build: mouse only. Touch buttons are not implemented yet.

## Sequence generation

Each scored block calls `genSeqBlock(N, sequenceSeed)`:

- 70 glyphs in the corridor sequence.
- First N are random observe glyphs.
- Remaining positions are filled to hit 30 matches across the full 70-painting block.
- `sequenceSeed` is stored on the **Meta** sheet (`block1_sequenceSeed`, `block2_sequenceSeed`) so the sequence can be replayed offline.

Practice uses the same generator with 20 trials. Those trials are not exported.

## Timing fields

- **RT:** milliseconds from glyph reveal to the participant's click. Pause time during an unanswered painting is excluded.
- **RSI:** milliseconds from the prior event to this painting's reveal (walking time between paintings counts).
- Scored rows are created at reveal with empty `Resp`, then updated when the participant answers.
- The participant must answer every scored painting before the block ends. Only one click per painting is logged.

## Researcher setup (title screen)

1. Enter **Participant ID** (required).
2. Pick **Session** `1`, `2`, or `3` (stored as `"1"`, `"2"`, `"3"` in the export).
3. Pick **Stimulation:** anodal, cathodal, or sham. Nothing is preselected. The game asks if you forget.
4. Pick **Block order:** 1-BACK → 3-BACK or 3-BACK → 1-BACK.
5. Click **READY FOR PARTICIPANT**.

Returning to the title screen clears the participant ID field.

## Participant flow

```mermaid
flowchart TD
  setup[Researcher setup on title screen] --> ready[READY FOR PARTICIPANT]
  ready --> begin[Participant BEGIN]

  begin --> s1{Session 1?}
  s1 -->|yes| intro[Cutscene and tutorial slides]
  s1 -->|no| ret[Optional return gate]
  intro --> p1
  ret --> p1

  p1[Block 1 practice 20 paintings] --> b1[Block 1 scored 70 paintings]
  b1 --> br[Break: ROUND 1 COMPLETE]
  br --> p2[Block 2 practice: ROUND 2]
  p2 --> b2[Block 2 scored: FINAL ROUND]
  b2 --> done[Session complete]
  done --> dl[DOWNLOAD DATA]
  dl --> title[Title screen for next participant]
```

Gate labels worth noting:

- Block 1 break after scored block 1: **ROUND 1 COMPLETE**
- Block 2 practice warm-up: **ROUND 2**
- Block 2 scored intro: **FINAL ROUND**

Tutorial slides and practice are never exported.

## Pause menu (Esc)

| Action | What it does |
|--------|----------------|
| Resume | Continue; pause time is excluded from RT on the active painting |
| Controls | Re-open tutorial slides |
| Accessibility | Contrast, HUD labels, crosshair, mouse sensitivity, mute, longer glow |
| Restart block | Drop scored + warmup rows for the current block and replay it |
| Back to title | Warns if data were not downloaded |

There is no download button in the pause menu. Trial rows are copied to `sessionStorage` during play. If the tab reloads, use the recovery banner to download the partial data, then restart as a new session. Do not continue the same session because the browser timing clock resets after reload.

## Data export

Download is only on the **session complete** screen after both scored blocks finish.

```mermaid
flowchart TD
  play[Full session two blocks] --> practice[Practice 20 paintings per block]
  play --> scored[Scored 70 paintings per block]

  practice --> skip[Not in xlsx]
  scored --> file[140 Trials rows warmup + scored]
  file --> dl[DOWNLOAD DATA at session end]
```

**Trials sheet columns:** `PID`, `Session`, `Condition`, `block`, `nback`, `trialType`, `trial`, `isMatch`, `CRESP`, `Resp`, `ACC`, `runningAccuracy`, `RT`, `RSI`, `stimMarkerCode`, `revealPerfMs`, `responsePerfMs`, `StimulusName`, `StimulusChar`.

**Meta sheet:** timestamps, `blockOrder_key`, row counts, per-block seeds, QC counts.

Auto filename example: `BSVG_STANDARD_SESSION2_01.xlsx`

Rename in the lab if you need condition, block order, or date in the filename.

## Stimulus set

12 hieroglyphs (Noto Sans Egyptian Hieroglyphs in the app). Indices 0 through 11 map to the in-app `GLYPHS` table. Export uses `StimulusName` and `StimulusChar`.

## Controls

| Action | Desktop |
|--------|---------|
| Move | W A S D or arrows; Shift to sprint |
| Look | Mouse (pointer lock on the canvas) |
| MATCH | Left click |
| NO MATCH | Right click |
| Pause | Esc |

Space and Enter advance tutorial slides and dismiss instruction gates only.

## Validation

Requires [Node.js](https://nodejs.org/) for the scripts below. The game itself runs in the browser with no install step.

```bash
node scripts/verify-logic.mjs
node scripts/verify-session-data.mjs
node scripts/verify-index-sync.mjs
node scripts/audit-export.mjs path/to/export.xlsx --strict
```

`verify-index-sync.mjs` fails if the sequence generator baked into `index.html`
drifts from `scripts/glyphmind-core.mjs` (the two are hand-kept copies because ES
module imports can't load over `file://`).

A complete session should pass with **140 rows** and zero pending scored rows under `--strict`.

For synthetic EEG-marker checks, run `python scripts/verify-eeg-contract.py`, and
`python scripts/test_calibration.py` for the calibration maths, and
`python scripts/test_regressions.py` for bugs that were fixed before.
When no participant session is running, `python scripts/smoke-marker-bridge.py`
also checks the loopback WebSocket, two-digit LSL samples, marker CSV, and
compacted event output without an EEG amplifier.

Optional local server if `file://` is blocked:

```bash
python3 -m http.server 8080
```

## Run an EEG session (Windows, one command per participant)

Install once: [Python 3](https://www.python.org/downloads/), BrainVision LSL Connector for
actiCHamp (Brain Products), and [LabRecorder](https://github.com/labstreaminglayer/App-LabRecorder/releases)
unzipped in Downloads. Then download this repo and run, for every participant:

```powershell
.\run.bat
```

1. The first run installs the Python packages (needs internet, about a minute).
2. Type the participant ID (never a name) and session number.
3. In the Connector: Check Impedances, then **Link**.
4. Calibration window: fix bad electrodes, do the three short steps, close it.
5. LabRecorder starts recording by itself. The launcher checks that both the EEG and
   `GLYPHMIND_Markers` are in the file, then opens the live viewer and the game.
6. The game stays locked until it shows **EEG VERIFIED** (see below). Enter the same participant ID
   and session, then run the session. The launcher warns if they do not match.
7. Click **DOWNLOAD DATA** at the end. Recording stops and the EEG opens with the marker codes.

The recording goes to `Documents\CurrentStudy\sub-<ID>\ses-S00<n>\eeg\`. A repeat gets the next
run number, nothing is overwritten. `Ctrl+C` ends a session early and still saves the file.

No amplifier? `.\run.bat --simulate` runs everything with fake EEG and saves it as `sub-SIMULATED`.
The fake stream is called `actiCHamp_Simulated`, and a normal run ignores it.
Other options: `--participant ID --session N` (skip the questions), `--skip-calibration`,
`--eeg-name "stream name"` (when several EEG streams are visible), `--labrecorder PATH`.

### The EEG lock

The game only starts when all of these are true, checked every second:

- the marker bridge is connected
- EEG data is arriving and is not flat
- the LabRecorder file holds both streams and keeps growing

If one stops during a block, the game pauses with **EEG STOPPED** and cannot resume until it is
back. This proves data is being collected, not that the electrodes are good. Use the impedance
check and calibration window for that. A failed calibration does not lock the game.

How to tell that a recording is real EEG:
[EEG_LabRecorder_Run_Protocol.md](./EEG_LabRecorder_Run_Protocol.md#after-the-session). Marker codes:
[short list](./EEG_LabRecorder_Run_Protocol.md#marker-codes-short-list).

To play without EEG, switch **SEND LSL MARKERS** off. The button then says **BEGIN WITHOUT EEG**.

## Operator checklist

For the complete one-actiCHamp procedure, follow **[EEG_LabRecorder_Run_Protocol.md](./EEG_LabRecorder_Run_Protocol.md)**.

See **[GLYPHMIND_Game_Run_Protocol.md](./GLYPHMIND_Game_Run_Protocol.md)** for the behavioral run sheet.

## EEG with LabRecorder (simple path)

To record actiCHamp EEG and game markers in one `.xdf` file, follow:

**[EEG_LabRecorder_Run_Protocol.md](./EEG_LabRecorder_Run_Protocol.md)**

That document is the step-by-step for daily use.

Short version (two terminals, after the one-time venv install):

```bash
# Terminal 1: marker bridge
cd /path/to/echoes-of-sekhet
source .venv-eeg/bin/activate
python3 scripts/lsl_marker_bridge.py --log logs/markers_session01.csv --xdf "path/to/recording.xdf"

# Terminal 2: game
python3 -m http.server 4173 --bind 127.0.0.1
```

`--xdf` is the file LabRecorder will write. Without it the game stays locked.
Choose a new marker-log filename for each session; the bridge refuses to append
to an existing log.

Then:

1. Start BrainVision LSL Connector (EEG on LSL). **Required**; without it the `.xdf` is markers-only.
2. Open LabRecorder, refresh, select **both** EEG + `GLYPHMIND_Markers`, then record. If only markers appear, do not start the participant.
3. Optional: live view with `python3 scripts/live_eeg_viewer.py` (EEG + markers on screen).
4. Open `http://127.0.0.1:4173` in Chrome.
5. Confirm marker status is connected. Start the participant.
6. Download the Excel file at the end. Stop LabRecorder.
7. Verify EEG is in the file: `python plot_xdf.py your_recording.xdf` (must list an EEG stream, not markers alone). If the XDF contains multiple EEG streams, pass `--eeg-name "exact stream name"` to the plotter or converter. Duplicate candidate marker streams stop conversion so markers from separate runs are not selected arbitrarily.

Photodiode (optional): long flash = stim, double flash = response, on the bottom-right square.

After recording (event table only, not waveforms):

```bash
python3 scripts/compact_eeg_events.py \
  --xdf your_recording.xdf \
  --xlsx your_game_export.xlsx \
  -o compact_events.csv
```

Photodiode timing and pre-collection validation: **[EEG_LabRecorder_Run_Protocol.md](./EEG_LabRecorder_Run_Protocol.md#photodiode-and-timing)**.

## Technology

- Three.js (`lib/three.min.js`) for the corridor
- SheetJS (`lib/xlsx.full.min.js`) for export
- Bundled fonts in `fonts/` (see `fonts/FONT_NOTICE.txt`)
