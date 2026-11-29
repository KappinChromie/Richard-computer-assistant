"""Richard's icon: a little butler face, drawn with Pillow and cached as assets/richard.ico."""
from PIL import Image, ImageDraw

from . import paths

ICO = paths.ASSETS_DIR / "richard.ico"


def draw(size: int = 256, paused: bool = False) -> Image.Image:
    """Drawn 4x bigger and scaled down, for smooth edges at every size."""
    big = _draw(size * 4, paused)
    return big.resize((size, size), Image.LANCZOS)


def _draw(size: int, paused: bool) -> Image.Image:
    s = size / 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    S = lambda *v: [int(x * s) for x in v]  # noqa: E731
    d.ellipse(S(4, 4, 252, 252), fill=(110, 110, 118) if paused else (36, 92, 168))
    d.ellipse(S(4, 4, 252, 252), outline=(255, 255, 255, 60), width=max(1, int(4 * s)))
    # collar + bow tie
    d.polygon(S(70, 230, 128, 196, 186, 230, 160, 252, 96, 252), fill=(34, 37, 43))
    d.polygon(S(104, 200, 128, 214, 152, 200, 140, 236, 116, 236), fill=(244, 244, 244))
    d.polygon(S(100, 196, 128, 210, 100, 224), fill=(200, 32, 47))
    d.polygon(S(156, 196, 128, 210, 156, 224), fill=(200, 32, 47))
    d.ellipse(S(121, 203, 135, 217), fill=(160, 20, 35))
    # face + ears
    d.ellipse(S(52, 116, 76, 156), fill=(226, 180, 140))
    d.ellipse(S(180, 116, 204, 156), fill=(226, 180, 140))
    d.ellipse(S(64, 56, 192, 200), fill=(242, 201, 160))
    # hair: one piece, with the sideburns growing out of it (they overlap the top part)
    hair = (74, 48, 32)
    d.chord(S(58, 40, 198, 150), 180, 360, fill=hair)
    d.polygon(S(58, 90, 82, 90, 78, 102, 70, 122, 62, 104), fill=hair)
    d.polygon(S(198, 90, 174, 90, 178, 102, 186, 122, 194, 104), fill=hair)
    # eyes, nose, moustache
    for ex in (100, 156):
        d.ellipse(S(ex - 9, 118, ex + 9, 138), fill=(34, 34, 34))
        d.ellipse(S(ex - 3, 121, ex + 2, 126), fill=(255, 255, 255))
    d.ellipse(S(118, 136, 138, 158), fill=(226, 172, 130))
    d.pieslice(S(84, 148, 130, 182), 180, 360, fill=(74, 48, 32))
    d.pieslice(S(126, 148, 172, 182), 180, 360, fill=(74, 48, 32))
    return img


def ensure_png() -> str:
    """A PNG icon (Linux app menu / window icon)."""
    shipped = paths.ASSETS_DIR / "richard-icon.png"
    if shipped.exists():
        return str(shipped)
    target = paths.DATA_DIR / "richard.png"
    if not target.exists():
        draw(256).save(target)
    return str(target)


def ensure_ico() -> str:
    """The .ico file (shipped with the app; generated on first run when running from source)."""
    if ICO.exists():
        return str(ICO)
    target = ICO if not paths.FROZEN else paths.DATA_DIR / "richard.ico"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        draw(256).save(target, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return str(target)
