#!/usr/bin/env python3
"""
WebSocket → LSL marker outlet for Echoes of Sekhet (GLYPHMIND protocol).

The browser game cannot open LSL sockets directly. This bridge receives JSON
marker messages over WebSocket and pushes them into an LSL Marker stream that
LabRecorder / BrainVision can record alongside actiCHamp EEG.

Usage:
  pip install -r scripts/requirements-eeg.txt
  python3 scripts/lsl_marker_bridge.py
  python3 scripts/lsl_marker_bridge.py --port 8765 --log markers.csv
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from pylsl import StreamInfo, StreamOutlet
except ImportError:
    print("Install dependencies: pip install -r scripts/requirements-eeg.txt", file=sys.stderr)
    raise

try:
    import websockets
except ImportError:
    print("Install dependencies: pip install -r scripts/requirements-eeg.txt", file=sys.stderr)
    raise

from eeg_watch import EegWatch

STREAM_NAME = "GLYPHMIND_Markers"
STREAM_TYPE = "Markers"
SOURCE_ID = "glyphmind-echoes-of-sekhet-v1"


def csv_safe_identifier(value: object) -> str:
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@")) else text


def make_outlet(
    source_id: str = SOURCE_ID, stream_name: str = STREAM_NAME
) -> StreamOutlet:
    info = StreamInfo(
        name=stream_name,
        type=STREAM_TYPE,
        channel_count=1,
        nominal_srate=0,
        channel_format="string",
        source_id=source_id,
    )
    info.desc().append_child_value("manufacturer", "Echoes of Sekhet")
    info.desc().append_child_value("protocol", "GLYPHMIND")
    return StreamOutlet(info)


def format_marker(payload: dict) -> str:
    """Return a two-digit event code (00-99) for the LSL Markers sample."""
    code = payload.get("code")
    code_text = str(code).strip()
    if isinstance(code, bool) or not code_text.isascii() or not code_text.isdecimal():
        raise ValueError(f"Invalid numeric marker code: {code!r}")
    value = int(code_text)
    if value < 0 or value > 99:
        raise ValueError(f"Marker code out of two-digit range 00-99: {code!r}")
    return f"{value:02d}"


class MarkerLogger:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._file = None
        self._writer = None
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            new_file = not path.exists() or path.stat().st_size == 0
            if not new_file:
                raise FileExistsError(f"Refusing to append to an existing marker log: {path}")
            self._file = path.open("a", newline="", encoding="utf-8")
            self._writer = csv.writer(self._file)
            if new_file:
                self._writer.writerow(
                    [
                        "received_iso",
                        "event_index",
                        "code",
                        "label",
                        "perf_ms",
                        "wall_iso",
                        "pid",
                        "session",
                        "block",
                        "trial",
                        "nback",
                        "raw_json",
                    ]
                )

    def write(self, payload: dict, marker: str) -> None:
        if not self._writer:
            return
        self._writer.writerow(
            [
                datetime.now(timezone.utc).isoformat(),
                csv_safe_identifier(payload.get("eventIndex", "")),
                payload.get("code", ""),
                csv_safe_identifier(payload.get("label", "")),
                csv_safe_identifier(payload.get("perfMs", "")),
                csv_safe_identifier(payload.get("wallIso", "")),
                csv_safe_identifier(payload.get("pid", "")),
                csv_safe_identifier(payload.get("session", "")),
                csv_safe_identifier(payload.get("block", "")),
                csv_safe_identifier(payload.get("trial", "")),
                csv_safe_identifier(payload.get("nback", "")),
                json.dumps(payload, separators=(",", ":")),
            ]
        )
        self._file.flush()

    def close(self) -> None:
        if self._file:
            self._file.close()


async def send_status(websocket, watch: EegWatch) -> None:
    """Tell the game every second if EEG is really being collected."""
    while True:
        await websocket.send(json.dumps(watch.status()))
        await asyncio.sleep(1)


async def handle_client(websocket, outlet: StreamOutlet, logger: MarkerLogger, watch: EegWatch) -> None:
    peer = websocket.remote_address
    print(f"[bridge] client connected: {peer}")
    status = asyncio.create_task(send_status(websocket, watch))
    try:
        async for message in websocket:
            try:
                payload = json.loads(message)
            except json.JSONDecodeError:
                print(f"[bridge] invalid JSON from {peer}")
                continue

            if not isinstance(payload, dict) or payload.get("type") != "marker":
                continue

            try:
                marker = format_marker(payload)
            except ValueError:
                print(f"[bridge] invalid marker code from {peer}")
                continue
            outlet.push_sample([marker])
            logger.write(payload, marker)
            print(f"[bridge] marker {marker}")
    finally:
        status.cancel()
        print(f"[bridge] client disconnected: {peer}")


async def main_async(
    host: str,
    port: int,
    log_path: Path | None,
    source_id: str = SOURCE_ID,
    stream_name: str = STREAM_NAME,
    watch: EegWatch | None = None,
) -> None:
    watch = watch or EegWatch()
    watch.start()
    outlet = make_outlet(source_id=source_id, stream_name=stream_name)
    logger = MarkerLogger(log_path)
    print(f"[bridge] LSL outlet ready: {stream_name} ({STREAM_TYPE})", flush=True)
    print(f"[bridge] source_id={source_id}", flush=True)
    print(f"[bridge] WebSocket listening on ws://{host}:{port}", flush=True)
    if log_path:
        print(f"[bridge] CSV log: {log_path}", flush=True)

    async with websockets.serve(
        lambda ws: handle_client(ws, outlet, logger, watch),
        host,
        port,
        ping_interval=20,
        ping_timeout=20,
    ):
        await asyncio.Future()


def main() -> None:
    parser = argparse.ArgumentParser(description="Echoes of Sekhet WebSocket → LSL marker bridge")
    parser.add_argument("--host", default="127.0.0.1", help="WebSocket bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="WebSocket port (default: 8765)")
    parser.add_argument(
        "--log",
        default="",
        help="Optional CSV path for marker backup log (default: none)",
    )
    parser.add_argument("--eeg-name", default="", help="Exact EEG stream name to check (default: the only EEG stream)")
    parser.add_argument("--xdf", type=Path, help="File LabRecorder is writing; the game stays locked until it grows")
    parser.add_argument(
        "--source-id",
        default=SOURCE_ID,
        help="LSL source_id (override only for isolated smoke tests)",
    )
    parser.add_argument(
        "--stream-name",
        default=STREAM_NAME,
        help="LSL stream name (override only for isolated smoke tests)",
    )
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("--host must be a loopback address to protect participant data")
    log_path = Path(args.log) if args.log else None
    try:
        asyncio.run(
            main_async(
                args.host,
                args.port,
                log_path,
                source_id=args.source_id,
                stream_name=args.stream_name,
                watch=EegWatch(args.eeg_name, args.xdf),
            )
        )
    except KeyboardInterrupt:
        print("\n[bridge] stopped")


if __name__ == "__main__":
    main()
