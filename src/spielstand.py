# -*- coding: utf-8 -*-
"""Schnellspeichern und -laden (D20): ein Spielstand als JSON neben der Highscore-Datei.
Bewusst kein pickle: Eine fremde Datei darf hoechstens abgelehnt werden, nie Code ausfuehren."""
import os
import random

from src import highscore, karte
from src.gegner import EINGEN, Gegner
from src.spiel import WAFFEN_INDEX

VERSION = 71  # bei jeder Kartenaenderung erhoehen: Staende enthalten das Gitter
SPIEL = ("etage", "zeit", "punkte", "pos", "winkel", "hp", "ruestung", "ruestung_klasse", "waffen", "waffe_idx",
         "_schroten", "_raketen", "_zellen", "_plasma", "_rail", "muni_max", "schluessel", "items", "faesser", "tote", "decals",
         "kraft", "farbschluessel", "ng_plus", "geschummelt", "_gott", "_bonus", "schwierigkeit", "_geheim", "_hinterhalt", "_rueckkehr", "_einfall_offen", "_koeder_offen",
         "z", "z_sicht", "vz", "_aufzuege", "_schalter", "_senkt", "_waechst",
         "_etage_kills", "_etage_items", "_etage_punkte", "_etage_total", "_etage_start")
GEGNER = ("etage", "max_hp", "hp", "schild", "max_schild", "schaden", "groesse", "schuss_cd", "tempo_mult", "wach", "z", "blick", "tarn", "gerufen", "taub")


PLAETZE = 4


def pfad(platz=1):
    zusatz = "" if platz == 1 else f"_{platz}"
    return os.path.join(os.path.dirname(highscore.pfad()) or ".", f"robofight_spielstand{zusatz}.json")


def inhalt(platz) -> str:
    """Kurzbeschreibung eines Speicherplatzes fuer Menue und Kurzmeldung."""
    try:
        d = highscore.lies_json(pfad(platz))
        if d["version"] != VERSION:
            return "VERALTET"
        zeit = int(d["spiel"]["zeit"])
        return f"{karte.etagen_titel(int(d['spiel']['etage']))}, {zeit // 60}:{zeit % 60:02d}"
    except (OSError, ValueError, KeyError, TypeError):
        return "LEER"


def _schuetze(s, von):
    """Schuetze eines Geschosses als Zahl: -2 Spieler, -1 keiner oder schon tot, sonst Platz in der Gegnerliste."""
    return -2 if von is s else next((i for i, g in enumerate(s.gegner) if g is von), -1)


def speichern(s) -> bool:
    daten = {"version": VERSION, "spiel": {k: getattr(s, k) for k in SPIEL}, "gitter": s.gitter,
             "hoehen": [[x, y, h] for (x, y), h in s.gitter.hoehen.items()],
             "besucht": sorted(s._besucht),
             "tueren": [[x, y, zu] for (etage, x, y), zu in s.tuer_zu.items() if etage == s.etage],
             "projektile": [{**p, "von": _schuetze(s, p.get("von"))} for p in s.projektile],
             "gegner": [[g.typ, g.x, g.y, {k: getattr(g, k) for k in GEGNER}] for g in s.gegner]}
    try:
        highscore.schreibe_json(pfad(s.speicherplatz), daten)
    except OSError:
        return False
    return True


def _tupel(wert):
    return tuple(_tupel(w) for w in wert) if isinstance(wert, list) else wert


def laden(s) -> bool:
    """Spielstand uebernehmen; fehlende oder defekte Dateien lassen das laufende Spiel unberuehrt."""
    try:
        d = highscore.lies_json(pfad(s.speicherplatz))
        if d["version"] != VERSION:
            return False
        werte = {k: d["spiel"][k] for k in SPIEL}
        gitter = karte.Gitter([[int(z) for z in zeile] for zeile in d["gitter"]],
                              {(int(x), int(y)): float(h) for x, y, h in d["hoehen"]}, werte["etage"])
        if (not 0 <= werte["etage"] < len(karte.KARTEN) or not set(werte["waffen"]) <= set(WAFFEN_INDEX)
                or not 0 <= werte["waffe_idx"] < len(WAFFEN_INDEX) or len(gitter) != karte.KARTE_HOEHE
                or any(len(z) != karte.KARTE_BREITE for z in gitter)):
            return False
        gegner = []
        for typ, x, y, attr in d["gegner"]:
            if typ not in EINGEN:
                return False
            g = Gegner(typ, float(x), float(y), random.Random(0), werte["etage"])
            for k in GEGNER:
                setattr(g, k, attr[k])
            gegner.append(g)
        for k, w in werte.items():
            if isinstance(w, list):
                werte[k] = _tupel(w) if k in ("pos", "_etage_start") else [_tupel(e) if k != "_aufzuege" else [_tupel(e[0]), e[1], e[2]] for e in w]
        besucht = {_tupel(z) for z in d["besucht"]}
        tueren = {(werte["etage"], int(x), int(y)): float(zu) for x, y, zu in d["tueren"]}
        projektile = [{**p, **{k: float(p[k]) for k in ("x", "y", "z", "vx", "vy", "vz", "schaden", "zeit")},
                       "von": s if p["von"] == -2 else gegner[p["von"]] if p["von"] >= 0 else None} for p in d["projektile"]]
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return False
    s.schwierigkeit, s.zustand = werte["schwierigkeit"], "menue"
    s.starte()
    s.etage = werte["etage"]
    s.ng_plus, s._bonus = werte["ng_plus"], werte["_bonus"]
    s._etage_laden()
    for k, w in werte.items():
        setattr(s, k, w)
    s._gittere[s.etage] = gitter
    for g in gegner:
        g.zufall = s.zufall  # erst starte() legt den Zufallsstrom an
    s.gegner, s._besucht = gegner, besucht
    s.projektile, s.tuer_zu = projektile, tueren
    s._nebel = s._sichtweite()
    s._etage_schild, s._waffe_gezeigt = 0.0, s.waffe_idx
    s._unversehrt = False  # steht nicht im Spielstand: sonst waere Laden ein Weg zum Erfolg
    return True
