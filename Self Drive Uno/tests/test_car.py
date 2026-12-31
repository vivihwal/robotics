"""Tests against a simulated car that copies the factory firmware's behaviour."""
import http.server
import json
import re
import socket
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import car as c


class FakeCar:
    def __init__(self):
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.motors_on = False
        self.ran_on = False  # drive timer cancelled while the motors were on
        self.deadline = None
        self.distance = 42
        self.mute = False
        self.heartbeats = 0
        self.log = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        self.conn, _ = self.server.accept()
        self.conn.settimeout(0.01)
        self.conn.sendall(b"{Heartbeat}")
        buf = ""
        while True:
            if self.deadline and time.monotonic() > self.deadline:
                self.motors_on, self.deadline = False, None
            try:
                data = self.conn.recv(1024)
                if not data:
                    return
                buf += data.decode()
            except socket.timeout:
                continue
            except OSError:
                return
            for frame in re.findall(r"\{[^{}]*\}", buf):
                self.handle(frame)
            buf = buf[buf.rfind("}") + 1:]

    def handle(self, frame):
        if frame == "{Heartbeat}":
            self.heartbeats += 1
            return
        m = json.loads(frame)
        self.log.append(m)
        reply = "ok"
        if m["N"] == 1:
            self.motors_on, self.deadline = False, None
        elif m["N"] == 2:
            self.motors_on = True
            self.deadline = time.monotonic() + m["T"] / 1000
            return
        elif m["N"] in (5, 22):
            self.ran_on |= self.motors_on
            self.deadline = None
            reply = "ok" if m["N"] == 5 else str(100 + m["D1"])
        elif m["N"] == 21:
            reply = str(self.distance)
        if not self.mute:
            # Real replies can follow stray text and arrive in pieces.
            text = "error:deserializeJson\r\n{%s_%s}" % (m["H"], reply)
            self.conn.sendall(text[:-3].encode())
            time.sleep(0.01)
            self.conn.sendall(text[-3:].encode())


class CarTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeCar()
        self.car = c.Car("127.0.0.1", self.fake.port)
        self.addCleanup(self.fake.server.close)
        self.addCleanup(self.car.close)

    def wait(self, condition):
        end = time.monotonic() + 1
        while not condition() and time.monotonic() < end:
            time.sleep(0.005)
        self.assertTrue(condition())

    def test_sensors(self):
        self.assertEqual(self.car.distance_cm(), 42)
        self.fake.distance = 0
        self.assertIsNone(self.car.distance_cm())
        self.assertEqual(self.car.line_sensors(), (100, 101, 102))

    def test_drive_expires_and_stop_is_confirmed(self):
        self.car.drive(c.FORWARD, 999, ms=150)
        self.wait(lambda: self.fake.motors_on)
        self.assertEqual(self.fake.log[-1]["D2"], c.MAX_SPEED)
        self.wait(lambda: not self.fake.motors_on)
        self.car.drive(c.LEFT, 100, ms=5000)
        self.car.stop()
        self.assertFalse(self.fake.motors_on)

    def test_no_unlimited_drive(self):
        with self.assertRaises(ValueError):
            self.car.drive(c.FORWARD, 100, ms=0)

    def test_head_and_line_sensors_never_leave_motors_running(self):
        for action in (lambda: self.car.look(90), self.car.line_sensors):
            self.car.drive(c.FORWARD, 100)
            action()
            self.assertFalse(self.fake.ran_on)
            self.assertFalse(self.fake.motors_on)

    def test_head_does_not_move_if_stop_is_unconfirmed(self):
        self.car.drive(c.FORWARD, 100)
        self.fake.mute = True
        with self.assertRaises(c.CarError):
            self.car.look(90)
        self.assertNotIn(5, [m["N"] for m in self.fake.log])

    def test_heartbeat_and_lost_link(self):
        self.wait(lambda: self.fake.heartbeats == 1)
        self.fake.conn.shutdown(socket.SHUT_RDWR)
        self.wait(lambda: self.car._lost)
        with self.assertRaises(c.CarError):
            self.car.drive(c.FORWARD, 100)


class StreamTest(unittest.TestCase):
    def test_frames(self):
        images = [b"\xff\xd8one\r\n\r\n\xff\xd9", b"\xff\xd8two\xff\xd9"]

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                for image in images:
                    self.wfile.write(b"\r\n--b\r\nContent-Type: image/jpeg\r\n"
                                     b"Content-Length: %d\r\n\r\n" % len(image) + image)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.assertEqual(list(c.frames("127.0.0.1", server.server_port)), images)


if __name__ == "__main__":
    unittest.main()
