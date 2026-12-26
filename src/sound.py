"""Prozedural erzeugte Soundeffekte fuer Robofight (keine Asset-Dateien — wie die Sprites).

Alle Sounds werden beim ersten Abspielen als 16-Bit-Mono-WAV-Bytes synthetisiert und über
pygame.mixer geladen. Ist kein Audiosystem verfuegbar (Headless-Tests, SDL_AUDIODRIVER=dummy,
SDL_VIDEODRIVER=dummy) oder die Initialisierung fehlschlaegt, bleibt das Spiel einfach stumm —
abspiele() ist dann ein No-Op. Gegen Dopplung sorgt ein Minutab pro Effekt (Zeit, nicht Frames).
"""
import array
import itertools
import math
import random
import sys
import threading
import time

RATE = 22050  # Fallback-Sample-Rate; real wird die Geraete-Rate nach dem Mixer-Init uebernommen
_KAN = 1      # Kanaele des Geraets (wird nach dem Init uebernommen)
_BITTE = 2    # Bytes pro Sample (16-Bit)
_MAX = 32000  # Peak-Haehe (16-Bit-Bereich), etwas unter Volllast fuer Kopfhorer-Komfort

_aktiv = None          # None = noch nicht versucht; False = stumm; True = Sounds geladen
_sounds = {}
_letzter = {}          # Effekt -> Zeitstempel des letzten Abspielens (Monotonic)
_LAUTE = {             # pro Effekt eine Ziel-Lautstaerke (0..1)
    "schuss": 0.45, "gegner_schuss": 0.35, "treffer": 0.4, "explosion": 0.55,
    "schaden": 0.45, "heil": 0.4, "muni": 0.4, "schluessel": 0.4,
    "tuer": 0.45, "treppe": 0.4, "gewonnen": 0.5, "verloren": 0.5,
    "schuss_mg": 0.38, "schuss_schrot": 0.5, "schuss_rakete": 0.5, "schuss_ion": 0.55, "waffen_up": 0.45,
    "schuss_plasma": 0.42,  # R27: Plasma-Rifle (Energie-Zap)
    "schuss_railgun": 0.55,  # R28: Railgun (tiefer Durchschlag-Zapf)
    "schild_bruch": 0.5,  # R29: Tuermer-Schild bricht (kristallartiger Splitter-Zapf)
    "tod_tuermer": 0.55,  # R29: Tuermer-Tod (metallischer Crash + dumpfes Wummern)
    "tod_hexer": 0.55,  # R30: Hexer-Tod (dumpfes Wummern + dunkler Sweep)
    "tod_daemon": 0.5,  # R30: Daemon-Tod (kurzer Knall + hohes Zapfen)
    "beschoerung": 0.5,  # R30: Daemonen-Beschwuörung (okkulter Kern + Quinte)
    "hexer_teleport": 0.45,  # R30: Hexer-Teleport (Whoosh + Luftzug)
    "saeure": 0.3, "gluehen": 0.35,  # R8: Gefahren-Böden (Säure/Lava)
    "projektil_einschlag": 0.4,  # R9: Gegner-Projektil trifft Wand
    "saege_leer": 0.16, "stampfen": 0.6, "trippeln": 0.3, "schalter": 0.5, "aufzug": 0.4, "aufzug_halt": 0.45, "versperrt": 0.5, "tuer_zu": 0.45, "geheimnis": 0.5,
    "saege": 0.5,  # R17: Kettensaege (Nahkampf-Motor)
    # R23: Todes-Sounds pro Gegnertyp (boss am lautesten, raser mit Alarm-Schrede)
    "tod_leicht": 0.5, "tod_fleisch": 0.55, "tod_schwer": 0.55, "tod_raser": 0.6, "tod_mini": 0.5, "tod_boss": 0.7,
    "nachladen": 0.5,  # Super-Shotgun: Laeufe auf, Huelsen rein, zu
    "ruf_klein": 0.45, "ruf_gross": 0.55, "ruf_boss": 0.8,  # Gegner hat den Spieler entdeckt
    "knurr_klein": 0.22, "knurr_gross": 0.3, "schmerz_klein": 0.35, "schmerz_gross": 0.4,
    "held_schmerz": 0.5, "held_uff": 0.4, "held_tod": 0.7, "zerplatzt": 0.6,
    "gegner_gewehr": 0.4, "gegner_rakete": 0.45, "gegner_feuer": 0.45, "gegner_plasma": 0.36, "gegner_biss": 0.5,
    "kadaver_schubs": 0.5,  # R38: Kadaver-Schubs (dumpfer Wumms)
}
_MIN_PAUSE = {         # Sekunden, in denen derselbe Effekt nicht erneut startet
    "schuss": 0.1, "gegner_schuss": 0.12, "treffer": 0.06, "explosion": 0.08,
    "schaden": 0.18, "heil": 0.2, "muni": 0.2, "schluessel": 0.2,
    "tuer": 0.3, "treppe": 0.3, "gewonnen": 2.0, "verloren": 2.0,
    "schuss_mg": 0.05, "schuss_schrot": 0.25, "schuss_rakete": 0.5, "schuss_ion": 0.7, "waffen_up": 0.3,
    "schuss_plasma": 0.06,  # R27: Kadenz-Sound — darf hintereinander feuern
    "schuss_railgun": 0.45,  # R28: langer Cooldown — darf selten stapeln
    "schild_bruch": 0.15,  # R29: Stapeln erlaubt (mehrere Schilde pro Etage)
    "tod_tuermer": 0.07,  # R29: wie mini — seltener Typ, darf haeufen
    "tod_hexer": 0.07,  # R30: wie mini — seltener Typ, darf haeufen
    "tod_daemon": 0.06,  # R30: Ketten-Beschwuörungen duerfen stapeln
    "beschoerung": 0.5,  # R30: Beschwörung klingt nach — nicht druehlen
    "hexer_teleport": 0.3,  # R30: Teleport ist selten (Cd ~6 s)
    "saeure": 0.5, "gluehen": 0.45,  # R8: gedrosselt — Stehen auf Gefahren soll nicht nerven
    "projektil_einschlag": 0.12,  # R9: Wandtreffer darf haeufen, aber nicht druehlen
    "stampfen": 0.3, "trippeln": 0.12,
    "saege_leer": 0.33,  # etwas kuerzer als der Klang: tuckert ohne Luecke
    "saege": 0.25,  # R17: die Bisse (alle 0.115 s) verschmelzen zu einem Kreischen
    # R23: Ketten-Kills (Saege/Schrot/Kettenblitz) duerfen stapeln, aber nicht ueberschreien
    "tod_leicht": 0.05, "tod_fleisch": 0.07, "tod_schwer": 0.07, "tod_raser": 0.1, "tod_mini": 0.07, "tod_boss": 0.4,
    "nachladen": 0.5,
    "ruf_klein": 0.25, "ruf_gross": 0.3, "ruf_boss": 2.0,
    "knurr_klein": 1.2, "knurr_gross": 1.2, "schmerz_klein": 0.12, "schmerz_gross": 0.15,
    "held_schmerz": 0.45, "held_uff": 0.4, "held_tod": 1.0, "zerplatzt": 0.1,
    "gegner_gewehr": 0.08, "gegner_rakete": 0.2, "gegner_feuer": 0.12, "gegner_plasma": 0.06, "gegner_biss": 0.2,
    "kadaver_schubs": 0.15,  # R38: Schubs darf stapeln (Kadaverfeld), aber nicht druehlen
}


