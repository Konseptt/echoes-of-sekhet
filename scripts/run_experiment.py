#!/usr/bin/env python3
"""Open every window a GLYPHMIND EEG session needs, in order.

1. BrainVision LSL Connector (operator checks impedances and starts the stream)
2. EEG calibration window (close it to continue)
3. Marker bridge, live EEG viewer, LabRecorder (recording starts by itself), game
4. DOWNLOAD DATA in the game ends the recording and opens the EEG with markers

Normally started by run.bat. The Connector stays operator-controlled because it
needs hardware selection. The Connector and LabRecorder stay open on exit.
"""
from __future__ import annotations

import argparse
import csv
import re
import socket
import subprocess
import sys
import time
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

try:
    from pylsl import resolve_streams
except ImportError:
    print(
        "pylsl is required. Install with: "
        "python -m pip install -r scripts/requirements-eeg.txt",
        file=sys.stderr,
    )
    raise SystemExit(2)


from eeg_watch import MARKER_STREAM, file_size, missing_streams

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
STUDY_ROOT = Path.home() / "Documents" / "CurrentStudy"  # LabRecorder default
RCS_PORT = 22345  # LabRecorder remote control
BRIDGE_PORT = 8765  # the game page expects this one
# Ctrl+C in this window must only reach this script, so it can stop the recording first.
OWN_GROUP = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
CONNECTOR_EXE = Path(
    r"C:\Vision\LSL-Apps\BrainVision LSL Connector for actiCHamp\bin\BrainVision-LSL-actiCHamp.exe"
)
CONNECTOR_CONFIG = ROOT / "montage" / "actichamp_ap32_500hz.json"


def find_labrecorder() -> Path | None:
    # The zip unzips into a folder inside a folder (why), so check both depths and take the newest.
    downloads = Path.home() / "Downloads"
    found = [*downloads.glob("LabRecorder*/LabRecorder.exe"), *downloads.glob("LabRecorder*/*/LabRecorder.exe")]
    return max(found, key=lambda p: p.stat().st_mtime, default=None)


def open_app(exe: Path | None, name: str, *args: str) -> None:
    """Open a vendor app unless it is already running; it outlives this script."""
    if sys.platform != "win32" or exe is None or not exe.is_file():
        print(f"[run] {name} not found; open it yourself.", file=sys.stderr)
        return
    running = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {exe.name}", "/FO", "CSV", "/NH"],
        capture_output=True, text=True,
    ).stdout
    if exe.name.lower() in running.lower():
        print(f"[run] {name} is already open.", flush=True)
        return
    print(f"[run] opening {name}...", flush=True)
    # Detached so my Ctrl+C here does not also nuke LabRecorder mid-recording.
    subprocess.Popen(
        [str(exe), *args], cwd=exe.parent,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )


def participant_id(text: str) -> str:
    # This ends up in a file path and a LabRecorder command, so no funny business.
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", text):
        raise argparse.ArgumentTypeError("use letters, numbers, - or _ only (no names)")
    return text


def ask(question: str, check):
    while True:
        try:
            return check(input(question).strip())
        except (argparse.ArgumentTypeError, ValueError) as exc:
            print(f"  {exc}")


def session_number(text: str) -> int:
    if text not in ("1", "2", "3"):
        raise argparse.ArgumentTypeError("session must be 1, 2 or 3")
    return int(text)


def next_recording(participant: str, session: int) -> Path:
    folder = STUDY_ROOT / f"sub-{participant}" / f"ses-S{session:03d}" / "eeg"
    run = 1
    while True:
        path = folder / f"sub-{participant}_ses-S{session:03d}_task-GLYPHMIND_run-{run:03d}_eeg.xdf"
        if not path.exists():
            return path
        run += 1


def labrecorder(*commands: str) -> None:
    """Send remote-control commands, waiting for each reply."""
    try:
        with socket.create_connection(("127.0.0.1", RCS_PORT), timeout=10) as sock:
            for command in commands:
                sock.sendall(f"{command}\n".encode())
                sock.recv(64)
                time.sleep(1)
    except OSError as exc:
        raise RuntimeError(f"cannot control LabRecorder ({exc}). Open it and tick Enable RCS") from exc


def start_recording(path: Path, eeg_name: str) -> None:
    deadline = time.monotonic() + 20
    while not port_in_use(RCS_PORT) and time.monotonic() < deadline:
        time.sleep(0.5)
    labrecorder("update")
    time.sleep(2)  # the stream list refreshes in the background
    labrecorder(
        "select all",
        f"filename {{root:{STUDY_ROOT}\\}} {{template:{path.relative_to(STUDY_ROOT)}}}",
        "start",
    )
    # Both stream names in the file and the file still growing means we are really recording.
    # P in "PhD" does not stand for "probably recorded".
    wanted, size = {eeg_name, MARKER_STREAM}, 0
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        wanted = missing_streams(path, wanted)
        if not wanted:
            if 0 < size < file_size(path):
                return
            size = size or file_size(path)
        time.sleep(0.5)
    problem = f"missing: {', '.join(sorted(wanted))}" if wanted else "the file is not growing"
    raise RuntimeError(f"recording check failed, {problem}. Do not start the participant")


