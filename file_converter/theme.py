"""Dark (default) and light look. Adapted from NetFinder's theme.py, with
File Converter's violet in place of NetFinder's teal."""
import ctypes
from tkinter import ttk

DARK = {
    "bg": "#1e1f22", "panel": "#2b2d31", "field": "#26282c", "fg": "#e3e5e8",
    "muted": "#9aa0a8", "border": "#3d4047", "hover": "#383b41", "pressed": "#43464d",
    "select": "#6d28d9", "accent": "#a78bfa", "warn": "#f5a524", "disabled": "#6b6f76",
    "heading": "#33363c",
}
ACCENT_PRESSED, ACCENT_ACTIVE = "#5b21b6", "#7c3aed"

# Dark-mode sizes matching light mode, in pixels at 100 % scaling.
SIZES = {"button_pad": (2, 2), "tab_pad": (4, 0), "tab_margins": (2, 2, 2, 0),
         "row_height": 20, "progress": 22,
         "spin_arrow": 9, "spin_pad": (2, 0), "heading_pad": (3, 1)}

# Colours of things ttk does not draw: the page grid and table row colours.
CANVAS = {
    True: {"bg": "#1e1f22", "tile": "#2b2d31", "tile_line": "#3d4047",
           "sel_bg": "#3b2a63", "sel_line": "#a78bfa", "text": "#e3e5e8",
           "muted": "#9aa0a8", "empty": "#383b41", "marker": "#a78bfa",
           "error": "#f87171", "done": "#4ade80",
           "bar": "#2b2d31", "bar_hover": "#383b41", "bar_pressed": "#43464d",
           "bar_fg": "#e3e5e8", "bar_icon": "#c4b5fd", "bar_disabled": "#5c6067",
           "bar_line": "#3d4047", "accent": "#6d28d9", "accent_hover": "#7c3aed",
           "accent_pressed": "#5b21b6", "tip_bg": "#43464d", "tip_fg": "#ffffff"},
    False: {"bg": "#f3f4f6", "tile": "#ffffff", "tile_line": "#d1d5db",
            "sel_bg": "#ede9fe", "sel_line": "#7c3aed", "text": "#111827",
            "muted": "#4b5563", "empty": "#e5e7eb", "marker": "#7c3aed",
            "error": "#b91c1c", "done": "#15803d",
            "bar": "#ffffff", "bar_hover": "#ede9fe", "bar_pressed": "#ddd6fe",
            "bar_fg": "#111827", "bar_icon": "#6d28d9", "bar_disabled": "#a1a1aa",
            "bar_line": "#d1d5db", "accent": "#7c3aed", "accent_hover": "#6d28d9",
            "accent_pressed": "#5b21b6", "tip_bg": "#111827", "tip_fg": "#ffffff"},
}
_dark_now = [True]


def colours():
    return CANVAS[_dark_now[0]]


def toggle_text():
    """Text of the button that switches mode."""
    return "Light mode" if _dark_now[0] else "Dark mode"


def _title_bar(root, dark):
    """Ask Windows to draw the title bar dark or light."""
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old Windows 10)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
        # Redraw the frame now without changing size, position or maximised state.
        flags = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
        ctypes.windll.user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, flags)
    except (AttributeError, OSError):
        pass


