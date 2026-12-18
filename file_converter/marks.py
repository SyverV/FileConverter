"""Drawings and highlights on pages: the model, drawing them in the window,
and writing them as PDF drawing commands.

A mark's points are stored relative to the page as it is shown (0..1 from the
left, 0..1 from the top), so they stay put at any zoom. Turning the page turns
its marks with it. Line widths and text sizes are in points (1/72 inch).
"""
import math
from dataclasses import dataclass, replace

KINDS = ("pen", "highlight", "line", "arrow", "rect", "ellipse", "text")
HIGHLIGHT_ALPHA = 0.6  # how strong a highlight is (multiplied over the page)


@dataclass(frozen=True)
class Mark:
    kind: str
    pts: tuple            # ((u, v), ...) 0..1 of the shown page
    colour: str = "#e11d48"
    width: float = 2.0    # line width, points
    text: str = ""
    size: float = 14.0    # text size, points
    angle: int = 0        # text turned clockwise by this many degrees


# ---------------------------------------------------------------- turning

def _turn_point(u, v, degrees):
    degrees %= 360
    if degrees == 90:
        return 1 - v, u
    if degrees == 180:
        return 1 - u, 1 - v
    if degrees == 270:
        return v, 1 - u
    return u, v


def turn(marks, degrees):
    """The marks of a page that is turned clockwise by degrees (a multiple of 90)."""
    if not degrees % 360:
        return marks
    return tuple(replace(m, pts=tuple(_turn_point(u, v, degrees) for u, v in m.pts),
                         angle=(m.angle + degrees) % 360) for m in marks)


def box(m):
    """(u0, v0, u1, v1) of a two-point mark, sorted."""
    (u0, v0), (u1, v1) = m.pts[0], m.pts[-1]
    return min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1)


# ---------------------------------------------------------------- in the window

def _rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def blend(ppm, marks, extra=()):
    """The page picture (PPM) with its highlights mixed in like highlighter ink.

    Tk cannot draw see-through colour, so highlights go into the picture itself,
    the same way the saved PDF mixes them (multiply, HIGHLIGHT_ALPHA).
    extra: more ((u0, v0, u1, v1), colour, alpha) to mix in, e.g. a text selection.
    """
    boxes = [(box(m), m.colour, HIGHLIGHT_ALPHA) for m in marks if m.kind == "highlight"]
    boxes += list(extra)
    if not boxes:
        return ppm
    import re
    head = re.match(rb"P6\s+(?:#[^\n]*\n\s*)*(\d+)\s+(\d+)\s+(\d+)\s", ppm)
    if not head:
        return ppm
    w, h, start = int(head.group(1)), int(head.group(2)), head.end()
    data = bytearray(ppm)
    for (u0, v0, u1, v1), colour, alpha in boxes:
        tables = [bytes(int(v * (1 - alpha + alpha * c)) for v in range(256))
                  for c in _rgb(colour)]
        x0, x1 = max(0, int(u0 * w)), min(w, int(round(u1 * w)))
        y0, y1 = max(0, int(v0 * h)), min(h, int(round(v1 * h)))
        if x1 <= x0:
            continue
        for y in range(y0, y1):
            s = start + (y * w + x0) * 3
            e = start + (y * w + x1) * 3
            for k in range(3):
                data[s + k:e:3] = bytes(data[s + k:e:3]).translate(tables[k])
    return bytes(data)


def highlights(marks):
    """The part of the marks that changes the page picture (for caching)."""
    return tuple(m for m in marks if m.kind == "highlight")


