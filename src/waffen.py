"""Waffen in der Hand des Spielers: eigene Entwuerfe, von schraeg oben hinten gesehen, Muendung oben in der Mitte.

Gezeichnet wird auf 240x132; das Spiel verdoppelt die Pixel, damit sie so gross sind wie die der Spielwelt.
In Ruhe sieht man die oberen 88 Zeilen, der Rest haengt hinter der Statusleiste und kommt beim Zustossen hoch.
"""
import functools
import math
import random

import pygame

from src.gegner import KNOCHEN, _glied

STAHL, DUNKEL, CHROM = (104, 110, 122), (58, 62, 72), (158, 164, 176)
HOLZ, LEDER, HAUT, AERMEL = (128, 78, 42), (74, 58, 46), (206, 150, 112), (74, 84, 58)


def _koerper(s, oben, unten, farbe, eckig=False):
    """Sich verjuengendes Bauteil: oben/unten = (Mitte, y, halbe Breite). Rund wie ein Rohr oder eckig mit Fasen."""
    (x0, y0, r0), (x1, y1, r1) = oben, unten
    for y in range(int(y0), int(y1) + 1):
        t = (y - y0) / max(1, y1 - y0)
        mitte, r = x0 + (x1 - x0) * t, r0 + (r1 - r0) * t
        for x in range(math.ceil(mitte - r), int(mitte + r) + 1):
            u = (x - mitte) / max(r, 0.5)
            if eckig:
                h = 1.25 if u < -0.84 else 0.5 if u > 0.8 else 0.86 - 0.14 * u
            else:
                h = 0.3 + 0.8 * max(0.0, 0.85 * math.sqrt(max(0.0, 1.0 - u * u)) - 0.5 * u) + 0.35 * (abs(u + 0.45) < 0.12)
            h = int(h * 8 + 0.5 * ((x + y) % 2)) / 8  # wenige Stufen, gerastert: Pixelkunst statt Verlauf
            s.set_at((x, y), tuple(min(255, int(k * h)) for k in farbe))
    pygame.draw.line(s, tuple(min(255, int(k * 1.35)) for k in farbe), (x0 - r0 + 1, y0), (x0 + r0 - 1, y0))


def _loch(s, x, y, rx, ry, rand=CHROM, glut=None):
    """Muendung: heller Rand, schwarze Bohrung, auf Wunsch gluehend."""
    pygame.draw.ellipse(s, rand, (x - rx, y - ry, 2 * rx + 1, 2 * ry + 1))
    pygame.draw.ellipse(s, (10, 10, 14), (x - rx + 2, y - ry + 1, 2 * rx - 3, 2 * ry - 1))
    if glut:
        for k, teil in ((0.45, 0.7), (1.0, 0.45)):
            pygame.draw.ellipse(s, tuple(int(c * k) for c in glut), (x - rx * teil, y - ry * teil, 2 * rx * teil + 1, 2 * ry * teil + 1))


