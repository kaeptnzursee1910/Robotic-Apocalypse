"""Autopilot fuer Robofight (Tests, Selbsttest, Demo). Modi werden am Spiel gesetzt (spiel.autopilot_modus):

  "spiel"   - Schluessel sammeln, Tuer oeffnen, Treppe steigen, Gegner kaempfen, auf Boss zugehen
  "schaden" - laeuft auf den naechsten Gegner zu und schiesst NIE (Kriterium 5)
  "tuer"    - laeuft zur naechsten geschlossenen Tuer und oeffnet sie NIE (Kriterium 7)

Pfad-Folge ueber karte.bfs_pfad; Stuck-Erkennung mit kurzem Rueckwaerts-Ausweg;
Zustand (Pfad, Timer) liegt auf spiel._auto.
"""
import math

from src import karte
from src.basis import Eingabe
from src.gegner import ENDGEGNER
from src.spiel import MUNI_TYP, WAFFEN, WAFFEN_INDEX

DT = 1.0 / 60.0
KAMPF_REICHWEITE = 9.0
BOSS_SICHT = 14.0  # Sichtweite des Bosses: frueher in die Boss-Duell-Taktik wechseln


def autopilot(spiel) -> Eingabe:
    modus = getattr(spiel, "autopilot_modus", "spiel")
    z = spiel._auto
    if modus == "schaden":
        return _schaden(spiel, z)
    if modus == "tuer":
        return _tuer(spiel, z)
    e = _spiel(spiel, z)
    return _nicht_in_die_glut(spiel, e) if spiel.etage >= karte.EPISODE3 else e


def _nicht_in_die_glut(spiel, e):
    """Beim Ausweichen nicht vom festen Boden in die Glut treten, und wer doch darin steht, geht auf kuerzestem Weg heraus."""
    x, y = spiel.pos
    if (int(x), int(y)) not in spiel.gefahren:
        c, s = math.cos(spiel.winkel) * 0.7, math.sin(spiel.winkel) * 0.7
        for taste, dx, dy in (("runter", -c, -s), ("rechts", -s, c), ("links", s, -c)):
            if (int(x + dx), int(y + dy)) in spiel.gefahren:
                setattr(e, taste, False)
    elif not any(p in spiel.gefahren for p in spiel._auto.get("pfad", ())):  # die Route fuehrt nicht absichtlich hindurch
        rand = [(a, b) for a in range(int(x) - 3, int(x) + 4) for b in range(int(y) - 3, int(y) + 4)
                if (a, b) not in spiel.gefahren and 0 <= b < karte.KARTE_HOEHE and 0 <= a < karte.KARTE_BREITE
                and spiel.gitter[b][a] == karte.LEER and karte.linie_frei(spiel.gitter, (x, y), (a + 0.5, b + 0.5))]
        if rand:
            a, b = min(rand, key=lambda p: _abstand(spiel, p[0] + 0.5, p[1] + 0.5))
            da = _diff(math.atan2(b + 0.5 - y, a + 0.5 - x), spiel.winkel)
            e.hoch, e.runter = math.cos(da) > 0.38, math.cos(da) < -0.38
            e.rechts, e.links = math.sin(da) > 0.38, math.sin(da) < -0.38
    return e


# ---------------------------------------------------------------- Helfer
def _diff(a, b):
    return (a - b + math.pi) % (2.0 * math.pi) - math.pi


def _abstand(spiel, x, y):
    return math.hypot(x - spiel.pos[0], y - spiel.pos[1])


def _dreh_e(spiel, x, y, e, totzone=0.12):
    """Dreht den Spieler (Tasten) Richtung Ziel; Rueckgabe die aktuelle Winkeldifferenz.
    Totzone 0.12 rad beim Laufen; im Kampf 0.03, weil Kugeln echte Strahlen sind."""
    da = _diff(math.atan2(y - spiel.pos[1], x - spiel.pos[0]), spiel.winkel)
    if da > totzone:
        e.drehe_rechts = True
    elif da < -totzone:
        e.drehe_links = True
    return da


