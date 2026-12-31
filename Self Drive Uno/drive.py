"""Drive the car from the keyboard while watching its camera."""
import argparse
import io
import threading
import time

import pygame

import car as c

KEYS = {
    pygame.K_w: c.FORWARD, pygame.K_UP: c.FORWARD,
    pygame.K_s: c.BACKWARD, pygame.K_DOWN: c.BACKWARD,
    pygame.K_a: c.LEFT, pygame.K_LEFT: c.LEFT,
    pygame.K_d: c.RIGHT, pygame.K_RIGHT: c.RIGHT,
}
SIZE = (800, 600)
RESEND = 0.2  # seconds between drive commands; each one lasts 0.5 s
TOO_CLOSE_CM = 20

state = {"jpeg": None, "distance": None, "video": "connecting", "error": None}


def video_loop(host):
    while True:
        try:
            for jpeg in c.frames(host):
                state["jpeg"], state["video"] = jpeg, "live"
        except (OSError, ValueError):
            pass
        state["video"] = "reconnecting"
        time.sleep(1)


def distance_loop(robot):
    failures = 0
    while True:
        try:
            state["distance"] = robot.distance_cm()
            failures = 0
        except c.CarError as e:
            state["distance"] = None
            failures += 1
            if failures == 3:  # a single lost reply is normal
                state["error"] = str(e)
                return
        time.sleep(0.3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=c.HOST)
    args = parser.parse_args()

    with c.Car(args.host) as robot:
        threading.Thread(target=video_loop, args=(args.host,), daemon=True).start()
        threading.Thread(target=distance_loop, args=(robot,), daemon=True).start()
        run(robot)


def run(robot):
    pygame.init()
    screen = pygame.display.set_mode(SIZE)
    pygame.display.set_caption("W/A/S/D or arrows: drive   +/-: speed   Esc: quit")
    font = pygame.font.Font(None, 32)
    clock = pygame.time.Clock()
    speed, moving, last_sent = 100, None, 0.0
    shown, picture = None, None

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return
                if event.key in (pygame.K_EQUALS, pygame.K_PLUS):
                    speed = min(c.MAX_SPEED, speed + 10)
                if event.key == pygame.K_MINUS:
                    speed = max(50, speed - 10)
        if state["error"]:
            raise c.CarError(state["error"])

        pressed = pygame.key.get_pressed()
        wanted = next((d for key, d in KEYS.items() if pressed[key]), None)
        distance = state["distance"]
        blocked = wanted == c.FORWARD and distance is not None and distance < TOO_CLOSE_CM
        if blocked:
            wanted = None

        now = time.monotonic()
        if wanted is None:
            if moving is not None:
                robot.stop()
        elif wanted != moving or now - last_sent > RESEND:
            robot.drive(wanted, speed)
            last_sent = now
        moving = wanted

        if state["jpeg"] is not shown:
            shown = state["jpeg"]
            try:
                picture = pygame.transform.scale(
                    pygame.image.load(io.BytesIO(shown), "frame.jpg"), SIZE)
            except pygame.error:
                pass  # damaged frame: keep the previous one
        screen.fill((0, 0, 0))
        if picture:
            screen.blit(picture, (0, 0))
        status = f"speed {speed}   distance {distance or '--'} cm   video {state['video']}"
        if blocked:
            status += "   BLOCKED"
        screen.blit(font.render(status, True, (255, 255, 255), (0, 0, 0)), (10, 10))
        pygame.display.flip()
        clock.tick(30)


if __name__ == "__main__":
    try:
        main()
    except c.CarError as e:
        raise SystemExit(f"Stopped: {e}")
