"""Desktop pet: a little pixel-art butler who walks after your mouse.

A transparent, always-on-top tkinter Toplevel owned by the GUI thread
(richard/gui.py), made by richard/overlay.py (Windows and Linux). Only his visible
pixels catch the mouse; everything around him is click-through. Frames come from richard/sprites.py and are cached, so each tick
only moves the window and swaps an image. Hidden = no work at all.

Behaviour:
  walk      follows the cursor (4-frame walk cycle)
  wave      waves hello when shown
  talk      while Richard speaks: speech bubble, changing mouth shapes, head bob,
            open-palm gestures (wakes him if he was asleep)
  idle      breathes and blinks; every few seconds plays a random idle
            (bow, look around, pocket watch, foot tap, stretch, tie, yawn, whistle)
  sleep     sits down and snores if the mouse hasn't moved for a while
  hover     mouse over him: he stays put, looks up, blushes, little hearts
  held      clicked and held: dangles, startled, arms flailing
  dragged   moved while held: legs swing behind the motion, "whoa" face
  drop      released: lands in a crouch and dusts off his coat
  click     you click somewhere: "!" and a little hop, facing the click
  dblclick  you double-click (e.g. open a file): leans in curiously with "?" and nods
  tricks    on request: flip, jump, spin, dance, wave, bow
"""
import logging
import math
import random
import time
from collections import OrderedDict
from dataclasses import replace

import threading

from . import overlay, speaking, storage
from .parkour import Runner
from .sprites import SH, SW, Pose, draw, to_screen

KEY_HEX, KEY_RGB = overlay.KEY_HEX, overlay.KEY_RGB
FPS = 30
MAX_FRAMES = 400            # pictures kept ready: about 40 MB at most
SLEEP_AFTER = 45            # seconds of mouse stillness before he dozes off
REACT_COOLDOWN = 2.0        # seconds between click reactions

P = Pose


def _seq(*frames):
    """[(Pose, seconds, face_flip, lift)] - lift = art pixels off the ground."""
    out = []
    for f in frames:
        pose, dur = f[0], f[1]
        flip = f[2] if len(f) > 2 else False
        lift = f[3] if len(f) > 3 else 0
        out.append((pose, dur, flip, lift))
    return out


