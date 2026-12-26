"""R11: Prozeduraler Musik-Soundtrack — reine Python-Synthese (keine Assets, kein pygame-Import).

Doom-artiger dunkler Ambient: 6 Themen (pro Etage eines), jedes mit
- Drone: Grundton + verstimmer Grundton + Quinte, langsame Amplituden-LFO —
  ganzzahlige Schwingungszyklen pro Loop => nahtlose Loop-Schleife (kein Knacks),
- Moll-Arpeggio: gezupfte Notes (Sine + Oberton, exponentieller Abfall),
- Spannungsversion (Kampfnähe): Tempo x1,35, Arpeggio eine Oktave hoeher,
  im Gefecht stattdessen ein Gitarrenriff mit Schlagzeug, jeder zweite Durchgang mit Solo.

Alle Layer sind vorskaliert, damit die Summe nicht clippt (int16-Bereich);
Samples sind int16-Listen — sound.py macht daraus WAVs im Geraete-Format.
Nur reine Funktionen: ohne pygame/mixer testbar, deterministisch (fester Seed).
"""
import math
import operator
import random

TAB_N = 4096  # Laenge der Sine-Tabelle (Zweierpotenz -> Mask statt Modulo)
_TAB = tuple(int(32767 * math.sin(2 * math.pi * i / TAB_N)) for i in range(TAB_N))
_MASK = TAB_N - 1
# Abfallkurve fuer gezupfte Notes (exp(-4t) in 256 Stufen) — spart exp() pro Sample
_ABKLING = tuple(int(32767 * math.exp(-4.0 * i / 255)) for i in range(256))
_FADE_SEK = 0.008  # Ein-/Ausblendung an der Loop-Grenze (Knacks-Schutz)

_add = operator.add


def hz(midi_ton):
    """MIDI-Note -> Frequenz in Hz (A4 = 69 = 440 Hz)."""
    return 440.0 * 2.0 ** ((midi_ton - 69) / 12.0)


# Themen: pro Etage eines. root = MIDI-Note (Drone-Register), bpm = Tempo,
# fig = Arpeggio (Halbton-Abstaende ab root; Moll — Etage 6 phrygisch gefaerbt
# fuer Boss-Spannung), dett = Drift der verstimmen Grundwelle.
THEMEN = (
    {"name": "D-Moll", "root": 38, "bpm": 58, "fig": (0, 3, 7, 12, 7, 3), "dett": 0.004},
    {"name": "E-Moll", "root": 40, "bpm": 62, "fig": (0, 3, 7, 10, 12, 10, 7, 3), "dett": 0.005},
    {"name": "C-Moll", "root": 36, "bpm": 54, "fig": (0, 3, 7, 12, 15, 12, 7, 3), "dett": 0.004},
    {"name": "F-Moll", "root": 41, "bpm": 66, "fig": (0, 3, 7, 10, 7, 3), "dett": 0.006},
    {"name": "G-Moll", "root": 43, "bpm": 70, "fig": (0, 3, 7, 12, 7, 10, 7, 3), "dett": 0.005},
    {"name": "A-Moll", "root": 45, "bpm": 74, "fig": (0, 1, 3, 7, 8, 7, 3, 1), "dett": 0.007},
    {"name": "Cis-Phrygisch", "root": 37, "bpm": 68, "fig": (0, 1, 7, 8, 12, 8, 7, 1), "dett": 0.006},
    {"name": "Fis-Moll", "root": 42, "bpm": 56, "fig": (0, 7, 3, 12, 10, 3), "dett": 0.005},
    {"name": "H-Lokrisch", "root": 35, "bpm": 72, "fig": (0, 3, 6, 10, 6, 1), "dett": 0.008},
    {"name": "Es-Moll", "root": 39, "bpm": 64, "fig": (0, 3, 8, 7, 12, 8, 3, 2), "dett": 0.005},
)


def loop_groesse(theme, rate, tense=False):
    """(loop_samples, note_samples): Loop- und Achtel-Notenlaenge in ganzen Samples.

    Loop = 2 Arpeggio-Durchgaenge -> exakte Muster-Wiederholung (nahtlos).
    """
    bpm = theme["bpm"] * (1.35 if tense else 1.0)
    note_n = max(1, round(rate * 30.0 / bpm))  # Achtelnote = 30/bpm Sekunden
    return note_n * len(theme["fig"]) * 2, note_n


