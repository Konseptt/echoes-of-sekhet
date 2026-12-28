#!/usr/bin/env python3
"""Synthetic loopback smoke test for WebSocket, LSL, and marker CSV export."""

import asyncio
import csv
import json
import socket
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import websockets
from pylsl import StreamInlet, resolve_byprop


ROOT = Path(__file__).resolve().parent.parent


async def main() -> None:
    with tempfile.TemporaryDirectory(prefix="glyphmind-smoke-", ignore_cleanup_errors=True) as temporary:
        log = Path(temporary) / "markers.csv"
        output = Path(temporary) / "compact.csv"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        # Unique LSL name/source so this test never attaches to a live lab bridge.
        # (A second outlet with the same name often fails discovery while one is live.)
        token = uuid.uuid4().hex
        source_id = f"glyphmind-smoke-{token}"
        stream_name = f"GLYPHMIND_Markers_SMOKE_{token[:8]}"
        bridge = subprocess.Popen(
            [
                sys.executable,
                str(ROOT / "scripts" / "lsl_marker_bridge.py"),
                "--port",
                str(port),
                "--log",
                str(log),
                "--source-id",
                source_id,
                "--stream-name",
                stream_name,
            ],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            for _ in range(50):
                if bridge.poll() is not None:
                    raise RuntimeError(f"bridge exited: {bridge.stderr.read()}")
                try:
                    connection = await websockets.connect(f"ws://127.0.0.1:{port}")
                    break
                except OSError:
                    await asyncio.sleep(0.1)
            else:
                raise RuntimeError("bridge did not start")

            async with connection:
                matched = []
                for _ in range(40):
                    streams = resolve_byprop("name", stream_name, timeout=0.5)
                    matched = [s for s in streams if s.source_id() == source_id]
                    if matched:
                        break
                    await asyncio.sleep(0.1)
                if len(matched) != 1:
                    raise RuntimeError(
                        f"expected one smoke marker stream name={stream_name!r} "
                        f"source_id={source_id!r}, found {len(matched)}"
                    )
                inlet = StreamInlet(matched[0], max_buflen=10)
                inlet.open_stream(timeout=5)
                # Wire format is strict two-digit ASCII only (e.g. 1 → "01").
                expected = (("01", 1), ("10", 10), ("20", 20))
                for index, (wire, code) in enumerate(expected, start=1):
                    await connection.send(json.dumps({
                        "type": "marker", "eventIndex": index, "code": code,
                        "label": {1: "SESSION_START", 10: "STIM_ONSET", 20: "RESP_MATCH"}[code],
                        "block": 1, "trial": 2, "nback": 1,
                        "perfMs": 1000 + index,
                        "pid": "SYNTHETIC", "session": "1",
                    }))
                    sample, timestamp = await asyncio.to_thread(inlet.pull_sample, timeout=5)
                    assert sample == [wire] and len(wire) == 2 and timestamp, (sample, timestamp)
                inlet.close_stream()

            with log.open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            assert [row["event_index"] for row in rows] == ["1", "2", "3"]
            assert [row["code"] for row in rows] == ["1", "10", "20"]

            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "compact_eeg_events.py"),
                 "--markers", str(log), "-o", str(output)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            with output.open(newline="", encoding="utf-8") as stream:
                compact = list(csv.DictReader(stream))
            assert len(compact) == 1 and compact[0]["resp_code"] == "20", compact
            print("synthetic WebSocket -> LSL -> CSV -> compact event: PASS")
            print(result.stdout.strip())
        finally:
            bridge.terminate()
            try:
                bridge.wait(timeout=5)
            except subprocess.TimeoutExpired:
                bridge.kill()
                bridge.wait()


if __name__ == "__main__":
    asyncio.run(main())
