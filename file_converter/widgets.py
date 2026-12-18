"""Flat toolbar with icon buttons, in the colours of the current mode."""
import tkinter as tk
import tkinter.font as tkfont

from . import theme

# Windows' own icon font (Windows 11; Windows 10 has the older MDL2 one).
ICON_FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
# Glyphs (the same code points in both fonts) and plain-text stand-ins.
ICONS = {
    "add": ("\ue710", "+"),
    "rotate_left": ("\ue777", "↺"),
    "rotate_right": ("\ue72c", "↻"),
    "delete": ("\ue74d", "✕"),
    "undo": ("\ue7a7", "↶"),
    "search": ("\ue721", "⌕"),
    "clear": ("\ue894", "✕"),
    "save": ("\ue74e", "💾"),
    "save_part": ("\ue78c", "💾"),
    "page": ("\ue7c3", "📄"),
    "back": ("\ue72b", "←"),
    "prev": ("\ue76b", "‹"),
    "next": ("\ue76c", "›"),
    "zoom_in": ("\ue8a3", "+"),
    "zoom_out": ("\ue71f", "−"),
    "fit_width": ("\ue9a6", "↔"),
    "fit_page": ("\ue740", "⤢"),
    "pointer": ("\ue8b0", "➚"),
    "pen": ("\ue70f", "✎"),
    "highlight": ("\ue7e6", "▮"),
    "line": ("\ue738", "─"),
    "arrow": ("\uea62", "→"),
    "rect": ("\ue739", "□"),
    "ellipse": ("\uea3a", "○"),
    "text": ("\ue97e", "A"),
    "eraser": ("\ue75c", "⌫"),
    "copy": ("\ue8c8", "⧉"),
    "up": ("\ue70e", "˄"),
    "down": ("\ue70d", "˅"),
    "dot": ("\ue915", "•"),
    "column": ("\ue8a0", "▤"),
}
_icon_font = []


def icon_font(root):
    if not _icon_font:
        families = set(tkfont.families(root))
        _icon_font.append(next((f for f in ICON_FONTS if f in families), None))
    return _icon_font[0]


def icon(root, name):
    glyph, fallback = ICONS[name]
    return glyph if icon_font(root) else fallback


class Toolbar(tk.Frame):
    """A strip holding ToolButtons; groups are split with thin lines."""

    def __init__(self, parent):
        super().__init__(parent, highlightthickness=1, bd=0)
        self.buttons = []
        self.lines = []
        self.labels = []
        self.swatches = []
        self.chosen = None  # the chosen swatch colour
        self.recolour()

    def button(self, icon_name, text, command, side="left", accent=False, tip=None):
        b = ToolButton(self, icon_name, text, command, accent=accent, tip=tip)
        b.pack(side=side, padx=2, pady=3)
        self.buttons.append(b)
        return b

    def label(self, text="", width=None, side="left"):
        lab = tk.Label(self, text=text, font=("Segoe UI", 9), width=width)
        lab.pack(side=side, padx=2)
        self.labels.append(lab)
        self.recolour()
        return lab

    def swatch(self, colour, command, side="left"):
        """A small colour square; command(colour) when clicked."""
        sw = tk.Frame(self, width=18, height=18, bg=colour, highlightthickness=2,
                      cursor="hand2")
        sw.pack(side=side, padx=2, pady=8)
        sw.colour = colour
        sw.bind("<Button-1>", lambda e: command(colour))
        self.swatches.append(sw)
        self.recolour()
        return sw

    def line(self, side="left"):
        sep = tk.Frame(self, width=1, bg=theme.colours()["bar_line"])
        sep.pack(side=side, fill="y", padx=6, pady=7)
        self.lines.append(sep)
        return sep

    def recolour(self):
        c = theme.colours()
        self.configure(bg=c["bar"], highlightbackground=c["bar_line"],
                       highlightcolor=c["bar_line"])
        for sep in getattr(self, "lines", []):
            sep.configure(bg=c["bar_line"])
        for b in getattr(self, "buttons", []):
            b.recolour()
        for lab in getattr(self, "labels", []):
            lab.configure(bg=c["bar"], fg=c["bar_fg"])
        for sw in getattr(self, "swatches", []):
            ring = c["bar_fg"] if sw.colour == getattr(self, "chosen", None) else c["bar"]
            sw.configure(highlightbackground=ring, highlightcolor=ring)


