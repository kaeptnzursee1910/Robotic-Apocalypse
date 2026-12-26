"""Fake-Licht pro Etage (Step 14 "Doom-2-Weltdetails"): Lichtgitter mit Lampen-Abfall.

Konzept (kein echtes Lichtwalking, purem Python + pygame):
- Deckenlampen sitzen in festen Zellen (x%4==1, y%4==1, frei — gleiche Regel wie das
  Deko-Gitter in engine.py, dort entsteht so auch die Leucht-Decke unter der Lampe).
- Pro Etage wird EINMALIG ein Lichtgitter berechnet: Zellen nahe einer Lampe bekommen
  eine helle Stufe (Lichtpfuetze auf dem Boden, Glow an der Decke, hellere Waende);
  weite Zellen bleiben bei Stufe 0 (= bisheriges Aussehen, keine Helligkeitsaenderung).
- Abfall: kreisfuermonig, quadratisch (1 - (d/R)^2), Radius REICHWEITE Zellen.
- 4-6 Lampen pro Etage flackern (sanft oder als defekte Roehre): ihre Stufen werden bei jeder Aktualisierung neu
  gesetzt (andere Zellen bleiben unangetastet -> billig). Flackern beeinflusst
  Boden-/Deckenstufen, Wandhelligkeit und das Lampen-Sprite (texturen.lampe_varianten).
- Das Gitter ist wie das Deko-Gitter gepaddet (PAD), damit der Renderer keine
  Grenzen-Checks braucht. Nur Optik — keine SOLID-Zelltypen, K1-K9 unberuehrt.

Oeffentliche Helfer: lampen(etage), gitter(etage), aktualisieren(etage, zeit),
stufe(etage, zelle_pos), variante(etage, lampen_index, zeit), LEVELS, STUFUNG.
"""
import math

from src import karte

PAD = 32                  # wie engine._DEKO_PAD (Renderer-Indizes ohne Grenzen-Checks)
LEVELS = 15               # Stufen 0..LEVELS-1 (Step 24: 11 -> 15, glattere Lichtsaesse)
STUFUNG = 0.0625          # Helligkeitsfaktor = 1.0 + stufe * STUFUNG (Step 24: Max 1.875 wie zuvor)
REICHWEITE = 2.4          # Radius der Lichtpfuetze in Zellen
STAERKE = 0.8             # Contribution einer Lampe direkt unter sich

_lampen_cache = {}
_gitter_cache = {}
_HELL = [[11] * (karte.KARTE_BREITE + 2 * PAD) for _ in range(karte.KARTE_HOEHE + 2 * PAD)]
visier = False  # Lichtverstaerker: alles so hell wie nahe einer Lampe; setzt Spiel.zeichne vor jedem Bild


def lampen(etage):
    """Lampen (Weltkoordinaten + Zelle), gleiche Regel wie engine._deko/_lampen."""
    pos = _lampen_cache.get(etage)
    if pos is None:
        g = karte.KARTEN[etage]["gitter"]
        pos = [(x + 0.5, y + 0.5, x, y) for y in range(karte.KARTE_HOEHE)
               for x in range(karte.KARTE_BREITE)
               if g[y][x] == karte.LEER and x % 4 == 1 and y % 4 == 1]
        _lampen_cache[etage] = pos
    return pos


def _abfall(d):
    """Contribution einer Lampe im Zellabstand d (0 = direkt darunter)."""
    if d >= REICHWEITE:
        return 0.0
    t = d / REICHWEITE
    return STAERKE * (1.0 - t * t)


def _disk():
    """Alle Zell-Offsets innerhalb REICHWEITE mit (dx, dy, contribution)."""
    out = []
    r = int(math.ceil(REICHWEITE))
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            c = _abfall(math.hypot(dx, dy))
            if c > 0.0:
                out.append((dx, dy, c))
    return out


