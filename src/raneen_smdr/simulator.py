"""SMDR simulator / mock PBX for development and tests only.

Generates synthetic records (clearly test data), supports fragmentation,
multi-record packets, duplicates, and out-of-order delivery. Production
mode never generates records by itself.
"""
from __future__ import annotations

import socket
import time
from datetime import datetime, timedelta


def make_record(start: datetime, caller="0555000111", called="201",
                dialed="0555000111", direction="I", is_internal=0,
                call_id="1001", continuation=0, connected="00:01:30",
                ring="5", party1="T9001", party1_name="",
                party2="E201", party2_name="Agent", hold="0", park="0",
                record_time: datetime | None = None) -> bytes:
    fields = [""] * 37
    fields[0] = start.strftime("%Y/%m/%d %H:%M:%S")
    fields[1] = connected
    fields[2] = ring
    fields[3] = caller
    fields[4] = direction
    fields[5] = called
    fields[6] = dialed
    fields[8] = str(is_internal)
    fields[9] = str(call_id)
    fields[10] = str(continuation)
    fields[11] = party1
    fields[12] = party1_name
    fields[13] = party2
    fields[14] = party2_name
    fields[15] = hold
    fields[16] = park
    fields[34] = (record_time or start).strftime("%Y/%m/%d %H:%M:%S")
    return (",".join(fields) + "\r\n").encode("utf-8")


def sample_records(count: int = 10, base: datetime | None = None) -> list[bytes]:
    base = base or datetime(2026, 12, 25, 9, 0, 0)
    records = []
    for i in range(count):
        start = base + timedelta(minutes=i * 3)
        kind = i % 3
        if kind == 0:
            records.append(make_record(start, call_id=str(1000 + i)))
        elif kind == 1:
            records.append(make_record(
                start, caller="201", called="0555000222", dialed="0555000222",
                direction="O", call_id=str(1000 + i), party1="E201",
                party1_name="Agent", party2="T9001", party2_name=""))
        else:
            records.append(make_record(
                start, caller="201", called="202", dialed="202",
                direction="O", is_internal=1, call_id=str(1000 + i),
                party1="E201", party2="E202", party2_name="Colleague"))
    return records


def send_records(host: str, port: int, records: list[bytes],
                 fragment: int = 0, delay: float = 0.0):
    """Push records to a Receive-mode collector, optionally fragmented."""
    with socket.create_connection((host, port), timeout=10) as conn:
        for record in records:
            if fragment:
                for i in range(0, len(record), fragment):
                    conn.sendall(record[i:i + fragment])
                    time.sleep(0.001)
            else:
                conn.sendall(record)
            if delay:
                time.sleep(delay)


class MockPbxServer:
    """Connect-mode mock: listens and streams records to the collector."""

    def __init__(self, records: list[bytes], host="127.0.0.1", port=0):
        self.records, self.host, self.port = records, host, port
        self._server = None

    def start(self) -> int:
        import threading
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(1)
        self._server, self.port = srv, srv.getsockname()[1]

        def serve():
            try:
                conn, _ = srv.accept()
                with conn:
                    for record in self.records:
                        conn.sendall(record)
                    time.sleep(0.2)
            except OSError:
                pass
        threading.Thread(target=serve, daemon=True).start()
        return self.port

    def stop(self):
        if self._server:
            self._server.close()