def draw(canvas, marks, x0, y0, w, h, scale, tag="mark", blended=True):
    """Draw marks on a Tk canvas; the page shows at (x0, y0), w x h pixels.

    scale: pixels per point (for line widths and text sizes). Highlights are
    skipped when blended (already in the picture, see blend()); otherwise a
    stipple pattern stands in (while dragging one out).
    """
    def xy(u, v):
        return x0 + u * w, y0 + v * h

    for m in marks:
        lw = max(1.0, m.width * scale)
        if m.kind == "pen" and len(m.pts) > 1:
            coords = [c for p in m.pts for c in xy(*p)]
            canvas.create_line(coords, fill=m.colour, width=lw, capstyle="round",
                               joinstyle="round", smooth=True, tags=tag)
        elif m.kind in ("line", "arrow"):
            a, b = xy(*m.pts[0]), xy(*m.pts[-1])
            extra = {}
            if m.kind == "arrow":
                head = max(6.0, lw * 4)
                extra = {"arrow": "last", "arrowshape": (head, head * 1.2, head * 0.45)}
            canvas.create_line(*a, *b, fill=m.colour, width=lw, capstyle="round",
                               tags=tag, **extra)
        elif m.kind in ("rect", "ellipse", "highlight"):
            u0, v0, u1, v1 = box(m)
            a, b = xy(u0, v0), xy(u1, v1)
            if m.kind == "rect":
                canvas.create_rectangle(*a, *b, outline=m.colour, width=lw, tags=tag)
            elif m.kind == "ellipse":
                canvas.create_oval(*a, *b, outline=m.colour, width=lw, tags=tag)
            elif not blended:
                canvas.create_rectangle(*a, *b, fill=m.colour, outline="",
                                        stipple="gray50", tags=tag)
        elif m.kind == "text" and m.text:
            px = max(4, int(round(m.size * scale)))
            canvas.create_text(*xy(*m.pts[0]), text=m.text, fill=m.colour, anchor="sw",
                               font=("Helvetica", -px), angle=-m.angle, tags=tag)


def hit(marks, u, v, w, h, scale, slack=6):
    """Index of the top mark at (u, v) of a w x h pixel page, or None."""
    x, y = u * w, v * h
    for i in range(len(marks) - 1, -1, -1):
        m = marks[i]
        pts = [(pu * w, pv * h) for pu, pv in m.pts]
        if m.kind == "text":
            px = m.size * scale
            tw, th = 0.55 * px * len(m.text), px
            dx, dy = {0: (tw, -th), 90: (th, tw), 180: (-tw, th), 270: (-th, -tw)}.get(
                m.angle % 360, (tw, -th))
            pts.append((pts[0][0] + dx, pts[0][1] + dy))
        pad = slack + m.width * scale / 2
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        if not (min(xs) - pad <= x <= max(xs) + pad and min(ys) - pad <= y <= max(ys) + pad):
            continue
        if m.kind in ("pen", "line", "arrow"):  # near the line itself, not just its box
            segs = list(zip(pts, pts[1:])) or [(pts[0], pts[0])]
            if min(_seg_dist(x, y, a, b) for a, b in segs) > pad:
                continue
        return i
    return None


def _seg_dist(x, y, a, b):
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if not (dx or dy) else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) /
                                                (dx * dx + dy * dy)))
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


# ---------------------------------------------------------------- in a PDF

def user_space(crop, rot):
    """A function (qx, qy) -> (x, y): points on the shown page (from its top
    left, y down) to the PDF's own coordinates, and the shown size (w, h)."""
    x0, y0, x1, y1 = crop
    w, h = x1 - x0, y1 - y0
    rot %= 360
    if rot == 90:
        return (lambda qx, qy: (x0 + qy, y0 + qx)), (h, w)
    if rot == 180:
        return (lambda qx, qy: (x1 - qx, y0 + qy)), (w, h)
    if rot == 270:
        return (lambda qx, qy: (x1 - qy, y1 - qx)), (h, w)
    return (lambda qx, qy: (x0 + qx, y1 - qy)), (w, h)


