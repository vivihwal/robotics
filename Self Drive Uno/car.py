"""Driver for the ELEGOO Smart Robot Car V4 running its factory firmware.

The computer talks to the camera board (ESP32) over Wi-Fi, and the camera board
passes JSON commands to the UNO over a 9600 baud serial line.
"""
from __future__ import annotations

import itertools
import json
import re
import socket
import threading
import time
import urllib.request

HOST = "192.168.4.1"
LEFT, RIGHT, FORWARD, BACKWARD = 1, 2, 3, 4  # firmware direction codes
MAX_SPEED = 180  # the firmware limits straight-line driving to this
LINK_TIMEOUT = 5.0  # the car sends a heartbeat every second

_FRAME = re.compile(r"\{([^{}]*)\}")


class CarError(Exception):
    pass


class Car:
    def __init__(self, host: str = HOST, port: int = 100):
        try:
            self._sock = socket.create_connection((host, port), timeout=LINK_TIMEOUT)
        except OSError as e:
            raise CarError(f"Cannot reach the car at {host}:{port} ({e})") from e
        self._ids = itertools.count(1)
        self._send_lock = threading.Lock()
        self._cond = threading.Condition()
        self._waiting: dict[str, str | None] = {}
        self._lost: str | None = None
        self._closing = False
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def __enter__(self) -> Car:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        try:
            self.stop()
        except CarError:
            pass  # drive commands expire by themselves
        self._closing = True
        self._sock.close()

    # --- movement -------------------------------------------------------

    def drive(self, direction: int, speed: int, ms: int = 500) -> None:
        """Move for `ms` milliseconds. Repeat the call to keep moving.

        The time limit runs on the car, so it stops even if Wi-Fi drops.
        """
        if direction not in (LEFT, RIGHT, FORWARD, BACKWARD):
            raise ValueError(f"bad direction {direction}")
        if not 1 <= ms <= 5000:  # 0 would mean "no limit" to the firmware
            raise ValueError("ms must be between 1 and 5000")
        speed = max(0, min(MAX_SPEED, int(speed)))
        self._send({"H": self._next_id(), "N": 2, "D1": direction, "D2": speed, "T": int(ms)})

    def stop(self) -> None:
        """Stop the motors and wait for the car to confirm."""
        self._ask({"N": 1, "D1": 0, "D2": 0, "D3": 0})

    # --- sensors --------------------------------------------------------

    def distance_cm(self) -> int | None:
        """Ultrasonic distance. 150 means "150 or more"; None means no echo."""
        return self._number({"N": 21, "D1": 2}) or None

    def line_sensors(self) -> tuple[int, int, int]:
        """Left, middle, right floor sensors (0-1023). Stops the car first."""
        self.stop()  # this command cancels the drive timer but not the motors
        return tuple(self._number({"N": 22, "D1": i}) for i in range(3))  # type: ignore

    def look(self, angle: int) -> None:
        """Turn the head: 10-170 degrees, 90 is ahead. Stops the car first."""
        self.stop()  # this command cancels the drive timer but not the motors
        angle = max(10, min(170, int(angle)))
        self._ask({"N": 5, "D1": 1, "D2": angle})
        time.sleep(0.6)  # the UNO ignores everything while the servo moves

    # --- protocol -------------------------------------------------------

    def _next_id(self) -> str:
        return str(next(self._ids))

    def _send(self, msg: dict) -> None:
        self._write(json.dumps(msg, separators=(",", ":")).encode())

    def _write(self, data: bytes) -> None:
        if self._lost:
            raise CarError(self._lost)
        try:
            with self._send_lock:
                self._sock.sendall(data)
        except OSError as e:
            raise CarError(f"Lost connection to the car ({e})") from e

    def _number(self, msg: dict) -> int:
        reply = self._ask(msg)
        try:
            return int(reply)
        except ValueError:
            raise CarError(f"Unexpected reply {reply!r} to {msg}") from None

    def _ask(self, msg: dict, timeout: float = 2.0) -> str:
        """Send a command and return the car's reply to that command."""
        msg_id = self._next_id()
        with self._cond:
            self._waiting[msg_id] = None
        try:
            self._send({"H": msg_id, **msg})
            with self._cond:
                self._cond.wait_for(
                    lambda: self._waiting[msg_id] is not None or self._lost, timeout
                )
                reply = self._waiting[msg_id]
        finally:
            with self._cond:
                del self._waiting[msg_id]
        if reply is None:
            raise CarError(self._lost or f"The car did not answer {msg}")
        return reply

    def _read_loop(self) -> None:
        buf = ""
        reason = "The car closed the connection"
        try:
            while True:
                data = self._sock.recv(1024)
                if not data:
                    break
                buf += data.decode("ascii", "replace")
                end = 0
                for match in _FRAME.finditer(buf):
                    end = match.end()
                    self._on_frame(match.group(1))
                buf = buf[end:][-256:]
        except (OSError, CarError) as e:
            reason = f"Lost connection to the car ({e})"
        if not self._closing:
            with self._cond:
                self._lost = reason
                self._cond.notify_all()

    def _on_frame(self, text: str) -> None:
        if text == "Heartbeat":
            self._write(b"{Heartbeat}")
            return
        msg_id, sep, value = text.partition("_")
        with self._cond:
            if sep and msg_id in self._waiting and self._waiting[msg_id] is None:
                self._waiting[msg_id] = value
                self._cond.notify_all()


def snapshot(host: str = HOST, port: int = 80) -> bytes:
    """One JPEG from the camera."""
    with urllib.request.urlopen(f"http://{host}:{port}/capture", timeout=5) as r:
        return r.read()


def frames(host: str = HOST, port: int = 81):
    """Yield JPEGs from the camera's live stream."""
    with urllib.request.urlopen(f"http://{host}:{port}/stream", timeout=5) as r:
        while True:
            line = r.readline()
            if not line:
                return
            if line.lower().startswith(b"content-length:"):
                size = int(line.split(b":")[1])
                while r.readline().strip():  # rest of this part's headers
                    pass
                jpeg = r.read(size)
                if len(jpeg) == size:
                    yield jpeg