def drone_synthese(theme, n, rate):
    """Tiefer Drone (Grundton + verstimmer Grundton + Quinte), 2 LFO-Zyklen pro
    Loop. int16-Liste, Spitze ~+-9000. Phasen sind auf den Loop abgestimmt."""
    f0 = hz(theme["root"])
    dett = theme["dett"]
    zyklen = [max(1, round(f * n / rate)) for f in (f0, f0 * 2.0 ** dett, f0 * 1.5)]
    inc = [z * TAB_N / n for z in zyklen]
    ilfo = 2.0 * TAB_N / n
    tab, m = _TAB, _MASK
    out = [0] * n
    p0 = p1 = p2 = lp = 0.0
    for i in range(n):
        v = tab[int(p0) & m] + tab[int(p1) & m] + tab[int(p2) & m]
        out[i] = int(v * (0.72 + 0.28 * tab[int(lp) & m] / 32767.0) * 0.09)
        p0 += inc[0]
        p1 += inc[1]
        p2 += inc[2]
        lp += ilfo
    return out


def note_zupfen(freq, n, rate, hell=0.25, amp=0.18):
    """Gezupfte Note: Sine + Oberton (hell), exponentieller Abfall. int16, Spitze ~+-7400."""
    inc = freq * TAB_N / rate  # Tabellenschritte, nicht Bogenmass
    inc2 = 2 * inc
    tab, m, ab = _TAB, _MASK, _ABKLING
    out = [0] * n
    p = p2 = 0.0
    stufe = 256.0 / n
    for i in range(n):
        v = tab[int(p) & m] + hell * tab[int(p2) & m]
        out[i] = int(v * ab[min(int(i * stufe), 255)] / 32767.0 * amp)
        p += inc
        p2 += inc2
    return out


def arp_synthese(theme, loop_n, note_n, rate, lage=0, rueckwaerts=False):
    """Arpeggio-Loop: 2 Durchgaenge der Figur (exakt loop_n Samples), um lage Halbtoene versetzt.
    Notes werden pro Figur gecacht (Wiederholungen)."""
    fig = theme["fig"][::-1] if rueckwaerts else theme["fig"]
    root = theme["root"] + 12 + lage  # ueber dem Drone
    cache = {}
    figur = []
    for stufe in fig:
        f = hz(root + stufe)
        key = (round(f, 1), note_n)
        note = cache.get(key)
        if note is None:
            note = note_zupfen(f, note_n, rate)
            cache[key] = note
        figur += note
    assert len(figur) * 2 == loop_n  # loop_groesse garantiert das
    return figur * 2


def _kick(n, rate):
    """Ein Beat-Puls: Pitch-Drop-Wummern (120->45 Hz) + kurzer Rausch-Schweif.
    int16, Spitze ~+-6500. Deterministisch (fester Seed)."""
    rnd = random.Random(11)
    out = [0] * n
    tab, m = _TAB, _MASK
    p = 0.0
    for i in range(n):
        t = i / n
        f = 120.0 * (0.375 ** t)  # 45/120 = 0.375 — exponentieller Drop
        p += f * TAB_N / rate
        e = math.exp(-9.0 * t)
        out[i] = int((tab[int(p) & m] + 8000 * rnd.uniform(-1.0, 1.0)) * e * 0.16)
    return out


