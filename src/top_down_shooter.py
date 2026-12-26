"""Top-Down-Shooter: Bewegung in 8 Richtungen, Zielen mit der Maus, Schiessen, Gegnerwellen, Leben, Punkte. GEPRUEFTER BAUSTEIN.

Steuerung: WASD/Pfeile bewegen, Maus zielt, Leertaste oder Mausklick schiesst. Ziel: 3 Wellen ueberleben.
Vektoren statt Winkel (pygame.Vector2), Zeit nur aus dt, Schussrate ueber Abklingzeit.
"""
import math
import random

import pygame
from pygame import Vector2

from src.basis import FARBEN, SpielBasis, start

TEMPO = 260.0
SCHUSS_TEMPO = 620.0
ABKLING = 0.18
WELLEN = 3


_VERLAUF = {}


def verlauf(screen, oben, unten):
    """Senkrechter Farbverlauf als Hintergrund (einmal berechnet, dann nur kopiert)."""
    schluessel = (screen.get_size(), oben, unten)
    if schluessel not in _VERLAUF:
        w, h = screen.get_size()
        f = pygame.Surface((w, h))
        for y in range(h):
            t = y / max(1, h - 1)
            f.fill(tuple(int(oben[i] + (unten[i] - oben[i]) * t) for i in range(3)), (0, y, w, 1))
        _VERLAUF[schluessel] = f
    screen.blit(_VERLAUF[schluessel], (0, 0))


class Spiel(SpielBasis):
    TITEL = "Top-Down-Shooter"
    HILFE = "WASD bewegen, Maus zielt, Leertaste/Klick schiesst, 3 Wellen ueberleben"

    def neu(self) -> None:
        self.zufall = random.Random(7)
        self.pos = Vector2(self.breite / 2, self.hoehe / 2)
        self.ziel = Vector2(self.breite / 2 + 100, self.hoehe / 2)
        self.schuesse = []      # [pos, richtung]
        self.gegner = []        # [pos, leben]
        self.welle = 0
        self.leben = 5
        self.abkling = 0.0
        self.unverwundbar = 0.0
        self._naechste_welle()

    def _naechste_welle(self) -> None:
        self.welle += 1
        for _ in range(4 + 3 * self.welle):
            seite = self.zufall.choice("lrob")
            x = {"l": -20, "r": self.breite + 20}.get(seite, self.zufall.uniform(0, self.breite))
            y = {"o": -20, "b": self.hoehe + 20}.get(seite, self.zufall.uniform(0, self.hoehe))
            self.gegner.append([Vector2(x, y), 2 if self.welle > 1 else 1])

    def aktualisiere(self, dt: float, e) -> None:
        richtung = Vector2(e.rechts - e.links, e.runter - e.hoch)
        if richtung.length_squared():
            self.pos += richtung.normalize() * TEMPO * dt
        self.pos.x = max(12, min(self.breite - 12, self.pos.x))
        self.pos.y = max(12, min(self.hoehe - 12, self.pos.y))
        if e.maus != (0, 0):
            self.ziel = Vector2(e.maus)
        self.abkling -= dt
        self.unverwundbar -= dt
        if (e.aktion or e.klick) and self.abkling <= 0:
            zeig = self.ziel - self.pos
            if zeig.length_squared() < 1:
                zeig = Vector2(1, 0)
            self.schuesse.append([Vector2(self.pos), zeig.normalize()])
            self.abkling = ABKLING
        for s in self.schuesse:
            s[0] += s[1] * SCHUSS_TEMPO * dt
        self.schuesse = [s for s in self.schuesse if -20 < s[0].x < self.breite + 20 and -20 < s[0].y < self.hoehe + 20]
        for g in self.gegner:
            zu = self.pos - g[0]
            if zu.length_squared():
                g[0] += zu.normalize() * (80 + 25 * self.welle) * dt
        for s in list(self.schuesse):
            for g in self.gegner:
                if (s[0] - g[0]).length() < 16:
                    g[1] -= 1
                    self.schuesse.remove(s)
                    if g[1] <= 0:
                        self.gegner.remove(g)
                        self.punkte += 10 * self.welle
                    break
        if self.unverwundbar <= 0:
            for g in self.gegner:
                if (self.pos - g[0]).length() < 20:
                    self.leben -= 1
                    self.unverwundbar = 1.0
                    self.gegner.remove(g)
                    break
        if self.leben <= 0:
            self.verloren()
        elif not self.gegner:
            if self.welle >= WELLEN:
                self.gewonnen()
            else:
                self._naechste_welle()

    def zeichne(self, screen) -> None:
        verlauf(screen, (36, 42, 60), (14, 16, 24))
        for x in range(0, self.breite, 60):
            pygame.draw.line(screen, (38, 44, 56), (x, 0), (x, self.hoehe))
        for y in range(0, self.hoehe, 60):
            pygame.draw.line(screen, (38, 44, 56), (0, y), (self.breite, y))
        for g in self.gegner:
            pygame.draw.circle(screen, (220, 90, 90) if g[1] > 1 else (240, 140, 100), g[0], 13)
        for s in self.schuesse:
            pygame.draw.circle(screen, FARBEN["gelb"], s[0], 4)
        blink = self.unverwundbar > 0 and int(self.zeit * 12) % 2 == 0
        if not blink:
            pygame.draw.circle(screen, FARBEN["akzent"], self.pos, 14)
            zeig = (self.ziel - self.pos)
            if zeig.length_squared():
                pygame.draw.line(screen, (255, 255, 255), self.pos, self.pos + zeig.normalize() * 24, 4)
        pygame.draw.circle(screen, (255, 255, 255), self.ziel, 6, 1)
        self.text(screen, f"Leben {self.leben}   Welle {self.welle}/{WELLEN}", self.breite - 260, 10, 28)


def skript(frame: int):
    from src.basis import Eingabe
    w = math.sin(frame / 50.0)
    return Eingabe(rechts=w > 0.3, links=w < -0.3, hoch=math.cos(frame / 70.0) > 0.4, runter=math.cos(frame / 70.0) < -0.4, aktion=True,
                   maus=(480 + int(300 * math.cos(frame / 20.0)), 270 + int(200 * math.sin(frame / 20.0))))


if __name__ == "__main__":
    raise SystemExit(start(Spiel, skript))
