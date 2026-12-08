"""Intégration du worker avec le VRAI serveur C14 (dépôt voisin) et une fausse carte son."""
import queue
import threading
import time

import numpy as np
import pytest

c14 = pytest.importorskip("c14service", reason="dépôt C14-webservice absent")
from c14service.capture import CaptureError, Device          # noqa: E402
from c14service.engine import AudioEngine                    # noqa: E402
from c14service.server import C14App, C14HTTPServer          # noqa: E402

from EDMC_C14_SoundViewer.settings import Settings           # noqa: E402
from EDMC_C14_SoundViewer.worker import Worker               # noqa: E402

RATE = 48000


class FakeCapture:
    def __init__(self):
        self.devices = [Device("1", "Speakers [Loopback]", "fake", "loopback", 2, RATE, True),
                        Device("2", "Mic", "fake", "input", 1, RATE)]
        self.engine = self.device = None
        self.stream_id = 0
        self.running = False

    def list_devices(self, all_apis=False):
        return self.devices

    def find_device(self, id=None, name=None):
        for d in self.devices:
            if (name and d.name == name) or (not name and id is None and d.default):
                return d
        raise CaptureError("périphérique introuvable")

    def start(self, device):
        self.device, self.stream_id, self.running = device, self.stream_id + 1, True
        self.engine = AudioEngine(RATE, device.channels, 5)

    def stop(self):
        self.running = False

    def push(self, seconds, freq=1000.0):
        t = np.arange(int(RATE * seconds)) / RATE
        s = (0.5 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
        self.engine.feed(np.repeat(s[:, None], self.engine.channels, axis=1))

    def status(self):
        st = {"running": self.running, "stream_id": self.stream_id, "device": self.device and self.device.to_dict()}
        if self.engine:
            st.update(rate=RATE, frame_rate=self.engine.spectro.frame_rate, peak_dbfs=-6.0, rms_dbfs=-9.0)
        return st


@pytest.fixture
def server(tmp_path):
    cap = FakeCapture()
    httpd = C14HTTPServer(("127.0.0.1", 0), C14App(cap, tmp_path))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield cap, httpd.server_address[1]
    httpd.shutdown()
    httpd.server_close()


def make_worker(port, **kw):
    s = Settings(port=port, **kw)
    w = Worker("plugin_dir", s, find_server=lambda d, o: None, launch=None)
    w.start()
    return w


def wait_for(w, kind, timeout=3.0):
    """Lit la file de sortie jusqu'au message ``kind`` ; renvoie (données, messages vus)."""
    seen = []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            k, d = w.out.get(timeout=0.1)
        except queue.Empty:
            continue
        seen.append(k)
        if k == kind:
            return d, seen
    raise AssertionError(f"{kind} non reçu, vu : {seen}")


def test_connect_lists_devices(server):
    cap, port = server
    w = make_worker(port)
    w.send("connect")
    d, _ = wait_for(w, "devices")
    assert [x["name"] for x in d["devices"]] == ["Speakers [Loopback]", "Mic"]
    w.send("quit"); w.join(2)


def test_spectrum_stream_and_save(server, tmp_path):
    cap, port = server
    w = make_worker(port, height=64, save_dir=str(tmp_path / "caps"), save_seconds=1)
    w.send("start")
    d, _ = wait_for(w, "started")
    assert d["status"]["device"]["name"] == "Speakers [Loopback]"
    cap.push(0.5)
    d, _ = wait_for(w, "spectrum")
    assert d["bins"] == 64 and len(d["data"]) == d["count"] * 64
    w.send("save")
    d, _ = wait_for(w, "saved")
    assert len(d["files"]) == 2 and all("caps" in f for f in d["files"])
    w.send("stop")
    wait_for(w, "stopped")
    assert not cap.running
    w.send("quit"); w.join(2)
    assert not w.is_alive()


def test_scroll_and_scope_modes(server):
    cap, port = server
    w = make_worker(port, mode="scroll", width=100, span=1.0)
    w.send("start")
    wait_for(w, "started")
    cap.push(0.3)
    d, _ = wait_for(w, "envelope")
    assert len(d["max"]) >= 1 and max(d["max"]) == pytest.approx(0.5, abs=0.01)
    w.send("config", settings=Settings(port=port, mode="scope", width=120))
    d, _ = wait_for(w, "wave")
    assert len(d["max"]) == 120
    w.send("quit"); w.join(2)


def test_backfill_resends_recent_history_with_new_generation(server):
    """Redimensionnement : le worker redemande les dernières secondes, marquées de la nouvelle génération."""
    cap, port = server
    w = make_worker(port, height=64, span=2.0)
    w.send("start")
    wait_for(w, "started")
    cap.push(3.0)
    total = 0
    deadline = time.monotonic() + 3
    while total < 250 and time.monotonic() < deadline:   # tout le flux est lu (3 s ≈ 277 trames)
        d, _ = wait_for(w, "spectrum")
        total += d["count"]
    w.send("config", settings=Settings(port=port, height=32, span=2.0), gen=7, backfill=True)
    d, _ = wait_for(w, "spectrum")
    while d.get("gen") != 7:
        d, _ = wait_for(w, "spectrum")
    assert d["bins"] == 32
    assert d["count"] == pytest.approx(2.0 * d["frame_rate"], abs=3)   # les 2 dernières secondes
    w.send("quit"); w.join(2)


def test_log_scale_is_requested(server):
    cap, port = server
    w = make_worker(port, height=48, freq_scale="log")
    w.send("start")
    wait_for(w, "started")
    cap.push(0.4)
    d, _ = wait_for(w, "spectrum")
    assert d["bins"] == 48 and d["count"] > 0
    w.send("quit"); w.join(2)


def test_unknown_saved_device_falls_back_to_default(server):
    cap, port = server
    w = make_worker(port, device="Casque débranché")
    w.send("start")
    d, seen = wait_for(w, "started")
    assert "info" in seen and cap.device.name == "Speakers [Loopback]"
    w.send("quit"); w.join(2)


def test_server_missing_reports_error():
    w = make_worker(1)   # rien n'écoute sur ce port, et aucun exe à lancer
    w.send("start")
    d, _ = wait_for(w, "error")
    assert "not found" in d["text"]
    w.send("quit"); w.join(2)


def test_capture_stopped_elsewhere_is_reported(server):
    cap, port = server
    w = make_worker(port)
    w.send("start")
    wait_for(w, "started")
    cap.push(0.2)
    cap.running = False          # p. ex. périphérique débranché côté serveur
    d, seen = wait_for(w, "error", timeout=4)
    assert "stopped" in d["text"] or "capture" in d["text"]
    wait_for(w, "stopped")
    w.send("quit"); w.join(2)
