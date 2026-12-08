from EDMC_C14_SoundViewer import render


def test_palette_has_256_valid_colors():
    p = render.SPECTRUM_PALETTE
    assert len(p) == 256 and p[0] == "#000000" and p[-1] == "#ffe696"
    assert all(len(c) == 7 and c.startswith("#") for c in p)   # zéros de tête présents (#05… et non #5…)


def test_spectrum_column_high_freq_on_top():
    col = render.spectrum_column([0, 128, 255])
    assert col == [render.SPECTRUM_PALETTE[255], render.SPECTRUM_PALETTE[128], render.SPECTRUM_PALETTE[0]]


def test_pooler_groups_and_keeps_remainder():
    pool = render.FramePooler(3)
    assert pool.push([bytes([1, 9]), bytes([5, 2])]) == []
    assert pool.push([bytes([3, 4]), bytes([7, 7])]) == [[5, 9]]
    assert pool.push([bytes([0, 0]), bytes([1, 1])]) == [[7, 7]]


def test_frames_per_column():
    assert render.frames_per_column(93.75, 6.0, 300) == 2
    assert render.frames_per_column(93.75, 0.5, 300) == 1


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


def test_format_freq():
    assert render.format_freq(16000) == "16.0 kHz" and render.format_freq(440) == "440 Hz"
