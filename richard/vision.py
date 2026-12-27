"""Find lines and box edges inside app windows from a screenshot (for parkour surfaces).

The screenshot is shrunk, turned to greyscale, and compared with itself shifted by one
pixel: strong, long brightness changes are the edges of boxes, panels, dividers, toolbars...
  horizontal edges -> things to stand on      vertical edges -> walls to kick off
Everything happens in memory on this PC; nothing is saved or sent anywhere.
Pure Pillow + regex (no numpy): about 50-100 ms for two 1080p screens, on a worker thread.
"""
import re

from PIL import Image, ImageChops, ImageFilter, ImageGrab

SCALE = 4              # analyse at 1/4 size
CONTRAST = 36          # minimum brightness jump (0-255) to count as an edge


def _runs(img: Image.Image, min_len: int) -> list[tuple[int, int, int]]:
    """(row, start, end) for runs of edge pixels at least min_len long, in img coordinates."""
    w, h = img.size
    data = img.tobytes()
    pat = re.compile(rb"\xff{%d,}" % min_len)
    out = []
    for y in range(h):
        row = data[y * w:(y + 1) * w]
        for m in pat.finditer(row):
            out.append((y, m.start(), m.end()))
    return out


def _edges(gray: Image.Image) -> Image.Image:
    """Edge map between each row and the next (strong changes -> 255)."""
    w, h = gray.size
    diff = ImageChops.difference(gray.crop((0, 0, w, h - 1)), gray.crop((0, 1, w, h)))
    mask = diff.point(lambda v: 255 if v >= CONTRAST else 0)
    return mask.filter(ImageFilter.MaxFilter(3)).point(lambda v: 255 if v > 127 else 0)


def _merge(segs: list[tuple[float, float, float]], tol: float) -> list[tuple[float, float, float]]:
    """Merge near-duplicate parallel segments (thick borders show up as 2-3 lines)."""
    segs = sorted(segs, key=lambda s: (s[0], s[1]))
    out: list[list[float]] = []
    for pos, a, b in segs:
        for o in out:
            if abs(o[0] - pos) <= tol and a < o[2] and o[1] < b:
                o[1], o[2] = min(o[1], a), max(o[2], b)
                break
        else:
            out.append([pos, a, b])
    return [tuple(o) for o in out]


def available() -> bool:
    """Can we read the screen silently? (Not on GNOME/KDE Wayland, which ask every time.)"""
    from .paths import IS_WINDOWS
    if IS_WINDOWS:
        return True
    from . import desktop_linux
    return desktop_linux.capabilities()["inside_apps"]


def grab(region: tuple[int, int, int, int]) -> Image.Image:
    """Screenshot of region (l, t, r, b) in the buddy's screen coordinates. Stays in memory."""
    from .paths import IS_WINDOWS
    l, t, r, b = region
    if IS_WINDOWS:
        return ImageGrab.grab(bbox=(l, t, r, b), all_screens=True)
    import io
    import os
    import subprocess

    from . import desktop_linux
    if desktop_linux.session() == "x11":
        return ImageGrab.grab(bbox=(l, t, r, b), xdisplay=os.environ.get("DISPLAY") or None)
    # Sway / Hyprland: grim, in the compositor's coordinates, scaled back to ours
    cl, ct = desktop_linux.to_compositor(l, t)
    cr, cb = desktop_linux.to_compositor(r, b)
    import shutil
    if shutil.which("grim"):
        png = subprocess.run(["grim", "-g", f"{int(cl)},{int(ct)} {max(1, int(cr - cl))}x{max(1, int(cb - ct))}",
                              "-"], capture_output=True, timeout=5, check=True).stdout
        return Image.open(io.BytesIO(png)).convert("RGB").resize((r - l, b - t))
    # no grim: the desktop portal (whole screen), then cut out our region
    import tempfile

    from . import linux
    with tempfile.TemporaryDirectory(prefix="richard-") as folder:        # private, removed whatever happens
        path = os.path.join(folder, "screen.png")
        if not linux.portal_screenshot(path, timeout=10):
            raise RuntimeError("no way to read the screen here (install grim)")
        with Image.open(path) as shot:
            full = shot.convert("RGB")
    mons = desktop_linux.monitors()
    vl, vt = min(m.l for m in mons), min(m.t for m in mons)
    vr, vb = max(m.r for m in mons), max(m.b for m in mons)
    full = full.resize((vr - vl, vb - vt))                  # portal image -> our coordinates
    return full.crop((l - vl, t - vt, r - vl, b - vt))


def find_lines(region: tuple[int, int, int, int], min_h: int = 90, min_v: int = 80,
               max_h: int = 70, max_v: int = 40):
    """Screen-coordinate segments inside `region` (l, t, r, b):
    horizontals [(y, x1, x2)] and verticals [(x, y1, y2)]."""
    l, t, r, b = region
    shot = grab((l, t, r, b)).convert("L")
    small = shot.resize((max(2, (r - l) // SCALE), max(2, (b - t) // SCALE)), Image.BOX)
    hs = [(t + (y + 1) * SCALE, l + a * SCALE, l + e * SCALE)
          for y, a, e in _runs(_edges(small), max(3, min_h // SCALE))]
    rot = small.transpose(Image.Transpose.ROTATE_90)          # columns become rows
    W = small.width
    vs = []
    for y, a, e in _runs(_edges(rot), max(3, min_v // SCALE)):
        x = W - 1 - (y + 1)                                   # undo the rotation
        vs.append((l + x * SCALE + SCALE // 2, t + a * SCALE, t + e * SCALE))
    hs = sorted(_merge(hs, SCALE * 3), key=lambda s: s[1] - s[2])[:max_h]
    vs = sorted(_merge(vs, SCALE * 3), key=lambda s: s[1] - s[2])[:max_v]
    return hs, vs