def _baue(etage):
    """Lichtgitter (gepaddet, Stufen 0..LEVELS-1) + Flacker-Daten, einmalig pro Etage."""
    lamp = lampen(etage)
    disk = _disk()
    kh, kb = karte.KARTE_HOEHE, karte.KARTE_BREITE
    # summen[y][x] = Summe aller Lampe-Contributions auf der Zelle
    summen = [[0.0] * kb for _ in range(kh)]
    for (_, _, lx, ly) in lamp:
        for (dx, dy, c) in disk:
            x, y = lx + dx, ly + dy
            if 0 <= x < kb and 0 <= y < kh:
                summen[y][x] += c
    lava = {(x, y) for x, y, art in karte.KARTEN[etage]["gefahren"] if art == "gluehend"}
    glut = {}
    for x, y in lava:  # der naechste Lavarand zaehlt, viele Zellen sollen sich nicht aufschaukeln
        for dx, dy, c in disk:
            glut[x + dx, y + dy] = max(c * 0.6, glut.get((x + dx, y + dy), 0.0))
    for (x, y), c in glut.items():
        if 0 <= x < kb and 0 <= y < kh:
            summen[y][x] += c
    # Flacker-Lampen deterministisch waehlen (4 bis 6 pro Etage)
    anz = min(4 + etage % 3, len(lamp))
    idx, i = [], 0
    while len(idx) < anz and i < 4 * len(lamp) + 8:
        k = (etage * 37 + i * 53 + 11) % max(1, len(lamp))
        if k not in idx:
            idx.append(k)
        i += 1
    flacker = []
    for li in idx:
        (_, _, lx, ly) = lamp[li]
        zellen = []
        for (dx, dy, c) in disk:
            x, y = lx + dx, ly + dy
            if 0 <= x < kb and 0 <= y < kh:
                # (py_padd, px_padd, Summe ohne eigene Lampe, eigene Contribution)
                zellen.append((y + PAD, x + PAD, summen[y][x] - c, c))
        flacker.append({"nr": li, "zellen": zellen,
                        "p1": li * 1.7 + etage * 0.9, "p2": li * 2.9 + etage * 1.3, "k": 1.0})
    # Stufen berechnen und padden (wie engine._deko: Ränder werden repliziert)
    stufen = [[min(LEVELS - 1, int(s / STUFUNG + 0.5)) for s in zeile] for zeile in summen]
    gitter = [[zeile[min(max(x - PAD, 0), kb - 1)]
               for x in range(kb + 2 * PAD)]
              for zeile in [stufen[min(max(y - PAD, 0), kh - 1)] for y in range(kh + 2 * PAD)]]
    return {"gitter": gitter, "flacker": flacker}


def gitter(etage):
    """Gepaddetes Lichtgitter (Stufen 0..LEVELS-1), einmalig berechnet."""
    if visier:
        return _HELL
    z = _gitter_cache.get(etage)
    if z is None:
        z = _gitter_cache[etage] = _baue(etage)
    return z["gitter"]


def _zustand(etage, zeit):
    z = _gitter_cache.get(etage)
    if z is None:
        z = _gitter_cache[etage] = _baue(etage)
    return z


def aktualisieren(etage, zeit):
    """Flacker-Stufen ins Gitter schreiben (billig: nur Zellen der Flacker-Lampen)."""
    z = _zustand(etage, zeit)
    g = z["gitter"]
    for f in z["flacker"]:
        k = (0.45 + 0.55 * (0.5 + 0.5 * math.sin(zeit * 7.1 + f["p1"]))
             * (0.65 + 0.35 * math.sin(zeit * 17.3 + f["p2"])))
        if f["nr"] % 2:  # Doom: defekte Roehre, brennt voll und faellt unregelmaessig kurz aus
            k = 0.08 if ((int(zeit * 9.0) + f["nr"] * 131) * 2654435761 >> 9) % 6 == 0 else 1.0
        f["k"] = k
        for (py, px, andere, eigene) in f["zellen"]:
            g[py][px] = min(LEVELS - 1, int((andere + k * eigene) / STUFUNG + 0.5))


def stufe(etage, zelle_pos):
    """Lichtstufe (0..LEVELS-1) einer Zelle — fuer Wandhelligkeit."""
    x, y = zelle_pos
    return gitter(etage)[y + PAD][x + PAD]


def variante(etage, lampen_index, zeit):
    """Sprite-Varianten-Index (0..5, 5 = voll hell) fuer eine Lampe (Billboard-Look).
    Hinweis: aktualisieren(etage, zeit) einmal pro Frame vorher aufrufen."""
    z = _zustand(etage, zeit)
    for f in z["flacker"]:
        if f["nr"] == lampen_index:
            return max(0, min(5, int(f["k"] * 5.99)))
    return 5