def apply(root, dark):
    _dark_now[0] = bool(dark)
    style = ttk.Style(root)
    if not dark:
        style.theme_use("vista" if "vista" in style.theme_names() else "default")
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))
        style.configure("Hint.TLabel", foreground="#555555")
        style.configure("Warn.TLabel", foreground="#b45309")
        root.configure(bg=style.lookup(".", "background") or "SystemButtonFace")
        for opt in ("background", "foreground", "selectBackground", "selectForeground"):
            root.option_add(f"*TCombobox*Listbox.{opt}", "")
        _title_bar(root, False)
        return

    c = DARK
    style.theme_use("clam")
    style.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["field"],
                    bordercolor=c["border"], lightcolor=c["panel"], darkcolor=c["panel"],
                    troughcolor=c["field"], focuscolor=c["accent"], selectbackground=c["select"],
                    selectforeground="#ffffff", insertcolor=c["fg"], arrowcolor=c["fg"],
                    font="TkDefaultFont")
    style.map(".", foreground=[("disabled", c["disabled"])])

    style.configure("TButton", background=c["panel"], padding=SIZES["button_pad"])
    style.map("TButton", background=[("disabled", c["bg"]), ("pressed", c["pressed"]),
                                     ("active", c["hover"])],
              bordercolor=[("focus", c["accent"])])
    style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), background=c["select"],
                    foreground="#ffffff", bordercolor=c["select"])
    style.map("Accent.TButton", background=[("disabled", c["bg"]), ("pressed", ACCENT_PRESSED),
                                            ("active", ACCENT_ACTIVE)])

    for widget in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(widget, fieldbackground=c["field"], foreground=c["fg"],
                        background=c["panel"], arrowcolor=c["fg"], insertcolor=c["fg"])
        style.map(widget, fieldbackground=[("readonly", c["field"]), ("disabled", c["bg"])],
                  foreground=[("readonly", c["fg"]), ("disabled", c["disabled"])],
                  bordercolor=[("focus", c["accent"])],
                  background=[("active", c["hover"]), ("pressed", c["pressed"])])
    style.map("TCombobox", selectbackground=[("readonly", c["field"])],
              selectforeground=[("readonly", c["fg"])])
    root.option_add("*TCombobox*Listbox.background", c["field"])
    root.option_add("*TCombobox*Listbox.foreground", c["fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", c["select"])
    root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

    for widget in ("TCheckbutton", "TRadiobutton"):
        style.configure(widget, indicatorbackground=c["field"],
                        indicatorforeground=c["accent"])
        style.map(widget, background=[("active", c["bg"])],
                  indicatorbackground=[("pressed", c["hover"])])

    style.configure("TNotebook", background=c["bg"], bordercolor=c["border"],
                    tabmargins=SIZES["tab_margins"])
    style.configure("TNotebook.Tab", background=c["panel"], foreground=c["muted"],
                    padding=SIZES["tab_pad"], bordercolor=c["border"], lightcolor=c["border"])
    style.map("TNotebook.Tab", background=[("selected", c["bg"]), ("active", c["hover"])],
              foreground=[("selected", c["fg"])],
              padding=[("selected", SIZES["tab_pad"])],
              lightcolor=[("selected", c["border"]), ("", c["border"])])

    style.configure("Treeview", background=c["panel"], fieldbackground=c["panel"],
                    foreground=c["fg"], bordercolor=c["border"], rowheight=SIZES["row_height"])
    style.map("Treeview", background=[("selected", c["select"])],
              foreground=[("selected", "#ffffff")])
    style.configure("Treeview.Heading", background=c["heading"], foreground=c["fg"],
                    bordercolor=c["border"], relief="flat", padding=SIZES["heading_pad"])
    style.map("Treeview.Heading", background=[("active", c["hover"])])

    style.configure("TScrollbar", background=c["panel"], troughcolor=c["bg"],
                    bordercolor=c["bg"], arrowcolor=c["muted"])
    style.map("TScrollbar", background=[("active", c["hover"])])
    for bar in ("TProgressbar", "Horizontal.TProgressbar"):
        style.configure(bar, background=c["accent"], troughcolor=c["field"],
                        bordercolor=c["border"], lightcolor=c["accent"], darkcolor=c["accent"],
                        arrowsize=SIZES["progress"] - 4)  # clam: bar height = arrowsize + 4
    style.configure("TSeparator", background=c["border"])

    style.configure("Hint.TLabel", foreground=c["muted"])
    style.configure("Warn.TLabel", foreground=c["warn"])
    root.configure(bg=c["bg"])
    _title_bar(root, True)


def style_window(win):
    """A new window (Toplevel) in the current mode."""
    win.configure(bg=DARK["bg"] if _dark_now[0] else CANVAS[False]["bg"])
    _title_bar(win, _dark_now[0])


def menu_options():
    """Colours for a right-click menu (a classic Tk menu): {} in light mode."""
    if not _dark_now[0]:
        return {}
    c = DARK
    return {"background": c["panel"], "foreground": c["fg"],
            "activebackground": c["select"], "activeforeground": "#ffffff",
            "disabledforeground": c["disabled"]}
