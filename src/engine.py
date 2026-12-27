"""Raycasting-Renderer fuer Robofight (Lode-DDA-Verfahren, Formeln in REFERENZ.md).

Interne Aufloesung 480x270 (Step 16b), hochskaliert auf das Spielfenster; F1/F2 schalten
auf Retro 320x180 zurueck (Performance/Look). Doom-Look:
dunkel-ruessige Optik, texturierte Waende (siehe texturen.py, vorgerenderte Fog-Stufen Richtung
Schwarz), texturierte Boeden und Decken via Banding-Casting (Step 13: pro gespiegeltem Band
Weltkoordinaten pro Spalte, Fog via bytes.translate, Zeilen-Replikation in C), Fake-Licht
(Step 14: Lichtgitter mit Lichtpfuetzen unter Deckenlampen, warm aufgehellte Waende,
flackernde Lampen mit Lichtkegel), rote Laser-Tracer als 3-lagiger Glow,
Treffer-/Blut-/Explosions-Partikel, permanente dunkle Vignette.
Effekte (Laser, Funken, Blut) werden auf ein SRCALPHA-Overlay gezeichnet und mitueber den
Puffer skaliert -> pixeliger Retro-Glow.
Oeffentliche Helfer: cast() (ein Strahl per DDA) und zeichne() (komplettes Weltbild).
"""
import math
import random
from array import array
from operator import itemgetter

import pygame

from src import atmosphaere, karte, licht, texturen

BREITE, HOEHE = 480, 270  # Step 16b: Scharf-Standard; F1/F2 schalten auf Retro/Scharf um
FORMAT = 16 / 9  # Seitenverhaeltnis des Bildschirms
AUFLOESUNGEN = {"retro": (320, 180), "scharf": (480, 270), "hoch": (640, 360), "max": (960, 540)}
FOV_K = 0.66
FOG_END = 13.0        # wie Wand-Fog (texturen.wand: dist/13) — ab hier nur noch Nebel
DECKE_DUNKEL = 1.0    # Decke global abdimmen (ueber Screenshots abgestimmt)
_DEKO_PAD = 32        # Padding des Deko-Gitters (Bands casten nur mit d < FOG_END)
_MAX_STRITT = 64
_BANDEN = 4

_gewaehlt = AUFLOESUNGEN["scharf"]
_puffer = None
_overlay = None
_vignette = None
_auge = 0.5        # Augenhoehe dieses Bildes (Welt), 0.5 = eben
_gitter = None     # Gitter dieses Bildes, liefert die Bodenhoehen
_verdeckt_oben = None  # je Spalte [(Distanz, oberste sichtbare Zeile)] hinter niedrigen Durchgaengen
_verdeckt = None   # je Spalte [(Distanz, unterste sichtbare Zeile)] hinter Stufenkanten
weiche_skalierung = False  # Step 24: F4 — smoothscale statt nearest-neighbor
_baender_cache = None
_deko_cache = {}
_fog_cache = {}


def setze_weiche_skalierung(anein):
    """F4-Toggle (Step 24): weiche (smoothscale) oder harte (nearest) Skalierung des
    Puffers aufs Spielfenster. Rein optisch; zur Laufzeit umschaltbar."""
    global weiche_skalierung
    weiche_skalierung = bool(anein)
    return weiche_skalierung


def setze_aufloesung(name):
    """Interne Aufloesung umschalten (Step 16b: F1=Retro, F2=Scharf; Step 21: F3=Hoch 640x360).
    Puffer/Baender-Caches werden geleert, damit sie in der neuen Groesse neu gebaut
    werden; Welt-/Licht-/Deko-Caches sind aufloesungsunabhaengig. True bei echter Änderung."""
    global _gewaehlt
    _gewaehlt = AUFLOESUNGEN[name]
    return _groesse_setzen()


def setze_format(breite, hoehe):
    """Weltbild an die Form der Zeichenflaeche anpassen: breiter zeigt mehr an den Seiten, hoeher mehr oben und unten."""
    global FORMAT, FOV_K
    if abs(breite / hoehe - FORMAT) > 0.001:
        FORMAT = breite / hoehe
        FOV_K = 0.66 * max(1.0, FORMAT / (16 / 9))
        _groesse_setzen()


def _groesse_setzen():
    global BREITE, HOEHE, _puffer, _overlay, _baender_cache
    b, h = _gewaehlt
    if abs(FORMAT - 16 / 9) > 0.001:  # gleich viele Bildpunkte wie in 16:9, sonst wuerde es auf dem Tablet langsamer
        b = round(math.sqrt(b * h * FORMAT) / _BLOCK) * _BLOCK
        h = round(b / FORMAT / 2) * 2
    if (b, h) == (BREITE, HOEHE):
        return False
    BREITE, HOEHE = b, h
    _puffer = _overlay = None
    _baender_cache = None
    return True


def boden_y(ty, x, y):
    """Bildzeile des Bodens an Weltpunkt (x, y) in Kameradistanz ty."""
    return HOEHE / 2 + (_auge - karte.hoehe(_gitter, x, y)) * HOEHE / ty


def _puffer_bieten():
    global _puffer
    if _puffer is None:
        _puffer = pygame.Surface((BREITE, HOEHE))
    return _puffer


def _overlay_bieten():
    global _overlay
    if _overlay is None:
        _overlay = pygame.Surface((BREITE, HOEHE), pygame.SRCALPHA)
    return _overlay


def _baender():
    """Baender fuer den Flaechen-Renderer (einmalig): Bodenzeilen y > Mitte, adaptiv dichter
    am Horizont (dort sind Banding-Artefakte am staerksten). Rueckgabe: [(y0, y1, d)] mit
    d = repraesentative senkrechte Distanz (geclamped auf 14)."""
    global _baender_cache
    if _baender_cache is None:
        n = 48
        rows = HOEHE - (int(HOEHE / 2) + 1)
        ys = [int(HOEHE / 2) + 1 + round(rows * (i / n) ** 1.25) for i in range(n + 1)]
        _baender_cache = []
        for i in range(n):
            y0, y1 = ys[i], ys[i + 1]
            if y1 <= y0:
                continue
            ym = (y0 + y1) // 2
            d = min(14.0, (HOEHE / 2) / (ym - HOEHE / 2))
            _baender_cache.append((y0, y1, d))
    return _baender_cache


def _deko(etage):
    """Deko-Gitter pro Etage (nur Optik, Step 13): kombinierte Familien-IDs
    (Boden-Familie*4 + Decken-Familie) in einem gepaddeten Gitter — der Renderer
    braucht so keine Grenzen-Checks. Lampenzellen (x%4==1, y%4==1, frei) bekommen
    den Leuchtkoerper als Deckenfamilie (direkt unter der Deckenlampe)."""
    gitter = _deko_cache.get(etage)
    if gitter is not None:
        return gitter
    g = karte.KARTEN[etage]["gitter"]
    kh, kb = karte.KARTE_HOEHE, karte.KARTE_BREITE
    pad = _DEKO_PAD
    gitter = []
    for y in range(kh + 2 * pad):
        zy = min(max(y - pad, 0), kh - 1)
        zeile = []
        for x in range(kb + 2 * pad):
            zx = min(max(x - pad, 0), kb - 1)
            if g[zy][zx] != karte.LEER:
                zeile.append(0)  # unter festen Zellen ist nie Flaeche sichtbar
                continue
            # Step 31: Boden-Familie = Wand-Familie der Zelle (wand_variant) —
            # der Boden passt zu den umgebenden Waenden.
            erde = karte.hallen(etage).get((zx, zy)) == karte.HIMMEL_HOCH and g.hoehen.get((zx, zy), 0.0) <= 0.0
            fb = 6 if erde else texturen.wand_variant(zx, zy, etage)
            if zx % 4 == 1 and zy % 4 == 1:
                fc = 2  # Leuchtkoerper unter der Deckenlampe
            elif (zx * 31 + zy * 57 + etage * 113) % 100 < 22:
                fc = 1  # Rohr-Deckenfeld
            elif (zx * 17 + zy * 29 + etage * 53) % 100 < 18:
                fc = 3  # R39: flackerndes Tech-Panel (animiert, Frame nach Zeit)
            else:
                fc = 0
            zeile.append(fb * 4 + fc)
        gitter.append(zeile)
    for x, y, art in karte.KARTEN[etage]["gefahren"]:  # Familie 4/5: Saeure/Lava, animiert
        gitter[y + pad][x + pad] = (4 if art == "saeure" else 5) * 4 + gitter[y + pad][x + pad] % 4
    _deko_cache[etage] = gitter
    return gitter


def _fog_tabelle(faktor):
    """256-Byte-Umrechnungstabelle: Kanalwert * faktor >> 8 (C-Speed per bytes.translate)."""
    t = _fog_cache.get(faktor)
    if t is None:
        t = _fog_cache[faktor] = bytes(((v * faktor) >> 8) for v in range(256))
    return t


