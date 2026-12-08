"""Réglages du plugin, stockés dans la configuration EDMC (clés préfixées ``c14sv_``)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields

PREFIX = "c14sv_"


@dataclass
class Settings:
    port: int = 5005
    server_path: str = ""          # vide : C14-webservice livré avec le plugin
    device: str = ""               # nom du périphérique ; vide : loopback de la sortie par défaut
    mode: str = "spectrum"         # spectrum | scroll | scope
    freq_scale: str = "linear"     # linear (motifs fidèles) | log (graves détaillés)
    width: int = 300
    height: int = 90
    span: float = 6.0              # secondes visibles en modes défilants
    fmin: float = 0.0
    fmax: float = 16000.0
    db_min: float = -100.0
    db_max: float = -20.0
    scope_ms: float = 50.0         # fenêtre de l'oscilloscope
    save_dir: str = ""             # vide : défaut du serveur (Documents/C14-SoundViewer)
    save_seconds: float = 10.0

    def clamp(self) -> "Settings":
        """Ramène les valeurs saisies à des bornes raisonnables."""
        self.port = min(max(int(self.port), 1024), 65535)
        self.width = min(max(int(self.width), 100), 8000)   # suit la fenêtre EDMC (pas un réglage utilisateur)
        self.height = min(max(int(self.height), 40), 600)
        self.span = min(max(float(self.span), 0.5), 30.0)
        self.fmin = max(float(self.fmin), 0.0)
        self.fmax = max(float(self.fmax), self.fmin + 100.0)
        self.db_min = float(self.db_min)
        self.db_max = max(float(self.db_max), self.db_min + 10.0)
        self.scope_ms = min(max(float(self.scope_ms), 5.0), 2000.0)
        self.save_seconds = min(max(float(self.save_seconds), 1.0), 30.0)
        if self.mode not in ("spectrum", "scroll", "scope"):
            self.mode = "spectrum"
        if self.freq_scale not in ("linear", "log"):
            self.freq_scale = "linear"
        return self


def load(config) -> Settings:
    """Lit les réglages ; une valeur absente ou illisible garde sa valeur par défaut."""
    s = Settings()
    for f in fields(Settings):
        default = getattr(s, f.name)
        try:
            raw = config.get_str(PREFIX + f.name, default=None)
        except Exception:
            raw = None
        if raw is None or raw == "":
            continue
        try:
            setattr(s, f.name, type(default)(raw))
        except (TypeError, ValueError):
            pass
    return s.clamp()


def save(config, s: Settings) -> None:
    """Enregistre tout en texte : lecture uniforme via get_str, quel que soit le type."""
    for name, value in asdict(s).items():
        config.set(PREFIX + name, str(value))