def stop_recording() -> bool:
    try:
        labrecorder("stop")
    except RuntimeError as exc:
        print(f"[run] {exc}. Press Stop in LabRecorder.", file=sys.stderr)
        return False
    return True


def read_log(path: Path) -> tuple[str, str, bool]:
    """Participant ID and session the game sent, and whether SESSION_END (50) has arrived."""
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    first = next((r for r in rows if r.get("pid")), {})
    return first.get("pid", ""), first.get("session", ""), any(r["code"] == "50" for r in rows)


def port_in_use(port: int) -> bool:
    # Windows happily lets two http.servers share one port. Cost me a bug, so now I check first.
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def command_python() -> str:
    venv_python = ROOT / ".venv-eeg" / ("Scripts" if sys.platform == "win32" else "bin") / (
        "python.exe" if sys.platform == "win32" else "python"
    )
    return str(venv_python) if venv_python.exists() else sys.executable


def find_eeg(timeout: float, name_filter: str = "", simulated: bool = False):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        streams = [
            stream
            for stream in resolve_streams(wait_time=min(2.0, max(0.1, deadline - time.monotonic())))
            if (stream.type() or "").strip().lower() == "eeg"
        ]
        streams = [
            stream for stream in streams
            if simulated == (
                "simulat" in (stream.name() or "").lower()
                or "simulat" in (getattr(stream, "source_id", lambda: "")() or "").lower()
            )
        ]
        matches = [
            stream for stream in streams
            if not name_filter or name_filter.lower() in (stream.name() or "").lower()
        ]
        if len(matches) > 1:
            names = ", ".join(stream.name() or "<unnamed>" for stream in matches)
            hint = ("Use a unique --eeg-name or disconnect duplicate streams."
                    if name_filter else "Pass --eeg-name to select one.")
            raise ValueError(f"Multiple EEG streams match ({names}). {hint}")
        if matches:
            return matches[0]
    return None