# ---------------------------------------------------------------- Synthese (Liste von Samples in [-1, 1])
def _note(rnd, dauer, freq, vol=1.0, form="sine", gliss=0.0):
    """Eine Note: form sine/square/saw; gliss = Frequenzender-Faktor (1.0 = konstant)."""
    n = int(RATE * dauer)
    out = []
    for i in range(n):
        t = i / RATE
        f = freq * (1.0 + (gliss - 1.0) * t / dauer)
        ph = 2 * math.pi * f * t
        if form == "square":
            v = 1.0 if math.sin(ph) >= 0 else -1.0
        elif form == "saw":
            v = 2.0 * ((f * t) % 1.0) - 1.0
        else:
            v = math.sin(ph)
        # weicher Ein-/Ausblend-Angriff gegen Knacksen
        ang = min(1.0, t / 0.008) * min(1.0, (dauer - t) / 0.02)
        out.append(v * vol * ang)
    return out


def _noise_burst(rnd, dauer, vol=1.0, abfall=25.0):
    n = int(RATE * dauer)
    return [rnd.uniform(-1.0, 1.0) * vol * math.exp(-i / RATE * abfall) for i in range(n)]


def _saege_synthese(rnd, hz=92.0):
    """R17 Kettensaege: grober 2-Takt-Motor — Saege mit AM-Rauheit (Ketten-Takt ~27 Hz),
    Oberton und Ketten-Rauschen; Motorfrequenz laeuft leicht aus. Deterministisch (rnd)."""
    dauer = 0.36
    n = int(RATE * dauer)
    out = []
    for i in range(n):
        t = i / RATE
        f = hz * (1.0 - 0.18 * t / dauer)                  # Motor faellt leicht weg
        ph = 2 * math.pi * f * t
        saw = 2.0 * ((f * t) % 1.0) - 1.0
        am = 0.55 + 0.45 * math.sin(2 * math.pi * 27.0 * t)  # Ketten-Rauheit
        v = 0.5 * saw * am + 0.16 * math.sin(2 * ph) + rnd.uniform(-1.0, 1.0) * 0.09
        ang = min(1.0, t / 0.01) * min(1.0, (dauer - t) / 0.03)  # weiche Huenle
        out.append(v * ang)
    return out


def _misch(*spuren):
    out = []
    for sp in spuren:
        if len(sp) > len(out):
            out += [0.0] * (len(sp) - len(out))
        for i, v in enumerate(sp):
            out[i] += v
    return out


def _geraeteformat(werte, kan, bitte):
    """int16-Werte -> rohe Bytes im Format des Mixers (falsche Kanalzahl = halbe Dauer). Ohne WAV-Kopf:
    Sound(buffer=...) spielt jedes Byte ab, der Kopf war als Knacks vor jedem Klang zu hoeren."""
    if werte and (max(werte) > 32767 or min(werte) < -32768):  # array wirft sonst mitten im Spiel einen Fehler
        werte = [max(-32768, min(32767, v)) for v in werte]
    if bitte == 1:  # 8-Bit-Geraet (selten): unsigned
        a = array.array("B", [(v >> 8) + 128 for v in werte])
    else:
        a = array.array("h", werte)
    if kan == 2:  # Stereo-Geraet: jeden Wert verdoppeln
        a = array.array(a.typecode, itertools.chain.from_iterable(zip(a, a)))
    return a.tobytes()


