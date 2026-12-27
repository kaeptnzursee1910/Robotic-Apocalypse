# -*- coding: utf-8 -*-
"""R19: Highscore-Tabelle — Top-5-Scores persistent als JSON.
R34: Dieselbe Datei traegt jetzt {"scores": [...], "options": {...}} — alte
Listen-Dateien (R19-R33) werden beim Lesen migriert (Scores), fehlende
Optionen fallen auf Defaults zurueck.

Zieldatei: %LOCALAPPDATA%/Robofight/highscore.json; Env-Override
ROBOFIGHT_HIGHSCORE (Tests/Selftest). Fehlende oder defekte Dateien ergeben
eine leere Liste — das Spiel darf niemals wegen Highscore-I/O sterben."""
import json
import os
import sys
import time

MAX_EINTRAEGE = 5

# R34: Standard-Optionen — "sfx"/"musik" sind Master-Faktoren (0..1),
# "shake"/"zielhilfe" An/Aus. 1.0/True = altes Verhalten (kein Daempfen).
DEFAULT_OPTIONEN = {"sfx": 1.0, "musik": 1.0, "shake": True, "zielhilfe": True,
                    "maus": 0.5, "dauerlauf": False, "farbenblind": False, "hell": 0.0}  # maus 0.5 = Grundempfindlichkeit


def pfad() -> str:
    """Zieldatei — Env-Override hat Vorrang (Tests), sonst LOCALAPPDATA."""
    ueber = os.environ.get("ROBOFIGHT_HIGHSCORE")
    if ueber:
        return ueber
    basis = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".robofight")
    return os.path.join(basis, "Robofight", "highscore.json")  # alter Spielname: sonst waeren alle Spielstaende weg


def _clamp01(wert) -> float:
    """R34: Faktor auf 0..1 begrenzen; Muell -> 1.0 (Default = keine Daempfung)."""
    try:
        return min(1.0, max(0.0, float(wert)))
    except (TypeError, ValueError):
        return 1.0


def optionen_aus_daten(daten) -> dict:
    """R34: Options-Dict mit Defaults mergen und Werte bereinigen (Clamp/bool)."""
    ergebnis = dict(DEFAULT_OPTIONEN)
    if isinstance(daten, dict):
        for key in ("sfx", "musik", "maus", "hell"):
            if key in daten:
                ergebnis[key] = _clamp01(daten[key])
        for key in ("shake", "zielhilfe", "dauerlauf", "farbenblind"):
            if key in daten:
                ergebnis[key] = bool(daten[key])
    return ergebnis


def _geduldig(tat):
    """Virenscanner und OneDrive sperren Dateien unter Windows fuer Millisekunden: kurz warten statt aufgeben."""
    for _ in range(20):
        try:
            return tat()
        except PermissionError:
            time.sleep(0.01)
    return tat()


def _browser_speicher():
    """localStorage der Seite oder None auf dem PC; Dateien ueberleben im Browser kein Neuladen."""
    if sys.platform != "emscripten":
        return None
    import platform  # die pygbag-Fassung reicht das Fenster des Browsers durch
    return platform.window.localStorage


def lies_json(ziel):
    speicher = _browser_speicher()
    if speicher is not None:
        text = speicher.getItem(os.path.basename(ziel))
        if not text:
            raise FileNotFoundError(ziel)
        return json.loads(str(text))
    def tat():
        with open(ziel, encoding="utf-8") as f:
            return json.load(f)
    return _geduldig(tat)


def schreibe_json(ziel, daten, **form) -> None:
    """Erst in eine Nebendatei schreiben: Ein Absturz zerstoert nie den alten Stand."""
    speicher = _browser_speicher()
    if speicher is not None:
        speicher.setItem(os.path.basename(ziel), json.dumps(daten))
        return
    def tat():
        with open(ziel + ".neu", "w", encoding="utf-8") as f:
            json.dump(daten, f, **form)
    os.makedirs(os.path.dirname(ziel) or ".", exist_ok=True)
    _geduldig(tat)
    _geduldig(lambda: os.replace(ziel + ".neu", ziel))


def _liest_roh() -> dict:
    """R34: Rohdatei als {"scores": [...], "options": {...}}. Altes Listen-
    Format (R19-R33) wird migriert; fehlende/defekte Datei -> leere Struktur."""
    try:
        daten = lies_json(pfad())
    except (OSError, ValueError):
        return {"scores": [], "options": {}, "erfolge": []}
    if isinstance(daten, list):  # Altes Format: nackte Score-Liste
        return {"scores": daten, "options": {}, "erfolge": []}
    if isinstance(daten, dict):
        scores = daten.get("scores", [])
        options = daten.get("options", {})
        erfolge = daten.get("erfolge", [])
        return {"scores": scores if isinstance(scores, list) else [],
                "options": options if isinstance(options, dict) else {},
                "erfolge": erfolge if isinstance(erfolge, list) else []}
    return {"scores": [], "options": {}, "erfolge": []}


def _schreibe_roh(daten: dict) -> None:
    """R34: Rohstruktur schreiben; Schreibfehler werden geschluckt (nie kritisch)."""
    try:
        schreibe_json(pfad(), daten, indent=1, ensure_ascii=False)
    except OSError:
        pass


def optionen_laden() -> dict:
    """R34: Optionen (sfx/musik/shake/zielhilfe) — Defaults fuer fehlende/Muell-Werte."""
    return optionen_aus_daten(_liest_roh()["options"])


