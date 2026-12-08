"""Interface Tk du plugin (thread principal uniquement)."""
from __future__ import annotations

import copy
import logging
import os
import queue
import subprocess
import sys
import tkinter as tk
from tkinter import ttk
from typing import Callable

from . import render
from .settings import Settings
from .worker import Worker

logger = logging.getLogger(__name__)

TICK_MS = 40
RESIZE_MS = 250          # au plus 4 redessins par seconde pendant un redimensionnement
MIN_WIDTH = 120          # largeur demandée : la vue s'étire ensuite à la largeur de la fenêtre EDMC
MIN_HEIGHT, MAX_HEIGHT = 40, 600
GRIP_BG = "#3a3a3a"
DEFAULT_DEVICE_LABEL = "Default output (loopback)"
MODES = [("spectrum", "Spectrum"), ("scroll", "Wave"), ("scope", "Scope")]
LABEL_FG = "#9a9a9a"


class ScrollingImage:
    """Image défilante de droite à gauche sans redessin complet.

    La même ``PhotoImage`` est affichée deux fois côte à côte ; on écrit les nouvelles
    colonnes au curseur (tampon circulaire) puis on décale les deux copies.
    """

    def __init__(self, canvas: tk.Canvas, width: int, height: int) -> None:
        self.canvas, self.w, self.h = canvas, width, height
        self.img = tk.PhotoImage(width=width, height=height)
        self.a = canvas.create_image(0, 0, image=self.img, anchor="nw")
        self.b = canvas.create_image(width, 0, image=self.img, anchor="nw")
        self.clear()

    def clear(self) -> None:
        self.img.put(render.BG, to=(0, 0, self.w, self.h))
        self.cursor = 0
        self._place()

    def _place(self) -> None:
        self.canvas.coords(self.a, -self.cursor, 0)
        self.canvas.coords(self.b, self.w - self.cursor, 0)

    def add(self, columns: list[list[str]]) -> None:
        if not columns:
            return
        columns = columns[-self.w:]
        x = self.cursor
        first = columns[:self.w - x]
        self.img.put(render.put_data(first), to=(x, 0))
        rest = columns[len(first):]
        if rest:
            self.img.put(render.put_data(rest), to=(0, 0))
        self.cursor = (self.cursor + len(columns)) % self.w
        self._place()

    def set_visible(self, visible: bool) -> None:
        state = "normal" if visible else "hidden"
        self.canvas.itemconfigure(self.a, state=state)
        self.canvas.itemconfigure(self.b, state=state)

    def destroy(self) -> None:
        self.canvas.delete(self.a, self.b)