def _alle_sounds(rnd):
    """Dict aller Effekte — reine Synthese, deterministisch pro rnd-Zustand."""
    s = {}
    # Schuss (Spieler): knackiger Knall + tiefes Wummern (Doom-Pistol-Charakter)
    s["schuss"] = _misch(
        _noise_burst(rnd, 0.14, 0.8, 30.0),
        _note(rnd, 0.14, 150.0, 0.6, "sine", 0.35),
    )
    # Gegner-Schuss: abwaerts ziehender Laser-Zap
    s["gegner_schuss"] = _misch(
        _note(rnd, 0.16, 1400.0, 0.5, "square", 0.25),
        _note(rnd, 0.16, 2800.0, 0.15, "sine", 0.25),
    )
    # Treffer: kurzer Impakt
    s["treffer"] = _misch(
        _noise_burst(rnd, 0.07, 0.7, 45.0),
        _note(rnd, 0.07, 220.0, 0.4, "sine", 0.6),
    )
    # Explosion (Kill): Rumpeln + Lärm
    s["explosion"] = _misch(
        _noise_burst(rnd, 0.5, 0.9, 7.0),
        _note(rnd, 0.5, 70.0, 0.7, "sine", 0.45),
        _note(rnd, 0.2, 180.0, 0.3, "saw", 0.5),
    )
    # Eigen-Schaden: dumpfer Schlag + Kurzzittern
    s["schaden"] = _misch(
        _note(rnd, 0.18, 95.0, 0.7, "sine", 0.5),
        _noise_burst(rnd, 0.1, 0.35, 35.0),
    )
    # Step 20: Waffen-Schuesse (pro Waffe eigener Charakter)
    # Plasma-MG: kurzer metallischer Zap mit Hoch-Frequenz-Schimmer
    s["schuss_mg"] = _misch(
        _noise_burst(rnd, 0.06, 0.5, 45.0),
        _note(rnd, 0.06, 480.0, 0.4, "saw", 0.55),
        _note(rnd, 0.045, 1900.0, 0.16, "square", 0.7),
    )
    # Schrot: dumpfer Nah-Knall mit Breitband-Lärm
    s["schuss_schrot"] = _misch(
        _noise_burst(rnd, 0.26, 0.95, 13.0),
        _note(rnd, 0.2, 95.0, 0.75, "sine", 0.4),
    )
    # Rakete: Start-Whoosh + tiefer Donnerschlag
    s["schuss_rakete"] = _misch(
        _noise_burst(rnd, 0.32, 0.5, 9.0),
        _note(rnd, 0.32, 200.0, 0.5, "saw", 2.4),
        _note(rnd, 0.1, 65.0, 0.7, "sine", 0.5),
    )
    # R7 IONEN-KANONE (BFG-Anmutung): tiefes Aufladen, gewaltiger Entlade-Knall, Elektro-Zwitschern
    s["schuss_ion"] = _misch(
        _note(rnd, 0.6, 60.0, 0.65, "sine", 0.5),       # Auflade-Schritt 60 -> 30 Hz
        _noise_burst(rnd, 0.5, 0.55, 5.0),              # dumpfes Entlade-Rumpfen
        _note(rnd, 0.35, 1400.0, 0.18, "square", 0.3),  # elektrisches Zwitschern
        _note(rnd, 0.16, 3200.0, 0.1, "saw", 0.45),
    )
    # R8 Gefahren-Böden: Säure = tiefes Blubbern + Spritzen; Lava = zischendes Glimmen
    s["saeure"] = _misch(
        _note(rnd, 0.28, 140.0, 0.5, "sine", 1.6),    # aufsteigendes Blubbern
        _noise_burst(rnd, 0.3, 0.4, 12.0),            # Spritzern
        _note(rnd, 0.12, 520.0, 0.14, "square", 0.6),
    )
    s["gluehen"] = _misch(
        _noise_burst(rnd, 0.4, 0.55, 18.0),           # Zischen
        _note(rnd, 0.3, 90.0, 0.4, "saw", 0.5),       # tiefes Glimmen
    )
    # R9 Gegner-Projektile: Wandtreffer = kurzer Dumpf + Rauschen
    s["projektil_einschlag"] = _misch(
        _note(rnd, 0.16, 200.0, 0.5, "sine", 0.5),
        _noise_burst(rnd, 0.14, 0.42, 15.0),
        _note(rnd, 0.09, 950.0, 0.18, "square", 0.4),
    )
    # Waffen-Pickup: aufsteigender Dreiklang (Plunder-Fanfare)
    pickup = []
    for i, f in enumerate((440.0, 660.0, 880.0)):
        pickup += _note(rnd, 0.1, f, 0.4, "square")
    s["waffen_up"] = pickup
    # Heil-Pack: zwei steigende weiche Toene
    s["heil"] = _misch(_note(rnd, 0.11, 660.0, 0.5), _note(rnd, 0.16, 990.0, 0.5))
    # Muni-Pack: metallisches Klacken
    s["muni"] = _misch(_note(rnd, 0.09, 240.0, 0.5, "square"), _note(rnd, 0.06, 480.0, 0.25, "square"))
    # Schluessel: heller Glockenton
    s["schluessel"] = _misch(_note(rnd, 0.14, 1320.0, 0.4), _note(rnd, 0.2, 1760.0, 0.25))
    # Ruestungspack (R1): metallisches Platten-Klirren + tiefes Einrasten
    s["ruestung"] = _misch(
        _note(rnd, 0.09, 520.0, 0.5, "square"),
        _note(rnd, 0.12, 260.0, 0.45, "square"),
        _noise_burst(rnd, 0.05, 0.25, 55.0),
    )
    # Tuer: Servo-Surren + Klinken
    s["tuer"] = _misch(
        _note(rnd, 0.32, 90.0, 0.4, "saw", 1.8),
        _noise_burst(rnd, 0.08, 0.3, 40.0),
    )
    # Treppe/Portal: Whoosh
    s["treppe"] = _misch(_noise_burst(rnd, 0.28, 0.55, 9.0), _note(rnd, 0.28, 120.0, 0.3, "sine", 2.2))
    # Sieg: kleine Fanfare (C-E-G-C)
    sieg = []
    for i, f in enumerate((523.0, 659.0, 784.0, 1047.0)):
        sieg += _note(rnd, 0.22 if i < 3 else 0.45, f, 0.45, "square")
    s["gewonnen"] = sieg
    # Verloren: sinkende vier Toene
    verlor = []
    for f in (392.0, 330.0, 262.0, 196.0):
        verlor += _note(rnd, 0.28, f, 0.45, "saw")
    s["verloren"] = verlor
    # R17: Kettensaege-Motor (Nahkampf-Waffe)
    s["saege"] = _saege_synthese(rnd)
    eigen = random.Random(23)
    s["stampfen"] = _misch(_note(eigen, 0.3, 62.0, 1.0, "sine", 0.5), _noise_burst(eigen, 0.22, 0.5, 26.0),
                           _note(eigen, 0.12, 410.0, 0.16, "square", 0.7))
    s["trippeln"] = _misch(_note(eigen, 0.05, 900.0, 0.4, "square", 0.6), _noise_burst(eigen, 0.05, 0.6, 70.0))
    s["schalter"] = _misch(_noise_burst(eigen, 0.05, 0.8, 90.0), _note(eigen, 0.09, 210.0, 0.6, "square", 0.6),
                           [0.0] * int(RATE * 0.07) + _note(eigen, 0.08, 140.0, 0.6, "square", 0.8))
    s["aufzug"] = _misch(_note(eigen, 0.9, 58.0, 0.5, "saw", 1.35), _note(eigen, 0.9, 87.0, 0.25, "square", 1.35))
    s["aufzug_halt"] = _misch(_note(eigen, 0.16, 74.0, 0.8, "sine", 0.6), _noise_burst(eigen, 0.12, 0.5, 40.0))
    s["versperrt"] = _misch(_note(eigen, 0.09, 96.0, 0.7, "square", 0.6),
                            [0.0] * int(RATE * 0.11) + _note(eigen, 0.14, 72.0, 0.7, "square", 0.8))
    s["tuer_zu"] = _misch(_note(eigen, 0.18, 110.0, 0.35, "saw", 0.5),
                          [0.0] * int(RATE * 0.16) + _note(eigen, 0.12, 62.0, 0.8, "sine", 0.7))
    s["geheimnis"] = _misch(*([0.0] * int(RATE * 0.09 * i) + _note(eigen, 0.22, f, 0.4)
                              for i, f in enumerate((392.0, 466.2, 587.3, 784.0))))
    s["saege_leer"] = _saege_synthese(random.Random(17), 46.0)  # eigener Wuerfel: die uebrigen Klaenge bleiben gleich
    # Eigene Namen auch bei gleichem Klang: Die Wiederholsperre gilt je Name, ein Gegner darf den Spielerschuss nicht verschlucken
    s["gegner_rakete"] = s["schuss_rakete"]
    s["gegner_plasma"] = _misch(_noise_burst(eigen, 0.05, 0.4, 60.0), _note(eigen, 0.09, 720.0, 0.4, "saw", 0.5))
    s["gegner_gewehr"] = _misch(_noise_burst(eigen, 0.22, 0.95, 17.0), _note(eigen, 0.16, 125.0, 0.6, "sine", 0.4))
    s["gegner_feuer"] = _misch(_noise_burst(eigen, 0.42, 0.6, 7.0), _note(eigen, 0.42, 210.0, 0.35, "saw", 0.35),
                               _klatscher(eigen, 0.3, 0.4))
    s["gegner_biss"] = _misch(_kehle(eigen, 0.26, 190.0, 85.0, 0.7, 0.4), _klatscher(eigen, 0.24, 0.6),
                              [0.0] * int(RATE * 0.05) + _noise_burst(eigen, 0.05, 0.7, 70.0))
    # R23: Todes-Sounds pro Gegnertyp — ans Ende der Liste: der rnd-Stream
    # der vorherigen Effekte bleibt damit bit-identisch (fester Seed, wie R11).
    # leicht = Schrei, fleisch = tiefes Bruellen, beide mit nassem Klatschen, schwer = dumpfes Knacken,
    # raser = Steig-Alarm + Detonation, mini = metallisches Rassel,
    # boss = langes tiefes Grollen.
    s["tod_leicht"] = _misch(_kehle(rnd, 0.6, 330.0, 95.0, 0.75, 0.3, ((850, 0.985), (1400, 0.975))), _klatscher(rnd, 0.4, 0.5))
    s["tod_fleisch"] = _misch(_kehle(rnd, 0.85, 170.0, 42.0, 0.8, 0.35), _klatscher(rnd, 0.55, 0.6))
    s["tod_schwer"] = _misch(
        _noise_burst(rnd, 0.28, 0.85, 15.0),             # schweres Knacken
        _note(rnd, 0.28, 110.0, 0.7, "sine", 0.4),
        _note(rnd, 0.12, 60.0, 0.5, "saw", 0.6),         # tiefes Wummern
    )
    s["tod_raser"] = _misch(
        _note(rnd, 0.2, 480.0, 0.42, "square", 2.8),     # Steig-Alarm
        _noise_burst(rnd, 0.34, 0.8, 11.0),              # Detonation
        _note(rnd, 0.34, 85.0, 0.6, "sine", 0.5),
    )
    s["tod_mini"] = _misch(
        _note(rnd, 0.16, 340.0, 0.5, "saw", 0.55),       # metallisches Rassel
        _note(rnd, 0.1, 1500.0, 0.2, "square", 0.8),     # Klirrer
        _noise_burst(rnd, 0.12, 0.4, 30.0),
    )
    s["tod_boss"] = _misch(
        _noise_burst(rnd, 0.75, 0.95, 5.5),              # langes Grollen
        _note(rnd, 0.75, 55.0, 0.8, "sine", 0.4),        # tiefer Sub-Bass
        _note(rnd, 0.45, 130.0, 0.4, "saw", 0.5),
    )
    # R27 PLASMA-RIFLE: schneller Energie-Zap — hoher Sweep + helles Zwitschern.
    # Bewusst ans ENDE gehaengt: der RNG-Stream aller bisher synthetisierten Sounds bleibt identisch.
    s["schuss_plasma"] = _misch(
        _noise_burst(rnd, 0.05, 0.4, 60.0),              # kurzer Knall
        _note(rnd, 0.07, 880.0, 0.4, "saw", 0.55),       # Energie-Sweep
        _note(rnd, 0.05, 2400.0, 0.14, "square", 0.85),  # helles Zwitschern
    )
    # R28 RAILGUN: tiefer Durchschlags-Zapf — dumpfer Knall + Sweep abwaerts + langer Nachklang.
    # Bewusst ans ENDE gehaengt: der RNG-Stream aller bisher synthetisierten Sounds bleibt identisch.
    s["schuss_railgun"] = _misch(
        _noise_burst(rnd, 0.12, 0.55, 45.0),             # dumpfender Knall
        _note(rnd, 0.28, 460.0, 0.42, "saw", 0.12),      # tiefer Sweep abwaerts
        _note(rnd, 0.4, 120.0, 0.2, "sine", 0.35),       # langer Nachklang
    )
    # R29 TUERMER: Bewusst ans ENDE gereiht — der RNG-Stream aller bisher
    # synthetisierten Sounds bleibt bit-identisch.
    s["tod_tuermer"] = _misch(
        _noise_burst(rnd, 0.22, 0.8, 18.0),              # metallischer Crash
        _note(rnd, 0.3, 90.0, 0.65, "sine", 0.45),      # dumpfes Wummern
        _note(rnd, 0.1, 620.0, 0.3, "square", 1.6),     # kurz splitternder Splitter
    )
    s["schild_bruch"] = _misch(
        _note(rnd, 0.18, 1500.0, 0.4, "square", 2.2),    # hoher Abwaerts-Sweep
        _note(rnd, 0.22, 700.0, 0.35, "saw", 1.4),      # mittlerer Bruch-Kern
        _noise_burst(rnd, 0.1, 0.4, 45.0),              # Splitpern
    )
    # R30 HEXER/DAEMON: ebenfalls ans Ende gereiht — der RNG-Stream der
    # bestehenden Effekte bleibt bit-identisch.
    s["tod_hexer"] = _misch(
        _noise_burst(rnd, 0.2, 0.7, 20.0),              # dumpfes Wummern
        _note(rnd, 0.28, 260.0, 0.45, "saw", 0.3),      # abwaerts-Sweep (dunkel)
        _note(rnd, 0.12, 850.0, 0.3, "square", 1.8),    # kurzer Splitter
    )
    s["tod_daemon"] = _misch(
        _noise_burst(rnd, 0.09, 0.6, 35.0),             # kurzer Knall
        _note(rnd, 0.14, 520.0, 0.4, "square", 1.5),    # hohes Zapfen
    )
    s["beschoerung"] = _misch(
        _note(rnd, 0.35, 78.0, 0.5, "saw", 1.0),        # tiefer okkulter Kern
        _note(rnd, 0.35, 117.0, 0.4, "saw", 1.0),       # Quinte darauf (dunkel)
        _noise_burst(rnd, 0.3, 0.3, 8.0),               # slow-flackerndes Rauschen
    )
    s["hexer_teleport"] = _misch(
        _note(rnd, 0.22, 1250.0, 0.4, "sine", 0.25),    # Whoosh abwaerts
        _noise_burst(rnd, 0.16, 0.35, 30.0),            # Luftzug
    )
    # R38: Kadaver-Schubs — dumpfer Wumms, wenn ein Kadaver ueber den
    # Boden gerutscht wird (tiefes Wummern + kurzes Schleif-Rauschen).
    # Ans ENDE gereiht: der RNG-Stream aller alten Effekte bleibt identisch.
    s["kadaver_schubs"] = _misch(
        _note(rnd, 0.16, 70.0, 0.55, "sine", 0.55),     # Wumms 70 -> 38 Hz
        _noise_burst(rnd, 0.12, 0.3, 30.0),             # Schleif-Rauschen
    )
    # Super-Shotgun nachladen: Laeufe auf, zwei Huelsen rein, zuklappen (ans ENDE gereiht)
    s["nachladen"] = _misch(
        _noise_burst(rnd, 0.06, 0.6, 60.0),
        [0.0] * int(RATE * 0.38) + _noise_burst(rnd, 0.05, 0.45, 90.0),
        [0.0] * int(RATE * 0.52) + _noise_burst(rnd, 0.05, 0.45, 90.0),
        [0.0] * int(RATE * 0.85) + _misch(_noise_burst(rnd, 0.08, 0.8, 50.0),
                                          _note(rnd, 0.08, 180.0, 0.4, "square", 0.6)),
    )
    # Entdeckungsrufe: heiseres Bellen, Bruellen, langes Boss-Gebruell aus zwei Kehlen
    eigen = random.Random(24)
    s["ruf_klein"] = _misch(_kehle(eigen, 0.2, 150.0, 230.0, 0.7, 0.35, ((750, 0.985), (1250, 0.975))),
                            [0.0] * int(RATE * 0.2) + _kehle(eigen, 0.38, 240.0, 110.0, 0.8, 0.4, ((820, 0.985), (1350, 0.975))))
    s["ruf_gross"] = _misch(_kehle(eigen, 0.95, 120.0, 52.0, 0.85, 0.4, ((520, 0.985), (980, 0.975))),
                            _noise_burst(eigen, 0.4, 0.2, 7.0))
    s["ruf_boss"] = _misch(_kehle(eigen, 1.5, 88.0, 38.0, 0.8, 0.4, ((400, 0.985), (760, 0.975))),
                           _kehle(eigen, 1.5, 61.0, 31.0, 0.6, 0.3, ((260, 0.985), (600, 0.975))),
                           _note(eigen, 1.2, 46.0, 0.4, "sine", 0.7))
    return s