# Kampfriffs (Thema modulo 3): je Takt acht Achtel als Stufe der Themenfigur (0 = gedaempfter Grundton, None = Pause) und Lage.
_RIFFS = ((
    ((0, 0, 2, 0, 0, 1, 0, 0), 0), ((0, 0, 3, 0, 0, 2, 1, 0), 0),
    ((0, 0, 2, 0, 0, 1, 0, 0), 0), ((3, None, 2, None, 1, 1, 0, None), 0),
    ((0, 0, 2, 0, 0, 1, 0, 0), 3), ((0, 0, 3, 0, 0, 2, 1, 0), 3),
    ((0, 0, 2, 0, 0, 1, 0, 0), -2), ((3, 3, 2, 2, 1, 1, 0, None), -2),
), (  # Galopp mit Luecken
    ((0, None, 0, 0, 3, None, 2, None), 0), ((0, None, 0, 0, 1, None, 2, 1), 0),
    ((0, None, 0, 0, 3, None, 2, None), 0), ((3, 3, None, 2, 2, None, 1, 1), 0),
    ((0, None, 0, 0, 3, None, 2, None), 5), ((0, None, 0, 0, 1, None, 2, 1), 5),
    ((0, None, 0, 0, 3, None, 2, None), 3), ((2, 2, None, 1, 1, None, 0, 0), 3),
), (  # schwerer Schritt, chromatisch abwaerts
    ((0, 0, 0, 1, None, 0, 2, None), 0), ((0, 0, 0, 1, None, 0, 3, None), 0),
    ((0, 0, 0, 1, None, 0, 2, None), -1), ((0, 0, 0, 1, None, 0, 3, None), -1),
    ((0, 0, 0, 1, None, 0, 2, None), -2), ((0, 0, 0, 1, None, 0, 3, None), -2),
    ((2, None, 2, 1, None, 1, 0, None), 1), ((3, 2, 1, 0, 3, 2, 1, 0), 0),
))


def _gitarre(ton, n, rate, gedaempft):
    """Verzerrter Quintgriff: zwei Saegezaehne, hart begrenzt, dahinter ein Tiefpass. Spitze ~+-15000."""
    a, b = hz(ton) / rate, hz(ton + 7) / rate
    pa = pb = y = 0.0
    k = math.exp(-(5.0 if gedaempft else 1.0) / n)
    huelle, out = 1.0, [0] * n
    for i in range(n):
        pa = (pa + a) % 1.0
        pb = (pb + b) % 1.0
        v = 3.0 * (pa + pb - 1.0)
        y += 0.28 * ((1.0 if v > 1.0 else -1.0 if v < -1.0 else v) - y)
        out[i] = int(15000 * y * huelle)
        huelle *= k
    for i in range(min(60, n)):  # weicher Notenwechsel ohne Knacken
        out[-1 - i] = out[-1 - i] * i // 60
        out[i] = out[i] * i // 60
    return out


def _schlagzeug(n, rate):
    """Ein Takt aus acht Achteln: grosse Trommel auf 1, 4 und 5, kleine auf 3 und 7, Becken auf jeder."""
    rnd = random.Random(23)
    gross = [v * 2 for v in _kick(n, rate)]
    becken = [int(2600 * rnd.uniform(-1.0, 1.0) * math.exp(-14.0 * i / n)) for i in range(n)]
    ton = 190.0 * TAB_N / rate
    klein = [int((9000 * rnd.uniform(-1.0, 1.0) + 0.16 * _TAB[int(i * ton) & _MASK]) * math.exp(-7.0 * i / n)) for i in range(n)]
    takt = []
    for achtel in range(8):
        trommel = klein if achtel in (2, 6) else gross if achtel in (0, 3, 4) else None
        takt += list(map(_add, becken, trommel)) if trommel else becken
    return takt


# Solo ueber die acht Takte: je Takt (Stufe der Themenfigur, Achtel); die Stufe folgt dem Riff in dessen Lage
_SOLO = (((4, 3), (3, 1), (2, 4)), ((2, 2), (3, 2), (4, 4)), ((4, 3), (3, 1), (1, 4)), ((3, 1), (2, 1), (1, 1), (2, 1), (0, 4)),
         ((2, 3), (3, 1), (4, 4)), ((4, 2), (3, 2), (2, 2), (1, 2)), ((1, 1), (2, 1), (3, 1), (4, 1), (3, 4)), ((4, 2), (2, 2), (0, 4)))