def _leuchte(s, farbe, *r):
    pygame.draw.rect(s, tuple(c // 3 for c in farbe), (r[0] - 1, r[1] - 1, r[2] + 2, r[3] + 2))
    pygame.draw.rect(s, farbe, r)
    pygame.draw.rect(s, tuple(min(255, c + 90) for c in farbe), (r[0], r[1], r[2], max(1, r[3] // 3)))


def _schlitze(s, x, y, n, b, abstand=4):
    for i in range(n):
        pygame.draw.line(s, (18, 18, 24), (x, y + i * abstand), (x + b, y + i * abstand), 2)
        pygame.draw.line(s, (140, 146, 158), (x, y + i * abstand + 2), (x + b, y + i * abstand + 2))


def _hand(s, x, y, seite):
    """Hand umgreift die Waffe bei (x, y) von der Seite (-1 links, 1 rechts); fingerloser Handschuh, Aermel nach aussen unten."""
    _glied(s, (x + seite * 62, y + 66), (x + seite * 24, y + 20), 21, 13, AERMEL)
    _glied(s, (x + seite * 27, y + 23), (x + seite * 22, y + 17), 13, 12, LEDER)
    _glied(s, (x + seite * 18, y + 12), (x + seite * 8, y + 4), 13, 11, LEDER)
    for i in range(4):
        fy = y - 9 + i * 8
        _glied(s, (x + seite * 5, fy + 2), (x - seite * 4, fy), 5, 5, LEDER)
        _glied(s, (x - seite * 5, fy), (x - seite * 12, fy + 1), 4.4, 3.6, HAUT)


def _pistole(s, phase):
    for seite in (-1, 1):  # beidhaendiger Griff
        _glied(s, (120 + seite * 62, 140), (120 + seite * 22, 92), 22, 14, AERMEL)
        _glied(s, (120 + seite * 20, 90), (120 + seite * 10, 74), 15, 13, LEDER)
    _koerper(s, (120, 12, 8), (120, 60, 14), STAHL, eckig=True)
    _koerper(s, (120, 5, 5), (120, 12, 6), DUNKEL)
    _loch(s, 120, 5, 5, 2)
    pygame.draw.rect(s, (18, 18, 24), (117, 22, 9, 12))                    # Auswurffenster
    pygame.draw.rect(s, (214, 170, 70), (119, 24, 5, 8))
    _schlitze(s, 109, 42, 4, 4)
    _schlitze(s, 127, 42, 4, 4)
    _koerper(s, (120, 58, 15), (120, 82, 13), DUNKEL, eckig=True)            # Rueckseite mit Hahn
    _koerper(s, (120, 54, 4), (120, 64, 5), CHROM)
    for x in (110, 125):                                                     # Kimme
        pygame.draw.rect(s, (24, 24, 30), (x, 50, 6, 7))
        _leuchte(s, (255, 90, 60), x + 2, 52, 2, 2)
    _leuchte(s, (255, 130, 50), 114, 72, 12, 4)
    for seite in (-1, 1):
        for i in range(3):
            _glied(s, (120 + seite * 20, 82 + i * 9), (120 - seite * 2, 86 + i * 9), 6, 5, LEDER if seite > 0 else HAUT)
        _glied(s, (120 + seite * 22, 80), (120 + seite * 17, 56), 6, 4.5, HAUT)  # Daumen


def _mg(s, phase):
    laeufe = [(120 + 12 * math.sin(w), 9 - 6 * math.cos(w)) for w in (math.pi * (i / 2.5 + phase / 5) for i in range(5))]
    for x, y in sorted(laeufe, key=lambda p: p[1]):  # Laufbuendel, dreht sich beim Schiessen
        r = 5 if y < 12 else 6
        _koerper(s, (x, y, r - 1), (120 + (x - 120) * 1.35, 56, r + 2), STAHL if y < 14 else CHROM)
        _loch(s, x, y, r - 1, 2)
    for y, r in ((24, 20), (44, 25)):
        _koerper(s, (120, y, r), (120, y + 6, r + 1), DUNKEL)
    _koerper(s, (120, 56, 29), (120, 74, 38), STAHL, eckig=True)
    _koerper(s, (120, 74, 40), (120, 132, 50), DUNKEL, eckig=True)
    for i in range(9):  # Gurt laeuft von rechts ein
        x, y = 156 + i * 6, 62 + i * i * 0.8
        _glied(s, (x, y), (x + 3, y + 13), 3, 2.6, (206, 160, 62))
        pygame.draw.circle(s, (150, 84, 50), (x + 3, y + 14), 2)
    _schlitze(s, 104, 60, 3, 32)
    _leuchte(s, (90, 210, 255), 108, 80, 24, 4)
    _hand(s, 82, 66, -1)


def _schaft(s, y, breite):
    """Vorderschaft mit Rillen und linker Hand, dahinter das Gehaeuse."""
    _koerper(s, (120, y, breite), (120, y + 26, breite + 5), HOLZ)
    for i in range(5):
        pygame.draw.line(s, (62, 36, 20), (120 - breite, y + 4 + i * 5), (120 + breite, y + 4 + i * 5))


def _schrot(s, phase):
    if phase:  # aufgeklappt: Blick in die Kammern, die Hand schiebt Patronen nach
        _koerper(s, (120, 54, 28), (120, 78, 27), DUNKEL, eckig=True)  # Scharnier
        for d in (-1, 1):
            _koerper(s, (120 + d * 14, 26, 11), (120 + d * 15, 60, 15), STAHL)
            _loch(s, 120 + d * 15, 60, 14, 9)
            pygame.draw.ellipse(s, (206, 160, 62), (109 + d * 15, 54, 23, 13))
            pygame.draw.ellipse(s, (246, 212, 120), (112 + d * 15, 55, 12, 5))
            pygame.draw.circle(s, (120, 80, 30), (120 + d * 15, 60), 2)
        _koerper(s, (120, 22, 27), (120, 34, 29), HOLZ)
        _koerper(s, (120, 76, 30), (120, 92, 36), CHROM, eckig=True)
        _koerper(s, (120, 92, 25), (120, 132, 31), HOLZ)
        _hand(s, 86, 64, -1)
        _glied(s, (99, 60), (99, 72), 5, 5, (190, 46, 36))  # die naechste Patrone
        return
    for d in (-1, 1):
        _koerper(s, (120 + d * 9, 5, 8), (120 + d * 14, 70, 14), STAHL)
        _loch(s, 120 + d * 9, 5, 8, 4)
    _koerper(s, (120, 6, 2), (120, 70, 3), DUNKEL, eckig=True)
    _leuchte(s, (255, 90, 60), 119, 4, 2, 3)
    _schaft(s, 36, 25)
    _koerper(s, (120, 66, 31), (120, 82, 36), CHROM, eckig=True)               # Verschluss mit Gravur
    for d in (-1, 1):
        pygame.draw.arc(s, (70, 74, 84), (120 + d * 17 - 11, 69, 22, 11), 0, 6.2, 1)
        _koerper(s, (120 + d * 10, 78, 4), (120 + d * 10, 88, 5), DUNKEL)      # Haehne
    _koerper(s, (120, 86, 24), (120, 132, 30), HOLZ)
    _hand(s, 98, 48, -1)


def _flinte(s, phase):
    _koerper(s, (120, 5, 7), (120, 72, 12), STAHL)
    _loch(s, 120, 5, 7, 4)
    pygame.draw.circle(s, (240, 200, 90), (120, 1), 1)
    _koerper(s, (120, 20, 9), (120, 34, 10), DUNKEL)
    _schaft(s, 34, 17)
    _koerper(s, (120, 64, 18), (120, 88, 23), DUNKEL, eckig=True)
    pygame.draw.rect(s, (18, 18, 24), (124, 68, 13, 12))
    pygame.draw.rect(s, (190, 46, 36), (126, 70, 9, 6))                        # Patrone im Auswurf
    pygame.draw.rect(s, (222, 178, 74), (126, 76, 9, 3))
    _koerper(s, (120, 88, 17), (120, 132, 24), HOLZ)
    _hand(s, 106, 46, -1)


def _rakete(s, phase):
    oliv = (96, 108, 66)
    _koerper(s, (120, 11, 25), (120, 72, 35), oliv)
    _koerper(s, (120, 9, 29), (120, 17, 30), DUNKEL)
    _loch(s, 120, 9, 28, 8)
    if not phase:  # Sprengkopf im Rohr, nach dem Schuss kurz leer
        _glied(s, (122, 12), (122, 7), 12, 6, (200, 48, 36))
        pygame.draw.circle(s, (255, 190, 160), (118, 5), 2)
    for y, r in ((30, 28), (52, 32)):
        _koerper(s, (120, y, r), (120, y + 4, r + 1), DUNKEL)
    for i in range(5):
        pygame.draw.polygon(s, (226, 184, 50), [(97 + i * 10, 40), (102 + i * 10, 40), (98 + i * 10, 48), (93 + i * 10, 48)])
    _koerper(s, (120, 70, 38), (120, 132, 46), DUNKEL, eckig=True)
    _koerper(s, (157, 22, 8), (160, 50, 10), DUNKEL, eckig=True)               # Zieloptik
    _loch(s, 157, 23, 7, 4, glut=(110, 255, 140))
    _leuchte(s, (255, 90, 60), 100, 77, 40, 4)
    _hand(s, 86, 58, -1)


def _ion(s, phase):
    gruen, huelle = (110, 255, 170), (84, 106, 94)
    for d in (-1, 1):  # Kuehlrippen
        _koerper(s, (120 + d * 42, 26, 6), (120 + d * 54, 72, 9), DUNKEL, eckig=True)
        for i in range(4):
            _leuchte(s, gruen, 120 + d * (44 + i * 3) - 3, 32 + i * 10, 6, 3)
    _koerper(s, (120, 13, 34), (120, 70, 50), huelle)
    _koerper(s, (120, 11, 38), (120, 20, 40), CHROM)
    _loch(s, 120, 11, 37, 10, glut=gruen)
    _koerper(s, (120, 36, 16), (120, 66, 21), DUNKEL, eckig=True)               # Kernkammer
    for i, r in enumerate((13, 9, 5)):
        pygame.draw.ellipse(s, ((30, 90, 60), (70, 200, 130), (220, 255, 236))[i], (120 - r, 51 - r * 0.8, 2 * r, 1.6 * r))
    _koerper(s, (120, 70, 56), (120, 132, 66), DUNKEL, eckig=True)
    _schlitze(s, 76, 75, 3, 18)
    _schlitze(s, 146, 75, 3, 18)
    _leuchte(s, gruen, 104, 76, 32, 5)


def _saege(s, phase):
    orange = (226, 112, 30)
    for y in range(8 - 3 * phase, 62, 6):  # Kette, laeuft
        r = 11 + (y - 4) * 0.13
        for d in (-1, 1):
            pygame.draw.polygon(s, CHROM, [(120 + d * r, y), (120 + d * (r + 6), y + 1), (120 + d * r, y + 5)])
    _koerper(s, (120, 5, 9), (120, 62, 18), (176, 180, 194))
    pygame.draw.ellipse(s, (176, 180, 194), (111, 1, 19, 9))
    _koerper(s, (120, 12, 3), (120, 60, 7), DUNKEL)
    r = random.Random(3)
    for _ in range(26):  # die Schiene ist nie sauber
        x, y = r.randrange(108, 133), r.randrange(4, 58)
        pygame.draw.line(s, (142, 16, 14), (x, y), (x, y + r.randrange(1, 7)), r.choice((1, 2)))
    _koerper(s, (120, 58, 34), (120, 78, 42), orange, eckig=True)
    _koerper(s, (120, 78, 44), (120, 132, 54), orange, eckig=True)
    _schlitze(s, 126, 66, 3, 22)
    _koerper(s, (147, 50, 6), (149, 60, 7), DUNKEL)                              # Auspuff
    _loch(s, 147, 50, 6, 3)
    for a, b in (((78, 86), (84, 52)), ((84, 52), (134, 46)), ((134, 46), (142, 60))):  # Buegel
        _glied(s, a, b, 5, 5, DUNKEL)
    _hand(s, 98, 50, -1)


def _plasma(s, phase):
    blau, huelle = (90, 180, 255), (92, 102, 132)
    _koerper(s, (120, 8, 13), (120, 40, 20), DUNKEL)
    _loch(s, 120, 8, 13, 5, glut=blau)
    _koerper(s, (120, 26, 24), (120, 72, 36), huelle, eckig=True)
    for i in range(5):  # gluehende Spulen quer ueber dem Ruecken
        y, r = 30 + i * 8, 15 + i * 2
        _leuchte(s, blau, 120 - r, y, 2 * r, 4)
    for d in (-1, 1):
        _koerper(s, (120 + d * 26, 30, 3), (120 + d * 37, 72, 5), CHROM)
    _koerper(s, (120, 72, 40), (120, 132, 50), DUNKEL, eckig=True)
    _leuchte(s, blau, 128, 77, 20, 5)
    _schlitze(s, 90, 76, 3, 20)
    _hand(s, 86, 60, -1)


def _railgun(s, phase):
    lila = (184, 110, 255)
    _koerper(s, (120, 6, 5), (120, 66, 10), lila)
    for y in range(8, 64, 5):  # Entladungen zwischen den Schienen
        pygame.draw.line(s, (240, 220, 255), (116 - y % 3, y), (124 + y % 4, y + 3))
    for d in (-1, 1):
        _koerper(s, (120 + d * 11, 4, 5), (120 + d * 20, 66, 10), STAHL, eckig=True)
    for i in range(4):  # Spulenringe
        y, r = 13 + i * 13, 18 + i * 4
        _koerper(s, (120, y, r), (120, y + 4, r + 1), DUNKEL)
        _leuchte(s, lila, 117, y + 1, 6, 2)
    _koerper(s, (120, 64, 34), (120, 132, 46), (88, 80, 112), eckig=True)
    _koerper(s, (120, 58, 11), (120, 76, 13), DUNKEL, eckig=True)                # Optik
    _loch(s, 120, 61, 8, 4, glut=lila)
    _leuchte(s, lila, 98, 79, 44, 4)
    _hand(s, 88, 58, -1)


def _faust(s, phase):
    _glied(s, (188, 150), (146, 84), 30, 21, AERMEL)
    _glied(s, (150, 88), (140, 72), 21, 20, LEDER)
    _glied(s, (134, 62), (112, 58), 26, 24, LEDER)                                # Handruecken
    for i in range(4):
        x, y = 88 + i * 17, 36 - (4, 7, 6, 1)[i]
        _glied(s, (x + 4, y + 20), (x, y), 9.5, 9, LEDER)
        _glied(s, (x - 1, y - 1), (x - 1, y + 10), 7.5, 7, HAUT)
        _glied(s, (x - 5, y - 2), (x + 5, y - 3), 5, 5, CHROM)                    # Schlagring
        pygame.draw.polygon(s, KNOCHEN, [(x - 3, y - 5), (x + 3, y - 5), (x, y - 11)])
    _glied(s, (92, 78), (84, 60), 10, 8, LEDER)                                   # Daumen
    _glied(s, (84, 60), (104, 54), 7.5, 6.5, HAUT)
    r = random.Random(9)
    for _ in range(22):
        x, y = r.randrange(80, 148), r.randrange(24, 60)
        if s.get_at((x, y)).a:
            pygame.draw.line(s, (150, 16, 14), (x, y), (x, y + r.randrange(1, 6)), r.choice((1, 2)))


@functools.lru_cache(maxsize=None)
def bild(wid, phase=0):
    """Ansicht der Waffe, 480x264, unterer Rand = unterer Bildrand. phase 1 = in Bewegung (MG, Saege, Rakete, Super-Schrot)."""
    s = pygame.Surface((240, 132), pygame.SRCALPHA)
    {"pistole": _pistole, "mg": _mg, "schrot": _schrot, "rakete": _rakete, "ion": _ion, "saege": _saege, "plasma": _plasma,
     "railgun": _railgun, "flinte": _flinte, "faust": _faust}[wid](s, phase)
    for x, y in pygame.mask.from_surface(s).outline():
        s.set_at((x, y), (16, 15, 18))
    return pygame.transform.scale(s, (480, 264))


@functools.lru_cache(maxsize=None)
def muendungsfeuer(farbe, staerke, form, pixel):
    """Gezackter Feuerstern um die Mitte: staerke 0 (verglimmt) bis 3, form = eine von vier Zufallsgestalten."""
    s = pygame.Surface((64, 64), pygame.SRCALPHA)
    wuerfel = random.Random(form)
    zacken = [(i * math.pi / 9 + form * 0.3, wuerfel.uniform(0.7, 1.0) if i % 2 else wuerfel.uniform(0.35, 0.5)) for i in range(18)]
    pygame.draw.circle(s, (*farbe, 45 + 10 * staerke), (32, 32), 18 + 4 * staerke)  # Schein
    for groesse, ton, deckung in ((1.0, tuple(int(c * 0.8) for c in farbe), 170), (0.7, farbe, 225), (0.42, (255, 250, 225), 255)):
        r = (16 + 5 * staerke) * groesse
        pygame.draw.polygon(s, (*ton, deckung - 25 * (3 - staerke)),
                            [(32 + math.cos(w) * r * l, 32 + math.sin(w) * r * l) for w, l in zacken])
    return pygame.transform.scale(s, (64 * pixel, 64 * pixel))
