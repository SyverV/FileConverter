"""The "PDF pages" tab: a grid of page pictures to pick, drag, rotate and delete."""
import os
import queue
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, formats, marks, pdf, theme, tools, widgets

TILE_W, TILE_H = 178, 214
IMG_BOX = 156
DRAG_START = 6  # px the mouse must move before a click becomes a drag
OPEN_TYPES = [("PDF files and pictures",
               "*.pdf " + " ".join("*." + e for e in sorted(pdf.IMAGE_EXTS))),
              ("PDF files", "*.pdf"), ("All files", "*.*")]


class PdfTab:
    def __init__(self, parent, root, saved, on_tools_changed=None):
        self.root = root
        self.saved = saved
        self.frame = ttk.Frame(parent)
        self.pages = []
        self.selected = set()
        self.anchor = None
        self.history = []
        self.dirty = False
        self.origins = {}      # work copy -> original path
        self.thumbs = {}       # (src, number) -> PPM bytes
        self.photos = {}       # (src, number, rotate) -> PhotoImage
        self.work = None
        self.events = queue.Queue()
        self.thumb_jobs = queue.Queue()
        self.job = None
        self.stop = False
        self.press = None
        self.dragging = False
        self.on_tools_changed = on_tools_changed
        self._build()
        threading.Thread(target=self._thumb_worker, daemon=True).start()
        self._poll_job = self.root.after(100, self._poll)

    # ------------------------------------------------------------ layout

    def _build(self):
        f = self.frame
        # The grid (with its toolbar) and the viewer take turns in this place.
        self.grid_area = ttk.Frame(f)
        self.grid_area.pack(fill="both", expand=True)
        bar = self.toolbar = widgets.Toolbar(self.grid_area)
        bar.pack(fill="x", padx=8, pady=(8, 4))
        b = self.btn = {}
        b["add"] = bar.button("add", "Add", self.ask_files,
                              tip="Add PDFs or pictures (pictures become A4 pages)")
        b["clear"] = bar.button("clear", "Close all", self.clear, tip="Remove all pages")
        bar.line()
        b["left"] = bar.button("rotate_left", "Left", lambda: self.rotate(-90),
                               tip="Rotate the picked pages left (Ctrl+L)")
        b["right"] = bar.button("rotate_right", "Right", lambda: self.rotate(90),
                                tip="Rotate the picked pages right (Ctrl+R)")
        b["delete"] = bar.button("delete", "Delete", self.delete,
                                 tip="Delete the picked pages (Del)")
        bar.line()
        b["undo"] = bar.button("undo", "Undo", self.undo, tip="Undo the last change (Ctrl+Z)")
        bar.line()
        b["ocr"] = bar.button("search", "OCR", self.ocr,
                              tip="Make scanned pages searchable (the picked ones, or all)")
        b["save"] = bar.button("save", "Save PDF…", self.save_all, side="right", accent=True,
                               tip="Save all pages as a PDF (Ctrl+S)")
        b["save_part"] = bar.button("save_part", "Save picked…", self.save_selected,
                                    side="right", tip="Save only the picked pages as a PDF")

        box = ttk.Frame(self.grid_area)
        box.pack(fill="both", expand=True, padx=8, pady=4)
        self.canvas = tk.Canvas(box, background=theme.colours()["bg"], highlightthickness=0,
                                takefocus=True)
        bar_y = ttk.Scrollbar(box, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=bar_y.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar_y.pack(side="right", fill="y")

        c = self.canvas
        c.bind("<Configure>", lambda e: self.redraw())
        c.bind("<ButtonPress-1>", self._press)
        c.bind("<B1-Motion>", self._motion)
        c.bind("<ButtonRelease-1>", self._release)
        c.bind("<Double-1>", self._double)
        c.bind("<Button-3>", self._menu)
        c.bind("<MouseWheel>", lambda e: c.yview_scroll(-1 * (e.delta // 120), "units"))
        c.bind("<Delete>", lambda e: self.delete())
        c.bind("<Control-a>", lambda e: self.select_all())
        c.bind("<Control-z>", lambda e: self.undo())
        c.bind("<Control-r>", lambda e: self.rotate(90))
        c.bind("<Control-l>", lambda e: self.rotate(-90))
        c.bind("<Control-s>", lambda e: self.save_all())
        c.bind("<Control-f>", lambda e: self.open_viewer(min(self.selected, default=0),
                                                         search=True))
        c.bind("<Return>", lambda e: self.selected and self.open_viewer(min(self.selected)))

        act = self.act = ttk.Frame(f)
        act.pack(fill="x", padx=8)
        self.cancel_btn = ttk.Button(act, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left")
        self.progress = ttk.Progressbar(act, maximum=1.0)
        self.progress.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.status = ttk.Label(f, text="Add a PDF to start. Pictures become A4 pages.")
        self.status.pack(fill="x", padx=8)

        ttk.Frame(f, height=6).pack(fill="x")
        self.tool_sep = ttk.Separator(f)
        self.tool_frame = ttk.Frame(f)
        self.viewer = None
        self.check_tools()

    def check_tools(self):
        """Show the helper programs only when one is missing (with Install)."""
        for w in self.tool_frame.winfo_children():
            w.destroy()
        missing = [n for n in ("qpdf", "poppler", "tesseract") if not tools.find(n)]
        langs = tools.ocr_languages()[1] if "tesseract" not in missing else "x"
        if not missing and langs:
            self.tool_sep.pack_forget()
            self.tool_frame.pack_forget()
            return
        self.tool_sep.pack(fill="x", padx=8, pady=(6, 2))
        self.tool_frame.pack(fill="x", padx=8, pady=(0, 8))
        for name in missing:
            box = ttk.Frame(self.tool_frame)
            box.pack(side="left", padx=(0, 18))
            ttk.Label(box, text=f"{name} missing ({tools.PURPOSE[name]})",
                      style="Warn.TLabel").pack(side="left")
            ttk.Button(box, text="Install…", command=lambda n=name: self._install(n)).pack(
                side="left", padx=(6, 0))
        if not langs:
            ttk.Label(self.tool_frame, text="OCR has no Norwegian or English language",
                      style="Warn.TLabel").pack(side="left")
            ttk.Button(self.tool_frame, text="Install…",
                       command=lambda: self._install("tesseract")).pack(side="left", padx=6)
        # Only useful after Install: finds the newly installed program.
        ttk.Button(self.tool_frame, text="Check again",
                   command=self._check_all).pack(side="right")

    def _check_all(self):
        if self.on_tools_changed:
            self.on_tools_changed()
        else:
            self.check_tools()

    def _install(self, name):
        if messagebox.askokcancel(
                APP_NAME, f"Install {name} ({tools.PURPOSE[name]})?\n\nA window opens that "
                f"runs:\n{tools.install_command(name)}\n\nAnswer its questions there. "
                "When it has finished, press Check again.", parent=self.root):
            try:
                tools.install_in_console(name)
            except OSError as e:
                messagebox.showerror(APP_NAME, f"Could not start winget: {e}", parent=self.root)

    # ------------------------------------------------------------ drawing

    def _columns(self):
        return max(1, (self.canvas.winfo_width() - 8) // TILE_W)

    def _tile_xy(self, i):
        cols = self._columns()
        return 8 + (i % cols) * TILE_W, 8 + (i // cols) * TILE_H

    def _photo(self, page):
        key = (page.src, page.number, page.rotate, marks.highlights(page.marks))
        if key not in self.photos:
            data = self.thumbs.get((page.src, page.number))
            if data is None:
                return None
            try:
                data = marks.blend(pdf.rotate_ppm(data, page.rotate), page.marks)
                self.photos[key] = tk.PhotoImage(data=data, format="ppm")
            except (tk.TclError, pdf.PdfError):
                return None
        return self.photos[key]

    def apply_theme(self):
        self.canvas.configure(background=theme.colours()["bg"])
        self.toolbar.recolour()
        if self.viewer:
            self.viewer.apply_theme()
        self.redraw()

    # ------------------------------------------------------------ viewer

    def viewing(self):
        return self.viewer is not None and self.viewer.frame.winfo_manager() == "pack"

    def open_viewer(self, index, search=False):
        if not self.pages:
            return "break"
        if self.viewer is None:
            from .viewer import Viewer
            self.viewer = Viewer(self)
        try:
            self.frame.master.select(self.frame)  # the PDF tab, if another is in front
        except (AttributeError, tk.TclError):
            pass
        self.grid_area.pack_forget()
        self.viewer.frame.pack(fill="both", expand=True, before=self.act)
        self.root.update_idletasks()
        self.viewer.open(index)
        if search:
            self.viewer.focus_search()
        return "break"

    def close_viewer(self, index):
        self.viewer.frame.pack_forget()
        self.grid_area.pack(fill="both", expand=True, before=self.act)
        if self.pages:
            index = min(index, len(self.pages) - 1)
            self.selected, self.anchor = {index}, index
            self.redraw()
            self.root.after(50, lambda: self._scroll_into_view(index))
        self.canvas.focus_set()

    def _scroll_into_view(self, i):
        rows = (len(self.pages) + self._columns() - 1) // self._columns()
        if rows:
            _, y = self._tile_xy(i)
            total = rows * TILE_H + 8
            top, bottom = (v * total for v in self.canvas.yview())
            if not top <= y <= bottom - TILE_H:
                self.canvas.yview_moveto(max(0, (y - 8) / total))

    def draw_thumb(self, c, page, cx, cy):
        """The page's small picture (with its drawings) centred at (cx, cy).

        Used by the grid and by the viewer's page column.
        """
        col = theme.colours()
        photo = self._photo(page)
        if photo:
            c.create_image(cx, cy, image=photo)
            if page.marks:
                iw, ih = photo.width(), photo.height()
                size = pdf._size_cache.get((page.src, page.number, page.rotate))
                pts = size[0] if size else (595 if iw <= ih else 842)
                marks.draw(c, page.marks, cx - iw / 2, cy - ih / 2, iw, ih, iw / pts)
        else:
            c.create_rectangle(cx - 50, cy - 70, cx + 50, cy + 70, fill=col["empty"],
                               outline=col["tile_line"])
            c.create_text(cx, cy, text="…", fill=col["muted"])

    def redraw(self):
        c = self.canvas
        col = theme.colours()
        c.delete("all")
        for i, page in enumerate(self.pages):
            x, y = self._tile_xy(i)
            sel = i in self.selected
            c.create_rectangle(x, y, x + TILE_W - 8, y + TILE_H - 8,
                               fill=col["sel_bg"] if sel else col["tile"],
                               outline=col["sel_line"] if sel else col["tile_line"],
                               width=3 if sel else 1)
            cx, cy = x + (TILE_W - 8) / 2, y + 6 + IMG_BOX / 2
            self.draw_thumb(c, page, cx, cy)
            where = f"p. {page.orig or page.number}" + (" · OCR" if page.ocr else "")
            name = page.name if len(page.name) <= 26 else page.name[:24] + "…"
            c.create_text(x + 8, y + TILE_H - 34, anchor="w", text=str(i + 1),
                          font=("Segoe UI", 9, "bold"), fill=col["text"])
            c.create_text(x + 30, y + TILE_H - 34, anchor="w", text=where,
                          font=("Segoe UI", 8), fill=col["text"])
            c.create_text(x + 8, y + TILE_H - 19, anchor="w", text=name,
                          font=("Segoe UI", 8), fill=col["muted"])
            if page.rotate:
                c.create_text(x + TILE_W - 16, y + 12, anchor="e", text=f"↻{page.rotate}°",
                              font=("Segoe UI", 8), fill=col["sel_line"])
        if not self.pages:
            self._draw_empty(col)
        rows = (len(self.pages) + self._columns() - 1) // self._columns()
        c.configure(scrollregion=(0, 0, self._columns() * TILE_W + 8, rows * TILE_H + 8))
        self._update_status()
        self._update_buttons()

    def _draw_empty(self, col):
        """What an empty grid shows: what to do, and a click opens the file dialog."""
        c = self.canvas
        w, h = max(c.winfo_width(), 300), max(c.winfo_height(), 200)
        font = widgets.icon_font(self.root)
        c.create_text(w / 2, h / 2 - 50, text=widgets.icon(self.root, "page"),
                      font=(font, 40) if font else ("Segoe UI Symbol", 36), fill=col["muted"])
        c.create_text(w / 2, h / 2 + 10, text="Click here or press Add to open PDFs or pictures",
                      font=("Segoe UI", 12), fill=col["text"])
        c.create_text(w / 2, h / 2 + 38, fill=col["muted"], font=("Segoe UI", 9),
                      text="Several files are combined. Pictures become A4 pages. "
                           "PDFs dropped on the File Converter icon open here.")

    def _update_status(self, text=None):
        if text is None and self.viewing():
            text = (f"Page {self.viewer.index + 1} of {len(self.pages)}   ·   Esc: back to "
                    "all pages   ·   Ctrl+wheel: zoom   ·   Ctrl+F: find text"
                    + ("   ·   not saved" if self.dirty else ""))
        if text is None:
            n = len(self.pages)
            text = f"{n} page{'s' if n != 1 else ''}" if n else ""
            if self.selected:
                text += f", {len(self.selected)} picked"
            elif n:
                text += ("   ·   Click a page to pick it, Ctrl or Shift for more   ·   "
                         "drag to move   ·   double-click to see it larger   ·   "
                         "right-click for more")
            if self.dirty:
                text += " (not saved)"
        self.status.configure(text=text)

    # ------------------------------------------------------------ mouse

    def _index_at(self, x, y):
        cols = self._columns()
        col, row = int((x - 8) // TILE_W), int((y - 8) // TILE_H)
        if x < 8 or y < 8 or col >= cols:
            return None
        i = row * cols + col
        return i if i < len(self.pages) else None

    def _gap_at(self, x, y):
        cols = self._columns()
        col = max(0, min(cols - 1, int((x - 8) // TILE_W)))
        row = max(0, int((y - 8) // TILE_H))
        i = row * cols + col
        if (x - 8) - col * TILE_W > TILE_W / 2:
            i += 1
        return max(0, min(i, len(self.pages)))

    def _xy(self, e):
        return self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)

    def _press(self, e):
        self.canvas.focus_set()
        if self.busy():
            return
        if not self.pages:  # the empty grid's "click here"
            self.root.after_idle(self.ask_files)
            return
        x, y = self._xy(e)
        i = self._index_at(x, y)
        ctrl, shift = e.state & 0x4, e.state & 0x1
        self.press = (e.x, e.y, i, bool(ctrl or shift))
        self.dragging = False
        if i is None:
            if not ctrl:
                self.selected.clear()
        elif shift and self.anchor is not None:
            lo, hi = sorted((self.anchor, i))
            self.selected = set(range(lo, hi + 1)) | (self.selected if ctrl else set())
        elif ctrl:
            self.selected ^= {i}
            self.anchor = i
        elif i not in self.selected:
            self.selected = {i}
            self.anchor = i
        self.redraw()

    def _motion(self, e):
        if not self.press or self.press[2] is None or self.press[2] not in self.selected:
            return
        if not self.dragging and abs(e.x - self.press[0]) + abs(e.y - self.press[1]) < DRAG_START:
            return
        self.dragging = True
        h = self.canvas.winfo_height()  # scroll when dragging near the top or bottom
        if e.y < 30:
            self.canvas.yview_scroll(-1, "units")
        elif e.y > h - 30:
            self.canvas.yview_scroll(1, "units")
        x, y = self._xy(e)
        gap = self._gap_at(x, y)
        self.canvas.delete("marker")
        if gap < len(self.pages) and (gap == 0 or gap % self._columns()):
            gx, gy = self._tile_xy(gap)
        else:
            gx, gy = self._tile_xy(gap - 1)
            gx += TILE_W
        self.canvas.create_line(gx - 4, gy, gx - 4, gy + TILE_H - 8,
                                fill=theme.colours()["marker"],
                                width=4, tags="marker")

    def _release(self, e):
        if not self.press:
            return
        _, _, i, modified = self.press
        self.press = None
        self.canvas.delete("marker")
        if self.dragging:
            self.dragging = False
            x, y = self._xy(e)
            self._edit(lambda: pdf.move(self.pages, self.selected, self._gap_at(x, y)),
                       moved=True)
        elif i is not None and not modified and len(self.selected) > 1:
            self.selected = {i}
            self.anchor = i
            self.redraw()

    def _double(self, e):
        i = self._index_at(*self._xy(e))
        if i is not None:
            self.open_viewer(i)

    def _menu(self, e):
        i = self._index_at(*self._xy(e))
        if i is not None and i not in self.selected:
            self.selected = {i}
            self.anchor = i
            self.redraw()
        m = tk.Menu(self.root, tearoff=False, **theme.menu_options())
        state = "normal" if self.selected and not self.busy() else "disabled"
        m.add_command(label="Rotate right", command=lambda: self.rotate(90), state=state)
        m.add_command(label="Rotate left", command=lambda: self.rotate(-90), state=state)
        m.add_command(label="Rotate 180°", command=lambda: self.rotate(180), state=state)
        m.add_separator()
        m.add_command(label="Move to start", command=lambda: self._move_to(0), state=state)
        m.add_command(label="Move to end",
                      command=lambda: self._move_to(len(self.pages)), state=state)
        m.add_separator()
        m.add_command(label="Open (zoom, search, draw)",
                      state="normal" if i is not None else "disabled",
                      command=lambda: self.open_viewer(i))
        m.add_command(label="Make searchable (OCR)", command=self.ocr, state=state)
        m.add_command(label="Save selected…", command=self.save_selected, state=state)
        m.add_separator()
        m.add_command(label="Delete", command=self.delete, state=state)
        m.tk_popup(e.x_root, e.y_root)

    # ------------------------------------------------------------ edits

    def _edit(self, change, moved=False):
        """Run an edit that returns the new page list (and new selection when moved)."""
        if self.busy():
            return
        before = list(self.pages)
        result = change()
        pages, new_sel = result if moved else (result, None)
        if pages == before:
            return
        self.history.append(before)
        del self.history[:-50]
        self.pages = pages
        self.selected = set(new_sel) if new_sel is not None else {
            i for i in self.selected if i < len(pages)}
        self.dirty = True
        self.redraw()

    def _need_selection(self):
        if not self.selected:
            self._update_status("Pick pages first: click one (Ctrl or Shift for more), "
                                "or Ctrl+A for all.")
            return False
        return True

    def select_all(self):
        self.selected = set(range(len(self.pages)))
        self.redraw()
        return "break"

    def rotate(self, degrees):
        if self._need_selection():
            self._edit(lambda: pdf.rotate(self.pages, self.selected, degrees))

    def delete(self):
        if self._need_selection():
            self._edit(lambda: pdf.delete(self.pages, self.selected))
            self.selected = set()
            self.redraw()

    def _move_to(self, gap):
        self._edit(lambda: pdf.move(self.pages, self.selected, gap), moved=True)

    def undo(self):
        if self.busy() or not self.history:
            return
        self.pages = self.history.pop()
        self.selected = set()
        self.dirty = True
        self.redraw()

    def clear(self):
        if self.busy() or not self.pages:
            return
        if self.dirty and not messagebox.askyesno(
                APP_NAME, "Clear all pages? Changes that are not saved are lost.",
                parent=self.root):
            return
        self.pages, self.selected, self.history = [], set(), []
        self.dirty = False
        self.thumbs.clear()
        self.photos.clear()
        self.origins.clear()
        if self.work:
            shutil.rmtree(self.work, ignore_errors=True)
            self.work = None
        self.redraw()

    # ------------------------------------------------------------ background work

    def busy(self):
        return self.job is not None and self.job.is_alive()

    def _start(self, target, *args, cancel=False):
        self.stop = False
        self.cancel_btn.configure(state="normal" if cancel else "disabled")
        self.progress.configure(value=0)
        self.job = threading.Thread(target=self._guard, args=(target,) + args, daemon=True)
        self.job.start()
        self._update_buttons()

    def _update_buttons(self):
        """Grey out what can't be done now."""
        free = not self.busy()
        pages, picked = bool(self.pages), bool(self.selected)
        b = self.btn
        b["add"].set_enabled(free)
        for key in ("clear", "ocr", "save"):
            b[key].set_enabled(free and pages)
        for key in ("left", "right", "delete", "save_part"):
            b[key].set_enabled(free and picked)
        b["undo"].set_enabled(free and bool(self.history))

    def _guard(self, target, *args):
        try:
            target(*args)
        except pdf.PdfError as e:
            self.events.put(("error", str(e)))
        except Exception as e:  # noqa: BLE001 - shown to the user, window keeps going
            self.events.put(("error", f"{type(e).__name__}: {e}"))
        finally:
            self.events.put(("idle",))

    def cancel(self):
        self.stop = True
        self._update_status("Stopping…")

    def _thumb_worker(self):
        while True:
            src, first, last = self.thumb_jobs.get()
            try:
                images = pdf.render(src, os.path.dirname(src), first, last)
            except (pdf.PdfError, OSError):
                continue
            self.events.put(("thumbs", src, images))

    def _poll(self):
        changed = False
        pages_changed = False
        try:
            while True:
                ev = self.events.get_nowait()
                kind = ev[0]
                if kind == "thumbs":
                    for n, data in ev[2].items():
                        self.thumbs[(ev[1], n)] = data
                    changed = True
                elif kind == "add":
                    pages_changed = True
                    if not self.pages:
                        self.dirty = False
                    elif ev[1]:
                        self.history.append(list(self.pages))
                        self.dirty = True
                    self.pages = self.pages + ev[1]
                    changed = True
                elif kind == "set":
                    pages_changed = True
                    self.history.append(list(self.pages))
                    self.pages = ev[1]
                    self.dirty = True
                    changed = True
                elif kind == "progress":
                    self.progress.configure(value=ev[1])
                    if len(ev) > 2:
                        self._update_status(ev[2])
                elif kind == "saved":
                    self.dirty = self.dirty and not ev[2]
                    changed = True
                    self._final = f"Saved {ev[1]} pages to {ev[3]}."
                elif kind == "error":
                    messagebox.showerror(APP_NAME, ev[1], parent=self.root)
                elif kind == "done":
                    self._final = ev[1]
                elif kind == "idle":
                    pages_changed = True
                    self.job = None  # its last step; the thread is ending
                    self.cancel_btn.configure(state="disabled")
                    self.progress.configure(value=0)
                    changed = True
        except queue.Empty:
            pass
        if pages_changed and self.viewing():
            self.viewer.refresh()
        if changed:
            self.redraw()
            if self.viewing():
                self.viewer.draw_column()
            final = getattr(self, "_final", None)
            if final and not self.busy():
                self._update_status(final)
                self._final = None
        self._poll_job = self.root.after(100, self._poll)

    # ------------------------------------------------------------ opening

    def ask_files(self):
        paths = filedialog.askopenfilenames(parent=self.root, title="Add PDFs or pictures",
                                            initialdir=self.saved.get("pdf_dir") or None,
                                            filetypes=OPEN_TYPES)
        if paths:
            self.saved["pdf_dir"] = os.path.dirname(paths[0])
            self.add_files(paths)

    def add_files(self, paths):
        paths = [p for p in paths if formats.ext_of(p) == "pdf" or
                 formats.ext_of(p) in pdf.IMAGE_EXTS]
        if not paths or self.busy():
            return
        if not self.work:
            self.work = pdf.new_work_dir()
        self._start(self._open, list(paths), self.work, cancel=True)

    def _open(self, paths, work):
        added, failed = [], []
        for n, path in enumerate(paths):
            if self.stop:
                break
            self.events.put(("progress", n / len(paths), f"Opening {os.path.basename(path)}…"))
            try:
                pages = pdf.open_file(path, work)
            except (pdf.PdfError, OSError) as e:
                failed.append(str(e))
                continue
            self.origins[pages[0].src] = path
            added += pages
            for first in range(1, pages[-1].number + 1, 8):
                self.thumb_jobs.put((pages[0].src, first, min(first + 7, pages[-1].number)))
        self.events.put(("add", added))
        if failed:
            self.events.put(("error", "Could not add:\n\n" + "\n".join(failed)))
        self.events.put(("done", f"Added {len(added)} pages." if added else None))

    # ------------------------------------------------------------ saving

    def _default_name(self, suffix):
        first = self.pages[0] if self.pages else None
        orig = self.origins.get(first.src) if first else None
        folder = os.path.dirname(orig) if orig else self.saved.get("pdf_dir", "")
        stem = os.path.splitext(first.name)[0] if first else "pages"
        return folder, f"{stem} ({suffix}).pdf"

    def save_all(self):
        if self.pages and not self.busy():
            self._save(list(self.pages), "edited", everything=True)
        return "break"

    def save_selected(self):
        if self._need_selection() and not self.busy():
            self._save([p for i, p in enumerate(self.pages) if i in self.selected],
                       "selected pages", everything=False)

    def _save(self, pages, suffix, everything):
        folder, name = self._default_name(suffix)
        out = filedialog.asksaveasfilename(parent=self.root, title="Save PDF",
                                           initialdir=folder or None, initialfile=name,
                                           defaultextension=".pdf",
                                           filetypes=[("PDF files", "*.pdf")])
        if not out:
            return
        out = os.path.normpath(out)
        self.saved["pdf_dir"] = os.path.dirname(out)

        def work():
            self.events.put(("progress", 0.5, f"Saving {os.path.basename(out)}…"))
            pdf.save(pages, out, self.work)
            self.events.put(("saved", len(pages), everything, out))
        self._start(work)

    # ------------------------------------------------------------ OCR

    def ocr(self):
        if not self.pages or self.busy():
            return
        if not tools.find("tesseract"):
            messagebox.showinfo(APP_NAME, "OCR needs Tesseract. Install it below first.",
                                parent=self.root)
            return
        indices = sorted(self.selected) or list(range(len(self.pages)))
        which = f"the {len(indices)} picked pages" if self.selected else "all pages"
        if not messagebox.askokcancel(
                APP_NAME, f"Make {which} searchable?\n\nPages that already have text are "
                "left as they are. Scanned pages get invisible text, so you can search "
                "and copy from them.", parent=self.root):
            return
        self._start(self._ocr, list(self.pages), indices, cancel=True)

    def _ocr(self, pages, indices):
        result = list(pages)
        done = skipped = 0
        for n, i in enumerate(indices):
            if self.stop:
                break
            self.events.put(("progress", n / len(indices),
                             f"OCR page {i + 1} ({n + 1} of {len(indices)})…"))
            if result[i].ocr:
                skipped += 1
                continue
            new = pdf.ocr_page(result[i], self.work, lambda: self.stop)
            if new is None:
                skipped += 1
                continue
            result[i] = new
            self.thumbs.setdefault((new.src, 1), self.thumbs.get(
                (pages[i].src, pages[i].number)))
            done += 1
        if done:
            self.events.put(("set", result))
        text = f"OCR finished: {done} pages made searchable"
        if skipped:
            text += f", {skipped} already had text"
        self.events.put(("done", text + (" (stopped)." if self.stop else ".")))

    # ------------------------------------------------------------ closing

    def can_close(self):
        if self.busy():
            if not messagebox.askyesno(APP_NAME, "PDF work is running. Stop it and close?",
                                       parent=self.root):
                return False
            self.stop = True
            self.job.join(timeout=10)
        if self.dirty and self.pages:
            return messagebox.askyesno(APP_NAME, "The PDF pages are not saved. Close anyway?",
                                       parent=self.root)
        return True

    def close(self):
        self.root.after_cancel(self._poll_job)
        if self.viewer:
            self.viewer.shutdown()
        if self.work:
            shutil.rmtree(self.work, ignore_errors=True)
