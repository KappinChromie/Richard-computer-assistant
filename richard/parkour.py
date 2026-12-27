"""Parkour: physics, a route planner over the surfaces on screen, and move execution.

Surfaces come from richard/world.py:
  platforms  the top edges of windows, visible desktop icons, and the taskbar ("floor")
  walls      the left/right sides of windows and visible icons, plus the outer screen edges
Only the parts you can see count (a window edge hidden under another window is skipped).

Moves: run along a platform, jump (a real ballistic arc), stick to a wall and kick off it,
grab a ledge and pull up, drop down. With spike claws he can also climb walls; rocket
boots make jumps much higher and longer. Planning runs on a worker thread.

Distances are written for the 100% pixel scale and multiplied by k (= pet pixel size / 3).
"""
from __future__ import annotations

import heapq
import math
import random
import threading
import time
from dataclasses import dataclass, field

from . import world

G = 2600.0          # gravity, px/s^2
RUN = 300.0         # running speed
CLIMB = 170.0       # climbing speed (spike claws)
JUMP_H = 190.0      # highest jump
AIR_VX = 650.0      # fastest sideways speed in the air
ROCKET_H = 430.0
ROCKET_VX = 1150.0
HEAD = 95.0         # room he needs above a platform to stand on it


@dataclass
class Plat:
    x1: float
    x2: float
    y: float
    hwnd: int | None      # window he'd be standing on (None for floor/icons)
    kind: str             # window | icon | floor


@dataclass
class Wall:
    x: float
    y1: float
    y2: float
    face: int             # +1: he hangs on its right side (kicks off to the right), -1: left side
    hwnd: int | None
    kind: str


@dataclass
class Node:
    kind: str             # "p" (standing on a platform) or "w" (stuck to a wall)
    x: float
    y: float
    surf: int             # index into plats / walls
    face: int = 0         # walls only
    ledge: int = -1       # walls: platform index he can pull himself up onto from here


# Items go in slots; equipping one replaces whatever was in that slot.
SLOTS = {"rocket_boots": "feet", "roller_skates": "feet", "spring_shoes": "feet", "pogo_stick": "feet",
         "spike_claws": "hands", "grappling_hook": "hands", "umbrella": "hands",
         "jetpack": "back"}


@dataclass
class Ability:
    jump_h: float = JUMP_H
    air_vx: float = AIR_VX
    climb: bool = False        # spike claws: climb walls
    run: float = RUN           # roller skates: much faster
    g_down: float = 1.0        # umbrella: falls slowly after the top of a jump (gravity multiplier)
    grapple: float = 0.0       # grappling hook: swing range
    fly: float = 0.0           # jetpack: flight range per tank

    @classmethod
    def from_items(cls, items: set[str], k: float) -> "Ability":
        jump_h, air_vx, run = JUMP_H, AIR_VX, RUN
        if "rocket_boots" in items:
            jump_h, air_vx = ROCKET_H, ROCKET_VX
        if "pogo_stick" in items:
            jump_h = JUMP_H * 1.45
        if "spring_shoes" in items:
            jump_h = JUMP_H * 1.3
        if "roller_skates" in items:
            run, air_vx = RUN * 2.2, AIR_VX * 1.2
        return cls(jump_h=jump_h * k, air_vx=air_vx * k, run=run, climb="spike_claws" in items,
                   g_down=0.28 if "umbrella" in items else 1.0,
                   grapple=900.0 * k if "grappling_hook" in items else 0.0,
                   fly=650.0 * k if "jetpack" in items else 0.0)


def _clip(segs: list[tuple[float, float]], a: float, b: float) -> list[tuple[float, float]]:
    """Remove [a, b] from a list of intervals."""
    out = []
    for s, e in segs:
        if b <= s or a >= e:
            out.append((s, e))
            continue
        if s < a:
            out.append((s, a))
        if b < e:
            out.append((b, e))
    return out