def _kehle(rnd, dauer, f0, f1, vol, rau=0.3, formanten=((620, 0.985), (1150, 0.975))):
    """Tierische Stimme: rauer Stimmbandton durch zwei Mundresonanzen, von f0 nach f1 gleitend."""
    n, phase, flattern = int(RATE * dauer), 0.0, 0.0
    ton = []
    for i in range(n):
        t = i / n
        flattern += (rnd.uniform(-1.0, 1.0) - flattern) * 0.01
        phase += (f0 + (f1 - f0) * t) * (1.0 + flattern * 1.6) / RATE
        ton.append((2.0 * (phase % 1.0) - 1.0) * (1.0 - rau) + rnd.uniform(-1.0, 1.0) * rau)
    summe = [0.0] * n
    for f, r in formanten:
        a, b, y1, y2 = 2.0 * r * math.cos(2.0 * math.pi * f / RATE), r * r, 0.0, 0.0
        for i, x in enumerate(ton):
            y1, y2 = x + a * y1 - b * y2, y1
            summe[i] += y1
    spitze = max(map(abs, summe)) or 1.0
    return [v / spitze * vol * min(1.0, i / (0.02 * RATE), (n - i) / (0.35 * n)) for i, v in enumerate(summe)]


def _klatscher(rnd, dauer, vol):
    """Nasses Platschen: dumpfes Rauschen in kurzen Schueben."""
    out, tief = [], 0.0
    for i in range(int(RATE * dauer)):
        t = i / RATE
        tief += (rnd.uniform(-1.0, 1.0) - tief) * 0.12
        out.append(tief * 3.0 * vol * math.exp(-t * 9.0) * (0.55 + 0.45 * math.sin(t * 95.0)))
    return out


