"""Desktop window for Image Compressor."""
from __future__ import annotations

import os
import queue
import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk
from PIL import Image

from .background import MODEL_MB, MODEL_RAM_MB, model_for
from .batch import estimate, run_batch, startup_seconds
from .performance import free_memory_mb, profile
from .engine import INPUT_EXTS, Settings

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    HAS_DND = True
except Exception:  # noqa: BLE001
    HAS_DND = False

FORMAT_LABELS = {"Keep original": "keep", "JPG": "jpg", "PNG": "png", "WebP": "webp"}
BG_KEEP, BG_REMOVE = "Keep original", "Remove (transparent)"
BG_QUALITY_LABELS = {"Fast": "fast", "Better": "better", "Best": "best"}
PERF_LABELS = {"Low power": "low", "Balanced": "balanced", "Maximum speed": "max"}
PERF_HINTS = {"low": "1 CPU thread, lowest priority,\nless memory — PC stays responsive",
              "balanced": "{t} CPU threads, below-normal priority",
              "max": "{t} CPU threads, normal priority — fastest"}
ACCENT = "#3B82F6"
OK, WARN, ERR = "#22C55E", "#F59E0B", "#EF4444"


def human(n: float) -> str:
    if n is None:
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def human_time(s: float) -> str:
    s = max(0, int(round(s)))
    if s < 60:
        return f"{s}s"
    return f"{s // 60}m {s % 60:02d}s"


class Row:
    def __init__(self, path: Path):
        self.path = path
        self.size = path.stat().st_size
        try:
            with Image.open(path) as im:
                self.dims = f"{im.width}×{im.height}"
        except Exception:  # noqa: BLE001
            self.dims = "?"
        self.estimate = None
        self.est_secs = None
        self.result = None


_Base = TkinterDnD.DnDWrapper if HAS_DND else object


