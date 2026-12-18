"""The window: add files, choose a format, press Convert."""
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, VERSION, convert, formats, settings, theme, tools, window_state
from .pdf_tab import PdfTab

ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icon.ico")


def _open_types():
    groups = [("All supported files", sorted(e for _, exts in formats.KINDS for e in exts))]
    for kind, exts in formats.KINDS:
        groups.append((formats.KIND_LABEL[kind], sorted(exts)))
    return [(label, " ".join("*." + e for e in exts)) for label, exts in groups] + [
        ("All files", "*.*")]


class App:
    def __init__(self, root, files=()):
        self.root = root
        self.files = {}  # row id -> {"path", "status", "output"}
        self.events = queue.Queue()
        self.converter = convert.Converter()
        self.worker = None
        self.stop = False
        self.saved = settings.load()

        root.title(f"{APP_NAME} {VERSION}")
        root.minsize(window_state.MIN_W, window_state.MIN_H)
        self.window = window_state.WindowState(root, self.saved)
        self.window.restore()
        if os.path.isfile(ICON):
            try:
                root.iconbitmap(ICON)
            except tk.TclError:
                pass
        self.dark = bool(self.saved.get("dark", True))  # dark by default, as NetFinder
        theme.apply(root, self.dark)

        # Bottom bar, as in NetFinder: name and version left, Light/Dark mode right.
        bar = ttk.Frame(root, padding=(10, 0, 10, 6))
        bar.pack(side="bottom", fill="x")
        ttk.Label(bar, text=f"{APP_NAME} {VERSION}", style="Hint.TLabel").pack(side="left")
        self.theme_btn = ttk.Button(bar, text=theme.toggle_text(), command=self.toggle_theme)
        self.theme_btn.pack(side="right")

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=4, pady=4)
        self.convert_frame = ttk.Frame(self.tabs)
        self.tabs.add(self.convert_frame, text="  Convert files  ")
        self.pdf = PdfTab(self.tabs, root, self.saved, on_tools_changed=self.check_tools)
        self.tabs.add(self.pdf.frame, text="  PDF pages  ")

        self._build()
        files = list(files)
        if files and all(formats.ext_of(f) == "pdf" for f in files):
            self.tabs.select(self.pdf.frame)  # PDFs alone: edit their pages
            root.after(200, lambda: self.pdf.add_files(files))
        else:
            self.add_files(files)
            if self.saved.get("tab") == "pdf" and not files:
                self.tabs.select(self.pdf.frame)
        self.check_tools()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll_job = root.after(100, self._poll)

    # ------------------------------------------------------------ layout

    def _build(self):
        root = self.convert_frame
        pad = {"padx": 8, "pady": 4}

        top = ttk.Frame(root)
        top.pack(fill="x", **pad)
        ttk.Button(top, text="Add files…", command=self.ask_files).pack(side="left")
        self.remove_btn = ttk.Button(top, text="Remove", command=self.remove_selected)
        self.remove_btn.pack(side="left", padx=(6, 0))
        self.clear_btn = ttk.Button(top, text="Clear list", command=self.clear)
        self.clear_btn.pack(side="left", padx=(6, 0))
        ttk.Label(top, text="Tip: drop files on the desktop icon, or right-click > Send to.",
                  style="Hint.TLabel").pack(side="right")

        table = ttk.Frame(root)
        table.pack(fill="both", expand=True, **pad)
        self.tree = ttk.Treeview(table, columns=("type", "status"), selectmode="extended")
        self.tree.heading("#0", text="File", anchor="w")
        self.tree.heading("type", text="Type", anchor="w")
        self.tree.heading("status", text="Status", anchor="w")
        self.tree.column("#0", width=330)
        self.tree.column("type", width=90, stretch=False)
        self.tree.column("status", width=280)
        bar = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", self.show_output)
        self.tree.bind("<Delete>", lambda e: self.remove_selected())
        self._tag_colours()

        opts = ttk.Frame(root)
        opts.pack(fill="x", **pad)
        ttk.Label(opts, text="Convert to:").grid(row=0, column=0, sticky="w")
        self.target = tk.StringVar(value=self.saved.get("target", ""))
        self.target_box = ttk.Combobox(opts, textvariable=self.target, state="readonly",
                                       width=10, height=20)
        self.target_box.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.target_box.bind("<<ComboboxSelected>>", lambda e: self.refresh_rows())
        self.target_hint = ttk.Label(opts, text="", style="Hint.TLabel")
        self.target_hint.grid(row=0, column=2, columnspan=3, sticky="w", padx=(10, 0))

        ttk.Label(opts, text="Save in:").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.same_folder = tk.BooleanVar(value=self.saved.get("same_folder", True))
        ttk.Radiobutton(opts, text="Same folder as each file", variable=self.same_folder,
                        value=True, command=self._folder_state).grid(
            row=1, column=1, columnspan=2, sticky="w", padx=(6, 0), pady=(6, 0))
        ttk.Radiobutton(opts, text="This folder:", variable=self.same_folder, value=False,
                        command=self._folder_state).grid(
            row=2, column=1, sticky="w", padx=(6, 0))
        self.folder = tk.StringVar(value=self.saved.get("folder", ""))
        self.folder_entry = ttk.Entry(opts, textvariable=self.folder, width=50)
        self.folder_entry.grid(row=2, column=2, sticky="we", padx=(6, 0))
        self.browse_btn = ttk.Button(opts, text="Browse…", command=self.ask_folder)
        self.browse_btn.grid(row=2, column=3, sticky="w", padx=(6, 0))
        opts.columnconfigure(2, weight=1)
        self._folder_state()

        act = ttk.Frame(root)
        act.pack(fill="x", **pad)
        self.convert_btn = ttk.Button(act, text="Convert", style="Accent.TButton",
                                      command=self.start)
        self.convert_btn.pack(side="left")
        self.cancel_btn = ttk.Button(act, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=(6, 0))
        self.progress = ttk.Progressbar(act, maximum=1.0)
        self.progress.pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.status = ttk.Label(root, text="Add the files you want to convert.")
        self.status.pack(fill="x", padx=8)

        ttk.Frame(root, height=6).pack(fill="x")
        self.tool_sep = ttk.Separator(root)
        self.tool_frame = ttk.Frame(root)

    def _folder_state(self):
        state = "disabled" if self.same_folder.get() else "normal"
        self.folder_entry.configure(state=state)
        self.browse_btn.configure(state=state)

    def _tag_colours(self):
        col = theme.colours()
        self.tree.tag_configure("error", foreground=col["error"])
        self.tree.tag_configure("done", foreground=col["done"])

    def toggle_theme(self):
        self.dark = not self.dark
        self.saved["dark"] = self.dark
        settings.save(self.saved)
        theme.apply(self.root, self.dark)
        self.theme_btn.configure(text=theme.toggle_text())
        self._tag_colours()
        self.pdf.apply_theme()

    # ------------------------------------------------------------ tools

    def check_tools(self):
        """Show the helper programs only when one is missing (with Install)."""
        for w in self.tool_frame.winfo_children():
            w.destroy()
        missing = [n for n in ("ffmpeg", "pandoc", "poppler", "edge") if not tools.find(n)]
        if missing:
            self.tool_sep.pack(fill="x", padx=8, pady=(6, 2))
            self.tool_frame.pack(fill="x", padx=8, pady=(0, 8))
            for name in missing:
                box = ttk.Frame(self.tool_frame)
                box.pack(side="left", padx=(0, 18))
                ttk.Label(box, text=f"{name} missing ({tools.PURPOSE[name]})",
                          style="Warn.TLabel").pack(side="left")
                ttk.Button(box, text="Install…", command=lambda n=name: self.install(n)).pack(
                    side="left", padx=(6, 0))
            # Only useful after Install: finds the newly installed program.
            ttk.Button(self.tool_frame, text="Check again",
                       command=self.check_tools).pack(side="right")
        else:
            self.tool_sep.pack_forget()
            self.tool_frame.pack_forget()
        self.refresh_rows()
        self.pdf.check_tools()

    def install(self, name):
        if not messagebox.askokcancel(
                APP_NAME,
                f"Install {name} ({tools.PURPOSE[name]})?\n\n"
                f"A window opens that runs:\n{tools.install_command(name)}\n\n"
                "Answer its questions there. When it has finished, press Check again.",
                parent=self.root):
            return
        try:
            tools.install_in_console(name)
        except OSError as e:
            messagebox.showerror(APP_NAME, f"Could not start winget: {e}", parent=self.root)

    # ------------------------------------------------------------ the list

    def ask_files(self):
        paths = filedialog.askopenfilenames(parent=self.root, title="Add files",
                                            initialdir=self.saved.get("open_dir") or None,
                                            filetypes=_open_types())
        if paths:
            self.saved["open_dir"] = os.path.dirname(paths[0])
            self.add_files(paths)

    def add_files(self, paths):
        known = {f["path"].lower() for f in self.files.values()}
        for p in paths:
            p = os.path.abspath(p)
            if os.path.isdir(p):
                for name in sorted(os.listdir(p)):
                    full = os.path.join(p, name)
                    if os.path.isfile(full) and formats.kind_of(full):
                        self.add_files([full])
                continue
            if p.lower() in known or not os.path.isfile(p):
                continue
            known.add(p.lower())
            kind = formats.kind_of(p)
            iid = self.tree.insert("", "end", text=os.path.basename(p),
                                   values=(formats.KIND_LABEL.get(kind, "Unknown"), ""))
            self.files[iid] = {"path": p, "status": "", "output": None}
        self.refresh_rows()

    def remove_selected(self):
        if self.busy():
            return
        for iid in self.tree.selection():
            self.tree.delete(iid)
            self.files.pop(iid, None)
        self.refresh_rows()

    def clear(self):
        if self.busy():
            return
        self.tree.delete(*self.tree.get_children())
        self.files.clear()
        self.refresh_rows()

    def refresh_rows(self):
        """Update the format list and each waiting row's status."""
        possible = set()
        for f in self.files.values():
            possible.update(formats.targets_for(f["path"]))
        values = [t for t in formats.ALL_TARGETS if t in possible] or list(formats.ALL_TARGETS)
        self.target_box.configure(values=values)
        if self.target.get() not in values:
            self.target.set(values[0] if self.files else "")
        target = self.target.get()

        if not self.busy():
            for iid, f in self.files.items():
                if f["status"] in ("done", "error"):
                    continue
                self._set_row(iid, self._waiting_text(f["path"], target))
        kinds = {formats.kind_of(f["path"]) for f in self.files.values()} - {None}
        if len(kinds) > 1:
            self.target_hint.configure(text="Files that can't become this format are skipped.")
        else:
            self.target_hint.configure(text="")

    def _waiting_text(self, path, target):
        kind = formats.kind_of(path)
        if not kind:
            return "Unknown file type: skipped"
        if target and not formats.can_convert(path, target):
            return f"Can't become {target}: skipped"
        for tool in formats.tools_for(path, target) if target else []:
            if not tools.find(tool):
                return f"Needs {convert._tool_name(tool)} (install below)"
        if kind == "pdf" and target in ("png", "jpg"):
            return "Ready (one picture per page)"
        if kind == "pdf":
            return "Ready (text only, not the layout)"
        return "Ready"

    def _set_row(self, iid, text, tag=""):
        if self.tree.exists(iid):
            self.tree.set(iid, "status", text)
            self.tree.item(iid, tags=(tag,) if tag else ())

    def show_output(self, event=None):
        iid = self.tree.focus()
        f = self.files.get(iid)
        path = f and f["output"]
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])

    # ------------------------------------------------------------ converting

    def ask_folder(self):
        folder = filedialog.askdirectory(parent=self.root, title="Save converted files in",
                                         initialdir=self.folder.get() or None)
        if folder:
            self.folder.set(os.path.normpath(folder))

    def busy(self):
        return self.worker is not None and self.worker.is_alive()

    def start(self):
        if self.busy():
            return
        target = self.target.get()
        if not self.files or not target:
            self.status.configure(text="Add some files first.")
            return
        folder = None
        if not self.same_folder.get():
            folder = self.folder.get().strip()
            if not folder or not os.path.isdir(folder):
                messagebox.showwarning(APP_NAME, "Choose a folder that exists, or "
                                       "choose 'Same folder as each file'.", parent=self.root)
                return
        jobs = []
        for iid, f in self.files.items():
            if f["status"] == "done" and f.get("target") == target:
                continue  # already converted to this format
            if self._waiting_text(f["path"], target).startswith("Ready"):
                jobs.append((iid, f["path"]))
        if not jobs:
            self.status.configure(text=f"None of the files can be converted to {target}.")
            return
        self._remember()
        self.stop = False
        self.convert_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.target_box.configure(state="disabled")
        self.progress.configure(value=0)
        for iid, _ in jobs:
            self.files[iid]["status"] = ""
            self._set_row(iid, "Waiting…")
        self.worker = threading.Thread(target=self._work, args=(jobs, target, folder),
                                       daemon=True)
        self.worker.start()

    def cancel(self):
        self.stop = True
        self.converter.cancel()
        self.status.configure(text="Stopping…")

    def _work(self, jobs, target, folder):
        """Runs in a background thread; talks to the window through self.events."""
        ok = failed = 0
        total = len(jobs)
        for n, (iid, path) in enumerate(jobs):
            if self.stop:
                self.events.put(("row", iid, "Cancelled", "", None))
                continue
            self.events.put(("status", f"Converting {n + 1} of {total}: {os.path.basename(path)}"))
            self.events.put(("row", iid, "Converting…", "", None))

            def progress(frac, iid=iid, n=n):
                self.events.put(("row", iid, f"Converting… {int(frac * 100)} %", "", None))
                self.events.put(("progress", (n + frac) / total))

            try:
                out = self.converter.convert(path, target, folder, progress)
            except convert.Cancelled:
                self.events.put(("row", iid, "Cancelled", "", None))
                continue
            except convert.ConvertError as e:
                failed += 1
                self.events.put(("row", iid, f"Failed: {e}", "error", None))
            except Exception as e:  # keep going with the other files
                failed += 1
                self.events.put(("row", iid, f"Failed: {type(e).__name__}: {e}", "error", None))
            else:
                ok += 1
                if isinstance(out, list):  # a PDF as pictures: one per page
                    text = (f"Done: {len(out)} pictures ({os.path.basename(out[0])} … "
                            f"{os.path.basename(out[-1])})")
                    out = out[0]
                else:
                    text = f"Done: {os.path.basename(out)}"
                self.events.put(("row", iid, text, "done", out))
            self.events.put(("progress", (n + 1) / total))
        self.events.put(("finished", ok, failed, target))

    def _poll(self):
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "row":
                    _, iid, text, tag, out = event
                    self._set_row(iid, text, tag)
                    f = self.files.get(iid)
                    if f and tag:
                        f["status"] = tag
                        f["output"] = out
                        f["target"] = self.target.get()
                elif kind == "status":
                    self.status.configure(text=event[1])
                elif kind == "progress":
                    self.progress.configure(value=event[1])
                elif kind == "finished":
                    _, ok, failed, target = event
                    text = f"Finished: {ok} converted to {target}"
                    if failed:
                        text += f", {failed} failed"
                    if getattr(self, "stop", False):
                        text += " (cancelled)"
                    self.status.configure(
                        text=text + ". Double-click a finished file to show it in its folder.")
                    self.convert_btn.configure(state="normal")
                    self.cancel_btn.configure(state="disabled")
                    self.target_box.configure(state="readonly")
        except queue.Empty:
            pass
        self._poll_job = self.root.after(100, self._poll)

    # ------------------------------------------------------------ closing

    def _remember(self):
        self.saved.update({
            "target": self.target.get(),
            "same_folder": bool(self.same_folder.get()),
            "folder": self.folder.get().strip(),
        })
        self.window.save()
        settings.save(self.saved)

    def close(self):
        if self.busy():
            if not messagebox.askyesno(APP_NAME, "A conversion is running. Stop it and close?",
                                       parent=self.root):
                return
            self.stop = True
            self.converter.cancel()
            self.worker.join(timeout=5)
        if not self.pdf.can_close():
            return
        self.saved["tab"] = "pdf" if self.tabs.select() == str(self.pdf.frame) else "convert"
        self._remember()
        self.pdf.close()
        self.root.after_cancel(self._poll_job)
        self.root.destroy()


def _dpi_aware():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    _dpi_aware()
    root = tk.Tk()
    App(root, argv)
    root.mainloop()
