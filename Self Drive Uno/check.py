"""Check each part of the car. The wheels only turn if you pass --move."""
import argparse
import time

import car as c

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--host", default=c.HOST)
parser.add_argument("--move", action="store_true", help="also test the wheels")
args = parser.parse_args()

failed = []


def check(name, test):
    try:
        print(f"  ok    {name}: {test()}")
    except (c.CarError, OSError) as e:
        failed.append(name)
        print(f"  FAIL  {name}: {e}")


def camera():
    jpeg = c.snapshot(args.host)
    with open("snapshot.jpg", "wb") as f:
        f.write(jpeg)
    return f"saved snapshot.jpg ({len(jpeg)} bytes)"


def head():
    for angle in (45, 135, 90):
        robot.look(angle)
    return "did it turn right, then left, then face ahead?"


def wheels():
    for name, direction in [("forward", c.FORWARD), ("backward", c.BACKWARD),
                            ("left", c.LEFT), ("right", c.RIGHT)]:
        print(f"        {name}")
        robot.drive(direction, 120, ms=600)
        time.sleep(1.2)
    robot.stop()
    return "did the directions match?"


check("camera", camera)
try:
    with c.Car(args.host) as robot:
        check("distance (cm)", robot.distance_cm)
        check("line sensors", robot.line_sensors)
        check("head", head)
        if args.move:
            input("Lift the car so its wheels are off the ground, then press Enter ")
            check("wheels", wheels)
except c.CarError as e:
    failed.append("connection")
    print(f"  FAIL  connection: {e}")

raise SystemExit(f"\nFailed: {', '.join(failed)}" if failed else 0)