def stop_process(process: subprocess.Popen[bytes] | None, name: str) -> None:
    if process is None or process.poll() is not None:
        return
    print(f"[run] stopping {name}...", flush=True)
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the complete GLYPHMIND local experiment setup")
    parser.add_argument("--participant", type=participant_id, help="Participant ID (asked if left out)")
    parser.add_argument("--session", type=session_number, help="Session 1, 2 or 3 (asked if left out)")
    parser.add_argument("--simulate", action="store_true", help="Practice run with fake EEG, no amplifier")
    parser.add_argument("--port", type=int, default=4173, help="Game server port")
    parser.add_argument("--eeg-name", default="", help="Optional substring filter for the EEG LSL stream")
    parser.add_argument("--eeg-timeout", type=float, default=600.0, help="Seconds to wait for an EEG stream")
    parser.add_argument("--labrecorder", type=Path, help="LabRecorder.exe path if it is not under Downloads")
    parser.add_argument("--skip-calibration", action="store_true", help="Go straight to the task windows")
    parser.add_argument("--montage", choices=("all", "active", "nback"), default="all")
    parser.add_argument("--window", type=float, default=6.0)
    args = parser.parse_args()

    python = command_python()
    bridge = server = viewer = simulator = None
    recording = save = False
    if args.simulate:
        participant, session = "SIMULATED", args.session or 1
    else:
        participant = args.participant or ask("Participant ID: ", participant_id)
        session = args.session or ask("Session (1, 2 or 3): ", session_number)
    xdf = next_recording(participant, session)
    marker_log = LOG_DIR / f"markers_{datetime.now(timezone.utc):%Y%m%dT%H%M%S_%fZ}.csv"
    LOG_DIR.mkdir(exist_ok=True)

    for port in (args.port, BRIDGE_PORT):
        if port_in_use(port):
            print(f"[run] port {port} is already in use. Close the earlier run first.", file=sys.stderr)
            return 1

    recorder_exe = args.labrecorder or find_labrecorder()
    if recorder_exe is None or not recorder_exe.is_file():
        print(
            "[run] LabRecorder is missing. Download the Windows zip from "
            "https://github.com/labstreaminglayer/App-LabRecorder/releases and unzip it in Downloads.",
            file=sys.stderr,
        )
        return 1
    if not args.simulate and not CONNECTOR_EXE.is_file():
        print(
            "[run] BrainVision LSL Connector for actiCHamp is missing. Get it from "
            "https://www.brainproducts.com/downloads/more-software/ (or try --simulate).",
            file=sys.stderr,
        )
        return 1

    try:
        if args.simulate:
            simulator = subprocess.Popen([python, str(ROOT / "scripts" / "simulate_eeg_stream.py")], cwd=ROOT, creationflags=OWN_GROUP)
        else:
            open_app(CONNECTOR_EXE, "BrainVision LSL Connector", "-c", str(CONNECTOR_CONFIG))
            print("[run] in the Connector: select the amplifier, Check Impedances, then Link.", flush=True)
        print("[run] waiting for the EEG LSL stream...", flush=True)
        try:
            eeg = find_eeg(args.eeg_timeout, args.eeg_name, args.simulate)
        except ValueError as exc:
            print(f"[run] {exc}", file=sys.stderr)
            return 1
        if eeg is None:
            print(
                "[run] no real EEG stream found (simulated streams are ignored). "
                "Start BrainVision LSL Connector and confirm actiCHamp is streaming, "
                "then run this command again.",
                file=sys.stderr,
            )
            return 1
        print(
            f"[run] EEG: {eeg.name()} | {eeg.channel_count()} channels | "
            f"{eeg.nominal_srate():.0f} Hz",
            flush=True,
        )

        if not args.skip_calibration:
            print("[run] calibration window opening. Close it to continue.", flush=True)
            calibration = subprocess.run(
                [python, str(ROOT / "scripts" / "calibrate_eeg.py"), "--eeg-name", eeg.name()],
                cwd=ROOT,
            )
            if calibration.returncode:
                raise RuntimeError("calibration window failed; see the error above")

        bridge = subprocess.Popen(
            [
                python,
                str(ROOT / "scripts" / "lsl_marker_bridge.py"),
                "--host",
                "127.0.0.1",
                "--port",
                str(BRIDGE_PORT),
                "--log",
                str(marker_log),
                "--eeg-name",
                eeg.name(),
                "--xdf",
                str(xdf),
            ],
            cwd=ROOT,
            creationflags=OWN_GROUP,
        )
        server = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(args.port), "--bind", "127.0.0.1"],
            cwd=ROOT,
            creationflags=OWN_GROUP,
        )
        time.sleep(1)
        if bridge.poll() is not None:
            raise RuntimeError("marker bridge exited during startup")
        if server.poll() is not None:
            raise RuntimeError("game server exited during startup")

        viewer = subprocess.Popen(
            [
                python,
                str(ROOT / "scripts" / "live_eeg_viewer.py"),
                "--eeg-name",
                eeg.name(),
                "--montage",
                args.montage,
                "--window",
                str(args.window),
                "--timeout",
                "10",
            ],
            cwd=ROOT,
            creationflags=OWN_GROUP,
        )
        # Has to be after the bridge or LabRecorder will not see the markers.
        open_app(recorder_exe, "LabRecorder")
        recording = True
        start_recording(xdf, eeg.name())
        print(f"[run] VERIFIED: EEG and markers are being recorded to {xdf}", flush=True)
        print("[run] the game stays locked if EEG or the recording stops.", flush=True)
        webbrowser.open(f"http://127.0.0.1:{args.port}/")
        print("[run] game: http://127.0.0.1:{0}/".format(args.port), flush=True)
        print(f"[run] in the game enter participant {participant}, session {session}.", flush=True)
        print("[run] click DOWNLOAD DATA at the end: recording stops and the EEG opens.", flush=True)
        print("[run] to end early, press Ctrl+C here.", flush=True)
        game_pid, finished = "", False
        while not finished:
            if viewer is not None and viewer.poll() is not None:
                print("[run] EEG viewer closed; game server and marker bridge remain running.", flush=True)
                viewer = None
            if bridge.poll() is not None:
                raise RuntimeError("marker bridge stopped unexpectedly")
            if server.poll() is not None:
                raise RuntimeError("game server stopped unexpectedly")
            time.sleep(1)
            known = game_pid
            game_pid, game_session, finished = read_log(marker_log)
            if game_pid and not known and (game_pid, game_session) != (participant, str(session)):
                print(
                    f"[run] WARNING: the game says {game_pid} session {game_session}, "
                    f"the EEG file says {participant} session {session}.\a",
                    flush=True,
                )
        time.sleep(2)  # grab a bit of EEG after the last marker, brains don't stop on cue
        save = True
    except KeyboardInterrupt:
        if not recording:
            return 0
        print("[run] ending early.", flush=True)
        save = True
    except RuntimeError as exc:
        print(f"[run] {exc}", file=sys.stderr)
        if recording:
            print("[run] check LabRecorder: it may still be recording. Press Stop there.", file=sys.stderr)
        return 1
    finally:
        # Recording has to stop before the streams die, otherwise LabRecorder sits there waiting for them.
        saved = save and stop_recording()
        stop_process(viewer, "live EEG viewer")
        stop_process(simulator, "EEG simulator")
        stop_process(server, "game server")
        stop_process(bridge, "marker bridge")

    if not saved:
        return 1
    print(f"[run] saved {xdf}", flush=True)
    print("[run] opening the recorded EEG with markers. Close it to finish.", flush=True)
    return subprocess.run([python, str(ROOT / "plot_xdf.py"), str(xdf), "--eeg-name", eeg.name()], cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
