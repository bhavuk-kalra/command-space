"""Tkinter window for choosing what Spotlight shows."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List

from . import core

COLLAPSED_BY_DEFAULT = {core.SETTINGS, core.SYSTEM}


class GroupView:
    def __init__(self, app: "App", parent: ttk.Frame, name: str, sources: List[core.Source]):
        self.app = app
        self.name = name
        self.sources = sources
        self.expanded = name not in COLLAPSED_BY_DEFAULT

        self.frame = ttk.Frame(parent, padding=(0, 10, 0, 2))
        self.frame.columnconfigure(0, weight=1)

        head = ttk.Frame(self.frame)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1)
        self.title = ttk.Label(head, font=("", 14, "bold"), cursor="hand2")
        self.title.grid(row=0, column=0, sticky="w")
        self.title.bind("<Button-1>", lambda e: self.toggle_expanded())
        ttk.Button(head, text="All on", width=7, command=lambda: self.set_all(True)).grid(row=0, column=1)
        ttk.Button(head, text="All off", width=7, command=lambda: self.set_all(False)).grid(row=0, column=2)

        ttk.Label(self.frame, text=core.GROUP_HINTS[name], foreground="gray", wraplength=640).grid(
            row=1, column=0, sticky="w", pady=(0, 4)
        )

        self.body = ttk.Frame(self.frame, padding=(18, 0, 0, 0))
        self.body.grid(row=2, column=0, sticky="ew")
        self.rows: List[tuple] = []
        for i, s in enumerate(sources):
            var = app.vars[s.bundle_id]
            cb = ttk.Checkbutton(self.body, text=s.name, variable=var, command=app.refresh_status)
            tip = ttk.Label(self.body, text=s.bundle_id, foreground="gray")
            cb.grid(row=i, column=0, sticky="w")
            tip.grid(row=i, column=1, sticky="w", padx=(12, 0))
            self.rows.append((s, cb, tip))
        self.render()

    def set_all(self, value: bool) -> None:
        for s in self.sources:
            self.app.vars[s.bundle_id].set(value)
        self.app.refresh_status()

    def toggle_expanded(self) -> None:
        self.expanded = not self.expanded
        self.render()

    def update_title(self) -> None:
        on = sum(self.app.vars[s.bundle_id].get() for s in self.sources)
        arrow = "▾" if self.expanded or self.app.query else "▸"
        self.title.configure(text=f"{arrow}  {self.name}   ({on}/{len(self.sources)} on)")

    def render(self) -> bool:
        """Show rows matching the search. Returns False if the group has no matches."""
        q = self.app.query
        matches = 0
        for s, cb, tip in self.rows:
            hit = not q or q in s.name.lower() or q in s.bundle_id.lower()
            if hit:
                matches += 1
                cb.grid()
                tip.grid()
            else:
                cb.grid_remove()
                tip.grid_remove()
        if self.expanded or q:
            self.body.grid()
        else:
            self.body.grid_remove()
        self.update_title()
        return matches > 0


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Spotlight Tuner" + ("  [TEST MODE]" if core.TEST_MODE else ""))
        root.geometry("780x760")
        root.minsize(620, 480)

        self.query = ""
        self.sources = core.load_sources()
        self.original: Dict[str, bool] = {s.bundle_id: s.enabled for s in self.sources}
        self.vars: Dict[str, tk.BooleanVar] = {
            s.bundle_id: tk.BooleanVar(value=s.enabled) for s in self.sources
        }
        clip = core.clipboard_enabled()
        self.clip_original = clip
        self.clip_var = tk.BooleanVar(value=bool(clip))

        self._build()
        if not self.sources:
            messagebox.showwarning(
                "Nothing found",
                f"No Spotlight app sources were found in {core.DOMAIN}.\n\n"
                "This tool needs macOS 26 (Tahoe) or later. Open System Settings > Spotlight once, then try again.",
            )

    # ---------------------------------------------------------------- layout
    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=16)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        head = ttk.Frame(outer)
        head.grid(row=0, column=0, sticky="ew")
        ttk.Label(head, text="Spotlight Tuner", font=("", 22, "bold")).pack(anchor="w")
        ttk.Label(
            head,
            text="Choose which apps can add results to Spotlight. Fewer sources means faster, cleaner results.",
            foreground="gray",
        ).pack(anchor="w")

        bar = ttk.Frame(outer, padding=(0, 12, 0, 6))
        bar.grid(row=1, column=0, sticky="ew")
        ttk.Label(bar, text="Presets:").pack(side="left")
        for name in core.PRESETS:
            ttk.Button(bar, text=name, command=lambda n=name: self.apply_preset(n)).pack(side="left", padx=2)
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.on_search())
        entry = ttk.Entry(bar, textvariable=self.search, width=18)
        entry.pack(side="right")
        ttk.Label(bar, text="Search").pack(side="right", padx=(0, 6))

        # Scrollable list
        wrap = ttk.Frame(outer)
        wrap.grid(row=2, column=0, sticky="nsew")
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(wrap, highlightthickness=0, borderwidth=0)
        scroll = ttk.Scrollbar(wrap, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.inner = ttk.Frame(self.canvas)
        self.inner.columnconfigure(0, weight=1)
        win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win, width=e.width))
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

        self.groups: List[GroupView] = []
        for name in core.GROUP_ORDER:
            members = [s for s in self.sources if s.group == name]
            if members:
                g = GroupView(self, self.inner, name, members)
                g.frame.grid(row=len(self.groups), column=0, sticky="ew")
                self.groups.append(g)

        # Footer
        foot = ttk.Frame(outer, padding=(0, 12, 0, 0))
        foot.grid(row=3, column=0, sticky="ew")
        foot.columnconfigure(1, weight=1)
        if self.clip_original is not None:
            ttk.Checkbutton(
                foot, text="Clipboard search", variable=self.clip_var, command=self.refresh_status
            ).grid(row=0, column=0, sticky="w")
        self.status = ttk.Label(foot, foreground="gray")
        self.status.grid(row=0, column=1, sticky="w", padx=12)
        ttk.Button(foot, text="Restore backup…", command=self.restore).grid(row=0, column=2, padx=2)
        ttk.Button(foot, text="Revert", command=self.revert).grid(row=0, column=3, padx=2)
        self.apply_btn = ttk.Button(foot, text="Apply", command=self.apply)
        self.apply_btn.grid(row=0, column=4, padx=(2, 0))
        self.refresh_status()

    def _on_wheel(self, event: tk.Event) -> None:
        delta = event.delta
        if abs(delta) >= 120:  # Windows-style wheel deltas
            delta //= 120
        self.canvas.yview_scroll(-delta, "units")

    # --------------------------------------------------------------- actions
    def on_search(self) -> None:
        self.query = self.search.get().strip().lower()
        row = 0
        for g in self.groups:
            if g.render():
                g.frame.grid(row=row, column=0, sticky="ew")
                row += 1
            else:
                g.frame.grid_remove()
        self.canvas.yview_moveto(0)

    def changes(self) -> Dict[str, bool]:
        return {b: v.get() for b, v in self.vars.items() if v.get() != self.original[b]}

    def clip_changed(self) -> bool:
        return self.clip_original is not None and self.clip_var.get() != self.clip_original

    def refresh_status(self) -> None:
        for g in self.groups:
            g.update_title()
        n = len(self.changes()) + (1 if self.clip_changed() else 0)
        on = sum(v.get() for v in self.vars.values())
        self.status.configure(
            text=f"{on} of {len(self.vars)} sources on" + (f"  ·  {n} unsaved change(s)" if n else "")
        )
        self.apply_btn.state(["!disabled"] if n else ["disabled"])

    def apply_preset(self, name: str) -> None:
        for b, v in core.preset_state(name, self.vars).items():
            self.vars[b].set(v)
        self.refresh_status()

    def revert(self) -> None:
        for b, v in self.original.items():
            self.vars[b].set(v)
        self.clip_var.set(bool(self.clip_original))
        self.refresh_status()

    def apply(self) -> None:
        ch = self.changes()
        off = sum(1 for v in ch.values() if not v)
        on = len(ch) - off
        lines = []
        if off:
            lines.append(f"Turn off {off} source(s)")
        if on:
            lines.append(f"Turn on {on} source(s)")
        if self.clip_changed():
            lines.append(f"Turn clipboard search {'on' if self.clip_var.get() else 'off'}")
        msg = "\n".join(lines) + "\n\nYour current settings are backed up first, then Spotlight restarts."
        if not messagebox.askyesno("Apply changes?", msg):
            return
        try:
            path = core.apply(ch, self.clip_var.get() if self.clip_changed() else None)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Could not apply", str(e))
            return
        self.original.update(ch)
        if self.clip_changed():
            self.clip_original = self.clip_var.get()
        self.refresh_status()
        messagebox.showinfo("Done", f"Spotlight updated.\n\nBackup saved to:\n{path}")

    def restore(self) -> None:
        core.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        path = filedialog.askopenfilename(
            title="Choose a backup",
            initialdir=str(core.BACKUP_DIR),
            filetypes=[("Spotlight Tuner backup", "corespotlightui-*.plist")],
        )
        if not path:
            return
        if not messagebox.askyesno("Restore backup?", f"Restore Spotlight settings from\n{path}?"):
            return
        try:
            from pathlib import Path

            core.restore(Path(path))
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Could not restore", str(e))
            return
        self.reload()
        messagebox.showinfo("Done", "Backup restored and Spotlight restarted.")

    def reload(self) -> None:
        for s in core.load_sources():
            self.original[s.bundle_id] = s.enabled
            if s.bundle_id in self.vars:
                self.vars[s.bundle_id].set(s.enabled)
        clip = core.clipboard_enabled()
        self.clip_original = clip
        self.clip_var.set(bool(clip))
        self.refresh_status()


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()