def _sichtbarer_gegner(spiel, max_dist=KAMPF_REICHWEITE):
    beste, beste_d = None, 1e30
    boss = None
    # Am Ziel bleiben: zwischen zwei gleich nahen Gegnern dreht er sich sonst endlos hin und her.
    letzt = getattr(spiel, "_bot_ziel", None) if spiel.etage >= 6 else None
    for g in spiel.gegner:
        if g.hp <= 0:
            continue
        d = _abstand(spiel, g.x, g.y)
        # Der Boss sieht aus 14 Zellen: schon aus dieser Ferne die Ausweich-Taktik
        # fahren, statt auf ihn zuzulaufen und dabei Beschuss zu kassieren.
        reichweite = max(max_dist, BOSS_SICHT) if g.typ in ENDGEGNER else 16.0
        if g.typ == "tuermer" and d > 6.0:
            continue  # unbewegliches Geschuetz: vorbeilaufen statt endlosem Fernduell
        if d < reichweite and karte.linie_frei(spiel.gitter, spiel.pos, (g.x, g.y)):
            if g.typ in ENDGEGNER:
                boss = g  # Boss hat immer Vorrang (Siegbedingung), auch wenn ein
                # Add-on naeher steht - sonst kassiert der Boss free dmg.
            elif d - 0.6 * (g is letzt) < beste_d:
                beste, beste_d = g, d - 0.6 * (g is letzt)
    if boss is not None:
        return boss, _abstand(spiel, boss.x, boss.y)
    spiel._bot_ziel = beste
    return beste, beste_d if beste is None else _abstand(spiel, beste.x, beste.y)