@dataclass
class World:
    plats: list[Plat] = field(default_factory=list)
    walls: list[Wall] = field(default_factory=list)
    nodes: list[Node] = field(default_factory=list)
    made: float = 0.0
    k: float = 1.0
    bounds: tuple = (0, 0, 1920, 1080)

    @classmethod
    def scan(cls, k: float, see_inside: bool = True) -> "World":
        wins = world.windows()
        mons = world.monitors()
        icons = world.uncovered(world.desktop_icons(), wins)
        w = cls(made=time.monotonic(), k=k)
        vl = min(m.l for m in mons); vr = max(m.r for m in mons)
        vt = min(m.t for m in mons); vb = max(m.b for m in mons)
        w.bounds = (vl, vt, vr, vb)

        def mon_top(x):
            for m in mons:
                if m.l <= x < m.r:
                    return m.t
            return vt

        def covered_by(above, x1, x2, y):
            """Parts of [x1,x2] at height y not covered by windows above (he needs head room)."""
            segs = [(x1, x2)]
            for a in above:
                if a.t < y - 2 and a.b > y - HEAD * k:       # overlaps the space he'd stand in
                    segs = _clip(segs, a.l, a.r)
            return segs

        # windows (topmost first) -> top platforms + side walls
        for i, win in enumerate(wins):
            above = wins[:i]
            for s, e in covered_by(above, win.l, win.r, win.t):
                if e - s >= 30 * k and win.t - HEAD * k > mon_top((s + e) / 2):
                    w.plats.append(Plat(s, e, win.t, win.hwnd, "window"))
            for x, face in ((win.l, -1), (win.r, 1)):
                segs = [(win.t, win.b)]
                for a in above:
                    if a.l - 30 * k < x < a.r + 30 * k:
                        segs = _clip(segs, a.t, a.b)
                for s, e in segs:
                    if e - s > 50 * k and vl + 40 * k < x < vr - 40 * k:
                        w.walls.append(Wall(x, s, e, face, win.hwnd, "window"))
        for ic in icons:
            w.plats.append(Plat(ic.l + 6 * k, ic.r - 6 * k, ic.t, None, "icon"))
            w.walls.append(Wall(ic.l, ic.t, ic.b, -1, None, "icon"))
            w.walls.append(Wall(ic.r, ic.t, ic.b, 1, None, "icon"))
        for m in mons:                                       # taskbar tops / screen bottoms: always there
            w.plats.append(Plat(m.l, m.r, m.work_b, None, "floor"))
        w.walls.append(Wall(vl, vt + 100 * k, vb, 1, None, "edge"))
        w.walls.append(Wall(vr, vt + 100 * k, vb, -1, None, "edge"))
        if see_inside and wins:
            try:
                from . import vision
                if not vision.available():
                    raise RuntimeError("can't read the screen silently here")
                w._add_inside_lines(wins, mons, (vl, vt, vr, vb))
            except Exception:  # noqa: BLE001 - screen analysis is a bonus, never a blocker
                pass
        w._make_nodes()
        return w

    @classmethod
    def custom(cls, k: float, plats: list[Plat], walls: list[Wall]) -> "World":
        """A world made only of the given surfaces (plus taskbar floors and screen edges)."""
        mons = world.monitors()
        w = cls(made=time.monotonic(), k=k)
        vl, vr = min(m.l for m in mons), max(m.r for m in mons)
        vt, vb = min(m.t for m in mons), max(m.b for m in mons)
        w.bounds = (vl, vt, vr, vb)
        w.plats = list(plats) + [Plat(m.l, m.r, m.work_b, None, "floor") for m in mons]
        w.walls = list(walls) + [Wall(vl, vt + 100 * k, vb, 1, None, "edge"), Wall(vr, vt + 100 * k, vb, -1, None, "edge")]
        w._make_nodes()
        return w

    def _add_inside_lines(self, wins, mons, region):
        """Lines and box edges *inside* app windows (a fullscreen app becomes a course)."""
        from . import vision
        k = self.k
        own = world.own_rects()                                  # Richard's buddy, flags, banners...
        hs, vs = vision.find_lines(region)

        def top_window(x, y):
            for win in wins:                                      # topmost first
                if win.l <= x < win.r and win.t <= y < win.b:
                    return win
            return None

        def mine(x, y):
            return any(l - 10 <= x <= r + 10 and t - 10 <= y <= b + 10 for l, t, r, b in own)

        def mon_top(x):
            return next((m.t for m in mons if m.l <= x < m.r), region[1])

        for y, a, b in hs:
            mx = (a + b) / 2
            win = top_window(mx, y)
            if not win or mine(mx, y) or y - HEAD * k < max(win.t, mon_top(mx)):
                continue
            if abs(y - win.t) < 10 or abs(y - win.b) < 10:       # that's just the window frame
                continue
            # keep only the part that's on this window (and not under one above it)
            a, b = max(a, win.l + 4), min(b, win.r - 4)
            if b - a >= 40 * k:
                self.plats.append(Plat(a, b, y, win.hwnd, "line"))
        for x, a, b in vs:
            my = (a + b) / 2
            win = top_window(x, my)
            if not win or mine(x, my) or abs(x - win.l) < 10 or abs(x - win.r) < 10:
                continue
            a, b = max(a, win.t + 4), min(b, win.b - 4)
            if b - a < 60 * k:
                continue
            # an edge can be kicked off from either side inside an app
            for face in (-1, 1):
                self.walls.append(Wall(x, a, b, face, win.hwnd, "line"))

    def _make_nodes(self):
        k = self.k
        half = 14 * k                                        # half his body width
        for i, p in enumerate(self.plats):
            a, b = p.x1 + half, p.x2 - half
            if b <= a:
                xs = [(p.x1 + p.x2) / 2]
            else:
                n = max(1, int((b - a) / (150 * k)))
                xs = [a + (b - a) * j / n for j in range(n + 1)]
            for x in xs:
                self.nodes.append(Node("p", x, p.y, i))
        for i, wl in enumerate(self.walls):
            x = wl.x + wl.face * half
            ledge = -1
            for j, p in enumerate(self.plats):              # a platform at the wall's top = something to pull up onto
                if abs(p.y - wl.y1) < 6 and p.x1 - 4 <= wl.x <= p.x2 + 4:
                    ledge = j
            ys = []
            y = wl.y1 + 30 * k
            while y < wl.y2 - 10 * k:
                ys.append(y)
                y += 95 * k
            for y in ys[:8]:
                self.nodes.append(Node("w", x, y, i, wl.face, ledge if y - wl.y1 < 45 * k else -1))

    # ---------------------------------------------------------------- queries
    def platform_below(self, x: float, y: float) -> tuple[int, float] | None:
        best = None
        for i, p in enumerate(self.plats):
            if p.x1 - 4 <= x <= p.x2 + 4 and p.y >= y - 2:
                if best is None or p.y < best[1]:
                    best = (i, p.y)
        return best

    def nearest_node(self, x: float, y: float, kind: str | None = None) -> int:
        best, bd = 0, 1e18
        for i, n in enumerate(self.nodes):
            if kind and n.kind != kind:
                continue
            d = (n.x - x) ** 2 + ((n.y - y) * 1.5) ** 2
            if d < bd:
                best, bd = i, d
        return best