class ToolButton(tk.Frame):
    """Icon + text, flat; highlights on hover; greys out when disabled."""

    def __init__(self, parent, icon_name, text, command, accent=False, tip=None):
        super().__init__(parent, cursor="hand2")
        self.command = command
        self.accent = accent
        self.enabled = True
        self.hover = self.pressed = False
        font = icon_font(self)
        self.icon = tk.Label(self, text=icon(self, icon_name),
                             font=(font, 12) if font else ("Segoe UI Symbol", 11))
        self.icon.pack(side="left", padx=(8, 4), pady=4)
        self.text = tk.Label(self, text=text,
                             font=("Segoe UI", 9, "bold" if accent else "normal"))
        if text:
            self.text.pack(side="left", padx=(0, 10), pady=4)
        else:  # icon only: even padding
            self.icon.pack_configure(padx=8)
        self.active = False
        for w in (self, self.icon, self.text):
            w.bind("<Enter>", self._enter)
            w.bind("<Leave>", self._leave)
            w.bind("<ButtonPress-1>", self._press)
            w.bind("<ButtonRelease-1>", self._release)
        self.tip = Tip(self, tip) if tip else None
        self.recolour()

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled != self.enabled:
            self.enabled = enabled
            self.configure(cursor="hand2" if enabled else "")
            self.recolour()

    def set_compact(self, compact):
        """Icon only (when the toolbar is short of room), or icon and text."""
        if not self.text.cget("text"):
            return
        if compact and self.text.winfo_ismapped():
            self.text.pack_forget()
            self.icon.pack_configure(padx=8)
        elif not compact and not self.text.winfo_ismapped():
            self.icon.pack_configure(padx=(8, 4))
            self.text.pack(side="left", padx=(0, 10), pady=4)

    def set_active(self, active):
        """Shown as pressed: the chosen drawing tool."""
        if bool(active) != self.active:
            self.active = bool(active)
            self.recolour()

    def recolour(self):
        c = theme.colours()
        if getattr(self, "active", False) and self.enabled:
            for w in (self, self.icon, self.text):
                w.configure(bg=c["sel_bg"])
            self.icon.configure(fg=c["sel_line"])
            self.text.configure(fg=c["bar_fg"])
            return
        if self.accent and self.enabled:
            bg = c["accent_pressed"] if self.pressed else (
                c["accent_hover"] if self.hover else c["accent"])
            fg = icon_fg = "#ffffff"
        else:
            bg = c["bar"]
            if self.enabled and self.pressed:
                bg = c["bar_pressed"]
            elif self.enabled and self.hover:
                bg = c["bar_hover"]
            fg = c["bar_fg"] if self.enabled else c["bar_disabled"]
            icon_fg = c["bar_icon"] if self.enabled else c["bar_disabled"]
        for w in (self, self.icon, self.text):
            w.configure(bg=bg)
        self.icon.configure(fg=icon_fg)
        self.text.configure(fg=fg)

    def _enter(self, e):
        self.hover = True
        self.recolour()

    def _leave(self, e):
        # Leaving the icon for the text is not leaving the button.
        x, y = self.winfo_pointerxy()
        if self.winfo_containing(x, y) in (self, self.icon, self.text):
            return
        self.hover = self.pressed = False
        self.recolour()

    def _press(self, e):
        if self.enabled:
            self.pressed = True
            self.recolour()

    def _release(self, e):
        was = self.pressed
        self.pressed = False
        self.recolour()
        x, y = self.winfo_pointerxy()
        if was and self.enabled and self.winfo_containing(x, y) in (
                self, self.icon, self.text):
            self.command()


class Tip:
    """A small tooltip shown after the mouse rests on a widget."""

    def __init__(self, widget, text):
        self.widget, self.text = widget, text
        self.win = self.job = None
        for w in [widget] + list(widget.winfo_children()):
            w.bind("<Enter>", self._schedule, add="+")
            w.bind("<Leave>", self._hide, add="+")
            w.bind("<ButtonPress-1>", self._hide, add="+")

    def _schedule(self, e):
        self._cancel()
        self.job = self.widget.after(600, self._show)

    def _cancel(self):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def _show(self):
        self.job = None
        c = theme.colours()
        self.win = tk.Toplevel(self.widget)
        self.win.wm_overrideredirect(True)
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.win.wm_geometry(f"+{x}+{y}")
        tk.Label(self.win, text=self.text, bg=c["tip_bg"], fg=c["tip_fg"],
                 font=("Segoe UI", 9), padx=8, pady=4).pack()

    def _hide(self, e=None):
        self._cancel()
        if self.win:
            self.win.destroy()
            self.win = None
