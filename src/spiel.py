"""Robofight: Ego-Perspektiven-Roboter-Shooter (Raycasting) durch ein Gebäude mit 6 Etagen.

Sliding-Collision (Radius 0.28), Hitscan-Schießen mit Mündungsblitz, Schlüssel öffnen Türen,
Heil-/Munitions-Packs, Treppen-Portale, Gegner mit Sichtlinie/Schuss (Laser-Tracer im Renderer).
Waffen-Arsenal (Schritt 20): Pistol/Pulsar, Plasma-MG, Schrot, Rakete — als Pickups einsammelbar,
Wechsel per 1–8 oder Mausrad, getrennte Munitions-Pools.
Zeit läuft ausschließlich aus dt. Zustand: menue -> spiel -> gewonnen | verloren (Rahmen: basis.py).
"""
import functools
import gc
import math
import os
import random

import pygame

from src import engine, highscore, karte, licht, sound, story, texturen
from src.basis import FARBEN, Eingabe, SpielBasis
from src.gegner import ENDGEGNER, MASCHINEN, REIBUNG, SIPPE, STOSS, Gegner, _totenkopf_klein, held_gesicht, wucht
from src.waffen import bild as waffenbild, muendungsfeuer

GESCHWINDIGKEIT = 2.8     # Zellen/s (Gehen)
RENNEN = 2.0              # Doom rennt doppelt so schnell wie es geht
SEITLICH = 0.8            # Doom: Seitwaertsschub 40 gegen 50 vorwaerts (diagonal am schnellsten)
ALARM_WEITE = 14          # Zellen, so weit traegt Schuss-Laerm durch offene Raeume
SCHREIBTEMPO = 24          # Zeichen/s der Textseite nach dem Sieg
WECHSEL_DAUER = 0.4       # Waffe senken und heben
DREHTEMPO = 3.0           # rad/s (Q/E bzw. Pfeile)
MAUS_SENS = 0.0025        # rad pro Mauspixel (X-Achse)
RADIUS = 0.28
SCHADEN = 25
SCHUSS_CD = 0.18
MUNI_START, MUNI_MAX = 50, 200
MUNI_BETRAG = 40
# R28: Railgun — Hitscan mit Durchschlag; Munition ist SELTEN (nur Geheimnische).
RAIL_BETRAG = 6             # Railgun-Zellen pro Geheimnis-Kiste
RAIL_TREFFERRADIUS = 0.45   # senkrechte Abweichung, die der Railstrahl noch trifft
# R27: Plasma-Arsenal — Etagen-Indizes mit Plasma-Munitionsboxen (Etage 2/4/5/7-8),
# Boxen pro Etage und Index des Rifle-Pickups (Etage 5). Deterministisch platziert.
_PLASMA_ETAGEN = (1, 3, 4, 6, 7)
_PLASMA_BOXEN = 2
_PLASMA_RIFLE_ETAGE = 4
HP_MAX = 100
HUD_FELDER = (0, 112, 264, 424, 536, 672, 730, 826, 960)  # Munition, Gesundheit, Waffen, Gesicht, Panzer, Schluessel, Vorraete, Etage
HP_BONUS_MAX = 200  # Doom: Boni und Seelenkern gehen ueber 100 % hinaus
KRAFT_DAUER = {"unverwundbar": 30.0, "anzug": 60.0, "berserk": 1e9,  # Berserk haelt bis zum Levelende
               "unsichtbar": 60.0, "visier": 120.0}
KRAFT_NAMEN = {"unverwundbar": "UNVERWUNDBAR", "anzug": "SCHUTZANZUG", "berserk": "BERSERK",
               "unsichtbar": "UNSICHTBAR", "visier": "LICHTVERSTÄRKER"}
MELDUNG = {"schluessel": "GELBER SCHLÜSSEL", "schluessel_rot": "ROTER SCHLÜSSEL", "schluessel_blau": "BLAUER SCHLÜSSEL",
           "heil": "SANITÄTSPAKET", "heil_klein": "VERBANDSKASTEN +10", "bonus_hp": "HEILTRANK +2", "bonus_panzer": "PANZERSPLITTER +2",
           "seele": "SEELENKERN +100", "mega": "MEGAKERN: ALLES AUF 200", "rucksack": "RUCKSACK VOLLER MUNITION",
           "karte": "LAGEPLAN DER ETAGE", "muni_drop": "MAGAZIN", "mg_drop": "PLASMA-MG", "flinte_drop": "SCHROTFLINTE", "muni_s": "SCHROTPATRONEN", "muni_k": "RAKETENKISTE",
           "muni_z": "ENERGIEZELLEN", "muni_p": "PLASMAZELLEN", "muni_r": "RAILGUN-ZELLEN", "muni": "MUNITION",
           "ruestung_gruen": "GRÜNE PANZERUNG", "ruestung_blau": "BLAUE PANZERUNG"}
RICHTZEIT = (30, 75, 60, 90, 90, 60, 90, 90, 120, 90, 180, 180, 180, 90, 180, 180, 180, 180, 180, 120, 120, 120, 180, 180, 120, 180, 180, 180, 180, 120, 120, 120)  # Sekunden je Etage (Doom: PAR)
UNGEZAEHLT = ("raser", "daemon")  # Doom: Lost Souls zaehlen nicht, sie sprengen sich oder werden nachgelegt
WIEDERKEHR = 30.0  # Nightmare: besiegte Gegner kommen nach so vielen Sekunden zurueck
HEIL_BETRAG = 30
# Ruestung (VERBESSERUNGEN R1, Doom-Stil): Platten absorbieren Schaden, bevor HP greift.
# Typ je Etage: Etage 1-3 gruen (1/3 Absorption, max 100), Etage 4-6 blau (1/2, max 200).
RUESTUNG = {
    "gruen": {"max": 100.0, "klasse": 1, "anteil": 1.0 / 3.0},
    "blau": {"max": 200.0, "klasse": 2, "anteil": 0.5},
}
TUER_RADIUS = 1.05
TUER_FAHRT = 0.3  # Fahrzeit des Panels, wie in engine._zeichne_tueren
TUER_OFFEN = 4.0  # Sekunden, bis eine Tuer ohne Schloss wieder zufaellt
TREPPEN_RADIUS = 0.95  # muss < 1.0 bleiben: Ankunftszelle liegt 1.0 neben dem Portal (kein Sofort-Terueckswitch)
TREPPEN_CD = 2.0
PUNKTE_TUER = 25
PUNKTE_TREPPEN = 50
PUNKTE_KILL = 100
PUNKTE_BOSS = 500
# R6: Geheimwaende — Beruehrungsoeffnung (Euklid-Distanz zur Wandzelle) + Punkte
GEHEIM_AUSLOES_DIST = 0.8
PUNKTE_SECRET= 50
# R18: 100%-Bonus — Etage vollstaendig geraeumt (keine lebenden Gegner + alle Items
# eingesammelt + alle Geheimwaende geoeffnet) gibt es in der Intermission obendrauf
PUNKTE_BONUS100 = 500
# R8: Gefahren-Böden (Doom: Slime/Lava) — Schaden pro Sekunde; die Rüstung absorbiert
# nicht (Ätzendes/Glühendes fräßt sich durch), Sounds sind über _MIN_PAUSE gedrosselt.
GEFAHR_DPS = {"saeure": 6.0, "gluehend": 12.0}

# R12: Multiple Difficulties — Faktoren fuer Gegner-Lebensdauer, Schadensaufnahme
# und Tempo (Lauftempo x f, Schussinterval / f). "normal" (1.0) ist das
# unveraenderte Referenz-Verhalten; die Wahl passiert im Menue (1/2/3 oder
# Pfeiltasten/WASD) und ueberlebt Neustarts wie in Doom.
SCHWIERIGKEITEN = ("sehr_leicht", "leicht", "normal", "schwer", "nightmare")
SCHWIERIGKEITS_NAMEN = {"sehr_leicht": "SEHR LEICHT", "leicht": "LEICHT", "normal": "NORMAL",
                        "schwer": "SCHWER", "nightmare": "NIGHTMARE"}
# "schwer" wie Dooms Ultra-Violence: normale Werte, aber mehr Gegner
SCHWIERIGKEITS_FAKTOREN = {"sehr_leicht": 0.5, "leicht": 0.7, "normal": 1.0, "schwer": 1.0, "nightmare": 1.3}
GEFAHR_FARBE = {"saeure": (86, 214, 92), "gluehend": (255, 96, 26)}
# R5 "Raser": Nahkampf-Splash beim Detosieren (Etagen-Skalierung wie Gegner-Schaden)
RASER_EXPLOSION_SCHADEN = 16.0
RASER_EXPLOSION_RADIUS = 1.4
# R16: Explosive Faesser — Trigger-Radius (Projektil streift das Fass),
# Detonations-Splash/-Radius (NUR Gegner — Autopilot-Sicherheit K5/K8) und
# Anzahltabelle pro Etage-Index (1-5 = Etage 2-6; Etage 1 bleibt sauber,
# damit der passive K5-Testlauf unberuehrt bleibt).
FASS_TRIGGER_RADIUS = 0.5
FASS_LUNTE = 0.2  # s bis zum Nachbarfass
FASS_EXPLOSION_SCHADEN = 128.0  # Doom: 128, linear abfallend bis zum Radius
FASS_EXPLOSION_RADIUS = 2.0
FASS_KOERPER = 0.45  # so nah kommt der Spieler an die Fassmitte
_FAESSER_ANZAHL = {1: 2, 2: 3, 3: 2, 4: 3, 5: 4, 6: 3, 7: 4}  # R25: NG+-Etagen 7-8
SAAT = 7

# ---- Waffen-Arsenal (Schritt 20): Datenblatt; Reihenfolge = Tasten 1–8 (R7: Ionen-Kanone; R17: Saege; R27: Plasma-Rifle; R28: Railgun)
SAEGE_REICHWEITE = 1.3  # R17: Kettensaege — Hieb-Reichweite in Zellen (Nahkampf)

# schaden = Schaden pro Projektil/Pellet, salven = Projektile pro Schuss (Hitscan, keine Projektil-Entitäten)
WAFFEN = (
    {"id": "pistole", "name": "PULSAR",    "schaden": 15, "salven": 1, "cd": 0.30, "streuung": 0.10,
     "kosten": 1, "reichweite": 30.0, "sound": "schuss"},
    {"id": "mg",      "name": "PLASMA-MG", "schaden": 11, "salven": 1, "cd": 0.115, "streuung": 0.10,
     "kosten": 1, "reichweite": 26.0, "sound": "schuss_mg"},
    # Super-Shotgun wie in Doom 2: 20 Kugeln, breite Streuung, langes Nachladen
    {"id": "schrot",  "name": "SUPER-SCHROT", "schaden": 10, "salven": 20, "cd": 1.60, "streuung": 0.195,
     "kosten": 2, "reichweite": 30.0,  "sound": "schuss_schrot", "rueckstoss": 70.0},
    {"id": "rakete",  "name": "RAKETE",    "schaden": 80, "salven": 1, "cd": 0.70, "projektil": 6.5,
     "kosten": 1, "reichweite": 30.0, "sound": "schuss_rakete", "splash": 110, "splash_radius": 2.0,
     "rueckstoss": 34.0},
    # R7 IONEN-KANONE nach den Regeln der BFG9000: starke Kugel, beim Einschlag 40 Strahlen
    # im Viertelkreis VOM SPIELER aus; seltener Fund (max. 1 pro Etage).
    {"id": "ion",     "name": "IONEN-KANONE", "schaden": 160, "salven": 1, "cd": 1.70, "laden": 0.85, "projektil": 7.0,
     "kosten": 40, "reichweite": 30.0, "sound": "schuss_ion",
     "strahlen": 40, "strahl_schaden": 30, "strahl_weite": 16.0, "rueckstoss": 40.0},
    # R17 KETTENSAEGE (Nahkampf): ohne Munition; der Hieb trifft den naechsten Gegner
    # vor dem Spieler mit freier Sichtlinie (keine Salve).
    {"id": "saege",   "name": "KETTENSÄGE", "schaden": 11, "salven": 1, "cd": 0.115,  # Doom: 8,75 Bisse je Sekunde
     "kosten": 0, "reichweite": SAEGE_REICHWEITE, "sound": "saege", "nahkampf": True},
    # R27 PLASMA-RIFLE (Doom-2-Analog): schnelle Kadenz, kleiner Splash am
    # Einschlag; eigener Munitations-Typ "plasma" (dritter Pool).
    {"id": "plasma",  "name": "PLASMA-RIFLE", "schaden": 20, "salven": 1, "cd": 0.10,
     "projektil": 7.5, "splash": 8, "splash_radius": 1.2, "kosten": 1,
     "reichweite": 26.0, "sound": "schuss_plasma"},
    # R28 RAILGUN: Hitscan mit Durchschlag — der Trefferstrahl trifft ALLE Gegner
    # auf der Achse (max. einmal pro Gegner); langer Cooldown, seltene Munition.
    {"id": "railgun", "name": "RAILGUN",     "schaden": 60, "salven": 1, "cd": 1.80,
     "kosten": 3, "reichweite": 40.0,
     "sound": "schuss_railgun", "hitscan": True},
    # Einfache Schrotflinte (Doom: 7 Kugeln, eine Patrone); teilt sich Taste 3 mit der Super-Schrot
    {"id": "flinte",  "name": "SCHROTFLINTE", "schaden": 10, "salven": 7, "cd": 1.0, "streuung": 0.10,
     "kosten": 1, "reichweite": 30.0, "sound": "schuss_schrot", "rueckstoss": 40.0},
    # Doom: bleibt immer; Taste 6 wechselt zwischen Saege und Faust, der Berserker verzehnfacht sie
    {"id": "faust",   "name": "FAUST", "schaden": 12, "salven": 1, "cd": 0.45,
     "kosten": 0, "reichweite": 1.3, "sound": None, "nahkampf": True},
)
def quetsch_hub(zelle, zeit):
    """Hub einer Presse 0.12 (oben) .. 1.0 (am Boden): lauern, zuschlagen, halten, langsam hoch."""
    t = (zeit + zelle[0] * 0.55) % 4.0
    if t < 2.4:
        return 0.12
    if t < 2.65:
        return 0.12 + 0.88 * (t - 2.4) / 0.25
    return 1.0 if t < 3.0 else 1.0 - 0.88 * (t - 3.0)


WAFFEN_INDEX = {w["id"]: i for i, w in enumerate(WAFFEN)}
# Doom: Ist die Waffe leer, kommt die erste geladene aus dieser Reihe; Raketen und Ionen zuletzt
WAFFEN_RANG = ("plasma", "schrot", "mg", "flinte", "pistole", "railgun", "saege", "rakete", "ion", "faust")
WAFFEN_AMMO = {"mg": 48, "schrot": 24, "rakete": 5, "ion": 40, "plasma": 36, "railgun": 6, "flinte": 8}  # R7/R28: Munition pro Pickup; keine Saege (unbegrenzt)

# R21/R27/R28: Munitions-Typen — jede Waffe verbraucht ihren Typ-Pool.
# Schroten, Raketen (wie in Doom knapp und hoechstens 50), Energie-Zellen (Pistole/MG), Plasma
# (Plasma-Rifle und Ionen-Kanone, wie in Doom geteilt) und Rail (Railgun, R28 — selten, nur Geheimnische);
# die Kettensaege hat keinen Pool (unbegrenzt, R17).
MUNI_TYP = {"pistole": "zelle", "mg": "zelle", "ion": "plasma",
            "schrot": "schrote", "rakete": "raketen", "saege": None,
            "plasma": "plasma", "railgun": "rail", "flinte": "schrote", "faust": None}  # R27/R28: Plasma- + Rail-Pool
VORRAT = {"zelle": "_zellen", "schrote": "_schroten", "raketen": "_raketen", "plasma": "_plasma", "rail": "_rail"}
KISTEN = {"muni_z": ("zelle", MUNI_BETRAG), "muni_s": ("schrote", 20), "muni_k": ("raketen", 5),
          "muni_p": ("plasma", MUNI_BETRAG), "muni_r": ("rail", RAIL_BETRAG)}
PUNKTE_WAFFE = 50
_MUND_FARBE = {"pistole": (255, 210, 110), "mg": (130, 225, 255), "schrot": (255, 170, 80), "rakete": (255, 120, 70),
               "ion": (140, 255, 190), "saege": (255, 150, 60), "plasma": (120, 200, 255),
               "railgun": (200, 130, 255), "flinte": (255, 190, 110)}  # R17/R27/R28

# Schriften (DESIGN.md): Bahnschrift als Titel/Label, Consolas Bold für Live-Zahlen.
_SCHRIFT_PFDE = (r"C:\Windows\Fonts\bahnschrift.ttf", r"C:\Windows\Fonts\arialbd.ttf")
_MONO_PFDE = (r"C:\Windows\Fonts\consolab.ttf", r"C:\Windows\Fonts\courbd.ttf")
_vignette = None


def _boss_rush_roster():
    """R32: Fixes Boss-Roster fuer den Boss-Rush — alle Bosse, die der Spieler
    bisher gestellt: Mini-Bosse der Etagen 2-5 (Index 1-4; dieselbe
    deterministische Auswahl wie _etage_laden — nach Position sortierte
    Kandidaten, jede i-te mit i % 3 == 1), danach die Hauptbosse von Etage 6
    (Index 5) und Etage 8 (Index 7). Eintraege: (rolle, basis_typ, etage).
    Reihenfolge fix, KEIN RNG."""
    roster = []
    for ei in range(1, 5):
        kandidaten = sorted(((x, y, t) for (x, y), t in karte.KARTEN[ei]["gegner"]
                             if t in ("leicht", "schwer")), key=lambda p: (p[1], p[0]))
        for i, (_x, _y, t) in enumerate(kandidaten):
            if i % 3 == 1:
                roster.append(("mini", t, ei))
    for ei in (5, 7):
        roster.append(("boss", "boss", ei))
    roster.append(("kern", "kern", 7))  # Doom 2, letztes Level: das Hirn hinter allem
    return roster


