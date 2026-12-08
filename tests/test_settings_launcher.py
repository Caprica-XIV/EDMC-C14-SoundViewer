import os
import sys

import pytest

from EDMC_C14_SoundViewer import launcher, settings


class FakeConfig:
    def __init__(self):
        self.d = {}

    def get_str(self, key, default=None):
        return self.d.get(key, default)

    def set(self, key, value):
        self.d[key] = value


def test_settings_roundtrip():
    cfg = FakeConfig()
    s = settings.Settings(device="Haut-parleurs [Loopback]", width=400, span=3.5, mode="scope")
    settings.save(cfg, s)
    assert cfg.d["c14sv_width"] == "400"
    assert settings.load(cfg) == s


def test_settings_defaults_and_bad_values():
    cfg = FakeConfig()
    cfg.d.update({"c14sv_width": "abc", "c14sv_height": "5", "c14sv_mode": "nope", "c14sv_fmax": "10"})
    s = settings.load(cfg)
    assert s.width == 300          # illisible : défaut
    assert s.height == 40          # trop petit : borné
    assert s.mode == "spectrum"
    assert s.fmax == s.fmin + 100  # incohérent : corrigé


def test_find_server(tmp_path):
    assert launcher.find_server(str(tmp_path)) is None
    (tmp_path / "bin").mkdir()
    exe = tmp_path / "bin" / launcher.EXE_NAME
    exe.write_bytes(b"")
    assert launcher.find_server(str(tmp_path)) == str(exe)
    other = tmp_path / "webservice.py"
    other.write_text("")
    assert launcher.find_server(str(tmp_path), str(other)) == str(other)
    assert launcher.find_server(str(tmp_path), str(tmp_path / "absent")) == str(exe)


def test_build_command():
    cmd = launcher.build_command("/x/C14-webservice", 5005, "/tmp/log")
    assert cmd == ["/x/C14-webservice", "--port", "5005", "--idle-timeout", "30", "--log-file", "/tmp/log"]
    py = launcher.build_command("/x/webservice.py", 5006, "/tmp/log")
    assert py[1] == "/x/webservice.py" and "5006" in py


@pytest.mark.skipif(sys.platform == "win32", reason="bit d'exécution POSIX")
def test_ensure_executable(tmp_path):
    exe = tmp_path / "C14-webservice"
    exe.write_bytes(b"")
    os.chmod(exe, 0o644)
    launcher.ensure_executable(str(exe))
    assert os.access(exe, os.X_OK)
