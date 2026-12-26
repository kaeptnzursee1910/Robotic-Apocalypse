"""Prozedurale Grafiken fuer Robofight: Wand-/Saeulen-/Tuer-/Portal-Texturen, Deckenlampe,
Boden-/Decken-Texturen (Step 13: texturierte Flaechen fuer den Banding-Renderer),
Licht-Glow (Step 14: helle Wand-Varianten, Lichtpfuetze, Lampen-Flacker-Varianten),
Props & Decals (Step 16: Kisten/Fässer/Schutt/Kabeltrommeln als nicht-blockierende
Billboards; Blutpfützen/Brandspuren als prozedurale Floor-Decals mit 3 Varianten).

Design (siehe DESIGN.md, Doom-Look): dunkle, schmutzige Industrie-Optik. Braungraue Wandpaneele
mit Rostspuren, Ruusschleier und Blutflecken, Distanz fadet in Fast-Schwarze (statt Weiss),
gedimmte Deckenlampen mit Kaefig.
64x64-Textur-Familie, vorgerenderte Beleuchtung (Seite 0 hell / Seite 1 dunkel) und 4
Nebel-Stufen Richtung Dunkel. Deterministisch (Seeds), keine Fremd-Assets.
Boden-/Decken-Texturen: rohe RGB-Bytes (Fog kommt pro Band im Renderer dazu).
Oeffentliche Helfer: wand(zelle, seite, dist, zelle_pos), lampe(), flaichen().
"""
import functools
import math
import operator
import random

import pygame

from src import karte

TEX = 64        # Zeichenraster der Wandentwuerfe
WTEX = 128      # fertige Wandtextur (_veredeln)
_BANDEN = 8
NEBEL = (14, 12, 12)

# ---- Palette (DESIGN.md, Doom-Look)
WAND = (104, 92, 82)          # braungraues Grundpaneel
WAND_HELL = (140, 126, 112)   # Lichtkante oben
NAHT = (62, 55, 49)           # Fugen dunkel
NAHT_HELL = (122, 110, 98)
SCHRAUBE = (84, 76, 68)
ROST = (112, 62, 38)          # Rostspuren/Tropfen
ROST_DUNKEL = (82, 44, 26)
BLUT = (92, 18, 14)           # Blutflecken
BLUT_FRISCH = (140, 26, 20)
SOCKEL = (58, 52, 46)
SOCKEL_LINIE = (44, 39, 34)
AKZENT_BLAU = (150, 60, 44)   # Etagenhinweis: rostrot (Doom: rot/orange Akzente)
RAMMEN = (82, 76, 70)         # Saeulen/Rahmen: dunkles Metall
RAMMEN_KANTE = (46, 42, 38)
TUER = (96, 88, 78)
TUER_RAHMEN = (52, 47, 42)
TUER_HELL = (132, 122, 108)
TUER_WARNTON = (198, 160, 44)
PORTAL_HOCH = (248, 214, 70)  # Portale bleiben hell = Lesbarkeits-Marker
PORTAL_RUNTER = (226, 186, 60)
PORTAL_MUSTER = (120, 92, 20)
DUNKEL = (28, 26, 24)

_cache = {}


def _flaeche(w, h, alpha=False):
    return pygame.Surface((w, h), pygame.SRCALPHA if alpha else 0)


def _dunkeln(s, faktor=(150, 148, 152)):
    s = s.copy()
    s.fill(faktor, special_flags=pygame.BLEND_RGB_MULT)
    return s


def _nebeln(s, t):
    """Mische Richtung Nebel-Farbe (vorgerenderte Fog-Stufen, GEbb-Trick; hier Richtung Dunkel).
    C-Speed: Nebel-Farbe mit Alpha t aufblenden (mathematisch identisch zum Mischen)."""
    out = pygame.Surface(s.get_size())
    out.blit(s, (0, 0))
    n = pygame.Surface(s.get_size(), pygame.SRCALPHA)
    n.fill(NEBEL + (int(255 * t),))
    out.blit(n, (0, 0))
    return out


def _erhellen(s, stufe):
    """Warmer Licht-Glow (Step 14): additive Warmfärbung nach Lampennähe (C-Speed)."""
    if stufe <= 0:
        return s
    out = s.copy()
    o = pygame.Surface(s.get_size(), pygame.SRCALPHA)
    o.fill((255, 222, 170, min(110, stufe * 10)))
    out.blit(o, (0, 0))
    return out


def _korn(s, seed, anzahl=260):
    rnd = random.Random(seed)
    for _ in range(anzahl):
        x, y = rnd.randrange(TEX), rnd.randrange(TEX)
        r, g, b = s.get_at((x, y))[:3]
        d = rnd.randrange(-7, 8)
        s.set_at((x, y), (max(0, min(255, r + d)), max(0, min(255, g + d)), max(0, min(255, b + d))))


def _blut_flecken(s, rnd):
    """Blut-Spritzer: Cluster aus dunkelroten Punkten + ein paar Tropfen."""
    cx = rnd.randrange(10, TEX - 10)
    cy = rnd.randrange(10, TEX - 10)
    for _ in range(rnd.randrange(6, 12)):
        x = cx + rnd.randrange(-7, 8)
        y = cy + rnd.randrange(-6, 7)
        r = rnd.choice((1, 1, 2))
        c = BLUT if rnd.random() < 0.6 else BLUT_FRISCH
        pygame.draw.circle(s, c, (x, y), r)
    for _ in range(rnd.randrange(1, 3)):  # Tropfen nach unten
        x = cx + rnd.randrange(-5, 6)
        pygame.draw.rect(s, BLUT, (x, cy + 2, 1, rnd.randrange(4, 12)))


# ---- Wand-Familien (Step 15, Doom-Stil): 4 Grundtypen per Zellen-Hash waehlbar:
#      0 Beton (klassisch), 1 Metall, 2 Technik (Kabelkanäle), 3 Rostig
def _basis_wand_metal():
    s = _flaeche(TEX, TEX)
    s.fill((82, 80, 78))
    rnd = random.Random(700)
    for x in (0, 32):  # Plattendrung mit Hellkante
        pygame.draw.line(s, (46, 44, 42), (x, 0), (x, TEX), 2)
        pygame.draw.line(s, (108, 105, 102), (x + 2, 0), (x + 2, TEX), 1)
    for nx in (6, 26, 38, 58):  # Nietenreihen
        for ny in (6, 32, 58):
            pygame.draw.circle(s, (52, 50, 48), (nx, ny), 2)
            s.set_at((nx - 1, ny - 1), (112, 108, 104))
    for _ in range(14):  # gebürstete Spuren
        y = rnd.randrange(TEX)
        x0 = rnd.randrange(0, 40)
        pygame.draw.line(s, (92, 90, 88), (x0, y), (x0 + rnd.randrange(8, 24), y), 1)
    _korn(s, 701, 300)
    return s


def _basis_wand_technik():
    s = _basis_wand(0)  # Beton als Untergrund
    for x in (12, 50):  # Kabelkanäle mit Schellen
        pygame.draw.rect(s, (38, 35, 32), (x, 0, 4, TEX))
        pygame.draw.line(s, (70, 66, 62), (x + 1, 0), (x + 1, TEX), 1)
        for y in (10, 32, 54):
            pygame.draw.rect(s, (58, 54, 50), (x - 2, y, 8, 3))
    pygame.draw.rect(s, (44, 42, 40), (26, 24, 14, 18), border_radius=2)  # Verteilerdose
    pygame.draw.rect(s, (30, 28, 26), (28, 26, 10, 6))
    pygame.draw.circle(s, (240, 70, 50), (30, 36), 1)  # Status-LEDs
    pygame.draw.circle(s, (90, 220, 90), (34, 36), 1)
    _korn(s, 702, 200)
    return s


def _basis_wand_rostig():
    s = _basis_wand(0)
    _korn(s, 711, 380)
    return s


# ---- Sonderwände (Step 15): Overlays per Zellen-Hash (engine.wand_deko)
def _decoriere(s, typ, frame=0, seed=0):
    """Sonderwand als Overlay: 1 Warnstreifen, 2 Rohre, 4 Lüftung, 5 Risse, 6 Blut
    (3 Monitor und 7 Plakat: _wandbild). Deterministisch (seed), Doom-repetitiv ok."""
    out = s.copy()
    rnd = random.Random(800 + typ * 17 + seed)
    if typ == 1:  # diagonale Warnstreifen (Doom-Gelb) mit dunklen Rahmen
        for x in range(-24, TEX + 24, 12):
            pygame.draw.polygon(out, PORTAL_HOCH, [(x, 40), (x + 6, 40), (x + 22, 24), (x + 16, 24)])
        pygame.draw.rect(out, (30, 28, 26), (0, 22, TEX, 2))
        pygame.draw.rect(out, (30, 28, 26), (0, 39, TEX, 2))
    elif typ == 2:  # zwei horizontale Rohre mit Schellen (Zylinder-Schattierung)
        for (y0, c) in ((8, (64, 60, 56)), (46, (58, 54, 50))):
            for y in range(y0, y0 + 8):
                t = 1.0 - abs(y - y0 - 4) / 4.5
                pygame.draw.line(out, (int(c[0] * (0.6 + 0.5 * t)), int(c[1] * (0.6 + 0.5 * t)),
                                       int(c[2] * (0.6 + 0.5 * t))), (0, y), (TEX, y))
            for x in (10, 34, 56):
                pygame.draw.rect(out, (40, 37, 34), (x, y0 - 1, 3, 10))
    elif typ == 4:  # Lüftungsgitter
        pygame.draw.rect(out, (40, 37, 34), (14, 18, 36, 24), border_radius=2)
        for y in range(21, 40, 4):
            pygame.draw.line(out, (24, 22, 20), (16, y), (48, y), 2)
            pygame.draw.line(out, (66, 62, 58), (16, y + 2), (48, y + 2), 1)
        for (nx, ny) in ((15, 19), (48, 19), (15, 39), (48, 39)):
            pygame.draw.circle(out, (58, 54, 50), (nx, ny), 1)
    elif typ == 5:  # Risse
        _risse(out, rnd, anzahl=3, farbe=(30, 26, 23))
    elif typ == 6:  # Blut (kräftiger + Tropfen)
        _blut_flecken(out, rnd)
        _blut_flecken(out, rnd)
        for _ in range(3):
            x = rnd.randrange(6, 58)
            pygame.draw.rect(out, BLUT, (x, 30, 1, rnd.randrange(10, 26)))
    return out


# ---- Wand-Familie (3 Varianten, wie Wolf3D/Doom: eine Familie, dezente Abwechslung)
def _basis_wand(variant):
    s = _flaeche(TEX, TEX)
    s.fill(WAND)
    for y in range(14):  # Lichtverlauf von oben (Doom: oben heller, unten ruessig)
        t = 1.0 - y / 14.0
        pygame.draw.line(s, tuple(int(WAND[i] + (WAND_HELL[i] - WAND[i]) * t * 0.9) for i in range(3)),
                         (0, y), (TEX, y))
    for y in range(52, TEX):  # Ruensschattierung unten
        t = (y - 52) / 12.0
        pygame.draw.line(s, tuple(int(WAND[i] * (1.0 - 0.45 * t)) for i in range(3)), (0, y), (TEX, y))
    rnd = random.Random(100 + variant)
    for y in (21, 42):  # horizontale Fugen
        pygame.draw.line(s, NAHT, (0, y), (TEX, y))
        pygame.draw.line(s, NAHT_HELL, (0, y + 1), (TEX, y + 1))
    for x in (16, 48):  # vertikale Fugen
        pygame.draw.line(s, (74, 66, 58), (x, 0), (x, TEX))
        pygame.draw.line(s, NAHT_HELL, (x + 1, 0), (x + 1, TEX))
    for (x, y) in ((16, 21), (48, 21), (16, 42), (48, 42), (0, 21), (63, 21), (0, 42), (63, 42)):
        pygame.draw.rect(s, SCHRAUBE, (x - 1, y - 1, 3, 3))
    if variant == 1:  # Lichtschacht-Luefter
        pygame.draw.rect(s, (66, 60, 54), (38, 6, 18, 10), border_radius=2)
        for x in range(40, 55, 3):
            pygame.draw.line(s, (40, 36, 32), (x, 8), (x, 14))
        pygame.draw.rect(s, ROST_DUNKEL, (37, 5, 20, 1), 1)  # rostiger Rahmen
    if variant == 2:  # rostrote Akzentlinie (Etagenhinweis) + mehr Blut
        pygame.draw.rect(s, AKZENT_BLAU, (0, 46, TEX, 3))
        pygame.draw.line(s, (188, 84, 60), (0, 46), (TEX, 46))
        _blut_flecken(s, rnd)
        _blut_flecken(s, rnd)
    pygame.draw.rect(s, SOCKEL, (0, 58, TEX, 6))
    pygame.draw.line(s, SOCKEL_LINIE, (0, 58), (TEX, 58))
    _korn(s, 200 + variant)
    return s


def _basis_rammen():
    s = _flaeche(TEX, TEX)
    s.fill(RAMMEN)
    rnd = random.Random(300)
    pygame.draw.rect(s, RAMMEN_KANTE, (0, 0, TEX, 3))
    pygame.draw.rect(s, RAMMEN_KANTE, (0, 0, 3, TEX))
    pygame.draw.line(s, (110, 102, 94), (3, 0), (3, TEX), 1)  # Innenkante hell
    for (x, y) in ((8, 10), (56, 10), (8, 36), (56, 36)):  # Nieten
        pygame.draw.circle(s, (56, 51, 46), (x, y), 2)
        pygame.draw.circle(s, (128, 118, 108), (x - 1, y - 1), 1)
    for x in range(-20, TEX, 16):  # Warnstreifen unten (Doom-Gelb)
        pygame.draw.polygon(s, PORTAL_HOCH, [(x, 64), (x + 8, 64), (x + 24, 44), (x + 16, 44)])
    pygame.draw.rect(s, DUNKEL, (0, 42, TEX, 2))
    _korn(s, 301)
    return s


