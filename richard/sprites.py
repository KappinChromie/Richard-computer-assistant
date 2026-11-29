"""Pixel-art frames for Richard's desktop buddy.

Every frame is drawn at 1x on a 32x36 grid and auto-outlined, then placed on a
36x36 square (so it can be rotated for flips), given a dithered shadow unless
he's in the air, and scaled up with nearest-neighbour so the pixels stay crisp.
"""
from dataclasses import dataclass

from PIL import Image, ImageOps

GW, GH = 32, 36          # drawing grid
SW, SH = 36, 36          # output frame (square, for rotation)
OFFX = 2                 # where the drawing grid sits inside the output frame


def _c(h: str) -> tuple:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)


SKIN, SKIN_SH = _c("f2c9a0"), _c("d9a57a")
HAIR, HAIR_HI = _c("4a3020"), _c("6e4a32")
COAT, COAT_HI, COAT_DK = _c("262a33"), _c("3a404c"), _c("1b1e25")
SHIRT, TIE, TIE_DK = _c("f4f4f4"), _c("d0263a"), _c("8e1424")
PANTS, PANTS_DK, SHOE = _c("323743"), _c("262a33"), _c("121214")
GLOVE, GLOVE_SH, GOLD = _c("ffffff"), _c("d6dbe3"), _c("e0b43c")
EYE, MOUTH, ZZZ = _c("1d1d22"), _c("7a2030"), _c("cfe3ff")
OUTLINE, SHADOW = _c("141418"), _c("202024")
CLEAR = (0, 0, 0, 0)


NOTE = _c("ffe08a")
BLUSH, HEART = _c("f08c98"), _c("e8466e")
BUBBLE, EYE_HI = _c("fafafa"), _c("fcfcfc")            # off-whites, so only gloves are pure GLOVE white
ROCKET, ROCKET_HI, NOZZLE = _c("c8322a"), _c("ff7a4a"), _c("8a8f99")
FLAME1, FLAME2, CLAW = _c("ff8c1e"), _c("ffdc50"), _c("b4bac4")
SKATE, SKATE_HI, WHEEL = _c("2f8fd8"), _c("7cc4f4"), _c("f2c23a")
SPRING, METAL, METAL_DK = _c("c9ced8"), _c("a4aab4"), _c("6c727c")
SPRING_HI = _c("5ad0ff")
PACK, PACK_HI = _c("5a6270"), _c("8a94a4")
UMB, UMB_HI, ROPE = _c("d0303c"), _c("f2f2f2"), _c("8a5a34")
GAUGE, GAUGE_LOW = _c("4cd06a"), _c("e04848")


@dataclass(frozen=True)
class Pose:
    legs: str = "stand"       # stand | w0..w3 | sit | tap | crouch | dangle | dangle_back | dangle_fwd
    dy: int = 0               # whole upper body up/down (breathing, bobbing, crouching)
    arm: str = "down"         # down | fwd | back | wave1 | wave2 | bow | watch | tie | tie2 | stretch
                              # | gesture1 | gesture2 | flail1 | flail2
    eyes: str = "open"        # open | closed | down | up | wide
    mouth: str = "closed"     # closed | open | yawn | o | wide | smile
    bow: int = 0              # 0..3 how far he bows
    zzz: int = -1             # -1 none, 0..2 sleep bubble frame
    note: int = -1            # -1 none, 0..2 floating music note (whistling)
    bubble: int = -1          # -1 none, 0..2 speech bubble with 1..3 dots (talking)
    mark: str = ""            # "" | "!" | "?" | "heart0".."heart2" (floating symbol)
    cheeks: bool = False      # blushing
    rot: int = 0              # 0 | 90 | 180 | 270 degrees clockwise (flips)
    air: bool = False         # off the ground: no shadow
    boots: str = ""           # "" | "rocket" | "skates" | "springs"
    claws: bool = False       # spike claws on the gloves
    pogo: bool = False        # riding a pogo stick
    hook: bool = False        # grappling hook coiled on his hip
    umbrella: str = ""        # "" | "closed" (held like a cane) | "open" (gliding)
    jetpack: bool = False
    fuel: int = -1            # jetpack gauge 0-5 (-1 = hidden)
    basket: bool = False      # holding a basket over his head (catch game)
    flame: int = -1           # -1 none, 0/1 rocket flame flicker
    clip: int = 0             # >0: only the top `clip` rows are drawn (peeking out from behind something)
    bed: str = ""             # "" | "awake" | "asleep": lying in his bed (chill mode)