def _aufhellen(bild, k):
    """Wie Dooms Gamma: v + k * v * (255 - v) / 255 hebt die Mitten, Schwarz und Weiss bleiben."""
    plus = pygame.Surface(bild.get_size(), 0, bild)
    plus.fill((255, 255, 255))
    plus.blit(bild, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    plus.blit(bild, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
    plus.fill((int(255 * k),) * 3, special_flags=pygame.BLEND_RGB_MULT)
    bild.blit(plus, (0, 0), special_flags=pygame.BLEND_RGB_ADD)


def _seite(screen, y=0.5):
    """960x540 aus der Mitte (y=1: vom unteren Rand) eines groesseren Bilds: dafuer sind Texte und Leiste gesetzt."""
    w, h = screen.get_size()
    return screen if (w, h) == (960, 540) else screen.subsurface(((w - 960) // 2, int((h - 540) * y), 960, 540))


def _fuellen(screen, bild):
    """Kulisse auf das ganze Bild ziehen."""
    screen.blit(bild if bild.get_size() == screen.get_size() else pygame.transform.scale(bild, screen.get_size()), (0, 0))


def _farbfilter(screen):
    """Rot-Gruen-Schwaeche: der Rot-Gruen-Unterschied wandert in den Blaukanal (Rot wird
    magenta, Gruen gelblich). Wirkt aufs fertige Bild, also auf HUD, Boeden und Gegner zugleich."""
    # Ohne numpy: die Bildbytes (B G R X) um 2 bzw. 1 Byte versetzt gelesen legen Rot bzw. Gruen
    # in den Blaukanal. Die Maske per blit statt fill, denn fill mit Mischmodus kostet das 25-fache.
    groesse = screen.get_size()
    daten = screen.get_buffer().raw
    mehr = pygame.image.frombuffer(daten[2:] + b"\0\0", groesse, "BGRA")
    gruen = pygame.image.frombuffer(daten[1:] + b"\0", groesse, "BGRA")
    weniger = gruen.copy()
    weniger.blit(mehr, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    mehr.blit(gruen, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    halbes_blau = pygame.Surface(groesse, 0, 32)
    halbes_blau.fill((0, 0, 128))
    for f, modus in ((mehr, pygame.BLEND_RGB_ADD), (weniger, pygame.BLEND_RGB_SUB)):
        f.blit(halbes_blau, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        screen.blit(f, (0, 0), special_flags=modus)


def aufprall(art):
    """Effekt, mit dem ein Geschoss zerplatzt."""
    if art in ("boss", "rakete"):
        return "explosion"
    return {"tuermer": "aufprall_blau", "plasma": "aufprall_blau", "saeure": "aufprall_gruen",
            "ion": "aufprall_gruen_gross"}.get(art, "aufprall_feuer")


class Spiel(SpielBasis):
    TITEL = "Robotic Apocalypse"
    jedes_format = True
    HILFE = "WASD bewegen · Maus oder Q/E umsehen · Umschalt langsam · Leertaste/Klick schießt · 1–8/Mausrad Waffe · F6/F9 speichern/laden"

    saat = SAAT

    # R34: Zeilen des Options-Panels (Pause -> O), in dieser Reihenfolge
    OPTIONEN_REIHEN = ("sfx", "musik", "shake", "zielhilfe", "maus", "dauerlauf", "farbenblind", "hell")
    OPTIONEN_NAMEN = {"sfx": "SFX-LAUTSTÄRKE", "musik": "MUSIK-LAUTSTÄRKE", "shake": "SCREENSHAKE",
                      "zielhilfe": "ZIEL-HILFELINIE", "maus": "MAUS-EMPFINDLICHKEIT", "dauerlauf": "IMMER RENNEN",
                      "farbenblind": "FARBENBLIND-MODUS", "hell": "HELLIGKEIT"}

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.erfolge, self._toasts = highscore.erfolge_laden(), []  # schon im Menue sichtbar

        self.optionen = highscore.optionen_laden()  # schon im Titelmenue aenderbar

    def neu(self) -> None:
        self.zufall = random.Random(getattr(self, "saat", SAAT))
        self._etage_schild = 0.0  # R33: Etagen-Schild (wird in _etage_laden gesetzt)
        self._intro_karte = 0     # R33: Index der aktuellen Intro-Karte
        # R34: Options-Menue (persistiert in highscore.json); die Lautheits-
        # Faktoren wirken sofort auf den Sound (headless: harmlose No-Ops)
        self.optionen = highscore.optionen_laden()
        self.optionen_an = False  # Options-Panel im Pause-Menue offen?
        self._option_idx = 0      # gewaehlte Zeile im Options-Panel
        sound.setze_sfx_faktor(self.optionen["sfx"])
        sound.setze_musik_faktor(self.optionen["musik"])
        # Eigene Kopie der Karten: geoeffnete Türen pro Spiel zuruecksetzen (Neustart = frisches Gebaeude).
        self._gittere = [karte.Gitter(f["gitter"], getattr(f["gitter"], "hoehen", ()), e) for e, f in enumerate(karte.KARTEN)]
        self.etage = 0
        sx, sy = karte.KARTEN[0]["start"]
        self.pos = (sx + 0.5, sy + 0.5)
        self.winkel = 0.0
        self.hp = HP_MAX
        self.ruestung = 0.0     # Ruestungspunkte (R1)
        self.ruestung_klasse = 0  # 0 = keine, 1 = gruen, 2 = blau
        # Waffen-Arsenal (Schritt 20): besessene Waffennamen, gewählter Index, Munitions-Pools je Waffe
        self.waffen = ["pistole"]
        self.waffe_idx = 0
        # R21: Munitions-Pools — Schroten, Raketen, Zellen (Pistole/MG/Ionen),
        # R27: Plasma (Plasma-Rifle) und R28: Rail (Railgun). Jede Waffe verbraucht
        # ihren Typ-Pool.
        self._schroten = 0
        self._raketen = 0
        self._zellen = 0
        self._plasma = 0
        self._rail = 0
        self.muni_max = MUNI_MAX  # Rucksack verdoppelt
        self.munition = MUNI_START  # schreibt in den Pool der Pistole (= Zellen)
        # R32: Boss-Rush-Zustand zuruecksetzen (Bonusrunde laeuft nur pro Durchlauf)
        self.boss_rush = False
        self._rush_roster = []
        self._rush_idx = 0
        self._rush_warte = 0.0
        self.schluessel = 0
        self.tempo = [0.0, 0.0]  # Geschwindigkeit (Zellen/s) — Doom-Traegheit
        self.z = self.z_sicht = self.vz = 0.0  # Fusshoehe, geglaettete Sichthoehe, Falltempo
        self._jagd = (None, -9.0, {})  # Zelle, Zeit, Abstandsfeld zum Spieler
        self.tod_zeit = {}       # (x, y) des Kadavers -> Todeszeit (Umfall-Animation)
        self._waffe_alt = 0      # Waffe vor dem laufenden Wechsel
        self._waffe_gezeigt = 0
        self.wechsel_zeit = -9.0
        self._waffentaste = -1
        self._nachladen_ab = None  # Zeitpunkt des Nachlade-Klackens der Super-Shotgun
        self.gegner = []
        self.items = []
        self.faesser = []  # R16: explosive Faesser (dynamisch — pro Etage neu platziert)
        self.deko, self.kloetze = [], []  # Dekostuecke der Etage und die Orte der festen darunter
        self._etage_laden()
        self.schuss_cd = 0.0
        self.treppen_cd = 0.0
        self.letzter_schuss = -9.0
        self.autopilot_modus = "spiel"
        self._auto = {}
        # Visuelle Zustände (rein Optik, keine Spiellogik)
        self.effekte = []
        self.projektile = []  # R9: sichtbare Gegner-Projektile mit Flugzeit
        self.decals = []  # Step 16: persistente Floor-Decals (pro Etage getaggt)
        self.tote = []  # R20: Kadaver-Decals (pro Etage getaggt, Cap 24; AI-Entfernung bleibt sofort)
        self.tuer_zu = {}  # (etage, cx, cy) -> Zeit, zu der die offene Tuer wieder geschlossen ist
        self.tuer_anim = {}  # Step 19: (etage, cx, cy) -> (oeffen_zeit, flae_achse) fuer das Hochfahr-Panel
        self.treffer_zeit = -9.0
        self.schaden_zeit = -9.0
        self.aufnahme_zeit = -9.0  # goldenes Aufblitzen beim Aufsammeln
        self._waffe_neu = self._schreck = self._salve_ab = -9.0  # fuers Gesicht: neue Waffe, schwerer Treffer, Beginn des Dauerfeuers
        # Automap (R3): Tab schaltet ein/aus; _besucht markiert erkundete Zellen (etage-getaggt)
        self.automap_an = False
        self._automap_prev = False
        self._besucht = set()
        # Musik (R11): M schaltet den prozeduralen Soundtrack ein/aus
        self._musik_prev = False
        # Intermission (R4): Statistik-Pause nach jedem Etagenwechsel (Doom-Stil)
        self._intermission = None
        self._etage_kills = 0
        self._etage_items = 0
        self._etage_punkte = 0
        # Aufloesungs-Umschaltung (Step 16b: F1/F2; Step 21: F3)
        self._f1_prev = False
        self._f2_prev = False
        self._f3_prev = False
        self._f4_prev = False
        self._f5_prev = False
        self._aufloesung_zeit = -9.0
        self._aufloesung_text = ""
        self._secret_zeit = -9.0      # R6: HUD-Meldung "GEHEIMNIS GEFUNDEN!"
        # R6-FIX (R17): _geheim NICHT hier zuruecksetzen — _etage_laden() (oben
        # aufgerufen) fuellt die Liste mit den Geheimwaenden dieser Etage. Das
        # Zuruecksetzen HIER loeschte sie nach dem Laden, sodaß die Geheimwand
        # von Etage 1 im Spielstart nie beruehrungsgeoeffnet werden konnte.

    # ---- Etage / Karte
    @property
    def gitter(self):
        return self._gittere[self.etage]

    @property
    def waffe_blitzt(self):
        """Wirft der Schuss Licht in den Raum? Die Faust nicht."""
        return WAFFEN[self.waffe_idx]["id"] != "faust"

    @property
    def munition(self):
        """Munition der aktiven Waffe (Akzeptanzkriterium K3 liest s.munition).
        R21: liest den Typ-Pool der aktiven Waffe — Schroten oder Zellen;
        die Kettensaege hat keinen Pool (liefert 0)."""
        return self._muni_von(WAFFEN[self.waffe_idx]["id"])

    @munition.setter
    def munition(self, wert):
        typ = MUNI_TYP[WAFFEN[self.waffe_idx]["id"]]
        if typ is not None:  # R21: Kettensaege — kein Pool zum Beschreiben
            setattr(self, VORRAT[typ], max(0, int(wert)))

    def _muni_von(self, wid):
        """R21: Munition im Typ-Pool, den die Waffe wid verbraucht (0 ohne Pool)."""
        typ = MUNI_TYP.get(wid)
        return 0 if typ is None else getattr(self, VORRAT[typ])

    def _grenze(self, typ):
        """Doom: 200 Kugeln, 50 Schrote, 50 Raketen, 300 Zellen; der Rucksack verdoppelt alles."""
        return int(self.muni_max * {"schrote": 0.25, "raketen": 0.25, "plasma": 1.5}.get(typ, 1))

    def _einlagern(self, typ, betrag):
        setattr(self, VORRAT[typ], min(self._grenze(typ), getattr(self, VORRAT[typ]) + betrag * self._ernte))

    @property
    def _ernte(self):
        """Doom: Auf der leichtesten und der haertesten Stufe bringt jeder Munitionsfund das Doppelte."""
        return 2 if self.schwierigkeit in ("sehr_leicht", "nightmare") else 1

    def _muni_geben(self, wid, betrag):
        """R21: Gibt betrag in den Typ-Pool von wid (gedeckelt bei MUNI_MAX;
        ohne Pool ein No-op)."""
        typ = MUNI_TYP.get(wid)
        if typ is not None and betrag > 0:
            self._einlagern(typ, betrag)

    def _etage_laden(self, abrechnung=False):
        if karte.KARTEN[self.etage]["himmel"]:
            texturen.himmel(self.etage)  # 45 ms: hier statt beim ersten Blick nach draussen
        self._spur = set()  # Teleporter, durch die der Spieler gegangen ist
        f = karte.KARTEN[self.etage]
        # R4: Etagen-Statistik fuer die Intermission zuruecksetzen
        self._etage_kills = 0
        self._etage_items = 0
        self._etage_punkte = 0
        self._etage_schild = 2.6  # R33: Etagen-Schild beim Betreten zeigen
        self._unversehrt = True  # Erfolg "Unberuehrt"
        self._etage_start = (getattr(self, "zeit", 0.0), getattr(self, "punkte", 0))
        self.kraft = {}  # Power-up -> Endzeit; gilt nur im laufenden Level
        self._quetsch_zeit = -9.0
        self._ladung = None  # Ionen-Kanone: Zeitpunkt, zu dem der aufgeladene Schuss losgeht
        self.farbschluessel = []  # "rot"/"blau"; gelten wie in Doom im ganzen Level
        self._rueckkehr = []  # Nightmare und Einfall: (Zeit, typ, x, y)
        self._einfall_offen = list(self._feld_teile("einfall"))
        self._koeder_offen = list(self._feld_teile("koeder"))
        self._gefecht_bis = -1.0
        self._lunten = {}  # Fass -> Zeitpunkt, zu dem die Kette es erreicht
        self.gegner = [Gegner(typ, x, y, self.zufall, self.etage) for (x, y), typ in f["gegner"]]
        # R14: Mini-Bosse auf Etage 2-5 (Index 1-4): jeder 3. passende Gegner
        # (leicht/schwer, nach Position sortiert — deterministisch, KEIN
        # RNG-Zug) wird zum Mini-Boss. Etage 6 (Boss-Etage, Index 5) und
        # Etage 1 bleiben sauber. Upgrade VOR der Schwierigkeits-Skalierung,
        # damit diese auch auf Mini-Bosse wirkt (R12/R13).
        if 1 <= self.etage <= 4:
            kandi = sorted((g for g in self.gegner if g.typ in ("leicht", "schwer")),
                           key=lambda g: (g.y, g.x))
            for i, g in enumerate(kandi):
                if i % 3 == 1:
                    g.werde_mini()
        for i, g in enumerate(self.gegner):
            g.z = karte.hoehe(self.gitter, g.x, g.y)
            g.taub = self.etage >= 6 and i % 2 == 1 and g.typ not in ENDGEGNER
        self._aufzuege = [[zelle, oben, 0.0] for zelle, oben in f["aufzuege"]]  # Zelle, Hoehe, Wartezeit unten
        self._schalter = list(f["schalter"])
        self._senkt = []  # Podeste, die gerade herunterfahren
        self._waechst = []  # Treppenstufen (Zelle, Hoehe), die nacheinander hochfahren
        self.z = self.z_sicht = karte.hoehe(self.gitter, *self.pos)
        self._gegnerzahl_anpassen()
        # R12: Schwierigkeits-Skalierung — Lebensdauer und Tempo der Gegner.
        # R13: Faktor = Schwierigkeit x New Game+ (1.5). Normal ohne NG+ (f=1.0)
        # laeuft durch den Kurzschluss exakt wie bisher (bit-identisch).
        fk = self.kampffaktor
        if fk != 1.0:
            for g in self.gegner:
                g.max_hp = max(1, int(round(g.max_hp * fk)))
                g.hp = g.max_hp
                g.tempo_mult = fk
        self.items = [(x + 0.5, y + 0.5, "schluessel") for x, y in f["schluessel_p"]]
        self.items += [(x + 0.5, y + 0.5, "heil") for x, y in f["heile"]]
        # R21: Munita-Kisten typisiert — deterministisch nach Zell-Paritaet
        # (gerades x+y -> Schroten, ungerades -> Zellen; KEIN RNG).
        self.items += [(x + 0.5, y + 0.5,
                        "muni_s" if (x + y) % 2 == 0 else "muni_z")
                       for x, y in f["muni"]]
        # R28: Railgun-Zellen aus Geheimnischen — feste Liste (keine Paritaet-Typisierung)
        self.items += [(x + 0.5, y + 0.5, "muni_r") for x, y in f.get("railgun_zellen", [])]
        self.items += [(x + 0.5, y + 0.5, "waffe_" + wid) for x, y, wid in f["waffen"]]
        # Ruestungspacks (R1): Typ je Etage (Etage 1-3 gruen, Etage 4-6 blau)
        r_typ = "blau" if self.etage >= 3 else "gruen"
        self.items += [(x + 0.5, y + 0.5, "ruestung_" + r_typ) for x, y in f["ruestungen"]]
        self.items += [(x + 0.5, y + 0.5, art) for x, y, art in f["extras"]]
        # R6: Geheimwaende dieser Etage (Liste wird beim Oeffnen abgebaut)
        self._geheim = list(f["geheim"])
        self._hinterhalt = list(f["hinterhalt"])  # Monsterkammern, gehen beim Schluessel auf
        # R8: Gefahren-Böden dieser Etage — (x, y) -> "saeure"/"gluehend"
        self.gefahren = {(x, y): art for (x, y, art) in f["gefahren"]}
        # R27: Plasma-Arsenal — Rifle-Pickup auf Etage 5 (Index 4) und Plasma-Muni-
        # boxen auf Etagen 2/4/5/7-8 (Index 1/3/4/6/7). Deterministisch: freie
        # Zellen im Reihenlauf (KEIN RNG). Liegt vor dem NG+-Block, damit dessen
        # Zusatz-Items diese Zellen meiden.
        if self.etage in _PLASMA_ETAGEN or self.etage == _PLASMA_RIFLE_ETAGE:
            # Raketenkisten zaehlen nicht mit: der Reihenlauf traefe sonst andere, teils unerreichbare Zellen
            belegt = {(int(ix), int(iy)) for ix, iy, art in self.items if art != "muni_k"} | set(self.gefahren) | self._gesperrt()
            frei = [(x, y) for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE)
                    if self.gitter[y][x] not in karte.SOLID and (x, y) not in belegt]
            if self.etage == _PLASMA_RIFLE_ETAGE and len(frei) > 2:
                rx, ry = frei[len(frei) // 2]
                self.items.append((rx + 0.5, ry + 0.5, "waffe_plasma"))
                frei = [z for z in frei if z != (rx, ry)]
            if self.etage in _PLASMA_ETAGEN and frei:
                schritt = max(1, len(frei) // _PLASMA_BOXEN)
                for bx, by in frei[::schritt][:_PLASMA_BOXEN]:
                    self.items.append((bx + 0.5, by + 0.5, "muni_p"))
        # R13: Bessere Pickups (New Game+) — zusaetzliche Heil-/Munipacks auf
        # deterministischen freien Zellen (Zeilenlauf, jede k-te Zelle, KEIN RNG;
        # "ab Etage 1" = jede Etage, incl. Etage 1). Belegt = Items + Gefahren.
        if self.ng_plus:
            belegt = {(int(ix), int(iy)) for ix, iy, _ in self.items} | set(self.gefahren) | self._gesperrt()
            frei = [(x, y) for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE)
                    if self.gitter[y][x] not in karte.SOLID and (x, y) not in belegt
                    and karte.hoehe(self.gitter, x + 0.5, y + 0.5) < 0.5]  # Podeste sind oft nicht begehbar
            anzahl = 4 + self.etage
            schritt = max(1, len(frei) // anzahl)
            for i, (x, y) in enumerate(frei[::schritt][:anzahl]):
                # R21: Zusatz-Munita ebenfalls typisiert (Paritaet wie die Karten-Munis)
                art = "heil" if i % 2 == 0 else ("muni_s" if (x + y) % 2 == 0 else "muni_z")
                self.items.append((x + 0.5, y + 0.5, art))
        # R18: 100%-Bonus — Totals dieser Etage snappen (nach NG+-Zusatz-Items;
        # Faesser zaehlen nicht als Items). Die Zaehler laufen im Spiel:
        # _etage_items waechst beim Einsammeln, _geheim schrumpft beim Oeffnen.
        arten = [g.typ for g in self.gegner] + [t for h in self._hinterhalt for t in h[2]] \
            + list(self._einfall_offen) + [t for k in self._koeder_offen for t in k[1]]
        self._etage_total = {"gegner": sum(t not in UNGEZAEHLT for t in arten), "items": len(self.items),
                             "geheim": len(self._geheim)}
        # R16: Explosive Faesser — 2-4 feste, deterministische Positionen pro
        # Etage (Index 1-5 = Etage 2-6). Belegt = Items + Gefahren + Prop-Zellen
        # + Start-/Ankunfts-/Treppen-Zellen. KEIN RNG (Reihenlauf + Schritt).
        self.faesser = [(x + 0.5, y + 0.5) for x, y in f.get("faesser", ())]
        anzahl = _FAESSER_ANZAHL.get(self.etage, 0)
        if anzahl:
            belegt = {(int(ix), int(iy)) for ix, iy, _ in self.items} | set(self.gefahren) | self._gesperrt()
            belegt |= {(int(px), int(py)) for px, py, _ in karte.props(self.etage)}
            for feldname in ("hoch", "runter", "start", "ankunft"):
                wert = f.get(feldname)
                if not wert:
                    continue
                for zelle in (wert if isinstance(wert, list) else [wert]):
                    belegt.add((int(zelle[0]), int(zelle[1])))
            frei = [(x, y) for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE)
                    if self.gitter[y][x] not in karte.SOLID and (x, y) not in belegt
                    # nicht dort, wo ein Hinterhalt aufgeht oder man die Etage betritt
                    and all(math.hypot(x - ax, y - ay) > 4.5 for ax, ay in f["schluessel_p"] + [karte.ANKUNFT[self.etage]])]
            schritt = max(1, len(frei) // (anzahl * 3))
            fest = []
            for i in range(0, len(frei), schritt):
                neu = next((z for z in frei[i:] if z not in fest and karte.umgehbar(self.gitter, fest, [z])), None)
                if neu and len(fest) < anzahl:
                    fest.append(neu)
            self.faesser = [(x + 0.5, y + 0.5) for x, y in fest]
        self._deko_aufstellen(f)
        # R9: Alte Gegner-Projektile der vorherigen Etage verwerfen
        self.projektile = []
        # R11: Soundtrack der neuen Etage (themenbezogen, spannung setzt auf ruhigen Grundton)
        self._nebel = self._sichtweite()
        if abrechnung:  # danach startet _abrechnung_zu die Musik
            sound.musik_vorbauen(self.etage)
        else:
            sound.musik_etage(self.etage)

    # ---- R9: Gegner-Projektile (sichtbar, mit Flugzeit — Doom-Anmutung)
    def projektil_feuern(self, x, y, ziel, schaden, art="feuer", speed=6.8, von=None, waffe=None):
        """R9: Sichtbares Projektil spawnen. Laeuft GRADE auf die Zielposition zum
        Feuerzeitpunkt zu — kein Homing: wer ausweicht, wird verfehlt.
        von = Schuetze (Gegner oder dieses Spiel); waffe = Eintrag aus WAFFEN bei Spielerschuessen."""
        if len(self.projektile) >= 80 and von is not self:  # der eigene Schuss hat schon Munition gekostet
            return
        dx, dy = ziel[0] - x, ziel[1] - y
        d = math.hypot(dx, dy)
        if d < 0.05:
            return
        z = zz = karte.hoehe(self.gitter, x, y)
        if von is self:  # Doom zielt senkrecht selbst: auf den ersten Koerper in Schussrichtung
            k, d = self._strahl(x, y, math.atan2(dy, dx), 20.0)
            if hasattr(k, "typ"):
                zz = karte.hoehe(self.gitter, k.x, k.y)
            dx, dy = dx / math.hypot(dx, dy) * d, dy / math.hypot(dx, dy) * d
        else:
            if self.schwierigkeit == "nightmare":
                speed *= 1.5  # Doom: "fast monsters"
            zz = karte.hoehe(self.gitter, *ziel)
            a = self._zielfehler(von)
            dx, dy = dx * math.cos(a) - dy * math.sin(a), dx * math.sin(a) + dy * math.cos(a)
        self.projektile.append({"x": x, "y": y, "z": z, "vz": (zz - z) * speed / max(d, 0.3),
                                "vx": dx / d * speed, "vy": dy / d * speed,
                                "schaden": float(schaden), "art": art,
                                "zeit": self.zeit, "von": von, "waffe": waffe})

    def _projektil_update(self, dt):
        """R9: Projektile bewegen. Gegner-Projektile treffen Spieler UND andere Gegner
        (Infighting, gleiche Art ist immun wie in Doom); Spieler-Projektile explodieren."""
        g = self.gitter
        alle, self.projektile = self.projektile, []
        bleibend = []
        for p in alle:
            if self.zeit - p["zeit"] > 6.0:
                continue  # Lebensdauer abgelaufen
            von, waffe = p.get("von"), p.get("waffe")
            if p.get("sucht"):  # Zielsuchrakete: dreht begrenzt nach, enge Haken schuetteln sie ab
                soll = math.atan2(self.pos[1] - p["y"], self.pos[0] - p["x"])
                ist = math.atan2(p["vy"], p["vx"])
                da = (soll - ist + math.pi) % (2.0 * math.pi) - math.pi
                ist += max(-1.4 * dt, min(1.4 * dt, da))
                v = math.hypot(p["vx"], p["vy"])
                p["vx"], p["vy"] = math.cos(ist) * v, math.sin(ist) * v
                if int((self.zeit - p["zeit"]) * 12) != int((self.zeit - dt - p["zeit"]) * 12):
                    self._effekt(p["x"], p["y"], "rauch")  # Doom: nur die lenkenden rauchen
            nx = p["x"] + p["vx"] * dt
            ny = p["y"] + p["vy"] * dt
            cx, cy = int(nx), int(ny)
            if not (0 <= cx < karte.KARTE_BREITE and 0 <= cy < karte.KARTE_HOEHE) \
                    or g[cy][cx] in karte.SOLID or karte.hoehe(g, nx, ny) > p.get("z", 0.0) + 0.4:
                if waffe:
                    self._projektil_knall(p)
                    self._scheibe_getroffen(nx, ny)
                else:
                    wucht = p["art"] == "boss"
                    self._effekt(nx, ny, aufprall(p["art"]))
                    sound.abspiele("explosion" if wucht else "projektil_einschlag", (nx, ny))
                    if wucht:  # Doom: seine Raketen schaden auch, wenn sie neben einem einschlagen
                        self._flaechenschaden(p["x"], p["y"], p["schaden"], 1.5, ausser=von)
            else:
                p["x"], p["y"] = nx, ny
                p["z"] = min(1.4, p.get("z", 0.0) + p.get("vz", 0.0) * dt)
                ziel = next((o for o in self.gegner if o is not von and o.hp > 0
                             and math.hypot(o.x - nx, o.y - ny) < o.radius + 0.06), None)
                if ziel is not None and waffe:
                    self._projektil_knall(p, ziel)
                elif ziel is not None and von is not None:
                    self._effekt(nx, ny, aufprall(p["art"]))
                    if SIPPE.get(ziel.typ, ziel.typ) != SIPPE.get(von.typ, von.typ):
                        self.gegner_treffer(ziel, p["schaden"], von)
                elif self._fass_trigger(nx, ny):  # R16: Projektil streift ein Fass -> Detonation
                    pass
                elif not waffe and math.hypot(nx - self.pos[0], ny - self.pos[1]) < 0.42:
                    self.nimm_schaden(p["schaden"], (nx - p["vx"], ny - p["vy"]))
                    self._effekt(nx, ny, aufprall(p["art"]))
                else:
                    bleibend.append(p)
            if self.gitter is not g or self.zustand not in ("spiel", "boss_rush"):
                return  # Boss gefallen: Arena/Endbild hat die Projektile verworfen
        self.projektile = bleibend

    # ---- Simulation
    def aktualisiere(self, dt, e):
        # R4: Intermission pausiert die Welt; aktion/klick (oder 1,5 s) fuehren weiter,
        # damit der Autopilot nicht haengen bleibt. Im echten Fenster wie in Doom: der erste
        # Tastendruck zeigt alles, der zweite geht weiter (gehaltenes Feuer zaehlt nicht).
        if self._intermission is not None:
            st = self._intermission
            seit = self.zeit - st["zeit"]
            if self.statistik_wartet and not self.vorfuehrung:
                druck = e.aktion or e.klick
                neu, st["gedrueckt"] = druck and not st.get("gedrueckt", True), druck
                if neu and seit < 4.0:
                    st["zeit"] -= 4.0
                elif neu:
                    self._abrechnung_zu()
            elif (seit > 0.4 and (e.aktion or e.klick)) or seit > 1.5:  # Dauerfeuer ueberspringt nicht sofort
                self._abrechnung_zu()
            return
        self._aufloesung_wechsel()
        self._automap_wechsel(e)
        self._musik_wechsel()
        self._musik_spannung_pruefen()
        self._besucht_aktualisieren()
        sound.ohr = (*self.pos, self.winkel)
        if self._etage_schild > 0.0:  # R33: Etagen-Schild blendet nach 2,6 s aus
            self._etage_schild = max(0.0, self._etage_schild - dt)
        if self._ladung is None:  # Doom: waehrend des Aufladens kein Waffenwechsel
            self._waffen_wechsel(e)
        # Auto-Fallback: aktive Waffe kann nicht schoessen (Munition leer) -> zu einer Waffe mit
        # Munition wechseln, damit der Spieler nie mit leerer Hand wartet (wichtig auch fuer den
        # Autopiloten, dessen Waffe-Wahl bei manchen Testpfaden nicht durchkommt).
        # Doom: Die Faust aus Not weicht wieder, sobald etwas geladen ist.
        if self._ladung is None and (self.munition < WAFFEN[self.waffe_idx]["kosten"]
                                     or self._notfaust and self.waffe_idx == WAFFEN_INDEX["faust"]):
            wid = next(w for w in WAFFEN_RANG if w == "faust" or w in self.waffen
                       and self._muni_von(w) >= WAFFEN[WAFFEN_INDEX[w]]["kosten"])  # R21: Typ-Pool
            self.waffe_idx, self._notfaust = WAFFEN_INDEX[wid], wid == "faust"
        self.winkel += (int(e.drehe_rechts) - int(e.drehe_links)) * DREHTEMPO * dt \
            + (e.maus_rel[0] * MAUS_SENS + e.drehung * DREHTEMPO * dt) * (0.2 + 1.6 * self.optionen["maus"])
        self._laufen(dt, e)
        self._hoehe_folgen(dt)
        ziel = self._sichtweite()
        self._nebel += max(-5.0 * dt, min(5.0 * dt, ziel - self._nebel))
        self._mechanik(dt)
        if self._nachladen_ab is not None and self.zeit >= self._nachladen_ab:
            self._nachladen_ab = None
            sound.abspiele("nachladen")
        self.schuss_cd -= dt
        if self._ladung is not None and self.zeit >= self._ladung:
            self._ladung = None
            self._feuere(WAFFEN[WAFFEN_INDEX["ion"]])
        if self.waffe_idx != self._waffe_gezeigt:  # Doom: alte Waffe senken, neue heben
            self._waffe_alt, self._waffe_gezeigt = self._waffe_gezeigt, self.waffe_idx
            self.wechsel_zeit = self.zeit
            self.schuss_cd = max(self.schuss_cd, WECHSEL_DAUER)
        if (e.aktion or e.klick) and self.schuss_cd <= 0.0 and self.munition >= WAFFEN[self.waffe_idx]["kosten"]:
            self._schiess()
        elif WAFFEN[self.waffe_idx]["id"] == "saege" and self.schuss_cd <= 0.0:
            sound.abspiele("saege_leer")
        self._geheim_pruefen()  # R6: Geheimwaende in Beruehrungsoeffnung
        self._hinterhalt_pruefen()
        self._wiederkehr_pruefen()
        self._gefahr_pruefen(dt)  # R8: Schaden auf Saeure-/Lava-Zellen
        for g in list(self.gegner):  # Kopie: R5 — der Raser entfernt sich selbst bei der Detonation
            g.aktualisiere(dt, self)
        # R9: Gegner-Projektile mit Flugzeit bewegen und Treffer pruefen
        self._fass_ketten()
        self._projektil_update(dt)
        self._items_einsammeln()
        self._tueren()
        self.treppen_cd -= dt
        self._treppen()
        if self.zustand == "boss_rush":
            self._boss_rush_aktualisiere(dt)  # R32: Spawn-Timer + Rundensieg
        if self.hp <= 0:
            self.hp = 0
            self.verloren()

    def _abrechnung_zu(self):
        self._intermission = None
        sound.musik_etage(self.etage)

    def _aufloesung_wechsel(self):
        """F1 = Retro 320x180, F2 = Scharf 480x270, F3 = Hoch 640x360, F5 = Max 960x540 (Step 16b/21/26);
        Kurzhinweis im HUD.
        Tasten-Polling (nicht Eingabe-Feld), damit der gefrorene Testkern unveraendert bleibt."""
        k = pygame.key.get_pressed()
        f1, f2 = bool(k[pygame.K_F1]), bool(k[pygame.K_F2])
        f3 = bool(k[pygame.K_F3])
        f5 = bool(k[pygame.K_F5])
        if f1 and not self._f1_prev and engine.setze_aufloesung("retro"):
            self._aufloesung_text, self._aufloesung_zeit = f"AUFLÖSUNG: RETRO {engine.BREITE}x{engine.HOEHE}", self.zeit
        elif f2 and not self._f2_prev and engine.setze_aufloesung("scharf"):
            self._aufloesung_text, self._aufloesung_zeit = f"AUFLÖSUNG: SCHARF {engine.BREITE}x{engine.HOEHE}", self.zeit
        elif f3 and not self._f3_prev and engine.setze_aufloesung("hoch"):
            self._aufloesung_text, self._aufloesung_zeit = f"AUFLÖSUNG: HOCH {engine.BREITE}x{engine.HOEHE}", self.zeit
        # Step 26: F5 — Max-Aufloesung 960x540 (opt-in; kostet ~40 fps auf schwacheren Geraeten)
        elif f5 and not self._f5_prev and engine.setze_aufloesung("max"):
            self._aufloesung_text, self._aufloesung_zeit = f"AUFLÖSUNG: MAX {engine.BREITE}x{engine.HOEHE}", self.zeit
        # Step 24: F4 — weiche (smoothscale) <-> harte (pixelig) Bildskalaerung
        f4 = bool(k[pygame.K_F4])
        if f4 and not self._f4_prev:
            an = engine.setze_weiche_skalierung(not engine.weiche_skalierung)
            self._aufloesung_text = "WEICHE SKALIERUNG " + ("AN" if an else "AUS")
            self._aufloesung_zeit = self.zeit
        self._f1_prev, self._f2_prev, self._f3_prev, self._f4_prev = f1, f2, f3, f4
        self._f5_prev = f5

    def _automap_wechsel(self, e):
        """R3: Tab schaltet die Automap ein/aus (Tasten-Polling wie die F-Tasten,
        damit der Testkern unveraendert bleibt)."""
        k = pygame.key.get_pressed()
        tab = bool(k[pygame.K_TAB]) or e.karte
        if tab and not self._automap_prev:
            self.automap_an = not self.automap_an
            self._aufloesung_text = "AUTOMAP " + ("AN" if self.automap_an else "AUS")
            self._aufloesung_zeit = self.zeit
        self._automap_prev = tab

    def _musik_wechsel(self):
        """R11: M schaltet den prozeduralen Soundtrack ein/aus (Tasten-Polling
        wie die F-Tasten/Tab, damit der Testkern unveraendert bleibt)."""
        k = pygame.key.get_pressed()
        m = bool(k[pygame.K_m])
        if m and not self._musik_prev:
            an = sound.musik_togglen()
            self._aufloesung_text = "MUSIK " + ("AN" if an else "AUS")
            self._aufloesung_zeit = self.zeit
        self._musik_prev = m

    _gefecht_bis = -1.0

    def _musik_spannung_pruefen(self):
        """R11: Kampfnähe — ist ein wacher Gegner innerhalb von 7 Zellen, laeuft das
        Kampfriff, und danach noch 6 s, damit es nicht staendig neu ansetzt."""
        px, py = self.pos
        naehe = min(((g.x - px) ** 2 + (g.y - py) ** 2
                     for g in self.gegner if g.hp > 0 and g.wach), default=99.0)
        if naehe < 49.0:
            self._gefecht_bis = self.zeit + 6.0
        sound.musik_spannung(self.zeit < self._gefecht_bis)

    def _besucht_aktualisieren(self):
        """R3: Erkundung markieren — freie Zellen in Spieler-Naehe + angrenzende Wände
        (damit der Umriss der betretenen Raeume sichtbar wird)."""
        g = self.gitter
        px, py = self.pos
        cx0, cy0 = int(px), int(py)
        neu = []
        for cy in range(max(0, cy0 - 2), min(karte.KARTE_HOEHE, cy0 + 3)):
            for cx in range(max(0, cx0 - 2), min(karte.KARTE_BREITE, cx0 + 3)):
                if (cx + 0.5 - px) ** 2 + (cy + 0.5 - py) ** 2 > 5.3:
                    continue
                if g[cy][cx] not in karte.SOLID:
                    neu.append((cx, cy))
        # Doom: Gesehenes steht auf der Karte. Drei Strahlen je Bild, ueber das Blickfeld verteilt.
        for i in range(3):
            w = self.winkel + ((int(self.zeit * 60) * 3 + i) * 0.618 % 1.0 - 0.5) * 1.2
            dx, dy = math.cos(w) * 0.4, math.sin(w) * 0.4
            for n in range(1, 30):
                cx, cy = int(px + dx * n), int(py + dy * n)
                if not (0 <= cx < karte.KARTE_BREITE and 0 <= cy < karte.KARTE_HOEHE) or g[cy][cx] in karte.SOLID:
                    break
                neu.append((cx, cy))
        for cx, cy in neu:
            key = (self.etage, cx, cy)
            if key not in self._besucht:
                self._besucht.add(key)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < karte.KARTE_BREITE and 0 <= ny < karte.KARTE_HOEHE:
                        if g[ny][nx] in karte.SOLID:
                            self._besucht.add((self.etage, nx, ny))

    def _laufen(self, dt, e):
        """Doom-Bewegung: Schub gegen Reibung — Anlauf, Ausgleiten und Rueckstoss in einem."""
        gang = RENNEN if e.aktion2 else 1.0
        vor, seite = (max(-RENNEN, min(RENNEN, tasten * gang + st * RENNEN))
                      for tasten, st in ((int(e.hoch) - int(e.runter), e.stick[1]), (int(e.rechts) - int(e.links), e.stick[0])))
        seite *= SEITLICH
        v = GESCHWINDIGKEIT
        dx, dy = math.cos(self.winkel), math.sin(self.winkel)
        f = math.exp(-REIBUNG * dt)
        self.tempo[0] = self.tempo[0] * f + (dx * vor - dy * seite) * v * (1.0 - f)
        self.tempo[1] = self.tempo[1] * f + (dy * vor + dx * seite) * v * (1.0 - f)
        if abs(self.tempo[0]) + abs(self.tempo[1]) < 0.02:
            self.tempo = [0.0, 0.0]
            return
        alt = self.pos
        self._bewege(self.tempo[0] * dt, self.tempo[1] * dt)
        for achse in (0, 1):  # Wand oder Gegner stoppt nur die blockierte Achse (Gleiten)
            if self.pos[achse] == alt[achse]:
                self.tempo[achse] = 0.0

    def _boden_unter(self, x, y):
        """Hoechster Boden unter dem Spielerkoerper — man faellt erst, wenn man ganz ueber der Kante ist."""
        r = RADIUS
        return max(karte.hoehe(self.gitter, x + a, y + b) for a in (-r, r) for b in (-r, r))

    _nebel = 13.0  # Sichtweite in Zellen, gleitet zu _sichtweite()

    def _sichtweite(self):
        """Doom: Mit dem Schluessel geht das Licht aus. Kartenfeld "finster": "immer" oder "schluessel"."""
        art = karte.KARTEN[self.etage].get("finster")
        if art is None or self.boss_rush or art == "schluessel" and any(i[2] == "schluessel" for i in self.items):
            return 13.0
        return 5.0

    _federn = 0.0

    def _hoehe_folgen(self, dt):
        self._federn = max(0.0, self._federn - 0.45 * dt)
        boden = self._boden_unter(*self.pos)
        if self.z > boden + 0.001:
            self.vz += 9.0 * dt
            self.z = max(boden, self.z - self.vz * dt)
            if self.z == boden and self.vz > 1.8:  # Doom: Wer tief faellt, geht beim Aufprall in die Knie
                self._federn = min(0.18, self.vz * 0.055)
                sound.abspiele("kadaver_schubs")
                sound.abspiele("held_uff")
        else:
            self.z, self.vz = boden, 0.0
        # Hinauf gleitet der Blick nach, hinunter folgt er dem Fall
        self.z_sicht = self.z if self.z < self.z_sicht else min(self.z, self.z_sicht + 2.5 * dt)

    def _feld_teile(self, name):
        """Teleporter/Pressen gehoeren zur Karte; die Boss-Rush-Arena hat keine."""
        return () if self.boss_rush else karte.KARTEN[self.etage].get(name, ())

    def _gesperrt(self):
        return {t[0] for t in self._feld_teile("teleporter")} | set(self._feld_teile("quetscher")) \
            | set(self._feld_teile("fenster"))

    def _teleporter_und_pressen(self):
        zelle = (int(self.pos[0]), int(self.pos[1]))
        for feld, (zx, zy), winkel in self._feld_teile("teleporter"):
            if zelle == feld:
                self._effekt(*self.pos, "teleport")
                self._spur.add(feld)
                self.pos, self.winkel, self.tempo = (zx + 0.5, zy + 0.5), winkel, [0.0, 0.0]
                self.z = self.z_sicht = karte.hoehe(self.gitter, *self.pos)
                self._effekt(zx + 0.5 + math.cos(winkel), zy + 0.5 + math.sin(winkel), "teleport")
                sound.abspiele("hexer_teleport")
                for g in list(self.gegner):  # Telefrag
                    if g.hp > 0 and math.hypot(g.x - self.pos[0], g.y - self.pos[1]) < 0.8:
                        g.hp = 0
                        self._besieg(g, g.x, g.y)
                break
        for feld, (zx, zy), winkel in self._feld_teile("teleporter"):
            # Doom: Monster folgen hindurch, wenn das Ziel frei ist. Hier erst, wenn der Spieler vorausging:
            # sonst kommt auf Etage 4 alles auf einmal (Autopilot 34 statt 40 von 48 Siegen).
            for g in self.gegner if feld in self._spur else ():
                if g.hp > 0 and (int(g.x), int(g.y)) == feld and all(
                        math.hypot(x - zx - 0.5, y - zy - 0.5) >= 0.6
                        for x, y in [self.pos] + [(o.x, o.y) for o in self.gegner if o.hp > 0]):
                    self._effekt(g.x, g.y, "teleport")
                    g.x, g.y, g.blick = zx + 0.5, zy + 0.5, None if g.blick is None else winkel
                    self._effekt(g.x, g.y, "teleport")
                    sound.abspiele("hexer_teleport", (g.x, g.y))
        for presse in self._feld_teile("quetscher"):
            if quetsch_hub(presse, self.zeit) < 0.8:
                continue
            for leiche in [t for t in self.tote if t[0] == self.etage and (int(t[1]), int(t[2])) == presse]:
                self.tote.remove(leiche)  # Doom: zu Brei gedrueckt, auch der Heiler erweckt da nichts mehr
                self._decals_boss(leiche[1], leiche[2])
                self._effekt(leiche[1], leiche[2], "zerplatzt")
                sound.abspiele("zerplatzt", leiche[1:3])
            if self.zeit - self._quetsch_zeit < 0.11:
                continue
            opfer = [g for g in self.gegner if g.hp > 0 and (int(g.x), int(g.y)) == presse]
            if zelle == presse:
                self.nimm_schaden(10)
            for g in opfer:
                g.nimm_schaden(10)
                if g.hp <= 0:
                    self._besieg(g, g.x, g.y)
            if opfer or zelle == presse:
                self._quetsch_zeit = self.zeit
                sound.abspiele("treffer")

    def _zu_etage(self, etage):
        self.etage, self.zustand = etage, "spiel"
        self.ng_plus = karte.ETAGEN_NORMAL <= etage < karte.ETAGEN_NG
        ax, ay = karte.ANKUNFT[etage]
        self.pos, self.tempo = (ax + 0.5, ay + 0.5), [0.0, 0.0]
        self._etage_laden()

    def _volles_arsenal(self):
        self.waffen = [w["id"] for w in WAFFEN]
        for typ, feld in VORRAT.items():
            setattr(self, feld, self._grenze(typ))
        self.ruestung, self.ruestung_klasse = 200.0, 2

    _getippt = ""  # ueberlebt den Etagenwechsel: idclev1 springt sofort, die naechste Ziffer macht idclev12 daraus

    _BEHOLD = {"v": "unverwundbar", "s": "berserk", "i": "unsichtbar", "r": "anzug", "l": "visier"}  # Buchstaben wie in Doom

    def _karte_aufdecken(self):
        """Automap der Etage komplett zeigen; Geheimwaende sehen dort wie Wand aus."""
        self._besucht |= {(self.etage, cx, cy) for cy in range(karte.KARTE_HOEHE) for cx in range(karte.KARTE_BREITE)
                          if any(0 <= cx + dx < karte.KARTE_BREITE and 0 <= cy + dy < karte.KARTE_HOEHE
                                 and self.gitter[cy + dy][cx + dx] not in (karte.WAND, karte.GEHEIM)
                                 for dx in (-1, 0, 1) for dy in (-1, 0, 1))}

    automap_zelle = 16  # Bildpunkte je Zelle; 16 zeigt die ganze Karte, darueber wandert sie mit dem Spieler

    def tipp_eingabe(self, zeichen):
        """Tipp-Codes im laufenden Spiel; danach zaehlt der Lauf nicht mehr fuer die Bestenliste."""
        if self.automap_an and zeichen in ("+", "-"):  # Doom: Karte vergroessern und verkleinern
            stufen = (16, 24, 36, 54)
            self.automap_zelle = stufen[min(3, max(0, stufen.index(self.automap_zelle) + (1 if zeichen == "+" else -1)))]
            return
        self._getippt = (self._getippt + zeichen.lower())[-9:]
        text = None
        if self.schwierigkeit == "nightmare" and "idclev" not in self._getippt:
            return  # wie im Vorbild: hier hilft nur Koennen
        if self._getippt.endswith("iddqd"):
            self._gott = not self._gott
            text = "UNSTERBLICH AN" if self._gott else "UNSTERBLICH AUS"
        elif self._getippt.endswith(("idkfa", "idfa")):
            self._volles_arsenal()
            text = "VOLLES ARSENAL"
            if self._getippt.endswith("idkfa"):
                self.schluessel, self.farbschluessel = max(1, self.schluessel), ["rot", "blau"]
        elif self._getippt.endswith(("iddt", "idbeholda")):
            self._karte_aufdecken()
            text = MELDUNG["karte"]
        elif self._getippt[:-1].endswith("idbehold") and self._getippt[-1] in self._BEHOLD:
            art = self._BEHOLD[self._getippt[-1]]
            self.kraft[art] = self.zeit + KRAFT_DAUER[art]
            text = KRAFT_NAMEN[art]
        elif self._getippt[:-2].endswith("idclev") and self._getippt[-2:] in [str(n) for n in range(10, len(karte.KARTEN) + 1)]:
            self._zu_etage(int(self._getippt[-2:]) - 1)
            text = karte.NAMEN[self.etage]
        elif self._getippt[:-1].endswith("idclev") and self._getippt[-1] in "123456789":
            self._zu_etage(int(self._getippt[-1]) - 1)
            text = karte.NAMEN[self.etage]
        if text:
            self.geschummelt = True
            self._aufloesung_text, self._aufloesung_zeit = text, self.zeit

    def _mechanik(self, dt):
        """Aufzuege und Schalter. Alles faehrt 0,6 Zellen je Sekunde."""
        self._teleporter_und_pressen()
        hoehen = getattr(self.gitter, "hoehen", None)
        if not hoehen:
            return
        px, py = self.pos
        for lift in self._aufzuege:
            (cx, cy), oben, warten = lift
            h = hoehen.get((cx, cy), 0.0)
            nah = math.hypot(cx + 0.5 - px, cy + 0.5 - py) < 1.3
            besetzt = any(g.hp > 0 and (int(g.x), int(g.y)) == (cx, cy) for g in self.gegner)
            if warten == 0.0 and h >= oben and nah and self.z < oben - 0.1:
                lift[2] = 2.5  # jemand steht unten davor
                sound.abspiele("aufzug", (cx + 0.5, cy + 0.5))
            if lift[2] > 0.0:
                hoehen[(cx, cy)] = max(0.0, h - 0.6 * dt)
                if h <= 0.0:
                    lift[2] = max(0.0, lift[2] - dt)
                    if lift[2] == 0.0:
                        sound.abspiele("aufzug", (cx + 0.5, cy + 0.5))
            elif h < oben and not besetzt:
                hoehen[(cx, cy)] = min(oben, h + 0.6 * dt)
                if hoehen[(cx, cy)] == oben:
                    sound.abspiele("aufzug_halt", (cx + 0.5, cy + 0.5))
        for eintrag in list(self._schalter):
            wx, wy = eintrag[0]
            if math.hypot(px - wx - 0.5, py - wy - 0.5) <= GEHEIM_AUSLOES_DIST and self.gitter[wy][wx] == karte.SCHALTER:
                self._schalte(eintrag)
        for podest in list(self._senkt):
            hoehen[podest] = max(0.0, hoehen.get(podest, 0.0) - 0.6 * dt)
            if hoehen[podest] == 0.0:
                self._senkt.remove(podest)
                sound.abspiele("aufzug_halt", (podest[0] + 0.5, podest[1] + 0.5))
        if self._waechst:
            (cx, cy), oben = self._waechst[0]
            if not any(g.hp > 0 and (int(g.x), int(g.y)) == (cx, cy) for g in self.gegner):
                hoehen[(cx, cy)] = min(oben, hoehen.get((cx, cy), 0.0) + 0.6 * dt)
            if hoehen.get((cx, cy)) == oben:
                self._waechst.pop(0)
                sound.abspiele("aufzug_halt", (cx + 0.5, cy + 0.5))

    def _schalte(self, eintrag):
        (wx, wy), podest = eintrag
        self._schalter.remove(eintrag)
        self.gitter[wy][wx] = karte.SCHALTER_AN
        stufen = dict(self._feld_teile("treppen")).get(podest)
        if stufen:  # Doom: statt des Podests bewegt sich der Boden davor
            self._waechst += zip(stufen, (0.2, 0.4))
        else:
            self._senkt.append(podest)
        sound.abspiele("schalter", (wx + 0.5, wy + 0.5))
        sound.abspiele("aufzug", (podest[0] + 0.5, podest[1] + 0.5))

    def _deko_aufstellen(self, f):
        """Doom: Kisten, Faesser, Trommeln und Pfaehle sind fest. Wo sie einen Weg verstellen wuerden, liegt Schutt."""
        rand = {z for h in f["hinterhalt"] for z in h[1]} | {tuple(s[0]) for s in f["schalter"]}
        tabu = karte._belegt(self.etage) | {(int(i[0]), int(i[1])) for i in self.items} | {(int(g.x), int(g.y)) for g in self.gegner} | self._gesperrt()
        tabu |= {(x + a, y + b) for x, y in rand for a in (-1, 0, 1) for b in (-1, 0, 1)} | set(f.get("galerie", ()))
        ziele = [karte.ANKUNFT[self.etage], *f["schluessel_p"],
                 *((x, y) for y, zeile in enumerate(self.gitter) for x, c in enumerate(zeile) if c == karte.HOCH)]
        for a, b in zip(ziele, ziele[1:]):  # der Hauptweg bleibt frei
            tabu |= set(karte.bfs_pfad(self.gitter, a, b) or ())
        self.deko, self.kloetze, fest = [], [], [(int(x), int(y)) for x, y in self.faesser]
        for x, y, art in karte.props(self.etage):
            zelle = (int(x), int(y))
            if art in ("kiste", "fass", "trommel", "pfahl"):
                if zelle not in tabu and karte.umgehbar(self.gitter, fest, [zelle]):
                    fest.append(zelle)
                    self.kloetze.append((x, y))
                else:
                    art = "schutt"
            self.deko.append((x, y, art))

    def _scheibe_getroffen(self, x, y):
        """Ein Geschoss des Spielers schlaegt bei (x, y) in die Wand: Zielscheiben schalten nur so."""
        for eintrag in [e for e in self._schalter if e[0] == (int(x), int(y)) and self.gitter[int(y)][int(x)] == karte.SCHUSSSCHALTER]:
            self._schalte(eintrag)

    def _gegner_im_weg(self, x, y):
        """Gegner sind fest. Weglaufen ist immer erlaubt, damit niemand steckenbleibt."""
        for g in self.gegner:
            d = math.hypot(g.x - x, g.y - y)
            if g.hp > 0 and d < 0.6 and d < math.hypot(g.x - self.pos[0], g.y - self.pos[1]):
                return True
        # Faesser ebenso (Doom), fuer Gegner siehe Gegner._im_weg
        return any(math.dist(f, (x, y)) < FASS_KOERPER and math.dist(f, (x, y)) < math.dist(f, self.pos)
                   for f in self.faesser + self.kloetze)

    def jagd_feld(self):
        """Schrittabstand jeder erreichbaren Zelle zum Spieler (Breitensuche, bei Zellwechsel neu)."""
        zelle = (int(self.pos[0]), int(self.pos[1]))
        if self._jagd[0] != (self.etage, zelle) or self.zeit - self._jagd[1] > 0.5:
            g, feld, rand = self.gitter, {zelle: 0}, [zelle]
            h = getattr(g, "hoehen", None) or {}
            fass = {(int(x), int(y)) for x, y in self.faesser + self.kloetze}  # hat einen Abstand, fuehrt aber nirgends hindurch
            sprung = {feld_t: ziel for feld_t, ziel, _w in self._feld_teile("teleporter") if feld_t in self._spur}
            while rand:
                neu = []
                for x, y in rand:
                    for z, ziel in sprung.items():  # wer den Teleporter betritt, steht am Ziel
                        if ziel == (x, y) and z not in feld:
                            feld[z] = feld[(x, y)] + 1
                            neu.append(z)
                    for z in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                        if (z not in feld and z not in sprung and 0 <= z[0] < len(g[0]) and 0 <= z[1] < len(g)
                                and g[z[1]][z[0]] not in karte.SOLID
                                and abs(h.get(z, 0.0) - h.get((x, y), 0.0)) <= karte.STUFE_MAX):
                            feld[z] = feld[(x, y)] + 1
                            if z not in fass:
                                neu.append(z)
                rand = neu
            self._jagd = ((self.etage, zelle), self.zeit, feld)
        return self._jagd[2]

    def _schallraum(self):
        """Alle Zellen, die ohne Wand und geschlossene Tuer mit dem Spieler verbunden sind."""
        start = (int(self.pos[0]), int(self.pos[1]))
        raum, offen = {start}, [start]
        while offen:
            x, y = offen.pop()
            for z in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if z not in raum and self.gitter[z[1]][z[0]] not in karte.SOLID:
                    raum.add(z)
                    offen.append(z)
        return raum

    def _alarm(self):
        """Doom: Schuss-Laerm weckt Gegner, soweit er durch offene Raeume traegt.
        In den Episoden ohne Entfernungsgrenze, dafuer halten geschlossene Tueren ihn auf."""
        if self.etage >= karte.EPISODE2:
            hoert = self._schallraum()
        else:
            hoert = {z for z, weit in self.jagd_feld().items() if weit <= ALARM_WEITE}
        for g in self.gegner:
            if (int(g.x), int(g.y)) in hoert \
                    and (not g.taub or karte.linie_frei(self.gitter, (g.x, g.y), self.pos)):
                g.wach = True

    def _bewege(self, dx, dy):
        g = self.gitter
        x0, y0 = self.pos
        for ax, ay in ((dx, 0.0), (0.0, dy)):
            nx, ny = x0 + ax, y0 + ay
            zu_hoch = self._boden_unter(nx, ny) - max(self.z, self._boden_unter(x0, y0)) > karte.STUFE_MAX
            if not zu_hoch and not self._blockiert(g, nx, ny) and not self._gegner_im_weg(nx, ny):
                # R38: Kadaver sind World-Elemente — best effort eine Zelle
                # weit in Bewegungsrichtung einschieben, wenn das Feld dahinter
                # frei ist. Blockieren tut ein Kadaver aber NIE absolut:
                # sitzt er fest (Wand/Kadaver/Kartenrand), wird er einfach
                # ueberschritten (Doom-Verhalten). Ein absoluter Block wuerde
                # Kadaverstaeue in Korridoren zu undurchdringlichen Mauern
                # werden lassen und das Spiel ungewinnbar machen.
                self._kadaver_schieben(nx, ny, ax, ay)
                x0, y0 = nx, ny
        self.pos = (x0, y0)

    @staticmethod
    def _blockiert(g, x, y):
        r = RADIUS
        for cx in (math.floor(x - r), math.floor(x + r)):
            for cy in (math.floor(y - r), math.floor(y + r)):
                if not (0 <= cx < karte.KARTE_BREITE and 0 <= cy < karte.KARTE_HOEHE):
                    return True
                if g[cy][cx] in karte.SOLID:
                    return True
        return False

    # ---- R38: Kadaver sind World-Elemente (Doom-Verhalten)
    def _kadaver_zelle(self, x, y):
        """Liegt auf der AKTUELLEN Etage ein Kadaver auf Zelle (x, y)?"""
        for (et, cx, cy, *_rest) in self.tote:
            if et == self.etage and (int(cx), int(cy)) == (x, y):
                return True
        return False

    def _kadaver_blockiert(self, x, y):
        """Ueberlagert der Spielerkreis (RADIUS) bei (x, y) eine Kadaver-Zelle?"""
        r = RADIUS
        for cx in (math.floor(x - r), math.floor(x + r)):
            for cy in (math.floor(y - r), math.floor(y + r)):
                if self._kadaver_zelle(cx, cy):
                    return True
        return False

    def _kadaver_schieben(self, nx, ny, ax, ay):
        """R38 Best-Effort-Schub: verschiebt ALLE Kadaver, die den
        Spielerkreis am Schrittziel (nx, ny) ueberlagern, in Richtung
        (ax, ay) uma Zelle weiter — All-or-nothing: nur wenn JEDES
        Ziel-Feld frei ist (Kartenrand, SOLID-Zelle oder eine andere
        Kadaver-Zelle -> False, keine Teil-Schiebung). Kein Ketten-Schub:
        geprueft wird gegen die URSPRUENGLICHE Belegung. Rueckgabe ist NUR
        Information fuer Tests — der Aufrufer zieht auf jeden Fall weiter:
        ein festklemmender Kadaver wird ueberschritten, nie absolutes
        Hindernis (sonst waeren Kadaverstau-Deadlocks moeglich)."""
        sx = 1 if ax > 0 else (-1 if ax < 0 else 0)
        sy = 1 if ay > 0 else (-1 if ay < 0 else 0)
        if sx == 0 and sy == 0:
            return False
        g = self.gitter
        r = RADIUS
        zellen = {(math.floor(nx + ox), math.floor(ny + oy))
                  for ox in (-r, r) for oy in (-r, r)}
        triffer = [i for i, e in enumerate(self.tote)
                   if e[0] == self.etage and (int(e[1]), int(e[2])) in zellen]
        if not triffer:
            return False
        besetzt = {(int(e[1]), int(e[2])) for e in self.tote if e[0] == self.etage}
        for i in triffer:
            _, cx, cy, *_rest = self.tote[i]
            tx, ty = int(cx) + sx, int(cy) + sy
            if not (0 <= tx < karte.KARTE_BREITE and 0 <= ty < karte.KARTE_HOEHE):
                return False
            if g[ty][tx] in karte.SOLID:
                return False
            if (tx, ty) in besetzt:
                return False
        for i in triffer:
            et, cx, cy, typ, groesse, blick = self.tote[i]
            self.tote[i] = (et, cx + sx, cy + sy, typ, groesse, blick)
        sound.abspiele("kadaver_schubs")
        return True

    def gewonnen(self):
        super().gewonnen()
        if self.boss_rush:
            self._erfolg("bossrush")
        if karte.episode(self.etage):
            self._erfolg(karte.episode(self.etage)[2].lower())
        if not self._bonus:
            self._erfolg("sieg")
            if self.schwierigkeit == "nightmare":
                self._erfolg("albtraum")
        sound.abspiele("gewonnen")
        sound.musik_stoppen()
        self._schlusstext = None if self.boss_rush or self.vorfuehrung else 0.0
        # R13: Sieg schaltet "Neues Spiel+" frei (diese Session; Endbildschirm: N).
        self.ng_plus_freigeschaltet = True
        # R19: Score in die Highscore-Tabelle eintragen (Top-5, JSON-Persistenz).
        self.geschummelt or highscore.eintragen(self.punkte, karte.oberhalb(self.etage) + 1, self.zeit,
                            self.ng_echt, self.schwierigkeit)

    _schlusstext = None  # Sekunden seit Beginn der Textseite nach dem Sieg, None = keine offen

    def _schlusszeilen(self):
        ep = karte.episode(self.etage)
        return story.SCHLUSSTEXTE[ep[2] if ep else "plus" if self.ng_plus else "turm"]

    def schlusstext_weiter(self):
        if self.zustand != "gewonnen" or self._schlusstext is None:
            return False
        # Doom: der erste Druck zeigt den ganzen Text, der zweite blaettert weiter
        fertig = self._schlusstext * SCHREIBTEMPO >= sum(map(len, self._schlusszeilen()))
        self._schlusstext = None if fertig else 1e9
        return True

    def _zeichne_schlusstext(self, screen):
        """Doom 2: Schrift ueber der gekachelten Bodentextur der Episode."""
        ep = karte.episode(self.etage)
        kachel = pygame.image.frombuffer(texturen.flaichen()[0][4 + (karte.EPISODEN.index(ep) + 1 if ep else 0)], (512, 512), "RGB")
        for x in range(0, screen.get_width(), 512):
            for y in range(0, screen.get_height(), 512):
                screen.blit(kachel, (x, y))
        screen.fill((92, 84, 84), special_flags=pygame.BLEND_RGB_MULT)
        screen = _seite(screen)
        rest = int(self._schlusstext * SCHREIBTEMPO)
        for i, zeile in enumerate(self._schlusszeilen()):
            if zeile[:rest]:
                self._grosstext(screen, zeile[:rest], 90, (226, 44, 32), y=60 + i * 42, anker=0, mal=2)
                if rest < len(zeile):  # angefangene Zeilen nicht aufheben: jeder Buchstabe waere ein eigenes Bild
                    self._grosse.clear()
            rest = max(0, rest - len(zeile))
        if rest:
            self.text(screen, "LEERTASTE: WEITER", 480, 500, 22, (255, 196, 90), mitte=True)

    _tod = 9.0  # Sekunden seit dem Tod; danach erscheint der Endbildschirm
    _taeter = None

    def schritt(self, dt, e):
        super().schritt(dt, e)
        if self.zustand == "gewonnen" and self._schlusstext is not None:
            self._schlusstext += dt
        if self.zustand == "verloren" and self._tod < 1.2:  # Doom: umfallen und zum Taeter blicken
            self._tod += dt
            self.z_sicht = max(self.z - 0.35, -0.4, self.z_sicht - 0.7 * dt)  # tiefer kann engine nicht zeichnen
            if self._taeter is not None:
                soll = math.atan2(self._taeter[1] - self.pos[1], self._taeter[0] - self.pos[0])
                da = (soll - self.winkel + math.pi) % (2.0 * math.pi) - math.pi
                self.winkel += max(-3.0 * dt, min(3.0 * dt, da))

    def verloren(self):
        super().verloren()
        self._tod = 0.0
        sound.abspiele("held_tod")
        sound.musik_stoppen()
        # R19: Score auch bei der Niederlage eintragen (Etage 1-basiert).
        self.geschummelt or highscore.eintragen(self.punkte, karte.oberhalb(self.etage) + 1, self.zeit,
                            self.ng_echt, self.schwierigkeit)

    def pause_gewechselt(self, pausiert):
        """R22: Pause stoppt den Soundtrack; Weiter startet den
        Etage-Track der aktuellen Etage neu (No-op, wenn Musik aus ist).
        R34: Beim Aufheben schliesst sich auch das Optionen-Panel."""
        self._menue, self._menue_idx = "haupt", 0
        if pausiert:
            sound.musik_stoppen()
        else:
            sound.musik_etage(self.etage)
            self.optionen_an, self._frage = False, None

    # ---------------------------------------------------- R34: Options-Menue
    _frage = None  # Taste, deren Wirkung (Beenden, Neustart) noch bestaetigt werden muss

    def pause_eingabe(self, key) -> bool:
        """R34: Taste im offenen Pause-Menue — O schaltet das Optionen-Panel;
        offen: W/S waehlt Zeilen, A/D aendert Werte, ESC/Leertaste/Enter
        schliessen. True = Taste verbraucht (pause_taste tut sonst nichts)."""
        frage, self._frage = self._frage, None
        if not getattr(self, "optionen_an", False):
            if frage is not None:  # dieselbe Taste oder Leertaste/Enter bestaetigt, jede andere bricht ab
                if key not in (pygame.K_SPACE, pygame.K_RETURN):
                    return key != frage
                if frage == pygame.K_n:
                    self.starte()
                else:
                    pygame.event.post(pygame.event.Event(pygame.QUIT))
                return True
            if key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_w, pygame.K_UP, pygame.K_s, pygame.K_DOWN) \
                    or key == pygame.K_ESCAPE and self._menue != "haupt":
                return self.menue_taste(key)
            if key in (pygame.K_q, pygame.K_b, pygame.K_n):
                self._frage = key
                return True
        if key == pygame.K_o:
            self.optionen_an = not getattr(self, "optionen_an", False)
            return True
        if not getattr(self, "optionen_an", False):
            return False
        reihen = len(self.OPTIONEN_REIHEN)
        idx = getattr(self, "_option_idx", 0)
        if key in (pygame.K_w, pygame.K_UP):
            self._option_idx = (idx - 1) % reihen
            return True
        if key in (pygame.K_s, pygame.K_DOWN):
            self._option_idx = (idx + 1) % reihen
            return True
        if key in (pygame.K_ESCAPE, pygame.K_SPACE, pygame.K_RETURN):
            self.optionen_an = False
            return True
        if key in (pygame.K_a, pygame.K_LEFT, pygame.K_d, pygame.K_RIGHT):
            self._option_aendern(-1 if key in (pygame.K_a, pygame.K_LEFT) else 1)
            return True
        return False  # P/N/Q/B: normale Pause-Funktionen (Weiter/Neustart/Beenden)

    def _option_aendern(self, richtung: int) -> None:
        """R34: Gewaehlte Option um einen Schritt aendern; speichern und
        sofort auf den Sound anwenden (Lautheits-Slider)."""
        optionen = getattr(self, "optionen", None)
        if not optionen:
            return
        schluessel = self.OPTIONEN_REIHEN[self._option_idx]
        wert = optionen[schluessel]
        if schluessel in ("sfx", "musik", "maus", "hell"):
            wert = round(min(1.0, max(0.0, float(wert) + richtung * 0.1)), 2)
            if schluessel == "sfx":
                sound.setze_sfx_faktor(wert)
            elif schluessel == "musik":
                sound.setze_musik_faktor(wert)
        else:
            wert = not wert
        optionen[schluessel] = wert
        highscore.optionen_speichern(optionen)

    def zeichne_pause(self, screen):
        """R22+R34: Pause-Overlay; bei offenem Optionen-Panel zeichnet
        stattdessen das Optionen-Panel."""
        if getattr(self, "optionen_an", False):
            self._zeichne_optionen(screen)
            return
        if self._frage is not None:
            screen.fill((90, 90, 90), special_flags=pygame.BLEND_RGB_MULT)
            screen = _seite(screen)
            cx, cy = self.breite // 2, self.hoehe // 2
            self.text(screen, story.ABSCHIED[int(self.zeit) % len(story.ABSCHIED)], cx, cy - 40, 28, FARBEN["gelb"], True)
            was = "NEU ANFANGEN" if self._frage == pygame.K_n else "BEENDEN"
            self.text(screen, f"LEERTASTE: {was}   ESC: ZURÜCK", cx, cy + 20, 24, mitte=True)
            return
        screen.fill((90, 80, 80), special_flags=pygame.BLEND_RGB_MULT)
        screen = _seite(screen)
        cx = self.breite // 2
        self._grosstext(screen, {"laden": "SPIEL LADEN", "sichern": "SPEICHERN", "ersetzen": "SCHON BELEGT"}.get(self._menue, "PAUSE"), cx, y=92, mal=5)
        self._zeichne_menue_liste(screen, 300, 190)

    def _zeichne_optionen(self, screen):
        """R34: Optionen-Panel (Pause -> O): zwei Lautheits-Slider (SFX/
        Musik), Screenshake und Ziel-Hilfelinie an/aus. Die gewaehlte Zeile
        ist mit '>' markiert; Aendern speichert sofort nach highscore.json."""
        dunkel = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        dunkel.fill((0, 0, 0, 165))
        screen.blit(dunkel, (0, 0))
        screen = _seite(screen)
        cx = self.breite // 2
        optionen = getattr(self, "optionen", None) or {}
        self._grosstext(screen, "OPTIONEN", cx, (250, 190, 60), y=78, mal=4)
        y = 178
        for idx, schluessel in enumerate(self.OPTIONEN_REIHEN):
            aktiv = idx == getattr(self, "_option_idx", 0)
            farbe = FARBEN["text"] if aktiv else FARBEN["leise"]
            wert = optionen.get(schluessel, True)
            if aktiv:
                screen.blit(self._menue_schaedel(pygame.time.get_ticks() // 260 % 2), (cx - 432, y - 20))
            self.text(screen, self.OPTIONEN_NAMEN[schluessel], cx - 380, y - 13, 24, farbe)
            if schluessel in ("sfx", "musik", "maus", "hell"):
                # Slider: 20 Rasterzellen, gefuellt entsprechend dem Faktor
                x0, zelle = cx - 20, 12
                gefuellt = int(round(float(wert) * 20))
                for z in range(20):
                    rect = pygame.Rect(x0 + z * (zelle + 3), y - 10, zelle, 20)
                    pygame.draw.rect(screen, (206, 40, 28) if z < gefuellt else (44, 34, 30), rect)
                    pygame.draw.rect(screen, (96, 78, 66), rect, 1)
                self.text(screen, f"{int(round(float(wert) * 100))}%",
                          cx + 330, y, 26, farbe, True)
            else:
                self.text(screen, "AN" if wert else "AUS", cx + 330, y, 26,
                          FARBEN["gut"] if wert else FARBEN["leise"], True)
            y += 37
        self.text(screen, "W/S: Zeile   A/D: Ändern   O/ESC: Zurück",
                  cx, y + 20, 24, FARBEN["leise"], True)

    def _zeichne_zielhilfe(self, screen):
        """R34: Ziel-Hilfelinie — Fadenkreuz mit Luecke in der Mitte plus
        feine Hilfelinie darunter (Zielhilfe fuer die Waffe). Reines Overlay
        ohne Spiellogik; Options-Schluessel 'zielhilfe'."""
        cx, cy = screen.get_width() // 2, screen.get_height() // 2
        hell = (222, 226, 232)
        # Fadenkreuz: vier Balken mit Luecke in der Mitte
        for x1, y1, x2, y2 in ((cx - 11, cy, cx - 4, cy), (cx + 4, cy, cx + 11, cy),
                               (cx, cy - 11, cx, cy - 4), (cx, cy + 4, cx, cy + 11)):
            pygame.draw.line(screen, hell, (x1, y1), (x2, y2), 2)
        # Hilfelinie unter dem Fadenkreuz (Richtung Waffe)
        pygame.draw.line(screen, (150, 156, 166), (cx, cy + 16), (cx, cy + 46), 1)

    # R12: Schwierigkeitsstufe — Klassen-Default "normal" (unveraendertes Verhalten);
    # die Menue-Instanz-Variable ueberschreibt ihn und ueberlebt Neustarts.
    schwierigkeit = "normal"

    def waehle_schwierigkeit(self, stufe):
        """R12: Schwierigkeitsstufe setzen; unbekannte Stufen werden ignoriert."""
        if stufe in SCHWIERIGKEITS_FAKTOREN:
            self.schwierigkeit = stufe

    @property
    def schwierigkeit_faktor(self):
        """R12: Multiplikator der aktuellen Stufe (0.7 / 1.0 / 1.3)."""
        return SCHWIERIGKEITS_FAKTOREN.get(self.schwierigkeit, 1.0)

    def menu_eingabe(self, key):
        """R12: Menue-Eingabe — Schwierigkeitswahl: Pfeiltasten/WASD zyklisch,
        1-5 direkt. Laeuft als KEYDOWN-Hook aus basis.laufen (Menue-Zustand)."""
        n = len(SCHWIERIGKEITEN)
        i = SCHWIERIGKEITEN.index(self.schwierigkeit)
        if key in (pygame.K_DOWN, pygame.K_s):
            self.waehle_schwierigkeit(SCHWIERIGKEITEN[(i + 1) % n])
        elif key in (pygame.K_UP, pygame.K_w):
            self.waehle_schwierigkeit(SCHWIERIGKEITEN[(i - 1) % n])
        elif pygame.K_1 <= key < pygame.K_1 + n:
            self.waehle_schwierigkeit(SCHWIERIGKEITEN[key - pygame.K_1])
        elif key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
            schritt = -1 if key in (pygame.K_LEFT, pygame.K_a) else 1
            self.episode_wahl = (self.episode_wahl + schritt) % len(self.EPISODEN_WAHL)
        elif key == pygame.K_e:
            self.erfolge_an = not self.erfolge_an
        elif key in (pygame.K_c, pygame.K_g):  # Episode 2 oder 3, Pistolenstart wie in Doom
            self.ng_plus = False
            self.starte()
            self._bonus = True
            self._zu_etage(karte.EPISODE2 if key == pygame.K_c else karte.EPISODE3)
        elif key == pygame.K_b:  # Bonus-Episode ohne vorherigen Sieg
            self.ng_plus = False
            self.starte()
            self.waffen = ["pistole", "mg", "schrot", "rakete"]
            self._zellen, self._schroten = 120, 50
            self._raketen = 10
            self._bonus = True
            self._zu_etage(karte.ETAGEN_NORMAL)

    # ---- Doom-Menue: Seiten mit Schaedelzeiger; Neues Spiel -> Episode -> Schwierigkeit
    _menue, _menue_idx, optionen_an, _option_idx = "haupt", 0, False, 0

    def _menue_liste(self):
        """Zeilen der offenen Seite: (Text, Aktion)."""
        from src import spielstand  # Zyklus: spielstand braucht WAFFEN_INDEX
        seite = lambda name, idx=0: lambda: vars(self).update(_menue=name, _menue_idx=idx)
        def episode(i):
            self.episode_wahl = i
            seite("stufe", SCHWIERIGKEITEN.index(self.schwierigkeit))()
        def los(stufe):
            self.waehle_schwierigkeit(stufe)
            seite("haupt")()
            self.starte_intro()
        def laden(platz):
            if self._plaetze[platz - 1] in ("LEER", "VERALTET"):
                sound.abspiele("versperrt")
                return
            self.speicherplatz, self._platz_text = platz, None
            seite("haupt")()
            self.schnell_eingabe(pygame.K_F9)
        def sichern(platz, sicher=False):
            if not sicher and self._plaetze[platz - 1] not in ("LEER", "VERALTET"):
                self._ziel = platz
                seite("ersetzen")()
                return
            self.speicherplatz = platz
            self.schnell_eingabe(pygame.K_F6)
            weiter()
        def weiter():
            self.pausiert = False
            self.pause_gewechselt(False)
        if self._menue == "episode":
            return [(name, lambda i=i: episode(i)) for i, (name, _) in enumerate(self.EPISODEN_WAHL)]
        if self._menue == "stufe":
            return [(SCHWIERIGKEITS_NAMEN[s], lambda s=s: los(s)) for s in SCHWIERIGKEITEN]
        if self._menue == "laden":
            return [(f"{p}: {self._plaetze[p - 1]}", lambda p=p: laden(p)) for p in range(1, spielstand.PLAETZE + 1)]
        if self._menue == "sichern":
            return [(f"{p}: {self._plaetze[p - 1]}", lambda p=p: sichern(p)) for p in range(1, spielstand.PLAETZE + 1)]
        if self._menue == "ersetzen":
            return [("NEIN", seite("sichern", self._ziel - 1)), (f"PLATZ {self._ziel} ERSETZEN", lambda: sichern(self._ziel, True))]
        if self._menue == "ende":
            return [("WEITERSPIELEN", seite("haupt")), ("BEENDEN", lambda: pygame.event.post(pygame.event.Event(pygame.QUIT)))]
        def plaetze(zweck="laden"):
            if zweck == "sichern" and self.zustand != "spiel":  # im Boss-Rush laesst sich nicht speichern
                sound.abspiele("versperrt")
                return
            self._plaetze = [spielstand.inhalt(p) for p in range(1, spielstand.PLAETZE + 1)]  # nicht jedes Bild die Dateien lesen
            seite(zweck, self.speicherplatz - 1)()
        if self.pausiert:
            fragen = lambda taste: lambda: setattr(self, "_frage", taste)
            return [("WEITER", weiter), ("SPEICHERN", lambda: plaetze("sichern")), ("LADEN", plaetze),
                    ("OPTIONEN", lambda: setattr(self, "optionen_an", True)),
                    ("NEUSTART", fragen(pygame.K_n)), ("BEENDEN", fragen(pygame.K_q))]
        return [("NEUES SPIEL", seite("episode")), ("SPIEL LADEN", plaetze), ("OPTIONEN", lambda: setattr(self, "optionen_an", True)),
                ("STEUERUNG", seite("hilfe")), ("ERFOLGE", lambda: setattr(self, "erfolge_an", True)), ("BEENDEN", seite("ende"))]

    def menue_taste(self, key) -> bool:
        """Taste im Titelmenue; True = verbraucht."""
        if key in (pygame.K_F6, pygame.K_F7, pygame.K_F9, pygame.K_F11):
            return False
        nehmen, zurueck = key in (pygame.K_SPACE, pygame.K_RETURN), key == pygame.K_ESCAPE
        if self.optionen_an:
            self.pause_eingabe(key)
        elif self.erfolge_an or self._menue == "hilfe":
            if nehmen or zurueck or key == pygame.K_e:
                self.erfolge_an, self._menue = False, "haupt"
        elif zurueck:
            self._menue, self._menue_idx = "ende" if self._menue == "haupt" else "haupt", 0
        elif nehmen:
            sound.abspiele("schuss_schrot")  # Doom bestaetigt mit einem Schuss
            self._menue_liste()[self._menue_idx][1]()
        elif key in (pygame.K_DOWN, pygame.K_s, pygame.K_UP, pygame.K_w):
            sound.abspiele("schalter")
            self._menue_idx = (self._menue_idx + (1 if key in (pygame.K_DOWN, pygame.K_s) else -1)) % len(self._menue_liste())
        elif key in (pygame.K_b, pygame.K_c, pygame.K_g, pygame.K_e):  # alte Kurztasten
            self._menue, self._menue_idx = "haupt", 0
            self.menu_eingabe(key)
        return True

    def menue_zusatz(self, screen):
        """R12: Schwierigkeitsauswahl im Menue — drei Stufen, die gewaelte
        in Akzentfarbe mit ">" markiert (Doom-style Auswahl vor dem Start)."""
        self.text(screen, "SCHWIERIGKEIT  (Pfeiltasten/WASD oder 1/2/3)",
                  self.breite // 2, self.hoehe // 2 + 88, 26, FARBEN["text"], mitte=True)
        y = self.hoehe // 2 + 126
        for i, stufe in enumerate(SCHWIERIGKEITEN):
            aktiv = stufe == self.schwierigkeit
            zeile = f"{'> ' if aktiv else '  '}[{i + 1}]  {SCHWIERIGKEITS_NAMEN[stufe]}"
            self.text(screen, zeile, self.breite // 2, y, 30,
                      FARBEN["akzent"] if aktiv else FARBEN["leise"], mitte=True, mono=True)
            y += 38

    # R13: New Game+ — nach dem Sieg freigeschaltet (diese Session): staelkere
    # Gegner (+50 % HP/Schaden/Tempo), zusaetzliche Pickups, doppelte Punkte.
    # ng_plus = laufender Durchgang; ng_plus_freigeschaltet = einmal gewonnen.
    ng_plus = False
    _gott = geschummelt = False
    erfolge_an = False  # R44: Liste im Menue offen?
    _bonus = False  # Bonus-Episode direkt aus dem Menue: Gegner in normaler Staerke
    ng_plus_freigeschaltet = False
    boss_rush = False  # R32: Boss-Rush-Bonusrunde (ab NG+-Sieg aktiv)
    punkte = 0  # Klassen-Default vor der ersten Zuweisung (basis.starte setzt 0)

    def punkte_mult(self):
        """R13: Punktemultiplikator (New Game+ = 2x, Boss-Rush = 3x, sonst 1x)."""
        return 3 if self.boss_rush else (2 if self.ng_plus and not self._bonus else 1)

    def _punkte_geben(self, grund, etage=False):
        """R13: Punkte vergeben — NG+ verdoppelt (x2). etage=True zusaetzlich in
        die Etagen-Statistik. Alle Vergabe-Stellen laufen durch diesen Helper,
        dadurch wird der Multiplikator genau einmal angewandt (kein +=-Doppeln)."""
        grund = int(grund) * self.punkte_mult()
        self.punkte += grund
        if etage:
            self._etage_punkte += grund

    @property
    def ng_echt(self):
        """Freigespieltes NG+ — nicht die Bonus-Episode aus dem Menue oder ein Etagen-Code."""
        return self.ng_plus and not self._bonus and not self.geschummelt

    @property
    def kampffaktor(self):
        """R12+R13: Gesamter Kampf-Multiplikator — Schwierigkeit x NG+ (1.5).
        Normal ohne NG+ = 1.0 -> bit-identisches Alt-Verhalten."""
        return self.schwierigkeit_faktor * (1.5 if self.ng_plus and not self._bonus else 1.0)

    @property
    def etagen_gesamt(self):
        """R25: Etagen dieses Durchgangs — Normalspiel 6, NG+ 8 (Etage 7-8).
        HUD, Automap und Autopilot richten sich danach (normal unveraendert)."""
        if karte.episode(self.etage):
            return karte.episode(self.etage)[1]
        return karte.ETAGEN_NG if self.ng_plus else karte.ETAGEN_NORMAL

    def starte(self):
        """Doom: Nach dem Tod beginnt dieselbe Etage neu, mit Pistole und 50 Schuss."""
        etage = self.etage if self.zustand == "verloren" else 0
        zeit, punkte = self._etage_start if etage else (0.0, 0)
        self._gott = False
        if not etage:  # Neustart derselben Etage nach dem Tod gehoert noch zum geschummelten Lauf
            self.ng_plus = self.ng_echt  # Bonus-Episode und Etagen-Code hatten NG+ nur geliehen
            self.geschummelt = self._bonus = False
        super().starte()
        if etage:
            self.zeit, self.punkte, self.etage = zeit, punkte, etage
            ax, ay = karte.ANKUNFT[etage]
            self.pos = (ax + 0.5, ay + 0.5)
            self._etage_laden()

    def schnell_eingabe(self, key):
        """F7 waehlt den Speicherplatz, F6 speichert (nur im laufenden Level), F9 laedt — auch aus
        Menue und Todesbildschirm."""
        from src import spielstand  # Zyklus: spielstand braucht WAFFEN_INDEX
        if key == pygame.K_F7:
            self.speicherplatz = self.speicherplatz % spielstand.PLAETZE + 1
            self._platz_text = None
            text = self.platz_text()
        elif key == pygame.K_F6:
            if self.zustand != "spiel":
                return
            text = f"GESPEICHERT AUF PLATZ {self.speicherplatz}" if spielstand.speichern(self) else "SPEICHERN FEHLGESCHLAGEN"
            self._platz_text = None
        else:
            text = "GELADEN" if spielstand.laden(self) else f"KEIN SPIELSTAND AUF PLATZ {self.speicherplatz}"
        self._aufloesung_text, self._aufloesung_zeit = text, self.zeit  # vorhandene Kurzmeldung im HUD

    speicherplatz, _platz_text = 1, None

    def platz_text(self):
        """Gewaehlter Platz mit Inhalt; gemerkt, damit das Menue nicht jedes Bild die Datei liest."""
        if self._platz_text is None:
            from src import spielstand  # Zyklus: spielstand braucht WAFFEN_INDEX
            self._platz_text = f"PLATZ {self.speicherplatz}: {spielstand.inhalt(self.speicherplatz)}"
        return self._platz_text

    def end_eingabe(self, key):
        """R13: N auf dem Siegbildschirm startet New Game+ (falls freigeschaltet).
        Laeuft als KEYDOWN-Hook aus basis.laufen (Endbildschirm-Zustaende)."""
        self._schlusstext = None  # wer schon weiter will, muss nicht zu Ende lesen
        if key == pygame.K_n and self.zustand == "verloren":
            self.zustand = "menue"  # ueberspringt den Etagen-Neustart in starte()
            self.ng_plus = False
            self.starte()
            return
        if key == pygame.K_f and self.zustand == "gewonnen" and self.naechste_episode():
            alles = ("waffen", "waffe_idx", "_schroten", "_raketen", "_zellen", "_plasma", "_rail", "muni_max", "hp", "ruestung", "ruestung_klasse",
                     "geschummelt")
            gepaeck = {k: getattr(self, k) for k in alles}
            self.menu_eingabe(self.naechste_episode()[1])
            vars(self).update(gepaeck, hp=max(100, self.hp))
            self._etage_start = (self.zeit, self.punkte)
            return
        if key == pygame.K_b and self.zustand == "besetzung":
            self.zustand = "gewonnen"
        elif key == pygame.K_b and self.zustand == "gewonnen":
            self.besetzung_starten()
        if key == pygame.K_n and self.zustand == "gewonnen" and self.ng_plus_freigeschaltet:
            self.ng_plus, self.geschummelt, self._bonus = True, False, False
            self.starte()

    def naechste_episode(self):
        """Doom 2 ist ein durchgehender Feldzug: Eintrag aus EPISODEN_WAHL, None nach der letzten Episode."""
        ep = karte.episode(self.etage)
        nr = karte.EPISODEN.index(ep) + 2 if ep else 1
        return self.EPISODEN_WAHL[nr] if nr <= len(karte.EPISODEN) else None

    # ---- Titelbild-Vorfuehrung: der Autopilot spielt, bis jemand eine Taste drueckt
    def vorfuehrung_starten(self):
        self.starte()
        self.vorfuehrung = self.geschummelt = True  # zaehlt weder fuer Bestenliste noch Erfolge

    def vorfuehrung_eingabe(self):
        from src.autopilot import autopilot  # Zyklus: autopilot braucht WAFFEN_INDEX
        if self.zustand != "spiel" or self.zeit > 90.0:
            self.vorfuehrung_beenden()
            return Eingabe()
        return autopilot(self)

    def vorfuehrung_beenden(self):
        self.vorfuehrung = self.geschummelt = False
        self.zustand = "menue"
        sound.musik_stoppen()

    # ---- Besetzung nach dem Sieg (Doom 2: jede Figur tritt auf und laesst sich erschiessen)
    def besetzung_starten(self):
        self.zustand = "besetzung"
        self._besetzung, self._besetzung_tod = 0, None  # Nummer, Tick des Schusses

    def besetzung_schuss(self):
        if self._besetzung_tod is None:
            self._besetzung_tod = pygame.time.get_ticks()
            typ = story.BESETZUNG[self._besetzung][0]
            sound.abspiele("schuss_schrot")
            typ and sound.tod(typ)

    def _zeichne_besetzung(self, screen):
        from src.gegner import gegner_sprite, schmerz_sprite, schrittbild  # Vermeidet Zyklen
        jetzt, w = pygame.time.get_ticks(), 960
        if self._besetzung_tod is not None and jetzt - self._besetzung_tod > 1400:
            self._besetzung, self._besetzung_tod = (self._besetzung + 1) % len(story.BESETZUNG), None
        typ, name = story.BESETZUNG[self._besetzung]
        if "_buehne" not in self.__dict__:
            self._buehne = self._kulisse()
            self._buehne.fill((150, 130, 130), special_flags=pygame.BLEND_RGB_MULT)
            pygame.draw.rect(self._buehne, (10, 5, 5), (0, 436, 960, 104))
        _fuellen(screen, self._buehne)
        screen = _seite(screen, 436 / 540)  # die Figur bleibt an der Kante der gestreckten Buehne
        pygame.draw.ellipse(screen, (70, 10, 10), (w // 2 - 200, 384, 400, 46))
        if typ:
            if self._besetzung_tod is None:
                bild = gegner_sprite(typ, schrittbild(typ, jetzt / 600))
                hoehe = 1.0
            else:  # sackt in sich zusammen
                bild = schmerz_sprite(typ, 0)
                hoehe = max(0.22, 1.0 - (jetzt - self._besetzung_tod) / 550)
            b, h = bild.get_size()
            mass = 320 / h
            bild = pygame.transform.scale(bild, (int(b * mass), int(320 * hoehe)))
            screen.blit(bild, bild.get_rect(midbottom=(w // 2, 416)))
        self.text(screen, "DIE BESETZUNG", w // 2, 44, 30, (214, 46, 32), mitte=True)
        self.text(screen, name, w // 2, 462, 34, (250, 205, 90), mitte=True)
        self.text(screen, "LEERTASTE: SCHIESSEN   B: ZURÜCK", w // 2, 510, 18, (150, 134, 114), mitte=True)

    def end_zusatz(self, screen):
        """R13: New-Game+-Hinweis auf den Endbildschirmen — Sieg: N zum Starten;
        laufender NG+-Durchgang: Statuszeile."""
        if self.zustand == "gewonnen" and self.ng_plus_freigeschaltet and not self.ng_echt:
            self.text(screen, "N: NEUES SPIEL+  (Etagen 7-8, stärkere Gegner, doppelte Punkte)",
                      self.breite // 2, self.hoehe // 2 + 92, 26, FARBEN["akzent"], mitte=True)
        elif self.ng_echt:
            self.text(screen, "NEUES SPIEL+ AKTIV  (Leertaste: erneut)",
                      self.breite // 2, self.hoehe // 2 + 92, 26, FARBEN["leise"], mitte=True)

    def wurf(self, schaden):
        """Doom wuerfelt jeden Treffer: halber, ganzer oder anderthalbfacher Schaden."""
        return schaden * self.zufall.choice((0.5, 1.0, 1.5))

    def nimm_schaden(self, dmg, quelle=None):
        """Schaden aufnehmen (R1): Ruestung absorbiert ihren Anteil (gruen 1/3, blau 1/2),
        bis sie aufgebraucht ist; der Rest trifft die HP."""
        if self._kraft_an("unverwundbar") or self._gott:
            return
        dmg = float(dmg) * self.kampffaktor  # R12+R13: Schwierigkeit x NG+ skaliert die Schadensaufnahme
        triff = dmg
        if dmg > 0.0 and self.ruestung > 0.0 and self.ruestung_klasse > 0:
            anteil = RUESTUNG["blau" if self.ruestung_klasse >= 2 else "gruen"]["anteil"]
            absorbed = min(dmg * anteil, self.ruestung)
            self.ruestung = max(0.0, self.ruestung - absorbed)
            if self.ruestung <= 0.0:
                self.ruestung_klasse = 0  # Doom: aufgebraucht heisst weg, gruen ist danach wieder gruen
            triff = dmg - absorbed
        self.hp = max(0, self.hp - triff)
        self._schmerz = min(100.0, self._schmerz_rest() + triff)
        self._taeter = quelle
        if quelle is not None:  # Treffer schieben auch den Spieler (Doom: Raketensprung)
            dx, dy = self.pos[0] - quelle[0], self.pos[1] - quelle[1]
            d = math.hypot(dx, dy)
            if d > 0.01:
                self.tempo[0] += dx / d * dmg * STOSS
                self.tempo[1] += dy / d * dmg * STOSS
        if dmg > 0:
            self.schaden_zeit = self.zeit
            if triff > 20:
                self._schreck = self.zeit
            self._unversehrt = False
            sound.abspiele("schaden")
            if self.hp > 0:
                sound.abspiele("held_schmerz")

    _schmerz = 0.0

    def _schmerz_rest(self):
        """Doom: Jeder Treffer faerbt nach seiner Staerke rot, das klingt mit 35 Punkten je Sekunde ab."""
        return max(0.0, self._schmerz - 35.0 * (self.zeit - self.schaden_zeit))

    def _kraft_zeigt(self, art):
        """Doom: In den letzten vier Sekunden blinkt die Wirkung, bevor sie ausgeht."""
        rest = self.kraft.get(art, -1.0) - self.zeit
        return rest > 4.0 or rest > 0.0 and int(rest * 4) % 2 == 1

    def _zielfehler(self, von):
        """Doom: Auf einen Unsichtbaren zielen Gegner bis zu 45 Grad daneben."""
        if getattr(von, "feind", None) is not None or not self._kraft_an("unsichtbar"):
            return 0.0
        return (self.zufall.random() - self.zufall.random()) * math.pi / 4

    def _kraft_an(self, art):
        return self.kraft.get(art, -1.0) > self.zeit

    def _gegnerzahl_anpassen(self):
        """Doom: Der Schwierigkeitsgrad aendert die Zahl der Gegner, nicht nur ihre Werte."""
        fussvolk = [g for g in self.gegner if g.typ in ("leicht", "schwer", "schuetze", "beisser", "raser")]
        if self.schwierigkeit in ("sehr_leicht", "leicht"):
            weg = {id(g) for g in fussvolk[2::3]}
            self.gegner = [g for g in self.gegner if id(g) not in weg]
        elif self.schwierigkeit in ("schwer", "nightmare"):
            belegt = {(int(g.x), int(g.y)) for g in self.gegner} | {(x, y) for x, y, _ in karte.KARTEN[self.etage]["gefahren"]}
            for g in fussvolk[::3]:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    z = (int(g.x) + dx, int(g.y) + dy)
                    if self.gitter[z[1]][z[0]] == karte.LEER and z not in belegt:
                        belegt.add(z)
                        self.gegner.append(Gegner("schuetze", z[0] + 0.5, z[1] + 0.5, self.zufall, self.etage))
                        break

    def _wiederkehr_pruefen(self):
        """Nightmare: Besiegte kommen zurueck, aber nie direkt vor dem Spieler."""
        offen = []
        for eintrag in self._rueckkehr:
            ab, typ, x, y = eintrag
            if self.zeit < ab or math.hypot(x - self.pos[0], y - self.pos[1]) < 6.0 \
                    or any(math.hypot(x - g.x, y - g.y) < 0.6 for g in self.gegner):  # Platz besetzt: warten
                offen.append(eintrag)
                continue
            g = Gegner(typ, x, y, self.zufall, self.etage)
            g.hp = g.max_hp = max(1, int(round(g.max_hp * self.kampffaktor)))
            g.tempo_mult = self.kampffaktor
            g.wach = True
            self.gegner.append(g)
            self._effekt(x, y, "teleport")
            sound.abspiele("hexer_teleport", (x, y))
        self._rueckkehr = offen

    def _gefahr_pruefen(self, dt):
        """R8: Gefahren-Böden (Doom: Slime/Lava). Steht der Spieler auf einer Säure- oder
        Lava-Zelle, verliert er pro Sekunde HP — die Rüstung absorbiert nicht (Ätzendes
        und Glühendes fräßt sich durch). Der Sound ist über _MIN_PAUSE in sound.py
        gedrosselt; sichtbar sind die Zellen als Boden-Decals (engine._zeichne_gefahr)
        plus pulsierender HUD-Rahmen (_zeichne_hud)."""
        art = self.gefahren.get((int(self.pos[0]), int(self.pos[1])))
        if not art or self._gott or self._kraft_an("anzug") or self._kraft_an("unverwundbar"):
            return
        self.hp = max(0.0, self.hp - GEFAHR_DPS[art] * self.kampffaktor * dt)  # R12+R13: skaliert
        sound.abspiele("saeure" if art == "saeure" else "gluehen")

    def _erfolg(self, kennung):
        """R44: Erfolg einmalig freischalten; geschummelte Laeufe zaehlen nicht."""
        if self.geschummelt or kennung in self.erfolge:
            return
        self.erfolge.add(kennung)
        highscore.erfolg_speichern(kennung)
        self._toasts.append((kennung, pygame.time.get_ticks()))  # Echtzeit: die Spielzeit steht in der Statistik still
        sound.abspiele("schluessel")

    def _zeichne_toasts(self, screen):
        self._toasts = [t for t in self._toasts if pygame.time.get_ticks() - t[1] < 3500]
        for i, (kennung, _) in enumerate(self._toasts):
            text = "ERFOLG: " + highscore.ERFOLGE[kennung][0]
            if self._intermission is not None:  # neben der Ueberschrift der Abrechnung ist nur Platz fuer kleine Schrift
                self.text(screen, text, 12, 72 + i * 22, 18, (250, 205, 90), mono=True)
            else:
                self._grosstext(screen, text, 12, (250, 205, 90), y=40 + i * 30, anker=0, mal=2)

    def _geheim_pruefen(self):
        """R6: Geheimwaende in Beruehrungsoeffnung (Doom-Secrets). Geht eine Geheimwand
        auf, wird ihre Nische freigelegt und "GEHEIMNIS GEFUNDEN!" + Punkte steigen auf.
        Die Bonus-Items der Nische liegen schon im Items-Vorrat und sind erst nach dem
        Oeffnen sichtbar/erreichbar. Geheimwände sind SOLID, bis sie aufgehen —
        Autopilot-Pfade und Gegner-KI bleiben dadurch unveraendert."""
        if not self._geheim:
            return
        px, py = self.pos
        noch_da = []
        for (wx, wy) in self._geheim:
            if math.hypot(px - (wx + 0.5), py - (wy + 0.5)) > GEHEIM_AUSLOES_DIST:
                noch_da.append((wx, wy))
                continue
            self.gitter[wy][wx] = karte.LEER  # Wand geht auf wie eine Tuer
            sound.abspiele("tuer")
            sound.abspiele("geheimnis")
            self._secret_zeit = self.zeit
            self._erfolg("geheimnis")
            self._punkte_geben(PUNKTE_SECRET, etage=True)
        self._geheim = noch_da

    def _hinterhalt_pruefen(self):
        """Doom-Monsterkammer: Schluesselzelle betreten -> Wand weg, wache Gegner kommen heraus."""
        zelle = (int(self.pos[0]), int(self.pos[1]))
        for eintrag in [h for h in self._hinterhalt if h[0] == zelle]:
            _ausloeser, zellen, typen = eintrag
            self._hinterhalt.remove(eintrag)
            if self.gitter[zellen[0][1]][zellen[0][0]] == karte.LEER:
                continue  # Etage wurde erneut betreten: Kammer ist schon offen
            for x, y in zellen:
                self.gitter[y][x] = karte.LEER
            fk = self.kampffaktor
            for (x, y), typ in zip(reversed(zellen), typen):  # hinterste Zellen zuerst
                g = Gegner(typ, x + 0.5, y + 0.5, self.zufall, self.etage)
                g.wach = True
                g.z = karte.hoehe(self.gitter, g.x, g.y)
                if fk != 1.0:
                    g.hp = g.max_hp = max(1, int(round(g.max_hp * fk)))
                    g.tempo_mult = fk
                self.gegner.append(g)
            self._jagd = (None, -9.0, {})  # Wege haben sich geaendert
            sound.abspiele("tuer", (zellen[0][0] + 0.5, zellen[0][1] + 0.5))

    _notfaust = False  # die Faust kam, weil alles leer war

    def _waffen_wechsel(self, e):
        """Wahl der aktiven Waffe (Schritt 20): e.waffe = Zahlentaste 0..4 (R7: 5 Waffen; -1: unverändert);
        e.rad = Mausrad: Zyklus durch die besessenen Waffen. Nur eigene Waffen sind wählbar."""
        neu_gedrueckt, self._waffentaste = e.waffe != self._waffentaste, e.waffe  # gehalten wechselt nicht dauernd
        if e.waffe == WAFFEN_INDEX["schrot"] and "flinte" in self.waffen \
                and (e.waffe == self.waffe_idx or "schrot" not in self.waffen):  # Doom 2: 3 wechselt zwischen beiden
            if neu_gedrueckt:
                self.waffe_idx = WAFFEN_INDEX["flinte"]
        elif e.waffe in (WAFFEN_INDEX["schrot"], WAFFEN_INDEX["saege"]) and not neu_gedrueckt:
            pass
        elif e.waffe == WAFFEN_INDEX["saege"] and (e.waffe == self.waffe_idx or "saege" not in self.waffen):
            self.waffe_idx, self._notfaust = WAFFEN_INDEX["faust"], False
        elif 0 <= e.waffe < len(WAFFEN) and WAFFEN[e.waffe]["id"] in self.waffen:
            self.waffe_idx = e.waffe
        elif e.rad:
            reihenfolge = [WAFFEN_INDEX[wid] for wid in self.waffen]
            i = reihenfolge.index(self.waffe_idx) if self.waffe_idx in reihenfolge else 0
            self.waffe_idx = reihenfolge[(i + (1 if e.rad > 0 else -1)) % len(reihenfolge)]

    def _saege_hieb(self, w):
        """R17 KETTENSAEGE: Aushol-Hieb — wie in Doom trifft er genau einen: den naechsten Gegner vor dem Spieler
        innerhalb der Hieb-Reichweite (w["reichweite"]) mit freier Sichtlinie. Kein
        Munitionsverbrauch; Kills laufen wie ueblich ueber _besieg (Punkte/Gore).
        Der Muedungs-Flash wird zum Funken-Gluhen (Viewmodel + Engine-Schein)."""
        getroffen = None
        for g in sorted(self.gegner, key=lambda g: math.hypot(g.x - self.pos[0], g.y - self.pos[1])):
            if g.hp <= 0:
                continue
            if math.hypot(g.x - self.pos[0], g.y - self.pos[1]) > w["reichweite"]:
                continue
            if not karte.linie_frei(self.gitter, self.pos, (g.x, g.y)):
                continue
            ab = (math.atan2(g.y - self.pos[1], g.x - self.pos[0]) - self.winkel + math.pi) % (2.0 * math.pi) - math.pi
            if abs(ab) > 1.0:
                continue
            getroffen = (g, ab)
            stark = 10 if w["id"] == "faust" and self._kraft_an("berserk") else 1
            g.nimm_schaden(w["schaden"] * stark)
            g.treffer_zeit = self.zeit
            if g.hp <= 0:
                self._besieg(g, g.x, g.y)
            break
        if getroffen is None:
            return
        self.treffer_zeit = self.zeit
        g = getroffen[0]
        self._effekt(g.x, g.y, "funken" if g.typ in MASCHINEN else "treffer")
        sound.abspiele("treffer")
        if w["id"] == "saege":  # Doom: sie zieht sich ans Ziel heran
            g, ab = getroffen
            self.winkel += max(-0.09, min(0.09, ab))
            if math.hypot(g.x - self.pos[0], g.y - self.pos[1]) > 0.8:
                self._bewege(math.cos(self.winkel) * 0.02, math.sin(self.winkel) * 0.02)

    def _schiess(self):
        w = WAFFEN[self.waffe_idx]
        if self.munition < w["kosten"]:
            return
        self.munition -= w["kosten"]
        self.schuss_cd = w["cd"]
        if w.get("laden"):
            self._ladung = self.zeit + w["laden"]
            sound.abspiele("gluehen")
            return
        self._feuere(w)

    def _feuere(self, w):
        if w["sound"]:  # die Faust hoert man erst beim Treffer
            sound.abspiele(w["sound"])
        erster = self.zeit - self.letzter_schuss > w["cd"] + 0.15  # Doom: erster Schuss ist genau
        self.letzter_schuss = self.zeit
        if erster:
            self._salve_ab = self.zeit
        self._alarm()
        if w["id"] == "schrot":
            self._nachladen_ab = self.zeit + 0.35
        if w.get("nahkampf"):  # R17 KETTENSAEGE: Nahkampf-Hieb statt Projektil-Salve
            self._saege_hieb(w)
            return
        if w.get("hitscan"):  # R28 RAILGUN: Durchschlag-Trefferstrahl statt Projektil
            self._rail_strahl(w)
            return
        if w.get("projektil"):
            dx, dy = math.cos(self.winkel), math.sin(self.winkel)
            self.projektil_feuern(self.pos[0], self.pos[1], (self.pos[0] + dx, self.pos[1] + dy),
                                  self.wurf(w["schaden"]), w["id"], w["projektil"], von=self, waffe=w)
            return
        streuung = 0.0 if erster and w["salven"] == 1 else w["streuung"]
        for i in range(w["salven"]):
            self._kugel(w, self.winkel + (self.zufall.random() - self.zufall.random()) * streuung, i % 5 == 0)

    def _strahl(self, x, y, winkel, weite, ausser=None):
        """Erster Koerper auf einem Schussstrahl: (Gegner/Fass/None, Distanz). Ohne Treffer: Wanddistanz."""
        from src import engine as _engine
        dx, dy = math.cos(winkel), math.sin(winkel)
        beste, ziel = min(weite, _engine.cast(self.gitter, x, y, dx, dy)[0]), None
        koerper = [(g.x, g.y, g.radius, g) for g in self.gegner if g.hp > 0 and g is not ausser]
        koerper += [(bx, by, 0.22, (bx, by)) for bx, by in self.faesser]
        for kx, ky, radius, k in koerper:
            lang = (kx - x) * dx + (ky - y) * dy
            if 0.0 < lang < beste and abs((kx - x) * dy - (ky - y) * dx) < radius \
                    and karte.linie_frei(self.gitter, (x, y), (kx, ky)):
                beste, ziel = lang, k
        return ziel, beste

    def _kugel(self, w, winkel, sichtbar=True):
        """Eine Kugel (Pistole/MG/Schrot): Hitscan mit Wuerfelschaden und Rueckstoss."""
        ziel, dist = self._strahl(self.pos[0], self.pos[1], winkel, w["reichweite"])
        dx, dy = math.cos(winkel), math.sin(winkel)
        if ziel is None or isinstance(ziel, tuple):
            if ziel is not None:
                self._faesser_explosion(ziel[0], ziel[1])
            elif sichtbar and dist < w["reichweite"]:
                d = max(0.2, dist - 0.08)
                self._effekt(self.pos[0] + dx * d, self.pos[1] + dy * d, "einschlag")
            if ziel is None and dist < w["reichweite"]:
                self._scheibe_getroffen(self.pos[0] + dx * (dist + 0.02), self.pos[1] + dy * (dist + 0.02))
            return
        dmg = self.wurf(w["schaden"])
        ziel.nimm_schaden(dmg)
        ziel.stosse(dx, dy, dmg)
        ziel.treffer_zeit = self.treffer_zeit = self.zeit
        if sichtbar:
            sound.abspiele("treffer")
            self._effekt(ziel.x, ziel.y, "funken" if ziel.typ in MASCHINEN else "treffer")
        if ziel.hp <= 0:
            self._besieg(ziel, ziel.x, ziel.y)

    def _effekt(self, x, y, art):
        self.effekte.append((x, y, self.zeit, art))
        if len(self.effekte) > 60:
            del self.effekte[: len(self.effekte) - 60]

    def gegner_treffer(self, ziel, dmg, von):
        """Infighting: Gegner trifft Gegner — der Getroffene nimmt den Schuetzen aufs Korn."""
        ziel.nimm_schaden(dmg, von if von is not ziel else None)
        ziel.treffer_zeit = self.zeit
        self._effekt(ziel.x, ziel.y, "funken" if ziel.typ in MASCHINEN else "treffer")
        if ziel.hp <= 0:
            self._besieg(ziel, ziel.x, ziel.y)

    def gegner_hitscan(self, schuetze, winkel):
        """Schuetze feuert drei Kugeln, der Kanonier eine, mit Doom-Streuung; andere Gegner im Weg fangen sie ab."""
        winkel += self._zielfehler(schuetze)
        for _ in range(1 if schuetze.typ == "kanonier" else 3):
            a = winkel + (self.zufall.random() - self.zufall.random()) * 0.30
            ziel, dist = self._strahl(schuetze.x, schuetze.y, a, 32.0, ausser=schuetze)
            rx, ry = self.pos[0] - schuetze.x, self.pos[1] - schuetze.y
            lang = rx * math.cos(a) + ry * math.sin(a)
            quer = abs(rx * math.sin(a) - ry * math.cos(a))
            if 0.0 < lang < dist and quer < RADIUS:
                self.nimm_schaden(self.wurf(schuetze.schaden), (schuetze.x, schuetze.y))
            elif isinstance(ziel, tuple):
                self._faesser_explosion(ziel[0], ziel[1])
            elif ziel is not None:
                self.gegner_treffer(ziel, self.wurf(schuetze.schaden), schuetze)

    def _flaechenschaden(self, x, y, schaden, radius, ausser=None, spieler=True):
        """Doom-Explosion: Schaden faellt linear bis zum Radius ab und schiebt alles weg."""
        for g in list(self.gegner):
            d = max(0.0, math.hypot(g.x - x, g.y - y) - g.radius)
            # Doom: Endgegner spueren nur direkte Treffer, keine Druckwelle
            if g is ausser or g.typ in ENDGEGNER or g.hp <= 0 or d >= radius or not karte.linie_frei(self.gitter, (x, y), (g.x, g.y)):
                continue
            dmg = schaden * (1.0 - d / radius)
            g.nimm_schaden(dmg)
            g.stosse(g.x - x, g.y - y, dmg)
            g.treffer_zeit = self.zeit
            if g.hp <= 0:
                self._besieg(g, g.x, g.y)
        d = max(0.0, math.hypot(self.pos[0] - x, self.pos[1] - y) - RADIUS)
        if spieler and d < radius and karte.linie_frei(self.gitter, (x, y), self.pos):
            self.nimm_schaden(schaden * (1.0 - d / radius), (x, y))

    def _projektil_knall(self, p, ziel=None):
        """Einschlag eines Spieler-Projektils (Rakete, Plasma, Ionen-Kugel)."""
        w, x, y = p["waffe"], p["x"], p["y"]
        self._effekt(x, y, aufprall(w["id"]))
        sound.abspiele("explosion" if w["id"] != "plasma" else "projektil_einschlag", (x, y))
        if ziel is not None:
            ziel.nimm_schaden(p["schaden"])
            ziel.stosse(p["vx"], p["vy"], p["schaden"])
            ziel.treffer_zeit = self.treffer_zeit = self.zeit
            self._effekt(ziel.x, ziel.y, "funken" if ziel.typ in MASCHINEN else "treffer")
        if w.get("splash"):
            self._flaechenschaden(x, y, w["splash"], w["splash_radius"], ausser=ziel, spieler=w["id"] == "rakete")
        if ziel is not None and ziel.hp <= 0:
            self._besieg(ziel, ziel.x, ziel.y)
        if w["id"] == "rakete":
            self._decals_wand_suche(x, y, 0.8, "brand")  # Russ; Blut kommt nur von Gegnern
            for bx, by in list(self.faesser):
                if math.hypot(bx - x, by - y) < w["splash_radius"] and (bx, by) in self.faesser:
                    self._faesser_explosion(bx, by)
        self._fass_trigger(x, y)
        if w.get("strahlen"):  # zuletzt: ein Strahl darf das schon besiegte Ziel nicht nochmal besiegen
            self._ionen_strahlen(w, math.atan2(p["vy"], p["vx"]))

    def _rail_strahl(self, w):
        """R28 RAILGUN: Hitscan mit Durchschlag — der Strahl trifft JEDE(n) lebenden
        Gegner auf der Schussachse (Reichweite, senkrechter Abweichungsradius
        RAIL_TREFFERRADIUS und Sichtlinie), maximal EINMAL pro Gegner — kein
        Overkill-Doppelzaehlen. Sortiert nach Distanz (deterministische Reihenfolge
        fuer Gore/Punkte)."""
        dx, dy = math.cos(self.winkel), math.sin(self.winkel)
        from src import engine as _engine
        wand = _engine.cast(self.gitter, *self.pos, dx, dy)[0] + 0.02
        self._scheibe_getroffen(self.pos[0] + dx * wand, self.pos[1] + dy * wand)
        treffer = []
        for g in self.gegner:
            if g.hp <= 0:
                continue
            rx, ry = g.x - self.pos[0], g.y - self.pos[1]
            lang = rx * dx + ry * dy               # Anteil auf der Strahlachse
            if lang <= 0 or lang > w["reichweite"]:
                continue
            if abs(rx * dy - ry * dx) > RAIL_TREFFERRADIUS:   # senkrecht daneben
                continue
            if not karte.linie_frei(self.gitter, self.pos, (g.x, g.y)):
                continue                           # Wand blockt den Strahl
            treffer.append((lang, g))
        treffer.sort(key=lambda t: t[0])
        for bx, by in list(self.faesser):
            rx, ry = bx - self.pos[0], by - self.pos[1]
            if 0.0 < rx * dx + ry * dy <= w["reichweite"] and abs(rx * dy - ry * dx) < 0.22 \
                    and (bx, by) in self.faesser and karte.linie_frei(self.gitter, self.pos, (bx, by)):
                self._faesser_explosion(bx, by)
        treffer = [t for t in treffer if t[1].hp > 0]  # das Fass war schneller
        if not treffer:
            return 0
        sound.abspiele("treffer")
        self.treffer_zeit = self.zeit
        for lang, g in treffer:
            g.nimm_schaden(w["schaden"])           # jeder Gegner genau einmal
            g.treffer_zeit = self.zeit
            self.effekte.append((g.x, g.y, self.zeit, "funken" if g.typ in MASCHINEN else "treffer"))
            if len(self.effekte) > 60:
                del self.effekte[: len(self.effekte) - 60]
            if g.hp <= 0:
                self._besieg(g, g.x, g.y)
        return len(treffer)

    def _ionen_strahlen(self, w, winkel):
        """BFG-Regel: Strahlen im Viertelkreis um die Flugrichtung, ausgehend vom Spieler beim
        Einschlag. Wer nah vor einem Gegner steht, trifft ihn mit mehr Strahlen."""
        g, getroffen = self.gitter, set()
        for i in range(w["strahlen"]):
            if self.gitter is not g or self.zustand not in ("spiel", "boss_rush"):
                return  # Boss gefallen: Arena oder Endbild
            a = winkel + math.pi / 2 * (i / (w["strahlen"] - 1) - 0.5)
            ziel, _d = self._strahl(self.pos[0], self.pos[1], a, w["strahl_weite"])
            if ziel is None:
                continue
            if isinstance(ziel, tuple):
                self._faesser_explosion(ziel[0], ziel[1])
                continue
            ziel.nimm_schaden(self.wurf(w["strahl_schaden"]))
            ziel.treffer_zeit = self.treffer_zeit = self.zeit
            if id(ziel) not in getroffen:
                getroffen.add(id(ziel))
                self._effekt(ziel.x, ziel.y, "blitz")
            if ziel.hp <= 0:
                self._besieg(ziel, ziel.x, ziel.y)

    def _besieg(self, ziel, zx, zy):
        """Gegner beseitigen: Punkte, Effekte, Decals, Boss-Sieg (aus _schiess ausgegliedert)."""
        if ziel not in self.gegner:
            return  # Kettenexplosion: schon erledigt
        self.gegner.remove(ziel)
        zerplatzt = ziel.hp < -0.6 * ziel.max_hp and ziel.typ not in ENDGEGNER  # Doom: "gibs"
        if ziel.typ in ("schuetze", "kanonier"):  # Doom: der Kanonier laesst seine Waffe fallen
            waffe = "flinte" if ziel.typ == "schuetze" else "mg"
            self.items.append((ziel.x, ziel.y, "muni_drop" if waffe == "flinte" and waffe in self.waffen else waffe + "_drop"))
        riegel = self._feld_teile("tod_oeffnet")
        for typ, zellen in riegel:  # Doom 2, MAP07: Waende verschwinden, wenn die letzte dieser Art faellt
            if not any(g.typ == typ for g in self.gegner) and self.gitter[zellen[0][1]][zellen[0][0]] == karte.WAND:
                for x, y in zellen:
                    self.gitter[y][x] = karte.LEER
                self._jagd = (None, -9.0, {})  # Wege haben sich geaendert
                sound.abspiele("tuer")
        if self.schwierigkeit == "nightmare" and ziel.typ not in [t for t, _ in riegel] and ziel.typ in (
                "leicht", "schwer", "schuetze", "beisser", "kanonier", "raketer", "brenner", "spinne", "brutschweber",
                "ritter", "baron"):
            self._rueckkehr.append((self.zeit + WIEDERKEHR, ziel.typ, ziel.x, ziel.y))
        if ziel.typ == "brutschweber":  # Doom: beim Platzen entweichen die letzten drei
            ziel.daemonen = []
            ziel.beschwoeren(self, self.gitter, "raser", 3)
        if zerplatzt:
            sound.abspiele("explosion" if ziel.typ in MASCHINEN else "zerplatzt", (ziel.x, ziel.y))
        else:
            sound.tod(ziel.typ, (ziel.x, ziel.y))  # R23: Todes-Sound pro Gegnertyp
        fleck, stuecke = ("oel", "zerschellt") if ziel.typ in MASCHINEN else ("blut", "zerplatzt")
        self._effekt(zx, zy, stuecke if zerplatzt else "tod")
        # R20: Kadaver bleibt als gestauchtes, rotiertes Billboard liegen;
        # Blickrichtung = Richtung zum Spieler im Tötungsmoment (atan2 —
        # KEIN RNG-Zug, der Stream bleibt deterministisch).
        dx, dy = self.pos[0] - ziel.x, self.pos[1] - ziel.y
        blick = math.atan2(dy, dx) if (dx or dy) else 0.0
        if zerplatzt:
            self._decals_boss(zx, zy, fleck)  # kein Kadaver, dafuer Blut ringsum
        else:
            self.tote.append((self.etage, ziel.x, ziel.y, ziel.typ, ziel.groesse, blick))
            self.tod_zeit[(ziel.x, ziel.y)] = self.zeit
        if len(self.tote) > 24:
            del self.tote[: len(self.tote) - 24]
        self._decals_hinzu(zx, zy, fleck)  # Step 16: Blut-/Brandspur am Tötungsort
        if not zerplatzt and ziel.typ not in ENDGEGNER:  # die spritzen ohnehin in alle Richtungen
            self._decals_wand_suche(zx, zy, 0.8, fleck)
        self._etage_kills += ziel.typ not in UNGEZAEHLT  # R4: Etagen-Statistik
        self._punkte_geben(PUNKTE_BOSS if ziel.typ in (*ENDGEGNER, "kern") else PUNKTE_KILL, etage=True)
        self._erfolg("abschuss")
        if zerplatzt:
            self._erfolg("kleinteile")
        # shortcut: zaehlt die gehaltene Waffe, nicht die des Treffers (Faesser, Streit); reicht fuer einen Erfolg
        if WAFFEN[self.waffe_idx]["id"] in ("saege", "ion"):
            self._erfolg(WAFFEN[self.waffe_idx]["id"])
        if ziel.typ in ENDGEGNER:
            self._decals_boss(zx, zy)  # R15: erhoehte Gore-Dichte beim Boss-Kill
            if self.boss_rush:
                # R32: Im Boss-Rush oeffnet sich nichts — der Sieg der
                # Bonusrunde kommt nach dem letzten Boss (unten im Update).
                pass
            elif self.ng_plus and self.etage < karte.ETAGEN_NORMAL:
                # R25: NG+ — der Boss der alten letzten Etage oeffnet den Weg zu
                # Etage 7/8; der Sieg folgt erst nach dem Boss auf Etage 8 (Index 7).
                self._ng_weg_oeffnen()
            elif self.ng_plus:
                # R32: NG+-Sieg (Boss auf Etage 8) — Bonusrunde BOSS-RUSH
                # statt sofortigem Sieg-Bildschirm.
                self._boss_rush_starten()
            else:
                self.gewonnen()
        if ziel.typ == "kern":  # ohne Hirn faellt der Rest um
            for g in list(self.gegner):
                g.hp = 0
                self._besieg(g, g.x, g.y)
        # R32: Boss-Rush — nach jedem Kill (Boss oder Mini-Boss) folgt der
        # naechste Boss nach kurzer Wartezeit am fixen Arena-Spawn-Punkt.
        if self.boss_rush and not self.gegner and self._rush_idx < len(self._rush_roster):
            self._rush_warte = 1.5
        if len(self.effekte) > 60:
            del self.effekte[: len(self.effekte) - 60]

    def _boss_rush_starten(self):
        """R32: NG+-Sieg (Boss auf Etage 8) — Bonusrunde BOSS-RUSH: alle
        bisherigen Bosse nacheinander in der Arena (Reihenfolge fix, KEIN
        RNG), Punkte x3. Der Sieg-Bildschirm folgt erst nach dem letzten Boss.
        Die Arena wird als Spiel-Kopie ueber das aktive Gitter gelegt (Muster
        _ng_weg_oeffnen: das karte-Modul bleibt unangetastet, ein Neustart
        laedt die Original-Karten). Arsenal/Munition bleiben erhalten."""
        self.boss_rush = True
        self.zustand = "boss_rush"
        self._etage_schild = 0.0  # R33: kein Etage-Schild in der Boss-Rush-Arena
        arena = karte.ARENA_RUSH
        self._gittere[self.etage] = [list(zeile) for zeile in arena["gitter"]]
        sx, sy = arena["start"]
        self.pos = (sx + 0.5, sy + 0.5)
        self.tempo = [0.0, 0.0]
        self.items = [(x + 0.5, y + 0.5, art) for x, y, art in arena["items"]]
        self.gegner = []
        self.projektile = []
        self.deko, self.kloetze, self.faesser = [], [], []  # gehoerten zur Etage, nicht zur Arena
        self._hinterhalt = []
        self._aufzuege, self._schalter, self._senkt, self._waechst = [], [], [], []
        self.z = self.z_sicht = 0.0
        self._geheim = []  # R6: Geheimmauern der Etage 8 entfallen in der Arena
        self.gefahren = {}  # R8: Gefahrenboeden der Etage 8 entfallen in der Arena
        self._rush_roster = _boss_rush_roster()
        self._rush_idx = 0
        self._rush_warte = 2.0  # kurze Pause bis zum ersten Boss
        # R32: Das NG+-Unlock ist mit dem Etage-8-Boss-Kill gesichert — auch
        # wenn die Bonusrunde danach verloren geht, bleibt NG+ freigeschaltet.
        self.ng_plus_freigeschaltet = True
        sound.abspiele("tuer")

    def _boss_rush_aktualisiere(self, dt):
        """R32: Boss-Rush-Logik — ein Boss nach dem anderen am fixen Spawn-
        Punkt; nach dem letzten Kill folgt der normale Sieg (gewonnen()).
        Reihenfolge fix (siehe _boss_rush_roster), KEIN RNG."""
        if self._rush_idx >= len(self._rush_roster):
            if not self.gegner:
                self.gewonnen()  # R32: Sieg der Bonusrunde — alle Bosse erledigt
            return
        if not self.gegner:
            self._rush_warte -= dt
            if self._rush_warte <= 0.0:
                self._rush_boss_spawnen()

    def _rush_boss_spawnen(self):
        """R32: Den naechsten Roster-Boss am fixen Arena-Spawn-Punkt setzen.
        Skalierung wie _etage_laden: Mini-Upgrade VOR der Schwierigkeits-
        Skalierung (Kampffaktor) — die Bosse entsprechen damit denen, die der
        Spieler in Etage 2-5/6/8 bereits bekaempft hat. KEIN RNG."""
        rolle, basis_typ, ei = self._rush_roster[self._rush_idx]
        self._rush_idx += 1
        bx, by = karte.ARENA_RUSH["boss_spawn"]
        g = Gegner(basis_typ, bx + 0.5, by + 0.5, self.zufall, ei)
        if rolle == "mini":
            g.werde_mini()  # R14: Mini-Stats (Skalierung intern mit Etage ei)
        fk = self.kampffaktor
        if fk != 1.0:
            g.max_hp = max(1, int(round(g.max_hp * fk)))
            g.hp = g.max_hp
            g.tempo_mult = fk
        g.wach = True
        self.gegner.append(g)
        sound.abspiele("tuer")  # Portal-Erscheinen akustisch kenntlich machen

    def _ng_weg_oeffnen(self):
        """R25: NG+ — nach dem Boss-Tod auf Etage 6 (Index 5) erscheint an seiner
        Stelle ein HOCH-Portal zu den Zusatzetagen 7-8. Aendert NUR die Spiel-Kopie
        des Gitters (_gittere); das Karten-Modul bleibt unangetastet, damit der
        Normalspiel-Pfad bit-identisch bleibt. Der Sieg folgt erst nach dem Boss auf
        Etage 8 (Index 7) — siehe _besieg."""
        x, y = karte.NG_AUSGANG
        self._gittere[self.etage][y][x] = karte.HOCH
        sound.abspiele("tuer")  # Portal-Erscheinen akustisch kenntlich machen

    def _raser_explosion(self, raser):
        """R5: Der Raser detosiert im Nahkampf — Explosion + Splash-Schaden auf den
        Spieler (Ruestung absorpt ihren Anteil). Keine Punkte und keine Kill-Statistik:
        Selbstzerstoerung zaehlt nicht als 'abgeschossener' Gegner."""
        raser.hp = 0
        self.gegner.remove(raser)
        zx, zy = raser.x, raser.y
        sound.tod(raser.typ, (raser.x, raser.y))  # R23: Steig-Alarm + Detonation statt generischer Explosion
        self.effekte.append((zx, zy, self.zeit, "explosion"))
        if len(self.effekte) > 60:
            del self.effekte[: len(self.effekte) - 60]
        self._decals_hinzu(zx, zy)
        self._decals_wand_suche(zx, zy)  # R15: Wand-Gore am Nahkampf-/Splash-Tötungsort
        if raser.feind is not None:  # im Streit trifft es den Rivalen
            self.gegner_treffer(raser.feind, RASER_EXPLOSION_SCHADEN * wucht(self.etage), raser)
        if (math.hypot(zx - self.pos[0], zy - self.pos[1]) <= RASER_EXPLOSION_RADIUS
                and karte.linie_frei(self.gitter, self.pos, (zx, zy))):
            self.nimm_schaden(RASER_EXPLOSION_SCHADEN * wucht(self.etage), (zx, zy))
        if self.hp <= 0 and self.zustand == "spiel":
            self.hp = 0
            self.verloren()

    def _fass_trigger(self, x, y):
        """R16: Ein Projektil/Einschlagpunkt streift ein explosives Fass
        (Radius 0.5) -> Detonation. True = Projektil verbraucht (Doom: das
        Fass faengt den Schuss)."""
        for (bx, by) in list(self.faesser):
            if math.hypot(bx - x, by - y) <= FASS_TRIGGER_RADIUS:
                self._faesser_explosion(bx, by)
                return True
        return False

    def _faesser_explosion(self, bx, by):
        """R16: Detonation eines explosiven Fasses — Doom-Flaechenschaden auf
        Gegner UND Spieler (Sichtlinie vom Fass aus; Kills zaehlen wie sonst
        Punkte/Statistik). Russ an Boden und Waenden, Explosionseffekt (loort den
        Step-24-Screen-Shake) + Sound. Kettenreaktion: benachbarte Faesser im
        Radius 2.0 bekommen eine kurze Lunte (siehe _fass_ketten; kein RNG)."""
        self.faesser = [(fx, fy) for (fx, fy) in self.faesser if (fx, fy) != (bx, by)]
        sound.abspiele("explosion", (bx, by))
        self.effekte.append((bx, by, self.zeit, "explosion"))
        if len(self.effekte) > 60:
            del self.effekte[: len(self.effekte) - 60]
        self._decals_hinzu(bx, by, "brand")
        self._decals_wand_suche(bx, by, 1.2, "brand")
        self._flaechenschaden(bx, by, FASS_EXPLOSION_SCHADEN, FASS_EXPLOSION_RADIUS)
        for fass in self.faesser:
            if math.dist(fass, (bx, by)) <= FASS_EXPLOSION_RADIUS:
                self._lunten.setdefault(fass, self.zeit + FASS_LUNTE)

    def _fass_ketten(self):
        """Doom: Die Explosion laeuft von Fass zu Fass, man kann ihr noch davonrennen."""
        for fass in [f for f, wann in self._lunten.items() if wann <= self.zeit]:
            del self._lunten[fass]
            if fass in self.faesser:  # sonst inzwischen direkt getroffen
                self._faesser_explosion(*fass)

    def _decals_hinzu(self, x, y, fleck="blut"):
        """Persistente Floor-Decals (Step 16): Blutpfuetze + Brandspur am Tötungsort.
        Variety ueber Positions-Hash (3 Varianten); bleibt bei Etagenwechseln erhalten
        (etage-Tag im Eintrag); Cap gegen Performance-Drift (R15: auf 180 erhoeht)."""
        variant = int(abs(x * 13 + y * 29)) % 3
        self.decals.append((self.etage, x, y, fleck, variant))
        self.decals.append((self.etage, x + 0.12, y - 0.08, "brand", variant))
        if len(self.decals) > 180:
            del self.decals[:len(self.decals) - 180]

    _RICHTUNGEN_8 = ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0),
                     (0.71, 0.71), (-0.71, 0.71), (0.71, -0.71), (-0.71, -0.71))

    def _decals_wand_suche(self, x, y, max_abstand=2.0, fleck="blut"):
        """R15: Wand-Spritzer (Doom-Gore) um einen (Splash-)Tötungsort: 8-Richtungs-Scan
        findet die naechste Wand; der Spritzer liegt in der letzten offenen Zelle vor der
        Wand. Deterministisch (kein RNG), Art 'blut_wand' (senkrechter Spritzer)."""
        for (dx, dy) in self._RICHTUNGEN_8:
            lx, ly = x, y  # letzter sicher-offener Punkt auf dem Strahl
            gefunden = False
            t = 0.15
            while t <= max_abstand:
                cx = int(x + dx * t)
                cy = int(y + dy * t)
                if not (0 <= cy < karte.KARTE_HOEHE and 0 <= cx < karte.KARTE_BREITE):
                    break
                if self.gitter[cy][cx] in karte.SOLID:
                    gefunden = True
                    break
                lx, ly = x + dx * t, y + dy * t
                t += 0.15
            if not gefunden:
                continue  # keine Wand in diese Richtung
            variant = int(abs(lx * 17 + ly * 31)) % 3
            self.decals.append((self.etage, lx, ly, fleck + "_wand", variant))
        if len(self.decals) > 180:  # auch Raketen gegen die Wand zaehlen
            del self.decals[:len(self.decals) - 180]

    def _decals_boss(self, x, y, fleck="blut"):
        """R15: Boss-Kill = erhoehte Gore-Dichte: Blut-Burst (4 Pfuetzen um den Kill)
        + Wand-Spritzer in alle gefundenen Richtungen."""
        for (ox, oy) in ((0.34, 0.22), (-0.30, 0.28), (0.18, -0.36), (-0.38, -0.18)):
            variant = int(abs((x + ox) * 13 + (y + oy) * 29)) % 3
            self.decals.append((self.etage, x + ox, y + oy, fleck, variant))
        self._decals_wand_suche(x, y, fleck=fleck)

    def _items_einsammeln(self):
        if self.hp <= 0:  # tot ist tot: ein Heilpaket unter den Fuessen rettet nicht mehr
            return
        bleiben = []
        for (x, y, art) in self.items:
            if math.hypot(x - self.pos[0], y - self.pos[1]) < 0.6 and self._braucht(art):
                self.aufnahme_zeit = self._aufloesung_zeit = self.zeit
                self._aufloesung_text = MELDUNG.get(art) or KRAFT_NAMEN.get(art) or WAFFEN[WAFFEN_INDEX[art[6:]]]["name"]
                if art in ("mg_drop", "flinte_drop") and art[:-5] not in self.waffen:
                    self.waffen.append(art[:-5])
                    self._waffe_neu = self.zeit
                    self.waffe_idx = WAFFEN_INDEX[art[:-5]]
                if art in ("muni_drop", "mg_drop", "flinte_drop"):  # Beute zaehlt nicht fuer den 100%-Bonus
                    self._muni_geben("pistole", 10)
                    self._muni_geben("schrot", 4)
                    sound.abspiele("muni" if art == "muni_drop" else "waffen_up")
                    continue
                if art == "schluessel":
                    self.schluessel += 1
                    self._punkte_geben(PUNKTE_TUER)
                    sound.abspiele("schluessel")
                elif art == "heil":
                    if self.hp < 25:  # Doom: "a medikit that you REALLY need!"
                        self._aufloesung_text = "SANITÄTSPAKET — HÖCHSTE ZEIT!"
                    self.hp = max(self.hp, min(HP_MAX, self.hp + HEIL_BETRAG))
                    self._punkte_geben(PUNKTE_TUER)
                    sound.abspiele("heil")
                elif art == "heil_klein":  # Doom: Stimpack
                    self.hp = max(self.hp, min(HP_MAX, self.hp + 10))
                    sound.abspiele("heil")
                elif art.startswith("schluessel_"):
                    self.farbschluessel.append(art[11:])
                    sound.abspiele("schluessel")
                elif art == "bonus_hp":
                    self.hp = min(HP_BONUS_MAX, self.hp + 2)
                    sound.abspiele("muni")
                elif art == "bonus_panzer":
                    self.ruestung = min(HP_BONUS_MAX, self.ruestung + 2)
                    self.ruestung_klasse = max(1, self.ruestung_klasse)
                    sound.abspiele("muni")
                elif art == "seele":
                    self.hp = min(HP_BONUS_MAX, self.hp + 100)
                    sound.abspiele("heil")
                elif art == "mega":  # Doom 2: Megasphaere
                    self.hp = max(self.hp, HP_BONUS_MAX)
                    self.ruestung, self.ruestung_klasse = float(HP_BONUS_MAX), 2
                    sound.abspiele("heil")
                elif art == "karte":
                    self._karte_aufdecken()
                    sound.abspiele("waffen_up")
                elif art in KRAFT_DAUER:
                    self.kraft[art] = self.zeit + KRAFT_DAUER[art]
                    if art == "berserk":
                        self.hp = max(self.hp, HP_MAX)
                        self.waffe_idx, self._notfaust = WAFFEN_INDEX["faust"], False  # Doom zueckt sie gleich
                    sound.abspiele("waffen_up")
                elif art == "rucksack":  # doppelte Taschen plus etwas von allem
                    self.muni_max = 2 * MUNI_MAX
                    for wid in ("pistole", "schrot"):
                        self._muni_geben(wid, 20)
                    self._muni_geben("rakete", 1)
                    sound.abspiele("waffen_up")
                elif art == "muni" or art in KISTEN:
                    # Der Legacy-Typ "muni" fuellt den Pool der aktiven Waffe.
                    if art in KISTEN:
                        self._einlagern(*KISTEN[art])
                    else:
                        self._muni_geben(WAFFEN[self.waffe_idx]["id"], MUNI_BETRAG)
                    self._punkte_geben(PUNKTE_TUER)
                    sound.abspiele("muni")
                elif art.startswith("ruestung_"):  # Ruestungspack (R1)
                    self._nimm_ruestung(art[9:])
                    self._punkte_geben(PUNKTE_TUER)
                    sound.abspiele("ruestung")
                elif art.startswith("waffe_"):  # Waffen-Pickup (Schritt 20)
                    wid = art[6:]
                    wi = WAFFEN_INDEX[wid]
                    if wid in self.waffen:  # Dublette: Nachschub
                        nachschub = int(WAFFEN_AMMO.get(wid, 0) * 0.6)
                        if nachschub:  # R17: Ketten-Saege hat keinen Munitionspool
                            self._muni_geben(wid, nachschub)  # R21: in den Typ-Pool
                    else:
                        self.waffen.append(wid)
                        self._waffe_neu = self.zeit
                        self._muni_geben(wid, WAFFEN_AMMO.get(wid, 0))  # R21: Typ-Pool
                        if not WAFFEN[wi].get("nahkampf"):
                            self.waffe_idx = wi  # Auto-Aquip; R17: Saege bleibt manuell umschaltbar
                    self._punkte_geben(PUNKTE_WAFFE)
                    sound.abspiele("waffen_up")
                self._etage_items += 1  # R4: Etagen-Statistik
                for koeder in [k for k in self._koeder_offen if tuple(k[0]) == (int(x), int(y))]:
                    self._koeder_offen.remove(koeder)
                    self._einfall(koeder[1])
                self._etage_punkte += (PUNKTE_WAFFE if art.startswith("waffe_") else PUNKTE_TUER) * self.punkte_mult()
            else:
                bleiben.append((x, y, art))
        self.items = bleiben

    def _braucht(self, art):
        """Doom: Volle Vorraete bleiben liegen, bis man sie braucht."""
        if art in ("heil", "heil_klein"):
            return self.hp < HP_MAX
        if art in KISTEN:
            typ = KISTEN[art][0]
            return getattr(self, VORRAT[typ]) < self._grenze(typ)
        if art.startswith("ruestung_"):
            return self.ruestung < RUESTUNG[art[9:]]["max"]
        wid = art[6:] if art.startswith("waffe_") else art[:-5] if art in ("mg_drop", "flinte_drop") else None
        if wid is not None and wid not in self.waffen:
            return True
        if art.endswith("_drop"):
            return self._zellen < self._grenze("zelle") or self._schroten < self._grenze("schrote")
        if wid is not None:  # Dublette ist nur Munition wert
            return MUNI_TYP.get(wid) is not None and self._muni_von(wid) < self._grenze(MUNI_TYP[wid])
        return True

    def _nimm_ruestung(self, typ):
        """Doom: Der Fund ersetzt die getragene Panzerung ganz, mit vollen 100 oder 200 Punkten."""
        info = RUESTUNG[typ]
        self.ruestung_klasse, self.ruestung = info["klasse"], info["max"]

    def _nachbar_zellen(self):
        px, py = self.pos
        for cy in range(max(0, int(py) - 1), min(karte.KARTE_HOEHE, int(py) + 2)):
            for cx in range(max(0, int(px) - 1), min(karte.KARTE_BREITE, int(px) + 2)):
                yield cx, cy

    def _freie_tueren(self):
        """Tueren ohne Schloss wie in Doom: Spieler und wache Gegner oeffnen sie, nach TUER_OFFEN fallen
        sie zu — steht jemand darunter, fahren sie wieder hoch."""
        g = self.gitter
        wesen = [self.pos] + [(m.x, m.y) for m in self.gegner]
        for (etage, cx, cy), zu in self.tuer_zu.copy().items():
            if etage != self.etage or self.zeit < zu - TUER_FAHRT:
                continue
            if any(abs(x - cx - 0.5) < 0.9 and abs(y - cy - 0.5) < 0.9 for x, y in wesen):
                self.tuer_zu[(etage, cx, cy)] = self.zeit + 1.0 + TUER_FAHRT
            elif self.zeit >= zu:
                g[cy][cx] = karte.TUER_FREI
                sound.abspiele("tuer_zu", (cx + 0.5, cy + 0.5))
                del self.tuer_zu[(etage, cx, cy)]
        for x, y in [self.pos] + [(m.x, m.y) for m in self.gegner if m.wach and m.blick is not None]:
            for cx, cy in ((int(x) + 1, int(y)), (int(x) - 1, int(y)), (int(x), int(y) + 1), (int(x), int(y) - 1)):
                if 0 <= cx < karte.KARTE_BREITE and 0 <= cy < karte.KARTE_HOEHE and g[cy][cx] == karte.TUER_FREI \
                        and math.hypot(cx + 0.5 - x, cy + 0.5 - y) < TUER_RADIUS:
                    self._tuer_auf(cx, cy)
                    self.tuer_zu[(self.etage, cx, cy)] = self.zeit + TUER_OFFEN

    def _tuer_auf(self, cx, cy):
        g = self.gitter
        g[cy][cx] = karte.LEER
        # Step 19 (rein visuell): Panel-Fahr-Animation registrieren; Flae_achse =
        # Normale der Tuerflaeche (0 = x, 1 = y) -> Renderer skaliert die Breite.
        _solid = lambda zx, zy: (not (0 <= zx < karte.KARTE_BREITE and 0 <= zy < karte.KARTE_HOEHE)
                                 or g[zy][zx] in karte.SOLID)
        self.tuer_anim[(self.etage, cx, cy)] = (self.zeit, 1 if (_solid(cx - 1, cy) and _solid(cx + 1, cy)) else 0)
        sound.abspiele("tuer", (cx + 0.5, cy + 0.5))  # auch Gegner oeffnen Tueren, weit weg ist das leise

    def _tueren(self):
        self._freie_tueren()
        g = self.gitter
        px, py = self.pos
        for cx, cy in self._nachbar_zellen():
            farbe = karte.FARBTUER.get(g[cy][cx])
            zu = farbe not in self.farbschluessel if farbe else g[cy][cx] == karte.TUER and self.schluessel <= 0
            if zu and math.hypot(cx + 0.5 - px, cy + 0.5 - py) < TUER_RADIUS:
                text = {"rot": "ROTER", "blau": "BLAUER"}.get(farbe, "GELBER") + " SCHLÜSSEL FEHLT"
                if self._aufloesung_text != text or self.zeit - self._aufloesung_zeit > 0.5:  # einmal je Versuch
                    sound.abspiele("versperrt")
                self._aufloesung_text, self._aufloesung_zeit = text, self.zeit
                continue
            if (farbe or (g[cy][cx] == karte.TUER and self.schluessel > 0)) and math.hypot(cx + 0.5 - px, cy + 0.5 - py) < TUER_RADIUS:
                self._tuer_auf(cx, cy)
                if not farbe:
                    self.schluessel -= 1
                    self._einfall(self._einfall_offen)
                    self._einfall_offen = []
                self._punkte_geben(PUNKTE_TUER, etage=True)  # R4: Etagen-Statistik
                return

    def _einfall(self, arten):
        """Doom: Beim Aufschliessen oder Griff nach dem Koeder teleportiert sich Verstaerkung in den Ruecken des Spielers."""
        tabu = self._gesperrt() | set(self.gefahren)
        hinten = sorted(z for z, d in self.jagd_feld().items() if 7 <= d <= 16 and z not in tabu
                        and math.hypot(z[0] + 0.5 - self.pos[0], z[1] + 0.5 - self.pos[1]) > 6.5)
        for i, typ in enumerate(arten):
            if hinten:
                x, y = hinten.pop(self.zufall.randrange(len(hinten)))
                self._rueckkehr.append((self.zeit + 0.7 + 0.4 * i, typ, x + 0.5, y + 0.5))

    def _treppen(self):
        if self.treppen_cd > 0.0:
            return
        g = self.gitter
        px, py = self.pos
        for cx, cy in self._nachbar_zellen():
            z = g[cy][cx]
            # Doom: kein Zurueck ins vorige Level — der Eingang (RUNTER) bleibt verschlossen
            if z in (karte.HOCH, karte.GEHEIMAUSGANG) and math.hypot(cx + 0.5 - px, cy + 0.5 - py) < TREPPEN_RADIUS:
                # R18: 100%-Bonus — vor dem Statistik-Capture pruefen, damit er in die
                # Etagen-Punkte einfliesst. Gegner-Kriterium: keine lebenden Gegner mehr
                # uebrig (Raser-Selbstzerstoerung zaehlt nicht als „abgeschossener Kill",
                # aber die Etage gilt als geraeumt).
                tt = self._etage_total
                # Panzerung, die nichts mehr bringt, muss liegen bleiben und zaehlt als erledigt
                funde = self._etage_items + sum(i[2].startswith("ruestung_") and not self._braucht(i[2]) for i in self.items)
                voll = not self.gegner and funde >= tt["items"] and not self._geheim
                bonus_wert = 0
                if voll:
                    self._punkte_geben(PUNKTE_BONUS100, etage=True)  # R13: NG+ x2 zentral
                    bonus_wert = PUNKTE_BONUS100 * self.punkte_mult()
                # R4: Statistik der verlassenen Etage sichern, bevor _etage_laden sie zuruecksetzt
                stats = {"etage": self.etage + 1, "kills": self._etage_kills,
                         "items": funde, "punkte": self._etage_punkte}
                # R35: Geheimnis-Zaehler (Doom: SECRETS FOUND) — (gefunden, total)
                # zum Zeitpunkt des Etagenwechsels; _etage_laden setzt _geheim erst
                # danach zurueck, deshalb hier snapshotten.
                stats["geheim"] = (tt["geheim"] - len(self._geheim), tt["geheim"])
                if voll:
                    stats["bonus100"] = bonus_wert
                stats["level_zeit"] = self.zeit - self._etage_start[0]
                for kennung, geschafft in (("alles", voll), ("unversehrt", self._unversehrt),
                                           ("schnell", stats["level_zeit"] <= RICHTZEIT[self.etage]),
                                           ("geheimetage", z == karte.GEHEIMAUSGANG)):
                    if geschafft:
                        self._erfolg(kennung)
                # Geheimetage: hinein nur durch den Geheimausgang, danach weiter hinter dessen Etage
                self.etage = next(ziel for ziel, von in karte.GEHEIM_VON.items() if von == self.etage) \
                    if z == karte.GEHEIMAUSGANG else karte.oberhalb(self.etage) + 1
                ax, ay = karte.ANKUNFT[self.etage]
                self.pos = (ax + 0.5, ay + 0.5)
                self.tempo = [0.0, 0.0]
                self.treppen_cd = TREPPEN_CD
                self._punkte_geben(PUNKTE_TREPPEN)
                sound.abspiele("treppe")
                self._etage_laden(abrechnung=True)
                stats["total"] = tt
                stats["richtzeit"] = RICHTZEIT[stats["etage"] - 1]
                stats["gesamt"] = self.punkte
                stats["zeit"] = self.zeit
                self._intermission = stats
                return

    # ---- Zeichnen
    def zeichne(self, screen):
        licht.visier = self._kraft_zeigt("visier")
        nebel = self._nebel
        if nebel != self._sichtweite() and int(self.zeit * 11) % 3 == 0:  # das Licht flackert im Ausgehen
            nebel = 13.0
        engine.FOG_END = texturen.FOG_ENDE = 24.0 if licht.visier else nebel  # mehr traegt engine._DEKO_PAD nicht
        z = self.z_sicht
        if self.zustand != "verloren" and self.optionen["shake"]:  # Doom: die Sicht nickt beim Gehen
            self.z_sicht = max(-0.4, z + 0.035 * self._wippen() * math.sin(self.zeit * 11.0) - self._federn)
        engine.zeichne(self, screen)
        self.z_sicht = z
        if nebel < 13.0 and not licht.visier:
            f = int(255 - 14 * (13.0 - nebel))
            screen.fill((f, f, min(255, f + 12)), special_flags=pygame.BLEND_RGB_MULT)
        if self.optionen["hell"]:
            _aufhellen(screen, self.optionen["hell"])
        if self.zustand != "verloren":
            if (getattr(self, "optionen", None) or {}).get("zielhilfe", True):
                self._zeichne_zielhilfe(screen)  # R34: Ziel-Hilfelinie (Options-Gate)
            self._zeichne_waffe(screen)
        if self.automap_an:
            self._zeichne_automap(screen)
        self._zeichne_hud(screen)
        if not self.automap_an:  # dort steht der Name schon in der Kopfzeile
            self._zeichne_etage_schild(screen)  # R33: Etagen-Schild beim Betreten
        if self._intermission is not None:
            self._zeichne_intermission(screen)
        if self.optionen["farbenblind"]:
            _farbfilter(screen)

    def _font(self, groesse, mono=False):
        cache = self._schrift if not mono else self.__dict__.setdefault("_schrift_m", {})
        if groesse not in cache:
            pfad = next((p for p in (_MONO_PFDE if mono else _SCHRIFT_PFDE) if os.path.exists(p)), None)
            cache[groesse] = pygame.font.Font(pfad, groesse) if pfad else pygame.font.Font(None, groesse)
        return cache[groesse]

    def text(self, screen, s, x, y, groesse=24, farbe=None, mitte=False, mono=False):
        bild = self._font(groesse, mono).render(str(s), True, farbe or (236, 240, 245))
        screen.blit(bild, bild.get_rect(center=(x, y)) if mitte else (x, y))

    def vorladen(self):
        texturen.flaichen_skaliert()
        for waffe in WAFFEN:  # bis 20 ms je Bild, das ruckelte beim ersten Waffenwechsel
            for phase in (0, 1):
                waffenbild(waffe["id"], phase)
        texturen.vorladen()
        sound.starte()  # sonst bliebe das Titelstueck stumm, bis der erste Klang faellt
        sound.musik_vorbauen(0)
        gc.freeze()  # Karten und Texturen bleiben ohnehin; die Muellabfuhr durchsuchte sie sonst mitten im Bild
        gc.set_threshold(20000, 20, 20)

    def _szenenmusik(self):
        """Doom 2: Titel und Abrechnung haben eigene Stuecke, die Etage setzt danach selbst wieder ein."""
        if self.zustand in ("menue", "intro", "besetzung"):
            sound.musik_szene("titel")
        elif self.zustand == "gewonnen" and self._schlusstext is not None:
            sound.musik_szene("abschluss")
        elif self.zustand == "spiel" and self._intermission is not None and not self.pausiert and not self.vorfuehrung:
            sound.musik_szene("abschluss")

    def zeichne_alles(self, screen):
        self._szenenmusik()
        if self.zustand == "menue":
            self._zeichne_menue(screen)
            return
        if self.zustand == "intro":  # R33: Intro-Karten vor dem ersten Spiel
            self._zeichne_intro(screen)
            return
        if self.zustand == "besetzung":
            self._zeichne_besetzung(screen)
            return
        if self.zustand == "gewonnen" and self._schlusstext is not None:
            self._zeichne_schlusstext(screen)
            return
        self.zeichne(screen)
        if self.zustand in ("spiel", "boss_rush") and self.pausiert:
            self.zeichne_pause(screen)  # R22/R32: Pause-Overlay ueber dem eingefrorenen Bild
        if self.zustand == "gewonnen" or self.zustand == "verloren" and self._tod >= 1.0:
            self._zeichne_ende(screen)
        self._zeichne_toasts(screen)
        if self.vorfuehrung and pygame.time.get_ticks() // 700 % 2:
            self.text(screen, "VORFÜHRUNG — TASTE DRÜCKEN", screen.get_width() // 2, screen.get_height() - 110, 24, (250, 205, 90), mitte=True)

    def _wippen(self):
        """Ausschlag 0..1, waechst wie in Doom quadratisch mit dem Lauftempo."""
        return min(1.0, (math.hypot(*self.tempo) / (GESCHWINDIGKEIT * RENNEN)) ** 2)

    def _waffenlicht(self):
        """Doom: Die Waffe liegt im Licht des Raums. Helligkeit in Zehnteln, 10 = voll."""
        if licht.visier or self._kraft_an("unverwundbar"):
            return 10
        hell = 0.6 + 0.4 * licht.stufe(self.etage, (int(self.pos[0]), int(self.pos[1]))) / (licht.LEVELS - 1)
        return round(10 * hell * (0.75 if self._nebel < 13.0 else 1.0))

    def _zeichne_waffe(self, screen):
        w, h = screen.get_size()
        dunkler = self.__dict__.setdefault("_waffe_dunkel", {})  # Cache je Waffe, Phase und Helligkeit
        wechsel = (self.zeit - self.wechsel_zeit) / WECHSEL_DAUER
        idx = self._waffe_alt if wechsel < 0.5 else self.waffe_idx  # erst alte senken, dann neue heben
        wid = WAFFEN[idx]["id"]
        seitlich = self.zeit - self.letzter_schuss
        phase = int({"mg": seitlich < 0.15 and self.zeit * 20 % 2 >= 1, "saege": self.zeit * 16 % 2 >= 1,
                     "rakete": seitlich < 0.4, "schrot": 0.45 < seitlich < 1.35}.get(wid, False))
        g = waffenbild(wid, phase)
        gw = g.get_width()
        zehntel = self._waffenlicht() if seitlich > 0.1 else 10  # der Schuss leuchtet sie aus
        if zehntel < 10:
            if (wid, phase, zehntel) not in dunkler:
                dunkler[wid, phase, zehntel] = g.copy()
                dunkler[wid, phase, zehntel].fill((zehntel * 255 // 10,) * 3, special_flags=pygame.BLEND_RGB_MULT)
            g = dunkler[wid, phase, zehntel]
        kick = WAFFEN[idx].get("rueckstoss", 22.0)
        dauer = 0.12 if kick < 60.0 else 0.30
        ruck = kick * (1.0 - seitlich / dauer) if seitlich < dauer else 0.0
        if wid == "schrot" and 0.35 < seitlich < 1.45:  # Super-Shotgun: Laeufe abkippen und nachladen
            ruck += 55.0 * math.sin(math.pi * (seitlich - 0.35) / 1.10)
        if wid == "flinte" and 0.3 < seitlich < 0.75:  # durchladen
            ruck += 34.0 * math.sin(math.pi * (seitlich - 0.3) / 0.45)
        if wid == "faust":  # stoesst nach vorn statt zurueck
            ruck = -75.0 * math.sin(math.pi * seitlich / 0.3) if seitlich < 0.3 else 0.0
        if 0.0 <= wechsel < 1.0:
            ruck += 230.0 * (1.0 - abs(2.0 * wechsel - 1.0))
        # Step 22: Rueckstoß verstaerkt — zusaetzlicher seitlicher Kick waehrend des Ruckels
        # Doom: im Gehen pendelt die Waffe im Bogen, beim Schiessen steht sie still
        bogen = self._wippen() * max(0.0, min(1.0, (seitlich - 0.3) * 4.0))
        sw_x = math.cos(self.zeit * 3.45) * 44.0 * bogen + math.sin(self.zeit * 1.7) * 1.5 \
            + (ruck * 0.5 if wid == "faust" else ruck * 0.35 * math.sin(seitlich * 90.0))
        sw_y = abs(math.sin(self.zeit * 3.45)) * 30.0 * bogen + math.sin(self.zeit * 2.3) * 1.5 + ruck
        x = int(w / 2 - gw / 2 + sw_x)
        y = int(h - 264 + sw_y)  # Muendung am Fadenkreuz, das Heck verschwindet hinter der Statusleiste
        g.set_alpha(90 if self._kraft_zeigt("unsichtbar") else 255)
        screen.blit(g, (x, y))
        laedt = self._ladung is not None and wid == "ion"
        if seitlich < 0.07 and wid != "faust" or laedt:  # Mündungsblitz mit Gluthalo, Farbe je Waffe (Schritt 20)
            f = max(0.0, 1.0 - (self._ladung - self.zeit) / WAFFEN[idx]["laden"]) if laedt else 1.0 - seitlich / 0.07
            farbe = _MUND_FARBE.get(wid, (255, 210, 110))
            fx, fy = x + gw // 2, y + 12
            feuer = muendungsfeuer(farbe, int(f * 3.99), int(self.letzter_schuss * 50) % 4, 3 if wid in ("schrot", "rakete") else 2)
            screen.blit(feuer, feuer.get_rect(center=(fx, fy)))

    def _status_bar_bieten(self, w, h):
        """Doom-Statusleiste (unten): dunkles Metall mit Paneele, Kanten und Nieten; gecacht."""
        if "_status_bar" not in self.__dict__ or self._status_bar.get_width() != w:
            bar_hoehe = 88
            bar = pygame.Surface((w, bar_hoehe))
            for y in range(bar_hoehe):  # Verlauf dunkles Braungrau
                t = y / max(1, bar_hoehe - 1)
                c = tuple(int(a + (b - a) * t) for a, b in zip((66, 58, 50), (28, 24, 20)))
                pygame.draw.line(bar, c, (0, y), (w, y))
            pygame.draw.line(bar, (118, 104, 88), (0, 0), (w, 0), 2)   # obere Fase hell
            pygame.draw.line(bar, (44, 38, 32), (0, 2), (w, 2))
            pygame.draw.line(bar, (16, 13, 11), (0, bar_hoehe - 2), (w, bar_hoehe - 2), 2)
            r = random.Random(12)  # fleckiger Stein wie in Doom
            for _ in range(2600):
                t = r.choice((-9, -5, 5, 8))
                bar.fill((abs(t),) * 3, (r.randrange(w), r.randrange(3, bar_hoehe - 2), r.randrange(2, 7), 2),
                         pygame.BLEND_RGB_ADD if t > 0 else pygame.BLEND_RGB_SUB)
            for x0, x1 in zip(HUD_FELDER, HUD_FELDER[1:]):  # versenkte Felder
                feld = pygame.Rect(x0 + 3 + (w - 960) // 2, 5, x1 - x0 - 6, bar_hoehe - 11)
                bar.fill((172, 166, 160), feld, pygame.BLEND_RGB_MULT)
                pygame.draw.lines(bar, (16, 13, 11), False, [feld.bottomleft, feld.topleft, feld.topright], 2)
                pygame.draw.lines(bar, (112, 98, 84), False, [feld.bottomleft, feld.bottomright, feld.topright], 2)
            self._status_bar = bar
        return self._status_bar

    def _grosstext(self, screen, s, x, farbe=(196, 26, 18), y=463, anker=0.5, mal=3, alpha=255):
        """Doom: grobe, plastische Schrift; anker 0 = x ist der linke Rand, 0.5 = Mitte, 1 = rechter Rand."""
        bilder = self.__dict__.setdefault("_grosse", {})
        if (s, farbe, mal) not in bilder:
            schrift = self._font(17, True).render(s, False, (255, 255, 255))
            roh = pygame.Surface(schrift.get_size(), pygame.SRCALPHA)  # ungeglaettete Schrift hat nur eine Palette
            roh.blit(schrift, (0, 0))
            kante = roh.get_bounding_rect()
            gross_h = self._font(17, True).render("H", False, (255, 255, 255))  # Umlautpunkte ragen darueber hinaus
            oben = gross_h.get_bounding_rect().y + roh.get_height() - gross_h.get_height() - kante.y
            roh = pygame.transform.scale_by(roh.subsurface(kante), mal)
            b, h = roh.get_size()
            bild = pygame.Surface((b + mal, h + mal), pygame.SRCALPHA)
            for versatz, faktor in ((mal, 0.16), (0, 1.0)):
                ton = roh.copy()
                for z in range(h):  # oben hell, unten dunkel
                    f = faktor * (1.25 - 0.6 * z / h)
                    ton.fill(tuple(min(255, int(c * f)) for c in farbe) + (255,), (0, z, b, 1), pygame.BLEND_RGBA_MULT)
                bild.blit(ton, (versatz, versatz))
            bilder[s, farbe, mal] = bild, oben * mal
        bild, oben = bilder[s, farbe, mal]
        bild.set_alpha(alpha)
        screen.blit(bild, (x - int(bild.get_width() * anker), y - oben))

    def _zeichne_hud(self, screen):
        w, h = screen.get_size()
        cx, cy = w // 2, h // 2
        # Doom-Statusleiste unten
        screen.blit(self._status_bar_bieten(w, h), (0, h - 88))
        leiste = _seite(screen, 1)
        # ---- R32: Boss-Rush-Banner (Bonusrunde nach NG+-Sieg)
        if self.boss_rush:
            n = len(self._rush_roster)
            self._grosstext(screen, f"BOSS-RUSH  BOSS {max(1, min(self._rush_idx, n))}/{n}", w // 2, (255, 120, 90), y=68, mal=2)
        label = (172, 152, 128)
        ziffer = (255, 196, 90)  # Doom-Gelb/Orange für Live-Zahlen
        self.text(leiste, WAFFEN[self.waffe_idx]["name"], 56, 520, 13, label, mitte=True)
        if not WAFFEN[self.waffe_idx].get("nahkampf"):  # R17: Saege = unbegrenzt
            self._grosstext(leiste, str(self.munition), 56)
        # ---- Gesundheit; der schmale Balken liegt im Suchfenster der Abnahme (y 496-520, x 22-222)
        self._grosstext(leiste, f"{math.ceil(self.hp)}%", 188)  # aufrunden: 0 heisst tot
        farbe = (80, 205, 95) if self.hp > 60 else ((245, 200, 80) if self.hp > 30 else (255, 90, 80))
        pygame.draw.rect(leiste, (20, 17, 14), (120, 503, 136, 7))
        if self.hp > 0:
            pygame.draw.rect(leiste, farbe, (121, 504, max(4, int(134 * min(1.0, self.hp / HP_MAX))), 5))
        self.text(leiste, "GESUNDHEIT", 188, 520, 13, label, mitte=True)
        # ---- Waffennummern wie in Doom: gelb = vorhanden, weiss = in der Hand; die Faust (Taste 6) hat man immer
        in_hand = WAFFEN[self.waffe_idx]["id"]
        for i, wp in enumerate(WAFFEN[:8]):
            ids = {2: ("schrot", "flinte"), 5: ("saege", "faust")}.get(i, (wp["id"],))
            hat = i == 5 or any(w_id in self.waffen for w_id in ids)
            self.text(leiste, i + 1, 292 + i % 4 * 34, 470 + i // 4 * 24, 21,
                      (255, 250, 235) if in_hand in ids else ziffer if hat else (92, 84, 76), mitte=True, mono=True)
        self.text(leiste, "WAFFEN", 344, 520, 13, label, mitte=True)
        # ---- R8: Gefahren-Warnung — pulsierender Rahmen + Label, wenn der Spieler auf
        # Säure/Lava steht (die Zellen selbst kommen aus engine._zeichne_gefahr)
        g_art = self.gefahren.get((int(self.pos[0]), int(self.pos[1])))
        if g_art:
            g_breite, g_hoehe = screen.get_size()
            g_puls = 0.55 + 0.45 * math.sin(self.zeit * 7.0)
            g_basis = GEFAHR_FARBE[g_art]
            g_zum = (int(g_basis[0] * g_puls), int(g_basis[1] * g_puls), int(g_basis[2] * g_puls))
            pygame.draw.rect(screen, g_zum, (1, 1, g_breite - 2, g_hoehe - 2), 3)
            self._grosstext(screen, "SÄURE!" if g_art == "saeure" else "GLÜHENDE FLÄCHE!", g_breite // 2, g_basis, y=150, mal=2,
                            alpha=int(120 + 135 * g_puls))
        # ---- Laufende Power-ups mit Restzeit; kurz vor Ende blinken sie (Doom)
        ky = 40  # die oberste Zeile gehoert der Meldung
        for art, ende in self.kraft.items():
            rest = ende - self.zeit
            if rest > 4.0 or (rest > 0.0 and int(rest * 5) % 2):
                zusatz = f" {math.ceil(rest)}" if rest < 100.0 else ""
                self._grosstext(screen, KRAFT_NAMEN[art] + zusatz, w - 12, (250, 205, 90), y=ky, anker=1, mal=2)
                ky += 30
        # ---- Panzerung (R1): die Klasse faerbt das Zeichen
        r_farbe = {0: (70, 62, 54), 1: (80, 205, 95), 2: (90, 160, 255)}[self.ruestung_klasse]
        self._grosstext(leiste, f"{int(self.ruestung)}%", 604)
        pygame.draw.rect(leiste, r_farbe, (552, 503, 104, 7))
        self.text(leiste, "PANZER", 604, 520, 13, label, mitte=True)
        # ---- Schluessel uebereinander
        for i, (farbe, hat) in enumerate((((250, 205, 60), self.schluessel > 0), ((225, 50, 40), "rot" in self.farbschluessel),
                                          ((70, 120, 250), "blau" in self.farbschluessel))):
            fach = pygame.Rect(684, 463 + i * 23, 34, 18)
            pygame.draw.rect(leiste, (20, 17, 14), fach)
            if hat:
                pygame.draw.rect(leiste, farbe, fach.inflate(-6, -4), border_radius=2)
                pygame.draw.rect(leiste, (30, 26, 24), (fach.x + 6, fach.y + 10, 22, 3))
        if self.schluessel > 1:
            self.text(leiste, self.schluessel, 701, 472, 14, (30, 26, 24), mitte=True, mono=True)
        # ---- Alle vier Vorraete auf einen Blick (Doom), mit Railgun fuenf; der Vorrat der gehaltenen Waffe leuchtet
        aktiv_typ = MUNI_TYP[WAFFEN[self.waffe_idx]["id"]]
        namen = {"zelle": "ZEL", "schrote": "SCH", "raketen": "RAK", "plasma": "PLA"}
        if "railgun" in self.waffen:
            namen["rail"] = "RAI"
        for i, (typ, name) in enumerate(namen.items()):
            zahl = getattr(self, VORRAT[typ])
            self.text(leiste, f"{name} {zahl}", 740, 459 + i * (72 // len(namen)), 15 if len(namen) < 5 else 13,
                      ziffer if typ == aktiv_typ else label if zahl else (104, 92, 78), mono=True)
        # ---- Etage (Anzahl durchlauf-relativ: normal 6, NG+ 8) und Punkte
        n_e = self.etagen_gesamt
        geheim = self.etage in karte.GEHEIM_VON
        nr = karte.oberhalb(self.etage)
        if karte.episode(nr):
            nr, n_e = nr - karte.episode(nr)[0], n_e - karte.episode(nr)[0]
        self.text(leiste, "ETAGE", 836, 463, 13, label)
        self.text(leiste, "???" if geheim else f"{nr + 1}/{n_e}", 890, 458, 21, ziffer, mono=True)
        self.text(leiste, "PUNKTE", 836, 488, 13, label)
        self.text(leiste, f"{self.punkte}", 836, 503, 24 if len(str(self.punkte)) < 8 else 18, ziffer, mono=True)
        # R2: Gesicht in der Mitte der Statusleiste
        self._zeichne_gesicht(leiste)
        # Fadenkreuz (rot, mit dunklem Outline-Ring für Kontrast auf Weiß und Dunkel)
        if not self.automap_an:  # auf der Karte saehe es wie eine Markierung aus
            rot = (255, 64, 64)
            pygame.draw.circle(screen, (38, 44, 52), (cx, cy), 10, 1)
            pygame.draw.circle(screen, rot, (cx, cy), 3)
            pygame.draw.line(screen, rot, (cx - 16, cy), (cx - 7, cy), 2)
            pygame.draw.line(screen, rot, (cx + 7, cy), (cx + 16, cy), 2)
            pygame.draw.line(screen, rot, (cx, cy - 16), (cx, cy - 7), 2)
            pygame.draw.line(screen, rot, (cx, cy + 7), (cx, cy + 16), 2)
        # Treffer-Marker am Fadenkreuz (0,12 s)
        if self.zeit - self.treffer_zeit < 0.12:
            e = (self.zeit - self.treffer_zeit) / 0.12
            for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                pygame.draw.line(screen, (255, 120, 80), (cx + dx * 7, cy + dy * 7),
                                 (cx + dx * (11 + 6 * e), cy + dy * (11 + 6 * e)), 3)
        # Aufloesungs-Hinweis nach F1/F2-Umschaltung (2,5 s, Step 16b)
        if self.zeit - self._aufloesung_zeit < 2.5:
            self._grosstext(screen, self._aufloesung_text, 12, (226, 44, 32), y=12, anker=0, mal=2)  # oben links wie in Doom
        # R6: Secret-Meldung (2,5 s) unter der Aufloesungszeile
        if self.zeit - self._secret_zeit < 2.5:
            self._grosstext(screen, "GEHEIMNIS GEFUNDEN!", w // 2, (255, 204, 84), y=214, mal=2)
        # Doom faerbt das ganze Bild: Gold beim Aufsammeln, Gruen im Schutzanzug, Grauweiss unverwundbar,
        # Rot nach dem Berserker, das in 20 s verblasst
        wut = max(0.0, 1.0 - (self.zeit - self.kraft.get("berserk", -1e9) + KRAFT_DAUER["berserk"]) / 20.0) \
            if "berserk" in self.kraft else 0.0
        seit = self.zeit - self.aufnahme_zeit
        for an, ton in ((self._kraft_zeigt("unverwundbar"), (70, 70, 70)), (self._kraft_zeigt("anzug"), (0, 16, 0)),
                        (wut > 0.0, (int(56 * wut), 0, 0)),
                        (0.0 <= seit < 0.2, tuple(int(c * (1.0 - seit / 0.2)) for c in (40, 32, 10)))):
            if an:
                screen.fill(ton, (0, 0, w, h - 88), special_flags=pygame.BLEND_RGB_ADD)  # Statusleiste bleibt lesbar
        # Rote Vignette bei eigenem Schaden
        schmerz = self._schmerz_rest()
        if schmerz > 0.0:
            vig = _vignette_bieten()
            vig.set_alpha(int(min(215, 70 + 3 * schmerz)))
            _fuellen(screen, vig)

    def _gesicht_blick(self):
        """-1 links, 0 geradeaus, 1 rechts: nach einem Treffer zum Taeter, sonst sieht es sich um (Doom)."""
        if self.zeit - self.schaden_zeit < 1.0 and self._taeter is not None:
            quer = math.sin(math.atan2(self._taeter[1] - self.pos[1], self._taeter[0] - self.pos[0]) - self.winkel)
            return 0 if abs(quer) < 0.5 else 1 if quer > 0 else -1
        return (0, 1, 0, -1, 0, 0, -1, 1)[int(self.zeit * 1.4) * 5 % 8]

    def _miene(self):
        """Doom: Schreck bei ueber 20 Schaden auf einmal, Grinsen ueber eine neue Waffe, Wut nach 2 s Dauerfeuer."""
        if self.hp <= 0:
            return "tot"
        if self.zeit - self._schreck < 1.0:
            return "schreck"
        if self.zeit - self.schaden_zeit < 0.35:
            return "schmerz"
        if self.zeit - self._waffe_neu < 2.0:
            return "grinst"
        feuert = self.zeit - self.letzter_schuss < WAFFEN[self.waffe_idx]["cd"] + 0.15
        return "wut" if feuert and self.zeit - self._salve_ab >= 2.0 else "ruhig"

    def _zeichne_gesicht(self, screen):
        """Doom: das Gesicht des Helden, je weniger Leben, desto blutiger."""
        verletzt = self.zeit - self.schaden_zeit < 0.35
        # Zittern bei Schaden (deterministisch aus der Zeit, kein RNG)
        zx, zy = (math.sin(self.zeit * 91.0) * 2.0, math.cos(self.zeit * 77.0) * 1.5) if verletzt else (0.0, 0.0)
        stufe = max(0, min(4, int(5 - 5 * self.hp / HP_MAX)))
        gold = bool(self._gott or self._kraft_an("unverwundbar"))
        screen.blit(held_gesicht(stufe, self._miene(), self._gesicht_blick(), gold), (448 + int(zx), 459 + int(zy)))

    def _zeichne_automap(self, screen):
        """R3: Automap wie in Doom (Tab): Linien auf Schwarz, nur bereiste Zellen. Waende rot, Stufen braun, Tueren gelb
        oder in Schluesselfarbe; Items als Punkte, Spieler als Pfeil. Die Statusleiste bleibt sichtbar."""
        screen.fill((0, 0, 0))
        screen = _seite(screen)
        w = 960
        zellen = {(cx, cy) for (et, cx, cy) in self._besucht if et == self.etage}
        if not zellen:
            return
        cs = self.automap_zelle  # bei 16: 30x22 -> 480x352, 56x22 -> 896x352, zentriert ueber der Statusleiste
        mx, my, mal = w // 2 - karte.KARTEN[self.etage]["breite"] * cs // 2, 44, cs / 16
        if cs > 16:
            mx, my = w // 2 - int(self.pos[0] * cs), 220 - int(self.pos[1] * cs)
        screen.set_clip((0, 36, w, 370))  # Kopf- und Bilanzzeile bleiben frei
        g = self.gitter
        waende = (karte.WAND, karte.RAMMEN, karte.GEHEIM)  # R6: Die Geheimwand sieht aus wie jede andere
        tueren = {karte.TUER: (252, 220, 60), karte.TUER_ROT: (255, 110, 90), karte.TUER_BLAU: (90, 140, 255)}
        marken = {karte.HOCH: (90, 220, 90), karte.RUNTER: (90, 220, 90), karte.GEHEIMAUSGANG: (240, 80, 200),
                  karte.SCHALTER: (230, 150, 60), karte.SCHALTER_AN: (90, 200, 110), karte.SCHUSSSCHALTER: (230, 150, 60)}
        for cx, cy in zellen:
            if not (0 <= cx < karte.KARTE_BREITE and 0 <= cy < karte.KARTE_HOEHE):
                continue
            x, y, zelle = mx + cx * cs, my + cy * cs, g[cy][cx]
            art = self.gefahren.get((cx, cy))
            if zelle in marken:
                pygame.draw.rect(screen, marken[zelle], (x + 3, y + 3, cs - 5, cs - 5))
            elif art:
                pygame.draw.rect(screen, (16, 52, 20) if art == "saeure" else (72, 28, 10), (x, y, cs, cs))
        for cx, cy in zellen:
            if not (0 <= cx < karte.KARTE_BREITE and 0 <= cy < karte.KARTE_HOEHE) or g[cy][cx] in waende:
                continue
            x, y = mx + cx * cs, my + cy * cs
            for nx, ny, a, b in ((cx - 1, cy, (x, y), (x, y + cs)), (cx + 1, cy, (x + cs, y), (x + cs, y + cs)),
                                 (cx, cy - 1, (x, y), (x + cs, y)), (cx, cy + 1, (x, y + cs), (x + cs, y + cs))):
                nachbar = g[ny][nx] if 0 <= nx < karte.KARTE_BREITE and 0 <= ny < karte.KARTE_HOEHE else karte.WAND
                if nachbar in waende:
                    pygame.draw.line(screen, (208, 36, 28), a, b, 2)
                elif g[cy][cx] in tueren or nachbar in tueren:
                    pygame.draw.line(screen, tueren.get(g[cy][cx]) or tueren[nachbar], a, b, 2)
                elif karte.hoehe(g, cx, cy) != karte.hoehe(g, nx, ny):
                    pygame.draw.line(screen, (150, 98, 56), a, b)
        for feld, *_ziel in self._feld_teile("teleporter"):
            if feld in zellen:
                pygame.draw.rect(screen, (190, 90, 230), (mx + feld[0] * cs + 2, my + feld[1] * cs + 2, cs - 5, cs - 5))
        # Items als farbige Punkte (aktuelle Etage)
        item_farben = {"heil": (80, 205, 95), "heil_klein": (80, 205, 95), "muni": (240, 150, 40), "schluessel": (250, 205, 60),
                       "schluessel_rot": (225, 50, 40), "schluessel_blau": (70, 120, 250),
                       "waffe_mg": (80, 200, 255), "waffe_schrot": (240, 180, 80),
                       "waffe_rakete": (250, 110, 90), "ruestung_gruen": (70, 190, 110),
                       "ruestung_blau": (90, 160, 255)}
        for (x, y, art) in self.items:
            if (int(x), int(y)) not in zellen:
                continue  # Unentdecktes bleibt verborgen, sonst verraten Punkte in der Wand jedes Versteck
            c = item_farben.get(art, (200, 200, 200))
            pygame.draw.circle(screen, c, (mx + int(x * cs), my + int(y * cs)), int(3 * mal))
        # Spieler: Blick-Pfeil
        px, py = mx + int(self.pos[0] * cs), my + int(self.pos[1] * cs)
        dx, dy = math.cos(self.winkel) * mal, math.sin(self.winkel) * mal
        spitz = (px + dx * 9, py + dy * 9)
        links = (px - dx * 5 - dy * 5, py - dy * 5 + dx * 5)
        rechts = (px - dx * 5 + dy * 5, py - dy * 5 - dx * 5)
        pygame.draw.polygon(screen, (255, 244, 200), [spitz, links, rechts])
        pygame.draw.polygon(screen, (255, 90, 60), [spitz, links, rechts], 2)
        screen.set_clip(None)
        self.text(screen, f"AUTOMAP — {karte.NAMEN[self.etage]}  (TAB: zu, +/−: Zoom)",
                  w // 2, 20, 18, (250, 205, 90), mitte=True, mono=True)
        tt, zeit = self._etage_total, int(self.zeit - self._etage_start[0])
        self.text(screen, f"GEGNER {self._etage_kills}/{tt['gegner']}   GEGENSTÄNDE {self._etage_items}/{tt['items']}   "
                  f"GEHEIM {tt['geheim'] - len(self._geheim)}/{tt['geheim']}   ZEIT {zeit // 60}:{zeit % 60:02d}",
                  w // 2, 420, 18, (196, 202, 210), mitte=True, mono=True)

    def _abrechnung_kulisse(self):
        """Abgedunkeltes Schaedelfeld hinter Abrechnung und Intro (gecacht)."""
        if "_abrechnung_bild" not in self.__dict__:
            self._abrechnung_bild = self._kulisse()
            self._abrechnung_bild.fill((110, 96, 96), special_flags=pygame.BLEND_RGB_MULT)
        return self._abrechnung_bild

    def _zeichne_intermission(self, screen):
        """R4: Doom-Abrechnung nach dem Etagenwechsel, bildfuellend: Zeile fuer Zeile, die Prozente
        zaehlen hoch; Leertaste/Klick fuehrt weiter (im Autopiloten automatisch nach 1,5 s)."""
        st = self._intermission
        w = 960
        t = max(0.0, self.zeit - st["zeit"])
        _fuellen(screen, self._abrechnung_kulisse())
        screen = _seite(screen)
        gold = (250, 190, 60)
        self._grosstext(screen, karte.NAMEN[st["etage"] - 1], w // 2, gold, y=30)
        self._grosstext(screen, "GESCHAFFT", w // 2, y=82)
        tt = st.get("total", {})
        zeilen = [("GEGNER", st["kills"], tt.get("gegner")), ("BEUTE", st["items"], tt.get("items"))]
        if st.get("geheim") and st["geheim"][1]:  # R35: nur wenn die Etage Geheimnisse hat
            zeilen.append(("GEHEIMES", *st["geheim"]))
        for i, (name, n, von) in enumerate(zeilen):
            seit = t - 0.25 - 0.35 * i
            if seit < 0.0:  # Doom: eine Zeile nach der anderen
                break
            y = 158 + i * 50
            self._grosstext(screen, name, 170, y=y, anker=0)
            ziel = min(100, 100 * n // von) if von else n
            self._grosstext(screen, f"{int(ziel * min(1.0, seit / 0.35))}" + "%" * bool(von), w - 170, gold if von and ziel == 100 else (206, 200, 190),
                            y=y, anker=1)
        if "level_zeit" in st and t > 1.4:
            for name, wert, links in (("ZEIT", st["level_zeit"], 60), ("RICHTZEIT", st["richtzeit"], 440)):
                self._grosstext(screen, name, links, y=318, anker=0)
                self._grosstext(screen, f"{int(wert) // 60}:{int(wert) % 60:02d}", links + (300 if links == 60 else 460), (206, 200, 190), y=318, anker=1)
        bonus = f"   100%-BONUS +{st['bonus100']}" if st.get("bonus100") else ""  # R18
        self.text(screen, f"PUNKTE {st['punkte']}{bonus}   GESAMT {st['gesamt']}", w // 2, 384, 22, (250, 205, 90), mitte=True, mono=True)
        for i, zeile in enumerate(story.ZWISCHENTEXTE.get(st["etage"], ())):  # tippt sich ein
            self.text(screen, zeile[:max(0, int((t - 1.2) * 40) - 40 * i)], 200, 408 + i * 25, 20, (222, 150, 116))
        # Blinkender Hinweis (nach 0,6 s)
        if t > 0.6 and math.sin(self.zeit * 5.0) > -0.2:
            screen.fill((60, 50, 50), (150, 496, w - 300, 28), special_flags=pygame.BLEND_RGB_MULT)
            self.text(screen, f"LEERTASTE / KLICK: WEITER ZU {karte.NAMEN[self.etage]}", w // 2, 510, 20,
                      (240, 226, 200), mitte=True, mono=True)

    def _zeichne_highscore(self, screen, x, y, breite=300):
        """R19: Bestenlisten-Panel (Menue + Endscreen) — Top-5 aus highscore.json."""
        eintraege = highscore.laden()
        panel = pygame.Surface((breite, 196), pygame.SRCALPHA)
        pygame.draw.rect(panel, (16, 11, 9, 205), panel.get_rect(), border_radius=6)
        pygame.draw.rect(panel, (112, 90, 62, 255), panel.get_rect(), 2, border_radius=6)
        screen.blit(panel, (x, y))
        self.text(screen, "BESTENLISTE", x + 14, y + 10, 22, (250, 200, 70), mono=True)
        if not eintraege:
            self.text(screen, "Noch keine Scores -", x + 14, y + 52, 17, (152, 136, 116))
            self.text(screen, "stürme den Turm!", x + 14, y + 76, 17, (152, 136, 116))
            return
        zeile = y + 46
        for i, e in enumerate(eintraege, 1):
            secs = int(e.get("zeit") or 0)
            ng = " NG+" if e.get("ng_plus") else ""
            etage = e.get("etage", "?")
            ep = karte.episode(etage - 1) if isinstance(etage, int) else None
            ort = f"{ep[3]}{etage - ep[0]}" if ep else f"E{etage}"
            etikett = (f"{i}. {e['punkte']:>6}  {ort:<3}"
                       f"  {secs // 60:02d}:{secs % 60:02d}{ng}")
            self.text(screen, etikett, x + 14, zeile, 18, (236, 240, 245), mono=True)
            zeile += 28

    def _titelbild(self):
        """Titelbild (gecacht): Gluthimmel, Monster ueber einem Schaedelfeld, Schriftzug, aus dem Blut laeuft."""
        if "_titel" in self.__dict__:
            return self._titel
        s = self._kulisse((("raketer", 1.7, 560, 90), ("leicht", 1.8, 900, 110), ("schweber", 1.5, 690, 130),
                           ("baron", 2.0, 668, 185), ("boss", 2.25, 812, 255)))  # hinten dunkel, vorn hell
        schatten = pygame.Surface((960, 540))  # links dunkler, dort steht der Text
        for x in range(960):
            d = min(255, 90 + x // 4)
            schatten.fill((d, d, d), (x, 0, 1, 540))
        s.blit(schatten, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        schrift = pygame.Surface((590, 130), pygame.SRCALPHA)  # rechts daneben steht die Bestenliste
        for i, wort in enumerate(self.TITEL.upper().split()):
            grob = self._font(17, True).render(wort, False, (255, 255, 255))
            zeile = pygame.Surface(grob.get_size(), pygame.SRCALPHA)
            zeile.blit(grob, (0, 0))
            schrift.blit(pygame.transform.scale_by(zeile.subsurface(zeile.get_bounding_rect()), (6, 5)), (0, i * 68))
        schrift = schrift.subsurface(schrift.get_bounding_rect())
        w, h = schrift.get_size()
        zug = pygame.Surface((w, h + 44), pygame.SRCALPHA)
        zug.blit(schrift, (0, 0))
        maske, wuerfel = pygame.mask.from_surface(schrift), random.Random(4)
        for _ in range(26):  # Blut laeuft aus den Unterkanten
            x = wuerfel.randrange(4, w - 4)
            y = next((y for y in range(h - 1, 0, -1) if maske.get_at((x, y))), 0)
            if y > h * 0.6:
                ende = y + wuerfel.randrange(6, 38)
                pygame.draw.line(zug, (255, 255, 255), (x, y - 2), (x, ende), 3)
                pygame.draw.circle(zug, (255, 255, 255), (x, ende), 3)
        dunkel = zug.copy()
        dunkel.fill((20, 4, 4), special_flags=pygame.BLEND_RGB_MULT)
        for y in range(zug.get_height()):
            t = y / zug.get_height()
            zug.fill((int(255 - 95 * t), int(max(0, 120 - 200 * t)), int(max(0, 60 - 110 * t))), (0, y, w, 1), special_flags=pygame.BLEND_RGB_MULT)
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (5, 6)):
            s.blit(dunkel, (34 + dx, 42 + dy))
        s.blit(zug, (34, 42))
        self._titel = s
        return s

    def _kulisse(self, monster=()):
        """Gluthimmel ueber einem Schaedelfeld; monster = (Typ, Vergroesserung, x, Helligkeit)."""
        from src.gegner import gegner_sprite  # Vermeidet Zyklen
        bild = pygame.transform.scale(texturen.himmel(karte.EPISODE3).subsurface((0, 0, 480, texturen.HIMMEL_H)), (960, 400))
        s = pygame.Surface((960, 540))
        s.blit(bild, (0, 40))
        s.fill((12, 6, 8), (0, 0, 960, 40))
        pygame.draw.rect(s, (26, 12, 12), (0, 420, 960, 120))
        for typ, faktor, x, ton in monster:
            g = gegner_sprite(typ, 0, False, "vorn")
            g = pygame.transform.scale(g, (int(g.get_width() * faktor), int(g.get_height() * faktor)))
            g.fill((ton, ton * 9 // 10, ton * 9 // 10), special_flags=pygame.BLEND_RGB_MULT)
            s.blit(g, g.get_rect(midbottom=(x, 380 if typ == "schweber" else 470 + ton // 5)))
        haufen = texturen.prop_sprite("schaedel")
        for i in range(12):
            s.blit(pygame.transform.scale(haufen, (144, 96)), (i * 86 - 30, 462 + i * 5 % 3 * 10))
        return s

    def _zeichne_menue(self, screen):
        w = 960
        _fuellen(screen, self._titelbild())
        if self.erfolge_an:
            screen.fill((60, 50, 50), special_flags=pygame.BLEND_RGB_MULT)
            screen = _seite(screen)
            self.text(screen, f"ERFOLGE {len(self.erfolge)}/{len(highscore.ERFOLGE)}", w // 2, 52, 40, (250, 205, 90), mitte=True)
            for i, (kennung, (titel, bedingung)) in enumerate(highscore.ERFOLGE.items()):
                da = kennung in self.erfolge
                self.text(screen, "[X]" if da else "[ ]", 90, 92 + i * 29, 20, (250, 205, 90) if da else (110, 98, 84), mono=True)
                self.text(screen, titel, 140, 92 + i * 29, 20, (250, 205, 90) if da else (152, 136, 116))
                self.text(screen, bedingung, 440, 92 + i * 29, 20, (196, 180, 158) if da else (120, 108, 94))
            self.text(screen, "E: ZURÜCK", w // 2, 510, 22, (255, 196, 90), mitte=True)
            return
        if self.optionen_an:
            self._zeichne_optionen(screen)
            return
        screen = _seite(screen)
        if self._menue == "hilfe":
            p = pygame.Surface((600, 258), pygame.SRCALPHA)
            p.fill((20, 14, 12, 205))
            screen.blit(p, (36, 238))
            for i, (taste, erklaerung) in enumerate((
                    ("WASD / UMSCHALT", "Bewegen / Langsam"), ("MAUS / Q / E", "Umsehen"), ("LEERTASTE / KLICK", "Schießen"),
                    ("1–8 / MAUSRAD", "Waffe wählen, 6: Säge/Faust"), ("TAB / P", "Karte / Pause"), ("F6 / F9", "Speichern / Laden"),
                    ("F7", "Speicher" + self.platz_text().lower()), ("F11", "Vollbild"),
                    ("CONTROLLER", "Sticks, RT schießt, LB/RB Waffe"))):
                self.text(screen, taste, 58, 250 + i * 27, 19, (250, 200, 70), mono=True)
                self.text(screen, erklaerung, 300, 250 + i * 27, 19, (206, 190, 168))
        else:
            titel = {"episode": "WELCHE EPISODE?", "stufe": "WIE HART?", "laden": "SPIEL LADEN",
                     "ende": story.ABSCHIED[int(self.zeit) % len(story.ABSCHIED)]}.get(self._menue, "Stürme den Turm und zerlege alles, was sich regt")
            self.text(screen, titel, 40, 216, 22, (226, 200, 172))
            self._zeichne_menue_liste(screen, 100, 250)
        zeile = pygame.Surface((600, 30), pygame.SRCALPHA)
        zeile.fill((12, 6, 6, 215))
        screen.blit(zeile, (36, 500))
        self.text(screen, "PFEILE: WÄHLEN   LEERTASTE: NEHMEN   ESC: ZURÜCK", 336, 515, 19, (255, 196, 90), mitte=True, mono=True)
        # R19: Highscore-Panel oben rechts (frei ueber dem Boss-Sprite).
        self._zeichne_highscore(screen, w - 320, 16)

    def _zeichne_menue_liste(self, screen, x, y):
        for i, (name, _) in enumerate(self._menue_liste()):
            an = i == self._menue_idx
            self._grosstext(screen, name, x, (250, 190, 60) if an else (196, 26, 18), y=y + i * 40 + 6 * (len(name) > 16), anker=0,
                            mal=3 if len(name) <= 16 else 2)
            if an:
                screen.blit(self._menue_schaedel(pygame.time.get_ticks() // 260 % 2), (x - 54, y - 4 + i * 40))

    @functools.cache
    def _menue_schaedel(self, glut):
        """Zeiger des Menues: ein Schaedel, dessen Augen im Wechsel aufgluehen."""
        s = pygame.Surface((26, 26), pygame.SRCALPHA)
        _totenkopf_klein(s, 12, 11)
        if glut:
            for x in (7, 17):
                pygame.draw.circle(s, (255, 60, 30), (x, 12), 2)
        return pygame.transform.scale(s, (44, 44))

    # ---- R33: Intro-Karten (Menue -> Intro -> Spiel) + Etagen-Schild
    # Menueauswahl mit Links/Rechts: Name, Taste, die dasselbe direkt startet
    EPISODEN_WAHL = (("1: DER TURM", None), ("2: AUSSENRING", pygame.K_c), ("3: GLUTKERN", pygame.K_g),
                     ("BONUS: ETAGE 7–8", pygame.K_b))
    episode_wahl = 0

    def starte_intro(self) -> None:
        """R33: Startet das Intro (drei Fix-Text-Karten) statt direkt ins Spiel."""
        if self.EPISODEN_WAHL[self.episode_wahl][1]:
            self.menu_eingabe(self.EPISODEN_WAHL[self.episode_wahl][1])
            return
        self.zustand = "intro"
        self._intro_karte = 0

    def intro_weiter(self) -> None:
        """R33: Naechste Intro-Karte; nach der letzten geht es direkt ins Spiel."""
        if self.zustand != "intro":
            return
        self._intro_karte += 1
        if self._intro_karte >= len(story.INTRO_KARTEN):
            self.starte()

    def _zeichne_intro(self, screen):
        _fuellen(screen, self._abrechnung_kulisse())
        screen = _seite(screen)
        w, h = screen.get_size()
        idx = min(self._intro_karte, len(story.INTRO_KARTEN) - 1)
        k = story.INTRO_KARTEN[idx]
        self._grosstext(screen, k["titel"], w // 2, y=120, mal=5)
        for i, zeile in enumerate(k["zeilen"]):
            self._grosstext(screen, zeile, w // 2, (214, 196, 172), y=238 + i * 48, mal=2)
        self.text(screen, f"KARTE {idx + 1}/{len(story.INTRO_KARTEN)}",
                  w // 2, h - 125, 20, FARBEN["leise"], mitte=True)
        hinweis = "LEERTASTE: WEITER" if idx < len(story.INTRO_KARTEN) - 1 else "LEERTASTE: LOS GEHT'S"
        self.text(screen, hinweis, w // 2, h - 56, 24, (255, 196, 90), mitte=True)

    def _zeichne_etage_schild(self, screen):
        """R33: Etagen-Schild beim Betreten einer Etage (2,6 s, zum Ende ausblenden)."""
        if self._etage_schild <= 0.0 or self.zustand in ("gewonnen", "verloren"):  # schiene sonst hinter dem Endbild durch
            return
        w = screen.get_width()
        name = karte.NAMEN[self.etage] if self.etage < len(karte.NAMEN) else f"SEKTOR {self.etage + 1}"
        alpha = 255 if self._etage_schild > 0.5 else max(0, int(255 * self._etage_schild / 0.5))
        self._grosstext(screen, karte.etagen_titel(self.etage), w // 2, (206, 200, 190), y=78, mal=2, alpha=alpha)
        self._grosstext(screen, name, w // 2, y=112, mal=3, alpha=alpha)

    def _zeichne_ende(self, screen):
        w, h = screen.get_size()
        dunkel = pygame.Surface((w, h), pygame.SRCALPHA)
        gegonnen = self.zustand == "gewonnen"
        dunkel.fill((0, 0, 0, 150) if gegonnen else (58, 0, 0, 165))  # Tod: Blut in den Augen
        screen.blit(dunkel, (0, 0))
        screen = _seite(screen)
        w, h = screen.get_size()
        grund = (250, 190, 60) if gegonnen else (214, 30, 22)
        self._grosstext(screen, "GEWONNEN" if gegonnen else "VERLOREN", w // 2 - 282, grund, y=h // 2 - 84, anker=0, mal=5)
        # R36: Rang-Medaille (S/A/B/C) — gold bei S/A; die Zeilen darunter
        # rutschen um 24 px nach unten (Platz fuer die Rang-Zeile).
        rang = highscore.rang_berechne(self.punkte, self.zeit,
                                       self.schwierigkeit, self.ng_echt)
        self.text(screen, f"RANG {rang}", w // 2 - 282, h // 2 - 2, 36,
                  (250, 205, 90) if rang in ("S", "A") else (196, 202, 210), mono=True)
        self.text(screen, f"PUNKTE {self.punkte}", w // 2 - 282, h // 2 + 40, 28, (245, 248, 252), mono=True)
        self.text(screen, "LEERTASTE: NEUES SPIEL   B: BESETZUNG" if gegonnen else "LEERTASTE: NEUES SPIEL" if not self.etage
                  else "LEERTASTE: ETAGE NEU   N: NEUES SPIEL", w // 2 - 282, h // 2 + 76, 20, (160, 170, 185))
        # R33: Story-Text am unteren Rand (Sieg: normal oder NG+-Variante)
        if gegonnen and self.naechste_episode():
            self.text(screen, "F: WEITER MIT EPISODE " + self.naechste_episode()[0][0], w - 316, 336, 24,
                      (250, 205, 90))
        if gegonnen:
            y = 384  # unter der Leertaste-Zeile, ueber der Statusleiste
            for zeile in (story.ENDTEXT_EPISODE3 if self.etage >= karte.EPISODE3 else story.ENDTEXT_EPISODE2 if karte.episode(self.etage) else story.ENDTEXT_NG_PLUS if self.ng_plus else story.ENDTEXT_NORMAL):
                self.text(screen, zeile, w // 2, y, 22, (176, 166, 150), mitte=True)
                y += 26
        # R19: Highscore-Panel rechts (Endscreen hat dort Freien).
        self._zeichne_highscore(screen, w - 330, 130)


def _vignette_bieten():
    global _vignette
    if _vignette is None:
        klein = pygame.Surface((96, 54), pygame.SRCALPHA)
        for y in range(54):  # Rot blendet von den Rändern zur Mitte aus
            for x in range(96):
                rand = math.hypot((x - 47.5) / 48.0, (y - 26.5) / 27.0)  # 0 Mitte, 1 Seitenrand, 1.4 Ecke
                klein.set_at((x, y), (255, 40, 40, int(255 * min(1.0, max(0.0, rand - 0.45) / 0.8) ** 1.5)))
        _vignette = pygame.transform.smoothscale(klein, (960, 540))
    return _vignette