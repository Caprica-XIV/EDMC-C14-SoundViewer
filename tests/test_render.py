import pytest

from EDMC_C14_SoundViewer import render


def test_palette_has_256_valid_colors():
    p = render.SPECTRUM_PALETTE
    assert len(p) == 256 and p[0] == "#000000" and p[-1] == "#ffe696"
    assert all(len(c) == 7 and c.startswith("#") for c in p)   # zéros de tête présents (#05… et non #5…)


def test_spectrum_column_high_freq_on_top():
    col = render.spectrum_column([0, 128, 255])
    assert col == [render.SPECTRUM_PALETTE[255], render.SPECTRUM_PALETTE[128], render.SPECTRUM_PALETTE[0]]


def test_resampler_pools_when_narrow():
    rs = render.ColumnResampler(1 / 3)
    assert rs.push([bytes([1, 9]), bytes([5, 2])]) == []
    assert rs.push([bytes([3, 4]), bytes([7, 7])]) == [[5, 9]]
    assert rs.push([bytes([0, 0]), bytes([1, 1])]) == [[7, 7]]


def test_resampler_repeats_when_wide():
    rs = render.ColumnResampler(2.5)
    out = rs.push([bytes([1]), bytes([2])])
    assert out == [[1], [1], [2], [2], [2]]      # 2,5 colonnes par trame : 2 puis 3 (reste reporté)


@pytest.mark.parametrize("width", [150, 318, 300, 688, 1500])
def test_span_fills_exactly_the_width(width):
    """Quelle que soit la largeur, 6 s de trames remplissent exactement la vue (pas de déformation)."""
    frame_rate, span = 93.75, 6.0
    cpf = render.columns_per_frame(frame_rate, span, width)
    rs = render.ColumnResampler(cpf)
    frames = [bytes([i % 256]) for i in range(int(frame_rate * span))]   # 562 trames (6 s = 562,5)
    cols = rs.push(frames)
    assert abs(len(cols) - len(frames) * cpf) < 1          # aucune dérive d'arrondi
    assert abs(len(cols) - width) <= 2                     # donc ≈ la largeur exacte


def test_split_frames():
    assert render.split_frames(bytes(range(6)), 2, 3) == [bytes([0, 1, 2]), bytes([3, 4, 5])]


def test_envelope_column_spans_min_to_max():
    col = render.envelope_column(-0.5, 0.5, 11, gain=1.0)
    assert len(col) == 11
    fg = [i for i, c in enumerate(col) if c == render.WAVE_FG]
    assert fg == list(range(2, 9))   # y de 2.5 à 7.5, arrondi au pair : symétrique autour de 5
    silent = render.envelope_column(0.0, 0.0, 11, gain=1.0)
    assert silent.count(render.WAVE_FG) == 1 and silent[5] == render.WAVE_FG


def test_envelope_column_clips():
    col = render.envelope_column(-5, 5, 9, gain=1.0)
    assert col.count(render.WAVE_FG) == 9


def test_put_data_rows():
    data = render.put_data([["#a", "#b"], ["#c", "#d"]])
    assert data == "{#a #c} {#b #d}"


def test_autogain_attack_and_decay():
    g = render.AutoGain(target=1.0, decay=0.5, floor=0.01)
    assert g.update(0.5) == 2.0
    assert g.update(0.1) == 4.0      # crête décroît de moitié
    assert g.update(1.0) == 1.0      # attaque immédiate


def test_wave_polygon_shape():
    pts = render.wave_polygon([-1, -1, -1], [1, 1, 1], 101, 11, 1.0)
    assert len(pts) == 12
    assert pts[0:2] == [0.0, 0.0] and pts[4] == 100.0


def test_freq_axis():
    assert render.freq_axis("linear", 0, 16000) == (0, 8000, 16000)
    lo, mid, hi = render.freq_axis("log", 0, 16000)
    assert lo == render.LOG_FMIN and hi == 16000
    assert mid == pytest.approx((50 * 16000) ** 0.5)   # ~894 Hz : le milieu de l'image en log


def test_format_freq():
    assert render.format_freq(16000) == "16.0 kHz" and render.format_freq(440) == "440 Hz"