def _solo(theme, n, rate, riffs):
    """Sologitarre zwei Oktaven ueber dem Riff."""
    out = []
    for takt, (_, lage) in zip(_SOLO, riffs):
        for stufe, achtel in takt:
            laenge = n * achtel  # halbe Rate genuegt fuer diese Tonhoehen und spart die halbe Bauzeit
            halb = note_zupfen(hz(theme["root"] + 24 + lage + theme["fig"][stufe]), (laenge + 1) // 2, rate / 2, 0.7, 0.11)
            out += [v for v in halb for _ in (0, 1)][:laenge]
    return out


def kampf_synthese(theme, note_n, rate, riffs=_RIFFS[0]):
    """Acht Takte Riff mit Schlagzeug, dann dieselben mit Solo; doppelt so schnell gezaehlt wie die ruhige Fassung."""
    n = note_n // 2
    toene, riff = {}, []
    for takt, lage in riffs:
        for stufe in takt:
            key = (stufe, lage)
            if key not in toene:
                toene[key] = [0] * n if stufe is None else \
                    _gitarre(theme["root"] + lage + theme["fig"][stufe], n, rate, stufe == 0)
            riff += toene[key]
    band = list(map(_add, riff, _schlagzeug(n, rate) * len(riffs)))
    return band + list(map(_add, band, _solo(theme, n, rate, riffs)))


def _ein_und_ausblenden(out, rate):
    """8 ms linearer Fade an beiden Loop-Grenzen (Knacks-Schutz; der Loop ist
    ausserdem phasen-abgestimmt, der Fade ist nur Sicherheitsnetz)."""
    n = max(1, min(len(out) // 2, int(rate * _FADE_SEK)))
    for i in range(n):
        f = (i + 1) / (n + 1)
        out[i] = int(out[i] * f)
        out[-1 - i] = int(out[-1 - i] * f)
    return out


def baue_variante(theme_idx, tense, rate):
    """Kompletten Musik-Loop als int16-Liste bauen (deterministisch).

    theme_idx waehlt das Etagen-Thema (modulo THEMEN); tense = Kampfversion
    (Gitarrenriff und Schlagzeug). Spitze der Summe < 32767 => kein Clippen.
    """
    theme = THEMEN[theme_idx % len(THEMEN)]
    loop_n, note_n = loop_groesse(theme, rate, tense)
    if tense:
        return _ein_und_ausblenden(kampf_synthese(theme, note_n, rate, _RIFFS[theme_idx % len(_RIFFS)]), rate)
    # Vier Abschnitte ueber demselben Drone, ab dem dritten mit fernem Schlagzeug: 20 bis 36 s bis zur Wiederholung
    arp = [v for lage, rueck in ((0, False), (0, True), (5, False), (3, True)) for v in arp_synthese(theme, loop_n, note_n, rate, lage, rueck)]
    trommeln = [v * 2 // 5 for v in _schlagzeug(note_n, rate)] * (loop_n * 2 // (note_n * 8))
    out = list(map(_add, drone_synthese(theme, loop_n, rate) * 4, arp))
    out[loop_n * 2:] = map(_add, out[loop_n * 2:], trommeln)
    return _ein_und_ausblenden(out, rate)


# Eigene Stuecke ausserhalb der Etagen (Doom 2: Titel und Abrechnung): Thema wie oben, dazu ein Riff
SZENEN = {
    "titel": ({"root": 40, "bpm": 70, "fig": (0, 3, 5, 7, 10)}, (
        ((0, 0, 4, 0, 0, 3, 0, 1), 0), ((0, 0, 4, 0, 3, 2, 1, None), 0),
        ((0, 0, 4, 0, 0, 3, 0, 1), 0), ((2, 2, None, 3, 3, None, 4, 4), 0),
        ((0, 0, 4, 0, 0, 3, 0, 1), -4), ((0, 0, 4, 0, 3, 2, 1, None), -4),
        ((0, 0, 4, 0, 0, 3, 0, 1), -2), ((4, None, 3, None, 2, 1, 0, None), -2))),
    "abschluss": ({"root": 36, "bpm": 46, "fig": (0, 1, 3, 6, 7)}, (
        ((0, None, None, 0, 2, None, 1, None), 0), ((0, None, None, 0, 4, 3, 2, None), 0),
        ((0, None, None, 0, 2, None, 1, None), 0), ((4, None, 3, None, 2, None, 1, 1), 0),
        ((0, None, None, 0, 2, None, 1, None), 5), ((0, None, None, 0, 4, 3, 2, None), 5),
        ((0, None, None, 0, 2, None, 1, None), 3), ((3, 3, 2, 2, 1, None, 0, None), 0))),
}


def baue_szene(name, rate):
    """Loop eines Stuecks aus SZENEN als int16-Liste."""
    theme, riffs = SZENEN[name]
    return _ein_und_ausblenden(kampf_synthese(theme, loop_groesse(theme, rate, True)[1], rate, riffs), rate)
