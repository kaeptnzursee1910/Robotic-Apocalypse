"""Atmosphäre pro Etage (Schritt 17) — rein optisch, kein Grid-/Logik-Change.

Drei Bausteine:
1. Etagen-Farbthema: Nebel-Farbe + globale Bildtonung pro Etage (Doom: farbige Sektoren).
   Die Tonung wird vom Renderer als EIN BLEND_RGB_MULT-Fill auf den Welt-Puffer applied
   (C-Speed, ~0,1 ms); der Nebel ersetzt die feste engine-NEBEL-Farbe in den Fog-Bändern.
2. Staubpartikel (~40): world-anchored, driftend, um den Spieler herum (wrap), additive
   helle Punkte im Overlay mit Distanz-Fog und zbuf-Verdeckung.
3. Dampfstöße an Lüftungszellen + gelegentliche Funken an Rohr-/Monitorwänden:
   deterministische Zellen (Hash wie das Deko-Gitter), zeitbasierte Ereignisse.
Zusätzlich (Schritt 19): Portal-Puls — weicher Leerring an Treppen-Portalen.
Alle Helfer cachen ihre Zelllisten pro Etage einmalig.
"""
import math
import random

import pygame

from src import karte, texturen

# ---- Etagen-Farbthema (R31): Nebel-Farbe (Fog-Bänder im Renderer) + multiplikative
# Bildtonung. Datenquelle seit R31: karte.THEMEN — 8 Einträge, Etage 7/8 (NG+)
# erhalten dadurch ein eigenes Violett/Stahl-Theme statt des Zurückfallens auf
# Etage 1/2 (bisheriges % 6 über nur 6 Einträge). Die Werte der Boss-Etagen
# (Indizes 4/5) sind die Originalwerte aus Schritt 17 (unverändert).
# Tonung wird auf den Welt-Puffer multipliziert (Sprite/HUD bleiben ungetönt = lesbar).
NEBEL_ETAGE = tuple(_t["nebel"] for _t in karte.THEMEN)
TONUNG_ETAGE = tuple(_t["tonung"] for _t in karte.THEMEN)

STAUB_ANZAHL = 40
_DAMPF_DAUER = 1.8     # Sekunden pro Dampfstoss
_DAMPF_PERIOD = 9.0    # Pause zwischen Dampfstössen
_FUNK_DAUER = 0.35     # Funken-Burst-Dauer
_FUNK_PERIOD = 6.5     # Basis-Periode der Funken (+ Phasenversatz pro Zelle)


def nebel(etage):
    """Nebel-Farbe der Etage (für die Fog-Bänder des Boden/Decken-Renderers)."""
    return karte.thema(etage)["nebel"]


def tonung(etage):
    """Multiplikative Bildtonung der Etage (Farbfilter)."""
    return karte.thema(etage)["tonung"]


_ton_flaechen = {}


def tonungsflaeche(etage, breite, hoehe):
    """Deckende Tonungs-Fläche für den Welt-Puffer: ein BLEND_RGB_MULT-BLIT (~0,02 ms)
    ist ~30x schneller als Surface.fill mit Blend-Flags (~0,5 ms). Cache nach Etage+Größe
    (selbstinvalidierend bei Auflösungswechsel, Step 16b)."""
    key = (etage, breite, hoehe)
    s = _ton_flaechen.get(key)
    if s is None:
        s = pygame.Surface((breite, hoehe))
        s.fill(tonung(etage))
        _ton_flaechen[key] = s
    return s


# ---- Staub: feste Partikel-Seedreihen (deterministisch), Position wrappt um den Spieler
_staub_seeds = None


def _staub():
    global _staub_seeds
    if _staub_seeds is None:
        rnd = random.Random(1717)
        _staub_seeds = [(rnd.random(), rnd.random(), rnd.random(),
                         (rnd.random() - 0.5) * 0.10, (rnd.random() - 0.5) * 0.10)
                        for _ in range(STAUB_ANZAHL)]
    return _staub_seeds


# ---- Zellen-Auswahl (pro Etage einmalig gescacht): wie das Deko-Gitter deterministisch
_vent_cache, _funk_cache, _portal_cache = {}, {}, {}