def _boden_texturen(spiel):
    """Boden je Familie und Lichtstufe. Familie 3 ist unbelegt, 4/5 sind animierte Saeure/Lava, 6 ist Erde;
    ohne Gefahren (Boss-Rush) werden sie zu normalem Boden.
    R39 (Umwelt-Animationen): Frame waehlt die Engine per Zeit (pro Etage phasen-
    verschoben); in Werkstatt-/Boss-Themen wogt die Metall-Familie als Hitzeschoimmer."""
    hell_b, _ = texturen.flaichen_skaliert()
    frame = (int(spiel.zeit * 3.0) + spiel.etage) % 4   # R39: Etage = Phasenverschiebung
    basis = (list(hell_b) + hell_b[:1] * 4)[:4]
    if karte.thema(spiel.etage)["name"] in ("werkstattorange", "bossarena_rotstich"):
        stufen = [min(2, lv * 3 // licht.LEVELS) for lv in range(licht.LEVELS)]
        basis[1] = [texturen.woge_metall(frame, st) for st in stufen]  # R39: wogendes Metall
    return basis + [
        [texturen.fluessigkeit(art, frame)] * licht.LEVELS if spiel.gefahren else hell_b[0]
        for art in ("saeure", "gluehend")] + [hell_b[4 + (spiel.etage >= karte.EPISODE2) + (spiel.etage >= karte.EPISODE3)]]


def _decke_texturen(spiel):
    """Decke je Familie und Lichtstufe + R39: Familie 3 = flackerndes Tech-Panel
    (animiert, Frame nach Zeit — gleicher Takt wie der Boden)."""
    _, hell_d = texturen.flaichen_skaliert()
    frame = (int(spiel.zeit * 3.0) + spiel.etage) % 4
    return list(hell_d) + [[texturen.tech_flacker(frame)] * licht.LEVELS]


_punkte_cache = {}


def _punkte(t, stufe):
    """RGB-Textur als Feld aus 32-Bit-Punkten: ein Nachschlag je Punkt statt einer 3-Byte-Scheibe."""
    e = _punkte_cache.get((id(t), stufe))
    if e is None or e[0] is not t:
        bild, n = pygame.image.frombuffer(t, (512, 512), "RGB"), 512 >> stufe
        if stufe:
            bild = pygame.transform.smoothscale(bild, (n, n))
        e = _punkte_cache[id(t), stufe] = t, array("I", pygame.image.tobytes(bild, "RGBX"))
    return e[1]


def _stufe(d):
    """Verkleinerungsstufe der Bodentextur: In der Ferne liegen viele Texel in einem Bildpunkt und wuerden flimmern."""
    return min(5, max(0, int(math.log2(max(1.0, d * 1024 * FOV_K / BREITE * 2)))))


def _sichtspalten(zbuf, baender, abstand, c0, anzahl):
    """Je Band die halben Spalten (von, bis, ab c0 gezaehlt), in denen eine Flaeche in diesem Abstand zum Auge nicht ganz hinter
    Waenden liegt. Zwei Spalten Rand, weil die Zeilen danach weich verdoppelt werden."""
    if zbuf is None:
        return [(0, anzahl)] * len(baender)
    links, rechts, spannen = c0 * 2, min(BREITE, (c0 + anzahl) * 2) - 1, []
    for _, y1, _ in reversed(baender):  # von nah nach fern wird der sichtbare Teil nur schmaler
        nah = abstand * HOEHE / (y1 + 1 - HOEHE / 2)
        while links <= rechts and zbuf[links] < nah:
            links += 1
        while links <= rechts and zbuf[rechts] < nah:
            rechts -= 1
        spannen.append((max(0, links // 2 - 2 - c0), min(anzahl, rechts // 2 + 3 - c0)) if links <= rechts else (0, 0))
    return spannen[::-1]


def _abschnitte(wx, wy, b, dd, anzahl, stufe, ab=0):
    """Texturstrahl ueber die Bildbreite: (Texelnummern aller Spalten, [(von, bis, Zelle x, Zelle y)]).
    Festkomma mit 20 Nachkommabits, damit ganze Zellabschnitte auf einmal nachgeschlagen werden koennen."""
    sx, sy = int(b * 1048576.0), int(dd * 1048576.0)
    x, y = int(wx * 1048576.0) + ab * sx, int(wy * 1048576.0) + ab * sy
    zeile, spalte = 2 + 2 * stufe, 11 + stufe
    maske_v, maske_u = (512 >> stufe) - 1 << 9 - stufe, (512 >> stufe) - 1
    if sx and sy:
        texel = [(v >> zeile & maske_v) | (u >> spalte & maske_u) for u, v in zip(range(x, x + sx * anzahl, sx), range(y, y + sy * anzahl, sy))]
    else:
        texel = [(y + i * sy >> zeile & maske_v) | (x + i * sx >> spalte & maske_u) for i in range(anzahl)]
    teile, i = [], 0
    while i < anzahl:
        u, v = x + i * sx, y + i * sy
        zx, zy = u >> 20, v >> 20
        n = anzahl - i
        if sx:
            n = min(n, ((zx + 1 << 20) - u + sx - 1) // sx if sx > 0 else (u - (zx << 20)) // -sx + 1)
        if sy:
            n = min(n, ((zy + 1 << 20) - v + sy - 1) // sy if sy > 0 else (v - (zy << 20)) // -sy + 1)
        teile.append((i, i + n, zx, zy))
        i += n
    return texel, teile


def _holen(texel, von, bis, textur, stufe):
    """Punkte texel[von:bis] der Textur als Tupel; itemgetter schlaegt sie in C nach."""
    punkte = _punkte(textur, stufe)
    return itemgetter(*texel[von:bis])(punkte) if bis - von > 1 else (punkte[texel[von]],)



def _ebene(spiel, abstand, ab, bis, decke=False, links=0, rechts=None, zbuf=None):
    """Waagerechte Flaeche in senkrechtem Abstand zum Auge, Zeilen ab..bis (als Boden gerechnet),
    nur Spalten links..rechts. Wie _fuss_decke, aber fuer beliebige Hoehen; Rueckgabe (Surface, erste Zeile)."""
    px, py = spiel.pos
    dx, dy = math.cos(spiel.winkel), math.sin(spiel.winkel)
    plane_x, plane_y = -dy * FOV_K, dx * FOV_K
    tex = _decke_texturen(spiel) if decke else _boden_texturen(spiel)
    deko, lg, pad = _deko(spiel.etage), licht.gitter(spiel.etage), _DEKO_PAD
    halb, mitte = BREITE // 2, HOEHE / 2
    hg = _himmel(spiel) if decke else None
    c0 = links // 2
    anzahl = (halb if rechts is None else rechts // 2 + 1) - c0
    baender = [b for b in _baender() if b[1] > ab and b[0] < bis]
    start, ende = baender[0][0], baender[-1][1]
    out = bytearray()
    nebel = bytes((*atmosphaere.nebel(spiel.etage), 255)) * anzahl
    for (y0, y1, _), (l, r) in zip(baender, _sichtspalten(zbuf, baender, abstand, c0, anzahl)):
        if l >= r:
            out += bytes(anzahl * 4 * (y1 - y0))
            continue
        d = abstand * HOEHE / ((y0 + y1) // 2 - mitte)
        if d >= FOG_END:
            out += nebel * (y1 - y0)
            continue
        b, dd = d * plane_x * 2.0 / halb, d * plane_y * 2.0 / halb
        texel, teile = _abschnitte(px + d * (dx - plane_x) + c0 * b, py + d * (dy - plane_y) + c0 * dd, b, dd, r - l, _stufe(d), l)
        punkte = []
        if hg:
            ym = (y0 + y1) // 2
            himmel = _himmel_zeile(spiel, HOEHE - 1 - ym, max(0, int(255 * (1.0 - min(1.0, d / FOG_END) * 0.85))))
        for von, bis_, zx, zy in teile:
            if hg and hg[zy + pad][zx + pad]:
                punkte += himmel[c0 + l + von:c0 + l + bis_]
            else:
                v = deko[zy + pad][zx + pad]
                punkte += _holen(texel, von, bis_, tex[v & 3 if decke else v >> 2][lg[zy + pad][zx + pad]], _stufe(d))
        reihe, davor, danach = array("I", punkte).tobytes(), bytes(l * 4), bytes((anzahl - r) * 4)
        for y in range(y0, y1):
            f = max(0, int(255 * (1.0 - min(1.0, abstand * HOEHE / (y + 0.5 - mitte) / FOG_END) * 0.85)))
            out += davor + reihe.translate(_fog_tabelle(f)) + danach
    bild = pygame.image.frombytes(bytes(out), (anzahl, ende - start), "RGBX")
    return pygame.transform.smoothscale(bild, (anzahl * 2, ende - start)), start


def _fuss_decke(spiel, zbuf=None):
    """Boden + Decke als ein RGB-Surface (Step 13+14): pro gespiegeltem Band werden die
    Weltkoordinaten pro Spalte inkrementell gerechnet, Texel ueber das Deko-Gitter
    ausgesucht, Lichtstufe aus dem Lichtgitter (Step 14: helle Texel-Varianten unter
    Lampen), Fog via bytes.translate und Zeilen per bytes*n in C repliziert."""
    px, py = spiel.pos
    dx, dy = math.cos(spiel.winkel), math.sin(spiel.winkel)
    plane_x, plane_y = -dy * FOV_K, dx * FOV_K
    hell_b = _boden_texturen(spiel)
    hell_d = _decke_texturen(spiel)  # R39: inkl. flackernder Tech-Panels
    halb = BREITE // 2  # jede zweite Spalte rechnen, scale() verdoppelt in C (senkrecht ist es eh groeber)
    deko = _deko(spiel.etage)
    lg = licht.gitter(spiel.etage)
    lpad = licht.PAD
    pad = _DEKO_PAD
    hg = _himmel(spiel)
    out = bytearray(halb * HOEHE * 4)
    nebel_band = bytes((*atmosphaere.nebel(spiel.etage), 255)) * halb  # Step 17: Farbthema pro Etage
    for (y0, y1, d), (l, r) in zip(_baender(), _sichtspalten(zbuf, _baender(), 0.5, 0, halb)):
        if l >= r:
            continue
        nf = y1 - y0
        off = y0 * halb * 4
        coff = (HOEHE - y0 - nf) * halb * 4
        if d >= FOG_END:
            blk = nebel_band * nf
            out[off:off + len(blk)] = blk
            out[coff:coff + len(blk)] = blk
            continue
        # Roh-Zeile ohne Fog bauen (Texel + Familien-Lookup pro Spalte).
        # Step 30: ALLE Baender sampeln die 512x512-Texturen bei skala 9 (2x feiner
        # als Schritt 29). Das Design bleibt in 256-Skala (nearest-2x); neue 512-native
        # Mikrodetails (Haarrisse/Speckle via texturen._mikro) fuellen das Raster.
        b = d * plane_x * 2.0 / halb
        dd = d * plane_y * 2.0 / halb
        stufe = _stufe(d)
        texel, teile = _abschnitte(px + d * (dx - plane_x), py + d * (dy - plane_y), b, dd, r - l, stufe, l)
        boden, decke = [], []
        if hg:
            himmel = _himmel_zeile(spiel, HOEHE - 1 - (y0 + y1) // 2, max(0, int(255 * (1.0 - min(1.0, d / FOG_END) * 0.85))))
        # Deko- und Lichtgitter haben gleiches Padding -> EIN Index pro Zelle;
        # je Zellabschnitt einmal nachschlagen und alle Punkte auf einmal holen.
        for von, bis, zx, zy in teile:
            v, lv = deko[zy + pad][zx + pad], lg[zy + pad][zx + pad]
            boden += _holen(texel, von, bis, hell_b[v >> 2][lv], stufe)
            decke += himmel[l + von:l + bis] if hg and hg[zy + pad][zx + pad] else _holen(texel, von, bis, hell_d[v & 3][lv], stufe)
        rowf, rowc = array("I", boden).tobytes(), array("I", decke).tobytes()
        # Fog PRO ZEILE (weicher Verlauf statt Band-Stufen) — translate laeuft in C,
        # also praktisch gratis; die Zeilen eines Bands unterscheiden sich nur im Fog.
        mitte = HOEHE / 2
        for y in range(y0, y1):
            f = max(0, int(255 * (1.0 - min(1.0, (HOEHE / 2) / (y + 0.5 - mitte) / FOG_END) * 0.85)))
            o = (y * halb + l) * 4
            out[o:o + len(rowf)] = rowf.translate(_fog_tabelle(f))
            oc = ((HOEHE - 1 - y) * halb + l) * 4
            out[oc:oc + len(rowc)] = rowc.translate(_fog_tabelle(max(0, int(f * DECKE_DUNKEL))))
    return pygame.transform.smoothscale(pygame.image.frombytes(bytes(out), (halb, HOEHE), "RGBX"), (BREITE, HOEHE))


_himmel_cache = {}


def _himmel(spiel):
    """Gepaddetes Gitter der offenen Zellen oder None (die Boss-Rush-Arena ist geschlossen)."""
    if getattr(spiel, "boss_rush", False):
        return None
    if spiel.etage not in _himmel_cache:
        rechtecke, pad = karte.KARTEN[spiel.etage]["himmel"], _DEKO_PAD
        _himmel_cache[spiel.etage] = [
            [any(x0 <= x - pad <= x1 and y0 <= y - pad <= y1 for x0, y0, x1, y1 in rechtecke)
             for x in range(karte.KARTE_BREITE + 2 * pad)]
            for y in range(karte.KARTE_HOEHE + 2 * pad)] if rechtecke else None
    return _himmel_cache[spiel.etage]


_himmel_bild = [None, b""]


def _himmel_zeile(spiel, y, f):
    """Himmel hinter Bildzeile y, halbe Spaltenzahl. f = Nebelfaktor, der danach noch auf die Zeile
    wirkt und hier vorab herausgerechnet wird: Der Himmel liegt hinter jedem Nebel.
    shortcut: Blickwinkel linear statt per atan auf die Spalten verteilt; faellt nur an geraden Himmelsformen auf."""
    halb, oben = BREITE // 2, HOEHE // 2 + 1
    schluessel = (spiel.etage, spiel.winkel, halb, oben)
    if _himmel_bild[0] != schluessel:
        breit = int(math.atan(FOV_K) / math.pi * texturen.HIMMEL_B)
        x = int(spiel.winkel / (2.0 * math.pi) * texturen.HIMMEL_B - breit / 2) % texturen.HIMMEL_B
        teil = texturen.himmel(spiel.etage).subsurface((x, 0, breit, texturen.HIMMEL_H))
        _himmel_bild[:] = schluessel, pygame.image.tobytes(pygame.transform.smoothscale(teil, (halb, oben)), "RGBX")
    if f not in _HIMMEL_HELL:
        _HIMMEL_HELL[f] = bytes(min(255, v * 255 // max(1, f)) for v in range(256))
    a = min(oben - 1, max(0, y)) * halb * 4
    return array("I", _himmel_bild[1][a:a + halb * 4].translate(_HIMMEL_HELL[f]))


_HIMMEL_HELL = {}


def _lampen(etage):
    """Lampen-Positionen (Step 14: in src/licht.py ausgelagert, gleiche Regel)."""
    return [(x, y) for (x, y, _, _) in licht.lampen(etage)]


def cast(gitter, px, py, rx, ry):
    """Ein Strahl per DDA. Rueckgabe (perp_distanz, seite, zelltyp, wall_x, (map_x, map_y));
    (1e30, 0, 0, 0.0, (0, 0)) wenn nichts getroffen."""
    map_x, map_y = int(px), int(py)
    delta_x = abs(1.0 / rx) if rx else 1e30
    delta_y = abs(1.0 / ry) if ry else 1e30
    if rx < 0:
        step_x, side_x = -1, (px - map_x) * delta_x
    else:
        step_x, side_x = 1, (map_x + 1 - px) * delta_x
    if ry < 0:
        step_y, side_y = -1, (py - map_y) * delta_y
    else:
        step_y, side_y = 1, (map_y + 1 - py) * delta_y
    seite = 0
    for _ in range(_MAX_STRITT):
        if side_x < side_y:
            side_x += delta_x
            map_x += step_x
            seite = 0
        else:
            side_y += delta_y
            map_y += step_y
            seite = 1
        if not (0 <= map_x < karte.KARTE_BREITE and 0 <= map_y < karte.KARTE_HOEHE):
            return 1e30, seite, karte.WAND, 0.0, (0, 0)
        zelle = gitter[map_y][map_x]
        if zelle in karte.SOLID:
            dist = (side_x - delta_x) if seite == 0 else (side_y - delta_y)
            dist = max(dist, 0.01)
            if seite == 0:
                wall_x = py + dist * ry
            else:
                wall_x = px + dist * rx
            wall_x -= math.floor(wall_x)
            return dist, seite, zelle, wall_x, (map_x, map_y)
    return 1e30, seite, 0, 0.0, (0, 0)


def _projektion(spiel, sx, sy):
    """Weltkoordinate -> (ty, tx) in Kamera-Raum (ty>0 = vorne)."""
    px, py = spiel.pos
    dx, dy = math.cos(spiel.winkel), math.sin(spiel.winkel)
    plane_x, plane_y = -dy * FOV_K, dx * FOV_K
    inv_det = 1.0 / (plane_x * dy - dx * plane_y)
    relx, rely = sx - px, sy - py
    ty = inv_det * (-plane_y * relx + plane_x * rely)
    tx = inv_det * (dy * relx - dx * rely)
    return ty, tx


def _schild_ring(surf, anteil):
    """R29: halbtransparenter Schild-Ring am Fuss des Tuermers — die Helligkeit
    folgt dem verbleibenden Schild (anteil 0..1). Rein visuell, kein Gameplay."""
    s = surf.copy()
    alpha = int(90 + 140 * max(0.0, min(1.0, anteil)))
    ring = pygame.Surface(s.get_size(), pygame.SRCALPHA)
    pygame.draw.ellipse(ring, (110, 170, 255, alpha), (8, 100, 80, 22), 3)
    pygame.draw.ellipse(ring, (190, 225, 255, alpha // 2), (12, 103, 72, 16), 2)
    s.blit(ring, (0, 0))
    return s


def _als_rakete(p, etage):
    """Ab Episode 2 verschiesst auch der Endgegner Raketen statt Glutkugeln (Doom: Cyberdemon)."""
    return p["art"] == "rakete" or p["art"] == "boss" and etage >= karte.EPISODE2


def zeichne(spiel, screen):
    """Komplettes Weltbild in den Puffer malen, auf das Spielfenster skalieren, Vignette drueber."""
    from src.gegner import FLIEGER, MUENDUNG, ansicht, feuer_sprite, gegner_sprite, item_glanz, item_sprite, laufbild, projektil_sprite, raketen_sprite, schmerz_sprite, seite, tarn_sprite, wund_sprite  # Vermeidet Zyklen
    global _auge, _gitter, _verdeckt, _verdeckt_oben
    setze_format(*screen.get_size())
    _gitter, _verdeckt, _verdeckt_oben = spiel.gitter, None, None
    # Unter der Decke bleiben: auf Podesten in flachen Raeumen duckt man sich.
    decke = _niedrig(spiel).get((int(spiel.pos[0]), int(spiel.pos[1])), 1.0)
    _auge = min(max(1.0, decke) - 0.08, 0.5 + getattr(spiel, "z_sicht", 0.0))
    licht.aktualisieren(spiel.etage, spiel.zeit)  # Flacker-Stufen (Step 14)
    varianten = texturen.lampe_varianten()
    # Step 22: Lade-Telegraf — Augen gluehen, wenn der Gegner kurz vor dem Schuss steht
    # (schuss_cd sinkt nur bei Sichtlinie; Reset nach Schuss -> klarer Trigger).
    sprites = []
    for g in spiel.gegner:
        if g.hp <= 0:
            continue
        if g.schmerz > 0.0 or spiel.zeit - g.treffer_zeit < 0.08:
            surf = schmerz_sprite(g.typ, laufbild(g, spiel.zeit), ansicht(g, *spiel.pos))
        else:
            if g.typ in MUENDUNG and spiel.zeit - g.feuer_zeit < 0.1:
                surf = feuer_sprite(g.typ, laufbild(g, spiel.zeit), ansicht(g, *spiel.pos), int(g.feuer_zeit * 60) % 4)
            else:
                surf = gegner_sprite(g.typ, laufbild(g, spiel.zeit), _holt_aus(g, spiel), ansicht(g, *spiel.pos))
            if g.hp * 2 < g.max_hp:
                surf = wund_sprite(surf, g.typ)
        if g.tarn and spiel.zeit - g.treffer_zeit >= 0.08:
            surf = tarn_sprite(surf, int(spiel.zeit * 9.0))
        if g.typ == "tuermer" and g.schild > 0:
            surf = _schild_ring(surf, g.schild / max(1, g.max_schild))
        sprites.append((g.x, g.y, surf, g.groesse, False, g.z - karte.hoehe(_gitter, g.x, g.y)
                        + (0.12 + 0.05 * math.sin(spiel.zeit * 2.2 + g.x) if g.typ in FLIEGER else 0.0)))
    # Wie in Doom liegen Gegenstaende am Boden, nur die Kugeln schweben (sin-Puls)
    sprites += [(x, y, item_sprite(art, item_glanz(art, spiel.zeit)), 0.45, False,
                 0.06 + 0.035 * math.sin(spiel.zeit * 2.6 + x * 3.1 + y * 5.7)
                 if art in ("seele", "mega", "unverwundbar", "unsichtbar") else 0.0)
                for (x, y, art) in spiel.items]
    # R20: Kadaver bleiben liegen (rein visuell; AI-Entfernung sofort) —
    # gestauchte, rotierte Billboards; pro Etage getaggt, Cap 24 in spiel.tote.
    tod_zeit = getattr(spiel, "tod_zeit", {})
    sprites += [_sterbe_sprite(cx, cy, typ, groesse, spiel.zeit - tod_zeit.get((cx, cy), -9.0))
                or _kadaver_sprite(cx, cy, typ, groesse, blick)
                for (et, cx, cy, typ, groesse, blick) in getattr(spiel, "tote", [])
                if et == spiel.etage]
    sprites += [(x, y, texturen.prop_sprite(art), texturen.PROP_GROESSEN[art], art == "haken")
                for (x, y, art) in spiel.deko]  # Step 16: Deko-Props
    # R16: Explosive Faesser (dynamisch — Detonation entfernt sie aus spiel.faesser)
    sprites += [(x, y, texturen.fass_sprite(spiel.zeit + x),
                 texturen.PROP_GROESSEN["fass_sprengend"], False)
                for (x, y) in getattr(spiel, "faesser", [])]
    # R24: Deko-Lichter — Fackeln an Waenden, Kristalle am Boden (deterministischer
    # Sine-Flicker aus Positions-Hash; nur Rendering, kein Gameplay). Kristalle
    # ueber Item-/Gefahren-Zellen entfallen (Visual-Overlap-Schutz).
    deko_blocked = _deko_blocked(spiel)
    for (lx, ly, art, ph1, ph2) in _deko_lichter(spiel.etage):
        if art == "kristall" and (int(lx), int(ly)) in deko_blocked:
            continue
        k = _deko_flicker(ph1, ph2, spiel.zeit)
        if art == "fackel":
            # 3 Flammen-Formen, per Flicker gewaehlt; Schwebhoehe 0.34 (Wandhoehe)
            sprites.append((lx, ly, texturen.fackel_sprite(min(2, int(k * 3))),
                            texturen.DEKO_GROESSEN["fackel"], False, 0.34))
        else:
            # Kristall steht auf dem Boden und summt leicht (Schweben 0.02..0.04)
            sprites.append((lx, ly,
                            texturen.kristall_sprite(karte.thema(spiel.etage)["deko"]["kristall"]),
                            texturen.DEKO_GROESSEN["kristall"], False, 0.02 + 0.02 * k))
    offen = _himmel(spiel)
    sprites += [(x, y, varianten[licht.variante(spiel.etage, i, spiel.zeit)], 0.7, True)
                for i, (x, y) in enumerate(_lampen(spiel.etage))
                if not (offen and offen[int(y) + _DEKO_PAD][int(x) + _DEKO_PAD])]
    # R9: Gegner-Projektile als glowende Billboards in derselben Pipeline
    # (zbuf-getestet, schweben auf Brusthoehe; Puls ueber 6 Cache-Frames)
    sprites += [(p["x"], p["y"], projektil_sprite(p["art"], int(spiel.zeit * 13.0) % 6) if not _als_rakete(p, spiel.etage) else
                 raketen_sprite(seite(math.atan2(p["vy"], p["vx"]), p["x"], p["y"], *spiel.pos), int(spiel.zeit * 13.0) % 6),
                 {"boss": 0.42 if _als_rakete(p, spiel.etage) else 0.5, "ion": 0.55, "plasma": 0.2, "rakete": 0.24}.get(p["art"], 0.34), False,
                 0.30 + p.get("z", 0.0) - (karte.hoehe(_gitter, p["x"], p["y"]) if "z" in p else 0.0))
                for p in getattr(spiel, "projektile", [])]
    from src.spiel import quetsch_hub
    for (qx, qy) in spiel._feld_teile("quetscher") if hasattr(spiel, "_feld_teile") else ():
        hub = round(quetsch_hub((qx, qy), spiel.zeit) * 16) / 16
        sprites.append((qx + 0.5, qy + 0.5, texturen.presse_sprite(hub), hub, True))
    for (tx_, ty_), _ziel, _w in spiel._feld_teile("teleporter") if hasattr(spiel, "_feld_teile") else ():
        sprites.append((tx_ + 0.5, ty_ + 0.5, texturen.teleporter_sprite(int(spiel.zeit * 8) % 4), 0.95, False))
    effekte = getattr(spiel, "effekte", [])
    _welt(spiel, sprites, effekte)
    # Step 24: Screen-Shake bei eigenem Schaden / frischen Explosionen (deterministisch)
    amp = 0.0
    seit_schaden = spiel.zeit - getattr(spiel, "schaden_zeit", -9.0)
    if 0.0 <= seit_schaden < 0.3:
        amp = max(amp, 2.2 * (1.0 - seit_schaden / 0.3))
    for (_ex, _ey, zeit_, art_) in effekte:
        if art_ in ("explosion", "zerplatzt", "zerschellt") and 0.0 <= spiel.zeit - zeit_ < 0.25:
            amp = max(amp, 1.8)
            break
    # R34: Options-Menue kann den Screenshake abschalten (highscore.json "options")
    _optionen = getattr(spiel, "optionen", None)
    if isinstance(_optionen, dict) and not _optionen.get("shake", True):
        amp = 0.0
    groesse = screen.get_size()
    skal = pygame.transform.smoothscale if weiche_skalierung else pygame.transform.scale
    bild = skal(_puffer_bieten(), groesse)
    if amp > 0.05:
        faktor = groesse[0] / BREITE
        ox = int(math.sin(spiel.zeit * 91.7) * amp * faktor)
        oy = int(math.cos(spiel.zeit * 77.3) * amp * faktor * 0.7)
        screen.fill((0, 0, 0))
        screen.blit(bild, (ox, oy))
    else:
        screen.blit(bild, (0, 0))
    screen.blit(_vignette_bieten(groesse), (0, 0))


_MUND_SCHEIN = {}


def _mundschein(stufe):
    """Muendungsblitz: Schein vom Lauf in die Szene, je Aufloesung und Helligkeitsstufe (1..4) gecacht."""
    key = (BREITE, stufe)
    if key not in _MUND_SCHEIN:
        farbe = tuple(int(c * (0.12 + 0.09 * stufe)) for c in (255, 205, 130))
        _MUND_SCHEIN[key] = pygame.transform.smoothscale(_schein(farbe), (BREITE, int(BREITE * 0.62)))
    return _MUND_SCHEIN[key]


def _vignette_bieten(groesse):
    """Permanente weiche Vignette (Doom-Atmosphäre): radialer Alpha-Verlauf auf klein-
    fläche + smoothscale (keine harten Kanten), einmal pro Fenstergröße gerendert."""
    global _vignette
    if _vignette is None or _vignette.get_size() != groesse:
        w, h = groesse
        klein = pygame.Surface((max(2, w // 4), max(2, h // 4)), pygame.SRCALPHA)
        kw, kh = klein.get_size()
        cx, cy = kw / 2.0, kh / 2.0
        maxd = math.hypot(cx, cy)
        for y in range(kh):
            for x in range(kw):
                d = math.hypot(x - cx, y - cy) / maxd
                a = int(140 * max(0.0, (d - 0.55) / 0.45) ** 1.5)
                klein.set_at((x, y), (0, 0, 0, a))
        _vignette = pygame.transform.smoothscale(klein, groesse)
    return _vignette


def _holt_aus(g, spiel):
    """Angriffspose? Der Beisser reisst die Klauen erst in Reichweite hoch, der Heiler, solange seine Flamme brennt."""
    if g.typ == "heiler":
        return g.flamme > 0.0
    return (g.schuss_cd < 0.45 or spiel.zeit - g.feuer_zeit < 0.15) and (g.typ != "beisser" or math.dist((g.x, g.y), spiel.pos) < 1.8)


_STERBE_CACHE = {}


def _sterbe_sprite(x, y, typ, groesse, alter):
    """Zusammenbruch vor dem Kadaver in 6 Stufen: taumeln, Blut spritzt, Knie knicken ein, aufschlagen. None = liegt schon."""
    if not 0.0 <= alter < 0.42:
        return None
    stufe = int(alter / 0.07)
    surf = _STERBE_CACHE.get((typ, stufe))
    if surf is None:
        from src.gegner import MASCHINEN, gegner_sprite, schmerz_sprite, wund_sprite
        basis = schmerz_sprite(typ, 1) if stufe == 0 else wund_sprite(gegner_sprite(typ), typ)
        w, h = basis.get_size()
        surf = pygame.Surface((w, h), pygame.SRCALPHA)  # gleiche Flaeche: Fuesse bleiben am Boden
        naht = int(h * 0.66)
        rumpf_h = int(h * (0.66, 0.66, 0.63, 0.54, 0.44, 0.36)[stufe])
        bein_h = int(h * (0.34, 0.31, 0.2, 0.1, 0.05, 0.03)[stufe])
        maschine = typ in MASCHINEN
        if stufe >= 3:
            r = w * (stufe - 1) // 10
            pygame.draw.ellipse(surf, (22, 18, 20) if maschine else (104, 12, 12), (w // 2 - r, h - 5 * stufe // 2, 2 * r, 5 * stufe // 2))
        surf.blit(pygame.transform.scale(basis.subsurface((0, naht, w, h - naht)), (w, bein_h)), (0, h - bein_h))
        rumpf = pygame.transform.rotate(pygame.transform.scale(basis.subsurface((0, 0, w, naht)), (w, rumpf_h)), (0, -5, -9, -13, -9, -4)[stufe])
        brust = h - bein_h - rumpf_h // 2
        surf.blit(rumpf, rumpf.get_rect(center=(w // 2 + stufe, brust)))
        zufall, t = random.Random(typ), (stufe + 1) / 6
        for _ in range(34):  # Fontaene aus der Brust, bei Maschinen Funken und Oel
            vx, vy = zufall.uniform(-0.62, 0.62), zufall.uniform(-0.75, 0.05)
            farbe = zufall.choice(((255, 190, 80), (255, 120, 40), (22, 18, 20)) if maschine else ((168, 26, 22), (134, 16, 16), (206, 40, 34)))
            pygame.draw.circle(surf, farbe, (w / 2 + vx * t * w, min(h - 2, h * 0.42 + (vy * t + 0.95 * t * t) * h)), 4 - stufe // 2)
        _STERBE_CACHE[(typ, stufe)] = surf
    return (x, y, surf, groesse, False)


_KADAVER_CACHE = {}


def _blutlache(leiche, typ):
    """Leiche in ihrer Blutlache, davor Eingeweide und Knochensplitter; Maschinen liegen in Oel."""
    from src.gegner import MASCHINEN  # Vermeidet Zyklen
    w, h = leiche.get_width() + 16, leiche.get_height() + 8
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    r = random.Random(typ)
    maschine = typ in MASCHINEN
    for farbe, rand in (((16, 14, 16), 0), ((30, 26, 28), 4)) if maschine else (((58, 6, 8), 0), ((104, 12, 12), 4), ((140, 22, 18), 10)):
        pygame.draw.ellipse(s, farbe, (rand, h * 0.5 + rand / 2, w - 2 * rand, h * 0.5 - rand))
    s.blit(leiche, (8, 4))
    for i in range(8):
        x, y = r.randrange(w // 5, w * 4 // 5), r.randrange(int(h * 0.76), h - 4)
        if maschine:
            pygame.draw.rect(s, ((108, 114, 124), (48, 51, 58))[i % 2], (x, y, 6, 3))
        elif i % 3 == 2:
            pygame.draw.line(s, (226, 212, 180), (x - 5, y), (x + 5, y - 3), 2)
        else:
            pygame.draw.circle(s, (92, 24, 28), (x, y), 4)
            pygame.draw.circle(s, ((206, 96, 98), (170, 34, 34))[i % 2], (x, y - 1), 2)
    return s


def _kadaver_sprite(x, y, typ, groesse, blick):
    """R20: Kadaver bleiben liegen (rein visuell). Wer Beine hat, liegt auf dem Ruecken, Kopf je nach Blick
    links oder rechts; Kugeln und Spinnen sacken platt zusammen. Je Typ und Seite einmal gezeichnet."""
    from src.gegner import AUFRECHT, FLEISCH, gegner_sprite, wund_sprite
    gespiegelt = math.cos(blick) < 0.0
    schluessel = (typ, gespiegelt)
    surf = _KADAVER_CACHE.get(schluessel)
    if surf is None:
        basis = wund_sprite(gegner_sprite(typ, 0, False, "leiche" if typ in FLEISCH else "vorn"), typ)
        if typ in AUFRECHT:  # Profil nach links, im Uhrzeigersinn gekippt: das Gesicht blickt zur Decke
            leiche = pygame.transform.rotate(basis, -90)
            leiche = leiche.subsurface(leiche.get_bounding_rect())
            leiche = pygame.transform.scale(leiche, (leiche.get_width(), int(leiche.get_height() * (0.62 if typ in FLEISCH else 0.45))))
        else:
            leiche = basis.subsurface(basis.get_bounding_rect())
            leiche = pygame.transform.scale(leiche, (int(leiche.get_width() * 1.15), int(leiche.get_height() * 0.42)))
        leiche = pygame.transform.flip(leiche, gespiegelt, False)
        leiche.fill((186, 160, 156), special_flags=pygame.BLEND_RGB_MULT)
        surf = _KADAVER_CACHE[schluessel] = _blutlache(leiche, typ)
    return (x, y, surf, groesse * surf.get_height() / 128, False)


NIEDRIG = 0.86  # Deckenhoehe in Durchgaengen, sonst 1
TUEREN = {karte.TUER, karte.TUER_FREI} | set(karte.FARBTUER)
FASSADEN = (1.3, 1.5, 1.7, 1.9)  # Gebaeudehoehen unter freiem Himmel: ueber Augenhoehe auf Podesten, hoechstens karte.HIMMEL_HOCH


def _fassade(x, y, etage):
    """Hoehe des Gebaeudes, zu dem diese Wandzelle gehoert: je Block von 5 x 4 Zellen gleich."""
    h = FASSADEN[(x // 5 * 7 + y // 4 * 5 + etage * 3 + x // 5 * (y // 4)) % 4]
    return max(h, 1.6) if "hochstand" in karte.KARTEN[etage] else h  # vom Hochstand aus nicht ueber die Karte hinwegsehen


_niedrig_cache = {}


def _niedrig(spiel):
    """Zellen mit abweichender Deckenhoehe. Hoch: alles, was in einem freien Feld von 5 x 5 Zellen liegt.
    Niedrig (Doom: Durchgaenge und Gaenge sind flacher als Hallen): eine Zelle breit
    zwischen zwei Waenden, ohne Lampe, Podest, Himmel oder Presse, dazu jede Tuer. Reines Bild, keine Kollision."""
    if getattr(spiel, "boss_rush", False):
        return {}
    e = spiel.etage
    if e not in _niedrig_cache:
        k = karte.KARTEN[e]
        g, himmel = k["gitter"], _himmel(spiel)
        tabu = {(z[2], z[3]) for z in licht.lampen(e)} | {tuple(z[:2]) for z in k.get("quetscher", ())}
        tabu |= set(getattr(spiel.gitter, "hoehen", ()))
        _niedrig_cache[e] = karte.hallen(e) | {
            (x, y): NIEDRIG for y in range(1, karte.KARTE_HOEHE - 1) for x in range(1, karte.KARTE_BREITE - 1)
            if g[y][x] in TUEREN or g[y][x] == karte.LEER and (x, y) not in tabu
            and not (himmel and himmel[y + _DEKO_PAD][x + _DEKO_PAD])
            and (g[y][x - 1] == g[y][x + 1] == karte.WAND or g[y - 1][x] == g[y + 1][x] == karte.WAND)}
    return _niedrig_cache[e]


def _weg(g, hz, px, py, rx, ry, ha, nd=None, ca=1.0):
    """Einen Strahl durchs Gitter verfolgen (DDA). Rueckgabe ohne Entfernungen, damit Nachbarspalten
    vergleichbar sind: (Hoehenwechsel, Deckenwechsel, Wandzelle oder 0, Seite, Zelle x, y, Gitterlinie, letzte Hoehe)."""
    map_x, map_y, SOLID = int(px), int(py), karte.SOLID
    delta_x = abs(1.0 / rx) if rx else 1e30
    delta_y = abs(1.0 / ry) if ry else 1e30
    step_x, side_x = (-1, (px - map_x) * delta_x) if rx < 0 else (1, (map_x + 1 - px) * delta_x)
    step_y, side_y = (-1, (py - map_y) * delta_y) if ry < 0 else (1, (map_y + 1 - py) * delta_y)
    stufen, stuerze = [], []
    for _ in range(_MAX_STRITT):
        if side_x < side_y:
            side_x += delta_x
            map_x += step_x
            seite = 0
        else:
            side_y += delta_y
            map_y += step_y
            seite = 1
        if not (0 <= map_x < karte.KARTE_BREITE and 0 <= map_y < karte.KARTE_HOEHE):
            break
        zelle = g[map_y][map_x]
        fest = zelle in SOLID
        if hz is not None:
            hb = hz.get((map_x, map_y), 0.0)
            if ha != hb or ha and fest:  # gleich hohe Nachbarzellen sind eine Flaeche
                stufen.append((seite, map_x + (step_x < 0) if seite == 0 else map_y + (step_y < 0),
                               ha, hb, (map_x, map_y), fest))
            if not fest:
                ha = hb
        if nd:
            cb = nd.get((map_x, map_y), 1.0)
            if ca != cb:
                stuerze.append((seite, map_x + (step_x < 0) if seite == 0 else map_y + (step_y < 0),
                                ca, cb, (map_x, map_y), fest))
                ca = cb
        if fest:
            return stufen, stuerze, zelle, seite, map_x, map_y, map_x + (step_x < 0) if seite == 0 else map_y + (step_y < 0), ha
    return stufen, stuerze, 0, 0, 0, 0, 0, ha


def _sturzkante(d):
    """Dunkle Unterkante des Sturzes, naeher etwas heller."""
    stufe = 0 if d < 3.0 else 1 if d < 7.0 else 2
    if stufe not in _sturz_cache:
        _sturz_cache[stufe] = pygame.Surface((1, 300))
        _sturz_cache[stufe].fill(((58, 54, 48), (40, 38, 34), (28, 26, 24))[stufe])
    return _sturz_cache[stufe]


_sturz_cache = {}
_BLOCK = 8


def _wege(g, hz, px, py, dx, dy, plane_x, plane_y, h_start, nd=None):
    """Strahlweg je Bildspalte. Nehmen beide Randstrahlen eines Blocks denselben Weg, nehmen ihn auch alle
    dazwischen: Eine Zelle ist immer breiter als ein Block, sie passt nicht zwischen die Raender."""
    ca = nd.get((int(px), int(py)), 1.0) if nd else 1.0

    def weg(x):
        k = 2.0 * x / BREITE - 1.0
        return _weg(g, hz, px, py, dx + plane_x * k, dy + plane_y * k, h_start, nd, ca)

    wege = [None] * (BREITE + _BLOCK + 1)
    wege[0] = weg(0)
    for a in range(0, BREITE, _BLOCK):
        wege[a + _BLOCK] = weg(a + _BLOCK)
        offen = [(a, a + _BLOCK)]
        while offen:
            von, bis = offen.pop()
            if wege[von] == wege[bis]:
                wege[von + 1:bis] = [wege[von]] * (bis - von - 1)
            elif bis - von > 1:
                m = (von + bis) // 2
                wege[m] = weg(m)
                offen += ((von, m), (m, bis))
    return wege


_SCHATTEN = {}


def _wandschatten(hoehe):
    """Weicher Schatten am Boden vor einer Wandspalte dieser Bildhoehe: Er setzt die Wand auf den Boden."""
    n = max(1, min(HOEHE, hoehe) // 9)
    if n not in _SCHATTEN:
        s = _SCHATTEN[n] = pygame.Surface((1, n), pygame.SRCALPHA)
        for y in range(n):
            s.set_at((0, y), (0, 0, 0, int(135 * (1.0 - y / n) ** 1.6)))
    return _SCHATTEN[n]


def _bodenschatten(breite):
    """Dunkler Fleck unter Figuren und Gegenstaenden, sonst scheinen sie zu schweben."""
    breite = breite // 4 * 4
    if ("fleck", breite) not in _SCHATTEN:
        s = pygame.Surface((64, 16), pygame.SRCALPHA)
        for i in range(8):
            pygame.draw.ellipse(s, (0, 0, 0, 18 + i * 14), (4 + i * 3, 1 + i * 0.75, 56 - i * 6, 14 - i * 1.5))
        _SCHATTEN["fleck", breite] = pygame.transform.scale(s, (breite, max(2, breite // 5)))
    return _SCHATTEN["fleck", breite]


def _welt(spiel, sprites, effekte):
    p = _puffer_bieten()
    ov = _overlay_bieten()
    ov.fill((0, 0, 0, 0))
    g = spiel.gitter
    px, py = spiel.pos
    dx, dy = math.cos(spiel.winkel), math.sin(spiel.winkel)
    plane_x, plane_y = -dy * FOV_K, dx * FOV_K
    mitte = HOEHE / 2
    auge = _auge
    zbuf = [1e30] * BREITE
    hz = getattr(g, "hoehen", None) or None
    h_start = karte.hoehe(g, px, py)
    flaechen = {}  # Hoehe -> [(Spalte, Zeile von, bis)] fuer Podest- und Grubenboeden
    kanten = []    # (Spalte, von, bis, Distanz, Wandkoordinate, Zelle, Seite) der Stufenwaende
    global _verdeckt, _verdeckt_oben
    nd, himmel = _niedrig(spiel), _himmel(spiel)
    decken, stuerze = {}, []  # Deckenhoehe -> [(Spalte, von, bis)]; Wandstuecke ueber Durchgaengen und Hallenwaenden
    if nd:
        _verdeckt_oben = [None] * BREITE
    if hz:
        _verdeckt = [None] * BREITE
    # Randstrahlen je Block verfolgen, dazwischen gilt derselbe Weg (_wege). Skalierte Spalten
    # liegen im Cache: viele teilen sich Texel-Spalte und Linienhoehe.
    SOLID = karte.SOLID
    wege = _wege(g, hz, px, py, dx, dy, plane_x, plane_y, h_start, nd)
    spalten_cache = {}
    flaechen_tex = {}  # (Zelle, Seite, Nebelband) -> Wandtextur, gilt fuer dieses Bild
    band = texturen._BANDEN / texturen.FOG_ENDE
    kopien = []        # gesammelte blits: ein Aufruf statt einem je Spalte
    schatten = []
    himmel_hoch, wtex, etage = karte.HIMMEL_HOCH, texturen.WTEX, spiel.etage
    wand_weg = letzte = tex = None  # Nachbarspalten sehen meist dieselbe Wand: nur beim Wechsel neu nachschlagen
    for x in range(BREITE):
        camera_x = 2.0 * x / BREITE - 1.0
        rx = dx + plane_x * camera_x
        ry = dy + plane_y * camera_x
        weg = wege[x]
        stufen, wechsel, zelle, seite, map_x, map_y, grenze, ha = weg
        unten, sicht = HOEHE, None  # unterste freie Zeile
        for s_seite, s_grenze, tief, hb, ort, fest in stufen:
            d = max((s_grenze - px) / rx if s_seite == 0 else (s_grenze - py) / ry, 0.01)
            y2 = max(0, int(mitte + (auge - tief) * HOEHE / d))
            if y2 < unten:  # Oberseite der verlassenen Zelle
                if tief and auge > tief:
                    flaechen.setdefault(tief, []).append((x, y2, unten))
                unten = y2
            if hb > tief and not fest:  # Stufe hinauf
                y3 = max(0, int(mitte + (auge - hb) * HOEHE / d))
                if y3 < unten:
                    kanten.append((x, y3, unten, d, (py + d * ry) if s_seite == 0 else (px + d * rx),
                                   ort, s_seite, hb))
                    unten = y3
            if sicht is None:
                sicht = _verdeckt[x] = []
            sicht.append((d, unten))
        frei = 0  # oberste freie Zeile
        for s_seite, s_grenze, ca, cb, ort, fest in wechsel:
            d = max((s_grenze - px) / rx if s_seite == 0 else (s_grenze - py) / ry, 0.01)
            y2 = min(HOEHE, int(mitte - (ca - auge) * HOEHE / d))
            if y2 > frei:
                if ca != 1.0 and ca != himmel_hoch:  # der Himmel steht schon im Bild
                    decken.setdefault(ca, []).append((x, frei, y2))
                frei = y2
            if cb < ca and not fest:
                y3 = min(HOEHE, int(mitte - (cb - auge) * HOEHE / d))
                if ca == himmel_hoch:  # Hauswand ueber dem Eingang, so hoch wie daneben
                    frei = max(frei, min(y3, int(mitte - (_fassade(*ort, etage) - auge) * HOEHE / d)))
                if y3 > frei:
                    stuerze.append((x, frei, y3, d, (py + d * ry) if s_seite == 0 else (px + d * rx), ort, s_seite, True))
                    frei = y3
            if _verdeckt_oben[x] is None:
                _verdeckt_oben[x] = []
            _verdeckt_oben[x].append((d, frei))
        if not zelle:
            continue
        if weg is not wand_weg:
            wand_weg = weg
            draussen = himmel and zelle != karte.RAMMEN and himmel[map_y + _DEKO_PAD + (seite and (1 if ry < 0 else -1))][
                map_x + _DEKO_PAD + (0 if seite else 1 if rx < 0 else -1)]
            fassade = _fassade(map_x, map_y, etage) - auge if draussen else 0.0
            # sonst stuende die Schrift auf zwei Seiten spiegelverkehrt
            gespiegelt = zelle in (karte.HOCH, karte.RUNTER, karte.GEHEIMAUSGANG) and (ry > 0 if seite else rx < 0)
            sturztuer = zelle in TUEREN and (map_x, map_y) in nd
        dist = max((grenze - px) / rx if seite == 0 else (grenze - py) / ry, 0.01)
        wall_x = (py + dist * ry if seite == 0 else px + dist * rx) % 1.0
        zbuf[x] = dist
        linienhoehe = HOEHE / dist
        oben = int(mitte - (1.0 - auge) * linienhoehe)
        linienhoehe *= 1.0 - min(0.0, ha)  # an Gruben reicht die Wand tiefer
        y0 = max(frei, oben)
        if draussen:
            first = max(frei, int(mitte - fassade * HOEHE / dist))
            if first < y0:
                stuerze.append((x, first, min(HOEHE, y0), dist, wall_x, (map_x, map_y), seite, False))
        elif y0 > frei:  # Hallenwand oberhalb der normalen Wandhoehe
            stuerze.append((x, frei, min(HOEHE, y0), dist, wall_x, (map_x, map_y), seite, False))
        y1 = min(HOEHE, unten, int(oben + linienhoehe) + 1)
        if y1 <= y0:
            continue
        zx, zy = map_x, map_y
        flaeche = (zx, zy, seite, int(dist * band))
        if flaeche != letzte:
            letzte, tex = flaeche, flaechen_tex.get(flaeche)
        if tex is None:
            deko = (texturen.wand_deko(zx, zy, spiel.etage)
                    if zelle in (karte.WAND, karte.GEHEIM) else 0)  # R6: Geheimwand wie Wand
            frame = int(spiel.zeit * 2.0 + zx * 3 + zy * 5) % 3 if deko == 3 else 0
            tex = flaechen_tex[flaeche] = texturen.wand(
                zelle, seite, dist, (zx, zy), hell=licht.stufe(spiel.etage, (zx, zy)),
                etage=spiel.etage, deko=deko, frame=frame)
        tex_x = int(wall_x * wtex) % wtex
        if gespiegelt:
            tex_x = wtex - 1 - tex_x
        hoehe = max(1, int(linienhoehe))
        key = (id(tex), tex_x, hoehe)
        spalte = spalten_cache.get(key)
        if spalte is None:
            if len(spalten_cache) > 6000:
                spalten_cache.clear()
            spalte = pygame.transform.scale(tex.subsurface((tex_x, 0, 1, wtex)), (1, hoehe))
            spalten_cache[key] = spalte
        kopien.append((spalte, (x, y0), (0, y0 - oben, 1, y1 - y0)))
        if y1 < unten:
            schatten.append((_wandschatten(hoehe), (x, y1)))
        if sturztuer:  # Sturz sitzt schon ueber der geschlossenen Tuer
            y3 = min(y1, int(mitte - (NIEDRIG - auge) * HOEHE / dist))
            if y3 > y0:
                stuerze.append((x, y0, y3, dist, wall_x, (zx, zy), seite, True))
    # Boden und Decke erst jetzt: was hinter den Waenden liegt, muss nicht gerechnet werden
    if abs(auge - 0.5) < 0.004:
        p.blit(_fuss_decke(spiel, zbuf), (0, 0))
    else:  # auf Podest oder in der Grube: Boden und Decke sind nicht mehr spiegelbildlich
        bild, y0 = _ebene(spiel, auge, 0, HOEHE, zbuf=zbuf)
        p.blit(bild, (0, y0))
        if 1.0 - auge > 0.02:
            bild, y0 = _ebene(spiel, 1.0 - auge, 0, HOEHE, decke=True, zbuf=zbuf)
            bild = pygame.transform.flip(bild, False, True)
            p.blit(bild, (0, HOEHE - y0 - bild.get_height()))
        elif _himmel(spiel):  # Auge ueber der normalen Decke: Hallendecken und Wandstuecke decken alles andere ab
            _himmel_zeile(spiel, 0, 255)
            oben = HOEHE // 2 + 1
            p.blit(pygame.transform.scale(pygame.image.frombytes(_himmel_bild[1], (BREITE // 2, oben), "RGBX"), (BREITE, oben)), (0, 0))
        else:
            p.fill(atmosphaere.nebel(spiel.etage), (0, 0, BREITE, HOEHE - y0))
        p.fill(atmosphaere.nebel(spiel.etage), (0, HOEHE - y0, BREITE, 2 * y0 - HOEHE))  # Horizontzeile
    p.blits(kopien, False)
    p.blits(schatten, False)
    for h, spalten in flaechen.items():
        if max(s[2] for s in spalten) <= _baender()[0][0]:
            continue  # Auge fast auf Plattformhoehe: nur die Horizontzeile, dafuer gibt es kein Band
        links = spalten[0][0] // 2 * 2  # Spalten liegen aufsteigend
        bild, start = _ebene(spiel, auge - h, min(s[1] for s in spalten), max(s[2] for s in spalten),
                             links=links, rechts=spalten[-1][0], zbuf=zbuf)
        p.blits([(bild, (x, von), (x - links, von - start, 1, bis - von)) for x, von, bis in spalten], False)
    for h, spalten in decken.items():
        spalten = [s for s in spalten if s[1] < HOEHE - _baender()[0][0]]  # darunter liegt nur die Horizontzeile
        if not spalten or h - auge <= 0.02:
            continue
        links = spalten[0][0] // 2 * 2
        bild, start = _ebene(spiel, h - auge, HOEHE - max(s[2] for s in spalten), HOEHE - min(s[1] for s in spalten),
                             decke=True, links=links, rechts=spalten[-1][0], zbuf=zbuf)
        bild = pygame.transform.flip(bild, False, True)
        start = HOEHE - start - bild.get_height()
        p.blits([(bild, (x, von), (x - links, von - start, 1, bis - von)) for x, von, bis in spalten], False)
    kopien = []
    for x, von, bis, d, u, zelle_pos, seite, kante in stuerze:
        flaeche = (zelle_pos, seite, int(d * band), "sturz")
        tex = flaechen_tex.get(flaeche)
        if tex is None:
            tex = flaechen_tex[flaeche] = texturen.wand(
                karte.WAND, seite, d, zelle_pos, hell=licht.stufe(spiel.etage, zelle_pos), etage=spiel.etage)
        # Wandtextur passend zu den Waenden daneben, oberhalb von 1 wiederholt sie sich
        tex_x, voll = int(u % 1.0 * texturen.WTEX) % texturen.WTEX, max(1, int(HOEHE / d))
        key = (id(tex), tex_x, voll)
        spalte = spalten_cache.get(key)
        if spalte is None:
            spalte = spalten_cache[key] = pygame.transform.scale(tex.subsurface((tex_x, 0, 1, texturen.WTEX)), (1, voll))
        naht = int(mitte - (1.0 - auge) * HOEHE / d)
        if von < naht:
            kopien.append((spalte, (x, von), (0, von - naht + voll, 1, min(bis, naht) - von)))
            von = naht
        if von < bis:
            kopien.append((spalte, (x, von), (0, von - naht, 1, bis - von)))
        if kante:
            kopien.append((_sturzkante(d), (x, max(von, bis - max(1, int(2.0 / d)))), (0, 0, 1, max(1, int(2.0 / d)))))
    lifte = {a[0] for a in spiel._aufzuege}
    for x, von, bis, d, u, zelle_pos, seite, h in kanten:
        art = karte.WAND if h > 0.7 and zelle_pos not in lifte else karte.RAMMEN  # Warnstreifen: Stufen und Aufzuege
        if bis - von < 2:  # nur die helle Kante waere sichtbar
            p.fill((150, 142, 126) if d < 6.0 else (92, 88, 80), (x, von, 1, 1))
            continue
        flaeche = (zelle_pos, seite, int(d * band))
        tex = flaechen_tex.get(flaeche)
        if tex is None:
            tex = flaechen_tex[flaeche] = texturen.wand(
                art, seite, d, zelle_pos, hell=licht.stufe(spiel.etage, zelle_pos), etage=spiel.etage,
                deko=int(zelle_pos in lifte))
        halb = art == karte.RAMMEN
        voll = max(1, int(HOEHE / d * (0.5 if halb else 1.0)))  # halbe Wandtextur je halbe Zelle Hoehe
        tex_x = int(u % 1.0 * texturen.WTEX) % texturen.WTEX
        key = (id(tex), tex_x, voll, "stufe")
        anteil = texturen.WTEX // 2 if halb else 0
        spalte = spalten_cache.get(key)
        if spalte is None:
            spalte = spalten_cache[key] = pygame.transform.scale(
                tex.subsurface((tex_x, anteil, 1, texturen.WTEX - anteil)), (1, voll))
        kopien += [(spalte, (x, y), (0, 0, 1, min(voll, bis - y))) for y in range(von, bis, voll)]
    p.blits(kopien, False)
    for x, von, bis, d, *_ in kanten:
        if bis - von >= 2:
            p.fill((150, 142, 126) if d < 6.0 else (92, 88, 80), (x, von, 1, max(1, int(2.0 / d))))  # helle Kante
    # Step 17: Etagen-Bildtonung (ein BLEND_RGB_MULT-BLIT, C-Speed) — vor den Sprites,
    # damit Gegner/Items/HUD farbenfroh und lesbar bleiben (wie Doom: farbige Sektoren).
    p.blit(atmosphaere.tonungsflaeche(spiel.etage, BREITE, HOEHE), (0, 0),
           special_flags=pygame.BLEND_RGB_MULT)
    _zeichne_decals(p, zbuf, spiel)  # Step 16: Blut- und Brandspuren am Boden, unter Gegnern und Leichen
    if spiel.etage == 4 or getattr(spiel, "gefahren", None):  # Bodenschein ebenso, darum vorab auftragen
        _zeichne_glut(ov, zbuf, spiel)  # Step 23: Glut-Oeffnungen in Etage 5 (Kernwerk)
        _zeichne_gefahr(ov, zbuf, spiel)  # R8: Saeure-/Lava-Böden als Boden-Decals
        p.blit(ov, (0, 0))
        ov.fill((0, 0, 0, 0))
    _zeichne_sprites(p, zbuf, spiel, sprites)
    _zeichne_tueren(p, zbuf, spiel)  # Step 19: hochfahrende Tuer-Panele (rein visuell)
    _zeichne_effekte(ov, zbuf, spiel, effekte)
    atmosphaere.zeichne(ov, zbuf, spiel)  # Step 17: Staub/Dampf/Funken, Step 19: Portal-Puls
    p.blit(ov, (0, 0))
    _zeichne_deko_lichter(p, zbuf, spiel)  # R24: Lichtsaum fuer Fackeln/Kristalle (additiv)
    _zeichne_kampflicht(p, zbuf, spiel, effekte)
    # Step 23: Mündungsblitz beleuchtet die Umgebung (additiver Schein vom Lauf aus)
    seitlich = spiel.zeit - getattr(spiel, "letzter_schuss", -9.0)
    if 0.0 <= seitlich < 0.09 and getattr(spiel, "waffe_blitzt", True):
        stufe = 1 + int(3 * (1.0 - seitlich / 0.09))  # 4 Helligkeitsstufen (Cache-freundlich)
        gl = _mundschein(stufe)
        p.blit(gl, (0, int(HOEHE * 0.72) - gl.get_height() // 2), special_flags=pygame.BLEND_RGB_ADD)


def _zeichne_tueren(p, zbuf, spiel):
    """Tuer-Animation (Step 19): beim Oeffnen faehrt das Tuer-Panel in 0,3 s nach oben
    (Grid ist sofort frei — das Panel ist reine Deko). Das sichtbare Panel ist der Teil
    unterhalb der Decke: Welt-Hoehe z in [t, 1] -> Bildschirmzeilen [Deckellinie, y(t)].
    Breite skaliert mit |Blickrichtung . Flächennormale| (Seitenansicht = schmal)."""
    anim = getattr(spiel, "tuer_anim", None)
    if not anim:
        return
    zeit = spiel.zeit
    mitte = HOEHE / 2
    dx, dy = math.cos(spiel.winkel), math.sin(spiel.winkel)
    tuer_tex = texturen.tuer_panel()
    for (etage, cx, cy), (t0, achse) in anim.items():
        if etage != spiel.etage:
            continue
        # auf- oder zufahrend; bei der Rueckkehr auf eine Etage ist die Tuer im ersten Bild schon ueberfaellig: zu
        t = max(0.0, min(zeit - t0, spiel.tuer_zu.get((etage, cx, cy), zeit + 9.0) - zeit) / 0.30)
        if t >= 1.0:
            continue
        wx, wy = cx + 0.5, cy + 0.5
        ty, tx = _projektion(spiel, wx, wy)
        if ty <= 0.3:
            continue  # Spieler steht schon darin
        nx, ny = (1.0, 0.0) if achse == 0 else (0.0, 1.0)
        breite = max(1, int(HOEHE / ty * (0.15 + 0.85 * abs(dx * nx + dy * ny))))
        hoehe_sicht = max(1, int(HOEHE / ty * (1.0 - t)))  # Panel-Hoehe unter der Decke
        y_decke = int(mitte - (1.0 - _auge) * HOEHE / ty)  # Deckenlinie = Wandoberkante bei dieser Distanz
        sx = int((BREITE / 2) * (1.0 + tx / ty))
        x0 = sx - breite // 2
        if x0 >= BREITE or x0 + breite <= 0 or y_decke >= HOEHE or y_decke + hoehe_sicht <= 0:
            continue
        # Starr hochfahrend: sichtbar ist der OBERE Teil (1-t) der Tuertextur
        # (z=1 <-> Zeile 0), gleichmäßig auf die schrumpfende Bandhöhe skaliert.
        panel = tuer_tex.subsurface((0, 0, tuer_tex.get_width(),
                                     max(1, int((1.0 - t) * tuer_tex.get_height()))))
        skaliert = pygame.transform.scale(panel, (breite, hoehe_sicht))
        _blit_sichtbar(p, zbuf, ty, skaliert, x0, y_decke, True)


def _blit_sichtbar(p, zbuf, ty, bild, x0, y, haengt=False):
    """Fertig skaliertes Billboard zeichnen; Spalten hinter naeheren Waenden bleiben frei.
    Tuerstuerze verdecken nur, was von der Decke haengt: Gegner sind teils hoeher und verloeren den Kopf."""
    ende = min(BREITE, x0 + bild.get_width())
    if haengt and _verdeckt_oben and any(_verdeckt_oben[max(0, x0):ende]):
        _blit_unter_sturz(p, zbuf, ty, bild, x0, y, ende)
        return
    start, hoch = None, 0
    for col in range(max(0, x0), ende + 1):
        h = bild.get_height() if col < ende and ty < zbuf[col] else 0
        if h and _verdeckt and _verdeckt[col]:  # Stufen und Podeste davor verdecken die Fuesse
            for d, unten in _verdeckt[col]:
                if d >= ty:
                    break
                h = min(h, unten - y)
        if start is not None and h != hoch:
            p.blit(bild, (start, y), (start - x0, 0, col - start, hoch))
            start = None
        if h > 0 and start is None:
            start, hoch = col, h


def _blit_unter_sturz(p, zbuf, ty, bild, x0, y, ende):
    """Wie _blit_sichtbar, wenn niedrige Durchgaenge davor das obere Ende verdecken: spaltenweise."""
    kopien = []
    for col in range(max(0, x0), ende):
        if ty >= zbuf[col]:
            continue
        von, bis = 0, bild.get_height()
        for d, frei in _verdeckt_oben[col] or ():
            if d >= ty:
                break
            von = max(von, frei - y)
        for d, unten in (_verdeckt[col] if _verdeckt else None) or ():
            if d >= ty:
                break
            bis = min(bis, unten - y)
        if bis > von:
            kopien.append((bild, (col, y + von), (col - x0, von, 1, bis - von)))
    p.blits(kopien, False)


def _zeichne_sprites(p, zbuf, spiel, sprites):
    mitte, nd = HOEHE / 2, _niedrig(spiel)
    transformiert = []
    for (sx, sy, oberflaeche, groesse, decke, *rest) in sprites:
        ty, tx = _projektion(spiel, sx, sy)
        if ty > 0.2:
            decke = decke and nd.get((int(sx), int(sy)), 1.0)
            transformiert.append((ty, tx, oberflaeche, groesse, decke, rest[0] if rest else 0.0, boden_y(ty, sx, sy)))
    transformiert.sort(key=lambda s: -s[0])  # hinten nach vorne
    for ty, tx, oberflaeche, groesse, decke, schweben, fuss in transformiert:
        hoehe = int(HOEHE / ty * groesse)
        if hoehe < 2 or hoehe > 4000:
            continue
        breite = max(1, int(hoehe * oberflaeche.get_width() / oberflaeche.get_height()))
        screen_x = int((BREITE / 2) * (1.0 + tx / ty))
        x0 = screen_x - breite // 2
        if decke:
            y_oben = int(mitte - (decke - _auge) * HOEHE / ty)  # an der Decke verankert
        else:
            y_oben = int(fuss - hoehe)  # auf dem Boden
            if schweben:
                y_oben -= int(HOEHE / ty * schweben)  # Step 22: Items schweben
        if x0 >= BREITE or x0 + breite <= 0 or y_oben >= HOEHE or y_oben + hoehe <= 0:
            continue
        if hoehe > HOEHE:  # ganz nah: nur den sichtbaren Ausschnitt skalieren
            bw, bh = oberflaeche.get_size()
            qx0, qx1 = max(0, -x0) * bw // breite, min(bw, (BREITE - x0) * bw // breite + 1)
            qy0, qy1 = max(0, -y_oben) * bh // hoehe, min(bh, (HOEHE - y_oben) * bh // hoehe + 1)
            oberflaeche = oberflaeche.subsurface((qx0, qy0, qx1 - qx0, qy1 - qy0))
            x0 += qx0 * breite // bw
            y_oben += qy0 * hoehe // bh
            breite, hoehe = max(1, (qx1 - qx0) * breite // bw), max(1, (qy1 - qy0) * hoehe // bh)
        if not decke and schweben < 0.3 and 6 <= breite <= BREITE:  # Fackeln und Geschosse werfen keinen
            fleck = _bodenschatten(breite)
            _blit_sichtbar(p, zbuf, ty, fleck, x0, int(fuss) - fleck.get_height() // 2, False)
        skaliert = pygame.transform.scale(oberflaeche, (breite, hoehe))
        _blit_sichtbar(p, zbuf, ty, skaliert, x0, y_oben, decke)


_GLUT_ZELLEN = {}


def _glut_zellen(etage):
    """Deterministische Glut-Zellen pro Etage (Hash wie das Deko-Gitter, kein RNG)."""
    z = _GLUT_ZELLEN.get(etage)
    if z is None:
        z = []
        gitter = karte.KARTEN[etage]["gitter"]
        for y in range(karte.KARTE_HOEHE):
            for x in range(karte.KARTE_BREITE):
                h = ((x * 73856093) ^ (y * 19349663) ^ (etage * 83492791)) & 0x7FFFFFFF
                if h % 41 == 5 and gitter[y][x] not in karte.SOLID:
                    z.append((x + 0.5, y + 0.5, (x * 7 + y * 13) % 10))
        _GLUT_ZELLEN[etage] = z
    return z


def _zeichne_glut(ov, zbuf, spiel):
    """Step 23: Glut-Oeffnungen im Kernwerk (Etage 5): pulsierende additive Boden-Glutcrcel."""
    if spiel.etage != 4:
        return
    zeit = spiel.zeit
    mitte = HOEHE / 2
    for (gx, gy, ph) in _glut_zellen(4):
        ty, tx = _projektion(spiel, gx, gy)
        if ty <= 0.4 or ty >= 9.0:
            continue
        sx = int((BREITE / 2) * (1.0 + tx / ty))
        col = max(0, min(BREITE - 1, sx))
        if ty >= zbuf[col]:
            continue
        puls = 0.5 + 0.5 * math.sin(zeit * 2.3 + ph * 1.7)
        y_boden = int(boden_y(ty, gx, gy))
        r = max(2, int(HOEHE / ty * 0.26 * (0.8 + 0.4 * puls)))
        # Glutcore (flach, auf dem Boden) + Glutcrcel (dunkler, gross)
        pygame.draw.ellipse(ov, (255, 70, 20, int(28 + 34 * puls)),
                            (sx - int(r * 1.6), y_boden - r, int(r * 3.2), r * 2), 0)
        pygame.draw.ellipse(ov, (255, 150, 50, int(50 + 70 * puls)),
                            (sx - r, y_boden - r // 2, r * 2, r), 0)


GEFAHR_DEKO = {"saeure": (86, 214, 92), "gluehend": (255, 110, 30)}


def _zeichne_gefahr(ov, zbuf, spiel):
    """R8: Gefahren-Böden (Doom: Slime/Lava) : Zusatzeffekte ueber dem animierten
    Boden — Säure blubbert (aufsteigende Kreise), Lava glüht. Verdeckt via zbuf."""
    gef = getattr(spiel, "gefahren", None)
    if not gef:
        return
    zeit = spiel.zeit
    mitte = HOEHE / 2
    for (gx, gy), art in gef.items():
        ty, tx = _projektion(spiel, gx + 0.5, gy + 0.5)
        if ty <= 0.35 or ty >= 12.0:
            continue
        sx = int((BREITE / 2) * (1.0 + tx / ty))
        col = max(0, min(BREITE - 1, sx))
        if ty >= zbuf[col]:
            continue  # hinter einer Wand
        ph = (gx * 7 + gy * 13) % 10 * 0.9
        puls = 0.5 + 0.5 * math.sin(zeit * (2.0 if art == "saeure" else 3.6) + ph)
        r = max(3, int(HOEHE / ty * 0.44))
        y_boden = int(boden_y(ty, gx, gy))
        basis = GEFAHR_DEKO[art]
        if art == "saeure":
            for i in range(3):  # aufsteigende Bläschen
                ph_b = (zeit * 1.25 + i * 0.37 + ph) % 1.0
                by = y_boden - int(ph_b * r * 0.8)
                pygame.draw.circle(ov, (170, 255, 160, int(160 * (1.0 - ph_b))),
                                   (sx - int(r * 0.6) + i * int(r * 0.6), by),
                                   max(1, int(r * 0.12)))
        else:
            # nur ein pulsierender Schein; die Flaeche selbst ist animierter Boden (_fuss_decke)
            pygame.draw.ellipse(ov, basis + (int(20 + 40 * puls),),
                                (sx - r, y_boden - r // 3, r * 2, max(2, r // 2)), 0)


# ---------------------------------------------------------------- R24: Deko-Lichter
# Deterministische Flicker-Lichter pro Etage (Fackeln an Waenden, Kristalle am
# Boden). Position und Sine-Phasen kommen aus einem Positions-Hash (wie bei
# _glut_zellen) — KEIN RNG, reines Rendering, kein Gameplay-Einfluss.
_DEKO_LICHTER = {}
_DEKO_SCHEIN = {}
DEKO_FARBE = {"fackel": (255, 168, 74), "kristall": (108, 216, 255)}


def _deko_farbe(etage, art):
    """R31: Glow-Farbe der Deko-Lichter aus karte-Etagendata (Theme pro Etage);
    Fallback auf DEKO_FARBE. Fackeln bleiben in allen Themes feuerorange."""
    deko = karte.thema(etage).get("deko") or {}
    return deko.get(art) or DEKO_FARBE[art]


def _deko_hash(x, y, etage, salz):
    """Positions-Hash (wie _glut_zellen, nur mit Salz) — deterministisch pro Zelle/Etage."""
    return ((x * 73856093) ^ (y * 19349663) ^ (etage * 83492791) ^ (salz * 2654435761)) & 0x7FFFFFFF


def _deko_lichter(etage):
    """R24: Lichter einer Etage, cached.

    Fackeln: WAende mit angrenzendem Boden (Richtung O/S/W/N), montiert 0.08 vor
    der Wandflaeche in den Raum. Kristalle: freie LEER-Zellen (ohne Prop-Zellen).
    Jedes Licht traegt zwei Sine-Phasen aus dem Hash (Flicker, siehe
    _deko_flicker). Rueckgabe: [(welt_x, welt_y, art, phase1, phase2), ...]"""
    cached = _DEKO_LICHTER.get(etage)
    if cached is not None:
        return cached
    g = karte.KARTEN[etage]["gitter"]
    prop_zellen = {(int(px), int(py)) for (px, py, _a) in karte.props(etage)}
    result = []
    for y in range(karte.KARTE_HOEHE):
        for x in range(karte.KARTE_BREITE):
            zelle = g[y][x]
            if zelle in karte.SOLID:  # Fackel-Kandidat: Wand mit angrenzendem Boden
                h = _deko_hash(x, y, etage, 7)
                if h % 19 != 3:
                    continue
                for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < karte.KARTE_BREITE and 0 <= ny < karte.KARTE_HOEHE \
                            and g[ny][nx] == karte.LEER:
                        result.append((x + 0.5 + dx * 0.58, y + 0.5 + dy * 0.58,
                                       "fackel", (h >> 5) % 628 / 100.0, (h >> 14) % 628 / 100.0))
                        break
            elif zelle == karte.LEER:  # Kristall-Kandidat: freie Zelle ohne Prop
                h = _deko_hash(x, y, etage, 13)
                if h % 31 != 7 or (x, y) in prop_zellen:
                    continue
                result.append((x + 0.5, y + 0.5, "kristall",
                               (h >> 6) % 628 / 100.0, (h >> 15) % 628 / 100.0))
    _DEKO_LICHTER[etage] = result
    return result


def _deko_flicker(phase1, phase2, zeit):
    """R24: Zweistufige Sine-Flicker (wie der Lampen-Flicker in licht.py):
    langsame Hauptwelle x schnelle Welle; Phasen aus dem Positions-Hash —
    deterministisch und framerate-unabhaengig (nur zeit). Range [0, 1]."""
    k = 0.5 + 0.5 * math.sin(zeit * 7.1 + phase1)
    r = 0.65 + 0.35 * math.sin(zeit * 17.3 + phase2)
    return k * r


def _deko_blocked(spiel):
    """R24: Zellen, auf denen ein Kristall nicht gezeichnet wird (ueberlagert ein
    Item oder eine Gefahrenflaeche) — wie das 'belegt'-Muster in Spiel."""
    return {(int(ix), int(iy)) for (ix, iy, _a) in getattr(spiel, "items", [])} \
        | set(getattr(spiel, "gefahren", None) or {})


def _schein(farbe):
    """Weicher runder Lichtschein auf Schwarz, zum Addieren aufs fertige Bild."""
    s = _DEKO_SCHEIN.get(farbe)
    if s is None:
        s = _DEKO_SCHEIN[farbe] = pygame.Surface((64, 64))
        for r in range(32, 0, -1):
            f = (1.0 - r / 32.0) ** 2
            pygame.draw.circle(s, tuple(int(c * f) for c in farbe), (32, 32), r)
    return s


def _deko_schein(farbe, stufe):
    """R24: Lichtsaum fuer Fackeln und Kristalle, Stufe 1..4: schwach bis kraeftig."""
    return _schein(tuple(c * (12 + 20 * stufe) // 100 for c in farbe))


def _leuchten(p, x, y, r, schein):
    """Schein mit Radius r additiv ins Bild. Nicht ins Overlay: Dort fehlt die Deckkraft, das Licht bliebe unsichtbar."""
    if r >= 2 and -r < x < BREITE + r and -r < y < HOEHE + r:
        p.blit(pygame.transform.scale(schein, (r * 2, r * 2)), (x - r, y - r), special_flags=pygame.BLEND_RGB_ADD)


GESCHOSS_LICHT = {"boss": (150, 44, 26), "tuermer": (48, 72, 140), "plasma": (36, 80, 140), "ion": (44, 140, 66),
                  "saeure": (36, 104, 50), "rakete": (140, 80, 30)}


def _zeichne_kampflicht(p, zbuf, spiel, effekte):
    """Geschosse, Explosionen und Muendungsfeuer beleuchten ihre Umgebung."""
    from src.gegner import MUENDUNG  # Vermeidet Zyklen
    lichter = [(q["x"], q["y"], 0.30 + q.get("z", karte.hoehe(_gitter, q["x"], q["y"])), 0.55,
                GESCHOSS_LICHT.get(q["art"], (130, 70, 20))) for q in getattr(spiel, "projektile", [])]
    lichter += [(g.x, g.y, 0.45 + g.z, 1.0, (120, 84, 34)) for g in spiel.gegner
                if g.hp > 0 and g.typ in MUENDUNG and spiel.zeit - g.feuer_zeit < 0.1]
    for x, y, zeit, art in effekte:
        rest = 1.0 - (spiel.zeit - zeit) / 0.4
        if art == "explosion" and 0.0 < rest <= 1.0:
            staerke = int(rest * 8 + 1) / 9
            lichter.append((x, y, 0.3 + karte.hoehe(_gitter, x, y), 1.7,
                            (int(230 * staerke), int(130 * staerke), int(50 * staerke))))
        elif art.startswith("aufprall") and 0.0 < rest <= 1.0:
            farbe = {"blau": (24, 44, 80), "gruen": (60, 190, 80)}.get(art.split("_")[1], (180, 100, 36))
            lichter.append((x, y, 0.3 + karte.hoehe(_gitter, x, y), 1.0, tuple(int(c * int(rest * 8 + 1) / 9) for c in farbe)))
        elif art == "teleport" and 0.0 < rest <= 1.0:
            staerke = int(rest * 8 + 1) / 9
            lichter.append((x, y, 0.5 + karte.hoehe(_gitter, x, y), 1.4, (int(60 * staerke), int(190 * staerke), int(50 * staerke))))
    for x, y, z, weite, farbe in lichter:
        ty, tx = _projektion(spiel, x, y)
        if not 0.3 < ty < FOG_END:
            continue
        sx = int(BREITE / 2 * (1.0 + tx / ty))
        if ty < zbuf[min(BREITE - 1, max(0, sx))] + 0.3:  # Einschlaege sitzen auf der Wand
            _leuchten(p, sx, int(HOEHE / 2 + (_auge - z) * HOEHE / ty), min(HOEHE, int(HOEHE / ty * weite)), _schein(farbe))


def _zeichne_deko_lichter(p, zbuf, spiel):
    """R24: Lichtsaum der Deko-Lichter — additiv pulsierende Glows um jede
    Fackel/Kristall, tiefengeprueft per zbuf (wie _zeichne_glut/_mundschein).
    Flicker = Sine-Phase aus Positions-Hash; kein RNG, kein Gameplay."""
    zeit = spiel.zeit
    mitte = HOEHE / 2
    blocked = _deko_blocked(spiel)
    for (lx, ly, art, ph1, ph2) in _deko_lichter(spiel.etage):
        zelle = (int(lx), int(ly))
        if art == "kristall" and zelle in blocked:
            continue  # Item/Gefahr ueberlagert den Kristall
        ty, tx = _projektion(spiel, lx, ly)
        if ty <= 0.3 or ty >= 10.0:
            continue
        sx = int((BREITE / 2) * (1.0 + tx / ty))
        col = max(0, min(BREITE - 1, sx))
        if ty >= zbuf[col]:
            continue
        k = _deko_flicker(ph1, ph2, zeit)
        stufe = 1 + int(3 * k)  # 1..4
        basis = HOEHE / ty
        if art == "fackel":
            # Flamme sitzt oben auf dem Sprite (Schwebhoehe 0.34, Groesse 0.42)
            cy = int(mitte + basis * (_auge - 0.70))
            r = int(basis * 0.30 * (0.75 + 0.50 * k))
        else:
            # Kristall-Kern knapp ueber dem Boden (Schweben 0.02..0.04, Groesse 0.30)
            cy = int(mitte + basis * (_auge - karte.hoehe(_gitter, lx, ly) - 0.15))
            r = int(basis * 0.24 * (0.75 + 0.50 * k))
        if r < 2 or cy < -r or cy > HOEHE + r:
            continue
        _leuchten(p, sx, cy, r * 3, _deko_schein(_deko_farbe(spiel.etage, art), stufe))


def _wandflaeche(gitter, x, y, breite):
    """Naechste Wandseite der Zelle um (x, y): Anfang und Ende des Spritzers darauf. None = keine Wand (offene Tuer, Ecke)."""
    zx, zy = int(x), int(y)
    seiten = [(abs(x - zx - max(dx, 0)) if dx else abs(y - zy - max(dy, 0)), dx, dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
              if gitter[zy + dy][zx + dx] in karte.SOLID]
    if not seiten:
        return None
    _, dx, dy = min(seiten)
    if dx:
        a = min(max(y - breite / 2, zy), zy + 1 - breite)
        return (zx + max(dx, 0), a), (zx + max(dx, 0), a + breite), (dx, dy)
    a = min(max(x - breite / 2, zx), zx + 1 - breite)
    return (a, zy + max(dy, 0)), (a + breite, zy + max(dy, 0)), (dx, dy)


def _zeichne_wandspritzer(ov, zbuf, spiel, x, y, bild):
    """Klebt den Spritzer perspektivisch auf die Wand, in 16 senkrechten Streifen."""
    flaeche = _wandflaeche(spiel.gitter, x, y, 0.5)
    if flaeche is None:
        return
    (ax, ay), (bx, by), (dx, dy) = flaeche
    if (ax - spiel.pos[0]) * dx + (ay - spiel.pos[1]) * dy <= 0.0:
        return  # Rueckseite
    (ta, sa), (tb, sb) = _projektion(spiel, ax, ay), _projektion(spiel, bx, by)
    if max(ta, tb) <= 0.2 or min(ta, tb) >= 11.0:
        return
    boden, b, h = karte.hoehe(spiel.gitter, x, y), bild.get_width() // 16, bild.get_height()
    kanten = []
    for i in range(17):
        t, s = ta + (tb - ta) * i / 16, sa + (sb - sa) * i / 16
        kanten.append((t, int(BREITE / 2 * (1.0 + s / t))) if t > 0.2 else None)
    for i in range(16):
        if kanten[i] is None or kanten[i + 1] is None:
            continue
        (t0, x0), (t1, x1) = kanten[i], kanten[i + 1]
        t, x0, x1 = (t0 + t1) / 2, min(x0, x1), max(x0, x1)
        if x1 <= 0 or x0 >= BREITE or x1 == x0 or t > zbuf[min(BREITE - 1, max(0, (x0 + x1) // 2))] + 0.1:
            continue
        oben = int(HOEHE / 2 + (_auge - boden - 0.78) * HOEHE / t)
        ov.blit(pygame.transform.scale(bild.subsurface((i * b, 0, b, h)), (x1 - x0, max(1, int(0.62 * HOEHE / t)))), (x0, oben))


def _zeichne_decals(ov, zbuf, spiel):
    """Persistente Floor-Decals (Step 16): auf dem Boden verankerte, gestauchte Sprites
    (Blutpuetzen/Brandspuren). Fog-Schnitt via Distanzlimit, Verdeckung per Mitte-zbuf-
    Check (billig, da Decals flach und kleine Blits sind)."""
    for (etage, x, y, art, variant) in getattr(spiel, "decals", []):
        if etage != spiel.etage:
            continue
        if art.endswith("_wand"):
            _zeichne_wandspritzer(ov, zbuf, spiel, x, y, texturen.dekal_sprite(art, variant))
            continue
        ty, tx = _projektion(spiel, x, y)
        if ty <= 0.35 or ty >= 11.0:
            continue
        screen_x = int((BREITE / 2) * (1.0 + tx / ty))
        col = max(0, min(BREITE - 1, screen_x))
        if ty >= zbuf[col]:
            continue  # hinter einer Wand
        w = min(160, max(3, int(HOEHE / ty * 0.75)))
        h = max(2, int(w * 0.42))  # perspektivisch gestaucht (Boden liegt flach)
        x0 = screen_x - w // 2
        y0 = int(boden_y(ty, x, y)) - h  # Boden-Kontaktpunkt
        if x0 >= BREITE or x0 + w <= 0 or y0 >= HOEHE:
            continue
        ov.blit(pygame.transform.scale(texturen.dekal_sprite(art, variant), (w, h)), (x0, y0))


def _zeichne_fetzen(ov, x, boden, zelle, alter, saat, maschine=False):
    """Zerplatzt: Fleischbrocken, Darmschlingen und Knochen fliegen im Bogen, klatschen auf und bleiben kurz liegen.
    Maschinen zerspringen in Panzerplatten, Kabel und Rohre.
    zelle = Bildpunkte je Zelle in dieser Entfernung."""
    deckung = int(255 * min(1.0, (1.0 - alter) / 0.25))
    wolke, knochen, gelenk, kabel, ader, spur, rand, platten = (
        ((255, 170, 60), (70, 66, 68)), (108, 114, 124), (150, 156, 166), (24, 22, 26), (196, 110, 50), (255, 190, 80),
        (26, 28, 34), ((122, 34, 28), (70, 74, 82), (108, 114, 124))) if maschine else (
        ((150, 14, 14), (104, 8, 10)), (226, 212, 180), (240, 230, 204), (112, 34, 42), (214, 108, 108), (120, 8, 10),
        (74, 6, 8), ((186, 40, 34), (146, 18, 18), (196, 88, 80)))
    for i in range(12 if alter < 0.3 else 0):  # Blutwolke
        a, t = i * 2.399 + saat, alter / 0.3
        pygame.draw.circle(ov, wolke[i % 2] + (int(200 * (1.0 - t)),),
                           (x + math.cos(a) * zelle * 0.3 * t * (0.5 + i % 3 * 0.4), boden - zelle * (0.42 + math.sin(a) * 0.3 * t)),
                           max(1, zelle * (0.05 + 0.07 * t)))
    for i in range(34):
        a, hoch = i * 2.399 + saat * 5.0, 0.9 + i % 4 * 0.55
        landung = (hoch + math.sqrt(hoch * hoch + 18.0 * 0.4)) / 9.0  # Wurf aus 0,4 Zellen Hoehe
        t = min(alter, landung)
        px = int(x + math.cos(a) * (0.35 + i % 5 * 0.22) * t * zelle)
        py = int(boden + math.sin(a) * 0.05 * zelle - (0.4 + hoch * t - 4.5 * t * t) * zelle)
        r = max(1, int(zelle * (0.018 + i * 7 % 5 * 0.009)))
        dreh = a + t * 11.0
        if i % 6 == 0:  # Knochen
            dx, dy = math.cos(dreh) * r * 2.4, math.sin(dreh) * r * 2.4
            pygame.draw.line(ov, (*knochen, deckung), (px - dx, py - dy), (px + dx, py + dy), max(1, r))
            for s in (-1, 1):
                pygame.draw.circle(ov, (*gelenk, deckung), (px + s * dx, py + s * dy), max(1, r * 0.8))
        elif i % 6 == 3:  # Darmschlinge
            for j in range(5):
                q = (px + (j - 2) * r * 1.2, py + math.sin(dreh + j * 1.4) * r)
                pygame.draw.circle(ov, (*kabel, deckung), q, r + 1)
                pygame.draw.circle(ov, (*ader, deckung), (q[0], q[1] - 1), max(1, r * 0.7))
        else:  # Fleisch
            if alter < landung:  # Blut zieht nach
                pygame.draw.line(ov, (*spur, deckung), (px, py), (px - math.cos(a) * r * 3, py - (9.0 * t - hoch) * r * 0.8), max(1, r // 2))
            ecken = [(math.cos(dreh + j * 1.05) * r * (1.5 + (i * 5 + j * 7) % 4 * 0.3), math.sin(dreh + j * 1.05) * r * (0.8 + (i * 3 + j * 5) % 4 * 0.3))
                     for j in range(6)]
            pygame.draw.polygon(ov, (*rand, deckung), [(px + u, py + v) for u, v in ecken])
            pygame.draw.polygon(ov, (*platten[i % 3], deckung), [(px + u * 0.65, py + v * 0.65 - r * 0.2) for u, v in ecken])


def _zeichne_effekte(ov, zbuf, spiel, effekte):
    from src.gegner import ball_sprite, explosion_sprite  # Vermeidet Zyklen
    mitte_x, mitte_y = BREITE // 2, HOEHE // 2
    # Treffer-Funken und Explosions-Ringe
    for (ex, ey, zeit, art) in effekte:
        alter = spiel.zeit - zeit
        ty, tx = _projektion(spiel, ex, ey)
        if ty <= 0.2:
            continue
        screen_x = int((BREITE / 2) * (1.0 + tx / ty))
        if ty >= zbuf[max(0, min(BREITE - 1, screen_x))] + 0.3:  # hinter einer Wand; Einschlaege sitzen auf ihr
            continue
        screen_y = int(boden_y(ty, ex, ey) - 0.25 * HOEHE / ty)
        if art in ("treffer", "funken") and alter < 0.15:
            screen_y -= int(0.17 * HOEHE / ty)  # Rumpf statt Beine
            t = alter / 0.15
            k = max(0.8, min(6.0, 5.5 / ty)) * HOEHE / 270.0
            for i in range(6 if art == "funken" else 0):  # Funk-Partikel
                a = i * math.pi / 3.0 + ex + ey
                px_ = screen_x + math.cos(a) * t * 7 * k
                py_ = screen_y + math.sin(a) * t * 7 * k
                alpha = int(235 * (1 - t))
                pygame.draw.line(ov, (255, 190, 90, alpha), (screen_x, screen_y), (px_, py_), 2)
            for i in range(14):  # Blutfontaene mit Fallbewegung
                a = i * 2.399 + (ex + ey) * 0.3
                dist = t * (8 + i % 5 * 4) * k
                px_ = screen_x + math.cos(a) * dist
                py_ = screen_y + math.sin(a) * dist * 0.8 + t * t * 9 * k  # Faellt nach unten
                alpha = int(245 * (1 - t * t))
                c = ((255, 206, 110), (26, 22, 24))[i % 2] if art == "funken" else (176, 22, 18) if i % 2 else (112, 10, 10)
                pygame.draw.circle(ov, (*c, alpha), (int(px_), int(py_)), max(1, int((1 + i % 3) * k * 0.7)))
        elif art == "explosion" and alter < 0.4:
            t = alter / 0.4
            k = max(1.0, min(5.0, 5.0 / ty)) * HOEHE / 270.0  # nahe Explosionen sind gross
            r = int((14 + t * 12) * k)
            ov.blit(pygame.transform.scale(explosion_sprite(int(t * 7.99)), (2 * r, 2 * r)), (screen_x - r, screen_y - r - int(t * 5 * k)))
            for i in range(10):  # gluehende Splitter
                a = i * 2.399 + ex
                d = t * (14 + i % 3 * 7) * k
                pygame.draw.circle(ov, (255, 190, 90, int(240 * (1 - t))), (int(screen_x + math.cos(a) * d),
                                   int(screen_y + math.sin(a) * d * 0.8 + t * t * 10 * k)), max(1, int(k * (1 + i % 2) * 0.6)))
        elif art.startswith("aufprall") and alter < 0.35:  # Doom: jedes Geschoss zerplatzt in seiner Farbe
            gross = art.endswith("gross")
            r = int(min(0.5 if gross else 0.28, (0.8 if gross else 0.18 if "blau" in art else 0.26) / ty) * HOEHE)
            screen_y -= int(0.08 * HOEHE / ty)
            ov.blit(pygame.transform.scale(ball_sprite(int(alter / 0.35 * 7.99), art.split("_")[1]), (2 * r, 2 * r)), (screen_x - r, screen_y - r))
        elif art == "rauch" and alter < 0.5:
            t = alter / 0.5
            for i in range(3):
                pygame.draw.circle(ov, ((150, 146, 142), (112, 108, 106), (176, 172, 166))[i] + (int(150 * (1.0 - t)),),
                                   (screen_x + (i - 1) * HOEHE / ty * 0.03, screen_y - HOEHE / ty * (0.14 + 0.1 * t + i % 2 * 0.03)),
                                   max(1, HOEHE / ty * (0.03 + 0.04 * t)))
        elif art == "teleport" and alter < 0.6:
            b, h = int(HOEHE / ty * 0.62), int(HOEHE / ty * 0.95)
            if b < 3 * BREITE:
                ov.blit(pygame.transform.scale(ball_sprite(int(alter / 0.6 * 7.99), "gruen"), (b, h)), (screen_x - b // 2, int(boden_y(ty, ex, ey)) - h))
        elif art in ("zerplatzt", "zerschellt") and alter < 1.0:
            _zeichne_fetzen(ov, screen_x, boden_y(ty, ex, ey), HOEHE / ty, alter, ex + ey, art == "zerschellt")
        elif art == "tod" and alter < 0.5:
            t = alter / 0.5
            alpha = int(230 * (1 - t))
            k = max(1.0, min(5.0, 5.0 / ty)) * 0.8 * HOEHE / 270.0
            for i in range(18):  # Fleisch, Gedaerm und Knochen
                a = i * math.pi / 5.0 + ex * 0.7
                dist = t * (8 + (i % 3) * 4 + i // 10 * 4) * k
                px_ = screen_x + math.cos(a) * dist
                py_ = screen_y + math.sin(a) * dist + (t * t * 16 - t * 6) * k
                c = ((110, 18, 14), (168, 26, 20), (86, 12, 10), (206, 100, 100), (140, 20, 16), (226, 212, 180))[i % 6]
                pygame.draw.rect(ov, (*c, alpha),
                                 (int(px_) - 1, int(py_) - 1, max(2, int((2 + i % 3) * k)), max(2, int((2 + (i + 1) % 3) * k))))
        elif art == "einschlag" and alter < 0.55:
            # Step 23: Wandtreffer bei verfehltem Schuss — helle Funk + grauer Rauch
            t = alter / 0.55
            screen_y -= int(0.22 * HOEHE / ty)  # auf Hoehe des Fadenkreuzes
            k = max(1.0, min(5.0, 4.0 / ty)) * HOEHE / 270.0
            for i in range(7):  # Funk-Koerner (goldweiss, fliegen nach aussen)
                a = i * 2.399 + (ex + ey) * 1.7
                d = t * (5 + (i % 3) * 4) * k
                px_ = screen_x + math.cos(a) * d
                py_ = screen_y + math.sin(a) * d * 0.7 + t * t * 3 * k
                pygame.draw.circle(ov, (255, 214, 140, int(240 * (1 - t))),
                                   (int(px_), int(py_)), max(1, int((1 + i % 2) * k * 0.6)))
            for i in range(3):  # Rauchpuffs (steigen auf, duennen aus)
                a = i * 2.1 + (ex + ey) * 0.7
                px_ = screen_x + math.cos(a) * t * 7 * k
                py_ = screen_y - t * (10 + i * 5) * k
                pygame.draw.circle(ov, (135, 132, 128, int(85 * (1 - t))),
                                   (int(px_), int(py_)), int((2 + t * 5) * k * 0.7))
        elif art == "blitz" and alter < 0.35:
            # R7 IONEN-KANONE: Kettenblitz — zackiger grüner Lichtbogen von der Mundleuchte zum Ziel
            t = alter / 0.35
            alpha = int(230 * (1 - t))
            x0, y0 = mitte_x, mitte_y + 10
            nx_, ny_ = screen_x - x0, screen_y - y0
            laenge = math.hypot(nx_, ny_) or 1.0
            px_, py_ = -ny_ / laenge, nx_ / laenge  # Senkrechte für die Zigzag-Zähne
            punkte = [(float(x0), float(y0))]
            for i in range(1, 8):  # Zaehne (deterministisch aus ex/ey — kein RNG)
                frac = i / 8.0
                off = math.sin(i * 2.7 + ex * 3.1 + ey * 1.7) * (1 - t) * 11
                punkte.append((x0 + nx_ * frac + px_ * off, y0 + ny_ * frac + py_ * off))
            punkte.append((float(screen_x), float(screen_y)))
            for breite, c in ((5, (90, 230, 170, alpha // 3)),
                              (3, (150, 255, 200, alpha * 2 // 3)),
                              (1, (240, 255, 248, alpha))):
                for i in range(len(punkte) - 1):
                    pygame.draw.line(ov, c, (int(punkte[i][0]), int(punkte[i][1])),
                                     (int(punkte[i + 1][0]), int(punkte[i + 1][1])), breite)
            pygame.draw.circle(ov, (120, 255, 190, alpha), (screen_x, screen_y), int(4 + t * 12), 2)
            pygame.draw.circle(ov, (235, 255, 245, alpha), (screen_x, screen_y), int(2 + t * 5))