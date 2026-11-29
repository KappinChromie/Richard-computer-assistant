"""Desktop-buddy games. Everything runs on the GUI thread inside the buddy's own windows,
so Richard's voice assistant keeps working normally while a game is on.

  ParkourChallenge   drag 3 flags anywhere, press Ready, Richard parkours to collect them (timed)
  HideAndSeek        Richard hides in a desktop file (Windows) or behind one of your windows
                     (Linux); open the file / move the window to find him (timed), with decoy peeks
  Tag, Catch, ObstacleCourse, WhackARichard, TreasureHunt: see each class.
See-through windows come from richard/overlay.py, so all of this works on Windows and Linux.
"""
import random
import threading
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageTk

from . import overlay, world
from .paths import IS_WINDOWS
from .sprites import Pose

KEY_HEX, KEY_RGB = overlay.KEY_HEX, overlay.KEY_RGB
P = Pose


def _fmt(sec: float) -> str:
    m, s = divmod(sec, 60)
    return f"{int(m)}:{s:04.1f}"


def _say(text: str):
    """Speak without blocking the GUI thread (Richard's voice, if he's running)."""
    from .tools import say
    threading.Thread(target=say, args=(text,), daemon=True).start()


def _monitor_at(x, y):
    return world.monitor_at(x, y)


# ------------------------------------------------------------------ little windows
class Banner:
    """A small floating label (timer, results)."""
    def __init__(self, root, text, x, y, size=13):
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.93)
        self.lbl = tk.Label(self.win, text=text, font=("Segoe UI Semibold", size), fg="#ffffff", bg="#1e2430",
                            padx=14, pady=6)
        self.lbl.pack()
        self.cx, self.y = x, y
        self._place()

    def _place(self):
        self.win.update_idletasks()
        self.win.geometry(f"+{int(self.cx - self.win.winfo_width() / 2)}+{int(self.y)}")

    def set(self, text):
        if self.lbl.cget("text") != text:
            self.lbl.config(text=text)
            self._place()

    def close_after(self, ms):
        self.win.after(ms, self.destroy)

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


