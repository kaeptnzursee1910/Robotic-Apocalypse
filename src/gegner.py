"""Gegner-Roboter fuer Robofight: prozedurale Sprites (Doom-Look: dunkle Rüstung, glühend rote
Augen, Ruß und Blutspritzer), Sichtlinie-Verfolgung, Schuss mit rotem Laser-Tracer (der
Renderer zeichnet ihn). Zeit läuft ausschließlich aus dt.

Werte: leicht 50 HP/8 Schaden, schwer 100/10, Boss 800/10 (Intervalle fallen beim Boss mit sinkender HP),
raser 30 HP/kein Fernkampf (R5: stuernt und detosiert im Nahkampf — Splash in Spiel._raser_explosion).
Etagen-Skalierung: pro Etage +6 % HP und +3 % Schaden (hohe Etagen sind zaher und schaerfer).
"""
import functools
import math
import random

import pygame

from src import karte, sound

_klangwuerfel = random.Random(7)  # eigener Wuerfel: Ton darf den Spielverlauf nicht veraendern

EINGEN = {
    "leicht": {"hp": 50, "schaden": 8, "interval": 1.2, "sicht": 9.0, "tempo": 1.3, "groesse": 0.95},
    "schwer": {"hp": 100, "schaden": 10, "interval": 1.4, "sicht": 10.0, "tempo": 1.0, "groesse": 1.15},
    "boss": {"hp": 800, "schaden": 10, "interval": 1.35, "sicht": 14.0, "tempo": 1.1, "groesse": 1.55},
    # R5 "Raser" (Doom: Lost-Soul-Anmutung): kaum HP, schnellstes Tempo, kein Fernkampf —
    # stuermt bei Sichtkontakt geradlinig und detosiert bei RASER_TREFFER_DIST.
    "raser": {"hp": 30, "schaden": 0, "interval": 99.0, "sicht": 10.0, "tempo": 2.1, "groesse": 0.9},
    # R14 "Mini-Boss" (Etage 2-5): groessere/schnellere/panzertere Variante
    # bestehender Typen — mit Projektil-Angriff (interval < 99). Zwischen
    # schwer und boss, damit der Autopilot (K5/K8) die Etagen noch schafft.
    "mini": {"hp": 170, "schaden": 12, "interval": 1.1, "sicht": 11.0, "tempo": 1.45, "groesse": 1.35},
    # R29 "Tuermer": stationaeres Geschuetz — hohe HP + Schild (erST der Schild
    # laeuft leer, HP wird danach verwundbar), langsame geradlinige Projektile,
    # KEINE Bewegung. Nur Etagen 4-8 (Indizes 3-7) — siehe karte._tuermer_platzieren.
    "tuermer": {"hp": 120, "schaden": 12, "interval": 2.4, "sicht": 11.0, "tempo": 0.0,
                "groesse": 1.05, "schild": 80},
    # R30 "Hexer": Beschwörer auf Etagen 5-8 — teleportiert zu Zellen mit
    # Sichtlinie zum Spieler und beschwoert 2-3 Daeemonen (Cap 3 pro Hexer).
    # KEIN eigener Fernkampf (schaden 0), tempo 0.0 (steht still, teleportiert).
    "hexer": {"hp": 90, "schaden": 0, "interval": 99.0, "sicht": 11.0, "tempo": 0.0,
              "groesse": 1.0, "teleport_cd": 6.0},
    # R30 "Daemon": kleine Beschwörung des Hexers — Raser-Variante mit weniger
    # HP, dafuer schneller; stuermt geradlinig und detosiert (Raser-KI geteilt).
    "daemon": {"hp": 20, "schaden": 0, "interval": 99.0, "sicht": 10.0, "tempo": 2.3,
               "groesse": 0.7},
    # Doom-Rollen: Schuetze (Shotgun Guy: Hitscan, laesst Munition fallen) und
    # Beisser (Pinky: zaeh, schnell, nur Nahkampf).
    "schuetze": {"hp": 30, "schaden": 4, "interval": 1.5, "sicht": 10.0, "tempo": 1.1, "groesse": 0.9},
    "beisser": {"hp": 120, "schaden": 0, "interval": 0.8, "sicht": 10.0, "tempo": 2.1, "groesse": 1.0},
    # Kanonier (Dauerfeuer, solange er sieht), Raketer (Zielsuchraketen + Faust), Brenner (Doppelsalven),
    # Heiler (erweckt Gefallene, Flammenangriff mit Vorwarnung: Deckung suchen!)
    "kanonier": {"hp": 70, "schaden": 4, "interval": 0.2, "sicht": 11.0, "tempo": 1.0, "groesse": 0.95},
    "raketer": {"hp": 160, "schaden": 12, "interval": 2.2, "sicht": 12.0, "tempo": 1.7, "groesse": 1.15},
    "brenner": {"hp": 260, "schaden": 9, "interval": 2.2, "sicht": 11.0, "tempo": 0.8, "groesse": 1.3,
                "salve": 3, "takt": 0.55},
    "heiler": {"hp": 180, "schaden": 18, "interval": 3.0, "sicht": 12.0, "tempo": 2.2, "groesse": 1.1},
    # Schweber: fliegt ueber Podeste und Gruben hinweg, spuckt aus der Ferne, beisst aus der Naehe
    "schweber": {"hp": 160, "schaden": 10, "interval": 1.7, "sicht": 12.0, "tempo": 1.2, "groesse": 1.2},
    # Spinne (Arachnotron): Salven aus Plasmakugeln, dazwischen laeuft sie. Seitlich ausweichen!
    "spinne": {"hp": 220, "schaden": 5, "interval": 1.6, "sicht": 12.0, "tempo": 1.2, "groesse": 1.35,
               "salve": 8, "takt": 0.18},
    # Mutterspinne (Spider Mastermind): Endgegner der Episode 3, lange Schrotsalven ohne Flugzeit. Nur Deckung hilft
    "mutter": {"hp": 800, "schaden": 4, "interval": 1.9, "sicht": 14.0, "tempo": 1.3, "groesse": 1.75,
               "salve": 12, "takt": 0.13},
    # Brutschweber (Pain Elemental): schiesst nicht, spuckt Raser aus; beim Tod entweichen die letzten
    "brutschweber": {"hp": 190, "schaden": 0, "interval": 3.6, "sicht": 12.0, "tempo": 1.0, "groesse": 1.25},
    # Ritter und Baron (Hell Knight/Baron of Hell): zaeh, eine schnelle Saeurekugel, vernichtender Prankenhieb
    "ritter": {"hp": 210, "schaden": 16, "interval": 1.8, "sicht": 12.0, "tempo": 1.3, "groesse": 1.25},
    "baron": {"hp": 420, "schaden": 16, "interval": 1.8, "sicht": 12.0, "tempo": 1.3, "groesse": 1.4},
    # Turmhirn (Icon of Sin): greift nie selbst an, setzt aber laufend neue Gegner in die Halle
    "kern": {"hp": 400, "schaden": 0, "interval": 4.5, "sicht": 40.0, "tempo": 0.0, "groesse": 2.2},
}
# Doom kennt keine zaeher werdenden Karten: In den Episoden hat jede Art ueberall dieselben Punkte, weitgehend die des Vorbilds.
# Die Endgegner sind kuerzer gehalten.
HP_EPISODEN = {"schuetze": 30, "leicht": 60, "kanonier": 70, "raser": 70, "schwer": 140, "beisser": 150, "raketer": 300,
               "schweber": 400, "brutschweber": 400, "spinne": 500, "ritter": 500, "heiler": 500, "brenner": 600, "baron": 1000,
               "mini": 340, "tuermer": 180, "hexer": 150, "daemon": 30, "boss": 1700, "mutter": 2200, "kern": 900}


def lebenspunkte(typ, etage):
    """Im Turm werden die Gegner nach oben hin zaeher."""
    return HP_EPISODEN[typ] if etage >= karte.EPISODE2 else int(EINGEN[typ]["hp"] * (1.0 + 0.06 * etage))


def wucht(etage):
    """Schadensfaktor: waechst im Turm mit der Etage, in den Episoden fest."""
    return 1.5 if etage >= karte.EPISODE2 else 1.0 + 0.03 * etage


KERN_BRUT = ("schuetze", "leicht", "beisser", "raser", "kanonier", "schwer", "raketer", "schweber")
KERN_MAX = 6  # so viele Gegner leben hoechstens neben dem Turmhirn
FLIEGER = {"schweber", "brutschweber"}  # kennen keine Stufen und schweben im Bild
# Doom painchance: Wahrscheinlichkeit, dass ein Treffer den Gegner stocken laesst.
SCHMERZ_CHANCE = {"leicht": 0.75, "schwer": 0.5, "mini": 0.3, "boss": 0.08, "mutter": 0.08, "raser": 0.9, "daemon": 0.9,
                  "tuermer": 0.25, "hexer": 0.3, "schuetze": 0.7, "beisser": 0.7,
                  "kanonier": 0.65, "raketer": 0.4, "brenner": 0.3, "heiler": 0.05, "schweber": 0.5, "spinne": 0.5, "brutschweber": 0.5,
                  "ritter": 0.2, "baron": 0.2}
SCHMERZ_DAUER = 0.25
SCHRITTKLANG = {"boss": ("stampfen", 0.8), "mutter": ("stampfen", 0.6), "spinne": ("trippeln", 0.3)}  # Klang, Zellen je Schritt
MASSE = {"leicht": 100, "schuetze": 100, "raser": 60, "daemon": 50, "schwer": 300, "beisser": 400,
         "mini": 500, "hexer": 500, "boss": 1000, "mutter": 1000, "kanonier": 100, "raketer": 500, "brenner": 1000, "heiler": 500, "schweber": 400,
         "spinne": 600, "brutschweber": 400, "ritter": 1000, "baron": 1000}  # fehlt = unverrueckbar (Tuermer)
NAHKAMPF = {"leicht": 10, "schwer": 15, "mini": 18, "boss": 28, "beisser": 16, "raketer": 14, "schweber": 18, "ritter": 30, "baron": 30}
NAHKAMPF_DIST = 1.15
STOSS = 0.034        # Zellen/s Rueckstoss je Schadenspunkt bei Masse 100 (Doom: Schaden/8 Einheiten je Tic)
REIBUNG = 3.44       # 1/s — Doom-Reibung 0.90625 je Tic
FLAMME_DAUER = 1.4   # s Vorwarnung des Heilers; wer in Deckung geht, bleibt unverletzt
AUSHOLEN = 0.25      # s: Gegner bleiben zum Angriff stehen
FEUER_SPEED, BOSS_SPEED, PLASMA_SPEED = 4.4, 6.0, 5.5   # Zellen/s — langsam genug zum Ausweichen
ERWECKBAR = {"leicht", "schwer", "schuetze", "beisser", "kanonier", "raketer", "brenner", "mini", "schweber", "spinne", "ritter", "baron"}
ENDGEGNER = ("boss", "mutter")  # ihr Tod beendet die Episode
SIPPE = {"baron": "ritter"}  # Doom: beide sind gegen die Kugeln der eigenen Art gefeit
# R14: Mini-Boss in Rost-Orange (unterscheidbar von leicht/schwer/boss).
KOERPER = {"leicht": (156, 42, 38), "schwer": (122, 30, 26), "boss": (176, 26, 24),
           "mini": (196, 96, 36), "tuermer": (108, 116, 132),  # R29: Stahlblau-Grau
           "schuetze": (98, 108, 66), "beisser": (168, 92, 98),
           "kanonier": (70, 84, 104), "raketer": (188, 178, 150), "brenner": (150, 98, 44), "heiler": (206, 186, 120), "schweber": (150, 34, 40),
           "spinne": (120, 132, 96), "mutter": (104, 100, 116), "brutschweber": (142, 104, 62), "kern": (176, 84, 96),
           "ritter": (164, 136, 100), "baron": (186, 84, 92),
           "raser": (206, 186, 150), "daemon": (140, 60, 190), "hexer": (96, 58, 150)}  # R30: Violett-Palette
AUGEN = (255, 64, 44)          # glühend rot (Doom-Dämonenrot)
AUGEN_GLANZ = (255, 130, 80)
_SCHUSS_REICHWEITE = 9.5  # bis hierhin feuern sie im vollen Takt
FLAMMENWURF = 3.0  # Zellen/s nach oben
FERNSICHT = 32.0  # Doom-Gegner sehen und schiessen quer ueber den Hof
STURM_TEMPO = 6.5    # Zellen/s: Sturmflug des Rasers ab Episode 2, man weicht nur seitlich aus
RASER_BISS = 12.0
RASER_TREFFER_DIST = 0.85      # R5: unter dieser Distanz detosiert der Raser (Nahkampf-Splash)
TUERMER_PROJEKTIL_SPEED = 4.2  # R29: Tuermer-Schuss ist langsam/geradlinig (normale Gegner: 6.8)
HEXER_TELEPORT_CD = 6.0        # R30: Teleport-Intervall des Hexers (Basis, jittert +-10 %)

_sprite_cache = {}
_item_cache = {}
_projektil_cache = {}  # R9: Feuerball-Frames


def gegner_sprite(typ, frame=0, lade=False, sicht="vorn"):
    key = (typ, frame, lade, sicht)
    if key not in _sprite_cache:
        _sprite_cache[key] = _baue_sprite(typ, frame, lade) if sicht == "vorn" \
            else _andere_sicht(gegner_sprite(typ, frame, lade), typ, sicht, frame, lade)
    return _sprite_cache[key]


def schrittbild(typ, umlauf):
    """Laufbild nach so vielen Doppelschritten. Zweibeiner haben wie in Doom vier: Schritt, Durchschwung, Gegenschritt, Durchschwung."""
    if typ in AUFRECHT and typ != "hexer":
        return (0, 0.5, 1, 0.5)[int(umlauf * 4) % 4]
    return int(umlauf * 2) % 2


def laufbild(g, zeit):
    """Wer Beine hat, setzt sie nach der gelaufenen Strecke und steht sonst still; alle anderen flackern nach der Zeit."""
    if g.typ not in AUFRECHT and g.typ not in SCHRITTKLANG or g.typ == "hexer":
        return schrittbild(g.typ, zeit * 4.0 + g.anim_phase)
    schritt = SCHRITTKLANG[g.typ][1] if g.typ in SCHRITTKLANG else 0.35 * g.groesse
    # Nachlauf: wer sich am Spieler draengelt, bewegt sich nur jedes zweite Bild und wuerde sonst flackern
    return schrittbild(g.typ, g.strecke / (2 * schritt)) if zeit - g.gang_zeit < 0.15 else 0


def ansicht(g, px, py):
    """Welche Seite des Gegners sieht jemand bei (px, py)? "vorn", "links", "rechts" (Laufrichtung im Bild), "hinten"."""
    return "vorn" if g.blick is None else seite(g.blick, g.x, g.y, px, py)


def seite(blick, x, y, px, py):
    """Wie ansicht(), fuer alles, was bei (x, y) in Richtung blick zeigt."""
    rel = (blick - math.atan2(py - y, px - x) + math.pi) % (2.0 * math.pi) - math.pi
    if abs(rel) < 0.95:
        return "vorn"
    if abs(rel) > 2.2:
        return "hinten"
    return "links" if rel > 0 else "rechts"


MUENDUNG = {"schuetze": (0.51, 0.51), "kanonier": (0.51, 0.53), "mutter": (0.83, 0.72)}  # Hoehe im Bild: von vorn, von der Seite


@functools.lru_cache(maxsize=None)
def feuer_sprite(typ, frame, sicht, form):
    """Schusshaltung mit Muendungsfeuer; nur wer Kugeln verschiesst, bei allen anderen sieht man das Geschoss."""
    s = gegner_sprite(typ, frame, True, sicht).copy()
    if sicht != "hinten":
        from src.waffen import muendungsfeuer  # Vermeidet Zyklen
        blitz = pygame.transform.scale(muendungsfeuer((255, 190, 80), 2, form, 1), (52, 52))
        x = {"vorn": 0.5, "rechts": 0.88, "links": 0.12}[sicht]
        s.blit(blitz, blitz.get_rect(center=(s.get_width() * x, s.get_height() * MUENDUNG[typ][sicht != "vorn"])))
    return s


def tarn_sprite(surf, takt):
    """Tarn-Beisser: nur ein dunkler, flimmernder Umriss."""
    key = (id(surf), "tarn", takt % 3)  # surf bleibt im Cache, die id also eindeutig
    if key not in _sprite_cache:
        s = surf.copy()
        s.fill((40, 40, 48, 70), special_flags=pygame.BLEND_RGBA_MULT)
        for y in range(takt % 3 * 2, s.get_height(), 6):
            s.fill((255, 255, 255, 90), (0, y, s.get_width(), 2), special_flags=pygame.BLEND_RGBA_MULT)
        _sprite_cache[key] = s
    return _sprite_cache[key]


def wund_sprite(surf, typ):
    """Angeschlagener Gegner: Einschussloecher, aus denen Blut laeuft; Maschinen verlieren Oel."""
    key = (id(surf), "wund")
    if key not in _sprite_cache:
        s = surf.copy()
        maschine = typ in MASCHINEN
        rand, tief, nass = ((168, 120, 60), (14, 12, 14), (22, 18, 20)) if maschine else ((214, 60, 48), (54, 4, 8), (150, 14, 14))
        r = random.Random(sum(map(ord, typ)) + 1)
        for _ in range(9):
            x, y, radius = r.randrange(30, 67), r.randrange(24, 86), r.choice((2, 3, 3, 4))
            lang = r.randrange(8, 24)
            for dy in range(-radius, lang):
                for dx in range(-radius, radius + 1):
                    d = math.hypot(dx, dy)
                    if (d <= radius or 0 < dy and abs(dx) <= (1 if dy < lang * 0.6 else 0)) and s.get_at((x + dx, y + dy))[3] >= 140:
                        s.set_at((x + dx, y + dy), tief if d < radius - 1 else rand if d <= radius else nass)
        _sprite_cache[key] = s
    return _sprite_cache[key]


