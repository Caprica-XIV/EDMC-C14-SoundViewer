"""Recherche et lancement du serveur C14-webservice (Windows ou Linux)."""
from __future__ import annotations

import logging
import os
import shutil
import stat
import subprocess
import sys
import tempfile

logger = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"
EXE_NAME = "C14-webservice.exe" if IS_WINDOWS else "C14-webservice"


def running_under_wine() -> bool:
    """Vrai si EDMC (Windows) tourne sous Wine/Proton : le loopback WASAPI y est peu fiable."""
    if not IS_WINDOWS:
        return False
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Wine"))
        return True
    except OSError:
        return False


def find_server(plugin_dir: str, override: str = "") -> str | None:
    """Chemin du serveur : réglage utilisateur, sinon binaire livré dans le dossier du plugin."""
    candidates = [override] if override else []
    candidates += [os.path.join(plugin_dir, "bin", EXE_NAME), os.path.join(plugin_dir, EXE_NAME)]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def default_log_file() -> str:
    return os.path.join(tempfile.gettempdir(), "C14-webservice.log")


def build_command(path: str, port: int, log_file: str) -> list[str]:
    args = ["--port", str(port), "--idle-timeout", "30", "--log-file", log_file]
    if path.endswith(".py"):
        # Développement : lancer webservice.py depuis les sources avec un Python du système.
        py = shutil.which("python3") or shutil.which("python") or shutil.which("py")
        if not py:
            raise FileNotFoundError("aucun interpréteur Python trouvé pour lancer webservice.py")
        return [py, path] + args
    return [path] + args


def ensure_executable(path: str) -> None:
    """Une archive zip extraite sous Linux perd souvent le bit d'exécution."""
    if IS_WINDOWS or path.endswith(".py"):
        return
    mode = os.stat(path).st_mode
    if not mode & stat.S_IXUSR:
        os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def launch(path: str, port: int, log_file: str | None = None) -> subprocess.Popen:
    """Lance le serveur en arrière-plan, sans fenêtre console, détaché d'EDMC."""
    ensure_executable(path)
    cmd = build_command(path, port, log_file or default_log_file())
    kwargs = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  cwd=os.path.dirname(os.path.abspath(path)))
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    logger.info("Lancement du serveur : %s", " ".join(cmd))
    return subprocess.Popen(cmd, **kwargs)