def _vor_open_anker(gitter, x, y):
    """Punkt knapp VOR der Wandfläche einer soliden Zelle (Richtung freie Nachbarzelle)."""
    for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < karte.KARTE_BREITE and 0 <= ny < karte.KARTE_HOEHE and gitter[ny][nx] == karte.LEER:
            return (x + 0.5 + dx * 0.56, y + 0.5 + dy * 0.56)
    return None


def ventile(etage):
    """Dampfstoss-Quellen: Wandzellen mit Lüftungsgitter-Deko (wand_deko == 4), max. 5."""
    liste = _vent_cache.get(etage)
    if liste is not None:
        return liste
    g = karte.KARTEN[etage]["gitter"]
    liste = []
    for y in range(karte.KARTE_HOEHE):
        for x in range(karte.KARTE_BREITE):
            if g[y][x] != karte.WAND:
                continue
            if texturen.wand_deko(x, y, etage) != 4:
                continue
            anker = _vor_open_anker(g, x, y)
            if anker:
                liste.append((anker[0], anker[1], (x * 13 + y * 29) % 100 / 10.0))
            if len(liste) >= 5:
                break
        if len(liste) >= 5:
            break
    _vent_cache[etage] = liste
    return liste


def funken_zellen(etage):
    """Funken-Quellen: Wandzellen mit Rohr-(2)- oder Monitor-Deko (3), max. 4."""
    liste = _funk_cache.get(etage)
    if liste is not None:
        return liste
    g = karte.KARTEN[etage]["gitter"]
    liste = []
    for y in range(karte.KARTE_HOEHE):
        for x in range(karte.KARTE_BREITE):
            if g[y][x] != karte.WAND:
                continue
            if texturen.wand_deko(x, y, etage) not in (2, 3):
                continue
            anker = _vor_open_anker(g, x, y)
            if anker:
                liste.append((anker[0], anker[1], (x * 17 + y * 7) % 100 / 10.0))
            if len(liste) >= 4:
                break
        if len(liste) >= 4:
            break
    _funk_cache[etage] = liste
    return liste


def portale(etage):
    """Treppen-Portal-Zellen der Etage (für den Pulseffekt), Anker vor der Fläche."""
    liste = _portal_cache.get(etage)
    if liste is not None:
        return liste
    g = karte.KARTEN[etage]["gitter"]
    liste = []
    for y in range(karte.KARTE_HOEHE):
        for x in range(karte.KARTE_BREITE):
            z = g[y][x]
            if z in (karte.HOCH, karte.RUNTER):
                anker = _vor_open_anker(g, x, y)
                if anker:
                    liste.append((anker[0], anker[1], z == karte.HOCH))
    _portal_cache[etage] = liste
    return liste