# ---------------------------------------------------------------- moves
@dataclass
class Move:
    kind: str                 # run | jump | climb | mantle | slide | cling | swing | fly | wait
    x0: float
    y0: float
    x1: float
    y1: float
    dur: float
    vy0: float = 0.0          # jumps
    to: int = -1              # node index at the end
    face: int = 0
    gd: float = 1.0           # jumps: gravity multiplier after the top (umbrella glide)
    t1: float = 0.0           # jumps: time of the top of the arc


def solve_jump(a: Node, b: Node, ab: Ability, k: float) -> Move | None:
    dx, rise = b.x - a.x, a.y - b.y
    if a.kind == "w" and dx * a.face < 10 * k:              # kick off a wall: must go away from it
        return None
    if b.kind == "w":                                        # arriving on a wall: from its open side
        if (a.x - b.x) * b.face < -2 * k:
            return None
    if abs(dx) < 4 * k and rise <= 0 and a.kind == "p" and b.kind == "p":
        h = 8 * k                                            # step off / drop straight down
    else:
        h = max(rise + 28 * k, 26 * k) if rise > 0 else 22 * k + min(40 * k, abs(dx) * 0.05)
    if h > ab.jump_h:
        return None
    t1 = math.sqrt(2 * h / G)
    d = h - rise
    if d < 0:
        return None
    gd = ab.g_down if d > 40 * k else 1.0                    # umbrella only opens on real drops
    t = t1 + math.sqrt(2 * d / (G * gd))
    if abs(dx / t) > ab.air_vx or t > (4.0 if gd < 1 else 2.2):
        return None
    return Move("jump", a.x, a.y, b.x, b.y, t, vy0=-math.sqrt(2 * G * h), gd=gd, t1=t1)