def _andere_sicht(vorn, typ, sicht, frame=0, lade=False):
    """Seitenansichten sind eigens gezeichnet, Rueckansichten ausser bei Fleischgegnern aus dem Vorderbild abgeleitet."""
    if sicht == "leiche":  # Profil mit leeren Haenden; ueber gegner_sprite, weil wund_sprite nur dauerhafte Bilder kennt
        return _fleischprofil(typ, 5, waffe=False)
    if sicht in ("links", "rechts"):
        if typ in _KUGELN:
            s = _kugelprofil(typ, frame, lade)
        elif typ in FLEISCH:
            s = _fleischprofil(typ, 5 - frame * 10, lade)
        elif typ in ("schwer", "mini", "boss"):
            s = _maschinenprofil(typ, 5 - frame * 10, lade)
        else:
            return vorn  # Turm, Hexer und Turmhirn drehen sich nie
        return pygame.transform.flip(s, sicht == "rechts", False)
    if typ in FLEISCH:
        s = pygame.Surface(vorn.get_size(), pygame.SRCALPHA)
        _fleischkoerper(s, typ, 5 - frame * 10, hinten=True, lade=lade)
        _blutig(s, typ)
        return s
    s = pygame.transform.flip(vorn, True, False)
    farbe = KOERPER.get(typ, (150, 62, 30))
    dunkel, tief = (tuple(int(c * f) for c in farbe) for f in (0.55, 0.38))
    if typ in _KUGELN:
        cx, cy, r = _KUGELN[typ]
        pygame.draw.circle(s, dunkel, (cx, cy), r)
        pygame.draw.circle(s, farbe, (cx - 3, cy - 4), int(r * 0.78))
        if typ in ("raser", "schweber", "brutschweber"):
            _adern(s, cx, cy, r - 3, farbe)
            return s
        if typ != "daemon":  # Spinnen: die Kanone sitzt vorn und ist von hinten nicht zu sehen
            s.fill((0, 0, 0, 0), (34, 90, 28, 22))
            pygame.draw.rect(s, dunkel, (20, 78, 56, 12), border_radius=6)
        for dy in (-r // 2, 0, r // 2):  # Panzernaehte
            pygame.draw.line(s, tief, (cx - int(r * 0.6), cy + dy), (cx + int(r * 0.6), cy + dy), 2)
        return s
    if typ == "hexer":  # Kapuze von hinten
        pygame.draw.polygon(s, dunkel, [(48, 22), (62, 46), (58, 58), (38, 58), (34, 46)])
        return s
    if typ in ("mini", "boss"):  # Helm ueber der Gesichtshaelfte, darunter liegt der aufgeplatzte Schaedel frei
        pygame.draw.rect(s, farbe, (28, 6, 38, 26), border_radius=8)
    pygame.draw.rect(s, dunkel, (34, 14, 28, 13), border_radius=4)           # Hinterkopf statt Visier
    pygame.draw.line(s, tief, (48, 15), (48, 26), 2)
    if typ in ("mini", "boss"):
        pygame.draw.ellipse(s, ROH, (29, 4, 17, 20))
        pygame.draw.ellipse(s, KNOCHEN, (31, 6, 12, 14))
        pygame.draw.lines(s, ROH_DUNKEL, False, [(36, 6), (38, 11), (35, 14), (38, 19)], 1)
        pygame.draw.rect(s, (48, 51, 58), (42, 30, 12, 6), border_radius=2)  # Nacken
    pygame.draw.rect(s, farbe, (22, 36, 52, 44), border_radius=8)
    pygame.draw.rect(s, (48, 51, 58), (30, 38, 36, 36), border_radius=5)     # Rueckentornister
    pygame.draw.rect(s, (70, 74, 82), (32, 40, 32, 12), border_radius=3)
    for y in (56, 61, 66):
        pygame.draw.line(s, (26, 28, 34), (35, y), (61, y), 2)               # Luefterschlitze
    for x in (36, 56):
        pygame.draw.rect(s, (150, 70, 34), (x, 43, 5, 5))                    # Auspuff glimmt
    return s


_KUGELN = {"raser": (48, 56, 25), "schweber": (48, 60, 34), "brutschweber": (48, 60, 34), "spinne": (48, 58, 27), "mutter": (48, 50, 36), "daemon": (36, 42, 22)}


def _kugelprofil(typ, frame, lade=False):
    """Kugelwesen und Spinnen von der Seite, Blick nach links: ein Auge, Maul am linken Rand, Waffe nach vorn."""
    klein = typ == "daemon"
    s = pygame.Surface((72, 96) if klein else (96, 128), pygame.SRCALPHA)
    k = KOERPER[typ]
    dunkel, _, hell = _toene(k)
    stahl, stahl_hell, zahn, glut = (70, 74, 82), (108, 114, 124), (236, 226, 200), (255, 236, 190)
    if klein:
        f = (200, 90, 255) if frame % 2 == 0 else (160, 60, 220)
        for x, h_ in ((30, 9), (40, 13), (50, 9)):  # Fluegelglut weht nach hinten
            pygame.draw.polygon(s, f, [(x - 5, 62), (x + 5, 60), (x + 9, 64 + h_)])
        pygame.draw.polygon(s, dunkel, [(36, 34), (46, 36), (52, 20)])
        _glied(s, (34, 48), (40, 48), 18, 17, k)
        pygame.draw.polygon(s, dunkel, [(26, 36), (34, 32), (24, 20)])
        pygame.draw.rect(s, (220, 130, 255) if frame % 2 == 0 else (180, 90, 230), (17, 45, 9, 4), border_radius=2)
        pygame.draw.line(s, (40, 10, 60), (16, 56), (27, 58), 3)
        return s
    if typ == "raser":
        for farbe, dick, lang in (((190, 50, 16), 26, 42), ((255, 120, 30), 20, 30), ((255, 214, 100), 13, 18)):  # Flammenschweif
            pygame.draw.circle(s, farbe, (48, 52), dick)
            for i in range(5):
                y = 52 + (i - 2) * dick * 0.38
                spitze = lang * (1.0 - abs(i - 2) * 0.22) * (1.0 if (i + frame) % 2 else 0.7)
                pygame.draw.polygon(s, farbe, [(50, y - 7), (50, y + 7), (min(95, 54 + spitze), y - 9)])
        for i, (x, y) in enumerate(((52, 76), (56, 83), (61, 89), (67, 94))):  # Wirbel schleifen nach
            pygame.draw.circle(s, ROH, (x, y), 6 - i)
            pygame.draw.ellipse(s, KNOCHEN, (x - 4, y - 3, 8, 5))
        _glied(s, (40, 47), (50, 47), 19, 20, KNOCHEN)
        _glied(s, (30, 67), (42, 66), 7, 8, KNOCHEN)
        pygame.draw.ellipse(s, (30, 8, 6), (23, 42, 15, 16))
        pygame.draw.circle(s, (255, 110, 30), (29, 50), 5)
        pygame.draw.circle(s, (255, 236, 160), (28, 50), 2)
        pygame.draw.polygon(s, (40, 14, 10), [(21, 55), (26, 54), (24, 61)])
        pygame.draw.rect(s, (60, 10, 8), (22, 63, 20, 6))
        for x in range(22, 41, 4):
            pygame.draw.polygon(s, zahn, [(x, 62), (x + 4, 62), (x + 2, 67)])
            pygame.draw.polygon(s, zahn, [(x, 71), (x + 4, 71), (x + 2, 66)])
    elif typ in ("spinne", "mutter"):
        mutter = typ == "mutter"
        for i, (hx, kx, fx) in enumerate(((36, 22, 12), (62, 78, 88), (44, 38, 32), (56, 62, 66))):  # fern, fern, nah, nah
            hub = 5 if (i + frame) % 2 else 0
            pygame.draw.line(s, (48, 51, 58) if i < 2 else stahl, (hx, 84), (kx, 70 - hub), 8)
            pygame.draw.line(s, stahl if i < 2 else stahl_hell, (kx, 70 - hub), (fx, 122 - hub), 5)
            pygame.draw.circle(s, dunkel, (kx, 70 - hub), 6)
        hirn = (24, 14, 62, 60) if mutter else (28, 30, 50, 48)
        pygame.draw.ellipse(s, dunkel, hirn)
        innen = pygame.Rect(hirn).inflate(-7, -7).move(-1, -1)
        pygame.draw.ellipse(s, (196, 104, 104) if mutter else (188, 120, 122), innen)
        for i in range(5):  # Windungen laufen nach hinten
            pygame.draw.arc(s, (126, 50, 58), (innen.x + 5 + i * innen.w * 0.15, innen.y + 5 + i % 2 * 12, 20, 18), 0.2, 3.4, 3)
        if mutter:
            pygame.draw.polygon(s, (30, 8, 8), [(26, 42), (42, 38), (44, 52), (28, 56)])
            pygame.draw.circle(s, (255, 214, 90) if lade else (255, 60, 30), (33, 49), 5)
        pygame.draw.rect(s, k, (20, 66, 60, 22), border_radius=8)  # Panzerwanne
        pygame.draw.rect(s, hell, (23, 66, 54, 4), border_radius=2)
        for y in (74, 79, 84):
            pygame.draw.line(s, dunkel, (60, y), (74, y), 2)
        pygame.draw.circle(s, (20, 14, 12), (28, 76), 6)
        pygame.draw.circle(s, glut if lade else AUGEN, (26, 76), 4)
        if mutter:
            for x in range(20, 44, 8):
                pygame.draw.polygon(s, zahn, [(x, 66), (x + 8, 66), (x + 4, 75)])
        for y in (86, 92, 98) if mutter else (90,):  # Laeufe zeigen nach vorn
            pygame.draw.rect(s, stahl, (10, y - (2 if mutter else 5), 40, 5 if mutter else 12), border_radius=2)
            pygame.draw.line(s, stahl_hell, (13, y - 1), (46, y - 1), 1)
            if mutter:
                pygame.draw.circle(s, (255, 220, 120) if lade else (20, 20, 24), (10, y), 4 if lade else 3)
        if not mutter:
            pygame.draw.circle(s, (90, 190, 255) if lade else (30, 60, 110), (10, 91), 8 if lade else 6)
            pygame.draw.circle(s, (255, 255, 255) if lade else (60, 110, 180), (10, 91), 3)
    else:  # Schweber und Brutschweber
        auge, y = typ == "schweber", 58 + frame * 3
        for x, h_ in ((36, 16), (56, 18), (72, 12)) if auge else ((52, 22),):  # Stacheln, Hoerner nach hinten geneigt
            pygame.draw.polygon(s, stahl_hell, [(x - 7, y - 28), (x + 7, y - 26), (x + 8, y - 32 - h_)])
        pygame.draw.circle(s, dunkel, (48, y), 38)
        pygame.draw.circle(s, k, (45, y - 3), 34)
        pygame.draw.arc(s, hell, (12, y - 36, 72, 72), math.pi * 0.35, math.pi * 0.95, 3)
        _adern(s, 48, y, 33, k)
        pygame.draw.polygon(s, (30, 6, 10), [(10, y + 2), (46, y + 12), (42, y + 20), (17, y + 26)])  # Maul klafft am Rand
        if lade:
            pygame.draw.circle(s, (255, 130, 45), (22, y + 14), 10)
            pygame.draw.circle(s, (255, 225, 150), (20, y + 14), 5)
        for i in range(4):
            pygame.draw.polygon(s, zahn, [(11 + i * 7, y + 2 + i * 2), (18 + i * 7, y + 4 + i * 2), (14 + i * 7, y + 12 + i)])
            pygame.draw.polygon(s, zahn, [(16 + i * 6, y + 26 - i * 1.5), (22 + i * 6, y + 25 - i * 1.5), (19 + i * 6, y + 17)])
        if auge:
            pygame.draw.ellipse(s, (24, 20, 24), (12, y - 26, 20, 27))
            pygame.draw.ellipse(s, glut if lade else (110, 230, 120), (12, y - 22, 13, 19))
            pygame.draw.ellipse(s, (12, 30, 14), (12, y - 16, 5, 8))
            pygame.draw.rect(s, stahl, (54, y + 4, 24, 14), border_radius=4)  # Schubduese nach hinten
            pygame.draw.line(s, stahl_hell, (57, y + 6), (74, y + 6), 2)
            pygame.draw.polygon(s, (120, 190, 255), [(78, y + 6), (78, y + 16), (90 + frame * 5, y + 11)])
        else:
            pygame.draw.circle(s, (24, 16, 12), (24, y - 14), 7)
            pygame.draw.circle(s, glut if lade else AUGEN, (22, y - 14), 4)
            _glied(s, (56, y + 12), (40, y + 32), 7, 5, k)  # Stummelarm
            for i in (-4, 0, 4):
                pygame.draw.line(s, (222, 214, 196), (38 + i, y + 34), (32 + i, y + 42), 2)
    if typ == "raser":
        _ruess_und_blut(s, typ)
    if typ not in ("spinne", "mutter"):  # wie im Vorderbild
        _blutig(s, typ, 9)
    return s


def _maschinenprofil(typ, schritt, lade=False):
    """Roboter von der Seite, Blick nach links: Visier vorn, Tornister hinten, Kolbenbeine in Schrittstellung."""
    s = pygame.Surface((96, 128), pygame.SRCALPHA)
    farbe = KOERPER[typ]
    dunkel, tief = (tuple(int(c * f) for c in farbe) for f in (0.55, 0.38))
    hell = tuple(min(255, int(c * 1.2 + 26)) for c in farbe)
    stahl, stahl_hell, stahl_dunkel, schwarz = (70, 74, 82), (108, 114, 124), (48, 51, 58), (26, 28, 34)
    for versatz, ton, licht in ((-schritt, stahl_dunkel, stahl), (schritt, stahl, stahl_hell)):  # fernes, dann nahes Bein
        knie, fuss = (45 + versatz, 99), (51 + versatz * 3, 114 - (versatz > 0) * 4)
        if not versatz and ton is stahl_dunkel:  # Durchschwung wie bei den Fleischgegnern
            knie, fuss = (39, 97), (62, 104)
        pygame.draw.line(s, ton, (52, 82), knie, 11)
        pygame.draw.line(s, ton, knie, fuss, 9)
        pygame.draw.line(s, licht, (knie[0] - 2, knie[1]), (fuss[0] - 2, fuss[1]), 2)
        pygame.draw.circle(s, licht, knie, 6)
        pygame.draw.circle(s, stahl_dunkel, knie, 6, 2)
        pygame.draw.rect(s, schwarz, (fuss[0] - 14, fuss[1], 22, 9), border_radius=3)
        pygame.draw.line(s, licht, (fuss[0] - 11, fuss[1] + 1), (fuss[0] + 4, fuss[1] + 1), 2)
    pygame.draw.rect(s, stahl_dunkel, (62, 38, 15, 36), border_radius=4)     # Tornister mit Schlitzen und Auspuff
    for y in (46, 52, 58):
        pygame.draw.line(s, schwarz, (66, y), (74, y), 2)
    pygame.draw.rect(s, (150, 70, 34), (69, 32, 5, 8))
    pygame.draw.rect(s, dunkel, (38, 76, 26, 12), border_radius=4)           # Huefte
    pygame.draw.rect(s, farbe, (32, 34, 34, 46), border_radius=10)           # Rumpf
    pygame.draw.rect(s, tief, (55, 40, 10, 36), border_radius=5)
    pygame.draw.line(s, hell, (38, 36), (60, 36), 2)
    pygame.draw.ellipse(s, (255, 110, 40), (30, 45, 7, 15))                  # Reaktor von der Seite
    pygame.draw.ellipse(s, (255, 230, 170), (30, 49, 4, 7))
    if typ in ("mini", "boss"):
        for i, (x, y) in enumerate(((36, 66), (41, 70), (35, 73), (42, 76))):
            pygame.draw.circle(s, (110, 34, 40), (x, y), 5)
            pygame.draw.circle(s, ((206, 104, 104), (188, 82, 88))[i % 2], (x, y), 4)
    pygame.draw.rect(s, stahl_dunkel, (44, 29, 12, 7))                       # Hals
    pygame.draw.rect(s, farbe, (32, 6, 32, 25), border_radius=8)             # Helm
    pygame.draw.line(s, hell, (38, 8), (58, 8), 2)
    pygame.draw.rect(s, tief, (36, 27, 22, 4), border_radius=1)
    pygame.draw.circle(s, stahl_dunkel, (55, 18), 5)
    pygame.draw.circle(s, stahl_hell, (55, 18), 5, 1)
    pygame.draw.rect(s, schwarz, (30, 13, 18, 10), border_radius=3)
    glut = (255, 236, 190) if lade else (120, 220, 255) if typ == "schwer" else AUGEN
    pygame.draw.rect(s, glut, (31, 16, 12, 4), border_radius=1)
    if typ == "boss":
        pygame.draw.polygon(s, stahl_hell, [(42, 8), (52, 8), (46, 0), (30, 0), (20, 7), (33, 4)])
    # naher Arm: haengt und schwingt, beim Angriff waagerecht nach vorn
    ellbogen, hand = ((44, 58), (18, 54)) if lade else ((53 - schritt, 66), (46 - schritt * 2, 86))
    if typ in ("mini", "boss"):
        _glied(s, (50, 46), ellbogen, 7, 6, ROH)
        _glied(s, ellbogen, hand, 6, 4, ROH)
        for i in (-4, 0, 4):
            pygame.draw.line(s, KNOCHEN, (hand[0], hand[1] + i), (hand[0] - 8, hand[1] + i + (0 if lade else 4)), 2)
        pygame.draw.polygon(s, dunkel, [(42, 40), (52, 18), (62, 40)])       # Schulterstachel
    else:
        pygame.draw.line(s, stahl, (50, 46), ellbogen, 12)
        pygame.draw.line(s, stahl_dunkel, ellbogen, hand, 15)                # Laserkanone
        pygame.draw.line(s, stahl_hell, (ellbogen[0] - 3, ellbogen[1] - 3), (hand[0] - 3, hand[1] - 3), 2)
        pygame.draw.circle(s, (120, 220, 255), hand, 9 if lade else 6)
        pygame.draw.circle(s, (235, 250, 255), hand, 5 if lade else 3)
    pygame.draw.rect(s, stahl if typ == "schwer" else farbe, (39, 34, 24, 21), border_radius=6)
    pygame.draw.line(s, stahl_hell if typ == "schwer" else hell, (42, 36), (59, 36), 2)
    for x in (44, 58):
        _rivet(s, x, 49, dunkel)
    _ruess_und_blut(s, typ)
    _blutig(s, typ, 9 if typ != "schwer" else 4)
    return s


def schmerz_sprite(typ, frame=0, sicht="vorn"):
    """Getroffener Gegner: heller, leicht verrissener Sprite."""
    key = (typ, frame, "schmerz", sicht)
    if key not in _sprite_cache:
        s = gegner_sprite(typ, frame, False, sicht).copy()
        s.fill((95, 45, 35), special_flags=pygame.BLEND_RGB_ADD)
        gedreht = pygame.transform.rotate(s, 7 if frame else -7)
        s = pygame.Surface(s.get_size(), pygame.SRCALPHA)
        s.blit(gedreht, gedreht.get_rect(midbottom=(s.get_width() // 2, s.get_height() + 4)))
        _sprite_cache[key] = s
    return _sprite_cache[key]


def _fein(roh):
    """Gegenstand 112x112: runde Kanten durch Licht oben links und Schatten unten rechts."""
    s = roh
    maske = pygame.mask.from_surface(s, 200)  # der Leuchtschein bleibt aussen vor
    for versatz, plus, minus in (((3, 4), 34, 0), ((-4, -5), 0, 44), ((-1, -2), 0, 40)):
        rand = maske.copy()
        rand.erase(maske, versatz)
        s.blit(rand.to_surface(setcolor=(plus,) * 3, unsetcolor=(0, 0, 0)), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        s.blit(rand.to_surface(setcolor=(minus,) * 3, unsetcolor=(0, 0, 0)), (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    r = random.Random(5)
    for _ in range(260):  # Korn und Kratzer
        x, y, k = r.randrange(110), r.randrange(112), r.randrange(8, 26)
        s.fill((k, k, k), (x, y, r.choice((1, 2, 3)), 1), r.choice((pygame.BLEND_RGB_ADD, pygame.BLEND_RGB_SUB)))
    for x, y in maske.outline():
        s.set_at((x, y), (18, 16, 18))
    return s


def item_glanz(art, zeit):
    """Doom: Schluessel und Ruestungen blinken, Kugeln und Boni pulsieren. 0 = normal bis 2 = hell."""
    if art.startswith(("schluessel", "ruestung")):
        return int(zeit * 3.5) % 2 * 2
    if art in ("bonus_hp", "bonus_panzer", "seele", "mega", "unverwundbar", "unsichtbar"):
        return (0, 1, 2, 1)[int(zeit * 6.0) % 4]
    return 0


def item_sprite(art, glanz=0):
    art = {"mg_drop": "waffe_mg", "flinte_drop": "waffe_flinte"}.get(art, art)
    if (art, glanz) not in _item_cache:
        if glanz:
            bild = item_sprite(art).copy()
            bild.fill((30 * glanz,) * 3, special_flags=pygame.BLEND_RGB_ADD)
        else:
            bild = _fein(_baue_item(art))
        _item_cache[art, glanz] = bild
    return _item_cache[art, glanz]


def projektil_sprite(art, frame=0):
    """R9: Glowender Feuerball als Billboard — 6 Puls-Frames, gecacht wie die
    Gegner-Sprites (kein Per-Frame-Rendering noetig)."""
    key = (art, frame)
    if key not in _projektil_cache:
        _projektil_cache[key] = _baue_projektil(art, frame)
    return _projektil_cache[key]


def _baue_projektil(art, frame):
    """Lodernder Ball: heller Kern -> Mittel- -> Randfarbe, der Rand zuengelt von Bild zu Bild.
    'feuer' orange-gelb (normale Gegner), 'boss' rot-gluhend und groesser,
    'tuermer' (R29) kuehler Stahlbolzen in Blau."""
    basis = {"boss": 34, "ion": 36, "tuermer": 20, "plasma": 18, "rakete": 18}.get(art, 24)  # saeure: wie feuer
    puls = 1.0 + 0.10 * math.sin(frame * math.pi / 3.0)
    groesse = max(10, int(basis * 2.0 * puls))
    surf = pygame.Surface((groesse, groesse), pygame.SRCALPHA)
    mitte = groesse / 2.0
    if art == "boss":
        kern, mittel, rand = (255, 224, 200), (240, 70, 40), (130, 16, 50)
    elif art == "tuermer":  # R29: deutlich vom "feuer"-Orb unterscheidbar
        kern, mittel, rand = (224, 240, 255), (110, 160, 255), (40, 70, 160)
    elif art == "plasma":
        kern, mittel, rand = (255, 255, 255), (90, 190, 255), (30, 70, 220)
    elif art in ("ion", "saeure"):
        kern, mittel, rand = (240, 255, 230), (90, 255, 130), (20, 140, 60)
    elif art == "rakete":
        kern, mittel, rand = (255, 226, 150), (255, 146, 46), (196, 66, 20)
    else:
        kern, mittel, rand = (255, 244, 190), (255, 140, 40), (190, 60, 10)
    for y in range(groesse):
        for x in range(groesse):
            dx, dy = x - mitte + 0.5, y - mitte + 0.5
            d = math.hypot(dx, dy) / mitte
            if d >= 1.0:
                continue
            u, v, dreh = dx / mitte, dy / mitte, frame * math.pi / 3.0  # ganze Umlaeufe: Bild sechs schliesst an Bild eins an
            d *= 1.06 + (math.sin(u * 6.0 + v * 3.0 + dreh) + math.sin(v * 7.5 - u * 4.0 - dreh)
                         + 0.7 * math.sin((u - v) * 12.0 + 2.0 * dreh)) * 0.1
            if d >= 1.0:
                continue
            c = kern if d < 0.32 else (mittel if d < 0.62 else rand)
            surf.set_at((x, y), (*c, int(255 * min(1.0, (1.0 - d) * 2.6))))
    if art == "rakete":  # Rumpf mit vier Leitflossen im Feuerschweif
        m = int(mitte)
        for ax, ay in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            pygame.draw.line(surf, (70, 74, 84), (m, m), (m + ax * m * 0.62, m + ay * m * 0.62), 3)
        pygame.draw.circle(surf, (60, 64, 72), (m, m), m * 0.42)
        pygame.draw.circle(surf, (150, 156, 168), (m - 1, m - 1), m * 0.33)
        pygame.draw.circle(surf, (206, 52, 40), (m - 1, m - 1), m * 0.2)
    return surf


@functools.lru_cache(maxsize=None)
def raketen_sprite(sicht, frame):
    """Rakete von allen Seiten: Spitze voran, Rumpf mit Leitwerk und Feuerschweif oder das gluehende Triebwerk."""
    if sicht == "vorn":
        return projektil_sprite("rakete", frame)
    if sicht == "links":
        return pygame.transform.flip(raketen_sprite("rechts", frame), True, False)
    s = pygame.Surface((64, 40), pygame.SRCALPHA)
    if sicht == "hinten":
        for ax, ay in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            pygame.draw.line(s, (70, 74, 84), (32, 20), (32 + ax * 13, 20 + ay * 13), 4)
        pygame.draw.circle(s, (60, 64, 72), (32, 20), 11)
        for r, farbe in ((9, (206, 76, 24)), (7, (255, 160, 56)), (4 + frame % 2, (255, 246, 206))):
            pygame.draw.circle(s, farbe, (32, 20), r)
        return s
    lang = 16 + (frame * 5) % 7
    for l, h, farbe in ((lang, 8, (206, 66, 20, 200)), (lang - 5, 6, (255, 150, 46, 235)), (lang - 10, 3, (255, 244, 196, 255))):
        pygame.draw.polygon(s, farbe, [(23, 20 - h), (23 - l, 20 + frame % 3 - 1), (23, 20 + h)])
    pygame.draw.polygon(s, (70, 74, 84), [(22, 20), (20, 8), (26, 8), (34, 20), (26, 32), (20, 32)])  # Leitwerk
    pygame.draw.rect(s, (52, 56, 64), (22, 14, 28, 13))
    pygame.draw.rect(s, (112, 118, 130), (22, 15, 28, 7))
    pygame.draw.rect(s, (168, 174, 186), (22, 16, 28, 2))
    pygame.draw.rect(s, (214, 170, 40), (40, 14, 3, 13))
    pygame.draw.polygon(s, (150, 30, 22), [(50, 14), (62, 20), (50, 26)])
    pygame.draw.polygon(s, (222, 70, 50), [(50, 15), (60, 20), (50, 20)])
    return s


@functools.lru_cache(maxsize=None)
def explosion_sprite(bild):
    """Feuerball in acht Bildern (0 bis 7): blaeht sich auf, reisst in der Mitte auf und verraucht."""
    t, n = bild / 7.0, 56
    s = pygame.Surface((n, n), pygame.SRCALPHA)
    for y in range(n):
        for x in range(n):
            u, v = (x - n / 2 + 0.5) / (n / 2), (y - n / 2 + 0.5) / (n / 2)
            d = math.hypot(u, v)
            wirbel = (math.sin(u * 7.1 + v * 3.3 + t * 2.0) + math.sin(v * 8.7 - u * 4.1 - t * 3.0)
                      + math.sin((u + v) * 13.0 + 1.0) * 0.6 + math.sin((u - v) * 17.0 + t * 4.0) * 0.5) / 3.1
            rand = (0.55 + 0.45 * math.sqrt(t)) * (0.86 + 0.24 * wirbel) - d
            if rand <= 0.0:
                continue
            hitze = rand * 1.6 + 0.75 - 1.25 * t + 0.35 * wirbel - max(0.0, t - 0.4) * 1.6 * (1.0 - d)
            farbe = ((255, 252, 220) if hitze > 0.95 else (255, 214, 96) if hitze > 0.7 else (252, 142, 36) if hitze > 0.45
                     else (206, 62, 20) if hitze > 0.2 else (104, 34, 22) if hitze > 0.0 else (92, 86, 82))
            s.set_at((x, y), (*farbe, 255 if hitze > 0.2 else int(230 * (1.0 - 0.75 * t))))
    return s


@functools.lru_cache(maxsize=None)
def ball_sprite(bild, farbe):
    """Der Feuerball in anderer Farbe: Rot tauscht den Platz mit Gruen ("gruen") oder Blau ("blau")."""
    feuer = explosion_sprite(bild)
    if farbe == "feuer":
        return feuer
    k = 1 if farbe == "gruen" else 2
    roh = bytearray(pygame.image.tobytes(feuer, "RGBA"))
    roh[0::4], roh[k::4] = roh[k::4], roh[0::4]
    return pygame.image.frombytes(bytes(roh), feuer.get_size(), "RGBA")


def _rivet(s, x, y, c):
    """Niete: dunkler Ring + heller Punkt (Wirktungs-Kontrast auf Naehe)."""
    pygame.draw.circle(s, c, (x, y), 2)
    pygame.draw.circle(s, (170, 176, 186), (x - 1, y - 1), 1)


def _baue_tuermer(frame):
    """R29 TUERMER: stationaeres Geschuetz in 96x128 — Panzersockel, Turmkopf
    mit Doppellauf, Gluelense und Schild-Emittern an den Seiten. Frame 0/1 laesst
    nur die Muendungs-Glut pulieren (kein Beinwerk, keine Bewegung)."""
    b, h = 96, 128
    s = pygame.Surface((b, h), pygame.SRCALPHA)
    koerper = KOERPER["tuermer"]
    dunkel = tuple(int(c * 0.55) for c in koerper)
    stahl, stahl_hell, stahl_dunkel = (70, 74, 82), (108, 114, 124), (48, 51, 58)
    # Fundament + Panzersockel
    pygame.draw.rect(s, stahl_dunkel, (12, 106, 72, 18), border_radius=4)
    pygame.draw.rect(s, dunkel, (20, 72, 56, 40), border_radius=6)
    _rivet(s, 26, 78, stahl_dunkel)
    _rivet(s, 70, 78, stahl_dunkel)
    # Turmkopf mit Rim-Light
    pygame.draw.rect(s, koerper, (26, 38, 44, 38), border_radius=8)
    pygame.draw.rect(s, stahl_hell, (26, 38, 44, 5), border_radius=2)
    # Doppellauf (nach vorn/oben gerichtet)
    pygame.draw.rect(s, stahl, (38, 10, 7, 32), border_radius=2)
    pygame.draw.rect(s, stahl, (51, 10, 7, 32), border_radius=2)
    pygame.draw.rect(s, stahl_hell, (38, 10, 2, 32))
    pygame.draw.rect(s, stahl_hell, (51, 10, 2, 32))
    glut = (255, 130, 60) if frame % 2 == 0 else (210, 90, 40)
    pygame.draw.circle(s, glut, (41, 10), 3)
    pygame.draw.circle(s, glut, (54, 10), 3)
    # Gluelense (Zieloptik)
    pygame.draw.circle(s, AUGEN, (48, 56), 7)
    pygame.draw.circle(s, AUGEN_GLANZ, (46, 54), 3)
    # Schild-Emitter seitlich (R29)
    pygame.draw.circle(s, (110, 170, 255), (22, 56), 4)
    pygame.draw.circle(s, (110, 170, 255), (74, 56), 4)
    return s


def _baue_daemon(frame):
    """R30 DAEMON: kleine Beschwörung des Hexers — gedrungener Orb in Violett
    mit Kuertzern, Glutaugen und unterer Fluegel-Glut. Anmutung an den Raser,
    aber kleiner und schneller. Frame 0/1 laesst die Glut der Fluegel und der
    Augen pulsieren."""
    b, h = 72, 96
    s = pygame.Surface((b, h), pygame.SRCALPHA)
    koerper = KOERPER["daemon"]
    dunkel = tuple(int(c * 0.55) for c in koerper)
    cx, cy, rad = 36, 48, 19
    puls = frame % 2 == 0
    glut = (200, 90, 255) if puls else (160, 60, 220)
    # Fluegel-Glut unten
    for i, fx in enumerate((cx - 11, cx, cx + 11)):
        pygame.draw.polygon(s, glut, [(fx - 4, cy + rad - 4),
                                      (fx, cy + rad + 8 + (i % 2) * 3),
                                      (fx + 4, cy + rad - 4)])
    # Kern-Orb mit Rim-Light
    pygame.draw.circle(s, dunkel, (cx, cy), rad)
    pygame.draw.circle(s, koerper, (cx, cy), rad - 3)
    pygame.draw.circle(s, tuple(min(255, c + 40) for c in koerper), (cx - 5, cy - 6), 5)
    # Kuertzern
    pygame.draw.polygon(s, dunkel, [(cx - 13, cy - 11), (cx - 18, cy - 23), (cx - 7, cy - 15)])
    pygame.draw.polygon(s, dunkel, [(cx + 13, cy - 11), (cx + 18, cy - 23), (cx + 7, cy - 15)])
    # Glutschlitz-Augen (Violett statt Rot — eigene Art)
    auge = (220, 130, 255) if puls else (180, 90, 230)
    pygame.draw.rect(s, auge, (cx - 9, cy - 3, 7, 4), border_radius=2)
    pygame.draw.rect(s, auge, (cx + 2, cy - 3, 7, 4), border_radius=2)
    return s


def _baue_hexer(frame):
    """R30 HEXER: gehuehlter Beschwörer in 96x128 — dunkler Umhang, Kapuze mit
    violetten Glutaugen, erhobene Arme und ein dark-energy-Orb ueber dem Kopf,
    der auf Frame 0/1 puliert; dazu schwebende Runen-Partikel. Steht still —
    der Hexer attackiert nicht, er teleportiert und beschwoert."""
    b, h = 96, 128
    s = pygame.Surface((b, h), pygame.SRCALPHA)
    koerper = KOERPER["hexer"]
    dunkel = tuple(int(c * 0.5) for c in koerper)
    puls = frame % 2 == 0
    orb = (170, 80, 255) if puls else (130, 50, 220)
    # Umhang (weites Trapz) + Kapuze
    pygame.draw.polygon(s, dunkel, [(30, 118), (66, 118), (60, 56), (36, 56)])
    pygame.draw.polygon(s, koerper, [(48, 20), (64, 46), (60, 60), (36, 60), (32, 46)])
    # Kapuzen-Schatten mit Glutaugen
    pygame.draw.polygon(s, (18, 10, 30), [(38, 32), (58, 32), (56, 50), (40, 50)])
    auge = (200, 120, 255) if puls else (160, 90, 220)
    _glied(s, (46, 39), (50, 39), 8, 8, KNOCHEN)  # Totenschaedel in der Kapuze
    pygame.draw.rect(s, KNOCHEN, (43, 45, 10, 6))
    for x in (44, 47, 50):
        pygame.draw.line(s, (40, 20, 20), (x, 47), (x, 51), 1)
    for x in (43, 53):
        pygame.draw.circle(s, (24, 10, 34), (x, 40), 4)
        pygame.draw.circle(s, auge, (x, 40), 2)
    # Erhobene Arme
    pygame.draw.line(s, koerper, (37, 66), (25, 48), 6)
    pygame.draw.line(s, koerper, (59, 66), (71, 48), 6)
    # Dark-Energy-Orb ueber dem Kopf (pult) + Runen-Partikel
    pygame.draw.circle(s, dunkel, (48, 13), 10)
    pygame.draw.circle(s, orb, (48, 13), 7)
    pygame.draw.circle(s, (230, 200, 255), (46, 11), 2)
    for (rx, ry) in ((26, 26), (70, 26), (18, 60), (78, 60)):
        pygame.draw.circle(s, orb, (rx, ry), 2)
    _blutig(s, "hexer", 9)
    return s


# Aus Fleisch statt Stahl: (Schulterbreite, Armdicke, Beindicke, Wunden, Kleidung)
FLEISCH = {"schuetze": (21, 5, 6, ("rippen",), (64, 70, 48)), "kanonier": (24, 7, 7, ("darm",), (52, 58, 76)),
           "leicht": (22, 6, 6, ("darm",), None), "beisser": (26, 8, 8, (), None),
           "raketer": (22, 4, 4, ("darm",), None), "heiler": (21, 4, 4, ("rippen", "darm"), None),
           "brenner": (26, 8, 8, (), None), "ritter": (26, 9, 8, ("rippen",), None),
           "baron": (27, 9, 8, ("rippen", "darm"), None)}
MASCHINEN = ("schwer", "tuermer")  # kein Fleisch: Funken, Schrott und Oel statt Blut
AUFRECHT = {*FLEISCH, "schwer", "mini", "boss", "hexer"}  # auf zwei Beinen
KNOCHEN, ROH, ROH_DUNKEL = (226, 212, 180), (150, 24, 22), (74, 10, 12)


def _toene(farbe):
    return tuple(int(c * 0.45) for c in farbe), farbe, tuple(min(255, int(c * 1.18 + 22)) for c in farbe)


def _glied(s, a, b, r0, r1, farbe):
    """Rundes Koerperglied von a nach b mit Schattenrand und Licht von links oben."""
    n = max(2, int(math.dist(a, b)))
    for ton, dr, versatz in zip(_toene(farbe), (0, 1.5, 0.62), (0, 0.5, 0.3)):
        for i in range(n + 1):
            t = i / n
            r = r0 + (r1 - r0) * t
            rr = r * (1 - dr) if dr == 0.62 else r - dr
            pygame.draw.circle(s, ton, (a[0] + (b[0] - a[0]) * t - r * versatz * (dr > 0) * 0.8,
                                        a[1] + (b[1] - a[1]) * t - r * versatz * (dr > 0) * 0.5), max(1, rr))


def _wunde(s, art):
    """Offener Leib: freiliegende Rippen links oder heraushaengendes Gedaerm."""
    if art == "rippen":
        pygame.draw.ellipse(s, ROH_DUNKEL, (25, 40, 22, 27))
        pygame.draw.ellipse(s, ROH, (26, 41, 20, 25), 2)
        for i in range(4):
            pygame.draw.arc(s, KNOCHEN, (25, 41 + i * 5, 23, 12), 0.5, 2.8, 2)
        pygame.draw.circle(s, (196, 36, 40), (41, 57), 4)  # Herz
        pygame.draw.circle(s, (240, 110, 100), (40, 56), 1)
    else:
        pygame.draw.ellipse(s, ROH_DUNKEL, (36, 62, 28, 18))
        for i, (x, y) in enumerate(((39, 68), (46, 65), (53, 67), (60, 69), (42, 73), (50, 72), (57, 75))):
            pygame.draw.circle(s, (110, 34, 40), (x, y), 5)
            pygame.draw.circle(s, ((206, 104, 104), (188, 82, 88))[i % 2], (x, y), 4)
            pygame.draw.circle(s, (244, 170, 160), (x - 1, y - 2), 1)


def _fleischkoerper(s, typ, schritt, hinten=False, lade=False):
    """Koerper aus Haut, Muskeln und offenen Wunden. Gleiche Masse wie der Roboter: Waffen und Zubehoer passen auf beide."""
    breit, arm, bein, wunden, stoff = FLEISCH[typ]
    haut = KOERPER[typ]
    dunkel, _, hell = _toene(haut)
    for d, ph in ((-1, schritt), (1, -schritt)):  # Beine
        huefte, knie, fuss = (48 + d * 11, 82), (48 + d * 15, 99 + ph * 0.6), (48 + d * 12, 114 + ph)  # vorderes Bein tiefer im Bild
        _glied(s, huefte, knie, bein + 2, bein, stoff or haut)
        _glied(s, knie, fuss, bein, bein * 0.7, haut if not stoff or d > 0 else stoff)
        if stoff and d > 0:  # zerfetztes Hosenbein
            pygame.draw.polygon(s, stoff, [(knie[0] - 7, knie[1] - 4), (knie[0] + 7, knie[1] - 4), (knie[0] + 5, knie[1] + 5), (knie[0] + 1, knie[1]), (knie[0] - 3, knie[1] + 7)])
        pygame.draw.ellipse(s, (34, 28, 26) if stoff else dunkel, (fuss[0] - 9, fuss[1], 18, 9))
        if not stoff:
            for i in (-6, 0, 6):  # Krallen
                pygame.draw.line(s, KNOCHEN, (fuss[0] + i, fuss[1] + 5), (fuss[0] + i + (i > 0) - (i < 0), fuss[1] + 9), 2)
    for d, ph in ((-1, -schritt), (1, schritt)):  # Arme
        sw = max(0, ph) // 2
        schulter, ellbogen, hand = (48 + d * (breit + 6), 43), (48 + d * (breit + 13), 65 + sw), (48 + d * (breit + 10), 86 + sw)
        auf = 1
        if lade and (typ in ("beisser", "heiler", "ritter", "baron") or typ == "leicht" and d > 0):  # zum Schlag oder Wurf hochgerissen
            ellbogen, hand, auf = (48 + d * (breit + 14), 46), (48 + d * (breit + 8), 22), -1
        _glied(s, schulter, ellbogen, arm + 2, arm, haut)
        _glied(s, ellbogen, hand, arm, max(3, arm - 2), ROH if typ == "leicht" or d < 0 and "rippen" in wunden else haut)
        for i in (-4, 0, 4):
            pygame.draw.line(s, KNOCHEN if not stoff else haut, (hand[0] + i, hand[1] + 2 * auf), (hand[0] + i + d, hand[1] + 9 * auf), 2)
    # Rumpf: Becken, Bauch, Brust
    _glied(s, (48, 80), (48, 62), breit * 0.66, breit * 0.72, stoff or haut)
    _glied(s, (48 - breit * 0.42, 48), (48 + breit * 0.42, 48), breit * 0.68, breit * 0.68, haut)
    if hinten:
        for y in range(38, 80, 6):  # Wirbelsaeule tritt hervor
            pygame.draw.ellipse(s, dunkel, (43, y, 11, 6))
            pygame.draw.ellipse(s, KNOCHEN, (45, y, 6, 4))
        for d in (-1, 1):
            pygame.draw.arc(s, dunkel, (48 + d * 13 - 10, 40, 20, 22), 3.4, 6.0, 2)
            pygame.draw.line(s, ROH, (48 + d * 9, 62), (48 + d * 17, 70), 3)  # Risswunden
            pygame.draw.line(s, ROH, (48 + d * 8, 68), (48 + d * 15, 75), 2)
    else:
        for d in (-1, 1):  # Brustmuskeln
            pygame.draw.arc(s, dunkel, (48 + d * 11 - 11, 38, 22, 20), 3.3, 6.1, 2)
        for y in (62, 68, 74):
            pygame.draw.line(s, dunkel, (41, y), (55, y), 1)
        pygame.draw.line(s, dunkel, (48, 44), (48, 78), 1)
    if not stoff:  # zerfetzter Lendenlappen
        for x in range(36, 62, 5):
            pygame.draw.polygon(s, ((58, 40, 28), (74, 52, 36))[x % 2], [(x - 1, 80), (x + 6, 80), (x + 5, 94 + x * 7 % 9), (x + 2, 90 + x * 5 % 7)])
        pygame.draw.line(s, (38, 26, 20), (33, 80), (63, 80), 4)
    if stoff:  # Weste, auf einer Seite weggerissen
        pygame.draw.polygon(s, stoff, [(50, 35), (70, 37), (68, 62), (62, 58), (58, 68), (53, 60), (50, 66)])
        pygame.draw.line(s, tuple(min(255, c + 26) for c in stoff), (52, 37), (68, 39), 2)
    if not hinten:
        for art in wunden:
            _wunde(s, art)
    # Hals und Kopf
    _glied(s, (48, 34), (48, 28), 7, 6, haut)
    schaedel = typ in ("raketer", "heiler")
    ton = KNOCHEN if schaedel else haut
    _glied(s, (45, 15), (51, 15), 14, 14, ton)
    if hinten:
        pygame.draw.ellipse(s, ROH_DUNKEL, (42, 6, 15, 13))  # aufgeplatzter Hinterkopf
        for x, y in ((46, 10), (51, 9), (48, 14), (53, 14)):
            pygame.draw.circle(s, (196, 112, 116), (x, y), 3)
        return
    _glied(s, (44, 27), (52, 27), 6, 6, ton)  # Kiefer
    for x in (40, 56):
        pygame.draw.ellipse(s, (18, 8, 8), (x - 6, 13, 12, 11))
        pygame.draw.circle(s, AUGEN, (x, 19), 3)
        pygame.draw.circle(s, (255, 214, 130), (x, 18), 1)
    pygame.draw.polygon(s, (30, 10, 10), [(48, 21), (45, 25), (51, 25)])  # Nasenloch
    pygame.draw.ellipse(s, (36, 6, 8), (38, 25, 20, 9))
    for x in range(39, 57, 3):
        pygame.draw.line(s, KNOCHEN, (x, 26), (x, 28), 2)
        pygame.draw.line(s, KNOCHEN, (x + 1, 31), (x + 1, 32), 2)
    if stoff:  # Cyborg: Stahlplatte mit Linse ueber dem halben Gesicht
        pygame.draw.polygon(s, (78, 82, 90), [(48, 3), (62, 7), (64, 21), (52, 24), (49, 15)])
        pygame.draw.polygon(s, (124, 130, 140), [(48, 3), (62, 7), (64, 21), (52, 24), (49, 15)], 1)
        pygame.draw.circle(s, (24, 24, 28), (57, 17), 5)
        pygame.draw.circle(s, AUGEN, (57, 17), 3)
    elif not schaedel:  # Haut am Schaedel abgezogen
        pygame.draw.ellipse(s, ROH, (50, 2, 13, 10))
        pygame.draw.ellipse(s, KNOCHEN, (52, 3, 9, 6))
        for d in (-1, 1):
            pygame.draw.line(s, dunkel, (48 + d * 13, 11), (48 + d * 4, 15), 3)  # zornige Brauen


def _fleischprofil(typ, schritt, lade=False, waffe=True):
    """Fleischgegner von der Seite, Blick nach links: Beine in Schrittstellung, Buckel, Kiefer, Waffe im Profil."""
    s = pygame.Surface((96, 128), pygame.SRCALPHA)
    breit, arm, bein, wunden, stoff = FLEISCH[typ]
    haut, stahl, stahl_hell = KOERPER[typ], (48, 51, 58), (108, 114, 124)
    fern = tuple(int(c * 0.62) for c in haut)  # fernes Bein, ferner Arm
    dunkel = _toene(haut)[0]
    schuetze, wirft = stoff is not None, typ in ("leicht", "ritter", "baron", "heiler", "beisser")

    def beinpaar(versatz, ton):
        fuss = (50 + versatz * 3, 116 - (versatz > 0) * 4)  # das hintere Bein stoesst sich ab
        knie = (46 + versatz * 1.4, 100)
        if not versatz and ton is fern:  # Durchschwung: das ferne Bein ist angewinkelt in der Luft
            knie, fuss = (40, 98), (62, 105)
        _glied(s, (51, 82), knie, bein + 3, bein, ton if not stoff else tuple(int(c * (1 if ton is haut else 0.62)) for c in stoff))
        _glied(s, knie, fuss, bein, bein * 0.7, ton)
        pygame.draw.ellipse(s, (34, 28, 26) if stoff else dunkel, (fuss[0] - 14, fuss[1] + 1, 20, 9))
        if not stoff:
            for i in (0, 5):
                pygame.draw.line(s, KNOCHEN, (fuss[0] - 10 + i, fuss[1] + 7), (fuss[0] - 14 + i, fuss[1] + 9), 2)

    def armzug(ton, versatz, dx=0):
        if schuetze and waffe:
            punkte = (52 + dx, 44), (50 + dx, 64), (32 + dx, 66)
        elif lade and wirft:
            punkte = (52 + dx, 43), (36 + dx, 34), (24 + dx, 18)
        else:
            punkte = (53 + dx, 43), (57 + dx + versatz, 65), (46 + dx + versatz * 2, 84)
        _glied(s, punkte[0], punkte[1], arm + 2, arm, ton)
        _glied(s, punkte[1], punkte[2], arm, max(3, arm - 2), ROH if ton is haut and (typ == "leicht" or "rippen" in wunden) else ton)
        x, y = punkte[2]
        for i in (-3, 1, 5):
            pygame.draw.line(s, haut if stoff else KNOCHEN, (x - 2, y + i), (x - 9, y + i - (6 if lade and wirft else -4)), 2)
        return x, y

    armzug(fern, schritt, -6)
    beinpaar(-schritt, fern)
    beinpaar(schritt, haut)
    # Rumpf, nach vorn gebeugt
    _glied(s, (52, 80), (52, 62), breit * 0.5, breit * 0.54, stoff or haut)
    _glied(s, (51, 58), (49, 45), breit * 0.56, breit * 0.66, haut)
    for y in range(36, 80, 6):  # Wirbel treten aus dem Ruecken
        x = 50 + breit * (0.66 if y < 56 else 0.5)
        pygame.draw.polygon(s, KNOCHEN, [(x - 2, y), (x + 4, y + 2), (x - 2, y + 5)])
    if "rippen" in wunden or typ == "raketer":
        pygame.draw.ellipse(s, ROH_DUNKEL, (36, 42, 22, 24))
        for i in range(4):
            pygame.draw.arc(s, KNOCHEN, (34, 42 + i * 5, 24, 12), 0.3, 3.0, 2)
    if "darm" in wunden:
        for i, (x, y) in enumerate(((38, 68), (42, 73), (36, 75), (43, 66), (38, 81))):
            pygame.draw.circle(s, (110, 34, 40), (x, y), 5)
            pygame.draw.circle(s, ((206, 104, 104), (188, 82, 88))[i % 2], (x, y), 4)
    if stoff:
        pygame.draw.polygon(s, stoff, [(46, 32), (62, 34), (66, 60), (58, 68), (50, 60)])
    else:
        for x in range(40, 64, 5):
            pygame.draw.polygon(s, ((58, 40, 28), (74, 52, 36))[x % 2], [(x - 1, 80), (x + 6, 80), (x + 5, 94 + x * 7 % 9), (x + 2, 90 + x * 5 % 7)])
        pygame.draw.line(s, (38, 26, 20), (38, 80), (64, 80), 4)
    if typ == "beisser":  # der Bauch ist das Maul
        pygame.draw.polygon(s, (40, 8, 10), [(30, 40), (56, 46), (58, 60), (32, 72)])
        for i in range(4):
            pygame.draw.polygon(s, (236, 226, 200), [(31 + i * 6, 40 + i * 1.6), (37 + i * 6, 42 + i * 1.6), (33 + i * 6, 53)])
            pygame.draw.polygon(s, (236, 226, 200), [(32 + i * 6, 72 - i * 2.6), (38 + i * 6, 70 - i * 2.6), (34 + i * 6, 58)])
    if typ == "brenner":
        pygame.draw.ellipse(s, haut, (22, 44, 50, 46))
        pygame.draw.ellipse(s, dunkel, (22, 44, 50, 46), 2)
        pygame.draw.line(s, ROH_DUNKEL, (26, 62), (44, 74), 4)
    # Kopf: Schaedel, vorgeschobener Kiefer, ein Auge
    schaedel = typ in ("raketer", "heiler")
    ton = KNOCHEN if schaedel else haut
    _glied(s, (50, 36), (47, 27), 7, 6, haut)
    _glied(s, (48, 15), (43, 15), 13, 12, ton)
    _glied(s, (42, 27), (35, 27), 6, 5, ton)
    pygame.draw.ellipse(s, (18, 8, 8), (32, 13, 11, 11))
    pygame.draw.circle(s, (255, 150, 60) if lade else AUGEN, (36, 19), 4 if lade else 3)
    pygame.draw.circle(s, (255, 236, 190), (35, 18), 2 if lade else 1)
    pygame.draw.rect(s, (36, 6, 8), (29, 26, 13, 4))
    for x in range(30, 42, 3):
        pygame.draw.line(s, KNOCHEN, (x, 25), (x, 28), 2)
    if stoff:  # Stahlplatte am Hinterkopf
        pygame.draw.polygon(s, (78, 82, 90), [(46, 3), (58, 8), (61, 18), (52, 24), (47, 14)])
        pygame.draw.polygon(s, (124, 130, 140), [(46, 3), (58, 8), (61, 18), (52, 24), (47, 14)], 1)
    elif not schaedel:
        pygame.draw.ellipse(s, ROH, (46, 2, 14, 11))
        pygame.draw.ellipse(s, KNOCHEN, (48, 3, 9, 7))
        pygame.draw.line(s, dunkel, (31, 11), (42, 14), 3)
    if typ in ("ritter", "baron"):
        pygame.draw.polygon(s, stahl_hell, [(44, 9), (52, 9), (44, 1), (28, 0), (20, 8), (32, 5)])
    if typ == "heiler":
        for x, h_ in ((34, 12), (41, 17), (48, 19), (55, 15)):
            pygame.draw.polygon(s, (255, 120, 30), [(x - 5, 9), (x + 5, 9), (x + 2, max(0, 9 - h_))])
            pygame.draw.polygon(s, (255, 220, 110), [(x - 2, 9), (x + 2, 9), (x + 1, max(1, 14 - h_))])
    if typ == "raketer":  # Rohr auf der Schulter
        pygame.draw.rect(s, stahl, (36, 32, 32, 13), border_radius=4)
        pygame.draw.line(s, stahl_hell, (38, 34), (65, 34), 2)
        pygame.draw.circle(s, (255, 170, 70) if lade else (255, 90, 50), (36, 38), 6 if lade else 4)
    if typ == "leicht":
        for x, y in ((64, 36), (66, 48), (60, 60)):
            pygame.draw.polygon(s, (226, 206, 170), [(x - 5, y - 3), (x - 5, y + 5), (x + 10, y - 8)])
    if schuetze and waffe:  # Waffe zeigt in Blickrichtung
        lang, dick = (40, 12) if typ == "kanonier" else (44, 6)
        pygame.draw.rect(s, (26, 28, 34), (6, 63, lang, dick), border_radius=2)
        for y in range(64, 63 + dick, 4):
            pygame.draw.line(s, stahl_hell, (6, y), (30, y), 1)
        if typ == "kanonier":
            pygame.draw.circle(s, (120, 90, 40), (44, 76), 8)
            pygame.draw.circle(s, (210, 170, 80), (44, 76), 8, 2)
        else:
            pygame.draw.rect(s, (112, 70, 38), (44, 62, 18, 10), border_radius=3)
    if typ == "brenner" and waffe:  # Armkanone
        y = 50 if lade else 62
        _glied(s, (54, 46), (52, y + 8), arm + 2, arm, haut)
        pygame.draw.rect(s, stahl, (14, y, 40, 17), border_radius=5)
        pygame.draw.line(s, stahl_hell, (18, y + 3), (50, y + 3), 2)
        pygame.draw.circle(s, (255, 150, 60), (15, y + 8), 9 if lade else 6)
        pygame.draw.circle(s, (255, 230, 160), (15, y + 8), 5 if lade else 3)
    else:
        x, y = armzug(haut, -schritt)
        if typ in ("ritter", "baron"):
            pygame.draw.circle(s, (24, 120, 50), (x - 4, y - 2 if lade else y + 5), 9 if lade else 7)
            pygame.draw.circle(s, (120, 255, 140), (x - 4, y - 2 if lade else y + 5), 6 if lade else 4)
        if typ == "leicht":
            pygame.draw.circle(s, (255, 120, 30), (x - 4, y - 4 if lade else y + 6), 11 if lade else 5)
            pygame.draw.circle(s, (255, 226, 130), (x - 4, y - 4 if lade else y + 6), 7 if lade else 2)
    _ruess_und_blut(s, typ)
    _blutig(s, typ, 9)
    return s


def _blutig(s, typ, menge=16):
    """Blutspritzer und herablaufende Tropfen, nur auf gedeckten Pixeln."""
    rnd = random.Random(sum(map(ord, typ)))
    w, h = s.get_size()
    for _ in range(menge):
        x, y = rnd.randrange(14, w - 14), rnd.randrange(16, h - 30)
        farbe = rnd.choice(((96, 10, 12), (134, 16, 16), (168, 26, 22)))
        for i in range(rnd.randrange(4, 15)):
            for dx in range(-1 if i < 3 else 0, 2 if i < 3 else 1):
                if y + i < h and s.get_at((x + dx, y + i))[3] >= 140:
                    s.set_at((x + dx, y + i), farbe)


def _baue_sprite(typ, frame=0, lade=False):
    """Mech-Roboter in 96x128: Beine mit Knie-Pistons, Arm-Klauen, Reaktor-Kern, Visor mit Glasrand.
    Kein Alpha-Halo am Koerper (draw.circle ueberschreibt auf SRCALPHA statt zu mischen)."""
    if typ == "raser":  # R5: fliegender Daemonen-Orb — kein Mech-Beinwerk, siehe _baue_raser
        return _baue_raser(frame)
    if typ == "tuermer":  # R29: stationaeres Geschuetz, siehe _baue_tuermer
        return _baue_tuermer(frame)
    if typ == "daemon":   # R30: kleine Hexer-Beschwoerung, siehe _baue_daemon
        return _baue_daemon(frame)
    if typ == "hexer":    # R30: Beschwörer, siehe _baue_hexer
        return _baue_hexer(frame)
    if typ == "schweber":
        return _baue_schweber(frame, lade)
    if typ == "brutschweber":
        return _baue_brutschweber(frame, lade)
    if typ in ("spinne", "mutter"):
        return _baue_spinne(frame, lade, typ)
    if typ == "kern":
        return _baue_kern(frame)
    b, h = 96, 128
    s = pygame.Surface((b, h), pygame.SRCALPHA)
    koerper = KOERPER[typ]
    dunkel = tuple(int(c * 0.55) for c in koerper)
    tief = tuple(int(c * 0.38) for c in koerper)
    hell = tuple(min(255, int(c * 1.2 + 26)) for c in koerper)  # Rim-Light
    stahl, stahl_hell, stahl_dunkel = (70, 74, 82), (108, 114, 124), (48, 51, 58)
    schwarz = (26, 28, 34)
    schritt = frame * 10 - 5  # Beinphase: mal steht das linke Bein vorn, mal das rechte

    if typ in FLEISCH:
        _fleischkoerper(s, typ, schritt, lade=lade)
    else:
        # ---- Beine: Oberschenkel mit Piston, Kniegelenk, Schienbein-Schutz, Fuß mit Sohle
        for (lx, ph) in ((30, schritt), (54, -schritt)):
            off = max(0, ph)
            pygame.draw.rect(s, stahl_dunkel, (lx, 86 + off, 14, 24 - off // 2))
            pygame.draw.rect(s, stahl_hell, (lx + 4, 86 + off, 3, 22 - off // 2))  # Pistonstab
            pygame.draw.circle(s, stahl, (lx + 7, 98), 4)                          # Knie
            pygame.draw.circle(s, stahl_dunkel, (lx + 7, 98), 4, 1)
            pygame.draw.rect(s, stahl, (lx - 1, 108 + off, 16, 10), border_radius=3)  # Schienbein-Schutz
            pygame.draw.line(s, stahl_hell, (lx, 109 + off), (lx + 13, 109 + off), 1)
            pygame.draw.rect(s, schwarz, (lx - 2, 117 + off, 18, 6), border_radius=2)  # Fuß/Sohle
            pygame.draw.rect(s, stahl, (lx - 1, 117 + off, 16, 2))  # Fußrücken
        # ---- Hüfte
        pygame.draw.rect(s, dunkel, (28, 78, 40, 12), border_radius=4)
        pygame.draw.line(s, tief, (31, 84), (65, 84), 2)
        _rivet(s, 34, 81, tief)
        _rivet(s, 62, 81, tief)

        # ---- Arme: Oberarm, Ellbogen mit Bolzen, Unterarm mit Piston, Klauen-Hand
        for (ax, ph) in ((10, -schritt), (74, schritt)):
            sw = max(0, ph) // 2
            pygame.draw.rect(s, stahl, (ax, 46 + sw, 12, 20), border_radius=4)  # Oberarm
            pygame.draw.circle(s, stahl_hell, (ax + 6, 67 + sw), 5)              # Ellbogen
            pygame.draw.circle(s, stahl_dunkel, (ax + 6, 67 + sw), 5, 1)
            pygame.draw.rect(s, stahl_dunkel, (ax + 1, 71 + sw, 10, 15), border_radius=3)  # Unterarm
            pygame.draw.line(s, stahl_hell, (ax + 3, 73 + sw), (ax + 3, 84 + sw), 1)       # Piston
            pygame.draw.rect(s, schwarz, (ax + 1, 86 + sw, 10, 7), border_radius=2)        # Klauen-Hand
            pygame.draw.rect(s, stahl, (ax + 2, 88 + sw, 3, 4))
            pygame.draw.rect(s, stahl, (ax + 7, 88 + sw, 3, 4))

        # ---- Torso mit Fase, Schattenseite und Rim-Light
        pygame.draw.rect(s, koerper, (22, 34, 52, 48), border_radius=10)
        pygame.draw.rect(s, tief, (62, 38, 12, 40), border_radius=6)   # rechte Schattenseite
        pygame.draw.line(s, hell, (27, 36), (69, 36), 2)               # Rim-Light oben
        pygame.draw.line(s, tief, (24, 70), (60, 78), 1)               # Schramme
        # Brustpaneel mit Reakter-Kern, LEDs und Lüftungsschlitzen
        pygame.draw.rect(s, dunkel, (28, 42, 36, 26), border_radius=6)
        pygame.draw.circle(s, stahl_dunkel, (44, 52), 9)               # Kern-Ring
        pygame.draw.circle(s, (255, 110, 40), (44, 52), 7)
        pygame.draw.circle(s, (255, 190, 90), (44, 52), 4)
        pygame.draw.circle(s, (255, 240, 200), (44, 52), 2)
        for y in (46, 51, 56):                                         # Lüftungsschlitze
            pygame.draw.line(s, tief, (57, y), (61, y), 2)
        for i, c in enumerate(((90, 220, 110), (255, 150, 60), (255, 90, 80))):  # Status-LEDs
            pygame.draw.circle(s, c, (33 + i * 5, 64), 2)
        _rivet(s, 31, 45, dunkel)
        _rivet(s, 61, 65, dunkel)

        # ---- Schulterpauldren mit Kante und Nieten (Boss: Stacheln)
        for px in (10, 68):
            pygame.draw.rect(s, koerper, (px, 36, 18, 16), border_radius=6)
            pygame.draw.line(s, hell, (px + 2, 37), (px + 15, 37), 2)
            pygame.draw.line(s, tief, (px + 1, 50), (px + 16, 50), 2)
            _rivet(s, px + 5, 44, dunkel)
            _rivet(s, px + 12, 44, dunkel)
        if typ in ("boss", "mini"):  # R14: Mini-Bosse bekommen ebenfalls Schulterstacheln
            pygame.draw.polygon(s, dunkel, [(2, 40), (8, 22), (14, 38)])   # Schulterstacheln
            pygame.draw.polygon(s, dunkel, [(94, 40), (88, 22), (82, 38)])
            pygame.draw.polygon(s, dunkel, [(2, 58), (7, 44), (12, 56)])
            pygame.draw.polygon(s, dunkel, [(94, 58), (89, 44), (84, 56)])

        # ---- Nacken + Kopf mit Helmkappe, Visor-Glas und Glühlinsen
        pygame.draw.rect(s, stahl_dunkel, (42, 30, 12, 6), border_radius=2)
        pygame.draw.rect(s, koerper, (30, 6, 36, 26), border_radius=8)   # Helm
        pygame.draw.line(s, hell, (34, 8), (62, 8), 2)
        pygame.draw.rect(s, stahl_dunkel, (26, 14, 6, 10), border_radius=2)   # Seitenteile
        pygame.draw.rect(s, stahl_dunkel, (64, 14, 6, 10), border_radius=2)
        _rivet(s, 29, 19, stahl_hell)
        _rivet(s, 67, 19, stahl_hell)
        pygame.draw.rect(s, schwarz, (33, 14, 30, 10), border_radius=3)   # Visor
        pygame.draw.line(s, (70, 76, 88), (35, 15), (45, 15), 2)        # Glas-Kante
        pygame.draw.rect(s, (120, 20, 14), (35, 16, 26, 6))               # roter Glühen-Rahmen
        pygame.draw.rect(s, AUGEN, (36, 17, 9, 4), border_radius=1)     # Glühlinsen (rot)
        pygame.draw.rect(s, AUGEN, (51, 17, 9, 4), border_radius=1)
        pygame.draw.rect(s, AUGEN_GLANZ, (38, 18, 4, 2))
        pygame.draw.rect(s, AUGEN_GLANZ, (53, 18, 4, 2))
        pygame.draw.rect(s, tief, (34, 28, 28, 4), border_radius=1)       # Kinn
    if typ in ("boss", "mini"):  # halb Fleisch: abgerissene Gesichtshaelfte, offener Bauch, ein Arm aus rohem Muskel
        _wunde(s, "darm")
        pygame.draw.ellipse(s, ROH, (47, 5, 21, 27))
        pygame.draw.ellipse(s, KNOCHEN, (50, 7, 16, 14))
        pygame.draw.ellipse(s, (18, 8, 8), (51, 13, 11, 10))
        pygame.draw.circle(s, (255, 226, 90), (56, 18), 3)
        for x in range(48, 63, 3):
            pygame.draw.line(s, KNOCHEN, (x, 26), (x, 29), 2)
        sw = max(0, schritt) // 2
        _glied(s, (80, 48 + sw), (82, 66 + sw), 7, 6, ROH)
        _glied(s, (82, 66 + sw), (80, 86 + sw), 6, 4, ROH)
    if typ == "boss":
        pygame.draw.polygon(s, dunkel, [(42, 6), (48, -0 + 0), (54, 6)])  # Kampfkamm
        pygame.draw.line(s, stahl_hell, (48, 4), (48, 0), 2)               # Antenne
        pygame.draw.circle(s, (255, 90, 60), (48, 1), 2)
        # Hörner (Doom-Dämonen-Silhouette)
        pygame.draw.polygon(s, stahl_dunkel, [(30, 10), (20, -2), (34, 6)])
        pygame.draw.polygon(s, stahl_dunkel, [(66, 10), (76, -2), (62, 6)])
    if typ == "leicht":  # Wichtel: Knochendornen an Schultern und Armen, Glut in der Klaue
        knochen = (226, 206, 170)
        for d in (-1, 1):
            for x, y in ((37, 36), (33, 32), (39, 58), (37, 72)):
                pygame.draw.polygon(s, knochen, [(48 + d * (x - 6), y + 3), (48 + d * (x - 1), y + 7), (48 + d * (x + 7), y - 9)])
        klaue = (78, 13) if lade else (80, 92)
        pygame.draw.circle(s, (255, 120, 30), klaue, 11 if lade else 5)
        pygame.draw.circle(s, (255, 226, 130), klaue, 7 if lade else 2)
    if typ == "schwer":  # Schulterschilde, blauer Sehschlitz, Laserkanone statt rechter Hand
        for px in (2, 72):
            pygame.draw.rect(s, stahl_dunkel, (px, 28, 22, 28), border_radius=5)
            pygame.draw.rect(s, stahl, (px + 2, 30, 18, 24), border_radius=4)
            pygame.draw.line(s, stahl_hell, (px + 3, 31), (px + 18, 31), 2)
        pygame.draw.rect(s, (20, 46, 70), (33, 14, 30, 10), border_radius=3)
        pygame.draw.rect(s, (120, 220, 255), (36, 17, 24, 4), border_radius=1)
        pygame.draw.rect(s, stahl_dunkel, (70, 62, 20, 38), border_radius=5)
        pygame.draw.rect(s, stahl_hell, (73, 64, 3, 32))
        pygame.draw.circle(s, (120, 220, 255), (80, 98), 7 if lade else 5)
        pygame.draw.circle(s, (235, 250, 255), (80, 98), 4 if lade else 2)
    if lade and typ in ("schuetze", "kanonier"):  # angelegt: man blickt in die Muendung
        gross = typ == "kanonier"
        for d in (-1, 1):
            _glied(s, (48 + d * 24, 62), (48 + d * 9, 68), 6, 5, koerper)
        pygame.draw.rect(s, schwarz, (38, 62, 20, 24), border_radius=5)
        pygame.draw.circle(s, stahl_dunkel, (48, 66), 13 if gross else 8)
        pygame.draw.circle(s, stahl_hell, (48, 66), 13 if gross else 8, 2)
        for i in range(6 if gross else 1):
            w = i * math.pi / 3
            pygame.draw.circle(s, (8, 8, 10), (48 + (8 * math.cos(w) if gross else 0), 66 + (8 * math.sin(w) if gross else 0)), 3 if gross else 4)
    elif typ == "schuetze":  # quer gehaltenes Gewehr
        pygame.draw.rect(s, schwarz, (14, 72, 66, 7), border_radius=2)
        pygame.draw.rect(s, stahl_hell, (16, 73, 40, 2))
        pygame.draw.rect(s, (112, 70, 38), (62, 70, 20, 12), border_radius=3)
    if typ == "beisser":  # grosses Gebiss statt Brustpaneel
        pygame.draw.rect(s, (40, 8, 10), (24, 40, 48, 30), border_radius=8)
        for x in range(26, 70, 8):
            pygame.draw.polygon(s, (236, 226, 200), [(x, 42), (x + 7, 42), (x + 3, 54)])
            pygame.draw.polygon(s, (236, 226, 200), [(x, 68), (x + 7, 68), (x + 3, 57)])
    if typ == "kanonier" and not lade:  # schwere Drehkanone vor dem Bauch
        pygame.draw.rect(s, schwarz, (10, 68, 58, 14), border_radius=4)
        for y in (69, 73, 77):
            pygame.draw.line(s, stahl_hell, (10, y), (44, y), 2)
        pygame.draw.circle(s, (120, 90, 40), (64, 78), 9)  # Gurttrommel
        pygame.draw.circle(s, (210, 170, 80), (64, 78), 9, 2)
    if typ == "raketer":  # Schulterrohre und Rippen
        for px in (6, 72):
            pygame.draw.rect(s, stahl_dunkel, (px, 18, 18, 24), border_radius=4)
            pygame.draw.circle(s, schwarz, (px + 9, 26), 6)
            pygame.draw.circle(s, (255, 170, 70) if lade else (255, 90, 50), (px + 9, 26), 6 if lade else 3)
        for y in (46, 54, 62, 70):
            pygame.draw.line(s, (236, 230, 208), (28, y), (66, y), 3)
    if typ == "brenner":  # massiger Bauch und zwei Armkanonen
        pygame.draw.ellipse(s, koerper, (12, 44, 72, 48))
        pygame.draw.ellipse(s, tief, (12, 44, 72, 48), 2)
        pygame.draw.line(s, ROH_DUNKEL, (24, 60), (70, 72), 4)  # grob vernaehter Schnitt
        for i in range(8):
            pygame.draw.line(s, KNOCHEN, (27 + i * 6, 56 + i * 1.6), (25 + i * 6, 66 + i * 1.6), 1)
        for px in (0, 78):
            y = 34 if lade else 58  # im Anschlag
            pygame.draw.rect(s, stahl_dunkel, (px, y, 18, 30), border_radius=5)
            pygame.draw.circle(s, (255, 150, 60), (px + 9, y + (12 if lade else 24)), 9 if lade else 6)
            pygame.draw.circle(s, (255, 230, 160), (px + 9, y + (12 if lade else 24)), 6 if lade else 3)
    if typ in ("ritter", "baron"):  # Widderhoerner, Muskelbrust, Pranken mit Saeureglut
        for d in (-1, 1):
            pygame.draw.polygon(s, stahl_hell, [(48 + d * 14, 8), (48 + d * 18, 14), (48 + d * 34, 10), (48 + d * 32, 0), (48 + d * 27, 6)])
            pygame.draw.ellipse(s, koerper, (48 + d * 12 - 12, 40, 24, 20))
            pygame.draw.arc(s, tief, (48 + d * 12 - 12, 40, 24, 20), math.pi, 2 * math.pi, 2)
            fx, fy = 48 + d * 34, 16 if lade else 90 + max(0, -d * schritt) // 2
            pygame.draw.circle(s, (24, 120, 50), (fx, fy), 9 if lade else 7)
            pygame.draw.circle(s, (120, 255, 140), (fx, fy), 6 if lade else 4)
        for y in (64, 70, 76):
            pygame.draw.line(s, tief, (38, y), (58, y), 2)
    if typ == "heiler":  # Flammenkrone
        for i, x in enumerate((30, 38, 46, 54, 62)):
            h_ = (14, 20, 24, 20, 14)[int(i + frame * 2) % 5]
            pygame.draw.polygon(s, (255, 120, 30), [(x - 5, 10), (x + 5, 10), (x, max(0, 14 - h_))])
            pygame.draw.polygon(s, (255, 220, 110), [(x - 2, 10), (x + 2, 10), (x, max(2, 18 - h_))])
    # ---- Lade-Telegraf (Step 22): Augen gluehen hell vor dem Schuss
    if lade and typ in FLEISCH:
        for x in (40, 56):
            pygame.draw.circle(s, (255, 150, 60), (x, 19), 5)
            pygame.draw.circle(s, (255, 236, 190), (x, 19), 3)
    elif lade:
        halo = pygame.Surface((44, 22), pygame.SRCALPHA)
        pygame.draw.ellipse(halo, (255, 110, 50, 95), (0, 0, 44, 22))
        pygame.draw.ellipse(halo, (255, 190, 120, 150), (7, 4, 30, 14))
        s.blit(halo, (26, 8))  # normaler Alpha-Blit: Haloschein um den Kopf (Step 22)
        pygame.draw.rect(s, (255, 236, 190), (36, 17, 9, 4), border_radius=1)
        pygame.draw.rect(s, (255, 236, 190), (51, 17, 9, 4), border_radius=1)
        pygame.draw.rect(s, (255, 150, 90), (34, 15, 28, 2), border_radius=1)  # Visor-Glimmen
    # ---- Ruß und Blut (deterministisch, nur auf bereits gedeckten Pixeln)
    _ruess_und_blut(s, typ)
    _blutig(s, typ, 16 if typ in FLEISCH or typ in ("boss", "mini") else 5)
    return s


_RUESS_SEED = {"kanonier": 88, "raketer": 99, "brenner": 111, "heiler": 122, "schuetze": 66, "beisser": 77, "leicht": 11, "schwer": 22, "boss": 33, "raser": 44, "mini": 55, "ritter": 133, "baron": 144, "mutter": 155}


def _adern(s, cx, cy, r, farbe):
    """Rohe Fleischflecken und Adern auf einer Kugel."""
    rnd, dunkel = random.Random(r + sum(farbe)), _toene(farbe)[0]
    for _ in range(6):
        a, d = rnd.random() * 6.28, r * rnd.uniform(0.3, 0.8)
        x, y, w = cx + math.cos(a) * d, cy + math.sin(a) * d, rnd.randrange(6, 13)
        pygame.draw.ellipse(s, ROH, (x - w / 2, y - w / 3, w, w * 0.66))
    for _ in range(9):
        a, d = rnd.random() * 6.28, r
        punkt = (cx + math.cos(a) * d, cy + math.sin(a) * d)
        for _ in range(3):
            d -= r * 0.22
            a += rnd.uniform(-0.35, 0.35)
            neu = (cx + math.cos(a) * d, cy + math.sin(a) * d)
            pygame.draw.line(s, dunkel, punkt, neu, 2)
            punkt = neu


def _baue_schweber(frame, lade):
    """Schwebende Kampfkugel: ein Zentralauge, breites Maul, zwei Schubduesen."""
    s = pygame.Surface((96, 128), pygame.SRCALPHA)
    k = KOERPER["schweber"]
    dunkel, hell = tuple(int(c * 0.55) for c in k), tuple(min(255, int(c * 1.3 + 30)) for c in k)
    y = 58 + frame * 3
    for x in (18, 78):
        pygame.draw.rect(s, (70, 74, 82), (x - 7, y - 4, 14, 24), border_radius=4)
        pygame.draw.polygon(s, (120, 190, 255), [(x - 5, y + 20), (x + 5, y + 20), (x, y + 32 + frame * 6)])
    pygame.draw.circle(s, dunkel, (48, y), 38)
    pygame.draw.circle(s, k, (46, y - 3), 34)
    pygame.draw.arc(s, hell, (12, y - 36, 72, 72), math.pi * 0.35, math.pi * 0.95, 3)
    _adern(s, 48, y, 33, k)
    for x, h_ in ((22, 14), (48, 18), (74, 14)):  # Stacheln
        pygame.draw.polygon(s, (108, 114, 124), [(x - 5, y - 30), (x + 5, y - 30), (x, y - 32 - h_)])
    pygame.draw.circle(s, (24, 20, 24), (48, y - 10), 14)
    pygame.draw.circle(s, (255, 236, 190) if lade else (110, 230, 120), (48, y - 10), 10)
    pygame.draw.circle(s, (12, 30, 14), (48, y - 10), 4)
    pygame.draw.ellipse(s, (30, 6, 10), (24, y + 8, 48, 20))
    if lade:
        pygame.draw.ellipse(s, (255, 140, 50), (32, y + 12, 32, 12))
    for x in range(27, 68, 8):
        pygame.draw.polygon(s, (236, 226, 200), [(x, y + 10), (x + 6, y + 10), (x + 3, y + 18)])
        pygame.draw.polygon(s, (236, 226, 200), [(x, y + 27), (x + 6, y + 27), (x + 3, y + 20)])
    _blutig(s, "schweber", 12)
    return s


def _baue_brutschweber(frame, lade):
    """Bauchige Brutkugel mit riesigem Maul und zwei Stummelarmen; vor dem Ausspucken glueht der Schlund."""
    s = pygame.Surface((96, 128), pygame.SRCALPHA)
    k = KOERPER["brutschweber"]
    dunkel, hell = tuple(int(c * 0.55) for c in k), tuple(min(255, int(c * 1.3 + 30)) for c in k)
    y = 58 + frame * 3
    for x, d in ((12, -1), (84, 1)):  # Arme
        pygame.draw.line(s, dunkel, (48 + d * 28, y + 8), (x, y + 24), 9)
        for i in (-4, 0, 4):
            pygame.draw.line(s, (222, 214, 196), (x + i, y + 24), (x + i + d * 2, y + 34), 2)
    for x, d in ((26, -1), (70, 1)):  # Hoerner
        pygame.draw.polygon(s, (108, 114, 124), [(x - 6, y - 26), (x + 6, y - 30), (x + d * 12, y - 50)])
    pygame.draw.circle(s, dunkel, (48, y), 38)
    pygame.draw.circle(s, k, (46, y - 3), 34)
    pygame.draw.arc(s, hell, (12, y - 36, 72, 72), math.pi * 0.35, math.pi * 0.95, 3)
    _adern(s, 48, y, 33, k)
    for x in (36, 60):
        pygame.draw.circle(s, (24, 16, 12), (x, y - 16), 6)
        pygame.draw.circle(s, AUGEN, (x, y - 16), 3)
    pygame.draw.ellipse(s, (36, 8, 8), (22, y - 6, 52, 34))
    if lade:
        pygame.draw.ellipse(s, (255, 120, 40), (30, y, 36, 22))
        pygame.draw.ellipse(s, (255, 225, 150), (38, y + 5, 20, 12))
    for x in range(26, 68, 8):
        pygame.draw.polygon(s, (236, 226, 200), [(x, y - 2), (x + 6, y - 2), (x + 3, y + 7)])
        pygame.draw.polygon(s, (236, 226, 200), [(x, y + 25), (x + 6, y + 25), (x + 3, y + 17)])
    _blutig(s, "brutschweber", 14)
    return s


def _baue_kern(frame):
    """Turmhirn: pulsierendes Gehirn hinter einer Stahlfratze, aus deren Schlund die Brut kommt."""
    s = pygame.Surface((96, 128), pygame.SRCALPHA)
    k = KOERPER["kern"]
    dunkel, hell = tuple(int(c * 0.6) for c in k), tuple(min(255, int(c * 1.25 + 25)) for c in k)
    stahl, stahl_hell, tief = (70, 74, 82), (108, 114, 124), (34, 36, 42)
    r = 32 + frame * 2
    pygame.draw.ellipse(s, dunkel, (48 - r - 6, 34 - r, 2 * r + 12, 2 * r))
    pygame.draw.ellipse(s, k, (48 - r - 3, 36 - r, 2 * r + 6, 2 * r - 6))
    for i in range(5):  # Windungen
        pygame.draw.arc(s, dunkel, (16 + i * 13, 8 + (i % 2) * 9, 22, 26), 0.3, 3.6, 3)
        pygame.draw.arc(s, hell, (18 + i * 13, 10 + (i % 2) * 9, 18, 22), 0.6, 2.2, 1)
    pygame.draw.line(s, dunkel, (48, 4), (48, 44), 2)
    pygame.draw.polygon(s, stahl, [(6, 46), (90, 46), (84, 118), (70, 128), (26, 128), (12, 118)])
    pygame.draw.polygon(s, stahl_hell, [(6, 46), (90, 46), (89, 52), (7, 52)])
    for x, d in ((6, -1), (90, 1)):  # Hoerner
        pygame.draw.polygon(s, stahl_hell, [(x, 46), (x, 64), (x + d * 5, 26)])
    for x in (30, 66):
        pygame.draw.polygon(s, tief, [(x - 12, 60), (x + 12, 60), (x + 8, 76), (x - 8, 76)])
        pygame.draw.circle(s, AUGEN, (x, 68), 5 + frame)
        pygame.draw.circle(s, (255, 230, 160), (x, 68), 2)
    pygame.draw.ellipse(s, tief, (22, 84, 52, 36))
    pygame.draw.ellipse(s, (190, 60, 24), (30, 92, 36, 22))
    pygame.draw.ellipse(s, (255, 190, 90), (38, 98 - frame, 20, 11))
    for x in range(26, 68, 10):
        pygame.draw.polygon(s, (222, 214, 196), [(x, 86), (x + 8, 86), (x + 4, 97)])
        pygame.draw.polygon(s, (222, 214, 196), [(x, 119), (x + 8, 119), (x + 4, 109)])
    return s


def _baue_spinne(frame, lade, typ):
    """Laufpanzer auf vier Stahlbeinen, Gehirnkuppel obenauf, Plasmakanone unter dem Bauch."""
    s = pygame.Surface((96, 128), pygame.SRCALPHA)
    k = KOERPER[typ]
    dunkel, hell = tuple(int(c * 0.55) for c in k), tuple(min(255, int(c * 1.3 + 30)) for c in k)
    stahl, stahl_hell = (70, 74, 82), (108, 114, 124)
    for i, (hx, kx, fx) in enumerate(((30, 12, 4), (66, 84, 92), (38, 26, 24), (58, 70, 72))):
        hub = 5 if (i + frame) % 2 else 0  # Beine heben sich abwechselnd
        pygame.draw.line(s, stahl, (hx, 84), (kx, 68 - hub), 8)
        pygame.draw.line(s, stahl_hell, (kx, 68 - hub), (fx, 122 - hub), 5)
        pygame.draw.circle(s, dunkel, (kx, 68 - hub), 6)
    pygame.draw.circle(s, dunkel, (48, 58), 29)                              # Gehirnkuppel
    pygame.draw.circle(s, (188, 120, 122), (46, 56), 25)
    for x0, y0 in ((26, 40), (46, 34), (34, 52), (50, 52)):                  # Windungen
        pygame.draw.arc(s, (128, 66, 74), (x0, y0, 22, 18), 0.2, 3.4, 3)
    if typ == "mutter":                                                      # das ganze Hirn ist ihr Gesicht
        pygame.draw.ellipse(s, dunkel, (8, 12, 80, 68))
        pygame.draw.ellipse(s, (196, 104, 104), (12, 14, 72, 62))
        for x0, y0 in ((16, 26), (36, 16), (56, 26), (26, 34), (46, 32)):
            pygame.draw.arc(s, (126, 50, 58), (x0, y0, 24, 18), 0.2, 3.4, 3)
        for d in (-1, 1):
            pygame.draw.polygon(s, (30, 8, 8), [(48 + d * 6, 52), (48 + d * 26, 40), (48 + d * 24, 54), (48 + d * 10, 58)])
            pygame.draw.circle(s, (255, 214, 90) if lade else (255, 60, 30), (48 + d * 17, 51), 4)
    pygame.draw.rect(s, k, (18, 66, 60, 24), border_radius=8)                # Panzerwanne
    pygame.draw.rect(s, hell, (20, 66, 56, 4), border_radius=2)
    for x in (34, 62):
        pygame.draw.circle(s, (20, 14, 12), (x, 76), 6)
        pygame.draw.circle(s, (255, 236, 190) if lade else AUGEN, (x, 76), 4)
    pygame.draw.rect(s, stahl, (41, 80, 14, 22), border_radius=4)            # Kanone
    pygame.draw.circle(s, (90, 190, 255) if lade else (30, 60, 110), (48, 100), 7)
    if lade:
        pygame.draw.circle(s, (255, 255, 255), (48, 100), 3)
    if typ == "mutter":                                                      # Maul und drei Laeufe
        for x in range(24, 72, 8):
            pygame.draw.polygon(s, (228, 218, 196), [(x, 66), (x + 8, 66), (x + 4, 75)])
        pygame.draw.rect(s, dunkel, (36, 84, 24, 22), border_radius=3)
        for x in (38, 48, 58):
            pygame.draw.rect(s, stahl, (x - 4, 84, 8, 22), border_radius=2)
            pygame.draw.circle(s, (255, 220, 120) if lade else (20, 20, 24), (x, 106), 4)
    return s


def _baue_raser(frame):
    """R5 Raser: brennender Schaedel, aus dessen Hals noch die Wirbel haengen. Schnell, zerbrechlich, selbstmoerderisch."""
    s = pygame.Surface((96, 128), pygame.SRCALPHA)
    cx, cy = 48, 54
    for farbe, r, hoch in (((190, 50, 16), 30, 34), ((255, 120, 30), 25, 26), ((255, 214, 100), 19, 15)):  # Flammen
        for i in range(7):
            x = cx + (i - 3) * r * 0.3
            spitze = hoch * (1.0 - abs(i - 3) * 0.2) * (1.0 if (i + frame) % 2 else 0.65)
            pygame.draw.polygon(s, farbe, [(x - 7, cy - 6), (x + 7, cy - 6), (x + (i - 3) * 2, cy - 14 - spitze)])
        pygame.draw.circle(s, farbe, (cx, cy), r)
    for i, y in enumerate(range(76, 104, 7)):  # Wirbel mit Fleischfetzen
        pygame.draw.circle(s, ROH, (cx + (i % 2) * 2 - 1, y), 6 - i)
        pygame.draw.ellipse(s, KNOCHEN, (cx - 4, y - 3, 8, 5))
    _glied(s, (cx - 6, cy - 6), (cx + 6, cy - 6), 20, 20, KNOCHEN)
    _glied(s, (cx - 5, cy + 14), (cx + 5, cy + 14), 10, 10, KNOCHEN)
    for x in (cx - 11, cx + 11):
        pygame.draw.ellipse(s, (30, 8, 6), (x - 9, cy - 11, 18, 15))
        pygame.draw.circle(s, (255, 110, 30), (x, cy - 3), 5)
        pygame.draw.circle(s, (255, 236, 160), (x, cy - 3), 2)
    pygame.draw.polygon(s, (40, 14, 10), [(cx, cy + 2), (cx - 4, cy + 9), (cx + 4, cy + 9)])
    pygame.draw.ellipse(s, (60, 10, 8), (cx - 13, cy + 11, 26, 13))
    for x in range(cx - 12, cx + 12, 4):
        pygame.draw.polygon(s, (244, 236, 214), [(x, cy + 11), (x + 4, cy + 11), (x + 2, cy + 17)])
        pygame.draw.polygon(s, (244, 236, 214), [(x, cy + 24), (x + 4, cy + 24), (x + 2, cy + 19)])
    pygame.draw.lines(s, (96, 70, 50), False, [(cx + 4, cy - 25), (cx + 7, cy - 18), (cx + 3, cy - 13), (cx + 8, cy - 9)], 2)  # Sprung
    _ruess_und_blut(s, "raser")
    _blutig(s, "raser", 7)
    return s


def _ruess_und_blut(s, typ):
    """Dunkle Rußflecken + Blutspritzer auf dem Sprite (nur auf opaken Pixeln, sonst nichts)."""
    rnd = random.Random(_RUESS_SEED[typ])
    w, h = s.get_size()
    for _ in range(150):
        x, y = rnd.randrange(w), rnd.randrange(h)
        r, g, b, a = s.get_at((x, y))
        if a < 140:
            continue
        d = rnd.randrange(-26, -8)
        s.set_at((x, y), (max(0, r + d), max(0, g + d), max(0, b + d), a))
    for _ in range(7):  # Blutflecken-Cluster am Körper
        cx, cy = rnd.randrange(24, 72), rnd.randrange(36, 80)
        for _ in range(rnd.randrange(3, 7)):
            x = cx + rnd.randrange(-4, 5)
            y = cy + rnd.randrange(-3, 4)
            r, g, b, a = s.get_at((x, y))
            if a >= 140:
                s.set_at((x, y), (rnd.choice((96, 120, 150)), 20, 16, a))


def _kiste(s, farbe, x, y, w, h, tiefe=14):
    """Kasten von schraeg oben: heller Deckel, Front mit Lichtkante, dunkler Fuss."""
    hell, dunkel = tuple(min(255, c + 44) for c in farbe), tuple(c * 5 // 9 for c in farbe)
    pygame.draw.polygon(s, hell, [(x + tiefe // 2, y - tiefe), (x + w - tiefe // 2, y - tiefe), (x + w, y), (x, y)])
    pygame.draw.rect(s, farbe, (x, y, w, h))
    pygame.draw.rect(s, dunkel, (x, y + h - 7, w, 7))
    pygame.draw.line(s, dunkel, (x, y + 1), (x + w - 1, y + 1), 2)


def _kreuz(s, farbe, x, y, r):
    d = max(3, r * 2 // 3)
    pygame.draw.rect(s, farbe, (x - d // 2, y - r, d, 2 * r))
    pygame.draw.rect(s, farbe, (x - r, y - d // 2, 2 * r, d))


def _kugel(s, farbe, r=42):
    """Schattierte Seelenkugel mit Schein."""
    pygame.draw.circle(s, farbe + (50,), (56, 58), r + 9)
    for i in range(9):
        t = i / 8.0
        ton = tuple(min(255, int(c * (0.3 + 0.8 * t) + 110 * max(0.0, t - 0.6))) for c in farbe)
        pygame.draw.circle(s, ton, (56 - i * 1.6, 58 - i * 2), int(r * (1 - t * 0.86)))


def _baue_item(art):
    s = pygame.Surface((112, 112), pygame.SRCALPHA)
    stahl, messing = (122, 124, 128), (214, 168, 66)
    if art in ("schluessel_rot", "schluessel_blau"):  # Schluesselkarte mit Chip und Magnetstreifen
        f = (214, 44, 36) if art.endswith("rot") else (58, 104, 240)
        pygame.draw.rect(s, f, (18, 50, 76, 50), border_radius=5)
        pygame.draw.rect(s, tuple(min(255, c + 60) for c in f), (18, 50, 76, 6), border_radius=3)
        pygame.draw.rect(s, (24, 22, 26), (18, 82, 76, 9))
        pygame.draw.rect(s, messing, (26, 62, 16, 13))
        pygame.draw.line(s, (110, 80, 30), (34, 62), (34, 74), 2)
        _totenkopf_klein(s, 72, 68)
    elif art == "schluessel":  # Messingschluessel mit Schaedel als Griff
        pygame.draw.rect(s, messing, (52, 52, 8, 54))
        pygame.draw.rect(s, (250, 220, 130), (53, 52, 2, 54))
        for y, w in ((84, 18), (96, 24)):
            pygame.draw.rect(s, messing, (58, y, w, 8))
        pygame.draw.circle(s, messing, (56, 36), 25)
        pygame.draw.circle(s, (116, 82, 26), (56, 36), 19)
        _totenkopf_klein(s, 56, 34)
    elif art in ("seele", "unverwundbar"):  # Kugel mit Fratze
        _kugel(s, (70, 120, 240) if art == "seele" else (70, 210, 80))
        for d in (-1, 1):
            pygame.draw.polygon(s, (12, 14, 30), [(56 + d * 6, 58), (56 + d * 25, 46), (56 + d * 21, 62)])
            pygame.draw.circle(s, (255, 240, 190), (56 + d * 16, 56), 3)
        pygame.draw.polygon(s, (12, 14, 30), [(36, 72), (76, 72), (66, 88), (46, 88)])
        for x in (41, 51, 61, 71):
            pygame.draw.polygon(s, (240, 240, 230), [(x - 4, 72), (x + 4, 72), (x, 80)])
    elif art == "mega":  # Auge im Kupferring
        _kugel(s, (196, 112, 62))
        for r, f in ((25, (60, 22, 14)), (22, (232, 224, 204)), (14, (52, 110, 236)), (7, (10, 10, 20))):
            pygame.draw.circle(s, f, (56, 58), r)
        pygame.draw.circle(s, (255, 255, 255), (50, 51), 4)
    elif art == "unsichtbar":  # Kugel, die sich in Baendern aufloest
        _kugel(s, (214, 50, 70))
        for y in range(18, 104, 11):
            s.fill((255, 255, 255, 70), (0, y, 112, 5), special_flags=pygame.BLEND_RGBA_MULT)
        pygame.draw.circle(s, (120, 160, 255), (56, 58), 9)
    elif art == "visier":  # Nachtsichtbrille
        pygame.draw.rect(s, (34, 32, 34), (6, 70, 100, 12), border_radius=4)
        pygame.draw.rect(s, (74, 76, 82), (16, 60, 80, 36), border_radius=9)
        for x in (36, 76):
            pygame.draw.circle(s, (28, 28, 32), (x, 78), 16)
            pygame.draw.circle(s, (200, 40, 24), (x, 78), 12)
            pygame.draw.circle(s, (255, 190, 130), (x - 4, 74), 4)
    elif art == "karte":  # Lageplan auf einem Tafelrechner
        pygame.draw.rect(s, (84, 86, 90), (14, 34, 84, 70), border_radius=6)
        pygame.draw.rect(s, (10, 30, 18), (22, 42, 68, 50))
        pygame.draw.lines(s, (80, 230, 110), False, [(28, 84), (28, 52), (48, 52), (48, 74), (70, 74), (70, 50), (84, 50)], 3)
        pygame.draw.rect(s, (255, 80, 50), (80, 80, 7, 7))
        for x in (30, 44, 58):
            pygame.draw.rect(s, (40, 40, 44), (x, 95, 8, 5))
    elif art == "bonus_hp":  # Flaeschchen
        pygame.draw.rect(s, (122, 84, 48), (50, 54, 12, 10))
        pygame.draw.rect(s, (170, 200, 230), (51, 62, 10, 12))
        pygame.draw.ellipse(s, (150, 180, 220), (38, 70, 36, 38))
        pygame.draw.ellipse(s, (40, 76, 220), (41, 82, 30, 24))
        pygame.draw.line(s, (240, 248, 255), (46, 78), (44, 92), 3)
    elif art == "bonus_panzer":  # Helm
        pygame.draw.ellipse(s, (70, 122, 70), (30, 62, 52, 50))
        pygame.draw.rect(s, (54, 96, 56), (26, 88, 60, 10), border_radius=3)
        pygame.draw.rect(s, (18, 20, 18), (38, 98, 36, 12))
        pygame.draw.arc(s, (166, 214, 150), (36, 67, 34, 34), 1.6, 2.9, 4)
    elif art in ("heil", "berserk", "heil_klein"):  # Sanitaetskoffer
        weiss = (54, 50, 50) if art == "berserk" else (206, 202, 190)
        kreuz = (216, 34, 28) if art == "berserk" else (28, 150, 62)
        if art == "heil_klein":
            _kiste(s, weiss, 32, 80, 48, 28, 10)
            _kreuz(s, kreuz, 56, 91, 9)
        else:
            pygame.draw.rect(s, (60, 58, 56), (42, 34, 28, 12), 4, border_radius=4)  # Griff
            _kiste(s, weiss, 14, 58, 84, 50)
            pygame.draw.rect(s, kreuz, (14, 62, 84, 4))
            _kreuz(s, kreuz, 56, 83, 16)
            for x in (22, 82):
                pygame.draw.rect(s, stahl, (x, 56, 8, 10))
    elif art == "anzug":  # Schutzanzug mit Sichtscheibe und Filter
        gruen = (76, 122, 48)
        pygame.draw.rect(s, gruen, (34, 40, 44, 50), border_radius=10)
        for x in (24, 74):
            pygame.draw.rect(s, (62, 102, 40), (x, 44, 13, 40), border_radius=6)
        for x in (36, 58):
            pygame.draw.rect(s, (62, 102, 40), (x, 84, 18, 24), border_radius=4)
        pygame.draw.circle(s, (96, 148, 60), (56, 26), 20)
        pygame.draw.rect(s, (16, 22, 20), (42, 17, 28, 14), border_radius=5)
        pygame.draw.line(s, (150, 200, 180), (46, 20), (54, 20), 2)
        pygame.draw.circle(s, (40, 40, 42), (56, 39), 6)
        pygame.draw.rect(s, (222, 184, 50), (34, 66, 44, 5))
    elif art == "rucksack":
        braun = (104, 78, 46)
        pygame.draw.rect(s, (54, 40, 26), (40, 24, 32, 20), 6, border_radius=8)
        pygame.draw.rect(s, braun, (20, 38, 72, 70), border_radius=12)
        pygame.draw.rect(s, (130, 100, 60), (20, 38, 72, 30), border_radius=12)
        pygame.draw.rect(s, (84, 62, 38), (30, 76, 52, 28), border_radius=5)
        for x in (34, 70):
            pygame.draw.rect(s, (56, 40, 26), (x, 44, 8, 44))
            pygame.draw.rect(s, messing, (x - 2, 70, 12, 8), 2)
    elif art in ("muni", "muni_drop"):  # Patronen: Kiste mit Gurt oder einzelnes Magazin
        if art == "muni_drop":
            pygame.draw.polygon(s, (74, 72, 70), [(34, 80), (76, 80), (82, 108), (40, 108)])
            for y in (87, 94, 101):
                pygame.draw.line(s, (40, 38, 38), (39, y), (77, y), 2)
            for x in (38, 48, 58, 68):
                pygame.draw.rect(s, messing, (x, 70, 7, 11), border_radius=3)
        else:
            for x in range(20, 88, 11):
                pygame.draw.rect(s, messing, (x, 38, 8, 22))
                pygame.draw.polygon(s, (176, 92, 50), [(x, 39), (x + 4, 27), (x + 8, 39)])
            _kiste(s, (92, 90, 52), 12, 58, 88, 50, 8)
            pygame.draw.rect(s, (226, 178, 60), (12, 74, 88, 9))
            for x in (22, 82):
                pygame.draw.rect(s, (44, 44, 32), (x, 60, 7, 40))
    elif art == "muni_s":  # Schachtel mit Schrotpatronen
        _kiste(s, (150, 34, 28), 12, 66, 88, 42, 10)
        for x in range(18, 94, 16):
            pygame.draw.rect(s, (206, 48, 38), (x, 34, 12, 26))
            pygame.draw.rect(s, (250, 130, 110), (x + 2, 34, 2, 26))
            pygame.draw.rect(s, messing, (x, 54, 12, 12))
        pygame.draw.rect(s, (226, 206, 160), (24, 78, 64, 16))
        for x in (34, 50, 66):
            pygame.draw.rect(s, (150, 34, 28), (x, 82, 10, 8))
    elif art in ("muni_z", "muni_p", "muni_r"):  # Energiezelle: Stahlblock mit gluehendem Fenster
        f = {"muni_z": (50, 180, 250), "muni_p": (120, 200, 255), "muni_r": (180, 90, 255)}[art]
        for x in (28, 72):
            pygame.draw.rect(s, messing, (x, 34, 12, 14))
        _kiste(s, (84, 88, 98), 14, 56, 84, 52, 12)
        pygame.draw.rect(s, (18, 20, 28), (24, 66, 64, 28))
        for i in range(5):
            t = (i + 1) / 5.0
            ton = tuple(min(255, int(c * t + 90 * max(0.0, t - 0.7))) for c in f)
            if art == "muni_p":
                pygame.draw.circle(s, ton, (56, 80), 14 - i * 2)
            else:
                pygame.draw.rect(s, ton, (26 + i * 3, 68 + i * 2, 60 - i * 6, 24 - i * 4))
        if art == "muni_r":  # Schiene
            pygame.draw.rect(s, (250, 240, 255), (20, 78, 72, 3))
    elif art == "muni_k":  # Raketenkiste aus Holz
        for x in (22, 46, 70):
            pygame.draw.rect(s, (150, 152, 150), (x, 32, 18, 30))
            pygame.draw.rect(s, (206, 208, 204), (x + 3, 32, 3, 30))
            pygame.draw.polygon(s, (196, 42, 30), [(x, 33), (x + 9, 10), (x + 18, 33)])
        _kiste(s, (112, 80, 44), 12, 62, 88, 46, 6)
        for y in (76, 91):
            pygame.draw.line(s, (62, 42, 24), (12, y), (99, y), 2)
        for x in (12, 88):
            pygame.draw.rect(s, (70, 68, 66), (x, 62, 12, 46))
    elif art.startswith("ruestung_"):  # Ruestungspack (R1): Weste in Klassenfarbe (gruen/blau)
        _baue_ruestung_item(s, art[9:])
    elif art.startswith("waffe_"):  # Step 20: Waffen-Pickups
        return _baue_waffen_item(art[6:])
    return s


def _totenkopf_klein(s, x, y):
    pygame.draw.circle(s, KNOCHEN, (x, y), 11)
    pygame.draw.rect(s, KNOCHEN, (x - 6, y + 6, 12, 9))
    for d in (-1, 1):
        pygame.draw.circle(s, (30, 12, 10), (x + d * 5, y + 1), 3)
        pygame.draw.line(s, (60, 34, 26), (x + d * 2, y + 9), (x + d * 2, y + 14))


# Akzentfarben je Waffen-ID fuer Pickup-Sockel + Silhouette (Step 20)
_WAFFEN_ACCENT = {"mg": (80, 200, 255), "schrot": (240, 180, 80), "rakete": (250, 110, 90),
                  "ion": (120, 255, 190), "saege": (250, 150, 50),  # R17: orange (Motorschael)
                  "plasma": (110, 170, 255),
                  "railgun": (190, 110, 255), "flinte": (200, 200, 210)}  # R27/R28: Plasma-/Railgun-Glimmen
# Klassenfarben des Ruestungspacks (R1): gruen = leicht, blau = staerker
_RUESTUNG_FARBE = {"gruen": ((70, 190, 110), (46, 130, 76)), "blau": ((90, 160, 255), (52, 100, 190))}


def _baue_ruestung_item(s, typ):
    """Panzerweste (R1): Brust- und Bauchplatten, Schulterstuecke, dunkler Halsausschnitt."""
    hell, dunkel = _RUESTUNG_FARBE[typ]
    for d in (-1, 1):  # Schulterstuecke
        pygame.draw.ellipse(s, dunkel, (56 + d * 32 - 16, 30, 32, 28))
        pygame.draw.ellipse(s, hell, (56 + d * 32 - 13, 32, 24, 17))
    pygame.draw.polygon(s, dunkel, [(26, 34), (86, 34), (90, 66), (80, 108), (32, 108), (22, 66)])
    pygame.draw.ellipse(s, (20, 20, 24), (40, 26, 32, 20))
    for d in (-1, 1):  # Brustplatten
        pygame.draw.polygon(s, hell, [(56 + d * 3, 50), (56 + d * 27, 44), (56 + d * 28, 66), (56 + d * 5, 74)])
        pygame.draw.line(s, tuple(min(255, c + 70) for c in hell), (56 + d * 5, 51), (56 + d * 25, 46), 2)
    for y in (78, 88, 98):  # Bauchplatten
        pygame.draw.rect(s, tuple((a + b) // 2 for a, b in zip(hell, dunkel)), (36, y, 40, 8))
        pygame.draw.line(s, hell, (36, y), (75, y))


def _baue_waffen_item(wid):
    """Waffe zum Aufheben, 112x112: liegt in Seitenansicht am Boden, Muendung rechts."""
    s = pygame.Surface((112, 112), pygame.SRCALPHA)
    akzent, stahl, hell, dunkel, holz = _WAFFEN_ACCENT[wid], (112, 120, 134), (166, 174, 188), (52, 56, 66), (112, 70, 38)
    pygame.draw.ellipse(s, (8, 6, 6, 90), (6, 90, 98, 18))  # Bodenschatten

    def kasten(farbe, *r, rund=2):
        pygame.draw.rect(s, farbe, r, border_radius=rund)

    def kolben(farbe):
        pygame.draw.polygon(s, farbe, [(4, 74), (30, 68), (42, 70), (42, 80), (28, 82), (8, 96), (3, 94)])
        pygame.draw.polygon(s, farbe, [(38, 78), (48, 78), (44, 97), (34, 97)])  # Griff

    if wid in ("flinte", "schrot"):
        kolben(holz)
        kasten(dunkel, 38, 67, 26, 14)
        if wid == "schrot":
            kasten(stahl, 62, 65, 46, 7)
            kasten(hell, 62, 73, 46, 7)
            kasten(holz, 62, 79, 24, 8)
        else:
            kasten(stahl, 62, 68, 48, 6)
            kasten(dunkel, 62, 75, 34, 4)
            kasten(holz, 68, 74, 22, 9)
        kasten(akzent, 44, 71, 10, 3, rund=0)
    elif wid == "mg":
        kolben(dunkel)
        kasten(stahl, 34, 62, 40, 18)
        for y in (63, 68, 73):  # Laufbuendel
            kasten(hell, 72, y, 36, 4)
        kasten(dunkel, 82, 61, 5, 18)
        kasten(dunkel, 100, 61, 5, 18)
        kasten((214, 170, 70), 50, 78, 16, 16)  # Patronenkasten
        kasten(akzent, 40, 66, 20, 3, rund=0)
    elif wid == "rakete":
        kasten(dunkel, 40, 76, 9, 21)
        kasten(dunkel, 64, 76, 8, 16)
        kasten((92, 104, 66), 6, 60, 88, 19, rund=4)
        kasten(dunkel, 4, 58, 9, 23)
        kasten(dunkel, 84, 57, 11, 25)
        pygame.draw.polygon(s, (206, 52, 40), [(95, 62), (110, 69), (95, 77)])
        kasten(stahl, 46, 52, 18, 8)
        kasten(akzent, 24, 66, 36, 3, rund=0)
    elif wid == "ion":
        kasten(dunkel, 26, 80, 9, 17)
        kasten((66, 82, 74), 8, 54, 56, 28, rund=7)
        kasten(stahl, 62, 58, 30, 20)
        pygame.draw.polygon(s, dunkel, [(90, 60), (108, 52), (108, 84), (90, 76)])
        kasten(akzent, 104, 55, 5, 26)
        pygame.draw.circle(s, akzent, (34, 68), 10)
        pygame.draw.circle(s, (236, 255, 244), (32, 66), 4)
    elif wid == "saege":
        for x in range(48, 104, 7):  # Kettenzaehne
            pygame.draw.polygon(s, hell, [(x, 68), (x + 4, 62), (x + 6, 68)])
            pygame.draw.polygon(s, hell, [(x, 82), (x + 2, 88), (x + 6, 82)])
        kasten(stahl, 42, 67, 66, 16, rund=8)
        kasten(dunkel, 46, 73, 56, 4)
        pygame.draw.arc(s, dunkel, (10, 48, 38, 34), 0.2, 3.0, 5)  # Buegel
        kasten((222, 112, 30), 6, 62, 42, 28, rund=5)
        kasten(dunkel, 12, 69, 22, 3)
        kasten(dunkel, 12, 76, 22, 3)
    elif wid == "plasma":
        kolben(dunkel)
        kasten((78, 88, 116), 30, 58, 48, 24, rund=5)
        for x in (38, 48, 58):  # Spulen
            kasten(akzent, x, 62, 5, 16)
        kasten(stahl, 76, 63, 26, 13)
        kasten(akzent, 100, 60, 7, 19)
    else:  # railgun: zwei Schienen, dazwischen die Ladung
        kolben(dunkel)
        kasten((84, 74, 112), 28, 60, 30, 22, rund=4)
        kasten(stahl, 54, 60, 55, 6)
        kasten(stahl, 54, 74, 55, 6)
        kasten(akzent, 56, 67, 50, 6, rund=0)
        for x in (66, 80, 94):
            kasten(dunkel, x, 58, 4, 24)
        kasten(dunkel, 34, 51, 20, 8)
    return s


def _blockiert(g, x, y, r, von=None):
    """von = eigene Position: Monster steigen und springen hoechstens eine Stufe (wie Doom)."""
    h0 = karte.hoehe(g, *von) if von else 0.0
    for cx in (math.floor(x - r), math.floor(x + r)):
        for cy in (math.floor(y - r), math.floor(y + r)):
            if not (0 <= cx < karte.KARTE_BREITE and 0 <= cy < karte.KARTE_HOEHE):
                return True
            if g[cy][cx] in karte.SOLID:
                return True
            if von and abs(karte.hoehe(g, cx, cy) - h0) > karte.STUFE_MAX:
                return True
    return False


class Gegner:
    def __init__(self, typ, x, y, zufall, etage=0):
        p = EINGEN[typ]
        self.typ = typ
        self.etage = etage  # R14: Etage fuer Mini-Boss-Upgrade (werde_mini)
        self.x, self.y = x, y
        # Etagen-Schwierigkeit: obere Etagen geben zaeher und mehr Schaden
        self.max_hp = lebenspunkte(typ, etage)
        self.hp = self.max_hp
        # R29: Schild absorbiert Schaden VOR den HP (Tuermer); 0 bei allen anderen Typen.
        self.schild = p.get("schild", 0)
        self.max_schild = self.schild
        self.schaden = p["schaden"] * wucht(etage)
        self.groesse = p["groesse"]
        self.tarn = typ == "beisser" and int(x + y) % 3 == 0  # Doom-Spectre: Beisser, nur kaum zu sehen
        self.zufall = zufall
        self.feuer_zeit = -9.0
        self.treffer_zeit = -9.0
        self.schuss_cd = zufall.uniform(0.5, 1.2)
        self.wander_zeit = 0.0
        self.wander_richtung = zufall.uniform(0.0, 2.0 * math.pi)
        # Blickrichtung; None = rundum (Tuermer und Hexer haben keine Rueckseite)
        self.blick = None if typ in ("tuermer", "hexer", "kern") else self.wander_richtung
        # Phase aus Position ableiten: KEIN zufall.uniform() -> RNG-Stream von Spiel/Gegner bleibt unveraendert.
        self.anim_phase = (x * 7.3 + y * 3.1) % 6.0
        self.gang_zeit = -9.0  # zuletzt bewegt (nur fuer das Laufbild)
        # R12: Schwierigkeits-Tempo-Multiplikator (1.0 = unveraendert). Das Spiel
        # setzt ihn pro Gegner beim Laden der Etage; wirkt auf Lauftempo und
        # Schussinterval (p["interval"] / tempo_mult).
        self.tempo_mult = 1.0
        # R30: Ki-Zustaende des Hexers (bei allen Typen vorhanden — deterministisch
        # nachvollziehbar); Daeemonen teilen sich die gemeinsame Raser-KI.
        self.tp_cd = p.get("teleport_cd", 0.0)
        self.daemonen = []           # Referenzen der Beschwoerungen (Cap-Verwaltung)
        self.hexer_erst_sicht = False
        self.wach = False            # Doom: durch Sicht, Schuss-Laerm oder Treffer geweckt
        self.gerufen = False         # Entdeckungsruf schon ausgestossen
        self.schmerz = 0.0           # Restzeit der Schmerzreaktion
        self.stoss = [0.0, 0.0]      # Rueckstoss-Geschwindigkeit
        self.feind = None            # Infighting: Gegner, der diesen getroffen hat
        self.zick, self.zick_zeit = 0.0, 0.0
        self.umweg, self.umweg_zeit, self.steckt = (0.0, 0.0), 0.0, 0.0
        self._spiel = None
        self.salve = 0               # Spinne: noch offene Schuesse der laufenden Salve
        self.flamme = 0.0            # Heiler: laufende Vorwarnzeit des Flammenangriffs
        self.erweckt_ab = 0.0
        self.z = 0.0                 # Fusshoehe, folgt dem Boden

    @property
    def radius(self):
        """Trefferradius = halbe sichtbare Breite."""
        return self.groesse * 0.375

    def stosse(self, dx, dy, dmg):
        """Doom: Schaden schiebt das Ziel weg (Richtung dx, dy)."""
        masse = MASSE.get(self.typ)
        d = math.hypot(dx, dy)
        if masse and d > 0.01:
            v = dmg * STOSS * 100.0 / masse
            self.stoss[0] += dx / d * v
            self.stoss[1] += dy / d * v

    sturm = 0.0  # Raser ab Episode 2: Restzeit des Sturmflugs
    sturm_richtung = (0.0, 0.0)

    def _anstuermen(self, dt, spiel, g, sees, ziel, dist, feind):
        """Doom-Lost-Soul: ausholen, geradeaus auf die alte Stelle des Ziels zufliegen, beissen; an Waenden ist Schluss."""
        tempo = EINGEN["raser"]["tempo"] * self.tempo_mult
        dx, dy = ziel[0] - self.x, ziel[1] - self.y
        if self.sturm > 0.0:
            self.sturm -= dt
            if dist <= RASER_TREFFER_DIST and karte.linie_frei(g, (self.x, self.y), ziel):
                self.sturm = 0.0
                sound.abspiele("treffer", (self.x, self.y))
                dmg = spiel.wurf(RASER_BISS * wucht(self.etage))
                if feind is None:
                    spiel.nimm_schaden(dmg, (self.x, self.y))
                else:
                    spiel.gegner_treffer(feind, dmg, self)
                return
            vorher = (self.x, self.y)
            self._gehe(dt, *self.sturm_richtung, STURM_TEMPO, g)
            if math.dist(vorher, (self.x, self.y)) < STURM_TEMPO * dt * 0.5:
                self.sturm = 0.0
        elif sees:
            self.schuss_cd -= dt
            if self.schuss_cd <= 0.0 and dist > 0.01:
                self.schuss_cd = 1.6 / self.tempo_mult
                self.sturm, self.sturm_richtung = min(1.5, dist / STURM_TEMPO + 0.3), (dx / dist, dy / dist)
                sound.abspiele("knurr_klein", (self.x, self.y))
            elif self.schuss_cd > AUSHOLEN and dist > 2.0:
                self._naehern(dt, dx / dist, dy / dist, dist, tempo * 0.6, g)
        elif not self._jage(dt, spiel, g):
            self._streife(dt, 0.5, g)

    taub = False  # Doom "ambush": Schuesse wecken ihn nicht, er lauert, bis er jemanden sieht
    groll = 0.0  # Sekunden, in denen er sein Ziel nicht wechselt

    def nimm_schaden(self, dmg, von=None):
        """von: Gegner, der getroffen hat; None = der Spieler."""
        self.wach = True
        if self.groll <= 0.0:  # Doom: Wer ihn trifft, wird das neue Ziel, danach haelt der Groll 100 Tics
            self.feind, self.groll = von, 100.0 / 35.0
        # R29: der Schild laeuft zuerst leer — erst danach werden HP verletzt.
        # Kein Ueberlauf auf HP: der Schaden "klebt" am Schild bis es bricht.
        if self.schild > 0:
            self.schild = max(0, self.schild - dmg)
            if self.schild == 0:
                sound.abspiele("schild_bruch", (self.x, self.y))
            return
        self.hp -= dmg
        if self.hp > 0 and self.zufall.random() < SCHMERZ_CHANCE.get(self.typ, 0.0):
            self.schmerz = SCHMERZ_DAUER
            sound.laut("schmerz", self.typ, (self.x, self.y))
            self.schuss_cd = max(self.schuss_cd, 0.45)  # der Treffer bricht den Angriff ab

    @property
    def phase2(self):
        """R14: Boss-Zweite Phase — unter 50 % max HP: 35 % schneller +
        doppelter Schuss. (Nur fuer den Boss-Typ; andere immer False.)"""
        return self.typ == "boss" and self.hp < 0.5 * self.max_hp

    def werde_mini(self):
        """R14: Upgrade zum Mini-Boss — groesser, schneller, panzerter, mit
        Projektil-Angriff. Deterministisch (kein RNG-Zug); Etagen-Skalierung
        wie im __init__. Ruft das Spiel auf Etagen 2-5 (Index 1-4)."""
        p = EINGEN["mini"]
        self.typ = "mini"
        self.max_hp = lebenspunkte("mini", self.etage)
        self.hp = self.max_hp
        self.schaden = p["schaden"] * wucht(self.etage)
        self.groesse = p["groesse"]

    def aktualisiere(self, dt, spiel):
        g = spiel.gitter
        self._spiel = spiel
        self._rutschen(dt, g)
        ziel_z = karte.hoehe(g, self.x, self.y)
        self.z += max(-2.5 * dt, min(2.5 * dt, ziel_z - self.z))  # weich ueber Stufen
        self.groll = max(0.0, self.groll - dt)
        if self.schmerz > 0.0:
            self.schmerz -= dt
            self.sturm = 0.0
            return
        p = EINGEN[self.typ]
        feind = self.feind
        if feind is not None and (feind.hp <= 0 or feind not in spiel.gegner
                                  or not karte.linie_frei(g, (self.x, self.y), (feind.x, feind.y))):
            feind = self.feind = None
        ziel = (feind.x, feind.y) if feind is not None else spiel.pos
        dx, dy = ziel[0] - self.x, ziel[1] - self.y
        dist = math.hypot(dx, dy)
        sees = dist <= FERNSICHT and karte.linie_frei(g, (self.x, self.y), ziel)
        if sees and not self.wach and self.blick is not None and dist > NAHKAMPF_DIST \
                and math.cos(self.blick) * dx + math.sin(self.blick) * dy < 0.0:
            sees = False  # Doom: Ahnungslose sehen nur nach vorn; Schuesse hoeren sie trotzdem
        if sees:
            if feind is None and not self.gerufen:
                self.gerufen = True
                sound.ruf(self.typ, (self.x, self.y))
            self.wach = True
            if self.blick is not None:
                self.blick = math.atan2(dy, dx)
        if self.wach and _klangwuerfel.random() < dt / 7.0:  # Doom: knurrt beim Verfolgen, auch hinter der Wand
            sound.laut("knurr", self.typ, (self.x, self.y))
        if self.typ == "raser" and self.etage >= karte.EPISODE2:
            self._anstuermen(dt, spiel, g, sees, ziel, dist, feind)
            return
        if self.typ in ("raser", "daemon"):
            # R5/R30: stuermt bei Sichtkontakt geradlinig und detosiert im Nahkampf
            # (kein Schuss; Splash + Raeumung in Spiel._raser_explosion).
            # R30: "daemon" = kleine Hexer-Beschwoerung (Raser-Variante, weniger HP)
            if sees:
                if dist > RASER_TREFFER_DIST:
                    if dist > 0.01:
                        self._gehe(dt, dx / dist, dy / dist, p["tempo"] * self.tempo_mult, g)
                else:
                    spiel._raser_explosion(self)
            elif not self._jage(dt, spiel, g):
                self._streife(dt, 0.5, g)  # unruhiges Driften waehrend der Patrouille
            return
        if self.typ == "tuermer":
            # R29: stationaer — kein Laufen/Streife. Bei Sichtlinie feuert er
            # langsame, geradlinige Projektile (Flugzeit = Reaction-Time).
            if sees:
                self.schuss_cd -= dt
                if dist < FERNSICHT and self.schuss_cd <= 0.0:
                    self.schuss_cd = p["interval"] / self.tempo_mult * self.zufall.uniform(0.9, 1.1)
                    self.feuer_zeit = spiel.zeit
                    sound.angriff(self.typ, (self.x, self.y))
                    spiel.projektil_feuern(self.x, self.y, ziel, self.schaden,
                                           "tuermer", TUERMER_PROJEKTIL_SPEED, von=self)
            return
        if self.typ == "hexer":
            # R30: Beschwörer — teleportiert + beschwoert (siehe _hexer_ki)
            self._hexer_ki(dt, spiel, g, sees and dist <= p["sicht"])
            return
        if self.typ == "heiler" and self._heiler_ki(dt, spiel, sees and feind is None and dist <= p["sicht"]):
            return
        if self.typ == "kern":
            self.schuss_cd -= dt
            if self.schuss_cd <= 0.0:
                self.schuss_cd = p["interval"] / self.tempo_mult
                if sum(o.hp > 0 for o in spiel.gegner) <= KERN_MAX:
                    self._setze_brut(spiel, g)
            return
        if self.typ == "brutschweber":
            if not sees:
                if not self._jage(dt, spiel, g):
                    self._streife(dt, 0.4, g)
                return
            if self.schuss_cd > AUSHOLEN and dist > 3.0:  # haelt Abstand und laesst die Brut angreifen
                self._naehern(dt, dx / dist, dy / dist, dist, p["tempo"] * self.tempo_mult, g)
            self.schuss_cd -= dt
            if self.schuss_cd <= 0.0:
                self.schuss_cd = p["interval"] / self.tempo_mult
                self.beschwoeren(spiel, g, "raser", 1)
            return
        if sees:
            nah = NAHKAMPF.get(self.typ)
            beisst = nah is not None and dist < NAHKAMPF_DIST
            greift_an = self.salve > 0 or self.schuss_cd <= AUSHOLEN and (beisst or self.typ != "beisser")
            if dist > (0.8 if nah else 2.2) and not greift_an:
                # R14: Boss der Zweiten Phase (unter 50 % HP) geht 35 % schneller
                tempo = p["tempo"] * self.tempo_mult * (1.35 if self.phase2 else 1.0)
                self._naehern(dt, dx / dist, dy / dist, dist, tempo, g)
            if self.schuss_cd > 0.0:
                self.schuss_cd -= dt * 0.5 if dist > _SCHUSS_REICHWEITE else dt  # Doom: aus der Ferne wird seltener gefeuert
            if self.schuss_cd <= 0.0 and beisst:
                self.schuss_cd = p["interval"] / self.tempo_mult
                sound.abspiele("gegner_biss", (self.x, self.y))
                dmg = spiel.wurf(nah * wucht(self.etage))
                if feind is None:
                    spiel.nimm_schaden(dmg, (self.x, self.y))
                else:
                    spiel.gegner_treffer(feind, dmg, self)
            elif self.typ == "beisser":
                return
            elif self.typ in ("schuetze", "kanonier") and dist < FERNSICHT and self.schuss_cd <= 0.0:
                self.schuss_cd = p["interval"] / self.tempo_mult * self.zufall.uniform(0.8, 1.2)
                self.feuer_zeit = spiel.zeit
                sound.angriff(self.typ, (self.x, self.y))
                spiel.gegner_hitscan(self, math.atan2(dy, dx))
            elif self.typ == "heiler":
                return
            elif self.typ == "raketer" and dist < FERNSICHT and self.schuss_cd <= 0.0:
                self.schuss_cd = p["interval"] / self.tempo_mult * self.zufall.uniform(0.9, 1.1)
                sound.angriff(self.typ, (self.x, self.y))
                spiel.projektil_feuern(self.x, self.y, ziel, spiel.wurf(self.schaden), "rakete", 4.0, von=self)
                if spiel.projektile and spiel.projektile[-1]["von"] is self:  # bei 80 Geschossen faellt der Schuss aus
                    # Doom: nur etwa jede zweite sucht, je nach Tic des Abschusses
                    spiel.projektile[-1]["sucht"] = feind is None and int(spiel.zeit * 35) % 2 == 0
            elif self.typ == "brenner" and dist < FERNSICHT and self.schuss_cd <= 0.0:
                self.salve = (self.salve or p["salve"]) - 1
                self.schuss_cd = p["takt"] if self.salve else p["interval"] / self.tempo_mult
                self.feuer_zeit = spiel.zeit
                sound.angriff(self.typ, (self.x, self.y))
                # Mancubus: gerade + links, gerade + rechts, dann beide knapp vorbei. Wer nur zur Seite laeuft, wird getroffen
                for grad in ((-5.6, 5.6), (0.0, 11.25), (0.0, -11.25))[self.salve]:
                    a = math.atan2(dy, dx) + math.radians(grad)
                    spiel.projektil_feuern(self.x, self.y, (self.x + math.cos(a) * dist, self.y + math.sin(a) * dist),
                                           spiel.wurf(self.schaden), "feuer", FEUER_SPEED, von=self)
            elif self.typ in ("ritter", "baron") and dist < FERNSICHT and self.schuss_cd <= 0.0:
                self.schuss_cd = p["interval"] / self.tempo_mult * self.zufall.uniform(0.9, 1.1)
                self.feuer_zeit = spiel.zeit
                sound.angriff(self.typ, (self.x, self.y))
                spiel.projektil_feuern(self.x, self.y, ziel, spiel.wurf(self.schaden), "saeure", BOSS_SPEED, von=self)
            elif self.typ == "mutter" and dist < FERNSICHT and self.schuss_cd <= 0.0:
                self.salve = (self.salve or p["salve"]) - 1
                self.schuss_cd = p["takt"] if self.salve else p["interval"] / self.tempo_mult
                self.feuer_zeit = spiel.zeit
                sound.angriff(self.typ, (self.x, self.y))
                spiel.gegner_hitscan(self, math.atan2(dy, dx))
            elif self.typ == "spinne" and dist < FERNSICHT and self.schuss_cd <= 0.0:
                self.salve = (self.salve or p["salve"]) - 1
                self.schuss_cd = p["takt"] if self.salve else p["interval"] / self.tempo_mult
                self.feuer_zeit = spiel.zeit
                sound.angriff(self.typ, (self.x, self.y))
                spiel.projektil_feuern(self.x, self.y, ziel, spiel.wurf(self.schaden), "plasma", PLASMA_SPEED, von=self)
            elif self.typ == "boss" and self.etage >= karte.EPISODE2 and self.schuss_cd <= 0.0:  # Cyberdemon: drei einzeln gezielte Raketen, dann Pause
                self.salve = (self.salve or 3) - 1
                self.schuss_cd = 0.34 if self.salve else (1.6 if self.phase2 else 2.4) / self.tempo_mult
                self.feuer_zeit = spiel.zeit
                sound.angriff(self.typ, (self.x, self.y))
                spiel.projektil_feuern(self.x, self.y, ziel, spiel.wurf(self.schaden), "boss", BOSS_SPEED, von=self)
            elif dist < FERNSICHT and self.schuss_cd <= 0.0:
                faktor = (0.7 + 0.5 * self.hp / self.max_hp) if self.typ == "boss" else 1.0
                self.schuss_cd = p["interval"] / self.tempo_mult * faktor * self.zufall.uniform(0.9, 1.1)
                self.feuer_zeit = spiel.zeit
                sound.angriff(self.typ, (self.x, self.y))
                # R9: kein Hitscan mehr — sichtbares Projektil mit Flugzeit
                # (Doom-Anmutung). Zielt auf die AKTUELLE Spielerposition und
                # fliegt geradeaus: Ausweichen wirkt. Kein neuer
                # Zufallsaufruf — der RNG-Stream bleibt deterministisch.
                boss = self.typ == "boss"
                if boss and self.phase2:
                    # R14: Zweite Phase — doppelter Schuss mit leichter
                    # deterministischer Spreizung (senkrechter Versatz,
                    # KEIN RNG-Zug; der Stream bleibt unveraendert).
                    tx, ty = ziel
                    vx, vy = tx - self.x, ty - self.y
                    nl = math.hypot(vx, vy) or 1.0
                    px, py = -vy / nl * 0.4, vx / nl * 0.4
                    for ox, oy in ((px, py), (-px, -py)):
                        spiel.projektil_feuern(self.x, self.y, (tx + ox, ty + oy),
                                               spiel.wurf(self.schaden), "boss", BOSS_SPEED, von=self)
                else:
                    spiel.projektil_feuern(self.x, self.y, ziel, spiel.wurf(self.schaden),
                                           "boss" if boss else "feuer",
                                           BOSS_SPEED if boss else FEUER_SPEED, von=self)
        elif not self._jage(dt, spiel, g):
            self._streife(dt, 0.4, g)

    def _rutschen(self, dt, g):
        """Rueckstoss ausgleiten lassen (Doom-Reibung), Waende stoppen ihn."""
        if abs(self.stoss[0]) + abs(self.stoss[1]) < 0.05:
            self.stoss = [0.0, 0.0]
            return
        for achse in (0, 1):
            nx = self.x + (self.stoss[0] * dt if achse == 0 else 0.0)
            ny = self.y + (self.stoss[1] * dt if achse == 1 else 0.0)
            if _blockiert(g, nx, ny, 0.3, self._stufen_von()):
                self.stoss[achse] = 0.0
            else:
                self.x, self.y = nx, ny
        f = math.exp(-REIBUNG * dt)
        self.stoss = [self.stoss[0] * f, self.stoss[1] * f]

    def _naehern(self, dt, dx, dy, dist, tempo, g):
        """Doom-Monster kommen im Zickzack statt auf gerader Linie."""
        self.zick_zeit -= dt
        if self.zick_zeit <= 0.0:
            self.zick_zeit = self.zufall.uniform(0.4, 0.9)
            self.zick = self.zufall.choice((-0.75, 0.0, 0.75)) if dist > 2.0 else 0.0
        c, s = math.cos(self.zick), math.sin(self.zick)
        self._gehe(dt, dx * c - dy * s, dx * s + dy * c, tempo, g)

    def _jage(self, dt, spiel, g):
        """Wacher Gegner ohne Sicht folgt dem Abstandsfeld zum Spieler. False = kein Weg/schlaeft."""
        if not self.wach:
            return False
        feld = spiel.jagd_feld()
        cx, cy = int(self.x), int(self.y)
        hier = feld.get((cx, cy))
        if hier is None:
            return False
        nachbarn = [(feld[z], z) for z in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)) if z in feld]
        wert, (zx, zy) = min(nachbarn, default=(hier, (cx, cy)))
        if wert >= hier:
            return False
        dx, dy = zx + 0.5 - self.x, zy + 0.5 - self.y
        d = math.hypot(dx, dy) or 1.0
        tempo, vorher = EINGEN[self.typ]["tempo"] * self.tempo_mult, (self.x, self.y)
        if self.umweg_zeit > 0.0:
            self.umweg_zeit -= dt
            self._gehe(dt, *self.umweg, tempo, g)
            return True
        self._gehe(dt, dx / d, dy / d, tempo, g)
        # Doom: blockiert, also andere Richtung. Im Hauptspiel erst nach einer Sekunde: sofort kaeme
        # die ganze Gruppe auf einmal an (Autopilot 11 von 16 Siegen; mit Wartezeit 40 von 48, ganz ohne Ausweichen 44).
        self.steckt = self.steckt + dt if math.dist(vorher, (self.x, self.y)) < 0.1 * tempo * dt else 0.0
        if self.steckt > (0.0 if self.etage >= 6 else 1.0):
            self.steckt = 0.0
            a = self.zufall.uniform(-math.pi, math.pi)
            self.umweg, self.umweg_zeit = (math.cos(a), math.sin(a)), self.zufall.uniform(0.2, 0.6)
        return True

    def _im_weg(self, nx, ny):
        """Koerper sind fest: kein Schritt, der einem anderen zu nahe UND naeher kommt."""
        spiel = self._spiel
        if spiel is None:
            return False
        for ox, oy in [(o.x, o.y) for o in spiel.gegner if o is not self and o.hp > 0] + [spiel.pos]:
            neu = math.hypot(ox - nx, oy - ny)
            if neu < 0.6 and neu < math.hypot(ox - self.x, oy - self.y):
                return True
        for fx, fy in spiel.faesser + spiel.kloetze:
            neu = math.hypot(fx - nx, fy - ny)
            if neu < 0.5 and neu < math.hypot(fx - self.x, fy - self.y):
                return True
        return False

    def _stufen_von(self):
        return None if self.typ in FLIEGER else (self.x, self.y)

    def _heiler_ki(self, dt, spiel, sees):
        """True = beschaeftigt (steht still). Erweckt Gefallene und verbrennt, wer nicht in Deckung geht."""
        if self.flamme > 0.0:
            self.flamme -= dt
            if sees and int(self.flamme * 8) != int((self.flamme + dt) * 8):
                spiel._effekt(*spiel.pos, "aufprall_feuer")  # Flammen zuengeln am Ziel
            if self.flamme <= 0.0 and sees:
                spiel.nimm_schaden(self.schaden, (self.x, self.y))
                if self.etage >= karte.EPISODE2:
                    spiel.vz, spiel.z = -FLAMMENWURF, spiel.z + 0.01  # Doom: Die Flammen schleudern hoch, auch auf Podeste
                spiel._effekt(*spiel.pos, "explosion")
                sound.abspiele("explosion", (self.x, self.y))
            return True
        if spiel.zeit >= self.erweckt_ab:
            for eintrag in spiel.tote:
                etage, x, y, typ, *_rest = eintrag
                if etage == spiel.etage and typ in ERWECKBAR and math.hypot(x - self.x, y - self.y) < 2.0 \
                        and all(math.hypot(x - o.x, y - o.y) > 0.6 for o in spiel.gegner):
                    spiel.tote.remove(eintrag)
                    neu = Gegner(typ, x, y, self.zufall, self.etage)
                    neu.wach, neu.z = True, karte.hoehe(spiel.gitter, x, y)
                    spiel.gegner.append(neu)
                    spiel._effekt(x, y, "explosion")
                    sound.abspiele("beschoerung", (self.x, self.y))
                    self.erweckt_ab = spiel.zeit + 2.5
                    return True
        self.schuss_cd -= dt
        if sees and self.schuss_cd <= 0.0:
            self.schuss_cd = EINGEN["heiler"]["interval"]
            self.flamme = FLAMME_DAUER
            sound.abspiele("gluehen", (self.x, self.y))
            return True
        return False

    def _hexer_ki(self, dt, spiel, g, sees):
        """R30 HEXER: kein eigener Fernkampf — der Hexer teleportiert sich alle
        HEXER_TELEPORT_CD Sekunden auf eine freie Zelle mit Sichtlinie zum
        Spieler und beschwoert bei der ersten Wahrnehmung sowie nach jedem
        Teleport 2-3 Daeemonen (siehe beschwoeren). Deterministisch: alle
        Zufallsauswahlen laufen via self.zufall (fester Seed)."""
        self.tp_cd -= dt
        if not sees:
            return
        if not self.hexer_erst_sicht:
            self.hexer_erst_sicht = True
            self.beschwoeren(spiel, g)
        if self.tp_cd <= 0.0:
            self.tp_cd = HEXER_TELEPORT_CD * self.zufall.uniform(0.9, 1.1)
            if self._teleportieren(spiel, g):
                self.beschwoeren(spiel, g)

    def _teleportieren(self, spiel, g):
        """R30: teleportiert auf eine freie Zelle mit Sichtlinie zum Spieler
        (Distanz 3..10 Zellen). Kandidaten werden sortiert (deterministisch),
        die Auswahl trifft self.zufall.choice. True bei Erfolg."""
        kandi = []
        px, py = spiel.pos
        for y in range(karte.KARTE_HOEHE):
            for x in range(karte.KARTE_BREITE):
                if g[y][x] != karte.LEER:
                    continue
                cx, cy = x + 0.5, y + 0.5
                dx, dy = cx - px, cy - py
                d2 = dx * dx + dy * dy
                if d2 < 9.0 or d2 > 100.0:
                    continue                       # nur Distanz 3..10 Zellen
                if not karte.linie_frei(g, (cx, cy), spiel.pos):
                    continue                       # nur Zellen mit Sichtlinie
                kandi.append((cx, cy))
        kandi.sort()
        if not kandi:
            return False
        self.x, self.y = self.zufall.choice(kandi)
        sound.abspiele("hexer_teleport", (self.x, self.y))
        return True

    def _setze_brut(self, spiel, g):
        """Doom 2, letztes Level: ein zufaelliger Gegner erscheint irgendwo, nur nicht direkt beim Spieler."""
        frei = [(x + 0.5, y + 0.5) for y in range(1, karte.KARTE_HOEHE - 1) for x in range(1, karte.KARTE_BREITE - 1)
                if g[y][x] == karte.LEER and math.hypot(x + 0.5 - spiel.pos[0], y + 0.5 - spiel.pos[1]) > 4.0
                and all(math.hypot(x + 0.5 - o.x, y + 0.5 - o.y) > 1.6 for o in spiel.gegner)]
        if frei:
            x, y = self.zufall.choice(frei)
            d = Gegner(self.zufall.choice(KERN_BRUT), x, y, self.zufall, self.etage)
            d.wach = True
            spiel.gegner.append(d)
            spiel._effekt(x, y, "teleport")
            sound.abspiele("beschoerung", (self.x, self.y))

    def beschwoeren(self, spiel, g, typ="daemon", anzahl=None):
        """anzahl=None: 2-3 wie beim Hexer. R30: beschwoert 2-3 Daeemonen (Raser-Variante, weniger HP) auf freien
        8-Nachbarzellen. Cap: max. 3 lebende Daeemonen pro Hexer — toten
        Referenzen wirft die Liste beim naechsten Aufruf raus (Kadaver-Logik).
        Deterministisch: Kandidaten sortiert, Anzahl/Auswahl per self.zufall."""
        lebend = [d for d in self.daemonen if d.hp > 0]
        self.daemonen = lebend
        if len(lebend) >= 3:
            return
        besetzt = {(int(o.x), int(o.y)) for o in spiel.gegner
                   if o.hp > 0 and o is not self}
        kandi = []
        cx0, cy0 = int(self.x), int(self.y)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                x, y = cx0 + dx, cy0 + dy
                if not (0 <= x < karte.KARTE_BREITE and 0 <= y <= karte.KARTE_HOEHE - 1):
                    continue
                if g[y][x] != karte.LEER or (x, y) in besetzt:
                    continue
                kandi.append((x + 0.5, y + 0.5))
        kandi.sort()
        anzahl = min(len(kandi), anzahl or self.zufall.randint(2, 3), 3 - len(lebend))
        if anzahl <= 0:
            return
        for ziel in self.zufall.sample(kandi, anzahl):
            d = Gegner(typ, ziel[0], ziel[1], self.zufall, self.etage)
            d.wach = True
            self.daemonen.append(d)
            spiel.gegner.append(d)
        sound.abspiele("beschoerung", (self.x, self.y))

    def _streife(self, dt, tempo_faktor, g):
        """Patrouille: Richtung beibehalten, nur leicht variieren (Doom-Waechter
        marschieren geradlinig; reiner Zufall liesse sie im Kreis stehen)."""
        self.wander_zeit -= dt
        if self.wander_zeit <= 0.0:
            self.wander_zeit = self.zufall.uniform(1.0, 2.5)
            self.wander_richtung += self.zufall.uniform(-0.6, 0.6)
        p = EINGEN[self.typ]
        self._gehe(dt, math.cos(self.wander_richtung), math.sin(self.wander_richtung),
                   p["tempo"] * tempo_faktor * self.tempo_mult, g)

    strecke = 0.0

    def _gehe(self, dt, dx, dy, tempo, g):
        if self.blick is not None and (dx or dy):
            self.blick = math.atan2(dy, dx)
        r, vorher = 0.3, (self.x, self.y)
        nx = self.x + dx * tempo * dt
        if self._im_weg(nx, self.y):
            pass
        elif not _blockiert(g, nx, self.y, r, self._stufen_von()):
            self.x = nx
        else:
            self.wander_richtung += math.pi * 0.5 + self.zufall.uniform(-0.5, 0.5)
        ny = self.y + dy * tempo * dt
        if self._im_weg(self.x, ny):
            pass
        elif not _blockiert(g, self.x, ny, r, self._stufen_von()):
            self.y = ny
        else:
            self.wander_richtung += math.pi * 0.5 + self.zufall.uniform(-0.5, 0.5)
        bisher = self.strecke
        self.strecke += math.dist(vorher, (self.x, self.y))
        if self._spiel and self.strecke > bisher:
            self.gang_zeit = self._spiel.zeit
        if self.typ in SCHRITTKLANG:  # Doom: Cyberdemon und Spinnen hoert man kommen
            klang, weite = SCHRITTKLANG[self.typ]
            if self.strecke // weite > bisher // weite:
                sound.abspiele(klang, (self.x, self.y))


@functools.lru_cache(maxsize=None)
def held_gesicht(stufe, miene, blick, gold):
    """Gesicht der Statusleiste, 64x68 aus 32x34 Pixeln: stufe 0 (heil) bis 4 (halb tot),
    miene ruhig/grinst/wut/schmerz/schreck/tot, blick -1/0/1, gold = unverwundbar."""
    s = pygame.Surface((32, 34), pygame.SRCALPHA)
    haut = ((206, 150, 112), (204, 146, 110), (198, 138, 106), (188, 128, 102), (172, 118, 98))[stufe]
    tief, dunkel, hell = (tuple(int(k * f) for k in haut) for f in (0.5, 0.74, 1.0))
    licht = tuple(min(255, int(k * 1.2)) for k in haut)
    haar, blut, blut_tief = (64, 44, 30), (176, 18, 16), (104, 8, 10)
    pygame.draw.rect(s, tief, (10, 27, 12, 7))                                  # Hals
    pygame.draw.polygon(s, (58, 66, 48), [(2, 34), (8, 30), (24, 30), (30, 34)])  # Kragen
    pygame.draw.ellipse(s, tief, (2, 13, 5, 9))                                 # Ohren
    pygame.draw.ellipse(s, tief, (25, 13, 5, 9))
    pygame.draw.polygon(s, tief, [(5, 5), (27, 5), (28, 20), (24, 28), (19, 32), (13, 32), (8, 28), (4, 20)])
    pygame.draw.polygon(s, dunkel, [(6, 6), (26, 6), (26, 20), (22, 27), (18, 30), (14, 30), (9, 27), (6, 20)])
    pygame.draw.polygon(s, hell, [(7, 7), (22, 7), (23, 19), (19, 26), (13, 27), (9, 24), (7, 19)])
    pygame.draw.rect(s, licht, (9, 9, 9, 2))                                    # Stirn
    pygame.draw.polygon(s, haar, [(4, 13), (4, 5), (9, 1), (22, 0), (28, 5), (28, 13), (26, 8), (20, 6), (11, 6), (6, 8)])
    pygame.draw.line(s, (98, 70, 46), (9, 3), (20, 2))
    zu = miene == "tot"
    schmerz = miene == "schmerz"
    for x, wange in ((8, 7), (18, 18)):  # Augen
        pygame.draw.rect(s, tief, (x - 1, 13, 7, 5))
        geschwollen = stufe >= 3 and x == 18  # das eine Auge schwillt zu
        if zu or schmerz or geschwollen:
            pygame.draw.line(s, (40, 14, 14), (x, 16), (x + 4, 15 if schmerz else 16))
            if geschwollen:
                pygame.draw.rect(s, (112, 44, 66), (x - 1, 17, 7, 2))
        else:
            pygame.draw.rect(s, (255, 226, 120) if gold else (236, 230, 220), (x, 12, 5, 6) if miene == "schreck" else (x, 14, 5, 3))
            pygame.draw.rect(s, (214, 140, 0) if gold else (34, 60, 84), (x + 1 + blick + (blick > 0), 14, 2, 3))
        pygame.draw.rect(s, licht, (wange, 19, 5, 1))
    zorn = {"grinst": 0, "wut": 2, "schreck": -2}.get(miene, 1)
    pygame.draw.line(s, haar, (7, 12 - abs(zorn)), (13, 12 + zorn), 2)          # Brauen
    pygame.draw.line(s, haar, (18, 12 + zorn), (24, 12 - abs(zorn)), 2)
    pygame.draw.polygon(s, licht, [(15, 13), (17, 13), (18, 21), (13, 21)])     # Nase
    pygame.draw.line(s, tief, (13, 22), (18, 22))
    for x, y in ((9, 25), (11, 28), (14, 29), (18, 29), (21, 27), (23, 24), (8, 22)):  # Stoppeln
        s.set_at((x, y), tief)
    if miene == "grinst":
        pygame.draw.polygon(s, (50, 12, 12), [(9, 23), (23, 23), (20, 27), (12, 27)])
        pygame.draw.rect(s, (238, 232, 214), (11, 24, 10, 2))
    elif miene == "schreck":  # Mund weit offen
        pygame.draw.ellipse(s, (50, 10, 12), (11, 22, 10, 9))
        pygame.draw.rect(s, (238, 232, 214), (13, 23, 6, 1))
    elif miene == "wut":  # gebleckte Zaehne
        pygame.draw.rect(s, (50, 12, 12), (10, 23, 12, 6))
        for x in range(11, 21, 2):
            pygame.draw.line(s, (238, 232, 214), (x, 24), (x, 27))
    elif schmerz or zu:
        pygame.draw.ellipse(s, (50, 10, 12), (11, 23, 10, 6))
        pygame.draw.rect(s, (238, 232, 214), (13, 24, 6, 1))
    else:
        pygame.draw.line(s, (92, 36, 32), (11, 25), (20, 25))
        if stufe >= 2:  # zusammengebissene Zaehne
            pygame.draw.rect(s, (222, 210, 190), (12, 25, 8, 2))
    if stufe >= 1:  # Nasenbluten, Schramme
        pygame.draw.line(s, blut, (17, 22), (17, 24))
        pygame.draw.line(s, blut_tief, (8, 20), (11, 22))
    if stufe >= 2:  # Platzwunde an der Stirn, laeuft uebers Auge
        pygame.draw.line(s, blut_tief, (20, 7), (24, 9), 2)
        pygame.draw.lines(s, blut, False, [(22, 9), (23, 14), (24, 20), (22, 25)])
        pygame.draw.line(s, blut, (13, 22), (12, 28))
    if stufe >= 3:
        pygame.draw.lines(s, blut, False, [(9, 6), (8, 12), (7, 18), (9, 26)], 2)
        pygame.draw.line(s, blut_tief, (14, 27), (14, 32), 2)
        pygame.draw.circle(s, blut, (25, 23), 2)
    if stufe >= 4:  # Haut haengt in Fetzen, der Knochen liegt frei
        pygame.draw.polygon(s, blut_tief, [(5, 17), (11, 19), (12, 25), (8, 26), (5, 21)])
        pygame.draw.polygon(s, KNOCHEN, [(6, 19), (9, 20), (10, 23), (7, 23)])
        pygame.draw.lines(s, blut, False, [(15, 3), (14, 9), (15, 17), (13, 25), (14, 31)], 2)
        pygame.draw.line(s, blut, (20, 27), (21, 33), 2)
    return pygame.transform.scale(s, (64, 68))