class App(ctk.CTk, _Base):
    def __init__(self):
        super().__init__()
        if HAS_DND:
            try:
                self.TkdndVersion = TkinterDnD._require(self)
            except Exception:  # noqa: BLE001
                pass
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("Image Compressor")
        self.geometry("1280x760")
        self.minsize(1100, 640)

        self.rows: dict[str, Row] = {}
        self.events: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.cancel = threading.Event()
        self.out_dir: Path | None = None
        self.run_started = 0.0

        self._build()
        self.after(100, self._poll)

    # ------------------------------------------------------------ layout
    def _build(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 8))
        ctk.CTkLabel(top, text="Image Compressor", font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        for text, cmd in (("Clear", self.clear), ("Remove selected", self.remove_selected),
                          ("+ Add folder", self.add_folder), ("+ Add images", self.add_files)):
            ctk.CTkButton(top, text=text, width=120, command=cmd,
                          fg_color=ACCENT if text.startswith("+") else "gray30").pack(side="right", padx=4)

        # ---- table
        mid = ctk.CTkFrame(self)
        mid.grid(row=1, column=0, sticky="nsew", padx=16, pady=8)
        mid.grid_columnconfigure(0, weight=1)
        mid.grid_rowconfigure(0, weight=1)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background="#1f1f1f", fieldbackground="#1f1f1f", foreground="#e5e5e5",
                        rowheight=28, borderwidth=0, font=("Segoe UI", 10))
        style.configure("Treeview.Heading", background="#2b2b2b", foreground="#e5e5e5",
                        font=("Segoe UI", 10, "bold"), relief="flat")
        style.map("Treeview", background=[("selected", "#1e40af")])
        cols = ("file", "dims", "size", "est", "result", "saved", "status")
        heads = ("File", "Dimensions", "Current size", "Estimate", "Result", "Saved", "Status")
        widths = (300, 110, 100, 100, 100, 80, 200)
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="extended")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w" if c in ("file", "status") else "e", stretch=c == "file")
        for tag, color in (("ok", OK), ("warn", WARN), ("err", ERR)):
            self.tree.tag_configure(tag, foreground=color)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        sb.grid(row=0, column=1, sticky="ns", pady=8, padx=(0, 8))
        self.drop_hint = ctk.CTkLabel(
            mid, text="Drop images here or click “+ Add images”" if HAS_DND else "Click “+ Add images” to start",
            text_color="gray60", font=ctk.CTkFont(size=16))
        self.drop_hint.place(relx=0.5, rely=0.5, anchor="center")
        if HAS_DND:
            for w in (self.tree, mid, self.drop_hint):
                try:
                    w.drop_target_register(DND_FILES)
                    w.dnd_bind("<<Drop>>", self._on_drop)
                except Exception:  # noqa: BLE001
                    pass
        self.tree.bind("<Delete>", lambda e: self.remove_selected())

        # ---- settings
        opts = ctk.CTkFrame(self)
        opts.grid(row=2, column=0, sticky="ew", padx=16, pady=8)
        for i in range(5):
            opts.grid_columnconfigure(i, weight=1)

        def label(parent, text):
            return ctk.CTkLabel(parent, text=text, font=ctk.CTkFont(weight="bold"))

        f1 = ctk.CTkFrame(opts, fg_color="transparent")
        f1.grid(row=0, column=0, sticky="nw", padx=12, pady=10)
        label(f1, "Output format").pack(anchor="w")
        self.fmt = ctk.CTkOptionMenu(f1, values=list(FORMAT_LABELS), command=lambda _: self._settings_changed())
        self.fmt.pack(anchor="w", pady=4)

        f2 = ctk.CTkFrame(opts, fg_color="transparent")
        f2.grid(row=0, column=1, sticky="nw", padx=12, pady=10)
        label(f2, "Background").pack(anchor="w")
        self.bg = ctk.CTkSegmentedButton(f2, values=[BG_KEEP, BG_REMOVE], command=lambda _: self._settings_changed())
        self.bg.set(BG_KEEP)
        self.bg.pack(anchor="w", pady=4)
        self.bg_opts = ctk.CTkFrame(f2, fg_color="transparent")
        ctk.CTkLabel(self.bg_opts, text="Quality").pack(side="left")
        self.bg_quality = ctk.CTkOptionMenu(self.bg_opts, values=list(BG_QUALITY_LABELS), width=110,
                                            command=lambda _: self._settings_changed())
        self.bg_quality.set("Better")
        self.bg_quality.pack(side="left", padx=6)
        self.bg_person = ctk.CTkCheckBox(self.bg_opts, text="Subject is a person", command=self._settings_changed)
        self.bg_person.pack(side="left", padx=(6, 0))

        f3 = ctk.CTkFrame(opts, fg_color="transparent")
        f3.grid(row=0, column=2, sticky="nw", padx=12, pady=10)
        self.limit = ctk.CTkCheckBox(f3, text="Max file size", font=ctk.CTkFont(weight="bold"),
                                     command=self._settings_changed)
        self.limit.select()
        self.limit.pack(anchor="w")
        row = ctk.CTkFrame(f3, fg_color="transparent")
        row.pack(anchor="w", pady=4)
        self.max_val = ctk.CTkEntry(row, width=80)
        self.max_val.insert(0, "200")
        self.max_val.pack(side="left")
        self.max_val.bind("<KeyRelease>", lambda e: self._settings_changed())
        self.max_unit = ctk.CTkOptionMenu(row, values=["KB", "MB"], width=70, command=lambda _: self._settings_changed())
        self.max_unit.pack(side="left", padx=6)
        self.q_label = ctk.CTkLabel(f3, text="Quality: 80")
        self.quality = ctk.CTkSlider(f3, from_=10, to=95, number_of_steps=85, width=180,
                                     command=lambda v: (self.q_label.configure(text=f"Quality: {int(v)}"),
                                                        self._settings_changed()))
        self.quality.set(80)

        f4 = ctk.CTkFrame(opts, fg_color="transparent")
        f4.grid(row=0, column=3, sticky="nw", padx=12, pady=10)
        label(f4, "Save to").pack(anchor="w")
        self.save_mode = ctk.CTkOptionMenu(f4, values=["Same folder as original", "Choose folder…"],
                                           command=self._save_mode_changed)
        self.save_mode.pack(anchor="w", pady=4)
        self.save_label = ctk.CTkLabel(f4, text="Saved as name_compressed.ext", text_color="gray60")
        self.save_label.pack(anchor="w")

        f5 = ctk.CTkFrame(opts, fg_color="transparent")
        f5.grid(row=0, column=4, sticky="nw", padx=12, pady=10)
        label(f5, "Performance").pack(anchor="w")
        self.perf = ctk.CTkOptionMenu(f5, values=list(PERF_LABELS), command=lambda _: self._settings_changed())
        self.perf.set("Balanced")
        self.perf.pack(anchor="w", pady=4)
        self.perf_label = ctk.CTkLabel(f5, text="", text_color="gray60", justify="left")
        self.perf_label.pack(anchor="w")

        self.note = ctk.CTkLabel(opts, text="", text_color=WARN, wraplength=1000, justify="left")
        self.note.grid(row=1, column=0, columnspan=5, sticky="w", padx=12, pady=(0, 8))

        # ---- actions + progress
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.grid(row=3, column=0, sticky="ew", padx=16, pady=(8, 16))
        bottom.grid_columnconfigure(1, weight=1)
        self.est_btn = ctk.CTkButton(bottom, text="Estimate", width=120, fg_color="gray30", command=self.run_estimate)
        self.est_btn.grid(row=0, column=0, rowspan=2, padx=(0, 12))
        self.progress = ctk.CTkProgressBar(bottom, height=14)
        self.progress.set(0)
        self.progress.grid(row=0, column=1, sticky="ew")
        self.status = ctk.CTkLabel(bottom, text="Add some images to begin.", anchor="w")
        self.status.grid(row=1, column=1, sticky="ew")
        self.start_btn = ctk.CTkButton(bottom, text="▶  Start", width=140, height=40,
                                       font=ctk.CTkFont(size=15, weight="bold"), command=self.start)
        self.start_btn.grid(row=0, column=2, rowspan=2, padx=(12, 0))
        self.open_btn = ctk.CTkButton(bottom, text="Open folder", width=110, fg_color="gray30",
                                      command=self.open_output)

        self._settings_changed()

    # ------------------------------------------------------------ files
    def _add_paths(self, paths):
        added = 0
        for p in paths:
            p = Path(p)
            if p.is_dir():
                self._add_paths(sorted(x for x in p.iterdir() if x.is_file()))
                continue
            if p.suffix.lower() not in INPUT_EXTS or "_compressed" in p.stem:
                continue
            key = str(p.resolve())
            if key in self.rows:
                continue
            try:
                row = Row(p)
            except OSError:
                continue
            self.rows[key] = row
            self.tree.insert("", "end", iid=key, values=(p.name, row.dims, human(row.size), "—", "—", "", "Ready"))
            added += 1
        self._refresh_summary()
        return added

    def add_files(self):
        exts = " ".join(f"*{e}" for e in sorted(INPUT_EXTS))
        paths = filedialog.askopenfilenames(title="Choose images", filetypes=[("Images", exts), ("All files", "*.*")])
        self._add_paths(paths)

    def add_folder(self):
        d = filedialog.askdirectory(title="Choose a folder of images")
        if d:
            self._add_paths([d])

    def _on_drop(self, event):
        self._add_paths(self.tk.splitlist(event.data))

    def remove_selected(self):
        if self._busy():
            return
        for iid in self.tree.selection():
            self.tree.delete(iid)
            self.rows.pop(iid, None)
        self._refresh_summary()

    def clear(self):
        if self._busy():
            return
        self.tree.delete(*self.tree.get_children())
        self.rows.clear()
        self.progress.set(0)
        self.open_btn.grid_forget()
        self._refresh_summary()

    # ------------------------------------------------------------ settings
    def settings(self) -> Settings | None:
        max_bytes = None
        if self.limit.get():
            try:
                v = float(self.max_val.get().replace(",", "."))
                if v <= 0:
                    raise ValueError
            except ValueError:
                return None
            max_bytes = int(v * (1024 if self.max_unit.get() == "KB" else 1024 * 1024))
        return Settings(fmt=FORMAT_LABELS[self.fmt.get()], max_bytes=max_bytes, quality=int(self.quality.get()),
                        remove_bg=self.bg.get() == BG_REMOVE, out_dir=self.out_dir,
                        bg_quality=BG_QUALITY_LABELS[self.bg_quality.get()], bg_portrait=bool(self.bg_person.get()),
                        performance=PERF_LABELS[self.perf.get()])

    def _settings_changed(self):
        if self.limit.get():
            self.max_val.configure(state="normal")
            self.max_unit.configure(state="normal")
            self.q_label.pack_forget()
            self.quality.pack_forget()
        else:
            self.max_val.configure(state="disabled")
            self.max_unit.configure(state="disabled")
            self.q_label.pack(anchor="w")
            self.quality.pack(anchor="w")
        notes = []
        p = profile(PERF_LABELS[self.perf.get()])
        self.perf_label.configure(text=PERF_HINTS[p.mode].format(t=p.threads))
        if self.bg.get() == BG_REMOVE:
            self.bg_opts.pack(anchor="w", pady=(2, 0))
            if self.fmt.get() == "JPG":
                notes.append("JPG can't be transparent — images will be saved as PNG.")
            elif self.fmt.get() == "Keep original":
                notes.append("JPG images will be saved as PNG to keep the transparent background.")
            model = model_for(BG_QUALITY_LABELS[self.bg_quality.get()], bool(self.bg_person.get()))
            note = f"AI model “{model}” (≈{MODEL_MB.get(model, 170)} MB, downloaded once on first use)."
            if self.bg_quality.get() == "Best":
                note += " Best is most accurate but slower."
            notes.append(note)
            need, free = MODEL_RAM_MB.get(model, 700), free_memory_mb()
            if free is not None and free < need:
                notes.append(f"⚠ Only {free} MB memory free; this model needs about {need} MB. "
                             "Close some programs or choose a lower quality.")
        else:
            self.bg_opts.pack_forget()
        if self.limit.get() and self.settings() is None:
            notes.append("Enter a valid max size number.")
        self.note.configure(text="   ".join(notes))
        # settings changed → old estimates are stale
        for key, row in self.rows.items():
            if row.estimate is not None and row.result is None:
                row.estimate = None
                self._set(key, est="—")
        self._refresh_summary()

    def _save_mode_changed(self, choice):
        if choice.startswith("Choose"):
            d = filedialog.askdirectory(title="Save compressed images to")
            if d:
                self.out_dir = Path(d)
                self.save_label.configure(text=f"→ {self.out_dir}")
                return
            self.save_mode.set("Same folder as original")
        self.out_dir = None
        self.save_label.configure(text="Saved as name_compressed.ext")

    # ------------------------------------------------------------ helpers
    def _busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    def _set(self, key, **kw):
        if not self.tree.exists(key):
            return
        cols = ("file", "dims", "size", "est", "result", "saved", "status")
        vals = list(self.tree.item(key, "values"))
        tag = kw.pop("tag", None)
        for k, v in kw.items():
            vals[cols.index(k)] = v
        self.tree.item(key, values=vals, tags=(tag,) if tag else ())

    def _refresh_summary(self):
        if self.rows:
            self.drop_hint.place_forget()
        else:
            self.drop_hint.place(relx=0.5, rely=0.5, anchor="center")
        if self._busy():
            return
        total = sum(r.size for r in self.rows.values())
        text = f"{len(self.rows)} image(s), {human(total)} total." if self.rows else "Add some images to begin."
        ests = [r for r in self.rows.values() if r.estimate is not None]
        if ests and len(ests) == len(self.rows):
            est = sum(r.estimate for r in ests)
            s = self.settings()
            secs = sum(r.est_secs for r in ests) + (startup_seconds(s) if s else 0)
            pct = 100 * (1 - est / total) if total else 0
            text += f"  Estimated result: ~{human(est)} (−{pct:.0f}%), about {human_time(secs)}."
        self.status.configure(text=text)

    def _set_running(self, running: bool):
        state = "disabled" if running else "normal"
        self.est_btn.configure(state=state)
        if running:
            self.start_btn.configure(text="■  Cancel", fg_color=ERR, hover_color="#b91c1c", command=self.cancel_run)
        else:
            self.start_btn.configure(text="▶  Start", fg_color=ACCENT, hover_color="#2563eb", command=self.start)

    # ------------------------------------------------------------ estimate
    def run_estimate(self):
        s = self.settings()
        if s is None or not self.rows or self._busy():
            if s is None:
                messagebox.showwarning("Image Compressor", "Please enter a valid max file size.")
            return
        keys = list(self.rows)
        self.cancel.clear()
        self._set_running(True)
        self.progress.set(0)
        self.status.configure(text="Estimating…")

        def work():
            for i, key in enumerate(keys):
                if self.cancel.is_set():
                    break
                try:
                    b, secs = estimate(self.rows[key].path, s)
                    self.events.put(("est", key, b, secs, None))
                except Exception as e:  # noqa: BLE001
                    self.events.put(("est", key, None, 0, str(e)))
                self.events.put(("prog", (i + 1) / len(keys)))
            self.events.put(("est_done",))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    # ------------------------------------------------------------ run
    def start(self):
        s = self.settings()
        if s is None:
            messagebox.showwarning("Image Compressor", "Please enter a valid max file size.")
            return
        if not self.rows:
            messagebox.showinfo("Image Compressor", "Add some images first.")
            return
        if self._busy():
            return
        keys = list(self.rows)
        for key in keys:
            self.rows[key].result = None
            self._set(key, result="—", saved="", status="Waiting…")
        self.cancel.clear()
        self._set_running(True)
        self.progress.set(0)
        self.open_btn.grid_forget()
        self.run_started = time.perf_counter()
        est_total = sum((self.rows[k].est_secs or 0) for k in keys)
        if est_total:
            est_total += startup_seconds(s)
        self.status.configure(text=f"Starting… (estimated {human_time(est_total)})" if est_total else "Starting…")
        if s.remove_bg:
            m = model_for(s.bg_quality, s.bg_portrait)
            self.status.configure(text=f"Loading background-removal model “{m}” "
                                       f"(first time downloads ≈{MODEL_MB.get(m, 170)} MB)…")

        def on_event(e):
            self.events.put(("run", keys, e))

        self.worker = threading.Thread(
            target=run_batch, args=([self.rows[k].path for k in keys], s, on_event, self.cancel), daemon=True)
        self.worker.start()

    def cancel_run(self):
        self.cancel.set()
        self.status.configure(text="Cancelling after the current image…")

    def open_output(self):
        target = self.out_dir
        if target is None:
            done = [r.result for r in self.rows.values() if r.result and r.result.out]
            target = done[0].out.parent if done else None
        if target:
            os.startfile(target)  # noqa: S606 - Windows only

    # ------------------------------------------------------------ events
    def _poll(self):
        try:
            while True:
                self._handle(self.events.get_nowait())
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _handle(self, ev):
        kind = ev[0]
        if kind == "prog":
            self.progress.set(ev[1])
        elif kind == "est":
            _, key, b, secs, err = ev
            row = self.rows.get(key)
            if row is None:
                return
            if err:
                self._set(key, est="?", status="Can't read image", tag="err")
            else:
                row.estimate, row.est_secs = b, secs
                self._set(key, est=f"~{human(b)}")
        elif kind == "est_done":
            self._set_running(False)
            self.progress.set(1)
            self.worker = None
            self._refresh_summary()
        elif kind == "run":
            self._handle_run(ev[1], ev[2])

    def _handle_run(self, keys, e):
        t = e["type"]
        n = len(keys)
        if t == "start":
            i = e["index"]
            self._set(keys[i], status="⏳ Compressing…")
            self.status.configure(text=f"Compressing {i + 1} / {n}: {self.rows[keys[i]].path.name}")
        elif t in ("done", "error"):
            i, r = e["index"], e["result"]
            key = keys[i]
            row = self.rows.get(key)
            if row:
                row.result = r
            if r.error:
                self._set(key, status=f"✗ {r.error[:60]}", tag="err")
            else:
                pct = 100 * (1 - r.out_bytes / r.orig_bytes) if r.orig_bytes else 0
                status = "✓ Done"
                tag = "ok"
                if not r.met_target:
                    status, tag = "⚠ Couldn't reach max size", "warn"
                elif r.format_changed:
                    status = f"✓ Done (saved as {r.out.suffix[1:].upper()})"
                self._set(key, result=human(r.out_bytes), saved=f"{pct:.0f}%", status=status, tag=tag)
            done = i + 1
            self.progress.set(done / n)
            self.status.configure(text=f"{done} / {n} done · about {human_time(e['eta'])} left")
        elif t == "finished":
            self.worker = None
            self._set_running(False)
            res = e["results"]
            ok = [r for r in res if not r.error]
            before = sum(r.orig_bytes for r in ok)
            after = sum(r.out_bytes for r in ok)
            saved = before - after
            pct = 100 * saved / before if before else 0
            errs = len(res) - len(ok)
            missed = sum(1 for r in ok if not r.met_target)
            msg = (f"{'Cancelled. ' if e['cancelled'] else ''}{len(ok)} image(s) compressed in "
                   f"{human_time(e['seconds'])}: {human(before)} → {human(after)} "
                   f"(saved {human(saved)}, {pct:.0f}%).")
            if errs:
                msg += f"  {errs} failed."
            if missed:
                msg += f"  {missed} couldn't reach the max size."
            self.status.configure(text=msg)
            if ok:
                self.open_btn.grid(row=0, column=3, rowspan=2, padx=(8, 0))


def main():
    App().mainloop()


if __name__ == "__main__":
    main()