def _basis_tuer():
    """Schweres Stahltor: genietete Rippen, Sichtschlitz, Warnstreifen am Fuss (Doom-Hubtor)."""
    s = _flaeche(TEX, TEX)
    s.fill((78, 76, 74))
    for x in (0, TEX - 6):  # Fuehrungsschienen
        pygame.draw.rect(s, TUER_RAHMEN, (x, 0, 6, TEX))
        pygame.draw.line(s, (104, 98, 90), (x + 2, 0), (x + 2, TEX))
    for y in (10, 27, 44):  # Querrippen mit Licht- und Schattenkante
        pygame.draw.rect(s, (98, 96, 92), (6, y, TEX - 12, 6))
        pygame.draw.line(s, (142, 138, 130), (6, y), (TEX - 7, y))
        pygame.draw.line(s, (36, 34, 32), (6, y + 6), (TEX - 7, y + 6))
        for x in range(10, TEX - 8, 8):
            s.set_at((x, y + 3), (44, 42, 40))
            s.set_at((x, y + 2), (156, 150, 140))
    pygame.draw.rect(s, (24, 24, 26), (20, 18, 24, 7))  # Sichtschlitz
    pygame.draw.line(s, (150, 60, 30), (21, 21), (42, 21))
    pygame.draw.line(s, (40, 38, 36), (TEX // 2, 34), (TEX // 2, 43))
    pygame.draw.rect(s, (30, 28, 26), (6, 53, TEX - 12, 11))
    for x in range(-4, TEX, 12):
        pygame.draw.polygon(s, TUER_WARNTON, [(x, 62), (x + 6, 62), (x + 14, 54), (x + 8, 54)])
    for x in (0, TEX - 6):
        pygame.draw.rect(s, TUER_RAHMEN, (x, 50, 6, 14))
    _korn(s, 401)
    return s


def tuer_panel():
    """Volles Tuerblatt (Step 19): wird vom Renderer als hochfahrendes Panel
    beim Tuer-Oeffnen gezeichnet (rein visuell, Grid ist sofort frei)."""
    if "tuer_panel" not in _cache:
        _cache["tuer_panel"] = _veredeln(_basis_tuer(), 0)
    return _cache["tuer_panel"]


_SCHRIFT = {"A": (14, 17, 31, 17, 17, 17), "U": (17, 17, 17, 17, 17, 14), "S": (15, 16, 14, 1, 1, 30),  # je Zeile fuenf Punkte
            "G": (15, 16, 19, 17, 17, 14), "N": (17, 25, 21, 19, 17, 17)}


def _basis_portal(hoch, geheim=False):
    """Ausgang (WTEX gross): Schacht mit beleuchtetem Schild und laufenden Pfeilen, geheim in Rot."""
    leucht = (255, 74, 56) if geheim else (255, 206, 74)
    matt = tuple(c // 3 for c in leucht)
    s = pygame.transform.scale(_basis_rammen(), (WTEX, WTEX))
    pygame.draw.rect(s, (18, 16, 16), (12, 34, 104, 94))
    for i in range(6):  # in die Tiefe gestaffelter Schacht, von hinten beleuchtet
        f = (i + 1) / 6.0
        pygame.draw.rect(s, tuple(int(c * 0.62 * f * f) for c in leucht), (14 + i * 5, 36 + i * 4, 100 - i * 10, 92 - i * 4))
        pygame.draw.rect(s, (20, 18, 18), (14 + i * 5, 36 + i * 4, 100 - i * 10, 92 - i * 4), 2)
    for i in range(3):
        y = 66 + i * 17
        spitze = y if hoch else y + 12
        fuss = y + 12 if hoch else y
        pygame.draw.lines(s, (30, 22, 14), False, [(48, fuss), (64, spitze), (80, fuss)], 9)
        pygame.draw.lines(s, (255, 244, 200), False, [(48, fuss), (64, spitze), (80, fuss)], 5)
    pygame.draw.rect(s, (12, 12, 14), (14, 6, 100, 25))
    pygame.draw.rect(s, matt, (14, 6, 100, 25), 2)
    for n, zeichen in enumerate("AUSGANG"):
        for zeile, bits in enumerate(_SCHRIFT[zeichen]):
            for spalte in range(5):
                if bits >> (4 - spalte) & 1:
                    s.fill(leucht, (18 + n * 13 + spalte * 2, 10 + zeile * 3, 2, 3))
    return s


def _auge(s):
    """Zielscheibe: ein Auge in der Wand, hier hilft nur ein Schuss."""
    m = WTEX // 2
    for farbe, r in (((40, 8, 10), 38), ((122, 34, 34), 35), ((80, 18, 20), 30), ((226, 214, 190), 27), ((206, 150, 130), 21),
                     ((196, 30, 20), 16), ((250, 120, 40), 11), ((12, 6, 6), 7)):
        pygame.draw.circle(s, farbe, (m, m), r)
    for i in range(9):  # Adern im Augapfel
        w = i * 0.7 + 0.2
        pygame.draw.line(s, (170, 40, 36), (m + math.cos(w) * 26, m + math.sin(w) * 26), (m + math.cos(w + 0.2) * 17, m + math.sin(w + 0.2) * 17))
    pygame.draw.circle(s, (255, 250, 235), (m - 6, m - 7), 3)


def _schalttafel(s, an, stil):
    """Schalter: Stahltafel mit Hebel und Lampe, im Glutkern ein Schaedel mit gluehenden Augen."""
    lampe = (90, 240, 110) if an else (255, 60, 36)
    pygame.draw.rect(s, (20, 20, 22), (30, 26, 68, 76))
    pygame.draw.rect(s, (96, 94, 92), (33, 29, 62, 70))
    pygame.draw.rect(s, (62, 60, 60), (37, 33, 54, 62))
    pygame.draw.lines(s, (150, 146, 138), False, [(33, 98), (33, 29), (94, 29)], 2)
    for x, y in ((35, 31), (90, 31), (35, 94), (90, 94)):
        pygame.draw.rect(s, (168, 160, 146), (x, y, 3, 3))
    if stil == "G":
        _totenkopf(s, 64, 58, 21)
        for d in (-1, 1):
            pygame.draw.circle(s, tuple(c // 2 for c in lampe), (64 + d * 9, 60), 6)
            pygame.draw.circle(s, lampe, (64 + d * 9, 60), 3)
        return
    pygame.draw.rect(s, (18, 18, 20), (56, 48, 16, 40))
    y = 80 if an else 54
    pygame.draw.line(s, (120, 118, 116), (64, 68), (64, y), 6)
    pygame.draw.rect(s, (70, 12, 10), (48, y - 5, 32, 12))
    pygame.draw.rect(s, (206, 44, 32), (48, y - 6, 32, 10))
    pygame.draw.line(s, (255, 140, 110), (49, y - 5), (78, y - 5))
    for i in range(3):
        pygame.draw.rect(s, (20, 20, 22), (45 + i * 14, 37, 10, 7))
        pygame.draw.rect(s, lampe, (47 + i * 14, 38, 6, 4))


# ---- Boden-/Decken-Texturen (Step 13): rohe 64x64-Bilder, Fog macht der Renderer pro Band.
# Familien: Boden 0=Betonplatten, 1=Metallplatten, 2=Gitterrost;
#           Decke 0=Panel, 1=Rohr, 2=Leuchtkoerper (unten an der Deckenlampe).

def _risse(s, rnd, anzahl=2, farbe=(38, 33, 29)):
    """Zufaellige Rissspruenge (Random-Walk) fuer Beton/Decken."""
    for _ in range(anzahl):
        x = rnd.randrange(6, TEX - 6)
        y = rnd.randrange(6, TEX - 6)
        for _ in range(rnd.randrange(8, 20)):
            x = max(0, min(TEX - 1, x + rnd.randrange(-2, 3)))
            y = max(0, min(TEX - 1, y + rnd.randrange(-2, 3)))
            s.set_at((x, y), farbe)
            if rnd.random() < 0.35:
                s.set_at((min(TEX - 1, x + 1), y), farbe)


FTEX = 512  # Step 30: native Flächentextur-Aufloesung (1 Welt-Einheit); Wand-TEX bleibt 64
FB = FTEX // 2  # Basisgroesse der Generatoren: Design bleibt in alter 256-Skala,
                # dann nearest-2x auf 512 + neue 512-native Mikrodetails (Step 30)


def _feinschliff(s, seed, anteil=200, delta=3):
    """Nachverarbeitung der Flaechentexturen: weiche Bewoelkung (die Textur mit ihrer eigenen klein- und
    wieder grossgerechneten Fassung gemischt) und feines Korn gegen Farbstufen. Mit Surface-Operationen,
    eine Pixelschleife brauchte je Textur 150 ms."""
    weich = pygame.transform.smoothscale(pygame.transform.smoothscale(s, (48, 48)), (FTEX, FTEX))
    weich.set_alpha(256 - anteil)
    s.blit(weich, (0, 0))
    zufall = random.Random(seed).randbytes(FTEX * FTEX)
    korn = pygame.image.frombuffer(zufall.translate(bytes(v % (2 * delta + 1) for v in range(256))), (FTEX, FTEX), "P")
    korn.set_palette([(v, v, v) for v in range(256)])
    s.blit(korn.convert(24), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    s.fill((delta, delta, delta), special_flags=pygame.BLEND_RGB_SUB)
    return s


def _frisse(s, rnd, anzahl=2, farbe=(38, 33, 29)):
    """Feine Rissspruenge auf FTEX (Random-Walk, abwaerts bevorzugt, 1 px)."""
    for _ in range(anzahl):
        x = rnd.randrange(12, FTEX - 12)
        y = rnd.randrange(12, FTEX - 12)
        for _ in range(rnd.randrange(24, 60)):
            s.set_at((x % FTEX, y % FTEX), farbe)
            x += rnd.choice((-1, 0, 0, 1))
            y += rnd.choice((0, 1, 1))


def _kachelrauschen(saat, felder=((8, 0.5), (32, 0.3), (128, 0.2))):
    """Nahtloses graues Rauschen aus mehreren Groessenordnungen (Felder je Kachel, Anteil), ein Byte je Bildpunkt."""
    r, s = random.Random(saat), pygame.Surface((FTEX, FTEX))
    for n, anteil in felder:
        klein = pygame.image.frombuffer(bytes(int(v * anteil) for v in r.randbytes(n * n) for _ in range(3)), (n, n), "RGB")
        rand = pygame.Surface((n + 2, n + 2))  # Umlauf am Rand, sonst saehe man die Kachelgrenze
        for dx in (-n, 0, n):
            for dy in (-n, 0, n):
                rand.blit(klein, (1 + dx, 1 + dy))
        k = FTEX // n  # smoothscale legt die n + 2 Punkte auf n + 1 Abstaende
        s.blit(pygame.transform.smoothscale(rand, ((n + 1) * k,) * 2), (-k, -k), special_flags=pygame.BLEND_RGB_ADD)
    return pygame.image.tobytes(s, "RGB")[::3]


def _auftrag(s, farbe, rauschen, ab, weich, deckung):
    """Farbe dort auftragen, wo das Rauschen (0..1) ueber ab liegt, mit weichem Rand."""
    b = bytearray(bytes((*farbe, 0)) * (FTEX * FTEX))
    b[3::4] = rauschen.translate(bytes(int(deckung * min(1.0, max(0.0, (v / 255.0 - ab) / weich))) for v in range(256)))
    s.blit(pygame.image.frombuffer(bytes(b), (FTEX, FTEX), "RGBA"), (0, 0))


def _verwittern(s, saat, rost):
    """Schmutzschleier und Rostflaechen auf einen Stationsboden; kleineres rost heisst mehr Rost."""
    _auftrag(s, (22, 18, 15), _kachelrauschen(saat + 50), 0.42, 0.30, 120)
    flecken = _kachelrauschen(saat + 60)
    _auftrag(s, ROST, flecken, rost, 0.07, 170)
    _auftrag(s, ROST_DUNKEL, flecken, rost + 0.07, 0.08, 200)
    return s


def _wasserflecken(s):
    """Dunkle Feuchte mit hellerem Kalkrand auf einer Decke."""
    nass = _kachelrauschen(633)
    _auftrag(s, (92, 80, 62), nass, 0.545, 0.02, 60)
    _auftrag(s, (24, 21, 17), nass, 0.565, 0.10, 150)
    return s


def _mikro(s, rnd, anzahl_risse=22, anteil_specks=0.03, delta=5):
    """Step 30: Echte 512-native Mikrodetails (kein Upscale-Artefakt):
    kurze Haarrisse (1 px) + relative Ein-Pixel-Speckle (Staub/Graukorn).
    Wird NACH dem nearest-2x-Aufskalieren aufgerufen, damit die Risse feiner
    sind als je zuvor und das Nearest-Raster mit echter Information fuellt."""
    for _ in range(anzahl_risse):
        x = rnd.randrange(FTEX)
        y = rnd.randrange(FTEX)
        for _ in range(rnd.randrange(5, 14)):
            s.set_at((x % FTEX, y % FTEX), (34, 29, 25))
            x += rnd.choice((-1, 0, 1))
            y += rnd.choice((0, 1))
    b = bytearray(pygame.image.tobytes(s, "RGB"))
    for _ in range(int(FTEX * FTEX * anteil_specks)):
        i = rnd.randrange(FTEX * FTEX) * 3
        n = rnd.randrange(-delta, delta + 1)
        for k in range(3):
            v = b[i + k] + n
            b[i + k] = 0 if v < 0 else (255 if v > 255 else v)
    return pygame.image.frombuffer(bytes(b), (FTEX, FTEX), "RGB")


def _beton_panel_basis():
    """Beton-Bodenbasis in alter 256-Skala (Step 31): dieselbe Designsprache wie
    Wand-Variante 0 — WAND-Paneelfarbe, Fugennetz im Wand-Rhythmus (x4),
    Schraubenkoepfe an den Fugenkreuzungen, Rostspuren."""
    s = _flaeche(FB, FB)
    rnd = random.Random(600)
    # 4x4 Paneelen (Wand-Rhythmus: Fugen alle 64px) mit leicht unterschiedlichem Ton
    for qy in (0, 64, 128, 192):
        for qx in (0, 64, 128, 192):
            delta = rnd.randrange(-4, 5)
            pygame.draw.rect(s, tuple(max(0, min(255, v + delta)) for v in WAND), (qx, qy, 64, 64))
    # Fugen: dunkle Rinne + abgetretene Hellkante
    for pos in (0, 64, 128, 192):
        pygame.draw.line(s, NAHT, (pos, 0), (pos, FB), 4)
        pygame.draw.line(s, NAHT_HELL, (pos + 4, 0), (pos + 4, FB), 2)
        pygame.draw.line(s, NAHT, (0, pos), (FB, pos), 4)
        pygame.draw.line(s, NAHT_HELL, (0, pos + 4), (FB, pos + 4), 2)
    # Schrauben an den Fugenkreuzungen (Wand: 3x3 SCHRAUBE — hier Kuppel + Lichtpunkt)
    for gx in (0, 64, 128, 192):
        for gy in (0, 64, 128, 192):
            pygame.draw.circle(s, SCHRAUBE, ((gx + 2) % FB, (gy + 2) % FB), 5)
            pygame.draw.circle(s, NAHT_HELL, ((gx + 1) % FB, (gy + 1) % FB), 2)
    return s, rnd


def _basis_boden_beton():
    s, rnd = _beton_panel_basis()
    s = pygame.transform.scale(s, (FTEX, FTEX))  # Step 30: nearest 2x (Kanten scharf)
    _frisse(s, rnd, anzahl=4)                    # Risse nativ auf 512 (feiner)
    s = _mikro(s, rnd)
    return _feinschliff(_verwittern(s, 601, 0.60), 601)


def _basis_boden_metal():
    """Metall-Boden (Step 31): Wand-Variante 1 — Plattendruck mit Nietenreihen
    entlang der Fugen, gebuerstete Spuren, Rostfraesschen."""
    s = _flaeche(FB, FB)
    s.fill((82, 80, 78))  # wie die Wand: Plattendruck-Grau
    rnd = random.Random(610)
    # Plattenfugen (Wand: x=0,32/64 -> hier alle 128; Kreuzung fuer Plattenoptik)
    for pos in (0, 128):
        pygame.draw.line(s, (46, 44, 42), (pos, 0), (pos, FB), 4)
        pygame.draw.line(s, (108, 105, 102), (pos + 4, 0), (pos + 4, FB), 2)
        pygame.draw.line(s, (46, 44, 42), (0, pos), (FB, pos), 4)
        pygame.draw.line(s, (108, 105, 102), (0, pos + 4), (FB, pos + 4), 2)
    # Nietenreihen entlang der Fugen (Wand: 4x3 je Kachel, hier r4-Kuppel + Lichtpunkt)
    for nx in (8, 104, 136, 232):
        for ny in (24, 128, 232):
            pygame.draw.circle(s, (52, 50, 48), (nx, ny), 4)
            pygame.draw.circle(s, (112, 108, 104), (nx - 1, ny - 1), 2)
    # Gebuerstete Spuren (laenger als in der Wand — der Boden ist groesser)
    for _ in range(16):
        y = rnd.randrange(FB)
        x0 = rnd.randrange(0, FB - 96)
        pygame.draw.line(s, (92, 90, 88), (x0, y), (x0 + rnd.randrange(32, 96), y), 2)
    s = pygame.transform.scale(s, (FTEX, FTEX))  # Step 30: nearest 2x
    s = _mikro(s, rnd)
    return _feinschliff(_verwittern(s, 611, 0.60), 611)


def _basis_boden_technik():
    """Technik-Boden (Step 31): Wand-Variante 2 — Betonbasis mit Kabelkanälen,
    Schellen und Wartungsklappe."""
    s, rnd = _beton_panel_basis()
    # Kabelkanaele (Wand: x=12,50/64, Breite 4 -> hier x=48,200, Breite 16)
    for x in (48, 200):
        pygame.draw.rect(s, (38, 35, 32), (x, 0, 16, FB))
        pygame.draw.line(s, (70, 66, 62), (x + 2, 0), (x + 2, FB), 2)
        for y in (40, 128, 216):  # Rohrschellen mit zwei Schrauben
            pygame.draw.rect(s, (58, 54, 50), (x - 8, y, 32, 12))
            pygame.draw.circle(s, (84, 80, 76), (x - 3, y + 6), 2)
            pygame.draw.circle(s, (84, 80, 76), (x + 19, y + 6), 2)
    # Wartungsklappe mit Statusleuchten (aus der Verteilerdose der Wand)
    pygame.draw.rect(s, (44, 42, 40), (104, 96, 56, 72), border_radius=4)
    pygame.draw.rect(s, (30, 28, 26), (112, 104, 40, 24))
    pygame.draw.circle(s, (240, 70, 50), (120, 148), 3)
    pygame.draw.circle(s, (90, 220, 90), (136, 148), 3)
    s = pygame.transform.scale(s, (FTEX, FTEX))  # Step 30: nearest 2x
    s = _mikro(s, rnd)
    return _feinschliff(_verwittern(s, 612, 0.62), 612)


def _basis_boden_rostig():
    """Rostiger Boden (Step 31): Wand-Variante 3 — Beton mit grossen Rostflecken
    (Doppelring) und Rosttropfen."""
    s, _ = _beton_panel_basis()
    rnd = random.Random(620)
    s = pygame.transform.scale(s, (FTEX, FTEX))  # Step 30: nearest 2x
    s = _mikro(s, rnd, anzahl_risse=16, delta=6)  # mehr Korrosion-Druck
    return _feinschliff(_verwittern(s, 621, 0.50), 621)


def _decke_panel_basis():
    """Panel-Grundriss in alter 256-Skala (ohne Risse/Feinschliff) — geteilt von
    _basis_decke_panel, _basis_decke_rohr und _basis_decke_leucht (Step 30)."""
    s = _flaeche(FB, FB)
    rnd = random.Random(630)
    s.fill((50, 44, 38))
    # Paneel-Mitte leicht heller (gewoelbt) + Fugen mit Schattenkante
    for qy in (0, 128):
        for qx in (0, 128):
            pygame.draw.rect(s, (54, 48, 41), (qx + 6, qy + 6, 116, 116))
    for pos in (0, 128):
        pygame.draw.line(s, (31, 27, 23), (pos, 0), (pos, FB), 2)
        pygame.draw.line(s, (66, 59, 51), (pos + 2, 0), (pos + 2, FB), 1)
        pygame.draw.line(s, (31, 27, 23), (0, pos), (FB, pos), 2)
        pygame.draw.line(s, (66, 59, 51), (0, pos + 2), (FB, pos + 2), 1)
    # Befestigungsschrauben an den Paneel-Ecken (2 px mit Lichtpunkt)
    for (nx, ny) in ((6, 6), (122, 6), (134, 6), (250, 6), (6, 122), (122, 122), (134, 122), (250, 122),
                     (6, 250), (122, 250), (134, 250), (250, 250)):
        pygame.draw.circle(s, (36, 32, 28), (nx, ny), 2)
        s.set_at((nx - 1, ny - 1), (78, 70, 62))
    return s, rnd


def _basis_decke_panel():
    s, rnd = _decke_panel_basis()
    s = pygame.transform.scale(s, (FTEX, FTEX))  # Step 30: nearest 2x
    _frisse(s, rnd, anzahl=3, farbe=(36, 31, 27))  # Risse nativ auf 512 (feiner)
    s = _mikro(s, rnd)
    return _feinschliff(_wasserflecken(s), 631)


def _basis_decke_rohr():
    s, _ = _decke_panel_basis()
    rnd = random.Random(640)
    # Horizontales Rohr (64 px, mittig) mit Zylinder-Schattierung + Speculaestrich
    y0, hoehe = 96, 64
    for k in range(hoehe):
        t = 1.0 - abs(k - hoehe / 2) / (hoehe / 2 + 0.5)
        c = (int(30 + 66 * t), int(27 + 62 * t), int(24 + 56 * t))
        pygame.draw.line(s, c, (0, y0 + k), (FB, y0 + k))
    pygame.draw.line(s, (24, 21, 18), (0, y0), (FB, y0), 2)
    pygame.draw.line(s, (24, 21, 18), (0, y0 + hoehe - 2), (FB, y0 + hoehe - 2), 2)
    pygame.draw.line(s, (104, 98, 90), (0, y0 + 24), (FB, y0 + 24), 2)
    # Rohrschellen (breiter, mit Licht-/Schattenseite)
    for x in (26, 122, 218):
        pygame.draw.rect(s, (28, 25, 22), (x, y0 - 6, 16, hoehe + 12))
        pygame.draw.line(s, (70, 64, 58), (x, y0 - 6), (x, y0 + hoehe + 6))
        pygame.draw.line(s, (44, 40, 36), (x + 15, y0 - 6), (x + 15, y0 + hoehe + 6))
    # Rostflecken am Rohr
    for _ in range(14):
        x = rnd.randrange(FB)
        y = rnd.randrange(y0 + 8, y0 + hoehe - 8)
        pygame.draw.circle(s, ROST_DUNKEL, (x, y), rnd.choice((1, 1, 1, 2)))
    s = pygame.transform.scale(s, (FTEX, FTEX))  # Step 30: nearest 2x
    s = _mikro(s, rnd)
    return _feinschliff(_wasserflecken(s), 641)


def _basis_decke_leucht():
    s, rnd = _decke_panel_basis()
    s = pygame.transform.scale(_wasserflecken(pygame.transform.scale(s, (FTEX, FTEX))), (FB, FB))  # hinter der Leuchte
    # Waermerand: mehr Ringe = weicherer Verlauf (konzentrisch, warm)
    for r in range(116, 37, -1):
        k = ((116 - r) / 78.0) ** 1.8
        pygame.draw.circle(s, tuple(int(p + (q - p) * k) for p, q in zip((54, 48, 41), (168, 130, 80))), (128, 128), r)
    # Leuchtkoerper: dunkler Rahmen, warmes Rohr, Heisskern
    pygame.draw.rect(s, (30, 27, 24), (80, 80, 96, 96))
    pygame.draw.rect(s, (255, 222, 150), (92, 92, 72, 72))
    pygame.draw.rect(s, (255, 244, 214), (104, 104, 48, 48))
    # Schutzgitter-Kaefigstabchen
    for x in (108, 128, 148):
        pygame.draw.line(s, (58, 50, 40), (x, 92), (x, 164), 2)
    # Eckbolzen
    for (nx, ny) in ((72, 72), (184, 72), (72, 184), (184, 184)):
        pygame.draw.circle(s, (70, 62, 54), (nx, ny), 3)
    s = pygame.transform.scale(s, (FTEX, FTEX))  # Step 30: nearest 2x
    s = _mikro(s, rnd)
    return _feinschliff(s, 651)


_boden_decke_bytes = None


def _basis_boden_erde(farben, saat):
    """Boden unter freiem Himmel: festgetretene Erde mit Klumpen und Steinen, an den Raendern nahtlos."""
    grund, dunkel, hell, stein = farben
    s, r = _flaeche(FTEX, FTEX), random.Random(saat)
    s.fill(grund)
    for i, (farbe, ab) in enumerate(((dunkel, 0.50), (hell, 0.54), (tuple(c * 2 // 3 for c in dunkel), 0.62))):
        _auftrag(s, farbe, _kachelrauschen(saat + 70 + i), ab, 0.10, 220)
    for _ in range(38):  # Steine mit Schlagschatten und Lichtkante
        x, y, b = r.randrange(FTEX), r.randrange(FTEX), r.randrange(5, 19)
        h = max(4, b * 2 // 3)
        for u in (x - FTEX, x):
            for v in (y - FTEX, y):
                pygame.draw.ellipse(s, tuple(c // 2 for c in dunkel), (u + 2, v + 3, b, h))
                pygame.draw.ellipse(s, tuple(c * 3 // 4 for c in stein), (u, v, b, h))
                pygame.draw.ellipse(s, stein, (u, v, b * 3 // 4, h * 2 // 3))
    return _feinschliff(_mikro(s, r, anzahl_risse=8, delta=7), saat + 1)


ERDE = (((84, 74, 58), (66, 58, 46), (98, 88, 68), (112, 106, 96)),  # je Episode: Grund, dunkel, hell, Steine
        ((92, 70, 50), (70, 54, 40), (108, 84, 60), (116, 104, 92)),
        ((74, 40, 32), (50, 26, 22), (98, 50, 36), (92, 74, 68)))


def flaichen():
    """RGB-Bytes (512*512*3) pro Flaechen-Familie: ([4 Boden, 3 Erde], [3 Decke]). Einmalig erzeugt.
    Step 30: Design bleibt in 256-Skala, dann nearest-2x auf 512 + echte 512-native
    Mikrodetails (_mikro: Haarrisse, Speckle). Step 31: 4 Boden-Familien = die 4
    Wand-Familien (Beton, Metall, Technik, Rostig), damit der Boden zu den
    umgebenden Waenden passt; das Gitter-Bodenfeld entfaellt."""
    global _boden_decke_bytes
    if _boden_decke_bytes is None:
        boden = [pygame.image.tobytes(f(), "RGB")
                 for f in (_basis_boden_beton, _basis_boden_metal, _basis_boden_technik,
                           _basis_boden_rostig)]
        boden += [pygame.image.tobytes(_basis_boden_erde(f, 640 + i), "RGB") for i, f in enumerate(ERDE)]
        decke = [pygame.image.tobytes(f(), "RGB")
                 for f in (_basis_decke_panel, _basis_decke_rohr, _basis_decke_leucht)]
        _boden_decke_bytes = (boden, decke)
    return _boden_decke_bytes


_basis_cache = {}


def _basis(name):
    """Grundtextur pro Familien-Name (gecacht — Step 15: kein Neurendern bei Cache-Misses)."""
    s = _basis_cache.get(name)
    if s is None:
        if name[0] == "wand":
            v = name[1]
            if v == 1:
                s = _basis_wand_metal()
            elif v == 2:
                s = _basis_wand_technik()
            elif v == 3:
                s = _basis_wand_rostig()
            else:
                s = _basis_wand(0)
        elif name[0] == "rammen":
            s = _basis_rammen()
        elif name[0] == "tuer":
            s = _basis_tuer()
        else:
            s = _basis_portal(name[0] == "hoch", name[1] == 1)
        _basis_cache[name] = s
    return s


def wand_variant(x, y, etage):
    """Wand-Familie (0..3): wie in Doom hat jeder Raum seine eigene."""
    return (karte.raeume(etage).get((x, y), 0) + etage) % 4


def wand_deko(x, y, etage):
    """Sonderwand-Typ (0..7) deterministisch pro Zelle (Step 15): 50% normal, sonst Deko."""
    h = (x * 73 + y * 151 + etage * 397) % 100
    if h < 50:
        return 0
    if h < 58:
        return 1  # Warnstreifen
    if h < 66:
        return 2  # Rohre
    if h < 70:
        return 3  # Monitor (animiert)
    if h < 77:
        return 4  # Lüftungsgitter
    if h < 82:
        return 5  # Risse
    if h < 88:
        return 6  # Blut
    return 7      # Poster/Warnschild


_wand_base_cache = {}


def _wand_base(name, deko=0, frame=0, seed=0):
    """Grund- (ggf. dekorierte) Wandtextur, gecacht — vor Seite/Glow/Fog (Step 15)."""
    key = (name, deko, frame, seed)
    s = _wand_base_cache.get(key)
    if s is None:
        s = _basis(name)
        if deko:
            s = _decoriere(s, deko, frame, seed)
        _wand_base_cache[key] = s
    return s


def _rauschen(saat):
    """Graues Rauschen aus drei Groessenordnungen zum Multiplizieren: Flecken, Schlieren, Korn."""
    key = ("rauschen", saat)
    if key not in _mechanik_cache:
        r = random.Random(900 + saat)
        s = pygame.Surface((WTEX, WTEX))
        for (b, h), tiefe in (((5, 5), 44), ((24, 7), 26), ((WTEX, WTEX), 30)):
            grau = bytes(v * tiefe // 255 for v in r.randbytes(b * h) for _ in range(3))
            s.blit(pygame.transform.smoothscale(pygame.image.frombuffer(grau, (b, h), "RGB"), (WTEX, WTEX)), (0, 0),
                   special_flags=pygame.BLEND_RGB_ADD)
        s.fill((204, 204, 204), special_flags=pygame.BLEND_RGB_ADD)
        _mechanik_cache[key] = s
    return _mechanik_cache[key]


def _patina(variante):
    """Rost in voller Aufloesung, ueber die fertige Stationswand gelegt: folgt einem Rauschen, laeuft nach unten
    aus und sitzt je Wandfamilie verschieden dicht."""
    key = ("patina", variante)
    if key not in _mechanik_cache:
        r, s = random.Random(1300 + variante), pygame.Surface((WTEX, WTEX), pygame.SRCALPHA)
        felder = []
        for b, h in ((6, 7), (20, 14), (64, 50)):
            grau = bytes(v for v in r.randbytes(b * h) for _ in range(3))
            felder.append(pygame.transform.smoothscale(pygame.image.frombuffer(grau, (b, h), "RGB"), (WTEX, WTEX)))
        grenze = (0.68, 0.64, 0.66, 0.52)[variante]
        for x in range(WTEX):
            lauf = 0.0  # Rostwasser unter einem Fleck
            for y in range(WTEX):
                grob, mittel, fein = (f.get_at((x, y))[0] / 255.0 for f in felder)
                tiefe = grob * 0.55 + mittel * 0.3 + fein * 0.15 - grenze + (0.1 * y / WTEX if variante == 1 else 0.0)
                lauf = max(lauf * 0.965, min(1.0, tiefe * 9.0))
                deckung = max(min(1.0, tiefe * 9.0), lauf * 0.45)
                if deckung > 0.04:
                    k = 0.55 + 0.75 * fein - max(0.0, tiefe) * 1.6
                    s.set_at((x, y), (int(132 * k), int(68 * k), int(34 * k), int(225 * deckung)))
        _mechanik_cache[key] = s
    return _mechanik_cache[key]


def _blutspritzer(s, saat):
    """Blutspritzer mit Laeufern auf die fertige Wand, vier Gestalten."""
    r, lage = random.Random(1400 + saat), pygame.Surface((WTEX, WTEX), pygame.SRCALPHA)
    bx, by = r.randrange(30, 98), r.randrange(38, 66)
    for i in range(46):
        w, d = r.random() * 6.283, abs(r.gauss(0.0, 11.0 + 3 * saat))
        x, y, g = bx + math.cos(w) * d * 1.3, by + math.sin(w) * d, max(1, int(5 - d * 0.18))
        pygame.draw.circle(lage, r.choice(((104, 12, 12, 235), (78, 8, 8, 235), (126, 20, 16, 235))), (x, y), g)
        if g > 2 and i % 3 == 0:
            pygame.draw.line(lage, (84, 8, 8, 225), (x, y), (x, min(WTEX - 14, y + r.randrange(10, 38))), 1 + i % 2)
    s.blit(lage, (0, 0))


def _wandbild(s, art, frame, saat):
    """Monitor (3, drei Bilder) oder Plakat (7, vier Motive) in voller Aufloesung auf die fertige Wand."""
    r = random.Random(1500 + art * 10 + saat)
    if art == 3:
        pygame.draw.rect(s, (14, 13, 13), (17, 27, 98, 78), border_radius=4)
        pygame.draw.rect(s, (66, 64, 62), (14, 24, 98, 78), border_radius=4)
        pygame.draw.rect(s, (112, 108, 102), (14, 24, 98, 78), 1, border_radius=4)
        for y in range(56):  # gewoelbte Scheibe: in der Mitte heller
            k = 1.0 - abs(y - 28) / 40.0
            pygame.draw.line(s, (int(5 + 6 * k), int(18 + 26 * k), int(14 + 16 * k)), (20, 30 + y), (105, 30 + y))
        for x in range(30, 105, 12):
            pygame.draw.line(s, (16, 58, 40), (x, 30), (x, 60))
        kurve = [(x, 46 + 9 * math.sin(x * 0.13 + frame * 2.0944) * math.sin(x * 0.05 + 0.4)) for x in range(20, 106)]
        pygame.draw.lines(s, (34, 120, 74), False, [(x, y + 1) for x, y in kurve])
        pygame.draw.lines(s, (150, 255, 178), False, kurve)
        r.seed(1540 + frame)
        for zeile in range(5):  # Meldungen, eine davon rot
            x, farbe = 22, (236, 74, 48) if zeile == 1 + frame else (74, 204, 122)
            while x < 98:
                breit = r.randrange(3, 11)
                pygame.draw.line(s, farbe, (x, 65 + zeile * 4), (min(103, x + breit), 65 + zeile * 4), 2)
                x += breit + 3
                if r.random() < 0.12:
                    break
        for y in range(31, 86, 2):
            s.fill((205, 205, 205), (20, y, 86, 1), special_flags=pygame.BLEND_RGB_MULT)
        pygame.draw.line(s, (120, 170, 150), (24, 33), (44, 33))  # Spiegelung
        for i, farbe in enumerate(((236, 60, 40), (240, 190, 60), (90, 230, 110))):
            pygame.draw.rect(s, farbe if (i + frame) % 3 else tuple(c // 4 for c in farbe), (22 + i * 9, 92, 5, 4))
        for i in range(5):
            pygame.draw.rect(s, (34, 33, 32), (62 + i * 9, 91, 6, 6))
        return
    grund, dunkel = (((206, 192, 158), (44, 36, 30)), ((222, 178, 44), (30, 26, 20)),
                     ((196, 186, 164), (132, 22, 18)), ((168, 40, 30), (236, 222, 190)))[saat]
    wand = s.copy()
    pygame.draw.rect(s, (12, 11, 10), (31, 21, 70, 92))
    pygame.draw.rect(s, grund, (28, 18, 70, 92))
    pygame.draw.rect(s, dunkel, (31, 21, 64, 86), 2)
    if saat == 0:  # Hochspannung
        pygame.draw.polygon(s, dunkel, [(63, 26), (91, 76), (35, 76)])
        pygame.draw.polygon(s, grund, [(67, 38), (54, 58), (62, 58), (57, 71), (73, 51), (64, 51)])
    elif saat == 1:  # Strahlung
        for i in range(3):
            w = [math.radians(a) for a in range(i * 120 + 60, i * 120 + 121, 10)]
            pygame.draw.polygon(s, dunkel, [(63, 52)] + [(63 + 27 * math.cos(a), 52 + 27 * math.sin(a)) for a in w])
        pygame.draw.circle(s, grund, (63, 52), 8)
        pygame.draw.circle(s, dunkel, (63, 52), 5)
    elif saat == 2:  # Lebensgefahr
        pygame.draw.line(s, dunkel, (40, 78), (86, 58), 5)
        pygame.draw.line(s, dunkel, (40, 58), (86, 78), 5)
        _totenkopf(s, 63, 46, 17)
    else:  # Aufruf: geballte Faust vor Strahlen
        for i in range(9):
            w = math.pi + i * math.pi / 8
            pygame.draw.line(s, (120, 20, 16), (63, 80), (63 + 44 * math.cos(w) * 0.68, 80 + 54 * math.sin(w)), 3)
        pygame.draw.rect(s, dunkel, (55, 56, 17, 24))
        pygame.draw.rect(s, dunkel, (49, 36, 29, 24), border_radius=5)
        for x in (56, 63, 70):
            pygame.draw.line(s, grund, (x, 37), (x, 47), 2)
        pygame.draw.line(s, grund, (50, 50), (68, 50), 2)
    for zeile, breite in ((84, 46), (90, 54), (96, 34)):  # Kleingedrucktes
        x = 63 - breite // 2
        while x < 63 + breite // 2:
            w = r.randrange(3, 9)
            pygame.draw.rect(s, dunkel, (x, zeile, min(w, 63 + breite // 2 - x), 3))
            x += w + 2
    for _ in range(420):  # Stockflecken und Knicke
        x, y = r.randrange(28, 98), r.randrange(18, 110)
        c = s.get_at((x, y))
        k = r.uniform(0.62, 0.95)
        s.set_at((x, y), tuple(int(v * k) for v in c[:3]))
    s.fill((214, 208, 200), (28, 63, 70, 1), special_flags=pygame.BLEND_RGB_MULT)
    hoch, breit = r.randrange(10, 26), r.randrange(10, 28)  # abgerissene Ecke, dahinter wieder die Wand
    for y in range(110 - hoch, 114):
        x = max(28, int(98 - breit * (y - 110 + hoch) / hoch) + r.randrange(-1, 2))
        s.blit(wand, (x, y), (x, y, 104 - x, 1))
        if y < 110:
            s.set_at((x, y), (236, 226, 204))


def _veredeln(s, saat):
    """Wandentwurf verfeinern: Relief (Licht von links oben), Schmutz und Korn, dunkler Fuss und Deckenrand."""
    glatt = pygame.transform.smoothscale(s, (WTEX, WTEX))
    versetzt = glatt.copy()
    versetzt.blit(glatt, (2, 2))
    licht, tiefe = glatt.copy(), versetzt.copy()
    licht.blit(versetzt, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    tiefe.blit(glatt, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    licht, tiefe = pygame.transform.grayscale(licht), pygame.transform.grayscale(tiefe)  # farbig gaebe es Geisterkanten
    for kante in (licht, tiefe):
        kante.fill((170, 170, 170), special_flags=pygame.BLEND_RGB_MULT)
    out = pygame.transform.scale(s, (WTEX, WTEX))
    out.blit(licht, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
    out.blit(tiefe, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    out.blit(_rauschen(saat), (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    for y in range(WTEX):
        f = min(1.0, 0.62 + y / 26.0, 0.5 + (WTEX - y) / 44.0)
        if f < 1.0:
            out.fill((int(255 * f),) * 3, (0, y, WTEX, 1), special_flags=pygame.BLEND_RGB_MULT)
    return out


FOG_ENDE = 13.0  # wie engine.FOG_END; der Lichtverstaerker schiebt beide hinaus


def _fassade(saat, schmuck):
    """Episode 2: Backsteinmauer, manche mit Fenster (nicht hinter Wandschmuck), Art 2 aus Sandsteinquadern."""
    b = WTEX
    e = b / 64.0
    r = random.Random(saat * 31 + 7)
    s = pygame.Surface((b, b))
    s.fill((58, 50, 46))  # Fugen
    for reihe in range(4 if saat == 2 else 0):
        for i in range(-1, 3):
            t = r.randint(-12, 12)
            x, y = i * 64 + reihe % 2 * 32, reihe * 32
            pygame.draw.rect(s, (126 + t, 108 + t, 82 + t), (x + 1, y + 1, 62, 30))
            for _ in range(5):  # Scharten im Stein
                pygame.draw.rect(s, (98 + t, 82 + t, 62 + t), (x + r.randrange(4, 54), y + r.randrange(3, 27), r.randrange(2, 7), 2))
    for reihe in range(0 if saat == 2 else 8):
        for i in range(-1, 5):
            t = r.randint(-14, 14)
            x = (i * 16 + reihe % 2 * 8) * e
            pygame.draw.rect(s, (116 + t, 66 + t // 2, 52 + t // 2), (int(x) + 1, int(reihe * 8 * e) + 1, int(15 * e), int(7 * e)))
    if saat % 2 and not schmuck:  # Fenster: dunkel, hier und da brennt noch Licht
        licht_an = r.random() < 0.5
        pygame.draw.rect(s, (126, 118, 106), (int(18 * e), int(12 * e), int(28 * e), int(34 * e)))
        pygame.draw.rect(s, (214, 156, 70) if licht_an else (20, 24, 32), (int(21 * e), int(15 * e), int(22 * e), int(28 * e)))
        pygame.draw.rect(s, (82, 76, 68), (int(31 * e), int(15 * e), max(1, int(2 * e)), int(28 * e)))
        pygame.draw.rect(s, (82, 76, 68), (int(21 * e), int(27 * e), int(22 * e), max(1, int(2 * e))))
        pygame.draw.rect(s, (150, 142, 128), (int(15 * e), int(46 * e), int(34 * e), int(4 * e)))
    s.fill((26, 22, 20), (0, int(58 * e), b, b), special_flags=pygame.BLEND_RGB_SUB)  # Schmutz am Sockel
    return s


def _fleischwand():
    """Episode 3: Wand aus gewachsenem Fleisch: Muskelstraenge, Adern, Rippenbogen, eingewachsene Schaedel."""
    from src.gegner import KNOCHEN, _glied  # erst hier: gegner laedt vor den Texturen
    s, r = _flaeche(WTEX, WTEX), random.Random(66)
    s.fill((58, 14, 18))
    for i in range(15):  # Straenge von oben nach unten
        x, y = i * 9 + r.randrange(-2, 3), -4
        farbe = r.choice(((128, 38, 38), (108, 30, 34), (146, 52, 48), (118, 44, 52)))
        while y < WTEX:
            nx, ny = x + r.randrange(-5, 6), y + r.randrange(12, 26)
            _glied(s, (x, y), (nx, ny), r.randrange(4, 8), r.randrange(4, 8), farbe)
            x, y = nx, ny
    for _ in range(7):  # Adern
        x, y = r.randrange(WTEX), r.randrange(WTEX // 2)
        for _ in range(9):
            nx, ny = x + r.randrange(-9, 10), y + r.randrange(3, 11)
            pygame.draw.line(s, (62, 22, 58), (x, y), (nx, ny), 2)
            x, y = nx, ny
    pygame.draw.ellipse(s, (34, 4, 8), (56, 58, 56, 58))  # offener Brustkorb
    for i in range(5):
        y = 64 + i * 10
        weite = (20, 24, 25, 23, 18)[i]
        for d in (-1, 1):
            _glied(s, (84 + d * 3, y), (84 + d * weite, y + 5), 2.4, 1.8, KNOCHEN)
    _glied(s, (84, 60), (84, 108), 3, 2.4, KNOCHEN)
    _totenkopf(s, 32, 40, 14)
    _totenkopf(s, 100, 26, 11)
    for x, y in ((26, 58), (38, 60), (97, 42), (70, 114), (92, 112), (10, 20)):  # Rinnsale
        pygame.draw.line(s, (150, 16, 16), (x, y), (x + 1, min(WTEX, y + r.randrange(14, 44))), 2)
    return s


def _pfeiler(stil):
    """Pfeiler der Episoden 2 (Stein) und 3 (Basalt mit Schaedel); die untere Haelfte dient auch als Stufenkante."""
    s, r = _flaeche(WTEX, WTEX), random.Random(91)
    grund, hell, tief = (((112, 106, 96), (164, 156, 140), (56, 52, 48)) if stil == "A"
                         else ((52, 42, 46), (104, 78, 78), (20, 14, 18)))
    s.fill(grund)
    for _ in range(90):  # Koernung des Steins
        t = r.randint(-12, 12)
        s.fill(tuple(c + t for c in grund), (r.randrange(WTEX), r.randrange(WTEX), r.randrange(3, 14), 2))
    for y, h in ((0, 12), (64, 10), (116, 12)):  # Kapitell, Gurt, Sockel
        pygame.draw.rect(s, tuple((a + b) // 2 for a, b in zip(grund, hell)), (0, y, WTEX, h))
        pygame.draw.line(s, hell, (0, y), (WTEX, y), 2)
        pygame.draw.line(s, tief, (0, y + h), (WTEX, y + h), 2)
    for x in range(8, WTEX, 28):  # Kehlen im Schaft
        pygame.draw.rect(s, tief, (x, 18, 8, 40))
        pygame.draw.line(s, hell, (x + 9, 18), (x + 9, 57))
    if stil == "A":
        for x in (0, 64):  # Quader unter dem Gurt
            pygame.draw.rect(s, tief, (x, 76, 64, 40), 2)
            pygame.draw.line(s, hell, (x + 2, 78), (x + 61, 78))
    else:
        for x in (22, 64, 106):
            _totenkopf(s, x, 90, 12)
        for x in (43, 85):
            pygame.draw.line(s, (150, 44, 14), (x, 78), (x + 3, 114), 5)
            pygame.draw.line(s, (255, 150, 50), (x, 78), (x + 3, 114), 2)
    return s


def _glutschmuck(s, typ, frame):
    """Episode 3: 1 Knochenfries, 3 Daemonenfratze (glueht im Takt), 4 Kerkergitter, 7 Pentagramm aus Blut."""
    from src.gegner import KNOCHEN, _glied  # erst hier: gegner laedt vor den Texturen
    glut = ((255, 120, 30), (255, 176, 60), (226, 84, 20))[frame]
    if typ == 1:
        pygame.draw.rect(s, (26, 8, 8), (0, 42, WTEX, 42))
        for y in (42, 82):
            pygame.draw.line(s, (132, 70, 54), (0, y), (WTEX, y), 2)
        for x in (32, 96):
            _totenkopf(s, x, 58, 13)
        for x in (0, 64, 128):  # gekreuzte Knochen, laufen ueber die Zellgrenze weiter
            for d in (-1, 1):
                _glied(s, (x - 11, 62 - d * 11), (x + 11, 62 + d * 11), 2.6, 2.6, KNOCHEN)
    elif typ == 3:
        stein = (112, 62, 54)
        for d in (-1, 1):
            _glied(s, (64 + d * 22, 34), (64 + d * 42, 10), 8, 2, (92, 76, 60))  # Hoerner
        _glied(s, (64, 50), (64, 84), 33, 22, stein)
        for d in (-1, 1):
            _glied(s, (64 + d * 6, 46), (64 + d * 27, 36), 5, 4, (134, 78, 64))  # Brauen
            pygame.draw.polygon(s, (30, 6, 4), [(64 + d * 7, 58), (64 + d * 27, 46), (64 + d * 23, 60)])
            pygame.draw.polygon(s, glut, [(64 + d * 10, 57), (64 + d * 24, 50), (64 + d * 21, 58)])
        pygame.draw.polygon(s, (40, 10, 8), [(64, 60), (57, 71), (71, 71)])
        pygame.draw.ellipse(s, (30, 6, 4), (42, 74, 44, 26))
        pygame.draw.ellipse(s, glut, (48, 80, 32, 16))
        for i in range(5):
            x = 47 + i * 8
            pygame.draw.polygon(s, KNOCHEN, [(x - 3, 77), (x + 3, 77), (x, 87)])
            pygame.draw.polygon(s, KNOCHEN, [(x - 3, 98), (x + 3, 98), (x, 90)])
    elif typ == 4:
        pygame.draw.rect(s, (74, 40, 34), (22, 24, 84, 72))
        for i in range(6):  # Glut tief hinter den Staeben
            f = (i + 1) / 6.0
            pygame.draw.rect(s, tuple(int(c * f * f * 0.8) for c in glut), (28 + i * 4, 30 + i * 8, 72 - i * 8, 60 - i * 8))
        for x in range(34, 100, 12):
            pygame.draw.line(s, (22, 18, 18), (x, 28), (x, 92), 5)
            pygame.draw.line(s, (104, 92, 86), (x - 1, 28), (x - 1, 92), 1)
        pygame.draw.rect(s, (30, 24, 24), (26, 56, 76, 6))
    else:
        punkte = [(64 + 40 * math.sin(i * math.tau / 5), 62 - 40 * math.cos(i * math.tau / 5)) for i in range(5)]
        r = random.Random(77)
        for farbe, dicke in (((70, 4, 6), 7), ((196, 20, 18), 3)):
            pygame.draw.circle(s, farbe, (64, 62), 43, dicke)
            for i in range(5):
                pygame.draw.line(s, farbe, punkte[i], punkte[(i + 2) % 5], dicke)
        for x, y in punkte + [(48, 100), (80, 101)]:
            pygame.draw.line(s, (166, 14, 14), (x, y), (x, min(WTEX, y + r.randrange(8, 24))), 2)


def _glutstein(s, saat):
    """Episode 3: dieselbe Wand als verbranntes Gestein, durch dessen Risse Glut scheint."""
    s = s.copy()
    s.fill((205, 120, 100), special_flags=pygame.BLEND_RGB_MULT)
    r, b = random.Random(saat + 5), s.get_width()
    for _ in range(3):
        x, y = r.randrange(b), 0
        while y < b:
            nx, ny = x + r.randint(-b // 8, b // 8), y + r.randint(b // 16, b // 6)
            pygame.draw.line(s, (120, 30, 10), (x, y), (nx, ny), max(2, b // 21))
            pygame.draw.line(s, (255, 130, 40), (x, y), (nx, ny), max(1, b // 64))
            x, y = nx, ny
            if r.random() < 0.15:
                break
    return s


def wand(zelle, seite, dist, zelle_pos, hell=0, etage=0, deko=0, frame=0):
    """Texturflaeche (WTEX x WTEX, fertig gedaempft + gefogt) fuer eine Wand-Spalte.
    hell = Lichtstufe (0..10, siehe src/licht.py) — Waende nahe Lampen werden warm
    aufgehellht; Portale bleiben unbeeinflusst (Lesbarkeits-Marker).
    Step 15: deko = Sonderwand-Typ (wand_deko), frame = Monitor-Frame (0..2)."""
    x, y = zelle_pos
    if zelle in (karte.WAND, karte.GEHEIM):  # R6: Geheimwand = exakt die Wandtextur
        name = ("wand", wand_variant(x, y, etage))
    elif zelle == karte.RAMMEN:
        name = ("rammen", int(deko > 0))  # 1 = Aufzug: der behaelt in jeder Episode seine Warnstreifen
    elif zelle in (karte.TUER, karte.TUER_FREI) or zelle in karte.FARBTUER:
        name = ("tuer", 0)
    elif zelle in (karte.HOCH, karte.GEHEIMAUSGANG):
        name = ("hoch", int(zelle == karte.GEHEIMAUSGANG))
    elif zelle == karte.RUNTER:
        name = ("runter", 0)
    else:
        name = ("wand", 0)
    if zelle in (karte.HOCH, karte.RUNTER, karte.GEHEIMAUSGANG):
        hell = 0  # Portale bleiben Konstant-Marker
        deko = 0
    elif zelle not in (karte.WAND, karte.GEHEIM):
        deko = 0  # Saeulen/Tueren bleiben ruhig
    band = min(_BANDEN - 1, max(0, int(dist / FOG_ENDE * _BANDEN)))
    hell = (hell // 5) * 5  # 3 Glow-Stufen genuegen (Cache- und Speicher-Budget)
    seed = (x * 7 + y * 11) & 3
    dk = deko * 8 + (frame if deko == 3 else 0) + (seed if deko in (5, 6, 7) else 0)
    ep = karte.episode(etage)
    stil = ep[3] if ep and (name[0] == "wand" or name == ("rammen", 0)) else ""  # A = Fassade, G = Glutgestein
    key = (name, bool(seite), band, hell, dk, zelle if zelle >= karte.SCHALTER else 0, stil)
    if key not in _cache:
        saat = seed if deko in (5, 6, 7) else 0
        fertig = ("fertig", name, deko, frame, saat, stil)
        s = _wand_base_cache.get(fertig)
        if s is None:
            s = _wand_base(name, 0 if stil or deko in (3, 6, 7) else deko, frame, saat)  # die folgen nach dem Verfeinern
            if name[0] == "rammen" and stil:
                s = _pfeiler(stil)
            elif stil:
                s = pygame.transform.scale(s, (WTEX, WTEX))
                if stil == "A":
                    s = _fassade(name[1], deko)
                else:
                    s = _fleischwand() if name[1] == 2 and not deko else _glutstein(s, name[1])
                if stil == "G" and deko in (1, 3, 4, 7):
                    _glutschmuck(s, deko, frame)
                elif deko not in (0, 3, 7):  # der Schmuck der Station, auf die Mauer dieser Episode gelegt
                    leer = pygame.Surface((TEX, TEX), pygame.SRCALPHA)
                    s.blit(pygame.transform.scale(_decoriere(leer, deko, frame, saat), (WTEX, WTEX)), (0, 0))
            if name[0] not in ("hoch", "runter"):  # Portale bleiben flache Marker
                s = _veredeln(s, name[1] if name[0] == "wand" else 0)
                if not stil and name[0] in ("wand", "rammen", "tuer"):
                    s.blit(_patina(name[1] if name[0] == "wand" else 2), (0, 0))
                    if deko in (5, 6):
                        _blutspritzer(s, saat)
                if deko in (3, 7) and stil != "G":  # ueber dem Rost, damit sie lesbar bleiben
                    _wandbild(s, deko, frame, saat)
            _wand_base_cache[fertig] = s
        if zelle == karte.TUER or zelle in karte.FARBTUER:  # leuchtende Leisten zeigen den noetigen Schluessel
            s = s.copy()
            farbe = {karte.TUER: (240, 196, 40), karte.TUER_ROT: (230, 40, 30)}.get(zelle, (60, 110, 255))
            for x in (2, WTEX - 12):
                pygame.draw.rect(s, (16, 14, 14), (x, 14, 10, 90))
                for y in range(17, 100, 14):
                    pygame.draw.rect(s, farbe, (x + 2, y, 6, 10))
                    pygame.draw.rect(s, tuple(min(255, c + 90) for c in farbe), (x + 3, y + 1, 2, 4))
        if zelle == karte.SCHUSSSCHALTER:
            s = s.copy()
            _auge(s)
        if zelle in (karte.SCHALTER, karte.SCHALTER_AN):
            s = s.copy()
            _schalttafel(s, zelle == karte.SCHALTER_AN, stil)
        if seite and name[0] not in ("hoch", "runter"):  # die Schilder leuchten selbst
            s = _dunkeln(s)
        s = _erhellen(s, hell)
        if band >= 3:  # in der Ferne glaetten, sonst flimmert die feine Textur
            n = WTEX >> min(3, band - 1 >> 1)
            s = pygame.transform.scale(pygame.transform.smoothscale(s, (n, n)), (WTEX, WTEX))
        s = _nebeln(s, (band + 0.5) / _BANDEN * 0.85)
        _cache[key] = s
    return _cache[key]


# ---- Deckenlampe (Billboard an der Decke verankert): dimmes Waermelicht mit Kaefig
#      + Lichtkegel nach unten (Step 14: "Lichtsäule"), 6 Helligkeits-Varianten fürs Flackern
def _basis_lampe(glow):
    s = _flaeche(64, 56, alpha=True)
    for radius, alpha in ((19, 12), (13, 30), (8, 70)):  # gedimmtes Gluthalo
        pygame.draw.circle(s, (255, 214, 150, int(alpha * glow)), (32, 14), radius)
    for y in range(22, 56):  # Lichtkegel (breiter nach unten, Alpha faellt)
        t = (y - 22) / 34.0
        a = int(46 * (1.0 - t) ** 1.6 * glow)
        if a > 0:
            w = int(10 + t * 22)
            pygame.draw.line(s, (255, 220, 160, a), (32 - w // 2, y), (32 + w // 2, y))
    pygame.draw.rect(s, (58, 54, 50, 255), (30, 0, 4, 7))  # Hangaufhaengung bis zur Decke
    pygame.draw.rect(s, (48, 44, 40, 255), (14, 8, 36, 4), border_radius=2)  # Halter
    pygame.draw.rect(s, (255, 236, 190, 255), (18, 12, 28, 7), border_radius=3)  # Rohr
    pygame.draw.rect(s, (255, 208, 130, 255), (21, 14, 22, 3), border_radius=1)  # Heisskern
    for x in (22, 28, 34, 40, 46):  # Kaefigstabchen
        pygame.draw.line(s, (40, 36, 32, 255), (x, 11), (x, 20), 1)
    return s


def lampe_varianten():
    """6 Lampen-Sprites mit sinkender Glow-Stärke (Flackern, Step 14): 5 = voll hell."""
    if "lampen_var" not in _cache:
        _cache["lampen_var"] = [_basis_lampe(g) for g in (0.30, 0.45, 0.60, 0.75, 0.90, 1.0)]
    return _cache["lampen_var"]


def lampe():
    if "lampe" in _cache:
        return _cache["lampe"]
    _cache["lampe"] = lampe_varianten()[5]
    return _cache["lampe"]


# ---- Licht-geskalte Flaechen-Texturen (Step 14): pro Familie und Lichtstufe eine
# heller version (C-Speed per bytes.translate); Stufe 0 = Original (unverändert).
_flaichen_skaliert = None


def flaichen_skaliert():
    """([3 Boden][LEVELS], [3 Decke][LEVELS]) als RGB-Bytes — helle Stufen für Lichtpfützen."""
    global _flaichen_skaliert
    if _flaichen_skaliert is None:
        from src import licht  # lokal: vermeidet Import-Kreis beim Modulstart
        boden, decke = flaichen()
        tab = [bytes(range(256))]
        for stufe in range(1, licht.LEVELS):
            f = 1.0 + stufe * licht.STUFUNG
            tab.append(bytes(min(255, int(v * f)) for v in range(256)))
        _flaichen_skaliert = ([ [b.translate(t) for t in tab] for b in boden],
                              [ [d.translate(t) for t in tab] for d in decke])
        for frame in range(4):  # Animations-Frames gleich mitladen, sonst ruckelt der erste Bildwechsel
            tech_flacker(frame)
            for stufe in range(3):
                woge_metall(frame, stufe)
            for art in _FLUESSIG_FARBEN:
                fluessigkeit(art, frame)
    return _flaichen_skaliert


# Farben von der glimmenden Ader bis zur tiefen Flaeche: (Abstand 0..1, Farbe)
_FLUESSIG_FARBEN = {"saeure": ((0.0, (176, 244, 112)), (0.10, (92, 190, 64)), (0.40, (46, 124, 42)), (1.0, (16, 56, 22))),
                    "gluehend": ((0.0, (255, 226, 110)), (0.12, (244, 118, 24)), (0.35, (136, 34, 10)), (1.0, (34, 10, 8)))}


@functools.lru_cache(maxsize=None)
def _wallung(frame):
    """Abstand jedes Bildpunkts zur naechsten Ader (0..255). Zwei Rauschfelder und ihre Umkehrungen loesen sich
    ab: nach vier Bildern schliesst sich der Kreis ohne Sprung."""
    grob = ((8, 0.62), (16, 0.26), (64, 0.12))  # feiner zerfiele es in der Ferne zu Rauschen
    a, fest = _kachelrauschen(700 + frame % 2, grob), _kachelrauschen(702, grob)
    if frame >= 2:
        a = a.translate(bytes(range(255, -1, -1)))
    return bytes(map([min(255, abs(v - 255) * 5 // 2) for v in range(511)].__getitem__, map(operator.add, a, fest)))


def fluessigkeit(art, frame):
    """Animierter Saeure-/Lavaboden (4 Frames, kachelbar) als 512x512-RGB-Bytes wie flaichen_skaliert."""
    key = ("fluessig", art, frame)
    if key not in _cache:
        stufen, farben = _FLUESSIG_FARBEN[art], []
        for v in range(256):
            (t0, c0), (t1, c1) = next((a, b) for a, b in zip(stufen, stufen[1:]) if v / 255.0 <= b[0])
            farben.append([int(p + (q - p) * (v / 255.0 - t0) / (t1 - t0)) for p, q in zip(c0, c1)])
        out = bytearray(FTEX * FTEX * 3)
        for kanal in range(3):
            out[kanal::3] = _wallung(frame).translate(bytes(f[kanal] for f in farben))
        _cache[key] = bytes(out)
    return _cache[key]


# ---- R39: Umwelt-Animationen (Doom: animated flats) — wogende Metallflaeche und
# flackernde Tech-Panels: je 4 Frames, Engine waehlt per Zeit (deterministisch).

def _basis_woge_metall(frame):
    """Wogende Metallflaeche (R39): Metall-Boden-Optik (Plattenfugen, Nieten) plus
    diagonale Hitzeschoimmer-Baender, deren Lage pro Frame wandert (Periode 32 px,
    kachelbar: 512/32 = 16)."""
    s = _flaeche(FTEX, FTEX)
    s.fill((82, 80, 78))                        # Plattendruck-Grau wie der Metall-Boden
    for pos in (0, 256):                        # Plattenfugen (wie _basis_boden_metal, 2x)
        pygame.draw.line(s, (46, 44, 42), (pos, 0), (pos, FTEX), 4)
        pygame.draw.line(s, (108, 105, 102), (pos + 4, 0), (pos + 4, FTEX), 2)
        pygame.draw.line(s, (46, 44, 42), (0, pos), (FTEX, pos), 4)
        pygame.draw.line(s, (108, 105, 102), (0, pos + 4), (FTEX, pos + 4), 2)
    for nx in (16, 208, 272, 464):              # Nietenreihen (wie der Metall-Boden, 2x)
        for ny in (48, 256, 464):
            pygame.draw.circle(s, (52, 50, 48), (nx, ny), 8)
            pygame.draw.circle(s, (112, 108, 104), (nx - 2, ny - 2), 4)
    delta = frame * 8                           # Schoimmer wandert 8 px pro Frame
    for i in range(-FTEX, FTEX * 2, 32):
        x0 = i + delta
        pygame.draw.line(s, (95, 93, 91), (x0, 0), (x0 - FTEX, FTEX), 8)      # heller Kamm
        pygame.draw.line(s, (69, 67, 65), (x0 + 16, 0), (x0 + 16 - FTEX, FTEX), 5)
    s = _mikro(s, random.Random(611), anzahl_risse=10, anteil_specks=0.02, delta=4)
    return _feinschliff(s, 612)


def woge_metall(frame, stufe=0):
    """Wogende Metallflaeche (R39) als 512x512-RGB-Bytes; stufe 0..2 = Hellstufen
    fuer Lichtpfuetze-Antwort (wie flaichen_skaliert). Gecacht pro (frame, stufe)."""
    key = ("woge", frame, stufe)
    if key not in _cache:
        if not stufe:
            b = pygame.image.tobytes(_basis_woge_metall(frame), "RGB")
        else:
            b = woge_metall(frame)
            tab = bytes(min(255, int(v * (1.0 + stufe * 0.16))) for v in range(256))
            b = b.translate(tab)
        _cache[key] = b
    return _cache[key]


def _basis_tech_flacker(frame):
    """Flackerndes Tech-Panel (R39): dunkles Paneel mit Statusleuchten, Scanlinie und
    Datenbalken. Die 4 Frames flackern (Helligkeitskurve 0.75/1.0/0.9/0.55 — Frame 3
    ist der dunkle Einbruch); die Leuchten wandern pro Frame durch die Farben."""
    faktor = (0.75, 1.0, 0.9, 0.55)[frame % 4]

    def f(c):
        return tuple(min(255, int(v * faktor)) for v in c)

    s = _flaeche(FB, FB)
    s.fill(f((38, 40, 44)))                     # dunkles Gunmetal
    for qx in (0, 128):                         # 4 Paneelfelder mit Fugen
        for qy in (0, 128):
            pygame.draw.rect(s, f((46, 48, 52)), (qx + 5, qy + 5, 118, 118))
    leuchten = ((24, 24), (60, 24), (96, 24), (152, 24), (188, 24),
                (24, 152), (60, 152), (152, 152), (188, 152), (224, 152))
    farben = ((210, 60, 50), (80, 200, 90), (220, 180, 60))
    for i, (lx, ly) in enumerate(leuchten):
        pygame.draw.circle(s, f(farben[(i + frame) % 3]), (lx, ly), 4)
        pygame.draw.circle(s, f((255, 255, 255)), (lx - 1, ly - 1), 1)
    pygame.draw.rect(s, f((70, 120, 130)), (0, (frame * 64) % FB, FB, 6))   # Scanlinie
    for i, bh in enumerate((40, 70, 26, 90, 55, 34)):                        # Datenbalken
        pygame.draw.rect(s, f((58, 96, 104)), (160 + i * 14, 200 - bh, 8, bh))
    s = pygame.transform.scale(s, (FTEX, FTEX))
    s = _mikro(s, random.Random(621), anzahl_risse=8, anteil_specks=0.02, delta=4)
    return _feinschliff(s, 622)


def tech_flacker(frame):
    """Flackerndes Tech-Panel (R39) als 512x512-RGB-Bytes (Frame 0..3). Gecacht."""
    key = ("tech", frame)
    if key not in _cache:
        _cache[key] = pygame.image.tobytes(_basis_tech_flacker(frame), "RGB")
    return _cache[key]


# ---- Step 16: Props & Decals -------------------------------------------------
_prop_cache = {}
_dekal_cache = {}

# Bildschirmeinheiten (Höhe in Zellbrüchen) fuer die Billboard-Projektion im Renderer.
PROP_GROESSEN = {"kiste": 0.52, "fass": 0.58, "schutt": 0.30, "trommel": 0.46,
                 "fass_sprengend": 0.60, "schaedel": 0.34, "pfahl": 0.86, "haken": 0.80}


def vorladen():
    """Rostschichten und Dekostuecke kosten bis 30 ms je Bild und ruckelten sonst beim ersten Anblick."""
    for variante in range(4):
        _patina(variante)
    for art in PROP_GROESSEN:
        if art != "fass_sprengend":
            prop_sprite(art)
    for bild in range(4):
        fass_sprite((bild + 0.5) / 6.0)


def fass_sprite(zeit):
    """Das blubbernde Sprengfass zur Zeit zeit."""
    bild = int(zeit * 6.0) % 4
    if ("fass", bild) not in _prop_cache:
        _prop_cache["fass", bild] = _baue_fass_sprengend(bild)
    return _prop_cache["fass", bild]


def prop_sprite(art):
    """Deko-Prop als RGBA-Billboard (Doom-Look: dunkle Industrie-Optik), gecacht."""
    if art not in _prop_cache:
        _prop_cache[art] = {"kiste": _baue_kiste, "fass": _baue_fass,
                            "schutt": _baue_schutt, "trommel": _baue_trommel,
                            "schaedel": _baue_schaedel,
                            "pfahl": _baue_pfahl, "haken": _baue_haken}[art]()
    return _prop_cache[art]


def dekal_sprite(art, variant):
    """Floor-Decal (Blutpfuetze/Brandspur) als RGBA-Sprite, 3 Varianten pro Art, gecacht."""
    key = (art, variant)
    if key not in _dekal_cache:
        _dekal_cache[key] = _baue_dekal(art, variant)
    return _dekal_cache[key]


# ---- R24: Deko-Lichter (Fackeln an Waenden, Kristalle am Boden)
# Bildschirmeinheiten (Hoehe in Zellbruechen) fuer die Billboard-Projektion.
DEKO_GROESSEN = {"fackel": 0.42, "kristall": 0.30}


def fackel_varianten():
    """3 Fackel-Frames mit unterschiedlicher Flammenform (Flackern, deterministisch
    gezeichnet — kein RNG): Reihenfolge 0/1/2 waehlt der Renderer per Sine-Flicker."""
    if "fackel_var" not in _cache:
        _cache["fackel_var"] = [_baue_fackel(f) for f in (0, 1, 2)]
    return _cache["fackel_var"]


def fackel_sprite(frame=0):
    return fackel_varianten()[frame % 3]


def kristall_sprite(farbe=None):
    """Kristall-Split als RGBA-Billboard (gebackener Glow-Kern), gecacht.
    R31: farbe = Theme-Farbe der Etage (Töne werden abgeleitet); None = Original-Cyan."""
    key = "kristall" if farbe is None else ("kristall", tuple(farbe))
    if key not in _cache:
        _cache[key] = _baue_kristall(farbe)
    return _cache[key]


def _baue_fackel(frame):
    """R24 Fackel 24x48: Eisen-Halter, Holzchaft, dreilagige Flamme (3 Formen)."""
    b, h = 24, 48
    s = _flaeche(b, h, True)
    # Gluthalo hinter der Flamme
    for radius, alpha in ((11, 40), (7, 70)):
        pygame.draw.circle(s, (255, 170, 70, alpha), (12, 12), radius)
    # Schaft (Holz) + Eisen-Halterung
    pygame.draw.rect(s, (58, 44, 30), (10, 20, 5, 28), border_radius=2)   # Kontur
    pygame.draw.rect(s, (110, 74, 42), (11, 21, 3, 26), border_radius=1)  # Holz
    pygame.draw.line(s, (140, 98, 58), (12, 22), (12, 45), 1)             # Maserung
    pygame.draw.rect(s, (52, 50, 46), (8, 19, 9, 5), border_radius=1)     # Halter
    pygame.draw.rect(s, (86, 84, 78), (9, 20, 7, 2))                      # Halter-Glanz
    # Flamme: 3 Formen (dressiert, damit der Flicker-Wechsel nicht nervt)
    form = ((0, 14, 7), (-2, 11, 6), (2, 9, 5))[frame]  # (dx, hoehe, breite)
    fx, fh, fw = 12 + form[0], form[1], form[2]
    pygame.draw.ellipse(s, (232, 96, 26, 210), (fx - fw, 20 - fh, fw * 2, fh + 6))
    pygame.draw.ellipse(s, (255, 168, 60, 230), (fx - fw + 2, 22 - fh + 3, (fw - 2) * 2, fh))
    pygame.draw.ellipse(s, (255, 232, 150, 250), (fx - 2, 24 - fh + 6, 4, max(4, fh - 7)))
    return s


def _baue_kristall(farbe=None):
    """R24 Kristall 22x38: Split mit dunkler Kontur, hellem Kernfacetten-
    Streifen und gebackenem Glow; steht auf einem kleinen Sockel.
    R31: farbe=None -> klassisches Cyan (Originalpalette, pixel-identisch zum
    Altbestand); farbe=(r,g,b) -> Koerper in dieser Farbe, uebrige Toene per
    Linearmischung abgeleitet (Theme der Etage aus karte.THEMEN)."""
    if farbe is None:
        glow, kontur = (110, 220, 255), (36, 108, 160)
        koerper, kern, glanz = (86, 200, 244), (170, 236, 255), (210, 248, 255)
    else:
        def _misch(c, z, t):
            return tuple(max(0, min(255, int(round(c[i] + (z[i] - c[i]) * t)))) for i in range(3))

        koerper = tuple(int(c) for c in farbe)
        glow = _misch(koerper, (255, 255, 255), 0.25)
        kontur = _misch(koerper, (8, 10, 14), 0.55)
        kern = _misch(koerper, (255, 255, 255), 0.45)
        glanz = _misch(koerper, (255, 255, 255), 0.75)
    b, h = 22, 38
    s = _flaeche(b, h, True)
    for radius, alpha in ((10, 36), (6, 60)):  # Glow-Kern
        pygame.draw.circle(s, glow + (alpha,), (11, 18), radius)
    pygame.draw.polygon(s, kontur, [(11, 2), (19, 16), (16, 34), (6, 34), (3, 16)])  # Kontur
    pygame.draw.polygon(s, koerper, [(11, 4), (17, 16), (15, 32), (7, 32), (5, 16)])  # Koerper
    pygame.draw.polygon(s, kern, [(11, 6), (13, 17), (11, 30), (10, 30), (9, 17)])  # Kernfacette
    pygame.draw.line(s, glanz + (220,), (11, 8), (11, 28), 1)       # Glanzlinie
    pygame.draw.ellipse(s, (40, 44, 48), (5, 32, 12, 4))                  # Sockel
    return s


def _punktkorn(s, rnd, staerke=0.12):
    """Jeden deckenden Bildpunkt leicht heller oder dunkler machen, sonst wirken Flaechen wie Plastik."""
    for y in range(s.get_height()):
        for x in range(s.get_width()):
            c = s.get_at((x, y))
            if c[3]:
                k = rnd.uniform(1.0 - staerke, 1.0 + staerke)
                s.set_at((x, y), (*(min(255, int(v * k)) for v in c[:3]), c[3]))
    return s


def _baue_kiste():
    """Holzkiste von schraeg oben: Bretter mit Maserung, Rahmen, Strebe, Eisenwinkel, Schablonenschrift (Seed 41)."""
    s, rnd = _flaeche(88, 84, True), random.Random(41)
    pygame.draw.polygon(s, (148, 108, 64), [(12, 2), (76, 2), (85, 16), (3, 16)])  # Deckel
    for x0, x1 in ((25, 20), (38, 36), (51, 53), (63, 69)):
        pygame.draw.line(s, (84, 58, 34), (x0, 2), (x1, 16))
    pygame.draw.rect(s, (104, 72, 42), (3, 16, 82, 66))
    for i in range(5):  # Bretter
        y = 17 + i * 13
        ton = rnd.randrange(-10, 10)
        pygame.draw.rect(s, (110 + ton, 77 + ton, 45 + ton), (3, y, 82, 12))
        pygame.draw.line(s, (140 + ton, 101 + ton, 61 + ton), (3, y), (84, y))
        pygame.draw.line(s, (46, 31, 18), (3, y + 12), (84, y + 12))
        for _ in range(7):  # Maserung
            x, yy = rnd.randrange(6, 66), y + rnd.randrange(2, 11)
            pygame.draw.line(s, (86 + ton, 59 + ton, 34 + ton), (x, yy), (x + rnd.randrange(6, 18), yy))
    for a, b in (((10, 76), (78, 22)),):  # Strebe mit Schlagschatten
        pygame.draw.line(s, (48, 32, 19), (a[0], a[1] + 4), (b[0], b[1] + 4), 9)
        pygame.draw.line(s, (128, 91, 54), a, b, 9)
        pygame.draw.line(s, (156, 114, 70), (a[0], a[1] - 4), (b[0], b[1] - 4))
    for x in (3, 76):  # Rahmen
        pygame.draw.rect(s, (124, 87, 51), (x, 16, 9, 66))
        pygame.draw.line(s, (154, 113, 69), (x, 16), (x, 81))
        pygame.draw.line(s, (52, 35, 20), (x + 8, 16), (x + 8, 81))
    for y in (16, 73):
        pygame.draw.rect(s, (124, 87, 51), (3, y, 82, 9))
        pygame.draw.line(s, (158, 117, 72), (3, y), (84, y))
        pygame.draw.line(s, (52, 35, 20), (3, y + 8), (84, y + 8))
    for x in (3, 73):  # Eisenwinkel mit Nieten
        for y in (16, 70):
            pygame.draw.rect(s, (70, 70, 72), (x, y, 12, 12))
            pygame.draw.rect(s, (112, 112, 112), (x, y, 12, 2))
            pygame.draw.rect(s, (156, 154, 148), (x + 5, y + 5, 2, 2))
    return _punktkorn(s, rnd)


def _stahlfass(rnd, farbe, band):
    """Fass 68x100: runder Mantel mit drei Reifen, Licht von links; band(x, y) liefert die Farbe des Streifens."""
    b, h = 68, 100
    s = _flaeche(b, h, True)
    for x in range(5, b - 5):
        u = (x - b / 2) / (b / 2 - 5)
        licht = 0.35 + 0.75 * max(0.0, 1.0 - abs(u + 0.35) * 0.85)
        bogen = int(7 * math.sqrt(max(0.0, 1.0 - u * u)))
        for y in range(18, h - 9 + bogen):
            grund = band(x, y) if 50 <= y - bogen < 70 else farbe
            k = licht * rnd.uniform(0.92, 1.04)
            s.set_at((x, y), (*(min(255, int(c * k)) for c in grund), 255))
        for y in (32, 44, 74):  # Reifen
            for i, k in enumerate((1.5, 1.15, 0.8, 0.45)):
                s.set_at((x, y + bogen + i), (*(min(255, int(c * k * licht)) for c in farbe), 255))
    return s


def _baue_fass():
    """Harmloses, verrostetes rotes Fass mit geschlossenem Deckel (Seed 57)."""
    rnd = random.Random(57)
    s = _stahlfass(rnd, (150, 62, 40), lambda x, y: (176, 160, 128))
    for _ in range(26):  # Rostfladen, nach unten auslaufend
        x, y, r = rnd.randrange(9, 58), rnd.randrange(30, 92), rnd.randrange(1, 4)
        for i in range(r * 3):
            q = (x + rnd.randrange(-r, r + 1), y + rnd.randrange(-r, r * 2 + 1))
            if 0 <= q[1] < 100 and s.get_at(q)[3]:
                c = s.get_at(q)
                s.set_at(q, (int(c[0] * 0.62), int(c[1] * 0.5), int(c[2] * 0.42), 255))
    pygame.draw.ellipse(s, (92, 38, 26), (4, 10, 60, 18))
    pygame.draw.ellipse(s, (128, 54, 36), (8, 12, 52, 13))
    pygame.draw.ellipse(s, (188, 92, 62), (4, 10, 60, 18), 2)
    pygame.draw.circle(s, (62, 58, 56), (46, 18), 4)  # Spund
    pygame.draw.circle(s, (140, 136, 130), (45, 17), 2)
    return s


def _baue_fass_sprengend(bild=0):
    """R16: Explosives Fass (Doom-Klassiker): graues Stahlfass mit Warnband, in dem gruener Schleim blubbert
    (vier Bilder). Seed 91."""
    b = 68
    s = _stahlfass(random.Random(91), (112, 118, 112), lambda x, y: (224, 184, 36) if (x + y) // 8 % 2 else (34, 32, 30))
    pygame.draw.ellipse(s, (62, 66, 64), (4, 10, b - 8, 18))  # Rand, darin der Schleim
    pygame.draw.ellipse(s, (150, 156, 150), (4, 10, b - 8, 18), 2)
    pygame.draw.ellipse(s, (22, 92, 24), (9, 13, b - 18, 12))
    pygame.draw.ellipse(s, (60, 190, 44), (12, 15, b - 24, 8))
    for i in range(5):  # Blasen steigen auf, platzen und fangen von vorn an
        takt = (bild + i * 3) % 4
        x, y = 18 + i * 8, 18 + i * 5 % 3 * 2 - takt * 2
        if takt < 3:
            pygame.draw.circle(s, (28, 120, 28), (x, y), 3 + takt)
            pygame.draw.circle(s, (120, 240, 84), (x, y), 2 + takt)
            s.set_at((x - 1, y - 1), (236, 255, 214, 255))
        else:
            for dx, dy in ((-5, -1), (5, -1), (-2, -5), (3, -4)):
                pygame.draw.circle(s, (120, 240, 84), (x + dx, y + dy), 1)
    for x, lang in ((17, 22), (24, 9), (44, 30), (52, 13)):  # uebergelaufen
        pygame.draw.line(s, (34, 128, 30), (x, 24), (x, 26 + lang), 4)
        pygame.draw.line(s, (108, 226, 74), (x - 1, 24), (x - 1, 24 + lang), 2)
        pygame.draw.circle(s, (60, 180, 46), (x, 27 + lang), 3)
    return s


def _baue_schutt():
    """Haufen aus Betonbrocken mit gebogenem Bewehrungsstahl und Staub (Seed 83)."""
    s, rnd = _flaeche(104, 44, True), random.Random(83)
    pygame.draw.ellipse(s, (44, 42, 40, 150), (0, 32, 104, 12))
    for (x0, y0), (x1, y1), (x2, y2) in (((30, 30), (22, 12), (10, 5)), ((58, 26), (66, 8), (80, 2)), ((74, 32), (90, 20), (98, 18))):
        for versatz, farbe in ((1, (58, 32, 20)), (0, (138, 80, 48))):  # Stahl
            pygame.draw.lines(s, farbe, False, [(x0, y0 + versatz), (x1, y1 + versatz), (x2, y2 + versatz)], 2)
    for x, y, r in ((18, 33, 9), (86, 34, 9), (36, 27, 13), (68, 27, 14), (52, 20, 15), (28, 36, 8), (76, 37, 7), (51, 35, 10), (8, 39, 4), (97, 39, 4)):
        ecken = [(x + math.cos(i * 1.05 + r) * r * rnd.uniform(0.75, 1.1), y + math.sin(i * 1.05 + r) * r * rnd.uniform(0.6, 0.85)) for i in range(6)]
        pygame.draw.polygon(s, (74, 72, 70), ecken)
        pygame.draw.polygon(s, (118, 115, 110), [(u - 1, min(v, y + r * 0.2) - 1) for u, v in ecken])  # Oberseite im Licht
        pygame.draw.polygon(s, (150, 146, 138), [(x + (u - x) * 0.6 - 1, y - r * 0.25 + (v - y) * 0.3) for u, v in ecken])
        pygame.draw.polygon(s, (38, 36, 35), ecken, 1)
    return _punktkorn(s, rnd, 0.16)


def _totenkopf(s, x, y, r):
    from src.gegner import KNOCHEN, _glied  # erst hier: gegner laedt vor den Texturen
    _glied(s, (x - 1, y), (x + 1, y), r, r, KNOCHEN)
    pygame.draw.rect(s, KNOCHEN, (x - r * 0.5, y + r * 0.6, r, r * 0.7))
    for d in (-1, 1):
        pygame.draw.circle(s, (26, 10, 10), (x + d * r * 0.42, y + r * 0.1), max(1, r * 0.3))
    for i in (-1, 0, 1):
        pygame.draw.line(s, (60, 34, 26), (x + i * r * 0.3, y + r * 0.75), (x + i * r * 0.3, y + r * 1.2), 1)


def _baue_schaedel():
    """Haufen aus Schaedeln und Knochen in einer Blutlache."""
    s = _flaeche(72, 48, True)
    pygame.draw.ellipse(s, (70, 8, 10), (0, 30, 72, 18))
    pygame.draw.ellipse(s, (112, 14, 14), (6, 33, 58, 12))
    for a, b in (((4, 40), (24, 34)), ((48, 34), (68, 41)), ((30, 44), (52, 40))):
        pygame.draw.line(s, (206, 190, 156), a, b, 4)
        pygame.draw.circle(s, (226, 212, 180), a, 3)
        pygame.draw.circle(s, (226, 212, 180), b, 3)
    for x, y, r in ((22, 30, 9), (50, 30, 9), (36, 32, 10), (29, 17, 8), (44, 16, 8), (37, 8, 7)):
        _totenkopf(s, x, y, r)
    return s


def _baue_pfahl():
    """Blutiger Holzpfahl, darauf ein aufgespiesster Rumpf."""
    from src.gegner import ROH, _blutig, _glied, _wunde
    s = _flaeche(96, 128, True)
    pygame.draw.ellipse(s, (70, 8, 10), (18, 112, 60, 15))
    pygame.draw.ellipse(s, (120, 16, 14), (28, 115, 40, 9))
    pygame.draw.polygon(s, (74, 50, 32), [(43, 120), (53, 120), (51, 4), (48, 0), (45, 4)])
    pygame.draw.line(s, (112, 80, 52), (46, 6), (45, 118), 2)
    haut = (150, 122, 98)
    _glied(s, (48, 78), (48, 48), 13, 16, haut)
    for d in (-1, 1):
        _glied(s, (48 + d * 16, 44), (48 + d * 24, 66), 6, 5, haut)
        _glied(s, (48 + d * 24, 66), (48 + d * 21, 88), 5, 3, haut if d < 0 else ROH)
        _glied(s, (48 + d * 7, 84), (48 + d * 9, 96), 7, 4, ROH)  # Beinstuempfe
    _wunde(s, "rippen")
    _wunde(s, "darm")
    _totenkopf(s, 50, 24, 11)
    pygame.draw.polygon(s, (74, 50, 32), [(47, 14), (53, 14), (50, 0)])  # Spitze tritt oben aus
    pygame.draw.line(s, (140, 18, 16), (50, 4), (50, 16), 2)
    _blutig(s, "pfahl", 26)
    s.fill((138, 142, 134), special_flags=pygame.BLEND_RGB_MULT)  # aschfahl, sonst haelt man ihn fuer einen Gegner
    return s


def _baue_haken():
    """Kopfueber an Kette und Fleischerhaken: gehaeuteter Leib, tropft."""
    from src.gegner import ROH, ROH_DUNKEL, _blutig, _glied
    s = _flaeche(80, 128, True)
    for y in range(0, 26, 6):
        pygame.draw.ellipse(s, (104, 108, 116), (37 + y // 6 % 2, y, 6, 8), 2)
    pygame.draw.arc(s, (140, 144, 150), (32, 20, 16, 16), 2.8, 6.4, 3)
    muskel = (166, 58, 50)
    for d in (-1, 1):
        _glied(s, (40 + d * 3, 32), (40 + d * 8, 58), 4, 7, muskel)
        _glied(s, (40 + d * 15, 88), (40 + d * 20, 106), 5, 4, muskel)
        _glied(s, (40 + d * 20, 106), (40 + d * 16, 122), 4, 2, ROH)
    _glied(s, (40, 62), (40, 86), 12, 15, muskel)
    pygame.draw.ellipse(s, ROH_DUNKEL, (31, 60, 18, 30))
    for i in range(4):
        pygame.draw.line(s, (226, 212, 180), (32, 66 + i * 6), (48, 64 + i * 6), 2)
    kopf = _flaeche(24, 24, True)
    _totenkopf(kopf, 12, 10, 8)
    s.blit(pygame.transform.flip(kopf, False, True), (28, 94))
    _blutig(s, "haken", 26)
    s.fill((178, 160, 156), special_flags=pygame.BLEND_RGB_MULT)
    return s


def _baue_trommel():
    """Kabeltrommel: zwei Bretterscheiben, dazwischen das aufgewickelte Kabel, dessen Ende am Boden liegt (Seed 67)."""
    s, rnd = _flaeche(88, 88, True), random.Random(67)
    def scheibe(x):
        pygame.draw.ellipse(s, (50, 34, 20), (x, 8, 34, 74))
        pygame.draw.ellipse(s, (122, 86, 51), (x + 2, 10, 29, 70))
        for i in range(1, 5):  # Bretter
            hoehe = int(35 * math.sqrt(1.0 - ((i - 2.5) / 2.7) ** 2))
            pygame.draw.line(s, (70, 48, 28), (x + 2 + i * 6, 45 - hoehe), (x + 2 + i * 6, 45 + hoehe))
        pygame.draw.ellipse(s, (164, 122, 76), (x + 2, 10, 29, 70), 1)
    scheibe(4)
    for x in range(20, 66):  # Wicklungen, jede vier Bildpunkte breit und rund
        k = (0.55, 1.0, 1.35, 0.8)[x % 4]
        bogen = int(27 * math.sqrt(max(0.0, 1.0 - ((x - 20) / 90) ** 2)))
        for y in range(45 - bogen, 45 + bogen):
            hell = k * (1.25 - abs(y - 30) / 45)
            s.set_at((x, y), (*(max(0, min(255, int(c * hell))) for c in (62, 62, 72)), 255))
    scheibe(50)
    pygame.draw.ellipse(s, (58, 40, 24), (59, 33, 16, 24))
    pygame.draw.ellipse(s, (20, 16, 14), (62, 37, 10, 16))
    for v, farbe, dicke in ((0, (22, 22, 26), 5), (-1, (84, 84, 96), 2)):
        pygame.draw.lines(s, farbe, False, [(34, 68 + v), (32, 78 + v), (22, 84 + v), (8, 82 + v)], dicke)
    return _punktkorn(s, rnd)


def _baue_dekal(art, variant):
    """Decal-Sprites: 'blut' = unregmaessige Pfuetze mit Spritzer-Kranz und frischer
    Mitte; 'brand' = verkohlte Asche mit Rauch-Schoerben; 'blut_wand' (R15) =
    senkrechter Blutspritzer mit Tropfspuren fuer Wandflaechen. Seeds aus art+variant."""
    oel, art = art.startswith("oel"), art.replace("oel", "blut")  # Maschinen: dieselben Formen in Schwarz
    farben = ((14, 12, 14, 185), (24, 21, 24, 200), (52, 48, 56, 210)) if oel else ((58, 12, 10, 185), (88, 16, 13, 200), (128, 24, 18, 210))
    hoehe = 40 if art == "blut_wand" else 32
    s = _flaeche(32, hoehe, True)
    seed_off = {"blut": 0, "brand": 7, "blut_wand": 19}.get(art, 7)
    rnd = random.Random(101 + variant * 37 + seed_off)
    dunkel, mittel, frisch = farben
    if art == "blut":
        for _ in range(4):  # Hauptlappen (ueberlappend, unregmaessig)
            ex, ey = rnd.randrange(7, 25), rnd.randrange(9, 23)
            rw, rh = rnd.randrange(7, 13), rnd.randrange(4, 8)
            pygame.draw.ellipse(s, mittel, (ex - rw // 2, ey - rh // 2, rw, rh))
        for i in range(8):  # Spritzer-Kranz
            x, y = rnd.randrange(2, 30), rnd.randrange(2, 30)
            pygame.draw.circle(s, dunkel if i % 2 else frisch, (x, y), rnd.choice((1, 1, 2)))
        pygame.draw.ellipse(s, frisch, (12, 13, 9, 6))  # frische Mitte
    elif art == "blut_wand":
        for _ in range(5):  # Hauptmasse: senkrechter, unregmaessiger Klecks
            ex, ey = rnd.randrange(9, 23), rnd.randrange(5, 28)
            rw, rh = rnd.randrange(6, 12), rnd.randrange(5, 10)
            pygame.draw.ellipse(s, mittel, (ex - rw // 2, ey - rh // 2, rw, rh))
        for _ in range(4):  # Tropfspuren nach unten
            x = rnd.randrange(7, 25)
            y0 = rnd.randrange(14, 26)
            pygame.draw.line(s, dunkel, (x, y0),
                             (x + rnd.randrange(-1, 2), y0 + rnd.randrange(6, 13)), 2)
        for i in range(10):  # Spritzer-Kranz
            x, y = rnd.randrange(2, 30), rnd.randrange(2, 34)
            pygame.draw.circle(s, dunkel if i % 2 else frisch, (x, y), rnd.choice((1, 1, 2)))
        pygame.draw.ellipse(s, frisch, (12, 9, 8, 7))  # frische Mitte (oben)
    else:
        for i in range(5):  # Asche-Flecken (nach hinten dunkler)
            ex, ey = rnd.randrange(9, 23), rnd.randrange(9, 23)
            pygame.draw.circle(s, (26, 23, 21, 150 - i * 20), (ex, ey), rnd.randrange(6, 11))
        for _ in range(6):  # Rauch-Schoerben
            x0, y0 = rnd.randrange(7, 25), rnd.randrange(7, 25)
            pygame.draw.line(s, (32, 29, 26, 115), (x0, y0),
                             (x0 + rnd.randrange(-7, 8), y0 + rnd.randrange(-7, 8)), 2)
        pygame.draw.circle(s, (15, 13, 12, 190), (16, 16), 6)  # verkohlte Mitte
    return s

_mechanik_cache = {}


def presse_sprite(hub):
    """Quetschpresse: Stahlstempel an der Decke, so lang wie der Hub (Teil einer Zelle)."""
    if hub not in _mechanik_cache:
        h = max(4, int(96 * hub))
        s = pygame.Surface((90, h), pygame.SRCALPHA)
        s.fill((74, 76, 84), (24, 0, 42, h))
        for x in (30, 44, 58):
            s.fill((122, 128, 138), (x, 0, 3, h))
        kopf = min(h, 22)
        s.fill((58, 56, 58), (0, h - kopf, 90, kopf))
        for x in range(-10, 90, 20):
            pygame.draw.polygon(s, (214, 170, 40), [(x, h - 4), (x + 10, h - 4), (x + 20, h - kopf + 3), (x + 10, h - kopf + 3)])
        s.fill((130, 20, 16), (0, h - 3, 90, 3))
        _mechanik_cache[hub] = s
    return _mechanik_cache[hub]


def teleporter_sprite(frame):
    """Lichtsaeule ueber einem Bodenring; vier Bilder laufen aufwaerts."""
    key = ("tele", frame)
    if key not in _mechanik_cache:
        s = pygame.Surface((96, 128), pygame.SRCALPHA)
        for i in range(6):
            y = 112 - (i * 18 + frame * 5) % 110
            a = int(190 * y / 112)
            pygame.draw.ellipse(s, (90, 255, 150, a), (14, y, 68, 14), 3)
        pygame.draw.ellipse(s, (30, 120, 60, 120), (6, 108, 84, 20))
        pygame.draw.ellipse(s, (160, 255, 190, 255), (6, 108, 84, 20), 4)
        _mechanik_cache[key] = s
    return _mechanik_cache[key]


HIMMEL_B, HIMMEL_H = 2048, 128


def _wolken(saat, felder, ab, spanne):
    """Nahtlos umlaufendes Wolkenfeld als weisse Flaeche mit Deckkraft; ab = Schwelle, darunter ist klarer Himmel."""
    r = random.Random(saat)
    summe = pygame.Surface((HIMMEL_B, HIMMEL_H))
    for i in range(4):
        b, h = felder[0] << i, felder[1] << i
        stueck = pygame.image.frombuffer(bytes(v >> i + 1 for v in r.randbytes(b * h) for _ in range(3)), (b, h), "RGB")
        drei = pygame.Surface((3 * b, h))  # dreimal nebeneinander, die Mitte hat keine Naht
        for k in range(3):
            drei.blit(stueck, (k * b, 0))
        gross = pygame.transform.smoothscale(drei, (3 * HIMMEL_B, HIMMEL_H))
        summe.blit(gross, (0, 0), (HIMMEL_B, 0, HIMMEL_B, HIMMEL_H), special_flags=pygame.BLEND_RGB_ADD)
    kurve = bytes(min(255, max(0, (v - ab) * 255 // spanne)) for v in range(256))
    punkte = bytearray(b"\xff" * (4 * HIMMEL_B * HIMMEL_H))
    punkte[3::4] = pygame.image.tobytes(summe, "RGB")[::3].translate(kurve)
    return pygame.image.frombuffer(bytes(punkte), (HIMMEL_B, HIMMEL_H), "RGBA")


def himmel(etage):
    """Rundum-Himmel, rechts um einen halben Umlauf wiederholt (nahtlose Ausschnitte): Glutverlauf, Sonne im Dunst,
    von unten beleuchtete Wolken, zwei Bergketten, in Episode 2 davor eine zerschossene Stadt (eigene Zeichnung)."""
    art = 4 if etage >= karte.EPISODE3 else etage % 4
    stadt = karte.EPISODE2 <= etage < karte.EPISODE3
    key = ("himmel", art, stadt)
    if key not in _mechanik_cache:
        oben, unten = (((38, 14, 20), (176, 74, 38)), ((20, 22, 40), (120, 96, 110)),
                       ((30, 10, 12), (190, 52, 30)), ((24, 26, 22), (138, 120, 66)), ((16, 2, 4), (232, 84, 18)))[art]
        b, h = HIMMEL_B, HIMMEL_H
        s = pygame.Surface((b, h))
        for y in range(h):
            t = (y / (h - 1)) ** 1.5
            s.fill(tuple(int(p + (q - p) * t) for p, q in zip(oben, unten)), (0, y, b, 1))
        sonne = pygame.Surface((36, 12))  # winzig gezeichnet, weich vergroessert: Lichthof ohne Rechnerei
        for i in range(1, 9):
            pygame.draw.ellipse(sonne, tuple(c * i // 12 for c in unten), (2 * i, 1 + i, 36 - 4 * i, 24 - 2 * i))
        s.blit(pygame.transform.smoothscale(sonne, (700, 110)), (420, h - 110), special_flags=pygame.BLEND_RGB_ADD)
        for saat, felder, ab, spanne, tief in ((3, (5, 3), 128, 70, 0.75), (8, (9, 9), 138, 50, 1.0)):
            maske = _wolken(saat + art, felder, ab, spanne)
            for x in range(200):  # zur Naht hin loesen sich die Wolken auf
                for rand in (x, b - 1 - x):
                    maske.fill((255, 255, 255, x * 255 // 200), (rand, 0, 1, h), special_flags=pygame.BLEND_RGBA_MULT)
            for farbe, dy in ((tuple(min(255, int(c * 1.15) + 24) for c in unten), 2),
                              (tuple(int(p * 0.55 + q * 0.32 * tief) for p, q in zip(oben, unten)), -1)):
                schicht = maske.copy()
                schicht.fill((*farbe, 215), special_flags=pygame.BLEND_RGBA_MULT)
                s.blit(schicht, (0, dy))
        welle = lambda x, *teile: sum(a * math.sin(x * 2 * math.pi * k / b + p) for a, k, p in teile)
        fern, nah = tuple(int(c * 0.42) for c in unten), tuple(int(c * 0.13) for c in unten)
        for x in range(b):  # ganze Perioden: der Rundblick hat keine Naht
            berg = int(24 + welle(x, (8, 3, 1.0), (5, 11, 0.4), (3, 27, 2.2), (2, 61, 0.9), (1, 139, 0.3)))
            s.fill(fern, (x, h - berg, 1, berg))
            vorn = int(11 + welle(x, (4, 7, 3.0), (3, 19, 1.4), (2, 47, 0.2), (1, 163, 1.1)))
            s.fill(nah, (x, h - vorn, 1, vorn))
        r, x = random.Random(art), 0
        while stadt and x < b - 40:
            breit, hoch = r.randrange(16, 40), r.choice((16, 20, 26, 26, 34, 46))
            s.fill(nah, (x, h - hoch, breit, hoch))
            for i in range(0, breit, 4):  # weggeschossenes Dach
                s.fill(nah, (x + i, h - hoch - r.randrange(0, 7), 4, 8))
            for u in range(x + 3, x + breit - 3, 5):
                for v in range(h - hoch + 5, h - 8, 6):
                    if r.random() < 0.16:
                        s.fill(tuple(min(255, c + 40) for c in unten), (u, v, 2, 3))
            x += breit + r.choice((0, 0, 3, 14))
        rund = pygame.Surface((b + b // 2, h))
        rund.blit(s, (0, 0))
        rund.blit(s, (b, 0))
        _mechanik_cache[key] = rund
    return _mechanik_cache[key]