# ---- Zeichen (Overlay, additiv wirkend): wird am Ende von engine._welt aufgerufen
def zeichne(ov, zbuf, spiel):
    from src import engine  # lokal: vermeidet Import-Kreis (engine importiert dieses Modul)
    zeit = spiel.zeit
    mitte_x, mitte_y = engine.BREITE / 2, engine.HOEHE / 2

    # --- Staubpartikel (Schritt 17)
    px, py = spiel.pos
    for (h1, h2, h3, vx, vy) in _staub():
        wx = px - 6.0 + (h1 * 12.0 + zeit * vx) % 12.0
        wy = py - 6.0 + (h2 * 12.0 + zeit * vy) % 12.0
        wz = 0.15 + 0.7 * h3 + 0.05 * math.sin(zeit * 0.9 + h1 * 40.0)
        ty, tx = engine._projektion(spiel, wx, wy)
        if ty <= 0.4 or ty >= 10.0:
            continue
        sx = int(mitte_x * (1.0 + tx / ty))
        if sx < 0 or sx >= engine.BREITE or ty >= zbuf[sx]:
            continue
        einheit = engine.HOEHE / ty  # 1 Welt-Höheneinheit in Pixel (bei dieser Distanz)
        sy = int(mitte_y + einheit * (engine._auge - wz))
        a = int(55.0 * (1.0 - ty / 10.0))
        if a > 5:
            pygame.draw.circle(ov, (215, 210, 200, a), (sx, sy), 1 if ty > 4.0 else 2)

    # --- Dampfstöße an Lüftungszellen (Schritt 17)
    for i, (wx, wy, phase) in enumerate(ventile(spiel.etage)):
        t = (zeit + phase) % _DAMPF_PERIOD
        if t > _DAMPF_DAUER:
            continue
        ty, tx = engine._projektion(spiel, wx, wy)
        if ty <= 0.5 or ty >= 11.0:
            continue
        sx = int(mitte_x * (1.0 + tx / ty))
        if sx < 0 or sx >= engine.BREITE or ty >= zbuf[sx]:
            continue
        einheit = engine.HOEHE / ty  # 1 Welt-Höheneinheit in Pixel (Höhen-Scaling)
        basis_y = mitte_y + einheit * (engine._auge - 0.60)  # Gitter Mitte ~ Höhe 0,6
        p = t / _DAMPF_DAUER
        for k in range(3):  # 3 hintereinander gestaffelte Quasten
            pk = p * 1.3 - k * 0.25
            if pk <= 0.0 or pk >= 1.0:
                continue
            rise = pk * einheit * 0.5
            wob = math.sin(pk * 5.0 + i * 2.1) * einheit * 0.06
            r = max(1, int(1 + pk * einheit * 0.09))
            a = int(60.0 * (1.0 - pk) * (1.0 - ty / 12.0))
            if a > 3:
                pygame.draw.circle(ov, (205, 210, 216, a), (sx + int(wob), int(basis_y - rise)), r)

    # --- Gelegentliche Funken an Rohr-/Monitorwänden (Schritt 17)
    for i, (wx, wy, phase) in enumerate(funken_zellen(spiel.etage)):
        periode = _FUNK_PERIOD + (i * 1.7) % 3.0
        t = (zeit + phase * 7.0) % periode
        if t > _FUNK_DAUER:
            continue
        ty, tx = engine._projektion(spiel, wx, wy)
        if ty <= 0.5 or ty >= 10.0:
            continue
        sx = int(mitte_x * (1.0 + tx / ty))
        if sx < 0 or sx >= engine.BREITE or ty >= zbuf[sx]:
            continue
        q = t / _FUNK_DAUER
        einheit = engine.HOEHE / ty
        sy = int(mitte_y + einheit * (engine._auge - 0.65))
        a = int(200.0 * (1.0 - q))
        pygame.draw.circle(ov, (255, 244, 190, a), (sx, sy), max(1, int(einheit * 0.03)))
        for k in range(4):  # kurz auslaufende Funk-Linien
            w = k * math.pi / 2.0 + i * 0.9 + q * 1.5
            laenge = einheit * (0.05 + 0.09 * q)
            pygame.draw.line(ov, (255, 226, 150, int(a * 0.8)),
                             (sx, sy), (sx + math.cos(w) * laenge, sy + math.sin(w) * laenge), 1)

    # --- Portal-Puls (Schritt 19): weicher Leerring an Treppen-Portalen
    puls = 0.5 + 0.5 * math.sin(zeit * 2.6)
    for (wx, wy, hoch) in portale(spiel.etage):
        ty, tx = engine._projektion(spiel, wx, wy)
        if ty <= 0.5 or ty >= 12.0:
            continue
        sx = int(mitte_x * (1.0 + tx / ty))
        if sx < 0 or sx >= engine.BREITE or ty >= zbuf[sx]:
            continue
        einheit = engine.HOEHE / ty
        r = max(3, int(einheit * 0.22))
        sy = int(mitte_y + (engine._auge - 0.5) * engine.HOEHE / ty)
        farbe = (248, 214, 70) if hoch else (226, 186, 60)
        a = int(26 + 30.0 * puls)
        pygame.draw.circle(ov, farbe + (a,), (sx, sy), r, 2)
        pygame.draw.circle(ov, farbe + (max(0, a // 3),), (sx, sy), max(1, r - 3))