def plan(w: World, start: int, goal: int | None, ab: Ability) -> tuple[list[Move], dict]:
    """Dijkstra over nodes. goal=None explores everything and returns (moves=[], costs)."""
    k = w.k
    nodes = w.nodes
    by_surf: dict[tuple, list[int]] = {}
    for i, n in enumerate(nodes):
        by_surf.setdefault((n.kind, n.surf), []).append(i)

    def edges(i):
        a = nodes[i]
        # same platform: run (or skate)
        if a.kind == "p":
            for j in by_surf[("p", a.surf)]:
                if j != i:
                    dist = abs(nodes[j].x - a.x)
                    yield j, dist / (ab.run * k), Move("run", a.x, a.y, nodes[j].x, a.y, dist / (ab.run * k), to=j)
            # grappling hook: hook a ledge and swing up/over to it
            if ab.grapple:
                for j, b in enumerate(nodes):
                    if b.kind != "p" or b.surf == a.surf:
                        continue
                    dist = math.hypot(b.x - a.x, b.y - a.y)
                    if 160 * k < dist < ab.grapple and b.y < a.y + 60 * k:
                        t = 0.35 + dist / (950 * k)
                        yield j, t + 0.3, Move("swing", a.x, a.y, b.x, b.y, t, to=j)
            # jetpack: fly to any spot within one tank (then land to refuel)
            if ab.fly:
                for j, b in enumerate(nodes):
                    if b.kind != "p" or b.surf == a.surf:
                        continue
                    dist = math.hypot(b.x - a.x, b.y - a.y)
                    if 120 * k < dist < ab.fly:
                        t = 0.3 + dist / (480 * k)
                        yield j, t + 1.1, Move("fly", a.x, a.y, b.x, b.y, t, to=j)
        else:
            wl = w.walls[a.surf]
            for j in by_surf[("w", a.surf)]:
                if j == i:
                    continue
                b = nodes[j]
                if ab.climb:
                    t = abs(b.y - a.y) / (CLIMB * k)
                    yield j, t, Move("climb", a.x, a.y, b.x, b.y, t, to=j, face=a.face)
                elif b.y > a.y:                                   # slide down
                    t = (b.y - a.y) / (420 * k)
                    yield j, t, Move("slide", a.x, a.y, b.x, b.y, t, to=j, face=a.face)
            if a.ledge >= 0:                                      # pull up onto the ledge above
                p = w.plats[a.ledge]
                tx = min(max(wl.x - a.face * 22 * k, p.x1 + 8 * k), p.x2 - 8 * k)
                for j in by_surf.get(("p", a.ledge), []):
                    if abs(nodes[j].x - tx) < 160 * k:
                        yield j, 0.45, Move("mantle", a.x, a.y, nodes[j].x, p.y, 0.35, to=j, face=a.face)
                        break
        # jumps to anything in range
        for j, b in enumerate(nodes):
            if j == i or (b.kind == a.kind and b.surf == a.surf):
                continue
            if abs(b.x - a.x) > 1400 * k or b.y < a.y - ab.jump_h - 5:
                continue
            m = solve_jump(a, b, ab, k)
            if m:
                m.to = j
                yield j, m.dur + 0.15 + (0.12 if b.kind == "w" else 0), m

    dist = {start: 0.0}
    prev: dict[int, tuple[int, Move]] = {}
    pq = [(0.0, start)]
    while pq:
        d, i = heapq.heappop(pq)
        if d > dist.get(i, 1e18):
            continue
        if goal is not None and i == goal:
            break
        for j, c, m in edges(i):
            nd = d + c
            if nd < dist.get(j, 1e18):
                dist[j] = nd
                prev[j] = (i, m)
                heapq.heappush(pq, (nd, j))
    if goal is None or goal not in dist:
        return [], dist
    moves, cur = [], goal
    while cur != start:
        i, m = prev[cur]
        moves.append(m)
        cur = i
    moves.reverse()
    return moves, dist


def hop(x0, y0, x1, y1, k) -> Move:
    """A jump that ignores ability limits (used to get back onto the route, or as a last resort)."""
    rise = y0 - y1
    h = max(rise + 30 * k, 30 * k)
    t = math.sqrt(2 * h / G) + math.sqrt(2 * max(h - rise, 0) / G)
    return Move("jump", x0, y0, x1, y1, max(t, 0.25), vy0=-math.sqrt(2 * G * h))


