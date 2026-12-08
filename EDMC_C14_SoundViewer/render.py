"""Calculs d'affichage purs (sans Tk) : palettes, colonnes d'image, gain automatique.

Une « colonne » est une liste de couleurs '#rrggbb' de haut en bas, destinée à
``tk.PhotoImage.put``.
"""
from __future__ import annotations

BG = "#000000"
WAVE_FG = "#ff9a1f"     # orange Elite
WAVE_MID = "#3a2a10"    # ligne du zéro


def make_palette(stops: list[tuple[int, int, int]]) -> list[str]:
    """Palette de 256 couleurs interpolées linéairement entre les ``stops``."""
    out = []
    n = len(stops) - 1
    for v in range(256):
        pos = v / 255 * n
        i = min(int(pos), n - 1)
        t = pos - i
        a, b = stops[i], stops[i + 1]
        out.append("#%02x%02x%02x" % tuple(round(a[c] + (b[c] - a[c]) * t) for c in range(3)))
    return out


# Même palette que les PNG du serveur : noir -> violet -> orange -> jaune pâle.
SPECTRUM_PALETTE = make_palette([(0, 0, 0), (40, 10, 90), (150, 30, 110), (235, 100, 40), (255, 230, 150)])


def pool_max(rows: list[bytes]) -> list[int]:
    """Maximum bande par bande de plusieurs trames (garde les pics brefs visibles)."""
    if len(rows) == 1:
        return list(rows[0])
    return [max(v) for v in zip(*rows)]


class ColumnResampler:
    """Convertit des trames en colonnes d'écran avec un rapport quelconque (non entier).

    ``cols_per_frame`` < 1 : plusieurs trames par colonne (maximum bande par bande) ;
    > 1 : une trame répétée sur plusieurs colonnes. Le reste fractionnaire est reporté,
    ainsi ``width`` colonnes couvrent exactement la durée voulue, quelle que soit la largeur.
    """

    def __init__(self, cols_per_frame: float = 1.0) -> None:
        self.cols_per_frame = max(1e-6, float(cols_per_frame))
        self._acc = 0.0
        self._group: list[bytes] = []

    def reset(self, cols_per_frame: float | None = None) -> None:
        if cols_per_frame is not None:
            self.cols_per_frame = max(1e-6, float(cols_per_frame))
        self._acc = 0.0
        self._group = []

    def push(self, rows: list[bytes]) -> list[list[int]]:
        out = []
        for row in rows:
            self._group.append(row)
            self._acc += self.cols_per_frame
            n = int(self._acc)
            if n >= 1:
                col = pool_max(self._group)
                out.extend([col] * n)
                self._acc -= n
                self._group = []
        return out


def columns_per_frame(frame_rate: float, span_seconds: float, width: int) -> float:
    """Colonnes d'écran par trame pour que ``width`` colonnes couvrent exactement ``span_seconds``."""
    return max(1, width) / max(1e-6, frame_rate * span_seconds)


def split_frames(data: bytes, count: int, bins: int) -> list[bytes]:
    return [data[i * bins:(i + 1) * bins] for i in range(count)]


def spectrum_column(levels: list[int], palette: list[str] = SPECTRUM_PALETTE) -> list[str]:
    """Niveaux 0-255 (graves en premier) -> colonne (aigus en haut)."""
    return [palette[v] for v in reversed(levels)]


def envelope_column(vmin: float, vmax: float, height: int, gain: float,
                    fg: str = WAVE_FG, bg: str = BG, mid: str = WAVE_MID) -> list[str]:
    """Colonne d'onde : segment vertical entre min et max (amplitudes -1..1 multipliées par ``gain``)."""
    h1 = height - 1
    y_top = round((1 - max(-1.0, min(1.0, vmax * gain))) * h1 / 2)
    y_bot = round((1 - max(-1.0, min(1.0, vmin * gain))) * h1 / 2)
    y_mid = h1 // 2
    col = [bg] * height
    col[y_mid] = mid
    for y in range(min(y_top, y_bot), max(y_top, y_bot) + 1):
        col[y] = fg
    return col


def put_data(columns: list[list[str]]) -> str:
    """Colonnes -> chaîne de données pour ``PhotoImage.put`` (une accolade par ligne de pixels)."""
    return " ".join("{" + " ".join(row) + "}" for row in zip(*columns))


class AutoGain:
    """Gain automatique : amène la crête récente vers ``target`` (décroissance lente, attaque immédiate)."""

    def __init__(self, target: float = 0.9, decay: float = 0.97, floor: float = 1e-3, max_gain: float = 1000.0) -> None:
        self.target, self.decay, self.floor, self.max_gain = target, decay, floor, max_gain
        self.peak = floor

    def reset(self) -> None:
        self.peak = self.floor

    def update(self, peak: float) -> float:
        self.peak = max(abs(peak), self.peak * self.decay, self.floor)
        return min(self.target / self.peak, self.max_gain)


def wave_polygon(mins: list[float], maxs: list[float], width: int, height: int, gain: float) -> list[float]:
    """Contour d'enveloppe (aller par les max, retour par les min) pour ``Canvas.create_polygon``."""
    n = len(maxs)
    if n == 0:
        return []
    h1 = height - 1
    step = (width - 1) / max(1, n - 1)

    def y(v: float) -> float:
        return (1 - max(-1.0, min(1.0, v * gain))) * h1 / 2

    top = [c for i, v in enumerate(maxs) for c in (i * step, y(v))]
    bottom = [c for i in range(n - 1, -1, -1) for c in (i * step, y(mins[i]) + 1)]
    return top + bottom


LOG_FMIN = 50.0   # même borne basse que le serveur (c14service.analysis.LOG_FMIN)


def freq_axis(scale: str, fmin: float, fmax: float) -> tuple[float, float, float]:
    """Fréquences (bas, milieu, haut) de l'image : en log, le milieu est la moyenne géométrique."""
    if scale == "log":
        lo = max(fmin, LOG_FMIN)
        return lo, (lo * fmax) ** 0.5, fmax
    return fmin, (fmin + fmax) / 2, fmax


def format_freq(hz: float) -> str:
    return f"{hz / 1000:.1f} kHz" if hz >= 1000 else f"{hz:.0f} Hz"
