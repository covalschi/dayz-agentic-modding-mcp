"""A stick figure of one frame: front, side and top views, to SVG (always) or PNG (Pillow).

The bones drawn are the body's, without helpers, IK targets and weapon bones. Left side
blue, right side red, the middle dark; a second figure may be drawn in grey behind.
"""
from __future__ import annotations

SKIP = ("Extra", "IK", "Dummy", "Helper", "Weapon", "Camera", "Face_", "Eye", "Bullet", "Trigger",
        "Magazine", "Bolt", "Universal", "Collision", "EntityPosition", "Scene_Root", "_End",
        "Origin", "Direction")
FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
VIEWS = [
    ("front (facing the character)", lambda p: (-p[0], p[1])),
    ("right side (forward to the left)", lambda p: (-p[2], p[1])),
    ("top (forward up)", lambda p: (p[0], p[2])),
]
COLORS = {"L": "#1f5fbf", "R": "#c62828", "C": "#222222"}


def segments(skel, world):
    """(a, b, side, finger) for every drawn bone, and the head's position."""
    segs = []
    for i, n in enumerate(skel.names):
        p = skel.parents[i]
        if p < 0:
            continue
        pn = skel.names[p]
        if any(k in n for k in SKIP) or any(k in pn for k in SKIP):
            continue
        side = "L" if n.startswith("Left") else "R" if n.startswith("Right") else "C"
        finger = any(k in n for k in FINGERS)
        segs.append((world[pn][0], world[n][0], side, finger))
    return segs, world["Head"][0]


def draw(figs, title: str, out: str) -> str:
    """figs: [(segments, head, 'main' | 'ghost')]. Writes `out` (.png needs Pillow, else
    .svg) and returns the path written."""
    allp = [p for segs, _h, _s in figs for (a, b, _x, _f) in segs for p in (a, b)] + [h for _s, h, _st in figs]
    lo = [min(p[k] for p in allp) for k in range(3)]
    hi = [max(p[k] for p in allp) for k in range(3)]
    span = max(hi[k] - lo[k] for k in range(3)) + 0.2
    panel = 360
    scale = (panel - 40) / span
    width, height = panel * len(VIEWS), panel + 40
    prims = [("text", (8, 16, title), "#000000", 14, 1.0)]
    for vi, (label, proj) in enumerate(VIEWS):
        ox = vi * panel + panel / 2
        oy = 40 + panel / 2
        cx, cy = proj(tuple((lo[k] + hi[k]) / 2 for k in range(3)))

        def to_px(p, proj=proj, ox=ox, oy=oy, cx=cx, cy=cy):
            x, y = proj(p)
            return ox + (x - cx) * scale, oy - (y - cy) * scale

        prims.append(("text", (vi * panel + 8, 34, label), "#555555", 12, 1.0))
        prims.append(("rect", (vi * panel + 2, 40, panel - 4, panel - 4), "#dddddd", 1, 1.0))
        for segs, head, style in figs:
            op = 0.35 if style == "ghost" else 1.0
            for a, b, side, finger in segs:
                col = "#888888" if style == "ghost" else COLORS[side]
                prims.append(("line", (*to_px(a), *to_px(b)), col, 1 if finger else 3, op))
            hx, hy = to_px(head)
            prims.append(("circle", (hx, hy, 0.09 * scale), "#888888" if style == "ghost" else "#222222", 2, op))
    if out.lower().endswith(".png"):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            out = out[:-4] + ".svg"
        else:
            img = Image.new("RGB", (int(width), int(height)), "white")
            d = ImageDraw.Draw(img)
            for kind, args, col, wd, op in prims:
                c = col
                if op < 1:
                    c = tuple(int(int(col[i:i + 2], 16) * op + 255 * (1 - op)) for i in (1, 3, 5))
                if kind == "line":
                    d.line(args, fill=c, width=wd)
                elif kind == "circle":
                    x, y, r = args
                    d.ellipse((x - r, y - r, x + r, y + r), outline=c, width=wd)
                elif kind == "rect":
                    x, y, w, h = args
                    d.rectangle((x, y, x + w, y + h), outline=c, width=wd)
                elif kind == "text":
                    d.text(args[:2], args[2], fill=c)
            img.save(out)
            return out
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
             % (width, height, width, height), '<rect width="100%" height="100%" fill="white"/>']
    for kind, args, col, wd, op in prims:
        if kind == "line":
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="%s" stroke-width="%d" '
                         'stroke-linecap="round" opacity="%.2f"/>' % (*args, col, wd, op))
        elif kind == "circle":
            parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="none" stroke="%s" stroke-width="%d" '
                         'opacity="%.2f"/>' % (*args, col, wd, op))
        elif kind == "rect":
            parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="none" stroke="%s"/>'
                         % (*args, col))
        elif kind == "text":
            txt = args[2].replace("&", "&amp;").replace("<", "&lt;")
            parts.append('<text x="%.1f" y="%.1f" font-family="sans-serif" font-size="%d" fill="%s">%s</text>'
                         % (args[0], args[1], wd, col, txt))
    parts.append("</svg>")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
    return out