class Runner:
    """Moves the buddy along planned routes and turns each moment into a Pose."""

    def __init__(self, pet):
        self.pet = pet
        self.planner = Planner()
        self.state = "idle"          # idle | thinking | moving | falling | rest
        self.moves: list[Move] = []
        self.cur: Move | None = None
        self.t0 = 0.0
        self.world: World | None = None
        self.support = None          # (hwnd, dx, dy) when standing on a window/line that can move
        self.rest_until = 0.0
        self.vy = 0.0
        self.fall_to = None
        self.on_arrive = None        # callback when a go_to() route finishes
        self.after = None            # what to do once planning finishes
        self.flip = False
        self.land_until = 0.0
        self.hold = False            # True = stay put (e.g. waiting for "Ready")
        self.wall_face = 0
        self.world_fn = None         # optional: custom surfaces (obstacle course)
        self.rope = None             # grappling-hook rope window
        self.fuel = 5                # jetpack fuel (0-5)
        self.spring_h = 0.0          # spring shoes: each landing bounces a bit higher
        self.last_dir = 0            # roller skates: skid when changing direction
        self.skid_until = 0.0

    # ---------------------------------------------------------------- helpers
    @property
    def k(self):
        return self.pet.px / 3

    def ability(self, boost=False) -> Ability:
        ab = Ability.from_items(self.pet.items, self.k)
        if boost:                                            # last-resort scramble
            ab = Ability(jump_h=ab.jump_h * 1.8, air_vx=ab.air_vx * 1.6, climb=True, run=ab.run,
                         g_down=ab.g_down, grapple=ab.grapple, fly=ab.fly)
        return ab

    def _scan(self, k):
        """The surfaces to use: normally the real screen; a game (obstacle course) can override."""
        return self.world_fn(k) if self.world_fn else World.scan(k, self.pet.see_inside)

    # ---------------------------------------------------------------- commands
    def start(self):
        """Begin parkour from wherever he is: drop onto whatever is below him first."""
        self.cur, self.moves, self.on_arrive = None, [], None
        self.fall_from_here()

    def stop(self):
        self.cur, self.moves, self.state, self.on_arrive = None, [], "idle", None

    def fall_from_here(self):
        """Fall straight down onto the nearest surface below."""
        self.cur, self.moves, self.support = None, [], None
        self.state, self.vy, self.fall_to = "falling", 0.0, None
        k, x, y = self.k, self.pet.x, self.pet.y

        def find():
            w = self._scan(k)
            below = w.platform_below(x, y)
            return w, below
        self.after = "fall"
        self.planner.request(find, "fall")

    def go_random(self):
        k, x, y = self.k, self.pet.x, self.pet.y
        ab = self.ability()

        def work():
            w = self._scan(k)
            start = w.nearest_node(x, y, "p")
            _, dist = plan(w, start, None, ab)
            cands = [i for i, c in dist.items() if 1.2 < c < 9 and i != start]
            if not cands:
                cands = [i for i in dist if i != start]
            if not cands:
                return w, start, []
            weights = [1.0 + (2.0 if w.nodes[i].kind == "p" else 0) + max(0, (w.nodes[start].y - w.nodes[i].y)) / (200 * k)
                       for i in cands]
            goal = random.choices(cands, weights)[0]
            if w.nodes[goal].kind == "w":                    # don't end a trip stuck on a wall
                p = [i for i in cands if w.nodes[i].kind == "p"]
                goal = random.choice(p) if p else goal
            moves, _ = plan(w, start, goal, ab)
            return w, start, moves
        self.state, self.after = "thinking", "route"
        self.planner.request(work, "route")

    def go_to(self, tx: float, ty: float, on_arrive=None):
        """Plan a route to a point on a surface (e.g. a flag) and call on_arrive when there."""
        k, x, y = self.k, self.pet.x, self.pet.y
        abilities = [self.ability(), self.ability(boost=True)]

        def work():
            w = self._scan(k)
            w.plats.append(Plat(tx - 30 * k, tx + 30 * k, ty, None, "target"))   # make sure the spot exists
            w.nodes.append(Node("p", tx, ty, len(w.plats) - 1))
            goal = len(w.nodes) - 1
            start = w.nearest_node(x, y, "p")
            for ab in abilities:
                moves, _ = plan(w, start, goal, ab)
                if moves:
                    return w, start, moves
            n = w.nodes[start]                              # nothing works: one heroic leap
            return w, start, [hop(n.x, n.y, tx, ty, k)]
        self.on_arrive = on_arrive
        self.state, self.after = "thinking", "route"
        self.planner.request(work, "route")

    # ---------------------------------------------------------------- per frame
    def tick(self, now: float) -> Pose | None:
        from .sprites import Pose as P
        pet, k = self.pet, self.k
        pet.extra_lift = 0.0
        res = self.planner.take(self.after)
        if res is not None and not isinstance(res, Exception):
            if self.after == "fall":
                self.world, below = res
                self.fall_to = below[1] if below else None
                self.state = "falling"
            elif self.after == "route":
                self.world, start, moves = res
                n = self.world.nodes[start]
                if math.hypot(n.x - pet.x, n.y - pet.y) > 6 * k:      # get onto the route first
                    moves = [hop(pet.x, pet.y, n.x, n.y, k)] + moves
                self.moves, self.cur = self._dress(list(moves)), None
                self.state = "moving" if self.moves else "rest"
                if not self.moves:
                    self.rest_until = now + 1.5
                    self._arrived()
        elif isinstance(res, Exception):
            self.state, self.rest_until = "rest", now + 2

        if self.state == "falling":
            if self.fall_to is None and self.planner.busy:
                return P(legs="dangle", arm="flail1", eyes="wide", air=True)
            umbrella = "umbrella" in pet.items
            self.vy = min(self.vy + G * (0.28 if umbrella else 1.0) / 30, 260 * k if umbrella else 1e9)
            pet.y += self.vy / 30
            target = self.fall_to if self.fall_to is not None else self.world.bounds[3] - 40 * k if self.world else pet.y
            if pet.y >= target:
                pet.y = target
                self.state, self.rest_until, self.land_until = "rest", now + random.uniform(1.0, 2.5), now + 0.15
                self._remember_support()
                return P(legs="crouch", dy=2)
            if umbrella:
                return P(legs="dangle", umbrella="open", air=True, mouth="smile")
            return P(legs="dangle", arm="flail1" if int(now * 8) % 2 else "flail2", eyes="wide", air=True)

        if self.state == "moving":
            if self.cur is None:
                if not self.moves:
                    self.state = "rest"
                    self.rest_until = now + random.uniform(1.2, 4.0)
                    self.land_until = now + 0.12
                    self._remember_support()
                    self._arrived()
                    return P(legs="crouch", dy=2)
                self.cur, self.t0 = self.moves.pop(0), now
                self.flip = self.cur.kind == "jump" and self.cur.dur > 0.55 and self.cur.gd == 1.0 \
                    and random.random() < 0.35
                if self.cur.kind in ("jump", "swing", "fly") and abs(self.cur.x1 - self.cur.x0) > 2:
                    pet.face_left = self.cur.x1 < self.cur.x0
                if self.cur.kind == "run":
                    d = 1 if self.cur.x1 > self.cur.x0 else -1
                    if "roller_skates" in pet.items and self.last_dir and d != self.last_dir:
                        self.skid_until = now + 0.25                      # skates: skid on the turn
                    self.last_dir = d
            pose = self._move_pose(now)
            self._update_rope(now)
            return pose

        self._update_rope(now)
        # resting on a surface: ride windows that move, fall if the surface goes away
        if self.support and int(now * 10) % 3 == 0:
            hwnd, dx, dy = self.support
            rc = world.alive_rect(hwnd)
            if rc is None:                                             # closed, minimized or hidden
                self.fall_from_here()
            else:
                pet.x, pet.y = rc[0] + dx, rc[1] + dy
        if self.fuel < 5 and int(now * 4) % 2 == 0:                   # jetpack refuels while standing
            self.fuel = min(5, self.fuel + 0.15)
        if now < self.land_until:
            return P(legs="crouch", dy=2)
        if self.state == "rest" and "pogo_stick" in pet.items:          # pogo: keeps bouncing in place
            ph = (now * 2.2) % 1.0
            height = (8 + 10 * (int(now * 2.2) % 4)) * k                # each bounce a bit higher, then reset
            pet.extra_lift = 4 * ph * (1 - ph) * height
        if self.state == "rest" and now >= self.rest_until and not self.hold and self.on_arrive is None:
            if self.pet.game is None and self.pet.mode == "parkour":     # chill mode stays put
                self.go_random()
        return None                                          # resting: the pet shows its normal idle

    def _dress(self, moves: list[Move]) -> list[Move]:
        """Add item flavour to a route: spring-shoe bounces after landings, jetpack refuel stops."""
        out, k = [], self.k
        for i, m in enumerate(moves):
            out.append(m)
            nxt = moves[i + 1] if i + 1 < len(moves) else None
            if m.kind == "fly":
                self.fuel = 0
                out.append(Move("wait", m.x1, m.y1, m.x1, m.y1, 1.0))           # land and refuel
            if m.kind == "jump" and "spring_shoes" in self.pet.items and (nxt is None or nxt.kind == "run"):
                self.spring_h = min(110 * k, self.spring_h + 16 * k) if self.spring_h else 30 * k
                h = self.spring_h
                t = 2 * math.sqrt(2 * h / G)
                out.append(Move("bounce", m.x1, m.y1, m.x1, m.y1, t, vy0=-math.sqrt(2 * G * h)))
        return out

    def _move_pose(self, now) -> Pose:
        from .sprites import Pose as P
        pet, m, k = self.pet, self.cur, self.k
        t = now - self.t0
        p = min(1.0, t / m.dur) if m.dur > 0 else 1.0
        if m.kind == "run":
            pet.x = m.x0 + (m.x1 - m.x0) * p
            pet.y = m.y0
            pet.face_left = m.x1 < m.x0
            if "roller_skates" in pet.items:
                if now < self.skid_until:
                    pose = P(legs="crouch", dy=1, arm="flail2", mark="spark", eyes="wide")
                else:                                          # gliding, one leg pushing now and then
                    push = int(abs(pet.x - m.x0) / (40 * k)) % 3 == 0
                    pose = P(legs="w0" if push else "stand", arm="back", dy=1)
            elif "pogo_stick" in pet.items:
                ph = (abs(pet.x - m.x0) / (60 * k)) % 1.0
                pet.extra_lift = 4 * ph * (1 - ph) * 22 * k
                pose = P(legs="stand", mouth="smile")
            else:
                i = int(abs(pet.x - m.x0) / (9 * k)) % 4
                pose = P(legs=f"w{i}", arm=("fwd", "down", "back", "down")[i], dy=-1 if i % 2 else 0)
        elif m.kind in ("jump", "bounce"):
            tt = min(t, m.dur)
            pet.x = m.x0 + (m.x1 - m.x0) * p
            if m.kind == "jump" and m.gd != 1.0 and tt > m.t1:        # umbrella: slow glide down
                y_top = m.y0 + m.vy0 * m.t1 + 0.5 * G * m.t1 ** 2
                pet.y = y_top + 0.5 * G * m.gd * (tt - m.t1) ** 2
                vy = 1.0
            else:
                pet.y = m.y0 + m.vy0 * tt + 0.5 * G * tt * tt
                vy = m.vy0 + G * tt
            flame = int(now * 16) % 2 if vy < 0 else -1
            if m.kind == "bounce":
                pose = P(legs="dangle" if vy < 0 else "stand", arm="stretch", air=True, mouth="smile")
            elif t < 0.06:
                pose = P(legs="crouch", dy=2)
            elif self.flip and 0.2 < p < 0.8:
                rot = (90, 180, 270)[min(2, int((p - 0.2) / 0.6 * 3))]
                pose = P(legs="crouch", dy=2, rot=rot, air=True)
            elif vy < 0:
                pose = P(legs="jump", arm="stretch", air=True, flame=flame, mouth="o")
            elif m.gd != 1.0:
                pose = P(legs="dangle", umbrella="open", air=True, mouth="smile")
            else:
                pose = P(legs="dangle", arm="flail2", air=True)
        elif m.kind == "swing":                                   # grappling hook: arc under the anchor
            q = p * p * (3 - 2 * p)
            ax, ay = m.x1, m.y1 - 10 * k
            cx, cy = (m.x0 + m.x1) / 2, max(m.y0, m.y1) + 0.35 * math.hypot(m.x1 - m.x0, m.y1 - m.y0)
            pet.x = (1 - q) ** 2 * m.x0 + 2 * (1 - q) * q * cx + q * q * m.x1
            pet.y = (1 - q) ** 2 * m.y0 + 2 * (1 - q) * q * cy + q * q * m.y1
            self.rope_to = (ax, ay) if p < 0.97 else None
            pose = P(legs="dangle_back", arm="stretch", air=True, mouth="wide" if 0.3 < p < 0.7 else "o")
        elif m.kind == "fly":                                     # jetpack: up-and-over flight
            q = p * p * (3 - 2 * p)
            pet.x = m.x0 + (m.x1 - m.x0) * q
            pet.y = m.y0 + (m.y1 - m.y0) * q - math.sin(math.pi * p) * 60 * k
            self.fuel = 5 * (1 - p)
            pose = P(legs="dangle", arm="fwd", air=True, flame=int(now * 16) % 2, fuel=int(self.fuel + 0.5))
        elif m.kind == "wait":                                    # refuelling the jetpack
            self.fuel = 5 * p
            pose = P(fuel=int(self.fuel), eyes="up")
        elif m.kind in ("climb", "slide"):
            pet.x, pet.y = m.x0, m.y0 + (m.y1 - m.y0) * p
            pet.face_left = m.face > 0                           # facing the wall
            i = int(abs(pet.y - m.y0) / (8 * k)) % 2
            pose = P(arm="climb1" if (i or m.kind == "slide") else "climb2",
                     legs="dangle" if m.kind == "slide" else ("w0" if i else "w2"), air=True)
        elif m.kind == "cling":
            pet.face_left = m.face > 0
            pose = P(arm="climb1", legs="w0", air=True)
        else:                                                    # mantle: pull up, then step onto the ledge
            pet.face_left = m.face > 0
            if p < 0.6:
                q = p / 0.6
                pet.x, pet.y = m.x0, m.y0 + (m.y1 - m.y0) * q
                pose = P(arm="climb2", legs="dangle", air=True)
            else:
                q = (p - 0.6) / 0.4
                pet.x, pet.y = m.x0 + (m.x1 - m.x0) * q, m.y1
                pose = P(legs="crouch", dy=2)
        if p >= 1.0:
            pet.x, pet.y = m.x1, m.y1
            nxt = self.moves[0] if self.moves else None
            if m.kind == "jump" and nxt is not None and nxt.kind == "jump" and self.world and \
                    0 <= m.to < len(self.world.nodes) and self.world.nodes[m.to].kind == "w":
                # stuck to a wall for a split second before kicking off
                self.moves.insert(0, Move("cling", m.x1, m.y1, m.x1, m.y1, 0.12, face=self.world.nodes[m.to].face))
            elif m.kind in ("jump", "swing", "fly") and (nxt is None or nxt.kind == "run"):
                self.land_until = now + 0.1
            self.cur = None
            self.rope_to = None
        return pose

    # ---------------------------------------------------------------- grappling-hook rope
    rope_to = None

    def _update_rope(self, now):
        """Draw the rope from his hand to the hook in its own see-through window."""
        import tkinter as tk
        pet, k = self.pet, self.k
        if self.rope_to is None or self.state != "moving":
            if self.rope is not None:
                self.rope[0].withdraw()
            return
        hx, hy = pet.x + (-8 if pet.face_left else 8) * k, pet.y - 30 * pet.px
        ax, ay = self.rope_to
        l, t = int(min(hx, ax)) - 4, int(min(hy, ay)) - 4
        w, h = int(abs(ax - hx)) + 9, int(abs(ay - hy)) + 9
        if self.rope is None:
            from . import overlay
            win = overlay.make(pet.root, click_through=True)
            cv = overlay.canvas(win, 1, 1)
            line = cv.create_line(0, 0, 1, 1, fill="#8a5a34", width=max(2, pet.px - 1))
            hook = cv.create_rectangle(0, 0, 1, 1, fill="#9aa0aa", outline="#141418")
            self.rope = (win, cv, line, hook)
        from . import overlay
        win, cv, line, hook = self.rope
        win.geometry(f"{w}x{h}+{l}+{t}")
        cv.config(width=w, height=h)
        cv.coords(line, hx - l, hy - t, ax - l, ay - t)
        s = pet.px
        cv.coords(hook, ax - l - s, ay - t - s, ax - l + s, ay - t + s)
        overlay.shape_canvas(win, cv)                   # Linux: only the rope and hook are visible
        overlay.show(win)
        pet.win.lift()

    def _remember_support(self):
        """Remember the window under his feet so he can ride it if it moves."""
        self.support = None
        if not self.world:
            return
        below = self.world.platform_below(self.pet.x, self.pet.y - 3)
        if below and abs(below[1] - self.pet.y) < 4:
            p = self.world.plats[below[0]]
            if p.hwnd:
                rc = world.rect_of(p.hwnd)
                if rc:
                    self.support = (p.hwnd, self.pet.x - rc[0], self.pet.y - rc[1])

    def _arrived(self):
        cb, self.on_arrive = self.on_arrive, None
        if cb:
            cb()


class Planner:
    """Runs planning on a worker thread so the animation never stutters. The newest request wins:
    a slower, older one is thrown away. `kind` makes sure each caller only gets its own answer."""
    def __init__(self):
        self._lock = threading.Lock()
        self._gen = 0
        self._result = None                      # (kind, answer)
        self.pending: str | None = None          # kind being worked on

    @property
    def busy(self) -> bool:
        return self.pending is not None

    def request(self, fn, kind: str):
        with self._lock:
            self._gen += 1
            gen, self.pending, self._result = self._gen, kind, None

        def work():
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001
                res = e
            with self._lock:
                if gen == self._gen:
                    self._result, self.pending = (kind, res), None

        threading.Thread(target=work, daemon=True, name="parkour-plan").start()

    def take(self, kind: str | None):
        with self._lock:
            if self._result is None or self._result[0] != kind:
                return None
            r, self._result = self._result[1], None
            return r

    def waiting(self, kind: str) -> bool:
        """Is an answer of this kind still coming (or ready)?"""
        with self._lock:
            return self.pending == kind or (self._result is not None and self._result[0] == kind)
