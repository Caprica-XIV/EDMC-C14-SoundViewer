"""Point d'entrée EDMC du plugin C14 SoundViewer.

Affiche dans EDMC le son du PC en temps réel (spectrogramme, onde défilante,
oscilloscope), calculé par le serveur C14-webservice lancé à la demande.
"""
import logging
import os
import sys
import tkinter as tk

from config import appname, config
from theme import theme
import myNotebook as nb

VERSION = "2.0.0"
__version__ = VERSION

plugin_name = os.path.basename(os.path.dirname(__file__))
logger = logging.getLogger(f"{appname}.{plugin_name}")

# EDMC importe les plugins « paquet » (dossier avec __init__.py) en tant que paquet :
# les imports relatifs marchent. Par sécurité, on retombe sur un import absolu par nom de dossier.
try:
    from . import settings as settings_mod
    from .ui import Panel, PrefsForm
except ImportError:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    settings_mod = __import__(f"{plugin_name}.settings", fromlist=["settings"])
    _ui = __import__(f"{plugin_name}.ui", fromlist=["ui"])
    Panel, PrefsForm = _ui.Panel, _ui.PrefsForm
    logger.info("Imports via sys.path (chargement hors paquet)")


class _This:
    plugin_dir = ""
    legacy = False
    settings = None
    panel = None
    prefs = None


this = _This()


LEGACY_FOLDER = "EDMC-C14-SoundViewer"   # dossier de la version 1.x (nom non importable)


def plugin_start3(plugin_dir: str) -> str:
    this.plugin_dir = plugin_dir
    this.settings = settings_mod.load(config)
    logger.info("C14 SoundViewer %s chargé depuis %s", VERSION, plugin_dir)
    this.legacy = os.path.isdir(os.path.join(os.path.dirname(plugin_dir), LEGACY_FOLDER))
    if this.legacy:
        logger.warning("Ancienne version présente (%s) : elle entre en conflit, la supprimer", LEGACY_FOLDER)
    return "C14 SoundViewer"


def plugin_app(parent: tk.Frame) -> tk.Frame:
    this.panel = Panel(parent, this.plugin_dir, this.settings,
                       save_settings=lambda s: settings_mod.save(config, s),
                       shutting_down=lambda: bool(config.shutting_down),
                       theme_update=theme.update)
    if this.legacy:
        this.panel.set_status(f"⚠ Delete the old {LEGACY_FOLDER} plugin folder")
    return this.panel.frame


def plugin_prefs(parent, cmdr: str, is_beta: bool):
    this.prefs = PrefsForm(parent, nb, this.settings, VERSION)
    return this.prefs.frame


def prefs_changed(cmdr: str, is_beta: bool) -> None:
    if this.prefs is None:
        return
    this.settings = this.prefs.read(this.settings)
    settings_mod.save(config, this.settings)
    if this.panel is not None:
        this.panel.apply_settings(this.settings)


def plugin_stop() -> None:
    if this.panel is not None:
        this.panel.stop()