def _gegner_laute(rnd):
    """Knurren beim Verfolgen und Schmerzlaute, je fuer kleine und grosse Gegner; dazu die Stimme des Helden."""
    eigen, mensch = random.Random(25), ((680, 0.985), (1180, 0.98))
    return {
        "held_schmerz": _kehle(eigen, 0.3, 215.0, 130.0, 0.8, 0.22, mensch),
        "held_uff": _kehle(eigen, 0.16, 135.0, 92.0, 0.8, 0.3, ((520, 0.98), (950, 0.97))),
        "held_tod": _misch(_kehle(eigen, 1.0, 290.0, 78.0, 0.85, 0.3, mensch), _klatscher(eigen, 0.5, 0.3)),
        "zerplatzt": _misch(_klatscher(eigen, 0.7, 0.8), _noise_burst(eigen, 0.09, 0.7, 45.0),
                            [0.0] * int(RATE * 0.13) + _klatscher(eigen, 0.5, 0.7),
                            [0.0] * int(RATE * 0.3) + _klatscher(eigen, 0.35, 0.5)),
        "knurr_klein": _kehle(rnd, 0.5, 105.0, 82.0, 0.75, 0.35),
        "knurr_gross": _kehle(rnd, 0.75, 62.0, 44.0, 0.85, 0.3, ((380, 0.985), (820, 0.975))),
        "schmerz_klein": _kehle(rnd, 0.22, 300.0, 190.0, 0.8, 0.25, ((900, 0.98), (1500, 0.97))),
        "schmerz_gross": _kehle(rnd, 0.32, 150.0, 85.0, 0.85, 0.3),
    }


