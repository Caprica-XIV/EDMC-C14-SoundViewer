"""Thread de travail : tout le dialogue HTTP avec C14-webservice.

Règle EDMC : seul le thread principal touche à Tk. Ce thread reçoit des commandes
(``send``) et publie ses résultats dans la file ``out`` ; l'interface vide cette
file depuis le thread principal (``after``). Aucun appel Tk ici.
"""
from __future__ import annotations

import base64
import copy
import logging
import queue
import threading
import time

import requests

from . import launcher
from .settings import Settings

logger = logging.getLogger(__name__)

POLL = 0.04            # s entre deux lectures de données (~20-25 images/s)
STATUS_EVERY = 1.0     # s entre deux lectures d'état (niveaux)
START_TIMEOUT = 15.0   # s d'attente du serveur après son lancement


class WorkerError(Exception):
    pass


class Worker(threading.Thread):
    def __init__(self, plugin_dir: str, settings: Settings, session_factory=requests.Session,
                 find_server=launcher.find_server, launch=launcher.launch) -> None:
        super().__init__(name="C14 SoundViewer worker", daemon=True)
        self.plugin_dir = plugin_dir
        self.settings = copy.copy(settings)
        self.cmds: queue.Queue = queue.Queue()
        self.out: queue.Queue = queue.Queue()
        self._session_factory = session_factory
        self._find_server = find_server
        self._launch = launch
        self._proc = None            # serveur lancé par nous (sinon on ne l'arrête pas)
        self._quit = False
        self.capturing = False
        self.stream_id = None
        self.rate = 48000
        self.frame_rate = 93.75
        self.gen = 0                 # génération des réglages : l'interface ignore les données périmées
        self._pos = 0                # dernière position connue du flux, en échantillons
        self._spec_since = None
        self._env_since = None
        self._recovering = False

    # --- API côté interface (thread principal) --------------------------------
    def send(self, cmd: str, **kw) -> None:
        self.cmds.put((cmd, kw))

    # --- Interne ------------------------------------------------------------------
    def _post(self, kind: str, **data) -> None:
        self.out.put((kind, data))

    @property
    def _base(self) -> str:
        return f"http://127.0.0.1:{self.settings.port}"

    def _request(self, method: str, path: str, timeout: float = 2.0, **kw) -> dict:
        r = self.session.request(method, self._base + path, timeout=timeout, **kw)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code != 200:
            raise WorkerError(data.get("error") or f"HTTP {r.status_code}")
        return data

    def _alive(self) -> dict | None:
        try:
            st = self._request("GET", "/status", timeout=0.5)
            return st if "version" in st else None
        except (requests.RequestException, WorkerError):
            return None

    def _ensure_server(self) -> dict:
        st = self._alive()
        if st:
            return st
        path = self._find_server(self.plugin_dir, self.settings.server_path)
        if not path:
            hint = (" Under Proton/Wine, run the Linux C14-webservice natively." if launcher.running_under_wine()
                    else "")
            raise WorkerError(f"{launcher.EXE_NAME} not found in the plugin folder.{hint}")
        self._post("info", text="Starting server…")
        try:
            self._proc = self._launch(path, self.settings.port)
        except OSError as e:
            raise WorkerError(f"cannot launch server: {e}")
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline and not self._quit:
            if self._proc is not None and self._proc.poll() is not None:
                raise WorkerError(f"server exited (code {self._proc.returncode}), "
                                  f"see {launcher.default_log_file()}")
            st = self._alive()
            if st:
                return st
            time.sleep(0.25)
        raise WorkerError("server does not answer")

    def run(self) -> None:
        self.session = self._session_factory()
        next_status = 0.0
        while not self._quit:
            try:
                cmd, kw = self.cmds.get(timeout=POLL if self.capturing else 0.5)
                self._on_command(cmd, kw)
                continue
            except queue.Empty:
                pass
            except Exception as e:   # une commande en échec ne doit jamais tuer le thread
                self._fail(e)
                continue
            if not self.capturing:
                continue
            try:
                self._poll_data()
                if time.monotonic() >= next_status:
                    next_status = time.monotonic() + STATUS_EVERY
                    self._poll_status()
                self._recovering = False
            except Exception as e:
                self._lost(e)
        self.session.close()

    def _fail(self, e: Exception) -> None:
        if not isinstance(e, (WorkerError, requests.RequestException)):
            logger.exception("Erreur inattendue")
        self._post("error", text=str(e) if isinstance(e, WorkerError) else "server not responding")

    def _lost(self, e: Exception) -> None:
        """Connexion perdue pendant la capture : une tentative de relance, puis abandon."""
        if isinstance(e, requests.RequestException) and not self._recovering:
            self._recovering = True
            logger.warning("Serveur perdu (%s), tentative de relance", e)
            try:
                self._start()
                return
            except Exception as e2:
                e = e2
        self.capturing = False
        self._fail(e)
        self._post("stopped")

    def _on_command(self, cmd: str, kw: dict) -> None:
        if cmd == "connect":
            st = self._ensure_server()
            devices = self._request("GET", "/devices", timeout=5)["devices"]
            self._post("devices", devices=devices, status=st)
        elif cmd == "start":
            self._start()
        elif cmd == "stop":
            self._stop_capture()
        elif cmd == "config":
            self.settings = copy.copy(kw["settings"])
            self.gen = kw.get("gen", self.gen)
            if kw.get("backfill") and self.capturing and self._pos > 0:
                # Redimensionnement / changement de mode : on redemande les dernières secondes
                # (le serveur les garde en mémoire) pour redessiner la vue sans la vider.
                span = self.settings.span
                self._spec_since = max(0, int(self._pos * self.frame_rate / self.rate - span * self.frame_rate))
                self._env_since = max(0, int(self._pos - span * self.rate))
            else:
                self._spec_since = self._env_since = None
        elif cmd == "save":
            body = {"seconds": self.settings.save_seconds, "fmax": self.settings.fmax,
                    "db_min": self.settings.db_min, "db_max": self.settings.db_max}
            if self.settings.save_dir:
                body["dir"] = self.settings.save_dir
            files = self._request("POST", "/save", timeout=15, json=body)["files"]
            self._post("saved", files=files)
        elif cmd == "quit":
            self._shutdown()

    def _start(self) -> None:
        self._ensure_server()
        body = {"name": self.settings.device} if self.settings.device else {}
        try:
            st = self._request("POST", "/start", timeout=8, json=body)
        except WorkerError as e:
            if not body:
                raise
            # Périphérique mémorisé introuvable (débranché, renommé) : on retombe sur le défaut.
            self._post("info", text=f"Device unavailable ({e}), using default output")
            st = self._request("POST", "/start", timeout=8, json={})
        self.capturing = True
        self.stream_id = st["stream_id"]
        self.rate = st.get("rate", self.rate)
        self.frame_rate = st.get("frame_rate", self.frame_rate)
        self._pos = 0
        self._spec_since = self._env_since = 0   # nouveau flux : tout depuis son début
        self._post("started", status=st)

    def _stop_capture(self) -> None:
        was = self.capturing
        self.capturing = False
        if was:
            try:
                self._request("POST", "/stop", timeout=2)
            except Exception:
                pass
        self._post("stopped")

    def _shutdown(self) -> None:
        self._quit = True
        self.capturing = False
        try:
            if self._proc is not None and self._proc.poll() is None:
                self._request("POST", "/shutdown", timeout=0.5)
            else:
                self._request("POST", "/stop", timeout=0.5)
        except Exception:
            pass

    def _check_stream(self, data: dict) -> bool:
        """Vrai si la capture a été redémarrée entre-temps (autre client, relance…)."""
        if data.get("stream_id") != self.stream_id:
            self.stream_id = data.get("stream_id")
            self._spec_since = self._env_since = 0
            self._pos = 0
            self._post("reset")
            return True
        return False

    def _poll_data(self) -> None:
        s = self.settings
        if s.mode == "spectrum":
            params = {"bins": s.height, "fmin": s.fmin, "fmax": s.fmax, "db_min": s.db_min,
                      "db_max": s.db_max, "limit": 3000, "scale": s.freq_scale}
            if self._spec_since is not None:
                params["since"] = self._spec_since
            d = self._request("GET", "/spectrum", params=params)
            if self._check_stream(d):
                return
            self._spec_since = d["next"]
            self.frame_rate = d["frame_rate"]
            self._pos = max(self._pos, int(d["next"] * self.rate / self.frame_rate))
            if d["count"]:
                self._post("spectrum", gen=self.gen, data=base64.b64decode(d["data"]), count=d["count"],
                           bins=d["bins"], frame_rate=d["frame_rate"], skipped=d["skipped"])
        elif s.mode == "scroll":
            bucket = max(1, round(self.rate * s.span / s.width))
            params = {"bucket": bucket}
            if self._env_since is not None:
                params["since"] = self._env_since
            d = self._request("GET", "/envelope", params=params)
            if self._check_stream(d):
                return
            self._env_since = d["next"]
            self._pos = max(self._pos, d["next"])
            if d["max"]:
                self._post("envelope", gen=self.gen, min=d["min"], max=d["max"])
        else:
            d = self._request("GET", "/wave", params={"ms": s.scope_ms, "points": s.width})
            if not self._check_stream(d):
                self._pos = max(self._pos, d["end"])
                self._post("wave", gen=self.gen, min=d["min"], max=d["max"])

    def _poll_status(self) -> None:
        st = self._request("GET", "/status", timeout=1)
        if not st.get("running"):
            raise WorkerError(st.get("error") or "capture stopped")
        self._post("levels", peak=st.get("peak_dbfs"), rms=st.get("rms_dbfs"),
                   overflows=st.get("overflows", 0))