def _stufen_frei(g, x0, y0, x1, y1):
    """Keine Podestkante auf der Strecke, die zu hoch zum Hinaufsteigen ist."""
    if not getattr(g, "hoehen", None):
        return True
    n = int(math.hypot(x1 - x0, y1 - y0) / 0.2) + 1
    hoehen = [karte.hoehe(g, x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(n + 1)]
    return all(b - a <= karte.STUFE_MAX for a, b in zip(hoehen, hoehen[1:]))


def _streift(fass, a, b):
    """Stiesse man auf der Strecke a-b gegen das Fass?"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((fass[0] - a[0]) * dx + (fass[1] - a[1]) * dy) / (dx * dx + dy * dy or 1.0)))
    return math.dist(fass, (a[0] + t * dx, a[1] + t * dy)) < 0.5


def _wegpunkt(spiel, z, ziel, durch_tueren):
    """BFS-Pfad zur Zielzelle; Rueckgabe: Weltkoordinaten des aktuellen Wegpunkts oder None (Ziel erreicht).
    Portale (Treppen) werden umgangen, ausser das Ziel selbst ist ein Portal - sonst wuerde
    der Autopilot auf dem Kuerzestweg versehentlich eine Etage wechseln."""
    zelle = (int(spiel.pos[0]), int(spiel.pos[1]))
    g = spiel.gitter
    portale = ziel is not None and 0 <= ziel[1] < len(g) and 0 <= ziel[0] < len(g[0]) \
        and g[ziel[1]][ziel[0]] in (karte.HOCH, karte.RUNTER)
    stand = (ziel, z.get("i"))
    if z.get("weg_stand") != stand:
        z["weg_stand"], z["weg_seit"] = stand, spiel.zeit
    elif spiel.etage >= karte.GEHEIMETAGE and spiel.zeit - z["weg_seit"] > 4.0:  # neben der Route pendelnd: von hier neu planen
        z["pfad"], z["weg_seit"] = [], spiel.zeit
    if z.get("ziel") != ziel or z.get("dtuer") != durch_tueren or z.get("dportal") != portale or not z.get("pfad") \
            or (z["i"] >= len(z["pfad"]) and zelle != ziel):  # abgedraengt, bevor das Ziel erreicht war
        z["ziel"], z["dtuer"], z["dportal"] = ziel, durch_tueren, portale
        lifte = {a[0] for a in getattr(spiel, "_aufzuege", ())}
        lifte |= spiel._gesperrt() if hasattr(spiel, "_gesperrt") else set()  # Teleporter und Pressen meiden
        lifte |= {(int(x), int(y)) for x, y in spiel.faesser + spiel.kloetze}  # fest: aussen herum
        if spiel.etage >= karte.EPISODE3:
            lifte |= set(spiel.gefahren)  # Glut frisst doppelt so schnell wie Saeure
        if portale:
            # Ziel selbst ist ein Portal: andere Portale auf dem Pfad meiden, sonst
            # wuerde der Autopilot beim Laufen zur Treppe versehentlich durch ein
            # anderes Portal zurueckteleportiert (Etagen-Oszillation).
            andere = {(x, y) for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE)
                      if g[y][x] in (karte.HOCH, karte.RUNTER) and (x, y) != ziel}
            z["pfad"] = karte.bfs_pfad(g, zelle, ziel, durch_tueren, True, andere | lifte) \
                or karte.bfs_pfad(g, zelle, ziel, durch_tueren, True, andere) or []
        else:
            z["pfad"] = karte.bfs_pfad(g, zelle, ziel, durch_tueren, False, lifte) \
                or karte.bfs_pfad(g, zelle, ziel, durch_tueren, False) or []  # notfalls unter der Presse durch
        z["i"] = 0
    pfad = z["pfad"]
    if zelle in pfad[z["i"]:]:  # beim Eckenschneiden werden Pfadzellen uebersprungen
        z["i"] = pfad.index(zelle, z["i"]) + 1
    if z["i"] >= len(pfad):
        return None
    # Ecken schneiden: fernster Wegpunkt, zu dem ein koerperbreiter Streifen frei ist
    px, py = spiel.pos
    cx, cy = pfad[z["i"]]
    for zx, zy in pfad[z["i"] + 1:z["i"] + 10]:
        d = math.hypot(zx + 0.5 - px, zy + 0.5 - py) or 1.0
        nx, ny = -(zy + 0.5 - py) / d * 0.35, (zx + 0.5 - px) / d * 0.35
        if not all(karte.linie_frei(g, (px + s * nx, py + s * ny), (zx + 0.5 + s * nx, zy + 0.5 + s * ny))
                   and _stufen_frei(g, px + s * nx, py + s * ny, zx + 0.5 + s * nx, zy + 0.5 + s * ny)
                   for s in (-1, 1)) or spiel.etage >= karte.EPISODE3 and zelle not in spiel.gefahren \
                and any((int(px + s * nx + (zx + 0.5 - px) * i / 20), int(py + s * ny + (zy + 0.5 - py) * i / 20)) in spiel.gefahren
                        for s in (-1, 1) for i in range(21)) or any(_streift(f, (px, py), (zx + 0.5, zy + 0.5)) for f in spiel.faesser + spiel.kloetze):
            break
        cx, cy = zx, zy
    return (cx + 0.5, cy + 0.5)


def _stuck_aktiv(spiel, z, e, moving_intent):
    """Erkennt Stillstand bei Bewegungsabsicht und startet kurz Rueckwaerts+Drehen."""
    lp = z.get("letzte_pos")
    moved = lp is not None and math.hypot(spiel.pos[0] - lp[0], spiel.pos[1] - lp[1]) >= 0.015
    if moving_intent and not moved:
        z["still"] = z.get("still", 0.0) + DT
    else:
        z["still"] = 0.0
    z["letzte_pos"] = spiel.pos
    if z.get("still", 0.0) > 1.2:
        z["still"] = 0.0
        z["ausweg"] = 0.8
        z["ausweg_richtung"] = -z.get("ausweg_richtung", 1)
        z["pfad"] = []


def _ausweg_eingabe(z, e):
    z["ausweg"] -= DT
    e.runter = True
    e.drehe_rechts = z.get("ausweg_richtung", 1) > 0
    e.drehe_links = not e.drehe_rechts
    if z["ausweg"] <= 0.0:
        z["pfad"] = []
    return e


# ---------------------------------------------------------------- Modi
def _waehle_waffe(spiel, gegner):
    """Waffenauswahl fuer den Autopiloten (Schritt 20): Boss -> Rakete falls verfuegbar;
    sonst aktuelle Waffe behalten, wenn Munition reicht; sonst beste Waffe mit genug Munition."""
    wi = spiel.waffe_idx
    # Raketen verletzen aus der Naehe auch den Schuetzen (Doom)
    zu_nah = any(g.hp > 0 and _abstand(spiel, g.x, g.y) < 4.0 for g in spiel.gegner)
    if not zu_nah and gegner is not None and getattr(gegner, "typ", "") in ENDGEGNER:
        ri = WAFFEN_INDEX["rakete"]
        if "rakete" in spiel.waffen and spiel._muni_von("rakete") >= WAFFEN[ri]["kosten"]:
            return ri
    if gegner is not None:
        # Doom-Rangfolge: nah die Super-Shotgun, fern Dauerfeuer, dicke Brocken mit Ionen/Plasma
        nah = _abstand(spiel, gegner.x, gegner.y) < (5.0 if WAFFEN[wi]["id"] == "schrot" else 4.0)
        dick = gegner.typ in ("mini", "boss", "mutter", "beisser", "raketer", "brenner", "heiler", "spinne", "brutschweber", "ritter", "baron")
        for wid, passt in (("schrot", nah), ("ion", dick and gegner.typ != "beisser" and _abstand(spiel, gegner.x, gegner.y) > 4.0), ("plasma", True), ("mg", True), ("flinte", True)):
            if passt and wid in spiel.waffen and spiel._muni_von(wid) >= WAFFEN[WAFFEN_INDEX[wid]]["kosten"]:
                return WAFFEN_INDEX[wid]
    if spiel._muni_von(WAFFEN[wi]["id"]) >= WAFFEN[wi]["kosten"] \
            and (WAFFEN[wi]["id"] != "faust" or spiel._kraft_an("berserk")) \
            and WAFFEN[wi]["id"] != "ion" and not (zu_nah and WAFFEN[wi]["id"] == "rakete"):  # R21: Typ-Pool
        return wi
    beste, beste_dps = None, -1.0
    for wid in spiel.waffen:
        i = WAFFEN_INDEX[wid]
        w = WAFFEN[i]
        if spiel._muni_von(wid) < w["kosten"] or (zu_nah and wid == "rakete"):  # R21: Typ-Pool
            continue
        dps = 0.0 if wid == "ion" else w["schaden"] * w["salven"] / w["cd"]
        if wid in ("rakete", "plasma"):  # R27: Plasma-Splash zaehlt mit
            dps += w.get("splash", 0) / w["cd"]  # Flaechenschaden zaehlt mit
        if dps > beste_dps:
            beste, beste_dps = i, dps
    return beste


def _faehig(spiel):
    """R26: Kann irgendeine besessene Waffe gerade schoessen? Die Kettensaeg
    kostet 0 und hat keinen Pool (unbegrenzt) - zaehlt immer als faehig.
    False heisst: Kampf-Modus verlassen und Munition nachziehen (siehe _spiel)."""
    for wid in spiel.waffen:
        w = WAFFEN[WAFFEN_INDEX[wid]]
        if spiel._muni_von(wid) >= w["kosten"]:
            return True
    return False


def _kampf_eingabe(spiel, z, e, gegner, dist):
    """Eingaben fuer den Kampf-Modus (ohne Stuck-Erkennung - siehe _kampf)."""
    da = _dreh_e(spiel, gegner.x, gegner.y, e, 0.03)
    # Waffe waehlen (Schritt 20) und nur schiessen wenn das Ziel im Trefferkegel
    # der gewaehlten Waffe liegt (ohne Margin): sonst verpuffen die Schuesse und
    # Munition + Abklingzeit gehen umsonst.
    i = _waehle_waffe(spiel, gegner)
    if i not in (None, spiel.waffe_idx):  # nochmals 3 wuerde zwischen den Schrotflinten wechseln
        e.waffe = i
    w = WAFFEN[i if i is not None else spiel.waffe_idx]
    if w.get("nahkampf"):
        # R30 KETTENSAEGE: kein Kegel — der Hieb trifft ALLE Gegner in Reichweite
        # (w["kegel"] existiert nicht!). Statt Distanz zu halten (Boss-Duell unten
        # gilt nur fuer Fernkampf) wird auf das Ziel zugelaufen, sonst liefe der
        # Autopilot mit der Saege ewig weg.
        e.aktion = True
        if dist > w["reichweite"] * 0.75:
            e.hoch = True
        return e
    kegel = gegner.radius * 0.8 / max(dist, 0.5) + (0.08 if w["salven"] > 1 else 0.0)
    if abs(da) < kegel:
        e.aktion = True
    if spiel.hp <= 35.0:
        e.runter = True  # rueckwaerts, weiterschiessen
        return e
    if gegner.typ in ENDGEGNER:
        # Boss-Duell: Distanz ~6-8 Zellen halten und aus der Ferne beschiessen
        # (seitliches Ausweichen), sonst wuerde der langsame Boss die HP aufsaugen.
        e.aktion2 = True  # Geschossen seitlich davonrennen
        if dist < 6.0:
            e.runter = True
        z["strafe"] = z.get("strafe", 0.0) - DT
        if z["strafe"] <= 0.0:
            z["strafe"] = 0.8
            z["strafe_dir"] = -z.get("strafe_dir", 1)
        if z.get("strafe_dir", 1) > 0:
            e.rechts = True
        else:
            e.links = True
        return e
    e.aktion2 = True  # Doom: im Kampf seitwaerts rennen
    if (int(spiel.pos[0]), int(spiel.pos[1])) in spiel._feld_teile("quetscher"):
        z["strafe"] = 0.4  # unter einer Presse nicht umkehren, sondern hinaus
        e.rechts, e.links = z.get("strafe_dir", 1) > 0, z.get("strafe_dir", 1) <= 0
        return e
    if dist > 6.5:
        e.hoch = True
    elif dist < 2.0:
        e.runter = True
    else:
        z["strafe"] = z.get("strafe", 0.0) - DT
        if z["strafe"] <= 0.0:
            z["strafe_dir"] = -z.get("strafe_dir", 1)
            z["strafe"] = 0.8
        if z.get("strafe_dir", 1) > 0:
            e.rechts = True
        else:
            e.links = True
    return e


def _um_kisten(spiel, z, e):
    """Im Kampf nicht gegen ein festes Dekostueck rennen: seitlich umkehren, vor und zurueck zur Seite ausweichen."""
    def versperrt(dx, dy):
        x, y = spiel.pos[0] + dx * 0.5, spiel.pos[1] + dy * 0.5
        return any(math.dist(k, (x, y)) < 0.5 for k in spiel.kloetze)
    c, s = math.cos(spiel.winkel), math.sin(spiel.winkel)
    if e.runter and versperrt(-c, -s) or e.hoch and versperrt(c, s):
        e.runter = e.hoch = False
        e.rechts, e.links = z.get("strafe_dir", 1) > 0, z.get("strafe_dir", 1) <= 0
    if e.rechts and versperrt(-s, c) or e.links and versperrt(s, -c):
        e.rechts, e.links = e.links, e.rechts
        z["strafe_dir"], z["strafe"] = 1 if e.rechts else -1, 0.8


def _kampf(spiel, z, e, gegner, dist):
    """Kampf-Modus mit Stuck-Erkennung (R26): Strafe/Annaeherung kann an
    Deckung oder Waenden blockieren (NG+-Etage 8: Jitter gegen Wand ohne
    Ausweg). Dieselbe Mechanik wie im Lauf-Modus: bei Stillstand mit
    Bewegungsabsicht kurz rueckwaerts + drehen, Pfad verwerfen, weiterkaempfen."""
    e = _kampf_eingabe(spiel, z, e, gegner, dist)
    _um_kisten(spiel, z, e)
    _stuck_aktiv(spiel, z, e, e.hoch or e.runter or e.rechts or e.links)
    if z.get("ausweg", 0.0) > 0.0:
        return _ausweg_eingabe(z, e)
    return e


def _ziel(spiel):
    """Zielzelle (x, y) der Pfadsuche: Heilpack < Schluessel < nahe Waffe < Tuer < Treppe < Munition < Boss.

    Blacklist: Ziele ohne Pfad (z. B. hinter verschlossener Tuer) werden 12 s gemieden,
    damit der Autopilot nicht ewig auf der Stelle dreht."""
    g = spiel.gitter
    z = spiel._auto
    black = z.get("bl_ziel") if spiel.zeit - z.get("bl_zeit", -99.0) <= 12.0 else None

    def _frei(p):
        return black is None or p != black

    def _erreichbar(x, y):
        """R17: Nur Ziele zaehlen, fuer die es einen echten Pfad gibt. Waffen/Munition
        in versiegelten Geheim-Nischen haben keinen Pfad - ohne diesen Filter laeuft
        der Autopilot ewig auf ihre Zelle zu (K6/K8-Stillstand am Nischeneingang)."""
        return karte.bfs_pfad(g, (int(spiel.pos[0]), int(spiel.pos[1])), (int(x), int(y)),
                              spiel.schluessel > 0, False) is not None

    heile = [(x, y) for (x, y, a) in spiel.items if a == "heil" and _frei((x, y))]
    schluessel = [(x, y) for (x, y, a) in spiel.items if a == "schluessel" and _frei((x, y))]
    # R21: Munita-Kisten beider Typen sammeln (muni_s/muni_z; Legacy "muni")
    muni = [(x, y, a) for (x, y, a) in spiel.items if a in ("muni", "muni_z", "muni_s") and _frei((x, y))
            and spiel._braucht(a)]  # volle Vorraete bleiben liegen: sonst kreist er ewig ueber der Kiste
    if spiel.hp <= 45.0 and heile:
        heile = [p for p in heile if _erreichbar(p[0], p[1])]
        if heile:
            hx, hy = min(heile, key=lambda p: _abstand(spiel, p[0], p[1]))
            return (int(hx), int(hy))
    if spiel.etage >= karte.EPISODE2:  # Panzerung und Raketen in der Naehe nimmt jeder mit
        platten = [(int(x), int(y)) for x, y, a in spiel.items if _frei((int(x), int(y)))
                   and (a == "ruestung_blau" and spiel.ruestung_klasse < 2 or a.startswith("ruestung_") and spiel.ruestung < 40
                        or a == "muni_k" and "rakete" in spiel.waffen and spiel._raketen < 10)
                   and _abstand(spiel, x, y) < 9.0]
        platten = [p for p in platten if 0 < len(karte.bfs_pfad(g, (int(spiel.pos[0]), int(spiel.pos[1])), p, spiel.schluessel > 0, False,
                                                               spiel._gesperrt()) or ()) < 12]
        if platten:
            return min(platten, key=lambda p: _abstand(spiel, *p))
    if spiel.schluessel == 0 and schluessel:
        kx, ky = min(schluessel, key=lambda p: _abstand(spiel, p[0], p[1]))
        if spiel.etage >= karte.EPISODE2 and not _erreichbar(kx, ky):  # Kette: erst der farbige Schluessel, dann vor seine Tuer
            umweg = [(int(x), int(y)) for x, y, a in spiel.items if a.startswith("schluessel_")]
            umweg += [z for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE)
                      if karte.FARBTUER.get(g[y][x]) in spiel.farbschluessel for z in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))]
            for zelle in umweg:
                if _erreichbar(*zelle):
                    return zelle
        return (int(kx), int(ky))
    if spiel._zellen <= 30 and muni:
        muni = [p for p in muni if _erreichbar(p[0], p[1])]
        # R21: Kisten passend zum Typ der aktiven Waffe bevorzugen
        typ = MUNI_TYP.get(WAFFEN[spiel.waffe_idx]["id"])
        wunsch = {"schrote": "muni_s", "plasma": "muni_p", "rail": "muni_r"}.get(typ, "muni_z")
        passend = [p for p in muni if p[2] in (wunsch, "muni")]
        if passend:
            muni = passend
        if muni:
            # R21-Items sind 3-Tupel (x, y, art) - nicht als 2-Werte entpacken
            mz = min(muni, key=lambda p: _abstand(spiel, p[0], p[1]))
            return (int(mz[0]), int(mz[1]))
    # Noch nicht besessene Waffen-Pickups in Laufnaehe einsammeln (Schritt 20).
    # Hysterese: einmal angepeilt, wird das Ziel bis 7,5 Zellen festgehalten;
    # neue Ziele nur unter 5 Zellen - sonst flackert das Ziel an der Grenze
    # und der Autopilot tanzt ewig an der Schwelle (K8-Falle).
    waffe_v = [(x, y, a) for (x, y, a) in spiel.items
               if a.startswith("waffe_") and a[6:] not in spiel.waffen and _frei((x, y))]
    waffe_v = [p for p in waffe_v if _erreichbar(p[0], p[1])]  # R17: versiegelte Nische aussortieren
    wz = z.get("waffe_ziel")
    if wz is not None and wz not in waffe_v:
        wz = None
    if wz is None:
        # R30: Ohne Munition zaehlen JEDE erreichbare Waffe als Ziel — die
        # Kettensaege (unendlicher Pool) ist der Notausgang, wenn der Autopilot
        # beim Boss in die Enge getrieben wird und keine Muni-Kisten mehr liegen.
        if _faehig(spiel):
            zelle = (int(spiel.pos[0]), int(spiel.pos[1]))
            nah = [p for p in waffe_v if _abstand(spiel, p[0], p[1]) < 7.0 and len(karte.bfs_pfad(
                g, zelle, (int(p[0]), int(p[1])), spiel.schluessel > 0, False) or ()) < 20]  # Weg, nicht Luftlinie
        else:
            nah = waffe_v
        if nah:
            wz = min(nah, key=lambda p: _abstand(spiel, p[0], p[1]))
    if wz is not None:
        z["waffe_ziel"] = wz
        return (int(wz[0]), int(wz[1]))
    z.pop("waffe_ziel", None)
    tueren = [(x, y) for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE) if g[y][x] == karte.TUER and _frei((x, y))]
    if tueren:
        return min(tueren, key=lambda p: _abstand(spiel, p[0], p[1]))
    # R25: Treppe hoch nur bis zur vorletzten Etage DES AKTUELLEN Durchgangs
    # (normal 6, NG+ 8 - normal damit bit-identisch zu alt: etage < len(KARTEN)-1).
    # Kreuzfeuer: solange ein Riegel zu ist, erst die Art jagen, die ihn oeffnet
    beute = next((typ for typ, zellen in spiel._feld_teile("tod_oeffnet") if g[zellen[0][1]][zellen[0][0]] == karte.WAND), None)
    if beute is None and (spiel.etage < spiel.etagen_gesamt - 1 or spiel.etage in karte.GEHEIM_VON):
        treppen = [(x, y) for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE) if g[y][x] == karte.HOCH and _frei((x, y))]
        if treppen:
            return min(treppen, key=lambda p: _abstand(spiel, p[0], p[1]))
    lebende = [gp for gp in spiel.gegner if gp.hp > 0 and beute in (None, gp.typ)]
    if lebende:
        boss = [gp for gp in lebende if gp.typ in ENDGEGNER]
        ziel_g = (boss or lebende)[0]
        # R26: Ziel-Hysterese fuer wandernde Gegner. Die Live-Zelle aendert
        # sich waehrend der Verfolgung fast jeden Schritt; ohne Hysterese
        # wird der BFS-Pfad pro Schritt neu aufgebaut und der erste Wegpunkt
        # pendelt zwischen zwei Zellen (NG+-Stillstand Etage 8: Jitter
        # statt Marsch). Alte Zelle behalten, solange derselbe Gegner
        # (Objekt-Identitaet) lebt und sich unter 2 Zellen von ihr entfernt
        # haelt - der Pfad bleibt stabil, bis der Gegner wirklich ausgewichen.
        gz = z.get("gegner_ziel")
        gx, gy = int(ziel_g.x), int(ziel_g.y)
        if gz is not None and gz[0] is ziel_g and (gz[1][0] - gx) ** 2 + (gz[1][1] - gy) ** 2 < 4 \
                and (int(spiel.pos[0]), int(spiel.pos[1])) != gz[1]:  # schon dort: neu anpeilen
            return gz[1]
        z["gegner_ziel"] = (ziel_g, (gx, gy))
        return (gx, gy)
    return None


def _raeume_fass(spiel, z, dist):
    """Karte voller Sprengfaesser: das naechste sichtbare aus der Ferne sprengen, bevor es ein Gegner tut.
    Eingabe oder None. Im Turm (hoechstens 6 Faesser) ohne Wirkung."""
    if len(spiel.faesser) <= (0 if spiel.etage >= karte.EPISODE2 else 6):
        return None
    muehe = z.setdefault("fass_muehe", {})  # Fass -> Sekunden; hinter einem Tuerrahmen trifft man es nie
    nah = [(_abstand(spiel, x, y), x, y) for x, y in spiel.faesser if muehe.get((x, y), 0.0) < 4.0]
    nah = [f for f in nah if f[0] < 7.0 and karte.linie_frei(spiel.gitter, spiel.pos, f[1:])]
    if not nah or min(nah)[0] > dist or spiel._muni_von("pistole") < 1:
        return None
    d, x, y = min(nah)
    muehe[(x, y)] = muehe.get((x, y), 0.0) + DT
    e = Eingabe()
    if WAFFEN[spiel.waffe_idx]["id"] not in ("pistole", "mg"):
        e.waffe = WAFFEN_INDEX["pistole"]
    elif d > 2.4 and abs(_dreh_e(spiel, x, y, e, 0.03)) < 0.15 / d:
        e.aktion = True
    if d <= 2.4:  # erst Abstand gewinnen
        _dreh_e(spiel, x, y, e)
        e.runter = e.aktion2 = True
    return e


def _spiel(spiel, z):
    e = Eingabe()
    gegner, dist = _sichtbarer_gegner(spiel)
    fass = _raeume_fass(spiel, z, dist)
    if fass is not None:
        _stuck_aktiv(spiel, z, fass, fass.runter)
        return _ausweg_eingabe(z, fass) if z.get("ausweg", 0.0) > 0.0 else fass
    # Verletzt und kein Gegner in Nahkampfreichweite: erst zum Heilpackenueben,
    # dann weiterkaempfen (sonst zieht sich der Autopilot im Bossduell leer).
    zu = z.setdefault("heil_zu", {})  # Paket hinter verschlossener Tuer -> Zeitpunkt des Fehlversuchs
    heile = [(x, y) for (x, y, a) in spiel.items if a == "heil" and spiel.zeit - zu.get((x, y), -99.0) > 12.0]
    # Boss sichtbar -> NICHT zum Heilpackenueben laufen: der Lauf unter Boss-Beschuss
    # kostet mehr HP als das Pack bringt, und der Boss bleibt ungeschlagen.
    boss_sichtbar = gegner is not None and gegner.typ in ENDGEGNER
    if spiel.hp <= 60.0 and heile and not boss_sichtbar and (gegner is None or dist > 3.0):
        hx, hy = min(heile, key=lambda p: _abstand(spiel, p[0], p[1]))
        ziel_h = (int(hx), int(hy))
        weg = _wegpunkt(spiel, z, ziel_h, spiel.schluessel > 0)
        if weg is None and (int(spiel.pos[0]), int(spiel.pos[1])) == ziel_h:
            weg = (hx, hy)  # Zielzellmitte: Pack direkt aufsammeln
        if weg is None:
            zu[(hx, hy)] = spiel.zeit
            return e
        da = _dreh_e(spiel, weg[0], weg[1], e)
        if abs(da) < 0.9:
            e.hoch = True
        _stuck_aktiv(spiel, z, e, True)
        if z.get("ausweg", 0.0) > 0.0:
            return _ausweg_eingabe(z, e)
        return e
    # R26: Munitions-Bremse - wenn keine Waffe schiessen kann (alle Pools
    # unter den Kosten), Kampf-Modus verlassen und per _ziel zur naechsten
    # Muni-Kiste laufen. Sonst strafet der Autopilot mit leeren Haenden ewig
    # gegen Gegner, die nicht weggehen (NG+-Standoff Etage 8: 1 Schrote,
    # Rakete kostet 3, Kampf-Modus liess die erreichbare Kiste nie an).
    if gegner is not None and _faehig(spiel):
        return _kampf(spiel, z, e, gegner, dist)
    if spiel.etage >= karte.EPISODE2 and gegner is not None and dist < 1.6:
        _dreh_e(spiel, gegner.x, gegner.y, e)  # alles leer und jemand steht im Weg: Faust
        e.hoch = e.aktion = True
        return e
    if z.get("ausweg", 0.0) > 0.0:
        return _ausweg_eingabe(z, e)
    ziel = _ziel(spiel)
    if ziel is None:
        e.drehe_rechts = True
        return e
    weg = _wegpunkt(spiel, z, ziel, spiel.schluessel > 0)
    if weg is None:
        # Pfad abgearbeitet, aber Spieler noch in der Zielzelle (z. B. Item am Zellenrand):
        # direkt auf die Zellmitte zugehen, sonst dreht der Autopilot ewig.
        if (int(spiel.pos[0]), int(spiel.pos[1])) == ziel:
            da = _dreh_e(spiel, ziel[0] + 0.5, ziel[1] + 0.5, e)
            if abs(da) < 0.9:
                e.hoch = True
            return e
        # Kein Pfad zum Ziel (z. B. verschlossene Tuer dazwischen): Ziel blacklisten,
        # damit die Pfadsuche ein anderes Ziel waehlt (kein Endlos-Drehen).
        z["bl_ziel"], z["bl_zeit"] = ziel, spiel.zeit
        e.drehe_rechts = True
        return e
    da = _dreh_e(spiel, weg[0], weg[1], e)
    laufen = abs(da) < 0.9
    if laufen:
        e.hoch = True
        e.aktion2 = abs(da) < 0.5  # auf geraden Strecken rennen
    _stuck_aktiv(spiel, z, e, laufen)
    if z.get("ausweg", 0.0) > 0.0:
        return _ausweg_eingabe(z, e)
    return e


def _schaden(spiel, z):
    """Modus 'schaden': auf den naechsten Gegner zulaufen, niemals schiessen."""
    e = Eingabe()
    lebende = [g for g in spiel.gegner if g.hp > 0]
    if not lebende:
        e.drehe_rechts = True
        return e
    g = min(lebende, key=lambda gp: _abstand(spiel, gp.x, gp.y))
    if _abstand(spiel, g.x, g.y) <= 3.0:
        return e  # warten und einstecken
    weg = _wegpunkt(spiel, z, (int(g.x), int(g.y)), False)
    if weg is None:
        da = _dreh_e(spiel, g.x, g.y, e)
        if abs(da) < 0.9:
            e.hoch = True
        return e
    da = _dreh_e(spiel, weg[0], weg[1], e)
    if abs(da) < 0.9:
        e.hoch = True
    return e


def _tuer(spiel, z):
    """Modus 'tuer': zur naechsten geschlossenen Tuer laufen, nie oeffnen; Selbstverteidigung erlaubt."""
    gegner, dist = _sichtbarer_gegner(spiel)
    if gegner is not None:
        return _kampf(spiel, z, Eingabe(), gegner, dist)  # sonst stirbt er auf dem Weg zur Tuer
    e = Eingabe()
    g = spiel.gitter
    tueren = [(x, y) for y in range(karte.KARTE_HOEHE) for x in range(karte.KARTE_BREITE) if g[y][x] == karte.TUER]
    if not tueren:
        e.drehe_rechts = True
        return e
    tuer = min(tueren, key=lambda t: _abstand(spiel, t[0] + 0.5, t[1] + 0.5))
    if z.get("tuer_ziel") != tuer:
        neben = None
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = tuer[0] + dx, tuer[1] + dy
            if 0 <= nx < karte.KARTE_BREITE and 0 <= ny < karte.KARTE_HOEHE and g[ny][nx] == karte.LEER:
                if karte.bfs_pfad(g, (int(spiel.pos[0]), int(spiel.pos[1])), (nx, ny), False) is not None:
                    neben = (nx, ny)
                    break
        z["tuer_ziel"], z["tuer_neben"] = tuer, neben
    neben = z.get("tuer_neben")
    if neben is None:
        return e
    weg = _wegpunkt(spiel, z, neben, False)
    if weg is not None:
        da = _dreh_e(spiel, weg[0], weg[1], e)
        if abs(da) < 0.9:
            e.hoch = True
        return e
    _dreh_e(spiel, tuer[0] + 0.5, tuer[1] + 0.5, e)
    e.hoch = True  # gegen die Tuer druecken (Abstand bleibt >= ~0.78)
    return e