def optionen_speichern(werte: dict) -> None:
    """R34: Optionen persistent schreiben; vorhandene Scores bleiben unangetastet."""
    roh = _liest_roh()
    roh["options"] = optionen_aus_daten(werte)
    _schreibe_roh(roh)


# R44: Erfolge — Kennung: (Titel, Bedingung)
ERFOLGE = {
    "abschuss": ("ERSTER ABSCHUSS", "Einen Gegner besiegen"),
    "kleinteile": ("KLEINTEILE", "Einen Gegner in Stücke schießen"),
    "saege": ("HANDARBEIT", "Einen Gegner mit der Säge besiegen"),
    "ion": ("SCHWERES GERÄT", "Einen Gegner mit der Ionen-Kanone besiegen"),
    "geheimnis": ("SPÜRNASE", "Einen geheimen Bereich finden"),
    "geheimetage": ("VOM PLAN VERSCHWUNDEN", "Die Geheimetage entdecken"),
    "alles": ("KEHRAUS", "Eine Etage zu 100 % räumen"),
    "unversehrt": ("UNBERÜHRT", "Eine Etage ohne Treffer schaffen"),
    "schnell": ("EILIG", "Eine Etage unter Richtzeit schaffen"),
    "sieg": ("TURM GESTÜRMT", "Das Spiel gewinnen"),
    "albtraum": ("ALBTRAUM ÜBERLEBT", "Auf der höchsten Schwierigkeit gewinnen"),
    "aussenring": ("FRISCHE LUFT", "Episode 2 gewinnen"),
    "glutkern": ("KALTER OFEN", "Episode 3 gewinnen"),
    "bossrush": ("LETZTER AUFSEHER", "Den Boss-Rush gewinnen"),
}


def erfolge_laden() -> set:
    return {e for e in _liest_roh()["erfolge"] if isinstance(e, str) and e in ERFOLGE}


def erfolg_speichern(kennung: str) -> None:
    roh = _liest_roh()
    roh["erfolge"] = sorted(erfolge_laden() | {kennung})
    _schreibe_roh(roh)


# R36: Rang-Medaillen (Doom-Style) — S/A/B/C aus Punkte + Zeit + Schwierigkeit
# + NG+. Reine Funktion: Endscreen und eintragen() nutzen dieselbe Quelle.
RANG_LADDER = "CBAS"  # Index = Stufe 0..3 (C, B, A, S)
RANG_SCHWELLEN = ((14000, 3), (9000, 2), (5000, 1))  # (Punkte-Untergrenze, Stufe)
RANG_PAR_ZEIT = 420.0  # Sekunden — Zeit-Bonus fuer schnellere Laeufe


def rang_berechne(punkte, zeit, schwierigkeit="normal", ng_plus=False):
    """R36: Rang als Einzelbuchstabe (S/A/B/C).

    Basis = Punkte-Stufe; Modifikatoren: nightmare +1 / leicht -1 Stufe,
    NG+ +1 Stufe, Zeit-Bonus +1 Stufe wenn zeit <= RANG_PAR_ZEIT (0 = kein
    Bonus). Das Ergebnis ist auf C..S geklemmt."""
    tier = 0
    for schwelle, t in RANG_SCHWELLEN:
        if punkte >= schwelle:
            tier = t
            break
    if schwierigkeit == "nightmare":
        tier += 1
    elif schwierigkeit in ("sehr_leicht", "leicht"):
        tier -= 1
    if ng_plus:
        tier += 1
    if zeit and zeit <= RANG_PAR_ZEIT:
        tier += 1
    return RANG_LADDER[max(0, min(3, tier))]


def laden() -> list:
    """Top-Liste lesen (Sortierung absteigend nach Score, max. MAX_EINTRAEGE).

    Fehlende/defekte Datei oder Fremddaten -> []. Muell-Eintraege (keine
    int-Score) werden herausgefiltert."""
    daten = _liest_roh()["scores"]
    gut = [e for e in daten if isinstance(e, dict) and isinstance(e.get("punkte"), int)]
    return sorted(gut, key=lambda e: e["punkte"], reverse=True)[:MAX_EINTRAEGE]


def eintragen(punkte, etage=1, zeit=0.0, ng_plus=False, schwierigkeit="normal") -> bool:
    """Neuen Eintrag einreihen (Top-5, Score absteigend); gibt True zurueck,
    wenn der Eintrag die Tabelle erreicht hat.

    R34: schreibt {"scores": ..., "options": ...}; vorhandene Optionen bleiben
    erhalten. Schreibfehler werden geschluckt — die Highscore ist nie spielkritisch."""
    eintrag = {"punkte": int(punkte), "etage": int(etage),
               "zeit": round(float(zeit), 1), "ng_plus": bool(ng_plus),
               "schwierigkeit": str(schwierigkeit),
               # R36: Rang mitlaufen lassen (Endscreen + Bestenliste koennen ihn
               # spaeter anzeigen; altes Format ohne "rang" bleibt lesbar).
               "rang": rang_berechne(int(punkte), zeit, schwierigkeit, ng_plus)}
    liste = sorted(laden() + [eintrag],
                   key=lambda e: e["punkte"], reverse=True)[:MAX_EINTRAEGE]
    erreicht = any(e is eintrag for e in liste)  # Identitaet: überlebt der Schnitt?
    roh = _liest_roh()
    roh["scores"] = liste
    _schreibe_roh(roh)
    return erreicht