"""Chill-out mode: he settles onto a surface (with gravity) and hangs out; after a while he
finds a spot with room for his bed, a bed poofs into existence, and he naps in it.

The bed spot must be fully supported by the surface and must not overlap any desktop icon
(or anything else on screen that sits above that surface), so the bed never clips into files.
He wakes up when you hover over him, pick him up, or Richard starts talking.
"""
import random
import time

from . import world
from .sprites import Pose

P = Pose
BED_HALF = 16          # art pixels either side of his centre (bed spans 32 px)
BED_HEIGHT = 18        # art pixels above the surface (headboard top)


def find_bed_spot(k: float, px: int, near: tuple[float, float], see_inside: bool):
    """Closest spot (x, y) on a surface with room for the whole bed, or None."""
    from .parkour import World
    w = World.scan(k, see_inside)
    icons = world.uncovered(world.desktop_icons(), world.windows())
    half, height, pad = BED_HALF * px, BED_HEIGHT * px, 6
    best, best_d = None, 1e18
    for p in w.plats:
        if p.kind not in ("floor", "window", "line") or p.x2 - p.x1 < 2 * half + 10:
            continue
        x = p.x1 + half + 5
        while x <= p.x2 - half - 5:
            l, t, r, b = x - half - pad, p.y - height - pad, x + half + pad, p.y - 1
            clear = not any(i.l < r and l < i.r and i.t < b and t < i.b for i in icons)
            if clear:
                d = abs(x - near[0]) + abs(p.y - near[1]) * 1.5
                if d < best_d:
                    best, best_d = (x, p.y), d
            x += 20 * k
    return best


class Chill:
    def __init__(self, pet):
        self.pet = pet
        self.state = "settle"            # settle | hangout | finding | to_bed | bed_in | asleep | waking
        self.t = time.monotonic()
        self.sleep_at = self.t + pet.chill_sleep_after * random.uniform(0.8, 1.2)

    def interrupt(self):
        """Picked up / disturbed: the bed (if any) poofs away and he starts over."""
        self.state, self.t = "settle", time.monotonic()
        self.sleep_at = self.t + self.pet.chill_sleep_after * random.uniform(0.8, 1.2)

    def tick(self, now: float, talking: bool):
        pet, r = self.pet, self.pet.runner
        if self.state == "settle":
            if r.state == "rest":
                self.state = "hangout"
            return None
        if self.state == "hangout":
            if talking or (pet.music is not None and pet.music.playing):     # no bedtime mid-song
                self.sleep_at = max(self.sleep_at, now + 20)
            if now >= self.sleep_at and r.state == "rest":
                self.state = "finding"
                k, px, near = pet.px / 3, pet.px, (pet.x, pet.y)
                r.planner.request(lambda: ("bed", find_bed_spot(k, px, near, pet.see_inside)), "bed")
            return None
        if self.state == "finding":
            res = r.planner.take("bed")
            if res is None:
                if not r.planner.waiting("bed"):             # he was moved meanwhile: look again later
                    self.state, self.sleep_at = "hangout", now + 5
                return None
            spot = res[1] if isinstance(res, tuple) and res and res[0] == "bed" else None
            if spot is None:                                 # nowhere with room right now: try later
                self.state, self.sleep_at = "hangout", now + 45
                return None
            self.state = "to_bed"
            if abs(spot[0] - pet.x) < 4 and abs(spot[1] - pet.y) < 4:
                self._at_bed()
            else:
                r.go_to(spot[0], spot[1], on_arrive=self._at_bed)
            return None
        if self.state == "to_bed":
            return None                                      # the runner is walking/jumping there
        t = now - self.t
        if self.state == "bed_in":                           # poof! bed appears, he gets in, dozes off
            if t < 0.35:
                return P(mark="puff", eyes="wide")
            if t < 1.6:
                return P(bed="awake")
            self.state, self.t = "asleep", now
            return P(bed="asleep")
        if self.state == "asleep":
            if talking or pet.hover:
                self.state, self.t = "waking", now
                return P(bed="awake", eyes="wide", mark="!")
            return P(bed="asleep", zzz=int(now * 1.2) % 3)
        if self.state == "waking":                          # "!" ... then the bed poofs away
            if t < 0.7:
                return P(bed="awake", eyes="wide", mark="!")
            if t < 1.0:
                return P(mark="puff")
            self.state = "hangout"
            self.sleep_at = now + pet.chill_sleep_after * random.uniform(0.8, 1.2)
            return None
        return None

    def _at_bed(self):
        self.state, self.t = "bed_in", time.monotonic()
        self.pet.face_left = random.random() < 0.5
