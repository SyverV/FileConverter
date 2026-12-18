"""The page viewer inside the PDF tab: one page large, zoom, search, drawing.

Opens in place of the page grid (double-click a page); "Pages" or Esc goes back.
Drawings and highlights are stored on the page (Page.marks) and saved into
the PDF; they go into the same undo history as the other edits.
"""
import queue
import threading
import tkinter as tk
from tkinter import ttk

from . import marks, pdf, theme, widgets

MARGIN = 20
COL_W, COL_H = 186, 196  # the page column on the left: width, height per page
ZOOM_STEPS = [25, 33, 50, 67, 75, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400]
PX_PER_PT_100 = 96 / 72  # 100 % = the paper's real size on a normal screen
SIZES = {"S": (1.0, 10), "M": (2.5, 14), "L": (5.0, 22)}  # line width pt, text pt
DRAW_COLOURS = ["#e11d48", "#2563eb", "#16a34a", "#111827", "#f97316"]
MARK_COLOURS = ["#facc15", "#4ade80", "#38bdf8", "#f472b6"]
HIT, HIT_NOW = "#f97316", "#ea580c"
SELECT_COLOUR, SELECT_ALPHA = "#3b82f6", 0.35  # selected text, like a browser
TOOLS = [("pointer", "Select text (drag over words) and move the page (drag elsewhere)"),
         ("highlight", "Highlight: drag over text"), ("pen", "Pen: draw freely"),
         ("line", "Line"), ("arrow", "Arrow"), ("rect", "Box"), ("ellipse", "Circle"),
         ("text", "Text: click where it goes, type, press Enter"),
         ("eraser", "Eraser: click a drawing to remove it")]


def _packed_width(frame):
    """Width the packed children of a frame need, padding included."""
    import re
    total = 0
    for w in frame.pack_slaves():
        pad = [int(n) for n in re.findall(r"\d+", str(w.pack_info().get("padx", 0)))]
        total += w.winfo_reqwidth() + (pad[0] * 2 if len(pad) == 1 else sum(pad))
    return total