# R34: Master-Faktoren fuer das Options-Menue (Slider sfx/musik, 0..1).
# 1.0 = altes Verhalten. Die Faktoren wirken sofort auf vorhandene Sounds/
# Kanaele und auf alles, was spaeter startet (starte/_musik_start).
_sfx_faktor = 1.0
_musik_faktor = 1.0


def setze_sfx_faktor(f) -> None:
    """R34: SFX-Master-Faktor (0..1, Clamp); wirkt sofort + auf kuenftige Starts."""
    global _sfx_faktor
    _sfx_faktor = min(1.0, max(0.0, float(f)))
    for name, snd in _sounds.items():
        snd.set_volume(_LAUTE.get(name, 0.5) * _sfx_faktor)


def setze_musik_faktor(f) -> None:
    """R34: Musik-Master-Faktor (0..1, Clamp); wirkt auf den laufenden Kanal
    + auf kuenftige Starts."""
    global _musik_faktor
    _musik_faktor = min(1.0, max(0.0, float(f)))
    kanal = _musik.get("kanal")
    if kanal is not None:
        kanal.set_volume(_MUSIK_LAUT * _musik_faktor)


# ---------------------------------------------------------------- Oeffentliche API
def starte() -> None:
    """Mixer und Sounds vorbereiten; bei Headless-Betrieb oder Fehlern bleibt das Spiel stumm."""
    global _aktiv, _sounds
    if _aktiv is not None:
        return
    import os
    if os.environ.get("SDL_VIDEODRIVER") == "dummy":  # Headless (Tests/Screenshots) -> nie Ton
        _aktiv = False
        return
    global RATE, _KAN, _BITTE
    try:
        import pygame
        if not pygame.get_init():
            pygame.init()
        if not pygame.mixer.get_init():
            pygame.mixer.init()  # Geraete-Standard; Format danach auslesen und WAVs daran anpassen
        pygame.mixer.set_num_channels(16)  # Fassketten und Rufe verdraengen sonst die eigenen Schuesse
        rate, fmt, kan = pygame.mixer.get_init()
        RATE = abs(rate) if rate else 22050
        _KAN = abs(kan) if kan else 1
        _BITTE = 2 if abs(fmt or 16) in (16, -16) else 1
        rnd = random.Random(20261213)  # fester Seed: immer dieselben Sounds
        _sounds = {name: pygame.mixer.Sound(buffer=_geraeteformat([int(v * _MAX) for v in gen], _KAN, _BITTE)) for name, gen in {**_alle_sounds(rnd), **_gegner_laute(rnd)}.items()}
        for name, snd in _sounds.items():
            snd.set_volume(_LAUTE.get(name, 0.5) * _sfx_faktor)  # R34: Master-Faktor
        _aktiv = True
        pygame.register_quit(_vergessen)
    except Exception:
        _aktiv = False  # kein Audiosystem -> spielbar ohne Ton