IDLES = {
    "bow": _seq((P(bow=1, arm="bow"), .12), (P(bow=2, arm="bow"), .12), (P(bow=3, arm="bow", eyes="closed"), .7),
                (P(bow=2, arm="bow"), .12), (P(bow=1, arm="bow"), .12)),
    "look_around": _seq((P(), .7, True), (P(eyes="closed"), .12, True), (P(), .6, True), (P(), .5),
                        (P(), .6, True), (P(), .3)),
    "pocket_watch": _seq((P(arm="watch", eyes="down"), 1.6), (P(arm="watch", eyes="closed"), .12),
                         (P(arm="watch", eyes="down"), 1.0), (P(arm="watch"), .5)),
    "foot_tap": _seq(*[(P(legs="tap" if i % 2 == 0 else "stand"), .16) for i in range(10)]),
    "stretch": _seq((P(arm="stretch", dy=-1, eyes="closed"), .4), (P(arm="stretch", dy=-1, eyes="closed", mouth="yawn"), 1.2),
                    (P(eyes="closed"), .3)),
    "fix_tie": _seq((P(arm="tie", eyes="down"), .35), (P(arm="tie2", eyes="down"), .25), (P(arm="tie", eyes="down"), .25),
                    (P(arm="tie2", eyes="down"), .25), (P(), .2), (P(eyes="closed"), .25)),
    "yawn": _seq((P(eyes="closed", mouth="o"), .25), (P(eyes="closed", mouth="yawn"), 1.1), (P(eyes="closed"), .3)),
    "whistle": _seq(*[(P(mouth="o", note=i % 3, dy=(i // 2) % 2), .35) for i in range(9)]),
}
WAVE = _seq(*[(P(arm="wave1" if i % 2 == 0 else "wave2", mouth="open" if i < 2 else "closed"), .22) for i in range(8)])
SIT_DOWN = _seq((P(legs="sit", eyes="closed"), .4))

_CROUCH = P(legs="crouch", dy=2)
_TUCK = P(legs="crouch", dy=2, air=True)
_TADA = P(arm="stretch", mouth="wide")
TRICKS = {
    "flip": _seq((_CROUCH, .14), (P(legs="dangle", arm="stretch", air=True), .07, False, 5),
                 (replace(_TUCK, rot=90), .07, False, 10), (replace(_TUCK, rot=180), .08, False, 13),
                 (replace(_TUCK, rot=270), .07, False, 10), (P(legs="dangle", air=True), .07, False, 5),
                 (_CROUCH, .16), (_TADA, .8), (P(mouth="smile"), .3)),
    "jump": _seq((_CROUCH, .14), (P(legs="dangle", arm="stretch", air=True), .1, False, 6),
                 (P(legs="dangle", arm="stretch", air=True, mouth="wide"), .14, False, 11),
                 (P(legs="dangle", arm="stretch", air=True), .1, False, 6), (_CROUCH, .14), (P(mouth="smile"), .4)),
    "spin": _seq(*[(P(arm="flail2", eyes="closed"), .07, i % 2 == 1) for i in range(12)], (_TADA, .6)),
    "dance": _seq(*[(P(legs="w0" if i % 2 == 0 else "w2", arm="stretch" if i % 4 < 2 else "flail1",
                       dy=i % 2, note=i % 3, mouth="smile"), .22, (i // 4) % 2 == 1) for i in range(16)],
                  (_TADA, .5)),
    "wave": WAVE,
    "bow": IDLES["bow"],
}
NOTICE = _seq((P(eyes="wide", mark="!"), .12, False, 2), (P(eyes="wide", mark="!"), .55), (P(), .15))
CURIOUS = _seq((P(bow=1, eyes="wide", mark="?"), .75), (P(mark="?"), .3), (P(bow=1, arm="bow"), .15), (P(), .15),
               (P(bow=1, arm="bow"), .15), (P(mouth="smile"), .45))
DROP = _seq((P(legs="crouch", dy=2, eyes="closed"), .18), (P(legs="crouch", dy=1), .1),
            (P(arm="tie", eyes="closed"), .22), (P(arm="tie2", eyes="closed"), .22),
            (P(arm="tie", eyes="closed"), .22), (P(eyes="closed"), .2), (P(), .15))

# dancing to Spotify: one move per beat
DANCE = [P(legs="w0", arm="stretch", mouth="smile"), P(legs="w2", arm="flail1", mouth="o"),
         P(legs="w0", arm="fwd", mouth="smile"), P(legs="w2", arm="back", eyes="closed", mouth="smile"),
         P(legs="crouch", dy=2, arm="stretch", mouth="wide"), P(legs="stand", arm="wave1", mouth="smile"),
         P(legs="tap", arm="gesture2", mouth="o"), P(legs="w0", arm="flail2", eyes="closed", mouth="wide")]

# animations that talking / clicks are allowed to cut short (tricks and the drop always finish)
_SOFT = set(IDLES) | {"wave", "falling asleep", "notice", "curious"}
# ...and the ones walking may cut short (reactions get to finish first)
_WALK_CUTS = set(IDLES) | {"falling asleep"}


class Pet:
    def __init__(self, root, scale: float = 1.0, see_inside: bool = True, chill_sleep_after: float = 60,
                 dance_to_music: bool = True):
        import tkinter as tk
        self.root = root
        self.scale = scale
        self.px = max(2, round(3 * scale))          # screen pixels per art pixel (per monitor, see _fit_monitor)
        self.win = overlay.make(root)
        self.cw, self.ch = SW * self.px, SH * self.px
        self.canvas = overlay.canvas(self.win, self.cw, self.ch, cursor="hand2")
        self.item = self.canvas.create_image(0, 0, anchor="nw")
        # only his visible pixels receive these (the see-through part is click-through)
        self.win.bind("<ButtonPress-1>", self._on_press)
        self.win.bind("<B1-Motion>", self._on_drag)
        self.win.bind("<ButtonRelease-1>", self._on_release)
        self.cache: OrderedDict = OrderedDict()              # recent pictures of him (at most MAX_FRAMES)
        self.shown_key = None
        self.visible = False
        self.hover = False
        self._on_top_at = 0.0
        self._withdrawn = False
        self.state = "idle"
        saved = storage.load("pet_state", {})
        self.mode = saved.get("mode", "follow")              # follow | parkour (remembered)
        self.items: set[str] = set(saved.get("items", []))   # rocket_boots, spike_claws (remembered)
        self.see_inside = see_inside                         # parkour on lines/boxes inside apps
        self.game = None
        self.ghost = False                                   # hidden inside a file (hide and seek)
        self.runner = Runner(self)
        self.chill = None
        self.chill_sleep_after = chill_sleep_after
        self.music = None
        if dance_to_music:
            from .music import MusicWatcher
            self.music = MusicWatcher()
            self.music.start()
        self.x = self.y = 0.0
        self.before_show = None                              # called once before he first appears
        self.assist_to = None                                # helping Richard press a button (appcontrol)

    # ---------------------------------------------------------------- frames
    def _frame(self, pose: Pose, left: bool):
        """(PhotoImage, the PIL image behind it) for this pose, cached."""
        key = (pose, left, self.px)
        if key in self.cache:
            self.cache.move_to_end(key)
        else:
            self.cache[key] = self._draw_frame(pose, left)
            if len(self.cache) > MAX_FRAMES:                 # drop the one not used for longest
                self.cache.popitem(last=False)
        return self.cache[key]

    def _draw_frame(self, pose: Pose, left: bool):
        from PIL import ImageTk
        img = to_screen(draw(pose), self.px, KEY_RGB, left)
        return ImageTk.PhotoImage(img), img

    def _show_pose(self, pose: Pose, left: bool):
        key = (pose, left, self.px)
        if key != self.shown_key:
            photo, img = self._frame(pose, left)
            self.canvas.itemconfig(self.item, image=photo)
            overlay.shape_image(self.win, img, key=key)          # Linux: cut the window to his outline
            self.shown_key = key

    def _fit_monitor(self):
        """Match the scaling other apps get on the monitor his feet are on.
        3x at 100%, 4x at 150%... Changes size in place (feet stay put), never jumps."""
        try:
            px = max(2, round(3 * self.scale * overlay.scale_at(self.x, self.y - 4)))    # 150% -> 4.5 -> 4
        except Exception:  # noqa: BLE001
            return
        if px != self.px:
            self.px = px
            self.cw, self.ch = SW * px, SH * px
            self.canvas.config(width=self.cw, height=self.ch)

    # ---------------------------------------------------------------- show / hide / tricks (GUI thread)
    def show(self):
        if self.visible:
            return
        if self.before_show is not None:                     # Linux: offer the desktop helper (once)
            cb, self.before_show = self.before_show, None
            try:
                cb()
            except Exception:  # noqa: BLE001
                pass
        self.visible = True
        overlay.set_active(True)                             # Linux helpers: report the mouse quickly
        from .paths import IS_WINDOWS
        if not IS_WINDOWS and not getattr(self, "_diag_logged", False):
            self._diag_logged = True
            from . import desktop_linux
            import logging
            import threading as _t
            _t.Thread(target=lambda: logging.getLogger("richard.pet").info(desktop_linux.diagnostics()),
                      daemon=True).start()
        px, py = overlay.pointer(self.root)
        self.x, self.y = float(px), float(py)
        self._fit_monitor()
        self.x, self.y = float(px - 110 * self.px / 3), float(py + 60 * self.px / 3)
        now = time.monotonic()
        self.face_left = False
        self.step = 0.0
        self.mouse, self.mouse_moved = (px, py), now
        self.blink_at = now + random.uniform(2, 5)
        self.next_idle = now + random.uniform(5, 10)
        self.last_idle = None
        self.talk_since = None
        self.mouth_now, self.syll_until = "closed", 0.0
        self.gesture_until, self.next_gesture = 0.0, now + 1.0
        self.hover, self.hover_since = False, now
        self.lbtn_down = overlay.left_down()
        self.last_click = (0.0, 0, 0)
        self.last_react = 0.0
        self._play(WAVE, now, "wave")                                   # wave hello
        if self.music is not None:
            self.music.active.set()                                     # listen for Spotify while visible
        if self.parkour_active():
            from .chill import Chill
            self.chill = Chill(self) if self.mode == "chill" and self.game is None else None
            self.runner.start()                                         # drop onto a surface, then go
        self._withdrawn = False
        overlay.show(self.win)          # his own pixels take the mouse, so you can hover/drag him
        if getattr(self, "_after", None):
            self.root.after_cancel(self._after)              # hidden and shown quickly: only one loop
        self._tick()

    def hide(self):
        if self.game is not None:
            self.stop_game()
        self.visible = False
        self.hover = False
        self.runner.stop()
        if self.music is not None:
            self.music.active.clear()
        overlay.set_active(False)
        self.win.withdraw()

    def trick(self, name: str):
        if name not in TRICKS:
            return
        if not self.visible:
            self.show()
        self._play(TRICKS[name], time.monotonic(), name)

    # ---------------------------------------------------------------- mouse on him
    def _update_hover(self, px, py, now):
        """Is the cursor on one of his visible pixels? (Works even if he walks under a
        still cursor.)"""
        on = overlay.hit(self.win, px, py)
        if on and not self.hover:
            self.hover_since = now
        self.hover = on

    def _on_press(self, e):
        if speaking.is_set():                              # clicking him while he talks: quiet, please
            from .hush import hush
            hush()
        if self.ghost:
            return
        if self.game is not None and hasattr(self.game, "on_pet_click") and self.game.on_pet_click():
            return                                         # e.g. whack-a-Richard: you got him!
        now = time.monotonic()
        self.runner.stop()
        if self.chill is not None:
            self.chill.interrupt()                        # picked up out of bed: the bed poofs away
        self.state = "held"
        self.held_since = now
        self.grab = (e.x_root - self.x, e.y_root - self.y)
        self.drag_last, self.vx, self.drag_dist, self.last_move = e.x_root, 0.0, 0.0, now

    def _on_drag(self, e):
        if self.state not in ("held", "dragged"):
            return
        nx, ny = e.x_root - self.grab[0], e.y_root - self.grab[1]
        self.drag_dist += math.hypot(nx - self.x, ny - self.y)
        self.vx = 0.6 * self.vx + 0.4 * (e.x_root - self.drag_last)
        self.drag_last = e.x_root
        self.last_move = time.monotonic()
        self.x, self.y = nx, ny
        self.win.geometry(f"+{int(self.x - self.cw / 2)}+{int(self.y - self.ch)}")   # follow the hand instantly
        if self.drag_dist > 6:
            self.state = "dragged"

    def _on_release(self, e):
        if self.state in ("held", "dragged"):
            now = time.monotonic()
            self.mouse_moved = now
            if self.game is not None and getattr(self.game, "own_held", False):
                self.state = "game"                         # the game decides what happens (catch)
            elif self.parkour_active():                       # let go mid-air: he falls onto what's below
                self.state = "parkour"
                self.runner.fall_from_here()
                if self.game is not None and self.game.uses_runner and getattr(self.game, "state", "") == "running":
                    self.root.after(1500, self.game._next)   # then carries on with the challenge
            else:
                self._play(DROP, now, "drop")

    # ---------------------------------------------------------------- clicks elsewhere
    def _poll_clicks(self, now):
        """Watch the left button system-wide (cheap: one call per frame). On Linux desktops
        that don't tell apps about clicks elsewhere, this simply never fires."""
        down = overlay.left_down()
        pressed = down and not self.lbtn_down
        self.lbtn_down = down
        if not pressed or self.hover or self.state in ("held", "dragged", "sleep"):
            return
        x, y = overlay.pointer(self.root)
        t, lx, ly = self.last_click
        double = (now - t) * 1000 <= overlay.double_click_ms() and abs(x - lx) < 8 and abs(y - ly) < 8
        self.last_click = (now, x, y)
        if double and self.game is not None and self.game.on_double_click(x, y):
            return                                         # the game used it (e.g. found him!)
        busy = (self.state == "anim" and self.anim_name not in _SOFT) or self.ghost or \
            (self.parkour_active() and self.runner.state in ("moving", "falling", "thinking"))
        if busy:
            return
        if double:
            self.face_left = x < self.x
            self._play(CURIOUS, now, "curious")
            self.last_react = now
        elif now - self.last_react > REACT_COOLDOWN:
            self.face_left = x < self.x
            self._play(NOTICE, now, "notice")
            self.last_react = now

    # ---------------------------------------------------------------- behaviour
    def _play(self, frames, now, name=""):
        self.state, self.anim, self.anim_i, self.anim_t, self.anim_name = "anim", frames, 0, now, name

    def _talking(self, now) -> bool:
        """True while Richard speaks. Ignores the short wake-word chime (< 0.3 s)."""
        if not speaking.is_set():
            if self.talk_since is not None:              # just finished talking
                self.talk_since = None
                self.next_idle = now + random.uniform(3, 8)
            return False
        if self.talk_since is None:
            self.talk_since = now
        if now - self.talk_since < 0.3:
            return False
        self.mouse_moved = now                           # talking counts as activity: no dozing off
        if self.state == "sleep" or (self.state == "anim" and self.anim_name in _SOFT - {"wave"}):
            self.state = "idle"                          # wake up / drop the current idle to talk
            self.next_gesture = now + random.uniform(0.3, 1.0)
        return True

    def _syllable(self, now) -> str:
        """Mouth shape that changes at a natural-ish speaking rhythm."""
        if now >= self.syll_until:
            choices = [m for m in ("closed", "open", "open", "wide") if m != self.mouth_now] or ["open"]
            self.mouth_now = random.choice(choices)
            self.syll_until = now + random.uniform(0.08, 0.17)
        return self.mouth_now

    def _blink(self, now, lo=2, hi=6) -> bool:
        blink = self.blink_at <= now < self.blink_at + 0.13
        if now >= self.blink_at + 0.13:
            self.blink_at = now + random.uniform(lo, hi)
        return blink

    # ---------------------------------------------------------------- modes, items, games (GUI thread)
    def parkour_active(self) -> bool:
        """Gravity + surfaces (parkour and chill modes, and games that use parkour)."""
        return self.mode in ("parkour", "chill") if self.game is None else self.game.uses_runner

    def _save_state(self):
        storage.save("pet_state", {"mode": self.mode, "items": sorted(self.items)})

    def set_mode(self, mode: str):
        if self.game is not None:
            self.stop_game()
        self.mode = mode
        self._save_state()
        if not self.visible:
            self.show()
            return
        self._enter_mode()

    def _enter_mode(self):
        from .chill import Chill
        self.chill = Chill(self) if self.mode == "chill" and self.game is None else None
        if self.parkour_active():
            self.state = "parkour"
            self.runner.start()
        else:
            self.runner.stop()
            self.state = "idle"
            self.next_idle = time.monotonic() + random.uniform(4, 9)

    def _wear(self, pose: Pose) -> Pose:
        it = self.items
        boots = ("rocket" if "rocket_boots" in it else "skates" if "roller_skates" in it
                 else "springs" if "spring_shoes" in it else "")
        return replace(pose, boots=boots, claws="spike_claws" in it, pogo="pogo_stick" in it,
                       hook="grappling_hook" in it, jetpack="jetpack" in it,
                       umbrella=pose.umbrella or ("closed" if "umbrella" in it else ""))

    def equip(self, item: str):
        from .parkour import SLOTS
        self.items = {i for i in self.items if SLOTS.get(i) != SLOTS.get(item)} | {item}   # one per slot
        self._save_state()
        self.cache.clear()
        if not self.visible:
            self.show()
        self._play(NOTICE, time.monotonic(), "notice")

    def unequip(self, item: str):
        self.items = set() if item == "everything" else self.items - {item}
        self._save_state()

    def start_game(self, name: str):
        from . import games
        if self.game is not None:
            self.stop_game()
        if not self.visible:
            self.show()
        try:
            self.game = {"parkour_challenge": games.ParkourChallenge, "hide_and_seek": games.HideAndSeek,
                         "tag": games.Tag, "catch": games.Catch, "obstacle_course": games.ObstacleCourse,
                         "whack_a_richard": games.WhackARichard, "treasure_hunt": games.TreasureHunt}[name](self)
        except Exception as e:  # noqa: BLE001
            self.game = None
            from .tools import say
            threading.Thread(target=say, args=(str(e),), daemon=True).start()
            return
        if self.game.uses_runner:
            self.state = "parkour"

    def stop_game(self):
        g = self.game
        if g is None:
            return
        if g.stop(quitting=True) is not False:
            self.end_game(g)

    def end_game(self, g):
        """Game over: clean up and go back to the mode you had before it (follow or parkour)."""
        if self.game is not g:
            return
        try:
            g.stop()
        except Exception:  # noqa: BLE001
            pass
        self.game, self.ghost = None, False
        self.mode = g.prev_mode
        self._enter_mode()

    # ---------------------------------------------------------------- helping Richard use apps (GUI thread)
    def assist(self, x, y):
        """Float over to a button Richard is about to press, and reach for it."""
        if not self.visible or self.game is not None:
            return
        self.runner.stop()
        if self.chill is not None:
            self.chill.interrupt()
        face_left = x < self.x
        k = self.px
        to = (x + (2 * k if face_left else -2 * k), y + 18 * k)        # his glove lands on the spot
        self.assist_to = {"from": (self.x, self.y), "to": to, "t": time.monotonic(), "left": face_left}
        self.face_left = face_left
        overlay.set_click_through(self.win, True)            # the real click must reach the button

    def assist_end(self):
        """Done helping: drop back down (parkour/chill) or carry on following."""
        if self.assist_to is None:
            return
        self.assist_to = None
        overlay.set_click_through(self.win, False)           # you can pick him up again
        if self.parkour_active():
            self.state = "parkour"
            self.runner.fall_from_here()
        else:
            self.state = "idle"
            self.next_idle = time.monotonic() + random.uniform(3, 8)

    def _assist_pose(self, now) -> Pose:
        a = self.assist_to
        self.mouse_moved = now
        t = (now - a["t"]) / 0.45
        if t < 1:                                            # floating over (eased)
            e = t * t * (3 - 2 * t)
            (x0, y0), (x1, y1) = a["from"], a["to"]
            self.x, self.y = x0 + (x1 - x0) * e, y0 + (y1 - y0) * e
            self.face_left = a["left"]
            return P(legs="dangle", arm="flail1" if int(now * 10) % 2 else "flail2", air=True, eyes="wide")
        self.x, self.y = a["to"]
        self.face_left = a["left"]
        if t < 1.5:                                          # press!
            return P(legs="dangle", arm="fwd", air=True, mouth="o", mark="!", dy=1)
        return P(legs="dangle", arm="fwd", air=True, mouth="smile", dy=int(now * 2) % 2)

    def _dance_pose(self, now) -> Pose:
        """Dancing to whatever's playing in Spotify: a new move on every beat."""
        m = self.music
        n = m.beats
        since = now - m.last_beat
        move = DANCE[n % len(DANCE)]
        if (n // 4) % 2 != getattr(self, "_dance_side", 0):          # turn around every 4 beats
            self._dance_side = (n // 4) % 2
            self.face_left = not self.face_left
        bounce = 1 if since < min(0.12, m.interval / 3) else 0       # dip right on the beat
        return replace(move, dy=move.dy + bounce, note=(n % 3) if since < 0.5 else -1)

    def _rest_pose(self, now, talking) -> Pose:
        """Standing still somewhere (parkour rest): talk, idle animations, breathe and blink."""
        if not talking and self.music is not None and self.music.playing and self.game is None:
            return self._dance_pose(now)
        if talking:
            arm = "down"
            if now < self.gesture_until:
                arm = "gesture1" if int((self.gesture_until - now) * 4) % 2 else "gesture2"
            elif now >= self.next_gesture:
                self.gesture_until = now + random.uniform(0.6, 1.1)
                self.next_gesture = self.gesture_until + random.uniform(1.0, 2.8)
            mouth = self._syllable(now)
            return P(arm=arm, mouth=mouth, eyes="closed" if self._blink(now, 2, 5) else "open",
                     dy=1 if mouth == "wide" else 0, bubble=int(now * 3) % 3)
        if now >= self.next_idle and self.game is None:
            self.last_idle = random.choice([k for k in IDLES if k != self.last_idle])
            self._play(IDLES[self.last_idle], now, self.last_idle)
            self.next_idle = now + random.uniform(6, 14)
            return self.anim[0][0]
        return P(eyes="closed" if self._blink(now) else "open", dy=1 if (now % 1.6) < 0.8 else 0)

    def _tick(self):
        """One animation frame, then schedule the next. An error skips a frame, never freezes him."""
        self._after = None
        if not self.visible:
            return
        try:
            self._frame_step()
        except Exception:  # noqa: BLE001
            now = time.monotonic()
            if now - getattr(self, "_error_at", -60.0) > 30:
                self._error_at = now
                logging.getLogger("richard.pet").exception("animation problem - carrying on")
            try:                                             # back to something simple and safe
                self.state = "parkour" if self.parkour_active() else "idle"
                self.runner.fall_from_here() if self.parkour_active() else self.runner.stop()
            except Exception:  # noqa: BLE001
                pass
        self._after = self.root.after(int(1000 / FPS), self._tick)

    def _frame_step(self):
        now = time.monotonic()
        px, py = overlay.pointer(self.root)
        if now - self._on_top_at > 1.0:                      # Linux: stay above newly focused apps
            self._on_top_at = now
            overlay.keep_on_top(self.win)
        if (px, py) != self.mouse:
            self.mouse, self.mouse_moved = (px, py), now
            if self.state == "sleep":                       # wake up: stand, blink, carry on
                self.state = "idle"
                self.next_idle = now + random.uniform(6, 12)

        talking = self._talking(now)
        self._update_hover(px, py, now)
        self._poll_clicks(now)
        flip, lift = False, 0
        held = self.state in ("held", "dragged")
        parkour = self.parkour_active()
        pose = None
        game_pose = self.game.tick(now) if self.game is not None else None
        parkour = self.parkour_active()                     # the game may have just ended

        # ---- picked up / dragged around (unless the game handles that itself, like catch)
        if held and getattr(self.game, "own_held", False) and game_pose is not None:
            pose = game_pose
        elif held:
            if self.state == "dragged" and now - self.last_move > 0.35:
                self.vx *= 0.5                               # stopped moving: settle back to dangling
            if abs(self.vx) > 1.5:
                self.face_left = self.vx < 0
                legs = "dangle_back"                         # legs trail behind the motion
            else:
                legs = "dangle"
            if self.state == "dragged":
                pose = P(legs=legs, arm="flail1" if int(now * 8) % 2 else "flail2",
                         eyes="wide", mouth="wide", air=True)
            else:
                pose = P(legs="dangle", arm="flail1" if int(now * 3) % 2 else "flail2", eyes="wide",
                         mouth="o", air=True, mark="!" if now - self.held_since < 0.6 else "")

        # ---- helping Richard press a button in an app
        elif self.assist_to is not None:
            pose = self._assist_pose(now)

        # ---- something a game wants to show (peeking, popping out...)
        elif game_pose is not None:
            pose = game_pose
        elif self.ghost:                                     # hidden in a file (hide and seek)
            pose = None

        # ---- tricks, reactions, idle animations
        elif self.state == "anim" and not (not parkour and self._walk_cuts_anim(px, py)):
            frame, dur, flip, lift = self.anim[self.anim_i]
            pose = frame
            if now - self.anim_t >= dur:
                self.anim_i += 1
                self.anim_t = now
                if self.anim_i >= len(self.anim):
                    if self.anim_name == "falling asleep":
                        self.state = "sleep"
                    else:
                        self.state = "parkour" if parkour else "idle"
                        self.next_idle = now + random.uniform(5, 14)

        # ---- parkour / chill mode (or a game that uses parkour)
        elif parkour:
            self.mouse_moved = now                           # no dozing off mid-parkour
            chill_pose = self.chill.tick(now, talking) if self.chill is not None and self.game is None else None
            if chill_pose is not None:                       # in (or getting into / out of) bed
                pose = chill_pose
            elif self.hover and self.runner.state in ("rest", "idle"):
                pose = self._hover_pose(now, px, talking)
            else:
                pose = self.runner.tick(now) or self._rest_pose(now, talking)
                if self.state != "anim":
                    self.state = "parkour"

        # ---- follow the mouse
        else:
            pose = self._follow_pose(now, px, py, talking)

        if pose is not None:
            # talking while moving / doing something: add mouth + bubble
            if talking and self.state in ("walk", "anim", "parkour") and pose.mouth == "closed" \
                    and not pose.rot and not pose.clip and pose.bubble < 0:
                pose = replace(pose, mouth=self._syllable(now), bubble=int(now * 3) % 3)
            if self.items and not pose.bed:                  # whatever he's wearing
                pose = self._wear(pose)

        self._fit_monitor()
        if pose is None or self.ghost and game_pose is None:
            if not self._withdrawn:
                self.win.withdraw()
                self._withdrawn = True
        else:
            self._show_pose(pose, self.face_left != flip)
            extra = getattr(self, "extra_lift", 0.0) if self.state == "parkour" else 0.0     # pogo hops
            self.win.geometry(f"+{int(self.x - self.cw / 2)}+{int(self.y - self.ch - lift * self.px - extra)}")
            if self._withdrawn:
                self.win.deiconify()
                self._withdrawn = False

    def _walk_cuts_anim(self, px, py) -> bool:
        """Follow mode: walking may interrupt idle animations (not tricks or reactions)."""
        if self.anim_name not in _WALK_CUTS or self.hover:
            return False
        side = -1 if self.x < px else 1
        if math.hypot(px + side * 15 * self.px - self.x, py + 18 * self.px - self.y) > 8:
            self.state = "walk"
            return True
        return False

    def _hover_pose(self, now, px, talking) -> Pose:
        self.mouse_moved = now                               # no dozing off while being petted
        phase = (now - self.hover_since) % 2.4
        mark = f"heart{min(2, int(phase / 0.3))}" if phase < 0.9 else ""    # a heart floats up every 2.4 s
        self.face_left = px < self.x
        if talking:
            return P(mouth=self._syllable(now), cheeks=True, eyes="up", bubble=int(now * 3) % 3)
        return P(eyes="closed" if self._blink(now) else "up", cheeks=True, mouth="smile",
                 dy=1 if (now % 1.0) < 0.5 else 0, mark=mark)

    def _follow_pose(self, now, px, py, talking) -> Pose:
        """The original behaviour: walk after the cursor, idle, doze off, enjoy being hovered."""
        if self.hover and self.state in ("idle", "walk", "hover", "parkour"):
            self.state = "hover"
        if self.state == "hover" and not self.hover:
            self.state = "idle"
            self.next_idle = now + random.uniform(3, 8)
        if self.state == "parkour":
            self.state = "idle"
        if self.state == "hover":
            return self._hover_pose(now, px, talking)
        if self.state == "sleep":
            return P(legs="sit", eyes="closed", zzz=int(now * 1.2) % 3, dy=int(now * 0.6) % 2)

        side = -1 if self.x < px else 1                     # stand beside the cursor
        tx, ty = px + side * 15 * self.px, py + 18 * self.px
        dx, dy = tx - self.x, ty - self.y
        dist = math.hypot(dx, dy)
        if dist > 8 and self.state in ("idle", "walk"):
            self.state = "walk"
        if self.state == "walk":
            if dist <= 3:
                self.state = "idle"
                self.next_idle = now + random.uniform(4, 12)
            else:
                speed = min(max(2.5, dist / 16), 16) * self.px / 3
                step = min(speed, dist)
                self.x += dx / dist * step
                self.y += dy / dist * step
                self.face_left = dx < 0
                self.step += step / (4.0 * self.px / 3)
                i = int(self.step) % 4
                return P(legs=f"w{i}", arm=("fwd", "down", "back", "down")[i], dy=-1 if i % 2 else 0)

        if not (self.music is not None and self.music.playing):
            self.face_left = px < self.x
        if talking:
            return self._rest_pose(now, True)
        if self.music is not None and self.music.playing:
            self.mouse_moved = now                           # no dozing off while the music's on
        if now - self.mouse_moved > SLEEP_AFTER:
            self._play(IDLES["yawn"] + SIT_DOWN, now, "falling asleep")
            return P()
        return self._rest_pose(now, False)