class Panel:
    """Cadre affiché dans la fenêtre principale d'EDMC."""

    def __init__(self, parent: tk.Widget, plugin_dir: str, settings: Settings,
                 save_settings: Callable[[Settings], None], shutting_down: Callable[[], bool],
                 theme_update: Callable[[tk.Widget], None] = lambda w: None, worker_factory=Worker) -> None:
        self.settings = settings
        self._save_settings = save_settings
        self._shutting_down = shutting_down
        self._theme_update = theme_update
        self.capturing = False
        self._devices: dict[str, str] = {DEFAULT_DEVICE_LABEL: ""}
        self._last_saved_dir: str | None = None
        self._gain = render.AutoGain()
        self._pooler = render.ColumnResampler()
        self._frame_rate = 0.0
        self._gen = 0                       # génération des réglages envoyés au worker
        self._resize_job = None
        self._pending_size: tuple[int, int] | None = None
        self._drag: tuple[int, int] | None = None

        self.frame = f = tk.Frame(parent)
        f.columnconfigure(0, weight=1)
        # width=1 : les textes ne dictent pas la largeur du cadre (c'est le canvas qui la fixe),
        # sinon un long nom de périphérique élargirait toute la fenêtre d'EDMC.
        self.lbl_status = tk.Label(f, text="C14 SoundViewer", anchor="w", width=1)
        self.lbl_status.grid(row=0, column=0, sticky="ew")
        self.lbl_level = tk.Label(f, text="", anchor="e")
        self.lbl_level.grid(row=0, column=1, sticky="e")

        self.combo = ttk.Combobox(f, state="readonly", width=1, postcommand=self._load_devices)
        self.combo.grid(row=1, column=0, sticky="ew", padx=(0, 4))
        self.combo.set(settings.device or DEFAULT_DEVICE_LABEL)
        self.combo.bind("<<ComboboxSelected>>", self._on_device)
        self.bt_run = tk.Button(f, text="▶", width=3, command=self.toggle)
        self.bt_run.grid(row=1, column=1, sticky="e")

        # La vue suit la largeur de la fenêtre EDMC ; la poignée dessous règle sa hauteur.
        self.canvas = tk.Canvas(f, highlightthickness=0, bd=0)
        self.canvas.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        self.canvas.bind("<Configure>", self._on_configure)
        self.grip = tk.Frame(f, height=5, cursor="sb_v_double_arrow", bg=GRIP_BG)
        self.grip.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 2))
        self.grip.bind("<ButtonPress-1>", self._grip_press)
        self.grip.bind("<B1-Motion>", self._grip_drag)
        self.grip.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))

        bar = tk.Frame(f)
        bar.grid(row=4, column=0, columnspan=2, sticky="ew")
        self.mode_buttons: dict[str, tk.Button] = {}
        for i, (mode, label) in enumerate(MODES):
            b = tk.Button(bar, text=label, command=lambda m=mode: self.set_mode(m), padx=4)
            b.grid(row=0, column=i, padx=(0, 3))
            self.mode_buttons[mode] = b
        # Échelle des fréquences du spectrogramme : le texte indique l'échelle affichée.
        self.bt_scale = tk.Button(bar, command=self.toggle_scale, padx=4, width=3)
        self.bt_scale.grid(row=0, column=len(MODES), padx=(6, 3))
        bar.columnconfigure(len(MODES) + 1, weight=1)
        self.bt_folder = tk.Button(bar, text="Folder", command=self.open_folder, padx=4)
        self.bt_save = tk.Button(bar, text="Save", command=self.save, padx=4, state=tk.DISABLED)
        self.bt_save.grid(row=0, column=len(MODES) + 3, sticky="e")

        self._build_display()
        theme_update(f)
        self._restyle()

        self.worker = worker_factory(plugin_dir, settings)
        self.worker.start()
        self.frame.after(TICK_MS, self._tick)

    # --- Construction de l'affichage ----------------------------------------
    def _build_display(self) -> None:
        s = self.settings
        self.canvas.delete("all")
        self.canvas.configure(width=MIN_WIDTH, height=s.height, bg=render.BG)
        self.image = ScrollingImage(self.canvas, s.width, s.height)
        self.scope = self.canvas.create_polygon(0, 0, 0, 0, fill=render.WAVE_FG, outline=render.WAVE_FG)
        self.scope_mid = self.canvas.create_line(0, s.height // 2, s.width, s.height // 2, fill=render.WAVE_MID)
        font = ("TkDefaultFont", 7)
        self.lbl_top = self.canvas.create_text(3, 2, anchor="nw", fill=LABEL_FG, font=font)
        self.lbl_mid = self.canvas.create_text(3, s.height // 2, anchor="w", fill=LABEL_FG, font=font)
        self.lbl_bottom = self.canvas.create_text(3, s.height - 2, anchor="sw", fill=LABEL_FG, font=font)
        self._apply_mode()

    def _apply_mode(self) -> None:
        s = self.settings
        scope = s.mode == "scope"
        self.image.set_visible(not scope)
        self.canvas.itemconfigure(self.scope, state="normal" if scope else "hidden")
        self.canvas.itemconfigure(self.scope_mid, state="normal" if scope else "hidden")
        if s.mode == "spectrum":
            lo, mid, hi = render.freq_axis(s.freq_scale, s.fmin, s.fmax)
            self.canvas.itemconfigure(self.lbl_top, text=render.format_freq(hi))
            self.canvas.itemconfigure(self.lbl_mid, text=render.format_freq(mid))
            self.canvas.itemconfigure(self.lbl_bottom, text=render.format_freq(lo))
        else:
            self.canvas.itemconfigure(self.lbl_top, text=f"{s.span:g} s" if s.mode == "scroll" else f"{s.scope_ms:g} ms")
            self.canvas.itemconfigure(self.lbl_mid, text="")
            self.canvas.itemconfigure(self.lbl_bottom, text="")
        for item in (self.lbl_top, self.lbl_mid, self.lbl_bottom):
            self.canvas.tag_raise(item)
        self.image.clear()
        self._pooler.reset()
        self._gain.reset()
        self._restyle()

    def _restyle(self) -> None:
        """Bouton du mode actif en relief enfoncé (après theme.update qui peut tout repeindre)."""
        for mode, b in self.mode_buttons.items():
            b.configure(relief=tk.SUNKEN if mode == self.settings.mode else tk.RAISED)
        self.bt_scale.configure(text="Log" if self.settings.freq_scale == "log" else "Lin",
                                state=tk.NORMAL if self.settings.mode == "spectrum" else tk.DISABLED)
        self.canvas.configure(bg=render.BG)
        self.grip.configure(bg=GRIP_BG)

    # --- Redimensionnement -----------------------------------------------------
    def _on_configure(self, event) -> None:
        """Taille réelle du canvas changée (fenêtre EDMC ou poignée) : redessin limité à 4/s."""
        self._pending_size = (event.width, event.height)
        if self._resize_job is None:
            self._resize_job = self.frame.after(RESIZE_MS, self._apply_resize)

    def _apply_resize(self) -> None:
        self._resize_job = None
        if self._pending_size is None or self._shutting_down():
            return
        w, h = max(MIN_WIDTH, self._pending_size[0]), max(MIN_HEIGHT, self._pending_size[1])
        s = self.settings
        if (w, h) == (s.width, s.height):
            return
        s.width, s.height = w, h
        self._build_display()
        self._update_pooling()
        self._send_config(backfill=True)   # redessine les dernières secondes à la nouvelle taille
        self._save_settings(s)

    def _grip_press(self, event) -> None:
        self._drag = (event.y_root, self.settings.height)

    def _grip_drag(self, event) -> None:
        if self._drag is None:
            return
        y0, h0 = self._drag
        h = min(MAX_HEIGHT, max(MIN_HEIGHT, h0 + event.y_root - y0))
        self.canvas.configure(height=h)    # déclenche <Configure> -> _apply_resize

    def _send_config(self, backfill: bool = False) -> None:
        """Envoie les réglages au worker ; les données calculées avec les anciens seront ignorées."""
        self._gen += 1
        self.worker.send("config", settings=copy.copy(self.settings), gen=self._gen, backfill=backfill)

    # --- Actions utilisateur -------------------------------------------------
    def _load_devices(self) -> None:
        if len(self._devices) <= 1:
            self.set_status("Listing devices…")
            self.worker.send("connect")

    def _on_device(self, _event=None) -> None:
        self.settings.device = self._devices.get(self.combo.get(), "")
        self._save_settings(self.settings)
        self._send_config()
        if self.capturing:
            self.worker.send("start")

    def toggle(self) -> None:
        if self.capturing:
            self.worker.send("stop")
        else:
            self.set_status("Starting…")
            self._send_config()
            self.worker.send("start")

    def set_mode(self, mode: str) -> None:
        if mode == self.settings.mode:
            return
        self.settings.mode = mode
        self._save_settings(self.settings)
        self._apply_mode()
        self._send_config(backfill=True)   # la nouvelle vue affiche tout de suite les dernières secondes

    def toggle_scale(self) -> None:
        """Bascule linéaire / logarithmique ; les dernières secondes sont redessinées dans la nouvelle échelle."""
        self.settings.freq_scale = "linear" if self.settings.freq_scale == "log" else "log"
        self._save_settings(self.settings)
        self._apply_mode()
        self._send_config(backfill=True)

    def save(self) -> None:
        self.set_status("Saving…")
        self.worker.send("save")

    def open_folder(self) -> None:
        if not self._last_saved_dir:
            return
        try:
            if sys.platform == "win32":
                os.startfile(self._last_saved_dir)
            else:
                subprocess.Popen(["xdg-open", self._last_saved_dir])
        except OSError as e:
            self.set_status(f"Cannot open folder: {e}")

    def apply_settings(self, settings: Settings) -> None:
        """Nouveaux réglages (fenêtre des préférences)."""
        old = self.settings
        settings.width = old.width          # la largeur suit la fenêtre, elle n'est pas un réglage
        self.settings = settings
        if old.height != settings.height:
            self._build_display()
        else:
            self._apply_mode()
        self._update_pooling()
        self._send_config(backfill=True)    # nouvelle plage de fréquences/contraste appliquée au passé aussi

    def stop(self) -> None:
        """Fermeture d'EDMC : arrête le thread (et le serveur s'il a été lancé par nous)."""
        self.worker.send("quit")
        self.worker.join(timeout=2)

    def set_status(self, text: str) -> None:
        self.lbl_status.configure(text=text)

    # --- Messages du thread de travail ---------------------------------------
    def _tick(self) -> None:
        if self._shutting_down():
            return
        try:
            for _ in range(200):
                kind, data = self.worker.out.get_nowait()
                try:
                    self._handle(kind, data)
                except Exception:
                    logger.exception("Affichage du message %s", kind)
        except queue.Empty:
            pass
        self.frame.after(TICK_MS, self._tick)

    def _update_pooling(self) -> None:
        if self._frame_rate:
            self._pooler.reset(render.columns_per_frame(self._frame_rate, self.settings.span, self.settings.width))

    _DATA = ("spectrum", "envelope", "wave")

    def _handle(self, kind: str, d: dict) -> None:
        s = self.settings
        if kind in self._DATA and d.get("gen") != self._gen:
            return   # calculé avec d'anciens réglages (taille, mode, fréquences) : ignoré
        if kind == "spectrum":
            if d["frame_rate"] != self._frame_rate:
                self._frame_rate = d["frame_rate"]
                self._update_pooling()
            pooled = self._pooler.push(render.split_frames(d["data"], d["count"], d["bins"]))
            self.image.add([render.spectrum_column(c) for c in pooled])
        elif kind == "envelope":
            gain = self._gain.update(max(max(map(abs, d["max"])), max(map(abs, d["min"]))))
            self.image.add([render.envelope_column(lo, hi, s.height, gain) for lo, hi in zip(d["min"], d["max"])])
            self.canvas.itemconfigure(self.lbl_bottom, text=f"gain ×{gain:.0f}")
        elif kind == "wave":
            if d["max"]:
                gain = self._gain.update(max(max(map(abs, d["max"])), max(map(abs, d["min"]))))
                self.canvas.coords(self.scope, *render.wave_polygon(d["min"], d["max"], s.width, s.height, gain))
                self.canvas.itemconfigure(self.lbl_bottom, text=f"gain ×{gain:.0f}")
        elif kind == "levels":
            peak = d.get("peak")
            self.lbl_level.configure(text="silence" if peak is None or peak < -150 else f"peak {peak:.0f} dB")
        elif kind == "devices":
            self._devices = {DEFAULT_DEVICE_LABEL: ""}
            for dev in d["devices"]:
                tag = "output" if dev["kind"] == "loopback" else "input"
                self._devices[f"[{tag}] {dev['name']}"] = dev["name"]
            self.combo.configure(values=list(self._devices))
            current = next((k for k, v in self._devices.items() if v == s.device), DEFAULT_DEVICE_LABEL)
            self.combo.set(current)
            self.set_status("Choose a device and press ▶")
        elif kind == "started":
            self.capturing = True
            self.bt_run.configure(text="■")
            self.bt_save.configure(state=tk.NORMAL)
            dev = d["status"].get("device") or {}
            self._frame_rate = d["status"].get("frame_rate", 0.0)
            self._update_pooling()
            self.image.clear()
            self._gain.reset()
            self.set_status(f"Listening: {dev.get('name', '?')}")
        elif kind == "stopped":
            self.capturing = False
            self.bt_run.configure(text="▶")
            self.bt_save.configure(state=tk.DISABLED)
            self.lbl_level.configure(text="")
            if not self.lbl_status.cget("text").startswith("⚠"):
                self.set_status("Stopped")
        elif kind == "reset":
            self.image.clear()
            self._pooler.reset()
        elif kind == "saved":
            files = d["files"]
            self._last_saved_dir = os.path.dirname(files[0]) if files else None
            self.set_status("Saved: " + ", ".join(os.path.basename(p) for p in files))
            if self._last_saved_dir:
                self.bt_folder.grid(row=0, column=len(MODES) + 2, sticky="e", padx=(0, 3))
        elif kind == "info":
            self.set_status(d["text"])
        elif kind == "error":
            self.set_status(f"⚠ {d['text']}")
            logger.warning("C14 : %s", d["text"])


class PrefsForm:
    """Onglet du plugin dans les préférences d'EDMC (widgets myNotebook)."""

    FIELDS = [
        ("Server", None),
        ("port", "Server port"),
        ("server_path", "Server path (empty = bundled)"),
        ("Display", None),
        ("height", "Height (px) — or drag the bar under the view"),
        ("span", "Scrolling time span (s)"),
        ("fmin", "Min frequency (Hz)"),
        ("fmax", "Max frequency (Hz)"),
        ("db_min", "Spectrum floor (dBFS)"),
        ("db_max", "Spectrum ceiling (dBFS)"),
        ("scope_ms", "Scope window (ms)"),
        ("Recording", None),
        ("save_dir", "Folder (empty = Documents/C14-SoundViewer)"),
        ("save_seconds", "Seconds saved (1-30)"),
    ]

    def __init__(self, parent, nb, settings: Settings, version: str) -> None:
        self.frame = nb.Frame(parent)
        self.frame.columnconfigure(1, weight=1)
        self.vars: dict[str, tk.StringVar] = {}
        row = 0
        for key, label in self.FIELDS:
            if label is None:
                nb.Label(self.frame, text=key, font=("TkDefaultFont", 9, "bold")).grid(
                    row=row, column=0, sticky="w", padx=10, pady=(8, 2))
            else:
                nb.Label(self.frame, text=label).grid(row=row, column=0, sticky="w", padx=20)
                var = tk.StringVar(value=f"{getattr(settings, key):g}" if isinstance(getattr(settings, key), float)
                                   else str(getattr(settings, key)))
                nb.EntryMenu(self.frame, textvariable=var).grid(row=row, column=1, sticky="ew", padx=10, pady=1)
                self.vars[key] = var
            row += 1
        nb.Label(self.frame, text=f"C14 SoundViewer {version} — nothing is written to disk unless you press Save.").grid(
            row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(10, 4))

    def read(self, base: Settings) -> Settings:
        s = copy.copy(base)
        for key, var in self.vars.items():
            default = getattr(base, key)
            try:
                setattr(s, key, type(default)(var.get().strip()))
            except ValueError:
                pass   # saisie invalide : on garde l'ancienne valeur
        return s.clamp()