class Viewer:
    def __init__(self, tab):
        self.tab = tab
        self.root = tab.root
        self.index = 0
        self.zoom = "page"           # "page", "width" or percent
        self.tool = "pointer"
        self.colour = {"draw": DRAW_COLOURS[0], "highlight": MARK_COLOURS[0]}
        self.size = "M"
        self.shown = None            # (page key, photo, px per pt, x0, y0, w, h)
        self.cache = {}              # (src, number, rotate, dpi) -> PPM bytes
        self.photo = (None, None)    # (key + highlights, PhotoImage) on screen
        self.renders = queue.Queue()
        self.pending = None
        self.drag = None
        self.entry = None
        self.words = {}              # (src, number, rotate) -> words()
        self.query = ""
        self.hits = []               # [(page index, [box, ...]), ...]
        self.hit_now = -1
        self._resize_job = None
        self._render_job = None
        self.draw_shown = False
        self.sel = None              # (page key, first word, last word) of selected text
        self.mode = None             # what a left-drag does now: "select" or "pan"
        self._sel_job = None
        self.column_shown = bool(tab.saved.get("viewer_column", True))
        self._build()

    # ------------------------------------------------------------ layout

    def _build(self):
        self.frame = ttk.Frame(self.tab.frame)
        top = self.top = widgets.Toolbar(self.frame)
        top.pack(fill="x", padx=8, pady=(8, 0))
        b = self.btn = {}
        b["back"] = top.button("back", "Pages", self.close, tip="Back to all pages (Esc)")
        b["column"] = top.button("column", "", self.toggle_column,
                                 tip="Show or hide the page column on the left")
        top.line()
        b["prev"] = top.button("prev", "", lambda: self.step(-1),
                               tip="Previous page (Page Up); from page 1 to the last")
        self.page_box = ttk.Entry(top, width=4, justify="center")
        self.page_box.pack(side="left", padx=(2, 0), pady=6)
        self.page_box.bind("<Return>", self._typed_page)
        self.page_box.bind("<FocusIn>", lambda e: self.page_box.select_range(0, "end"))
        self.page_label = top.label(width=5)
        b["next"] = top.button("next", "", lambda: self.step(1),
                               tip="Next page (Page Down); from the last page to 1")
        top.line()
        b["zoom_out"] = top.button("zoom_out", "", lambda: self.step_zoom(-1),
                                   tip="Zoom out (Ctrl+minus, Ctrl+wheel)")
        self.zoom_label = top.label(width=6)
        b["zoom_in"] = top.button("zoom_in", "", lambda: self.step_zoom(1),
                                  tip="Zoom in (Ctrl+plus, Ctrl+wheel)")
        b["fit_width"] = top.button("fit_width", "", lambda: self.set_zoom("width"),
                                    tip="Fit the page's width")
        b["fit_page"] = top.button("fit_page", "", lambda: self.set_zoom("page"),
                                   tip="Show the whole page (Ctrl+0)")
        self.rotate_line = top.line()
        b["left"] = top.button("rotate_left", "", lambda: self.rotate(-90),
                               tip="Rotate this page left")
        b["right"] = top.button("rotate_right", "", lambda: self.rotate(90),
                                tip="Rotate this page right")
        top.line()
        b["draw"] = top.button("pen", "Draw", self.toggle_draw,
                               tip="Show the drawing tools: highlight, pen, shapes, text")
        b["copy"] = top.button("copy", "", self.copy_selection, side="right",
                               tip="Copy the selected text, or the whole page's text "
                                   "(OCR text too)")
        top.line(side="right")
        b["down"] = top.button("down", "", lambda: self.next_hit(1), side="right",
                               tip="Next match (Enter)")
        b["up"] = top.button("up", "", lambda: self.next_hit(-1), side="right",
                             tip="Previous match (Shift+Enter)")
        self.hit_label = top.label(side="right")  # "3 of 12", as wide as needed
        self.search = ttk.Entry(top, width=18)
        self.search.pack(side="right", padx=(4, 2), pady=6)
        top.label("\ue721" if widgets.icon_font(self.root) else "Find", side="right")
        if widgets.icon_font(self.root):
            top.labels[-1].configure(font=(widgets.icon_font(self.root), 11))
        top.bind("<Configure>", lambda e: self.root.after_idle(self._fit_top))
        self.search.bind("<Return>", lambda e: self.next_hit(1))
        self.search.bind("<Shift-Return>", lambda e: self.next_hit(-1))
        self.search.bind("<Escape>", lambda e: (self.canvas.focus_set(), "break")[1])

        # The drawing tools: a second line that opens under the first (Draw button).
        tools = self.tools = widgets.Toolbar(self.frame)
        self.tool_btn = {}
        for name, tip in TOOLS:
            self.tool_btn[name] = tools.button(name, "", lambda n=name: self.set_tool(n),
                                               tip=tip)
            if name == "pointer":
                tools.line()
        tools.line()
        self.swatch_bar = tools
        self.draw_swatches = [tools.swatch(c, self.set_colour) for c in DRAW_COLOURS]
        self.mark_swatches = [tools.swatch(c, self.set_colour) for c in MARK_COLOURS]
        tools.line()
        self.size_btn = {}
        for key, tip in (("S", "Thin lines, small text"), ("M", "Medium"),
                         ("L", "Thick lines, big text")):
            sb = tools.button("dot", key, lambda k=key: self.set_size(k), tip=tip)
            sb.icon.pack_forget()
            sb.text.pack_configure(padx=10)
            self.size_btn[key] = sb
        tools.line()
        self.undo_btn = tools.button("undo", "Undo", self.undo, tip="Undo (Ctrl+Z)")
        self.clear_btn = tools.button("clear", "Clear page", self.clear_marks,
                                      tip="Remove all drawings and highlights on this page")
        self.hint = tools.label("", side="right")

        box = self.box = ttk.Frame(self.frame)
        box.pack(fill="both", expand=True, padx=8, pady=(4, 4))
        # Page column on the left (like a browser's PDF viewer): click to go there.
        self.column_box = ttk.Frame(box)
        self.column = tk.Canvas(self.column_box, width=COL_W, highlightthickness=0,
                                background=theme.colours()["bar"])
        col_bar = ttk.Scrollbar(self.column_box, orient="vertical",
                                command=self.column.yview)
        self.column.configure(yscrollcommand=col_bar.set)
        self.column.pack(side="left", fill="y")
        col_bar.pack(side="left", fill="y")
        self.column.bind("<Button-1>", self._column_click)
        self.column.bind("<MouseWheel>",
                         lambda e: self.column.yview_scroll(-1 * (e.delta // 120), "units"))
        if self.column_shown:
            self.column_box.pack(side="left", fill="y", padx=(0, 6))
        self.canvas = tk.Canvas(box, highlightthickness=0, takefocus=True,
                                background=theme.colours()["bg"])
        ys = ttk.Scrollbar(box, orient="vertical", command=self.canvas.yview)
        xs = ttk.Scrollbar(box, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        ys.pack(side="right", fill="y")
        xs.pack(side="bottom", fill="x")
        self.canvas.pack(side="left", fill="both", expand=True)

        c = self.canvas
        c.bind("<Configure>", self._on_resize)
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<MouseWheel>", self._wheel)
        c.bind("<Shift-MouseWheel>",
               lambda e: c.xview_scroll(-1 * (e.delta // 120), "units"))
        c.bind("<Motion>", self._hover)
        c.bind("<Double-1>", self.select_word)
        c.bind("<Button-3>", self._context_menu)
        # the middle button always moves the page
        c.bind("<ButtonPress-2>", lambda e: c.scan_mark(e.x, e.y))
        c.bind("<B2-Motion>", lambda e: c.scan_dragto(e.x, e.y, gain=1))
        for widget in (c, self.frame):
            widget.bind("<Escape>", lambda e: self._escape())
            widget.bind("<Prior>", lambda e: self.step(-1))
            widget.bind("<Next>", lambda e: self.step(1))
            widget.bind("<Control-plus>", lambda e: self.step_zoom(1))
            widget.bind("<Control-equal>", lambda e: self.step_zoom(1))
            widget.bind("<Control-minus>", lambda e: self.step_zoom(-1))
            widget.bind("<Control-Key-0>", lambda e: self.set_zoom("page"))
            widget.bind("<Control-z>", lambda e: self.undo())
            widget.bind("<Control-c>", lambda e: self.copy_selection())
            widget.bind("<Control-a>", lambda e: self.select_all_text())
            widget.bind("<Control-f>", lambda e: self.focus_search())
        c.bind("<Left>", lambda e: self.step(-1))
        c.bind("<Right>", lambda e: self.step(1))
        c.bind("<Up>", lambda e: c.yview_scroll(-1, "units"))
        c.bind("<Down>", lambda e: c.yview_scroll(1, "units"))
        self.set_tool("pointer")
        self.set_size("M")
        self.btn["column"].set_active(self.column_shown)
        if self.tab.saved.get("viewer_draw"):
            self.toggle_draw()

    def apply_theme(self):
        self.canvas.configure(background=theme.colours()["bg"])
        self.top.recolour()
        self.tools.recolour()
        self.draw_column()
        self.redraw()

    # ------------------------------------------------------------ open / close

    def open(self, index):
        self.index = max(0, min(index, len(self.tab.pages) - 1))
        self.shown = None
        self.refresh()
        self.canvas.focus_set()

    def shutdown(self):
        """The window is closing: stop waiting for pictures."""
        for job in (self._render_job, self._resize_job):
            if job:
                try:
                    self.root.after_cancel(job)
                except tk.TclError:
                    pass

    def _escape(self):
        if self._selected():  # first Esc clears the selection, the next goes back
            self._set_selection(None)
            return "break"
        return self.close()

    def close(self):
        self._cancel_text()
        self.tab.close_viewer(self.index)

    @property
    def page(self):
        return self.tab.pages[self.index] if self.tab.pages else None

    def refresh(self):
        """After the pages changed (edit, undo, OCR): show the current page again."""
        if not self.tab.pages:
            self.close()
            return
        self.index = max(0, min(self.index, len(self.tab.pages) - 1))
        n = len(self.tab.pages)
        self.page_box.delete(0, "end")
        self.page_box.insert(0, str(self.index + 1))
        self.page_label.configure(text=f"/ {n}")
        self.btn["prev"].set_enabled(n > 1)  # they wrap around, so only one page stops them
        self.btn["next"].set_enabled(n > 1)
        self.draw_column()
        self.undo_btn.set_enabled(bool(self.tab.history) and not self.tab.busy())
        self.clear_btn.set_enabled(bool(self.page.marks) and not self.tab.busy())
        free = not self.tab.busy()
        for key in ("left", "right"):
            self.btn[key].set_enabled(free)
        self._render()
        self._prefetch_words()
        self.tab._update_status()

    def step(self, direction):
        """Next or previous page, wrapping around at the ends."""
        n = len(self.tab.pages)
        if n:
            self.go((self.index + direction) % n)
        return "break"

    def _typed_page(self, e=None):
        try:
            n = int(self.page_box.get().strip())
        except ValueError:
            n = self.index + 1
        self.go(max(1, min(n, len(self.tab.pages))) - 1)
        self.refresh()
        self.canvas.focus_set()
        return "break"

    # ------------------------------------------------------------ page column

    def _fit_top(self):
        """Shrink the top line step by step when the window is too narrow for it."""
        top, b = self.top, self.btn
        optional = [  # (widget, how it is packed), in the order they come back
            (b["fit_width"], {"side": "left", "padx": 2, "pady": 3, "before": b["fit_page"]}),
            (self.rotate_line, {"side": "left", "fill": "y", "padx": 6, "pady": 7,
                                "after": b["fit_page"]}),
            (b["left"], {"side": "left", "padx": 2, "pady": 3, "after": self.rotate_line}),
            (b["right"], {"side": "left", "padx": 2, "pady": 3, "after": b["left"]}),
            (b["up"], {"side": "right", "padx": 2, "pady": 3, "before": self.hit_label}),
            (b["down"], {"side": "right", "padx": 2, "pady": 3, "before": b["up"]}),
        ]
        steps = [
            lambda: ([b[k].set_compact(True) for k in ("back", "draw")],
                     self.search.configure(width=11)),
            lambda: [w.pack_forget() for w, _ in optional[:4]],
            lambda: [w.pack_forget() for w, _ in optional[4:]],
        ]
        # back to full size first
        for k in ("back", "draw"):
            b[k].set_compact(False)
        self.search.configure(width=18)
        for w, how in optional:
            if not w.winfo_ismapped():
                w.pack(**how)
        for step in steps:
            top.update_idletasks()
            if _packed_width(top) <= top.winfo_width():
                break
            step()

    def toggle_draw(self):
        """Open or close the drawing tools line; closing goes back to the pointer."""
        if self.draw_shown:
            self.set_tool("pointer")  # closes the line
        else:
            self.tools.pack(fill="x", padx=8, pady=(4, 0), before=self.box)
            self._draw_line_changed(True)

    def _close_draw(self):
        if self.draw_shown:
            self.tools.pack_forget()
            self._draw_line_changed(False)

    def _draw_line_changed(self, shown):
        self.draw_shown = shown
        self.tab.saved["viewer_draw"] = shown
        self.btn["draw"].set_active(shown)
        if self.zoom in ("page", "width"):
            self.root.after(50, self._render)

    def toggle_column(self):
        shown = self.column_shown
        if shown:
            self.column_box.pack_forget()
        else:
            self.column_box.pack(side="left", fill="y", padx=(0, 6), before=self.canvas)
        self.column_shown = not shown
        self.tab.saved["viewer_column"] = not shown
        self.btn["column"].set_active(not shown)
        self.draw_column()
        if self.zoom in ("page", "width"):
            self.root.after(50, self._render)

    def draw_column(self):
        c = self.column
        if not self.column_shown:
            return
        col = theme.colours()
        c.configure(background=col["bar"])
        c.delete("all")
        for i, page in enumerate(self.tab.pages):
            top = i * COL_H
            if i == self.index:
                c.create_rectangle(6, top + 4, COL_W - 6, top + COL_H - 4, fill=col["sel_bg"],
                                   outline=col["sel_line"], width=2)
            self.tab.draw_thumb(c, page, COL_W / 2, top + 10 + 78)
            c.create_text(COL_W / 2, top + COL_H - 16, text=str(i + 1),
                          font=("Segoe UI", 9, "bold" if i == self.index else "normal"),
                          fill=col["text"] if i == self.index else col["muted"])
        c.configure(scrollregion=(0, 0, COL_W, len(self.tab.pages) * COL_H))
        self._column_follow()

    def _column_follow(self):
        """Scroll the column so the current page is in view."""
        total = len(self.tab.pages) * COL_H
        if not total:
            return
        top, bottom = (v * total for v in self.column.yview())
        y0, y1 = self.index * COL_H, (self.index + 1) * COL_H
        if y0 < top or y1 > bottom:
            self.column.yview_moveto(max(0, (y0 - (bottom - top - COL_H) / 2) / total))

    def _column_click(self, e):
        i = int(self.column.canvasy(e.y) // COL_H)
        if 0 <= i < len(self.tab.pages):
            self.go(i)
        self.canvas.focus_set()

    def go(self, index):
        if 0 <= index < len(self.tab.pages) and index != self.index:
            self._cancel_text()
            self.index = index
            self.canvas.yview_moveto(0)
            self.refresh()
        return "break"

    # ------------------------------------------------------------ zoom and pictures

    def _key(self, page=None):
        p = page or self.page
        return (p.src, p.number, p.rotate)

    def _scale(self):
        """Pixels per point for the current zoom."""
        try:
            w, h = pdf.page_size(self.page, self.tab.work)
        except pdf.PdfError:
            w, h = pdf.A4
        cw = max(self.canvas.winfo_width() - 2 * MARGIN, 100)
        ch = max(self.canvas.winfo_height() - 2 * MARGIN, 100)
        if self.zoom == "width":
            return cw / w
        if self.zoom == "page":
            return min(cw / w, ch / h)
        return self.zoom / 100 * PX_PER_PT_100

    def percent(self):
        return round(self._scale() / PX_PER_PT_100 * 100)

    def set_zoom(self, zoom):
        self.zoom = zoom
        self._render()
        return "break"

    def step_zoom(self, direction):
        now = self.percent()
        if direction > 0:
            nxt = next((z for z in ZOOM_STEPS if z > now), ZOOM_STEPS[-1])
        else:
            nxt = next((z for z in reversed(ZOOM_STEPS) if z < now), ZOOM_STEPS[0])
        return self.set_zoom(nxt)

    def _render(self):
        page = self.page
        if page is None:
            return
        scale = self._scale()
        dpi = round(scale * 72, 1)
        key = self._key() + (dpi,)
        self.zoom_label.configure(text=f"{self.percent()} %")
        if key in self.cache:
            self._show(key, scale)
            return
        if self.pending == key:
            return
        self.pending = key
        work = self.tab.work

        def run():
            try:
                data = pdf.render_page(page, work, dpi)
            except pdf.PdfError as e:
                data = e
            self.renders.put((key, data, scale))
        threading.Thread(target=run, daemon=True).start()
        if self._render_job is None:  # one waiting loop is enough
            self._render_job = self.root.after(30, self._poll_render)

    def _poll_render(self):
        try:
            key, data, scale = self.renders.get_nowait()
        except queue.Empty:
            self._render_job = self.root.after(30, self._poll_render)
            return
        # more pictures on the way (zoomed again quickly): keep waiting for them
        self._render_job = (self.root.after(30, self._poll_render)
                            if self.pending else None)
        if self.pending == key:
            self.pending = None
        if isinstance(data, Exception):
            self.tab._update_status(f"Could not show the page: {data}")
            return
        if len(self.cache) > 6:  # keep a few pages and zooms, not every one
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = data
        if self.page and key[:3] == self._key():
            keep = (self.canvas.xview()[0], self.canvas.yview()[0])
            self._show(key, scale)
            self.canvas.xview_moveto(keep[0])
            self.canvas.yview_moveto(keep[1])

    def _picture(self, key):
        """PhotoImage of the rendered page with this page's highlights mixed in."""
        # one band per line, spaces included, like a browser's selection
        boxes = tuple((b, SELECT_COLOUR, SELECT_ALPHA)
                      for b in pdf.line_boxes(self._selected()))
        full = key + (marks.highlights(self.page.marks), boxes)
        if self.photo[0] != full:
            data = marks.blend(self.cache[key], self.page.marks, boxes)
            self.photo = (full, tk.PhotoImage(data=data, format="ppm"))
        return self.photo[1]

    def _show(self, key, scale):
        try:
            photo = self._picture(key)
        except (KeyError, tk.TclError):
            return
        w, h = photo.width(), photo.height()
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        x0 = max(MARGIN, (cw - w) / 2)
        y0 = max(MARGIN, (ch - h) / 2) if self.zoom == "page" else MARGIN
        self.shown = (key[:3], photo, w / pdf.page_size(self.page, self.tab.work)[0],
                      x0, y0, w, h)
        self.canvas.configure(scrollregion=(0, 0, max(cw, w + 2 * x0), max(ch, h + y0 + MARGIN)))
        self.redraw()

    def _on_resize(self, event):
        if self.zoom in ("page", "width"):
            if self._resize_job:
                self.root.after_cancel(self._resize_job)
            self._resize_job = self.root.after(200, self._render)
        elif self.shown:
            self._render()

    def _wheel(self, e):
        if e.state & 0x4:  # Ctrl: zoom
            self.step_zoom(1 if e.delta > 0 else -1)
        else:
            self.canvas.yview_scroll(-1 * (e.delta // 120), "units")
        return "break"

    # ------------------------------------------------------------ drawing on screen

    def redraw(self):
        c = self.canvas
        c.delete("all")
        if not self.shown or self.shown[0] != self._key():
            return
        _, photo, scale, x0, y0, w, h = self.shown
        col = theme.colours()
        c.create_image(x0, y0, image=photo, anchor="nw")
        c.create_rectangle(x0, y0, x0 + w, y0 + h, outline=col["tile_line"])
        marks.draw(c, self.page.marks, x0, y0, w, h, scale)
        for n, (i, boxes) in enumerate(self.hits):
            if i != self.index:
                continue
            now = n == self.hit_now
            for u0, v0, u1, v1 in boxes:
                c.create_rectangle(x0 + u0 * w - 2, y0 + v0 * h - 2, x0 + u1 * w + 2,
                                   y0 + v1 * h + 2, outline=HIT_NOW if now else HIT,
                                   width=3 if now else 1.5, tags="hit")
        self.clear_btn.set_enabled(bool(self.page.marks) and not self.tab.busy())

    def _uv(self, e):
        """(u, v) of the mouse on the page, 0..1 (may be outside)."""
        _, _, _, x0, y0, w, h = self.shown
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        return (x - x0) / w, (y - y0) / h

    def _xy(self, u, v):
        _, _, _, x0, y0, w, h = self.shown
        return x0 + u * w, y0 + v * h

    # ------------------------------------------------------------ tools

    def set_tool(self, name):
        self._cancel_text()
        self.tool = name
        if name == "pointer":  # back to the pointer: the drawing line closes
            self._close_draw()
        for n, b in self.tool_btn.items():
            b.set_active(n == name)
        marking = name == "highlight"
        drawing = name not in ("pointer", "eraser")
        for sw in self.draw_swatches:
            sw.pack_forget()
        for sw in self.mark_swatches:
            sw.pack_forget()
        anchor = self.tools.lines[2]  # colours sit between the 2nd and 3rd line
        for sw in (self.mark_swatches if marking else self.draw_swatches if drawing else []):
            sw.pack(side="left", padx=2, pady=8, before=anchor)
        self.tools.chosen = self.colour["highlight" if marking else "draw"]
        self.tools.recolour()
        for b in self.size_btn.values():
            b.set_enabled(drawing and not marking)
        cursor = {"pointer": "fleur", "text": "xterm", "eraser": "X_cursor"}.get(name, "crosshair")
        self.canvas.configure(cursor=cursor)
        hints = {"pointer": "Drag over text to select it; drag elsewhere to move the page.",
                 "highlight": "Drag over the text to highlight it.",
                 "text": "Click where the text goes.",
                 "eraser": "Click a drawing to remove it."}
        self.hint.configure(text=hints.get(name, "Drag on the page to draw."))
        self.canvas.focus_set()

    def set_colour(self, colour):
        self.colour["highlight" if colour in MARK_COLOURS else "draw"] = colour
        self.tools.chosen = colour
        self.tools.recolour()
        if self.tool in ("pointer", "eraser"):
            self.set_tool("pen")

    def set_size(self, key):
        self.size = key
        for k, b in self.size_btn.items():
            b.set_active(k == key)

    def _press(self, e):
        self.canvas.focus_set()
        if not self.shown or self.tab.busy():
            return
        if self.tool == "pointer":
            u, v = self._uv(e)
            i = self._word_at(u, v)
            if i is None:  # no text here: drag moves the page, a click clears
                self.mode = "pan"
                self.canvas.scan_mark(e.x, e.y)
                self._set_selection(None)
            else:
                self.mode = "select"
                if e.state & 0x1 and self.sel and self.sel[0] == self._key():
                    self._set_selection((self.sel[1], i))  # Shift+click extends
                else:
                    self._set_selection((i, i))
            return
        u, v = self._uv(e)
        if self.tool == "eraser":
            _, _, scale, _, _, w, h = self.shown
            i = marks.hit(self.page.marks, u, v, w, h, scale)
            if i is not None:
                left = self.page.marks[:i] + self.page.marks[i + 1:]
                self._commit(left)
            return
        if not (0 <= u <= 1 and 0 <= v <= 1):
            return
        if self.tool == "text":
            self._start_text(u, v)
            return
        self.drag = [(u, v)]

    def _motion(self, e):
        if self.tool == "pointer" and self.shown:
            if self.mode == "pan":
                self.canvas.scan_dragto(e.x, e.y, gain=1)
            elif self.mode == "select" and self.sel:
                j = self._word_near(*self._uv(e))
                if j is not None:
                    self._set_selection((self.sel[1], j))
                self._autoscroll(e)
            return
        if not self.drag:
            return
        u, v = self._uv(e)
        u, v = min(1.0, max(0.0, u)), min(1.0, max(0.0, v))
        if self.tool == "pen":
            self.drag.append((u, v))
        else:
            self.drag[1:] = [(u, v)]
        self.canvas.delete("preview")
        _, _, scale, x0, y0, w, h = self.shown
        marks.draw(self.canvas, [self._mark(self.drag)], x0, y0, w, h, scale, tag="preview",
                   blended=False)

    def _release(self, e):
        self.mode = None
        if not self.drag:
            return
        pts, self.drag = self.drag, None
        self.canvas.delete("preview")
        _, _, _, _, _, w, h = self.shown
        if len(pts) < 2 or max(abs(pts[-1][0] - pts[0][0]) * w,
                               abs(pts[-1][1] - pts[0][1]) * h) < 3:
            return  # a click, not a drag
        self._commit(self.page.marks + (self._mark(pts),))

    def _mark(self, pts):
        width, _ = SIZES[self.size]
        if self.tool == "highlight":
            return marks.Mark("highlight", (pts[0], pts[-1]), self.colour["highlight"])
        if self.tool == "pen":
            return marks.Mark("pen", tuple(pts), self.colour["draw"], width)
        return marks.Mark(self.tool, (pts[0], pts[-1]), self.colour["draw"], width)

    def _commit(self, new_marks):
        index = self.index
        self.tab._edit(lambda: pdf.set_marks(self.tab.pages, index, new_marks))
        self.refresh()

    def _hover(self, e):
        if self.tool == "pointer" and self.shown and self.mode is None:
            over = self._word_at(*self._uv(e)) is not None
            self.canvas.configure(cursor="xterm" if over else "fleur")
        if self.tool == "eraser" and self.shown:
            u, v = self._uv(e)
            _, _, scale, _, _, w, h = self.shown
            over = marks.hit(self.page.marks, u, v, w, h, scale) is not None
            self.canvas.configure(cursor="X_cursor" if over else "arrow")

    # ------------------------------------------------------------ selecting text

    def _prefetch_words(self):
        """Read the page's word positions in the background, ready for selecting."""
        page, work, key = self.page, self.tab.work, self._key()
        if key in self.words:
            return

        def run():
            try:
                found = pdf.words(page, work)
            except pdf.PdfError:
                found = []
            self.words.setdefault(key, found)
        threading.Thread(target=run, daemon=True).start()

    def _page_words(self):
        key = self._key()
        if key not in self.words:
            try:
                self.words[key] = pdf.words(self.page, self.tab.work)
            except pdf.PdfError:
                self.words[key] = []
        return self.words[key]

    def _word_at(self, u, v, pad=4):
        """Index of the word under (u, v), a few pixels' slack, or None."""
        if not self.shown:
            return None
        _, _, _, _, _, w, h = self.shown
        pu, pv = pad / w, pad / h
        for i, word in enumerate(self._page_words()):
            u0, v0, u1, v1 = word[1]
            if u0 - pu <= u <= u1 + pu and v0 - pv <= v <= v1 + pv:
                return i
        return None

    def _word_near(self, u, v):
        """The word nearest (u, v); being on the same line counts most."""
        best, best_d = None, None
        _, _, _, _, _, w, h = self.shown
        for i, word in enumerate(self._page_words()):
            u0, v0, u1, v1 = word[1]
            dx = max(u0 - u, 0, u - u1) * w
            dy = max(v0 - v, 0, v - v1) * h
            d = dx + 4 * dy
            if best_d is None or d < best_d:
                best, best_d = i, d
        return best

    def _selected(self):
        """The selected words on the page shown, in reading order."""
        if not self.sel or not self.page or self.sel[0] != self._key():
            return []
        a, b = sorted(self.sel[1:])
        return self._page_words()[a:b + 1]

    def _set_selection(self, ends):
        new = (self._key(),) + tuple(ends) if ends else None
        if new == self.sel:
            return
        self.sel = new
        if not self._sel_job:  # at most ~30 redraws a second while dragging
            self._sel_job = self.root.after(30, self._redraw_selection)

    def _redraw_selection(self):
        self._sel_job = None
        if self.shown and self.page:
            self._render()
        n = len(self._selected())
        if n:
            self.tab._update_status(f"{n} word{'s' if n != 1 else ''} selected   ·   "
                                    "Ctrl+C copies   ·   right-click to copy or highlight")
        else:
            self.tab._update_status()

    def _autoscroll(self, e):
        h = self.canvas.winfo_height()
        if e.y < 20:
            self.canvas.yview_scroll(-1, "units")
        elif e.y > h - 20:
            self.canvas.yview_scroll(1, "units")

    def select_word(self, e):
        if self.tool != "pointer" or not self.shown:
            return
        i = self._word_at(*self._uv(e))
        if i is not None:
            self._set_selection((i, i))
        return "break"

    def select_all_text(self):
        words = self._page_words()
        if words:
            self._set_selection((0, len(words) - 1))
        elif self.page:
            self.tab._update_status("This page has no text to select. Use OCR on a scan first.")
        return "break"

    def copy_selection(self):
        chosen = self._selected()
        if not chosen:
            return self.copy_text()
        text = pdf.selected_text(chosen)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.tab._update_status(f"Copied {len(chosen)} word{'s' if len(chosen) != 1 else ''}.")
        return "break"

    def highlight_selection(self):
        chosen = self._selected()
        if not chosen:
            return
        pad = 1.5 / max(1, self.shown[6])  # a hair above and below the letters
        new = tuple(marks.Mark("highlight", ((u0, v0 - pad), (u1, v1 + pad)),
                               self.colour["highlight"])
                    for u0, v0, u1, v1 in pdf.line_boxes(chosen))
        self.sel = None
        self._commit(self.page.marks + new)

    def _context_menu(self, e):
        if self.tool != "pointer" or not self.shown:
            return
        i = self._word_at(*self._uv(e))
        inside = i is not None and any(w is self._page_words()[i] for w in self._selected())
        if i is not None and not inside:
            self._set_selection((i, i))
        has = bool(self._selected())
        m = tk.Menu(self.root, tearoff=False, **theme.menu_options())
        m.add_command(label="Copy", accelerator="Ctrl+C", command=self.copy_selection,
                      state="normal" if has else "disabled")
        m.add_command(label="Highlight", command=self.highlight_selection,
                      state="normal" if has and not self.tab.busy() else "disabled")
        m.add_separator()
        m.add_command(label="Select all text on this page", accelerator="Ctrl+A",
                      command=self.select_all_text)
        m.add_command(label="Copy all text on this page", command=self.copy_text)
        m.tk_popup(e.x_root, e.y_root)

    # ------------------------------------------------------------ text tool

    def _start_text(self, u, v):
        self._cancel_text()
        _, _, scale, *_ = self.shown
        _, size = SIZES[self.size]
        entry = tk.Entry(self.canvas, font=("Helvetica", -max(6, int(size * scale))),
                         fg=self.colour["draw"], relief="solid", bd=1, width=24)
        x, y = self._xy(u, v)
        win = self.canvas.create_window(x, y, window=entry, anchor="sw")
        self.entry = (entry, win, u, v, size)
        entry.focus_set()
        entry.bind("<Return>", lambda e: self._finish_text())
        entry.bind("<Escape>", lambda e: (self._cancel_text(), "break")[1])
        entry.bind("<FocusOut>", lambda e: self._finish_text())

    def _finish_text(self):
        if not self.entry:
            return
        entry, win, u, v, size = self.entry
        text = entry.get().strip()
        self._cancel_text()
        if text:
            m = marks.Mark("text", ((u, v),), self.colour["draw"], 1.0, text, size)
            self._commit(self.page.marks + (m,))
        self.canvas.focus_set()

    def _cancel_text(self):
        if self.entry:
            entry, win = self.entry[:2]
            self.entry = None
            self.canvas.delete(win)
            entry.destroy()

    # ------------------------------------------------------------ page edits

    def rotate(self, degrees):
        index = self.index
        self.tab._edit(lambda: pdf.rotate(self.tab.pages, [index], degrees))
        self.refresh()

    def undo(self):
        self._cancel_text()
        self.tab.undo()
        self.refresh()
        return "break"

    def clear_marks(self):
        if self.page.marks:
            self._commit(())

    # ------------------------------------------------------------ search and text

    def focus_search(self):
        self.search.focus_set()
        self.search.select_range(0, "end")
        return "break"

    def next_hit(self, direction):
        query = self.search.get().strip()
        if not query:
            return "break"
        if query != self.query:
            self.query = query
            self.hit_label.configure(text="Searching…")
            pages, work = list(self.tab.pages), self.tab.work
            result = queue.Queue()

            def run():
                hits = []
                for i, p in enumerate(pages):
                    key = (p.src, p.number, p.rotate)
                    try:
                        if key not in self.words:
                            self.words[key] = pdf.words(p, work)
                        hits += [(i, boxes) for boxes in pdf.find(self.words[key], query)]
                    except pdf.PdfError:
                        pass
                result.put(hits)
            threading.Thread(target=run, daemon=True).start()

            def wait():
                try:
                    self.hits = result.get_nowait()
                except queue.Empty:
                    self.root.after(50, wait)
                    return
                # start at the first match on or after this page
                self.hit_now = next((n for n, (i, _) in enumerate(self.hits)
                                     if i >= self.index), 0) - 1
                self._jump(1)
            wait()
        else:
            self._jump(direction)
        return "break"

    def _jump(self, direction):
        if not self.hits:
            self.hit_now = -1
            no_text = all(not self.words.get(self._key(p)) for p in self.tab.pages)
            self.hit_label.configure(text="Not found")
            self.tab._update_status(
                f"“{self.query}” was not found." + (
                    " These pages have no text: use OCR first." if no_text else
                    " Scanned pages need OCR before they can be searched."))
            self.redraw()
            return
        self.hit_now = (self.hit_now + direction) % len(self.hits)
        i, boxes = self.hits[self.hit_now]
        self.hit_label.configure(text=f"{self.hit_now + 1} of {len(self.hits)}")
        if i != self.index:
            self.index = i
            self.refresh()
        self.redraw()
        self.root.after(50, lambda: self._scroll_to(boxes[0]))

    def _scroll_to(self, b):
        if not self.shown:
            self.root.after(50, lambda: self._scroll_to(b))
            return
        x, y = self._xy((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        sr = [float(v) for v in str(self.canvas.cget("scrollregion")).split()]
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if sr and sr[2] > cw:
            self.canvas.xview_moveto(max(0, (x - cw / 2) / sr[2]))
        if sr and sr[3] > ch:
            self.canvas.yview_moveto(max(0, (y - ch / 2) / sr[3]))

    def copy_text(self):
        try:
            text = pdf.page_text(self.page, self.tab.work)
        except pdf.PdfError as e:
            self.tab._update_status(f"Could not read the text: {e}")
            return
        if not text.strip():
            self.tab._update_status("This page has no text. Use OCR to make a scan readable.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.tab._update_status(f"Copied {len(text)} characters from page {self.index + 1}.")
