# Self Drive Uno

Program an ELEGOO Smart Robot Car V4 to drive itself to a destination on a map.
The computer does the thinking; the car carries out commands and reports its sensors.

## Roadmap

1. **Drive from the computer** (current step): keyboard control, live video, distance.
2. **Own firmware**: join home Wi-Fi, report the gyro heading, steer in curves.
3. **Measured movement**: "forward 50 cm" and "turn 90 degrees", calibrated.
4. **Know where it is**: printed AprilTag markers at known places, seen by the camera.
5. **Map and route**: a floor plan as a grid, with a shortest-path planner.
6. **Self-driving**: follow the route, correct the position, avoid obstacles.

The car has no wheel encoders, so it cannot measure how far it has rolled. That is
why step 4 relies on markers.

## Setup

    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt

## Use

Switch the car on and join its `ELEGOO-...` Wi-Fi network. Then:

    .venv/bin/python check.py          # camera, sensors, head
    .venv/bin/python check.py --move   # also the wheels; lift the car first
    .venv/bin/python drive.py          # W/A/S/D or arrows, +/- speed, Esc quits

Tests need no car: `.venv/bin/python -m unittest discover tests`

## Factory firmware notes

- Commands: JSON over TCP, `192.168.4.1:100`. Photo: `:80/capture`. Video: `:81/stream`.
- Drive with `N=2` (time-limited), so the car stops by itself if Wi-Fi drops.
- `N=5` (head) and `N=22` (line sensors) cancel that time limit **without stopping the
  motors**. `car.py` always stops the car before sending them.
- The link to the UNO is 9600 baud: about 20 commands per second at the very most.