def _pdf_text(text):
    data = text.encode("cp1252", errors="replace")  # WinAnsi: æøå and €
    return b"(" + data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def pdf_ops(marks, crop, rot):
    """PDF drawing commands for the marks on a page with this CropBox and /Rotate.

    Uses resources /GSh (see-through, multiply), /GSn (normal) and font /F1.
    """
    f, (w, h) = user_space(crop, rot)

    def pt(u, v):
        x, y = f(u * w, v * h)
        return f"{x:.2f} {y:.2f}"

    out = [b"q 1 J 1 j"]
    for m in marks:
        r, g, b = _rgb(m.colour)
        col = f"{r:.3f} {g:.3f} {b:.3f}"
        ops = [f"{col} RG {col} rg {m.width:.2f} w"]
        if m.kind == "pen" and len(m.pts) > 1:
            ops.append(" ".join([f"{pt(*m.pts[0])} m"] + [f"{pt(*p)} l" for p in m.pts[1:]])
                       + " S")
        elif m.kind in ("line", "arrow"):
            (u0, v0), (u1, v1) = m.pts[0], m.pts[-1]
            ops.append(f"{pt(u0, v0)} m {pt(u1, v1)} l S")
            if m.kind == "arrow":
                ops.append(_arrow_head(u0 * w, v0 * h, u1 * w, v1 * h, m.width, f))
        elif m.kind in ("rect", "highlight"):
            u0, v0, u1, v1 = box(m)
            path = f"{pt(u0, v0)} m {pt(u1, v0)} l {pt(u1, v1)} l {pt(u0, v1)} l h"
            ops.append(f"/GSh gs {path} f /GSn gs" if m.kind == "highlight" else path + " S")
        elif m.kind == "ellipse":
            u0, v0, u1, v1 = box(m)
            cu, cv, ru, rv = (u0 + u1) / 2, (v0 + v1) / 2, (u1 - u0) / 2, (v1 - v0) / 2
            ring = [pt(cu + ru * math.cos(2 * math.pi * k / 64),
                       cv + rv * math.sin(2 * math.pi * k / 64)) for k in range(64)]
            ops.append(" ".join([f"{ring[0]} m"] + [f"{p} l" for p in ring[1:]]) + " h S")
        elif m.kind == "text" and m.text:
            ops.append(_text(m, w, h, f))
        out.append(" ".join(ops).encode("latin-1"))  # text bytes are already WinAnsi
    out.append(b"Q")
    return b"\n".join(out)


def _arrow_head(qx0, qy0, qx1, qy1, width, f):
    length = math.hypot(qx1 - qx0, qy1 - qy0) or 1.0
    ux, uy = (qx1 - qx0) / length, (qy1 - qy0) / length
    head = max(6.0, width * 4)
    bx, by = qx1 - ux * head * 1.2, qy1 - uy * head * 1.2
    a = f(bx - uy * head * 0.45, by + ux * head * 0.45)
    b = f(bx + uy * head * 0.45, by - ux * head * 0.45)
    tip = f(qx1, qy1)
    return (f"{tip[0]:.2f} {tip[1]:.2f} m {a[0]:.2f} {a[1]:.2f} l "
            f"{b[0]:.2f} {b[1]:.2f} l h f")


def _text(m, w, h, f):
    qx, qy = m.pts[0][0] * w, m.pts[0][1] * h
    a = math.radians(m.angle)
    along = (math.cos(a), math.sin(a))     # reading direction on the shown page
    up = (math.sin(a), -math.cos(a))       # "up" for the letters (y points down)
    qx, qy = qx + up[0] * m.size * 0.22, qy + up[1] * m.size * 0.22  # baseline, not bottom
    ox, oy = f(qx, qy)
    ax, ay = f(qx + along[0], qy + along[1])
    ux, uy = f(qx + up[0], qy + up[1])
    tm = (ax - ox, ay - oy, ux - ox, uy - oy, ox, oy)
    return ("BT /F1 {:.2f} Tf {:.4f} {:.4f} {:.4f} {:.4f} {:.2f} {:.2f} Tm ".format(
        m.size, *tm) + _pdf_text(m.text).decode("latin-1") + " Tj ET")