def _flag_image(color, number, px):
    img = Image.new("RGBA", (16, 30), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((1, 1, 2, 29), fill=(120, 124, 132))          # pole
    d.rectangle((1, 0, 2, 0), fill=(224, 180, 60))            # gold tip
    d.polygon([(3, 2), (15, 6), (3, 11)], fill=color)         # pennant
    digits = {1: ["X.", "X.", "X."], 2: ["XX", ".X", "XX"], 3: ["XX", "XX", "XX"]}[number]
    for j, row in enumerate(digits):
        for i, ch in enumerate(row):
            if ch == "X":
                img.putpixel((6 + i, 5 + j), (255, 255, 255, 255))
    d.ellipse((0, 28, 4, 29), fill=(40, 40, 44))               # base
    flat = Image.new("RGB", img.size, KEY_RGB)
    flat.paste(img, mask=img.getchannel("A"))
    return flat.resize((16 * px, 30 * px), Image.NEAREST)


class Flag:
    """A draggable flag. Its 'spot' is the bottom of the pole; it drops onto the surface below."""
    COLORS = {1: (220, 50, 60), 2: (50, 120, 230), 3: (235, 170, 30)}

    def __init__(self, root, number, x, y, px):
        self.number, self.px = number, px
        self.win = overlay.make(root)
        flat = _flag_image(self.COLORS[number], number, px)
        self.img = ImageTk.PhotoImage(flat)
        self.w, self.h = 16 * px, 30 * px
        c = overlay.canvas(self.win, self.w, self.h, cursor="fleur")
        c.create_image(0, 0, anchor="nw", image=self.img)
        self.win.bind("<ButtonPress-1>", self._press)
        self.win.bind("<B1-Motion>", self._drag)
        self.win.bind("<ButtonRelease-1>", self._release)
        overlay.shape_image(self.win, flat)
        self.x, self.y = float(x), float(y)                    # pole bottom
        self.draggable = True
        self.dragging = False
        self.fall_to = None
        self.vy = 0.0
        self._move()
        overlay.show(self.win)

    def _move(self):
        self.win.geometry(f"+{int(self.x - 2 * self.px)}+{int(self.y - self.h)}")

    def _press(self, e):
        if self.draggable:
            self.dragging, self.grab = True, (e.x_root - self.x, e.y_root - self.y)

    def _drag(self, e):
        if self.dragging:
            self.x, self.y = e.x_root - self.grab[0], e.y_root - self.grab[1]
            self.fall_to = None
            self._move()

    def _release(self, e):
        if self.dragging:
            self.dragging = False
            self.drop()

    def drop(self, w=None):
        """Let it fall onto the surface below it."""
        if w is None:
            from .parkour import World
            w = World.scan(self.px / 3)
        below = w.platform_below(self.x, self.y)
        self.fall_to, self.vy = (below[1] if below else self.y), 0.0

    def tick(self):
        if self.fall_to is not None and not self.dragging:
            if self.y < self.fall_to:
                self.vy += 2600 / 30
                self.y = min(self.fall_to, self.y + self.vy / 30)
                self._move()
            else:
                self.fall_to = None

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


class ReadyPanel:
    def __init__(self, root, cx, y, on_ready):
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        f = tk.Frame(self.win, bg="#1e2430", padx=16, pady=12)
        f.pack()
        tk.Label(f, text="Parkour challenge", font=("Segoe UI Semibold", 14), fg="white", bg="#1e2430").pack()
        tk.Label(f, text="Drag the 3 flags anywhere on your screen,\nthen press Ready!", font=("Segoe UI", 10),
                 fg="#c8d0dc", bg="#1e2430", justify="center").pack(pady=(4, 10))
        tk.Button(f, text="Ready!", font=("Segoe UI Semibold", 12), bg="#3ccf6e", fg="#10351f",
                  activebackground="#5fe08a", relief="flat", padx=24, pady=4, cursor="hand2",
                  command=on_ready).pack()
        self.win.update_idletasks()
        self.win.geometry(f"+{int(cx - self.win.winfo_width() / 2)}+{int(y)}")

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ------------------------------------------------------------------ games
class ParkourChallenge:
    name = "parkour challenge"
    uses_runner = True

    def __init__(self, pet):
        self.pet, self.root = pet, pet.root
        self.prev_mode = pet.mode
        self.state = "setup"
        self.got = 0                                        # flags really collected
        self.timer = None
        self.result = None
        mon = _monitor_at(pet.x, pet.y - 10)
        cx, cy = (mon.l + mon.r) / 2, (mon.t + mon.work_b) / 2
        px = pet.px
        self.flags = [Flag(self.root, n, cx + (n - 2) * 140 * px / 3, cy - 80 * px / 3, px) for n in (1, 2, 3)]
        from .parkour import World
        w = World.scan(px / 3)
        for f in self.flags:
            f.drop(w)
        self.panel = ReadyPanel(self.root, cx, mon.work_b - 190 * px / 3, self.ready)
        self.mon = mon
        pet.runner.hold = True
        pet.runner.start()

    def ready(self):
        if self.state != "setup":
            return
        self.panel.destroy()
        for f in self.flags:
            f.draggable = False
        self.state, self.t0 = "running", time.monotonic()
        self.timer = Banner(self.root, "0:00.0", (self.mon.l + self.mon.r) / 2, self.mon.t + 20)
        self.pet.runner.hold = False
        self._next()

    def _next(self):
        left = [f for f in self.flags if f.win.winfo_exists() and getattr(f, "tries", 0) < 3]
        if not left:
            return self._finish()
        f = min(left, key=lambda f: abs(f.x - self.pet.x) + abs(f.y - self.pet.y))   # nearest first
        self.target = f
        self.pet.runner.go_to(f.x, f.y, on_arrive=self._got)

    def _touching(self, f) -> bool:
        """Is Richard really touching the flag - on screen, not just on paper? Compares where both
        windows actually are, and his body (not the empty space around him) against the flag."""
        try:
            p, w = self.pet.win, f.win
            px, py, pw, ph = p.winfo_rootx(), p.winfo_rooty(), p.winfo_width(), p.winfo_height()
            fx, fy, fw, fh = w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height()
        except tk.TclError:
            return False
        bl, br, bt, bb = px + pw * 0.25, px + pw * 0.75, py + ph * 0.25, py + ph
        near = abs(f.x - self.pet.x) < 40 * self.pet.px / 3 and abs(f.y - self.pet.y) < 30 * self.pet.px / 3
        return near and bl < fx + fw and fx < br and bt < fy + fh and fy < bb

    def _got(self):
        f = self.target
        if self._touching(f):
            f.destroy()
            self.flags.remove(f)
            self.got += 1
        else:                                               # didn't actually reach it: try again (3 times)
            f.tries = getattr(f, "tries", 0) + 1
            import logging
            logging.getLogger("richard.games").info(
                "flag %d not reached (try %d): flag at %d,%d, Richard at %d,%d", f.number, f.tries, f.x, f.y,
                self.pet.x, self.pet.y)
        self._next()

    def _finish(self):
        elapsed = time.monotonic() - self.t0
        self.state = "done"
        if self.got < 3:
            self.timer.set(f"Richard got {self.got} of 3 flags ({3 - self.got} out of reach) in {_fmt(elapsed)}")
            self.timer.close_after(8000)
            for f in self.flags:
                f.destroy()
            self.flags = []
            self.root.after(8000, lambda: self.pet.end_game(self))
            return
        self.timer.set(f"Richard got all 3 flags in {_fmt(elapsed)}!")
        self.timer.close_after(8000)
        from .pet import TRICKS
        self.pet._play(TRICKS["spin"], time.monotonic(), "spin")
        self.root.after(8000, lambda: self.pet.end_game(self))

    def tick(self, now):
        for f in self.flags:
            f.tick()
        if self.state == "running":
            self.timer.set(_fmt(now - self.t0))
        return None

    def on_double_click(self, x, y):
        return False

    def stop(self, quitting=False):
        for f in self.flags:
            f.destroy()
        self.flags = []
        self.panel.destroy()
        if self.timer and (quitting or self.state != "done"):
            self.timer.destroy()
        self.pet.runner.hold = False


class HideAndSeek:
    name = "hide and seek"
    uses_runner = False

    def __init__(self, pet):
        self.pet, self.root = pet, pet.root
        self.prev_mode = pet.mode
        icons = world.desktop_icons(0)
        self.behind = None                                 # Linux: the window he hides behind
        if icons:
            self.spot = random.choice(icons)
            self.stem = Path(self.spot.name).stem.lower().strip()
        elif IS_WINDOWS:
            raise RuntimeError("There are no files on your desktop for me to hide in.")
        else:
            # Linux desktops don't share where their icons are, so he hides behind a window
            wins = [w for w in world.windows() if w.r - w.l > 200 and w.b - w.t > 150]
            if not wins:
                raise RuntimeError("Open a window or two first, so I have somewhere to hide!")
            self.behind = random.choice(wins)
            b = self.behind
            self.spot = world.Icon(b.title or "a window", b.l, b.t, b.r, b.b)
            self.stem = ""
        self.state = "poof"
        self.t_state = time.monotonic()
        self.peek = None
        self.next_peek = time.monotonic() + random.uniform(6, 11)
        self.banner = None
        self.last_check = 0.0
        self.known = {w["hwnd"]: w["title"] for w in self._wins()} if self.behind is None else {}
        pet.runner.stop()

    def _wins(self):
        from .winutil import app_windows
        return app_windows()

    def _icon_now(self):
        for i in world.desktop_icons(2.0):
            if i.name == self.spot.name:
                return i
        return self.spot

    # -- found?
    def on_double_click(self, x, y):
        if self.state != "hidden" or self.behind is not None:
            return False
        i = self._icon_now()
        if i.l <= x <= i.r and i.t <= y <= i.b:
            self._found()
            return True
        return False

    def _check_opened(self, now):
        """A new window (or a changed title) mentioning the file's name = he's been found.
        Linux: the window he's behind was moved, minimized or closed = found."""
        if now - self.last_check < 0.4:
            return
        self.last_check = now
        if self.behind is not None:
            b, rc = self.behind, world.alive_rect(self.behind.hwnd)
            if rc is None or abs(rc[0] - b.l) + abs(rc[1] - b.t) > 40:
                self._found()
            return
        if len(self.stem) < 2:
            return
        for w in self._wins():
            if self.known.get(w["hwnd"]) != w["title"] and self.stem in w["title"].lower():
                self._found()
                return
            self.known[w["hwnd"]] = w["title"]

    def _found(self, quitting=False):
        self.found_after = time.monotonic() - self.t_hidden if self.state == "hidden" else 0
        self.state, self.t_state = ("reveal" if quitting else "found"), time.monotonic()
        self.peek = None
        i = self._icon_now()
        self.pos = ((i.l + i.r) / 2, i.t + (i.b - i.t) * 0.55)
        self.pet.ghost = False
        mon = _monitor_at(*self.pos)
        if quitting:
            where = "behind" if self.behind is not None else "in"
            text = f"I was hiding {where} \"{self.spot.name}\"!"
        else:
            text = f"You found me in {_fmt(self.found_after)}!"
            _say("You found me!")
        self.banner = Banner(self.root, text, min(max(self.pos[0], mon.l + 160), mon.r - 160),
                             max(mon.t + 10, i.t - 150 * self.pet.px / 3))
        self.banner.close_after(6000)
        self.root.after(6500 if not quitting else 3500, lambda: self.pet.end_game(self))

    # -- per frame
    def tick(self, now):
        pet, px = self.pet, self.pet.px
        if self.state == "poof":                           # little hop, then vanish
            t = now - self.t_state
            if t < 0.5:
                return P(eyes="wide", mark="!", legs="crouch" if t < 0.15 else "stand")
            pet.ghost = True
            self.state, self.t_hidden = "hidden", now
            mon = _monitor_at(pet.x, pet.y)
            text = ("I'm hiding behind one of your windows... move it out of the way to find me!"
                    if self.behind is not None else "I'm hiding in one of your desktop files... open it to find me!")
            b = Banner(self.root, text, (mon.l + mon.r) / 2, mon.t + 20, size=11)
            b.close_after(4500)
            return None
        if self.state == "hidden":
            self._check_opened(now)
            if self.state != "hidden":
                return None
            if self.peek is None and now >= self.next_peek:
                self._start_peek(now)
            if self.peek:
                return self._peek_pose(now)
            pet.ghost = True
            return None
        if self.state in ("found", "reveal"):              # pop out of the file
            t = now - self.t_state
            cx, cy = self.pos
            rows = min(36, int(8 + t / 0.35 * 28))
            pet.x, pet.y = cx, cy - rows * px + 36 * px
            if rows < 36:
                return P(clip=rows, eyes="wide", mark="!")
            pet.y = cy
            if self.state == "found" and t < 2.5:
                return P(arm="stretch", mouth="wide")          # ta-da!
            return P(mouth="smile", eyes="closed" if int(t * 2) % 7 == 0 else "open")   # stay put until the game ends
        return None

    def _start_peek(self, now):
        if self.behind is not None:                        # peek over the top of other windows
            wins = world.windows()
            others = [world.Icon(w.title, w.l + 40, w.t, w.r - 40, w.t + 60) for i, w in enumerate(wins)
                      if w.hwnd != self.behind.hwnd and w.r - w.l > 160
                      and not any(a.l < w.r and w.l < a.r and a.t <= w.t < a.b for a in wins[:i])]
        else:
            others = [i for i in world.uncovered(world.desktop_icons(1.0), world.windows())
                      if i.name != self.spot.name]
        self.next_peek = now + random.uniform(5, 12)
        if not others:                                     # desktop is covered: no point peeking
            return
        self.peek = (random.choice(others), now, random.random() < 0.45, random.random() < 0.5)

    def _peek_pose(self, now):
        icon, t0, wave, left = self.peek
        t, px = now - t0, self.pet.px
        total = 2.6
        if t > total:
            self.peek = None
            self.pet.ghost = True
            return None
        top = 18 if wave else 15                           # how much of him shows at full peek
        if t < 0.45:
            rows = 4 + (top - 4) * t / 0.45
        elif t > total - 0.45:
            rows = 4 + (top - 4) * (total - t) / 0.45
        else:
            rows = top
        rows = int(rows)
        self.pet.ghost = False
        self.pet.face_left = left
        cx = (icon.l + icon.r) / 2 + (-12 if left else 12) * px / 3
        # put the cut line on the icon's top edge, so he looks like he's behind it
        self.pet.x, self.pet.y = cx, icon.t + 4 - rows * px + 36 * px
        if wave and 0.45 < t < total - 0.45:
            return P(clip=rows, arm="wave1" if int(t * 5) % 2 else "wave2", mouth="open")
        return P(clip=rows, eyes="up" if 0.8 < t < 1.6 else "open")

    def stop(self, quitting=False):
        if quitting and self.state == "hidden":
            self._found(quitting=True)
            return False                                    # ends itself after the reveal
        if self.banner and quitting:
            self.banner.destroy()
        self.pet.ghost = False
        return True


# ======================================================================= more games
def _sprite_window(root, img: Image.Image, px: int):
    """A small see-through, click-through window showing a pixel-art image."""
    flat = Image.new("RGB", img.size, KEY_RGB)
    flat.paste(img, mask=img.getchannel("A"))
    flat = flat.resize((img.width * px, img.height * px), Image.NEAREST)
    win = overlay.make(root, click_through=True)
    photo = ImageTk.PhotoImage(flat)
    c = overlay.canvas(win, flat.width, flat.height)
    c.create_image(0, 0, anchor="nw", image=photo)
    c.photo = photo
    overlay.shape_image(win, flat)
    win.geometry("+-32000+-32000")                      # the caller moves it into place
    overlay.show(win)
    return win, flat.width, flat.height


def _goodie(kind: str) -> Image.Image:
    """10x10 pixel goodies for the catch game."""
    img = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if kind == "apple":
        d.ellipse((1, 2, 8, 9), fill=(214, 40, 48)); d.point([(3, 4), (3, 5)], fill=(255, 150, 150))
        d.line((5, 0, 5, 2), fill=(96, 60, 30)); d.point([(6, 1), (7, 1)], fill=(70, 170, 70))
    elif kind == "pear":
        d.ellipse((2, 4, 8, 9), fill=(150, 200, 60)); d.ellipse((3, 1, 6, 5), fill=(150, 200, 60))
        d.line((5, 0, 5, 1), fill=(96, 60, 30))
    elif kind == "coin":
        d.ellipse((1, 1, 8, 8), fill=(240, 190, 40), outline=(180, 120, 20)); d.line((4, 3, 4, 6), fill=(255, 240, 160))
    else:  # star
        d.polygon([(5, 0), (6, 3), (9, 3), (7, 5), (8, 9), (5, 7), (2, 9), (3, 5), (0, 3), (4, 3)], fill=(255, 220, 60))
    return img


VALUES = {"apple": 1, "pear": 1, "coin": 3, "star": 5}


class _Game:
    uses_runner = False
    own_held = False
    name = "game"

    def on_double_click(self, x, y):
        return False

    def _end_after(self, ms):
        self.root.after(ms, lambda: self.pet.end_game(self))


class Tag(_Game):
    """Richard is "it" and chases your cursor; he speeds up over time. How long can you last?"""
    name = "tag"

    def __init__(self, pet):
        self.pet, self.root = pet, pet.root
        self.prev_mode = pet.mode
        pet.runner.stop()
        self.state, self.t0 = "countdown", time.monotonic()
        mon = _monitor_at(pet.x, pet.y)
        self.banner = Banner(self.root, "Tag! I'm it... get ready: 3", (mon.l + mon.r) / 2, mon.t + 20)
        _say("Tag! I'm it. Run!")

    def tick(self, now):
        pet, px = self.pet, self.pet.px
        t = now - self.t0
        if self.state == "countdown":
            self.banner.set(f"Tag! I'm it... get ready: {3 - int(t)}" if t < 3 else "Run!")
            if t >= 3:
                self.state, self.t0 = "chase", now
            return P(arm="gesture1" if int(t * 3) % 2 else "gesture2", mouth="smile")
        if self.state == "chase":
            cx, cy = overlay.pointer(self.root)
            tx, ty = cx, cy + 18 * px                           # his hands at your cursor
            dx, dy = tx - pet.x, ty - pet.y
            dist = max(1.0, (dx * dx + dy * dy) ** 0.5)
            speed = min(1300.0, 230.0 + 55.0 * t) * px / 3 / 30
            pet.x += dx / dist * min(speed, dist)
            pet.y += dy / dist * min(speed, dist)
            pet.face_left = dx < 0
            self.banner.set(f"Tag! You've lasted {_fmt(t)}")
            if abs(cx - pet.x) < 14 * px and abs(cy - (pet.y - 18 * px)) < 18 * px:
                self.state, self.t_end, self.lasted = "caught", now, t
                self.banner.set(f"Tag! You lasted {_fmt(t)}!")
                self.banner.close_after(6000)
                _say("Tag, you're it!")
                self._end_after(6000)
            i = int(now * 12) % 4
            return P(legs=f"w{i}", arm="fwd", mouth="wide", eyes="wide", air=abs(dy) > abs(dx))
        i = int((now - self.t_end) * 5) % 2                     # caught you: little victory dance
        return P(legs="w0" if i else "w2", arm="stretch", mouth="smile")

    def stop(self, quitting=False):
        if quitting or self.state != "caught":
            self.banner.destroy()


class Catch(_Game):
    """Goodies fall from the top of the screen; drag Richard (holding a basket) to catch them."""
    name = "catch"
    own_held = True
    LENGTH = 60

    def __init__(self, pet):
        self.pet, self.root = pet, pet.root
        self.prev_mode = pet.mode
        pet.runner.stop()
        self.mon = mon = _monitor_at(pet.x, pet.y)
        pet.x, pet.y = (mon.l + mon.r) / 2, mon.work_b - 20 * pet.px / 3
        pet.state = "game"
        self.items, self.score, self.caught_flash = [], 0, 0.0
        self.t0 = time.monotonic() + 2.0
        self.next_spawn = self.t0
        self.done = False
        self.banner = Banner(self.root, "Catch! Drag me under the falling goodies (60 s)", (mon.l + mon.r) / 2, mon.t + 20)
        _say("Catch! Drag me around to catch the goodies.")

    def tick(self, now):
        pet, px, mon = self.pet, self.pet.px, self.mon
        if not self.done and now >= self.t0:
            left = self.LENGTH - (now - self.t0)
            self.banner.set(f"Score: {self.score}    Time left: {max(0, int(left)) + 1}s")
            if now >= self.next_spawn:
                kind = random.choices(["apple", "pear", "coin", "star"], [5, 4, 2, 1])[0]
                win, w, h = _sprite_window(self.root, _goodie(kind), px)
                x = random.uniform(mon.l + 40, mon.r - 40)
                speed = random.uniform(180, 300) * (1 + (now - self.t0) / 60) * px / 3
                self.items.append([win, x, mon.t - h, w, h, speed, kind])
                self.next_spawn = now + max(0.35, 0.9 - (now - self.t0) / 100)
                pet.win.lift()
            # basket = top of his frame, across his middle
            bl, br = pet.x - 15 * px, pet.x + 15 * px
            bt = pet.y - pet.ch + 0 * px
            bb = bt + 8 * px
            for it in list(self.items):
                win, x, y, w, h, speed, kind = it
                y += speed / 30
                it[2] = y
                cx, cy = x, y + h / 2
                if bl <= cx <= br and bt <= cy <= bb:
                    self.score += VALUES[kind]
                    self.caught_flash = now
                    win.destroy()
                    self.items.remove(it)
                elif y > mon.b:
                    win.destroy()
                    self.items.remove(it)
                else:
                    win.geometry(f"+{int(x - w / 2)}+{int(y)}")
            if left <= 0:
                self.done = True
                for it in self.items:
                    it[0].destroy()
                self.items = []
                self.banner.set(f"Time! You scored {self.score} points!")
                self.banner.close_after(6000)
                _say(f"Time's up! You scored {self.score} points.")
                self._end_after(6000)
        held = pet.state in ("held", "dragged")
        happy = now - self.caught_flash < 0.4
        return P(basket=True, arm="stretch", legs="dangle" if held else "stand", air=held,
                 mouth="wide" if happy else "smile", eyes="wide" if happy else "up")

    def stop(self, quitting=False):
        for it in self.items:
            it[0].destroy()
        self.items = []
        if quitting or not self.done:
            self.banner.destroy()


class ObstacleCourse(_Game):
    """Draw platforms and walls with the mouse, press Ready, and Richard runs your course."""
    name = "obstacle course"
    uses_runner = True

    def __init__(self, pet):
        from .parkour import Plat, Wall, World  # noqa: F401
        self.pet, self.root = pet, pet.root
        self.prev_mode = pet.mode
        self.mon = mon = _monitor_at(pet.x, pet.y)
        W, H = mon.r - mon.l, mon.b - mon.t
        self.lines = []                                       # (kind, a, b, pos, canvas_item)
        # lines layer: see-through and click-through, stays visible during the run
        self.layer = overlay.make(self.root, click_through=True)
        self.layer.geometry(f"{W}x{H}+{mon.l}+{mon.t}")
        self.lc = overlay.canvas(self.layer, W, H)
        overlay.show(self.layer)
        # drawing surface: a faint tint that catches the mouse while you draw
        self.pad = tk.Toplevel(self.root)
        self.pad.overrideredirect(True)
        self.pad.attributes("-topmost", True)
        self.pad.attributes("-alpha", 0.22)
        self.pad.geometry(f"{W}x{H}+{mon.l}+{mon.t}")
        pc = tk.Canvas(self.pad, width=W, height=H, bg="#0a1830", highlightthickness=0, cursor="crosshair")
        pc.pack()
        pc.bind("<ButtonPress-1>", self._press)
        pc.bind("<B1-Motion>", self._drag)
        pc.bind("<ButtonRelease-1>", self._release)
        self.layer.lift()
        self.preview = None
        self.panel = tk.Toplevel(self.root)
        self.panel.overrideredirect(True)
        self.panel.attributes("-topmost", True)
        f = tk.Frame(self.panel, bg="#1e2430", padx=14, pady=10)
        f.pack()
        tk.Label(f, text="Obstacle course", font=("Segoe UI Semibold", 14), fg="white", bg="#1e2430").pack()
        tk.Label(f, text="Drag to draw platforms (sideways lines)\nand walls (up-down lines). Then press Ready!",
                 font=("Segoe UI", 10), fg="#c8d0dc", bg="#1e2430", justify="center").pack(pady=(4, 8))
        row = tk.Frame(f, bg="#1e2430")
        row.pack()
        tk.Button(row, text="Undo", font=("Segoe UI", 10), relief="flat", padx=10, command=self._undo).pack(side="left", padx=4)
        tk.Button(row, text="Ready!", font=("Segoe UI Semibold", 12), bg="#3ccf6e", fg="#10351f", relief="flat",
                  padx=20, command=self.ready).pack(side="left", padx=4)
        self.panel.update_idletasks()
        self.panel.geometry(f"+{int((mon.l + mon.r) / 2 - self.panel.winfo_width() / 2)}+{mon.t + 20}")
        self.state = "drawing"
        self.timer = None
        pet.runner.hold = True
        pet.runner.start()
        pet.win.lift()

    # -- drawing
    def _press(self, e):
        self.start = (e.x, e.y)

    def _drag(self, e):
        if self.preview:
            self.lc.delete(self.preview)
        self.preview = self.lc.create_line(*self.start, e.x, e.y, fill="#ffd34a", width=3, dash=(6, 4))
        overlay.shape_canvas(self.layer, self.lc)

    def _release(self, e):
        if self.preview:
            self.lc.delete(self.preview)
            self.preview = None
            overlay.shape_canvas(self.layer, self.lc)
        (x0, y0), (x1, y1) = self.start, (e.x, e.y)
        px = self.pet.px
        if abs(x1 - x0) >= abs(y1 - y0):                       # sideways = platform
            a, b, y = min(x0, x1), max(x0, x1), (y0 + y1) / 2
            if b - a < 40:
                return
            item = self.lc.create_rectangle(a, y, b, y + 2 * px, fill="#a8743f", outline="#3b2410", width=2)
            self.lines.append(("plat", a, b, y, item))
            overlay.shape_canvas(self.layer, self.lc)
        else:                                                  # up-down = wall
            a, b, x = min(y0, y1), max(y0, y1), (x0 + x1) / 2
            if b - a < 40:
                return
            item = self.lc.create_rectangle(x - px, a, x + px, b, fill="#8a90a0", outline="#2a2e36", width=2)
            self.lines.append(("wall", a, b, x, item))
        overlay.shape_canvas(self.layer, self.lc)

    def _undo(self):
        if self.lines and self.state == "drawing":
            self.lc.delete(self.lines.pop()[4])
            overlay.shape_canvas(self.layer, self.lc)

    # -- running
    def ready(self):
        from .parkour import Plat, Wall, World
        if self.state != "drawing" or not any(l[0] == "plat" for l in self.lines):
            return
        self.pad.destroy()
        self.panel.destroy()
        ml, mt = self.mon.l, self.mon.t
        plats = [Plat(a + ml, b + ml, y + mt, None, "course") for kind, a, b, y, _ in self.lines if kind == "plat"]
        walls = []
        for kind, a, b, x, _ in self.lines:
            if kind == "wall":
                for face in (-1, 1):
                    walls.append(Wall(x + ml, a + mt, b + mt, face, None, "course"))
        self.pet.runner.world_fn = lambda k: World.custom(k, plats, walls)
        self.checkpoints = [((p.x1 + p.x2) / 2, p.y, item) for p, (kind, a, b, y, item) in
                            zip(plats, [l for l in self.lines if l[0] == "plat"])]
        self.state, self.t0 = "running", time.monotonic()
        self.timer = Banner(self.root, "0:00.0", (self.mon.l + self.mon.r) / 2, self.mon.t + 20)
        self.pet.runner.hold = False
        self._next()

    def _next(self):
        if not self.checkpoints:
            return self._finish()
        x, y, item = self.checkpoints[0]
        self.pet.runner.go_to(x, y, on_arrive=self._reached)

    def _reached(self):
        if self.checkpoints:
            self.lc.itemconfig(self.checkpoints.pop(0)[2], fill="#3ccf6e")     # checkpoint lights up green
        self._next()

    def _finish(self):
        t = time.monotonic() - self.t0
        self.state = "done"
        self.timer.set(f"Course complete in {_fmt(t)}!")
        self.timer.close_after(7000)
        from .pet import TRICKS
        self.pet._play(TRICKS["flip"], time.monotonic(), "flip")
        self._end_after(7000)

    def tick(self, now):
        if self.state == "running":
            self.timer.set(_fmt(now - self.t0))
        return None

    def stop(self, quitting=False):
        self.pet.runner.world_fn = None
        self.pet.runner.hold = False
        for w in (self.pad, self.panel, self.layer):
            try:
                w.destroy()
            except tk.TclError:
                pass
        if self.timer and (quitting or self.state != "done"):
            self.timer.destroy()


class WhackARichard(_Game):
    """Richard pops up from behind icons, windows and the taskbar; click him before he ducks."""
    name = "whack-a-Richard"
    LENGTH = 40

    def __init__(self, pet):
        self.pet, self.root = pet, pet.root
        self.prev_mode = pet.mode
        pet.runner.stop()
        pet.ghost = True
        self.mon = mon = _monitor_at(pet.x, pet.y)
        self.score = self.misses = self.pops = 0
        self.up_time = 1.3
        self.pop = None
        self.t0 = time.monotonic() + 2.5
        self.next_pop = self.t0
        self.done = False
        self.banner = Banner(self.root, "Whack-a-Richard! Click me when I pop up!", (mon.l + mon.r) / 2, mon.t + 20)
        _say("Whack-a-Richard! Click me when I pop up.")

    def _spots(self):
        from .parkour import World
        w = World.scan(self.pet.px / 3, False)
        return [p for p in w.plats if p.x2 - p.x1 > 40 and p.kind in ("window", "icon", "floor")]

    def on_pet_click(self):
        if self.pop and not self.pop["hit"]:
            self.pop["hit"] = True
            self.pop["t_hit"] = time.monotonic()
            self.score += 1
            return True
        return bool(self.pop)

    def tick(self, now):
        pet, px = self.pet, self.pet.px
        if self.done:
            return None if pet.ghost else P(arm="stretch", mouth="smile")
        if now >= self.t0:
            left = self.LENGTH - (now - self.t0)
            self.banner.set(f"Whacks: {self.score}    Misses: {self.misses}    {max(0, int(left)) + 1}s left")
            if left <= 0 and not self.pop:
                return self._finish()
        if self.pop is None:
            pet.ghost = True
            if now >= self.next_pop and now >= self.t0:
                p = random.choice(self._spots() or [None])
                if p is None:
                    return None
                x = random.uniform(p.x1 + 20, p.x2 - 20)
                self.pop = {"x": x, "edge": p.y, "t": now, "hit": False, "left": random.random() < 0.5}
            return None
        pop = self.pop
        t = now - pop["t"]
        rise = 0.16
        total = rise * 2 + self.up_time
        if pop["hit"]:                                         # bonk! stars, then duck fast
            th = now - pop["t_hit"]
            rows = max(4, int(22 - th / 0.35 * 18))
            pose = P(clip=rows, eyes="closed", mouth="o", mark="stars")
            if th > 0.35:
                self._end_pop(now)
                return None
        else:
            if t < rise:
                rows = int(4 + 18 * t / rise)
            elif t > total - rise:
                rows = int(4 + 18 * max(0, total - t) / rise)
            else:
                rows = 22
            pose = P(clip=max(4, rows), mouth="smile", eyes="open", arm="wave1" if int(t * 6) % 2 else "wave2")
            if t >= total:
                self.misses += 1
                self._end_pop(now)
                return None
        pet.ghost = False
        pet.face_left = pop["left"]
        pet.x, pet.y = pop["x"], pop["edge"] + 2 - rows * px + 36 * px
        return pose

    def _end_pop(self, now):
        self.pop = None
        self.pops += 1
        if self.pops % 5 == 0:                                 # every 5 pops: faster
            self.up_time = max(0.45, self.up_time * 0.82)
        self.next_pop = now + random.uniform(0.25, 0.9)
        self.pet.ghost = True

    def _finish(self):
        self.done = True
        self.banner.set(f"Time! You whacked me {self.score} times ({self.misses} got away)")
        self.banner.close_after(6000)
        _say(f"Ow! You got me {self.score} times.")
        mon = self.mon
        self.pet.ghost = False
        self.pet.x, self.pet.y = (mon.l + mon.r) / 2, mon.work_b
        self._end_after(6000)
        return P(arm="stretch", mouth="smile")

    def stop(self, quitting=False):
        self.pet.ghost = False
        if quitting or not self.done:
            self.banner.destroy()


class TreasureHunt(_Game):
    """A coin is hidden somewhere on screen. Richard says warmer/colder as you move; click to dig."""
    name = "treasure hunt"

    def __init__(self, pet):
        self.pet, self.root = pet, pet.root
        self.prev_mode = pet.mode
        pet.runner.stop()
        pet.state = "idle"
        mons = world.monitors()
        m = random.choice(mons)
        self.spot = (random.uniform(m.l + 80, m.r - 80), random.uniform(m.t + 80, m.work_b - 60))
        self.covers = []
        self.was_down = True
        # catch clicks so you don't click your apps (needs see-through windows; without a
        # compositor on Linux we just watch the mouse button instead)
        for mo in (mons if overlay.has_compositor() else []):
            c = tk.Toplevel(self.root)
            c.overrideredirect(True)
            c.attributes("-topmost", True)
            c.attributes("-alpha", 0.01)
            c.geometry(f"{mo.r - mo.l}x{mo.b - mo.t}+{mo.l}+{mo.t}")
            cv = tk.Canvas(c, bg="black", highlightthickness=0, cursor="crosshair")
            cv.pack(fill="both", expand=True)
            cv.bind("<ButtonPress-1>", lambda e: self.click(e.x_root, e.y_root))
            self.covers.append(c)
        pet.win.lift()
        self.t0 = time.monotonic()
        self.last_d, self.next_hint = None, 0.0
        self.hint = "Move your mouse around..."
        self.done = False
        self.hint_banner = Banner(self.root, self.hint, pet.x, pet.y - pet.ch - 40, size=11)
        mon = _monitor_at(pet.x, pet.y)
        self.title = Banner(self.root, "Treasure hunt! I'll tell you warmer or colder. Click to dig!",
                            (mon.l + mon.r) / 2, mon.t + 20, size=11)
        self.coin = None
        _say("Treasure hunt! I'll tell you if you're getting warmer or colder.")

    def _dist(self):
        cx, cy = overlay.pointer(self.root)
        return ((cx - self.spot[0]) ** 2 + (cy - self.spot[1]) ** 2) ** 0.5

    def click(self, x, y):
        if self.done:
            return
        if ((x - self.spot[0]) ** 2 + (y - self.spot[1]) ** 2) ** 0.5 < 45 * self.pet.px / 3:
            self._found()
        else:
            self.hint = "Nope! Keep looking..."
            self.next_hint = time.monotonic() + 0.9

    def _found(self):
        t = time.monotonic() - self.t0
        self.done = True
        for c in self.covers:
            c.destroy()
        self.covers = []
        win, w, h = _sprite_window(self.root, _goodie("coin"), self.pet.px * 2)
        win.geometry(f"+{int(self.spot[0] - w / 2)}+{int(self.spot[1] - h / 2)}")
        self.coin = win
        self.title.set(f"You found the treasure in {_fmt(t)}!")
        self.title.close_after(6000)
        self.hint_banner.destroy()
        _say("You found the treasure!")
        self.root.after(6000, lambda: (self.coin.destroy(), self.pet.end_game(self)))

    def tick(self, now):
        if self.done:
            return None
        if not self.covers:                                    # no click catchers: watch the button
            down = overlay.left_down()
            if down and not self.was_down:
                self.click(*overlay.pointer(self.root))
            self.was_down = down
            if self.done:
                return None
        d = self._dist()
        k = self.pet.px / 3
        if now >= self.next_hint:
            if d < 70 * k:
                self.hint = "Burning hot!!"
            elif d < 170 * k:
                self.hint = "Hot!"
            elif self.last_d is not None and d < self.last_d - 30 * k:
                self.hint = "Warmer..."
            elif self.last_d is not None and d > self.last_d + 30 * k:
                self.hint = "Colder..."
            if self.last_d is None or abs(d - self.last_d) > 30 * k:
                self.last_d = d
            self.next_hint = now + 0.5
        self.hint_banner.cx, self.hint_banner.y = self.pet.x, self.pet.y - self.pet.ch - 30
        self.hint_banner.set(self.hint)
        self.hint_banner._place()
        return None

    def stop(self, quitting=False):
        for c in self.covers:
            c.destroy()
        self.covers = []
        if not self.done:
            self.hint_banner.destroy()
            self.title.destroy()