def _vergessen():
    """Nach pygame.quit() sind Klaenge und Kanaele ungueltig: Ein Zugriff darauf laesst Python abstuerzen."""
    global _aktiv, _sounds
    _aktiv, _sounds = None, {}
    _musik.update(cache={}, kanal=None, laeuft=None)


ohr = None  # (x, y, blickwinkel) des Spielers, setzt Spiel.aktualisiere
NAH, FERN = 3.0, 19.0  # Doom: bis 200 Einheiten voll, ab 1200 nichts mehr


def richtung(ort):
    """Lautstaerke (links, rechts) eines Klangs bei ort = (x, y), aus Sicht des Ohrs."""
    if ort is None or ohr is None:
        return 1.0, 1.0
    dx, dy = ort[0] - ohr[0], ort[1] - ohr[1]
    d = math.hypot(dx, dy)
    laut = max(0.0, min(1.0, (FERN - d) / (FERN - NAH)))
    seite = math.sin(math.atan2(dy, dx) - ohr[2]) * min(1.0, d / 1.5)  # +1 = genau rechts
    return laut * (1.0 - 0.75 * max(0.0, seite)), laut * (1.0 - 0.75 * max(0.0, -seite))


def abspiele(name: str, ort=None) -> None:
    """Einen Effekt abspielen (mit Minutab gegen Dopplung). No-Op wenn Ton deaktiviert ist.
    ort = (x, y) in der Welt: leiser mit der Entfernung und aus der passenden Richtung."""
    if _aktiv is None:
        starte()
    if not _aktiv or name not in _sounds:
        return
    jetzt = time.monotonic()
    if jetzt - _letzter.get(name, -1e9) < _MIN_PAUSE.get(name, 0.05):
        return
    links, rechts = richtung(ort)
    if links + rechts <= 0.02:
        return
    _letzter[name] = jetzt
    kanal = _sounds[name].play()
    if kanal is not None and ort is not None:
        if _KAN == 2:
            kanal.set_volume(links, rechts)
        else:
            kanal.set_volume(max(links, rechts))


# ---------------------------------------------------------------- R23: Todes-Sounds
_TOD_TYPEN = ("leicht", "schwer", "raser", "mini", "boss", "tuermer",
               "daemon", "hexer", "fleisch")  # R30: Daemon + Hexer bekommen eigene Tod-Sounds


def tod_name(typ: str) -> str:
    """Soundname fuer den Tod eines Gegnertyps; unbekannte Typen fallen auf
    'explosion' zurueck (Abwaertskompatitaet fuer Modifikationen/Tests)."""
    typ = {"schuetze": "leicht", "beisser": "fleisch", "kanonier": "leicht",
           "raketer": "fleisch", "brenner": "fleisch", "heiler": "hexer", "schweber": "fleisch",
           "spinne": "schwer", "mutter": "boss", "brutschweber": "hexer", "ritter": "fleisch", "baron": "fleisch"}.get(typ, typ)
    return "tod_" + typ if typ in _TOD_TYPEN else "explosion"


_KLEINE = ("leicht", "schuetze", "kanonier", "hexer")


def laut(art: str, typ: str, ort) -> None:
    """art = "knurr" (beim Verfolgen) oder "schmerz"; Schwaermer und Tuermer bleiben stumm."""
    if typ not in ("raser", "daemon", "tuermer", "kern"):
        abspiele(art + ("_klein" if typ in _KLEINE else "_gross"), ort)


_ANGRIFF = {"schuetze": "gewehr", "kanonier": "gewehr", "mutter": "gewehr", "raketer": "rakete", "boss": "rakete",
            "spinne": "plasma", "tuermer": "schuss"}


def angriff(typ: str, ort) -> None:
    """Der Klang verraet, was angeflogen kommt; alle uebrigen werfen Feuer oder Saeure."""
    abspiele("gegner_" + _ANGRIFF.get(typ, "feuer"), ort)


def ruf(typ: str, ort) -> None:
    """Ein Gegner hat den Spieler entdeckt. Schwaermer bleiben stumm, der Endgegner ist ueberall zu hoeren."""
    if typ not in ("raser", "daemon", "tuermer"):
        klein = typ in _KLEINE
        boss = typ in ("boss", "mutter", "kern")
        abspiele("ruf_boss" if boss else "ruf_klein" if klein else "ruf_gross", None if boss else ort)


def tod(typ: str, ort=None) -> None:
    """Tod-Sound eines Gegners abspielen (R23). Headless wie abspiele: No-Op."""
    abspiele(tod_name(typ), ort)