class _Pen:
    def __init__(self, img):
        self.px = img.load()
        self.w, self.h = img.size

    def p(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[x, y] = c

    def r(self, x1, y1, x2, y2, c):
        for y in range(min(y1, y2), max(y1, y2) + 1):
            for x in range(min(x1, x2), max(x1, x2) + 1):
                self.p(x, y, c)

    def line(self, x1, y1, x2, y2, c, w=2):
        steps = max(abs(x2 - x1), abs(y2 - y1), 1)
        for i in range(steps + 1):
            x = round(x1 + (x2 - x1) * i / steps)
            y = round(y1 + (y2 - y1) * i / steps)
            self.r(x, y, x + w - 1, y, c)


_WALK = {"stand": (0, 0), "w0": (-2, 2), "w1": (0, 0), "w2": (2, -2), "w3": (0, 0)}


def draw(pose: Pose) -> Image.Image:
    """One frame at 1x, facing right, RGBA."""
    if pose.bed:
        return _draw_bed(pose)
    img = Image.new("RGBA", (GW, GH), CLEAR)
    d = _Pen(img)
    sit = pose.legs == "sit"
    base = 4 if sit else 0                      # sitting lowers everything above the hips
    b = pose.bow

    # ---- legs (shoe() draws normal shoes or rocket boots and remembers where the soles are)
    soles: list[tuple[int, int, int]] = []                      # (x1, x2, y) under each foot

    def shoe(x1, y1, x2, y2):
        if pose.boots == "rocket":
            d.r(x1, y1 - 1, x2, y2, ROCKET)                     # chunkier boot
            d.r(x1, y1 - 1, x2, y1 - 1, ROCKET_HI)              # stripe
            d.p(x1, y2, NOZZLE)                                  # heel nozzle
        elif pose.boots == "skates":
            d.r(x1, y1, x2, y2, SKATE)
            d.r(x1, y1, x2, y1, SKATE_HI)
            d.p(x1, y2 + 1, WHEEL); d.p(x2, y2 + 1, WHEEL)       # two little wheels
        elif pose.boots == "springs":
            d.r(x1, y1, x2, y2, SHOE)
            d.r(x1, y2 + 1, x2, y2 + 1, SPRING_HI)                # coil spring under the sole
            d.p(x1 + 1, y2 + 2, SPRING_HI)
            d.r(x1, y2 + 2, x1, y2 + 2, SPRING); d.r(x2, y2 + 2, x2, y2 + 2, SPRING)
        else:
            d.r(x1, y1, x2, y2, SHOE)
        soles.append((x1, x2, y2 + 1))

    if sit:
        d.r(12, 31, 21, 32, PANTS)              # legs stretched out in front
        d.r(12, 32, 21, 32, PANTS_DK)
        shoe(22, 29, 23, 32)                    # toes up
        d.p(22, 29, PANTS_DK)
    elif pose.legs == "crouch":                 # knees bent, ready to jump / just landed
        for hip, dx, col in ((13, -2, PANTS_DK), (16, 2, PANTS)):
            d.line(hip, 28, hip + dx, 31, col)
            shoe(hip + dx, 32, hip + dx + 2, 33)
    elif pose.legs == "jump":                   # knees tucked up mid-jump
        d.line(13, 26, 15, 29, PANTS_DK)
        shoe(14, 30, 16, 31)
        d.line(16, 26, 19, 28, PANTS)
        shoe(19, 29, 21, 30)
    elif pose.legs.startswith("dangle"):        # hanging in the air, toes pointing down
        dx = {"dangle": 0, "dangle_back": -3, "dangle_fwd": 3}[pose.legs]
        for hip, ddx, col in ((13, dx - 1, PANTS_DK), (16, dx + 1, PANTS)):
            d.line(hip, 26, hip + ddx, 31, col)
            shoe(hip + ddx, 32, hip + ddx + 1, 34)
    else:
        back_dx, front_dx = _WALK.get(pose.legs, (0, 0))
        for hip, dx, col, front in ((13, back_dx, PANTS_DK, False), (16, front_dx, PANTS, True)):
            for y in range(26, 32):
                x = hip + round(dx * (y - 26) / 5)
                d.r(x, y, x + 1, y, col)
            fx = hip + dx
            if front and pose.legs == "tap":       # toe lifted
                shoe(fx, 32, fx + 1, 33); d.p(fx + 2, 31, ROCKET if pose.boots else SHOE)
            else:
                shoe(fx, 32, fx + 2, 33)

    oy = base + pose.dy                          # upper-body offset
    tx, ty = b // 2, oy + b // 2                 # torso lean when bowing
    hx, hy = b, oy + (b * 3) // 2                # head moves more

    # ---- jetpack on his back (behind everything else)
    if pose.jetpack:
        d.r(8 + tx, 18 + ty, 11 + tx, 26 + ty, PACK)
        d.r(8 + tx, 18 + ty, 11 + tx, 18 + ty, PACK_HI)
        d.r(9 + tx, 27 + ty, 10 + tx, 27 + ty, NOZZLE)
        if pose.flame >= 0:
            for yy in range(28, 32):
                d.r(9 + tx, yy + ty, 10 + tx, yy + ty, FLAME2 if (yy + pose.flame) % 2 else FLAME1)

    # ---- back arm (behind the body)
    swing = {"fwd": 2, "back": -2}.get(pose.arm, 0)
    if pose.arm == "stretch":                    # arms up and out, clear of the head
        d.line(13 + tx, 18 + ty, 8 + tx, 10 + ty, COAT_DK)
        d.r(7 + tx, 8 + ty, 8 + tx, 9 + ty, GLOVE_SH)
    elif pose.arm in ("climb1", "climb2"):       # climbing: hands on the wall in front of him
        gy = 9 if pose.arm == "climb2" else 13
        d.line(13 + tx, 19 + ty, 21 + tx, 19 + ty, COAT_DK)     # out past his face...
        d.line(21 + tx, 19 + ty, 21 + tx, gy + 1 + ty, COAT_DK)  # ...then up the wall
        d.r(21 + tx, gy - 1 + ty, 22 + tx, gy + ty, GLOVE_SH)
    elif pose.arm in ("flail1", "flail2"):       # flailing (picked up / dragged)
        bx, by = (9, 12) if pose.arm == "flail1" else (8, 16)
        d.line(13 + tx, 18 + ty, bx + tx, by + ty, COAT_DK)
        d.r(bx - 1 + tx, by - 2 + ty, bx + tx, by - 1 + ty, GLOVE_SH)
    elif pose.arm != "bow":
        d.line(13 + tx, 18 + ty, 13 - swing + tx, 23 + ty, COAT_DK)
        d.r(13 - swing + tx, 24 + ty, 14 - swing + tx, 25 + ty, GLOVE_SH)

    # ---- torso
    d.r(12 + tx, 17 + ty, 18 + tx, 26 + oy, COAT)
    d.r(18 + tx, 18 + ty, 18 + tx, 25 + oy, COAT_HI)
    d.r(10, 22 + oy, 12, 27 + oy, COAT)          # coat tails behind
    d.r(10, 27 + oy, 11, 28 + oy, COAT)
    d.r(15 + tx, 17 + ty, 17 + tx, 18 + ty, SHIRT)
    d.r(16 + tx, 19 + ty, 17 + tx, 20 + ty, SHIRT)
    d.p(16 + tx, 21 + ty, SHIRT)
    for x, c in ((15, TIE), (16, TIE_DK), (17, TIE)):
        d.p(x + tx, 17 + ty, c)
    d.p(15 + tx, 18 + ty, TIE); d.p(17 + tx, 18 + ty, TIE)
    d.p(16 + tx, 23 + ty, GOLD)

    # bowing: hand on the belly, drawn before the head so it never covers the face
    sx, sy = 17 + tx, 18 + ty
    if pose.arm == "bow":
        d.line(sx, sy, 15 + tx, 22 + ty, COAT_HI)
        d.r(14 + tx, 22 + ty, 15 + tx, 23 + ty, GLOVE)

    # ---- head
    d.r(12 + hx, 8 + hy, 19 + hx, 16 + hy, SKIN)
    d.r(13 + hx, 16 + hy, 18 + hx, 16 + hy, SKIN_SH)          # chin shade
    for x, y in ((12, 8), (19, 8), (12, 16), (19, 16)):
        d.p(x + hx, y + hy, CLEAR)
    d.r(11 + hx, 5 + hy, 19 + hx, 8 + hy, HAIR)                # hair, neatly combed
    d.r(11 + hx, 9 + hy, 13 + hx, 13 + hy, HAIR)               # back of the head
    d.p(11 + hx, 5 + hy, CLEAR); d.p(19 + hx, 5 + hy, CLEAR)
    d.r(13 + hx, 6 + hy, 16 + hx, 6 + hy, HAIR_HI)
    d.p(17 + hx, 5 + hy, SKIN_SH)                               # parting
    d.r(14 + hx, 10 + hy, 14 + hx, 12 + hy, SKIN_SH)           # ear
    d.r(20 + hx, 11 + hy, 20 + hx, 13 + hy, SKIN)              # nose
    d.p(20 + hx, 13 + hy, SKIN_SH)
    if pose.eyes in ("open", "down", "up"):
        e = {"open": 0, "down": 1, "up": -1}[pose.eyes]
        d.r(16 + hx, 10 + hy + e, 16 + hx, 11 + hy + e, EYE)
        d.r(19 + hx, 10 + hy + e, 19 + hx, 11 + hy + e, EYE)
    elif pose.eyes == "wide":                    # startled
        d.r(16 + hx, 9 + hy, 16 + hx, 11 + hy, EYE)
        d.r(19 + hx, 9 + hy, 19 + hx, 11 + hy, EYE)
        d.p(15 + hx, 9 + hy, EYE_HI)
    else:
        d.r(15 + hx, 11 + hy, 16 + hx, 11 + hy, EYE)
        d.p(19 + hx, 11 + hy, EYE)
    d.r(16 + hx, 14 + hy, 20 + hx, 14 + hy, HAIR)              # moustache
    d.p(15 + hx, 13 + hy, HAIR); d.p(21 + hx, 13 + hy, HAIR)
    if pose.mouth == "open":
        d.r(18 + hx, 15 + hy, 19 + hx, 16 + hy, MOUTH)
    elif pose.mouth == "yawn":
        d.r(18 + hx, 15 + hy, 19 + hx, 16 + hy, _c("4a1520"))
        d.p(18 + hx, 17 + hy, _c("4a1520"))
    elif pose.mouth == "o":
        d.p(19 + hx, 15 + hy, MOUTH)
    elif pose.mouth == "wide":                   # big talking vowel
        d.r(17 + hx, 15 + hy, 20 + hx, 16 + hy, MOUTH)
        d.r(18 + hx, 15 + hy, 19 + hx, 15 + hy, _c("f6f6f6"))   # teeth
    elif pose.mouth == "smile":
        d.p(17 + hx, 15 + hy, MOUTH); d.r(18 + hx, 16 + hy, 19 + hx, 16 + hy, MOUTH); d.p(20 + hx, 15 + hy, MOUTH)
    if pose.cheeks:
        d.r(15 + hx, 12 + hy, 16 + hx, 12 + hy, BLUSH)

    # ---- front arm
    if pose.umbrella == "open":                  # holding an open umbrella overhead (gliding down)
        d.line(sx, sy, 20 + tx, 13 + ty, COAT_HI)
        d.r(20 + tx, 3 + oy, 20 + tx, 12 + ty, METAL_DK)            # shaft
        d.r(16 + tx, 0 + oy, 24 + tx, 0 + oy, UMB)                  # canopy
        d.r(13 + tx, 1 + oy, 27 + tx, 2 + oy, UMB)
        for x in range(13, 28, 3):
            d.p(x + tx, 3 + oy, UMB)
        for x in (17, 23):
            d.r(x + tx, 1 + oy, x + tx, 2 + oy, UMB_HI)
        d.r(20 + tx, 12 + ty, 21 + tx, 13 + ty, GLOVE)
    elif pose.arm in ("wave1", "wave2"):
        hx2, hy2 = (21, 10) if pose.arm == "wave1" else (23, 11)
        d.line(sx, sy, hx2, hy2 + oy + 2, COAT_HI)
        d.r(hx2, hy2 + oy - 1, hx2 + 1, hy2 + oy + 1, GLOVE)
    elif pose.arm == "bow":
        pass
    elif pose.arm == "watch":                    # pocket watch held up, gold chain
        d.line(sx, sy, 19 + tx, 21 + ty, COAT_HI)
        d.r(19 + tx, 21 + ty, 20 + tx, 22 + ty, GLOVE)
        d.r(21 + tx, 19 + ty, 22 + tx, 21 + ty, GOLD)
        d.p(21 + tx, 20 + ty, _c("fff2c0"))
        d.p(18 + tx, 23 + ty, GOLD); d.p(17 + tx, 23 + ty, GOLD)
    elif pose.arm in ("tie", "tie2"):            # straightening the bow tie
        k = 0 if pose.arm == "tie" else 1
        d.line(sx, sy + 2, 19 + tx + k, 19 + ty, COAT_HI)
        d.r(18 + tx + k, 17 + ty, 19 + tx + k, 18 + ty, GLOVE)
    elif pose.arm == "stretch":
        d.line(sx + 1, sy, 23 + tx, 10 + ty, COAT_HI)
        d.r(23 + tx, 8 + ty, 24 + tx, 9 + ty, GLOVE)
    elif pose.arm in ("gesture1", "gesture2"):   # open palm, explaining something
        hx3, hy3 = (21, 19) if pose.arm == "gesture1" else (22, 17)
        d.line(sx, sy, 19 + tx, 22 + ty, COAT_HI)                 # upper arm down
        d.line(19 + tx, 22 + ty, hx3 + tx, hy3 + ty, COAT_HI)      # forearm forward/up
        d.r(hx3 + tx, hy3 - 1 + ty, hx3 + 2 + tx, hy3 + ty, GLOVE)  # flat palm
        d.p(hx3 + 2 + tx, hy3 - 2 + ty, GLOVE)                     # thumb
    elif pose.arm in ("climb1", "climb2"):
        gy = 9 if pose.arm == "climb1" else 13
        d.line(sx, sy + 2, 23 + tx, sy + 2, COAT_HI)
        d.line(23 + tx, sy + 2, 23 + tx, gy + 1 + ty, COAT_HI)
        d.r(23 + tx, gy - 1 + ty, 24 + tx, gy + ty, GLOVE)
    elif pose.arm in ("flail1", "flail2"):
        fx2, fy2 = (23, 15) if pose.arm == "flail1" else (22, 11)
        d.line(sx, sy, fx2 + tx, fy2 + ty, COAT_HI)
        d.r(fx2 + tx, fy2 - 2 + ty, fx2 + 1 + tx, fy2 - 1 + ty, GLOVE)
    else:
        d.line(sx, sy, sx + swing, 23 + ty, COAT_HI)
        d.r(sx + swing, 24 + ty, sx + swing + 1, 25 + ty, GLOVE)

    # ---- sleepy Zzz
    if pose.zzz >= 0:
        spots = [(22, 6), (25, 3), (28, 0)]
        for i in range(pose.zzz + 1):
            x, y = spots[i]
            y += base
            d.r(x, y, x + 2, y, ZZZ); d.p(x + 1, y + 1, ZZZ); d.r(x, y + 2, x + 2, y + 2, ZZZ)

    # ---- whistled music note drifting up
    if pose.note >= 0:
        x, y = [(22, 8), (24, 5), (26, 2)][pose.note]
        y += oy
        d.r(x, y + 3, x + 1, y + 4, NOTE)         # note head
        d.r(x + 1, y, x + 1, y + 3, NOTE)         # stem
        d.p(x + 2, y, NOTE); d.p(x + 3, y + 1, NOTE)   # flag

    # ---- speech bubble with animated dots
    if pose.bubble >= 0:
        bx, by = 21, 0
        d.r(bx + 1, by, bx + 9, by + 5, BUBBLE)                     # rounded body
        d.r(bx, by + 1, bx + 10, by + 4, BUBBLE)
        d.p(bx + 2, by + 6, BUBBLE); d.p(bx + 1, by + 7, BUBBLE)    # tail toward his mouth
        for i in range(pose.bubble + 1):
            d.p(bx + 3 + i * 2, by + 3, EYE)

    # ---- floating symbols: ! ? and hearts
    if pose.mark:
        glyph, col, (gx, gy) = {
            "!": (["XX", "XX", "XX", "XX", "..", "XX"], NOTE, (24, 0)),
            "?": ([".XXX.", "XX.XX", "...XX", "..XX.", "..XX.", ".....", "..XX."], NOTE, (22, 0)),
            "heart0": ([".X.X.", "XXXXX", ".XXX.", "..X.."], HEART, (21, 7)),
            "heart1": ([".X.X.", "XXXXX", ".XXX.", "..X.."], HEART, (23, 4)),
            "heart2": ([".X.X.", "XXXXX", ".XXX.", "..X.."], HEART, (25, 1)),
            "puff": (["..XX...XX....", ".XXXX.XXXX.X.", "XXXXXXXXXXXXX", "XXXXXXXXXXXXX", ".XXXXXXXXXXX.",
                      "..XX..XX..XX."], PUFF, (9, 27)),
            "spark": (["X...X", ".X.X.", "..X..", ".X.X."], FLAME2, (5, 30)),
            "stars": (["X...X...X", ".X.....X.", "....X....", ".X.....X."], FLAME2, (11, 1)),
        }[pose.mark]
        for j, row in enumerate(glyph):
            for i, ch in enumerate(row):
                if ch == "X":
                    d.p(gx + i, gy + j + oy, col)

    # ---- basket held up over his head (catch game)
    if pose.basket:
        d.r(11, 1 + oy, 27, 1 + oy, WOOD_DK)                         # rim
        d.r(12, 2 + oy, 26, 5 + oy, WOOD)
        for x in range(13, 26, 3):
            d.r(x, 2 + oy, x, 5 + oy, WOOD_DK)                       # weave
        d.r(14, 6 + oy, 24, 6 + oy, WOOD_DK)
        for gx in (10, 26):                                          # hands holding the sides
            d.r(gx, 3 + oy, gx + 1, 4 + oy, GLOVE)

    # ---- grappling hook: coiled rope + hook on his hip
    if pose.hook:
        d.r(18 + tx, 23 + ty, 20 + tx, 23 + ty, ROPE); d.p(18 + tx, 24 + ty, ROPE)
        d.p(20 + tx, 24 + ty, ROPE); d.r(18 + tx, 25 + ty, 20 + tx, 25 + ty, ROPE)
        for x, y in ((19, 26), (19, 27), (20, 28), (21, 27)):
            d.p(x + tx, y + ty, METAL)

    # ---- closed umbrella, carried like a walking cane (when his hand is free)
    if pose.umbrella == "closed" and pose.arm in ("down", "fwd", "back") and not pose.pogo:
        cx = 19 + tx + {"fwd": 2, "back": -2}.get(pose.arm, 0)
        d.r(cx, 26 + ty, cx, 33, UMB)
        d.p(cx, 25 + ty, METAL_DK); d.p(cx - 1, 24 + ty, METAL_DK)
        d.p(cx, 34, METAL_DK)

    # ---- pogo stick: handles at his hands, pegs under his feet
    if pose.pogo:
        d.r(16, 20 + ty, 17, 35, METAL)
        d.r(14, 20 + ty, 20, 20 + ty, METAL_DK)
        d.r(13, 34, 20, 34, METAL_DK)
        d.r(16, 30, 17, 32, SPRING)

    # ---- jetpack fuel gauge above his head
    if pose.fuel >= 0:
        d.r(12, 0, 22, 2, EYE)
        for i in range(5):
            d.r(13 + 2 * i, 1, 13 + 2 * i, 1, (GAUGE_LOW if pose.fuel <= 1 else GAUGE) if i < pose.fuel else PACK)

    # ---- spike claws: little grey spikes sticking out of each glove
    if pose.claws:
        px = img.load()
        for y in range(GH):
            for x in range(GW - 1):
                if px[x, y] in (GLOVE, GLOVE_SH) and px[x + 1, y][3] == 0 and y % 2 == 0:
                    px[x + 1, y] = CLAW
                    if x + 2 < GW and px[x + 2, y][3] == 0:
                        px[x + 2, y] = CLAW

    # ---- rocket flames under the boots
    if pose.flame >= 0 and pose.boots == "rocket":
        for x1, x2, y in soles:
            for x in range(x1, x2 + 1):
                d.p(x, y, FLAME2 if (x + pose.flame) % 2 else FLAME1)
                if (x + pose.flame) % 2 == 0:
                    d.p(x, y + 1, FLAME1)

    _outline(img)
    out = Image.new("RGBA", (SW, SH), CLEAR)
    out.paste(img, (OFFX, 0))
    if pose.rot:
        out = out.transpose({90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}[pose.rot])
    if pose.clip > 0:                                     # peeking: hide everything below the cut
        out.paste((0, 0, 0, 0), (0, pose.clip, SW, SH))
    elif not pose.air:
        _shadow(out, sit)
    return out


WOOD, WOOD_DK = _c("8a5a34"), _c("62401f")
SHEET, PILLOW = _c("eceff4"), _c("f7f8fb")
BLANKET, BLANKET_HI, BLANKET_DK = _c("3d5fa8"), _c("6a8ad0"), _c("2c4682")
PUFF = _c("e4e7ee")


def _draw_bed(pose: Pose) -> Image.Image:
    """Richard lying in bed: his standing frame turned on its side, head on the pillow, tucked in."""
    out = Image.new("RGBA", (SW, SH), CLEAR)
    d = _Pen(out)
    asleep = pose.bed == "asleep"
    # back of the bed: headboard, frame, legs, mattress, pillow
    d.r(2, 18, 4, 30, WOOD); d.r(2, 17, 4, 17, WOOD_DK)
    d.r(3, 28, 32, 30, WOOD); d.r(3, 31, 4, 33, WOOD_DK); d.r(31, 31, 32, 33, WOOD_DK)
    d.r(5, 26, 30, 27, SHEET)
    d.r(5, 22, 11, 25, PILLOW)
    # Richard, rotated so his head is on the pillow and his face points up
    body = draw(Pose(eyes="closed" if asleep else pose.eyes if pose.eyes != "open" else "open",
                     mouth=pose.mouth, air=True, boots=pose.boots, claws=pose.claws))
    out.alpha_composite(body.transpose(Image.Transpose.ROTATE_90), (0, 2))
    # blanket over everything below his chin, with a folded edge
    d.r(14, 17, 30, 27, BLANKET)
    d.r(13, 18, 13, 27, BLANKET)
    d.r(14, 17, 30, 17, BLANKET_HI)
    for x in range(16, 30, 4):
        d.r(x, 19, x, 27, BLANKET_DK)
    d.r(30, 22, 33, 30, WOOD); d.r(30, 21, 33, 21, WOOD_DK)       # footboard, in front
    if pose.zzz >= 0:
        for i in range(pose.zzz + 1):
            x, y = [(13, 9), (16, 5), (19, 1)][i]
            d.r(x, y, x + 2, y, ZZZ); d.p(x + 1, y + 1, ZZZ); d.r(x, y + 2, x + 2, y + 2, ZZZ)
    if pose.mark == "!":
        d.r(14, 4, 15, 7, NOTE); d.r(14, 9, 15, 9, NOTE)
    _outline(out)
    px = out.load()
    for y in (34, 35):                                            # shadow under the bed
        for x in range(2 + (y - 34), 34 - (y - 34)):
            if (x + y) % 2 == 0 and not px[x, y][3]:
                px[x, y] = SHADOW
    return out


def _outline(img):
    px = img.load()
    W, H = img.size
    solid = {(x, y) for y in range(H) for x in range(W) if px[x, y][3]}
    for y in range(H):
        for x in range(W):
            if (x, y) not in solid and any((x + a, y + c) in solid for a, c in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                px[x, y] = OUTLINE


def _shadow(img, sit):
    px = img.load()
    x1, x2 = (10 + OFFX, 24 + OFFX) if sit else (10 + OFFX, 21 + OFFX)
    for y in (34, 35):
        for x in range(x1 + (y - 34), x2 - (y - 34) + 1):
            if (x + y) % 2 == 0 and not px[x, y][3]:
                px[x, y] = SHADOW


def to_screen(img: Image.Image, scale: int, key_rgb: tuple, face_left: bool) -> Image.Image:
    """Mirror if needed, flatten transparency onto the window's key colour, upscale crisply."""
    if face_left:
        img = ImageOps.mirror(img)
    flat = Image.new("RGB", img.size, key_rgb)
    flat.paste(img, mask=img.getchannel("A"))
    return flat.resize((img.width * scale, img.height * scale), Image.NEAREST)