# ---------------------------------------------------------------- R11: Musik
# Prozeduraler Soundtrack (src/musik.py): dunkler Ambient-Loop pro Etage, bei
# Kampfnaehe die angespannte Variante. Die Musik bekommt einen reservaetten
# Kanal (SFX koennen sie nicht mehr kappt). Headless (SDL_VIDEODRIVER=dummy)
# ist _aktiv False -> alle Musikfunktionen sind No-Ops. Loops werden beim
# ersten Bedarf synthetisiert und gecacht (einmalige Bauzeit pro Etage/Variante).
_musik = {"an": True, "etage": 0, "spannung": False,
          "cache": {}, "kanal": None, "laeuft": None, "bau_zeit": 0.0}
_MUSIK_LAUT = 0.32  # Hintergrundpegel unter den SFX (0.3-0.55)




def _musik_sound(etage, tense):
    """Musik-Loop fuer Etage/Variante — wird einmal synthetisiert, dann gecacht."""
    import pygame
    from src import musik
    szene = etage in musik.SZENEN  # statt der Etage: Titel oder Abrechnung
    key = (etage if szene else etage % len(musik.THEMEN), tense)
    with _bau.setdefault(key, threading.Lock()):  # baut musik_vorbauen gerade daran, darauf warten
        snd = _musik["cache"].get(key)
        if snd is None:
            t0 = time.perf_counter()
            samples = musik.baue_szene(etage, RATE) if szene else musik.baue_variante(etage, tense, RATE)
            snd = pygame.mixer.Sound(buffer=_geraeteformat(samples, _KAN, _BITTE))
            snd.set_volume(1.0)  # Lautstaeke regelt der Kanal
            _musik["cache"][key] = snd
            _musik["bau_zeit"] = time.perf_counter() - t0
    return snd


_bau = {}


def musik_vorbauen(etage):
    """Musik der naechsten Etage im Hintergrund bauen, solange die Abrechnung steht: sonst stuende das Bild 0,6 s."""
    if _aktiv and _musik["an"] and sys.platform != "emscripten":  # im Browser gibt es keine Threads: dort baut musik_etage
        threading.Thread(target=lambda: [_musik_sound(etage, t) for t in (False, True)], daemon=True).start()


def _musik_kanal():
    """Erster freier Mixer-Kanal; der reservierte Kanal wird weitergenutzt,
    solange er frei ist (SFX belegen andere Kanaele)."""
    import pygame
    ch = _musik["kanal"]
    if ch is not None and not ch.get_busy():
        return ch
    for i in range(pygame.mixer.get_num_channels()):
        k = pygame.mixer.Channel(i)
        if not k.get_busy():
            return k
    return None


def _musik_start(key):
    """Spielt die Variante key = (etage, tense) auf dem reservierten Kanal."""
    snd = _musik_sound(key[0], key[1])
    alt = _musik["kanal"]
    if alt is not None:
        alt.fadeout(400)  # sonst laeuft die alte Schleife fuer immer mit
    kanal = _musik_kanal()
    if kanal is None:
        return
    _musik["kanal"] = kanal
    kanal.set_volume(_MUSIK_LAUT * _musik_faktor)  # R34: Master-Faktor
    kanal.play(snd, loops=-1, fade_ms=400)
    _musik["laeuft"] = key


def musik_etage(etage):
    """Musik der Etage starten (Lazy-Synth + Cache). No-Op wenn stumm/aus.

    Ein Etagenwechsel setzt die Spannung zurueck (neue Etage = ruhig bis
    Kampfnähe).
    """
    if _aktiv is None:
        starte()
    _musik["etage"] = etage
    _musik["spannung"] = False
    if not _aktiv or not _musik["an"]:
        return
    _musik_sound(etage, True)  # Kampfversion jetzt bauen: mitten im Gefecht stuende das Spiel 0,2 s still
    key = (etage, False)
    kanal = _musik["kanal"]
    if _musik["laeuft"] == key and kanal is not None and kanal.get_busy():
        return  # laeuft schon
    _musik_start(key)


def musik_szene(name):
    """Stueck aus musik.SZENEN spielen; darf jedes Bild gerufen werden. No-Op wenn stumm/aus oder es schon laeuft."""
    key, kanal = (name, False), _musik["kanal"]
    if not _aktiv or not _musik["an"] or _musik["laeuft"] == key and kanal is not None and kanal.get_busy():
        return
    _musik_start(key)


def musik_togglen():
    """M-Taste: Musik an/aus. Gibt den neuen Zustand zurueck (auch wenn stumm)."""
    if _aktiv is None:
        starte()
    _musik["an"] = not _musik["an"]
    if not _aktiv:
        return _musik["an"]
    if _musik["an"]:
        _musik["laeuft"] = None  # Neustart erzwingen
        musik_etage(_musik["etage"])
    else:
        musik_stoppen()
    return _musik["an"]


def musik_spannung(aktiv):
    """Kampfnähe: auf die angespannte Variante wechseln (nur bei Zustandswechsel;
    laeuft nichts, gilt der Zustand fuer den naechsten Start)."""
    aktiv = bool(aktiv)
    if aktiv == _musik["spannung"]:
        return
    _musik["spannung"] = aktiv
    if not _aktiv or not _musik["an"] or _musik["laeuft"] is None:
        return
    _musik["laeuft"] = None
    _musik_start((_musik["etage"], aktiv))


def musik_stoppen():
    """Musik stoppen (Sieg/Niederlage/Musik-aus). Cache und Einstellungen bleiben."""
    if _musik["kanal"] is not None:
        _musik["kanal"].stop()
    _musik["laeuft"] = None