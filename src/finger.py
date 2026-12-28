"""Fingersteuerung der Browser-Fassung (Tablet, Handy): links laufen, rechts umsehen, dazu Knoepfe.
Erscheint erst nach der ersten Beruehrung; in Menues druecken die Knoepfe die passenden Tasten."""
import math

import pygame

BREITE, HOEHE = 960, 540
STICK_BIS = 400        # links davon beginnt der Laufstick, rechts davon das Umsehen
TOT, RENNEN = 14, 75   # Auslenkung des Sticks in Pixeln
DREHUNG = 2.6          # ein Finger hat weniger Weg als eine Maus

# Name: (x, y, Radius, Taste)
IM_SPIEL = {"FEUER": (868, 376, 58, None), "WAFFE": (884, 254, 36, None), "PAUSE": (912, 44, 32, pygame.K_p)}
IM_MENUE = {"hoch": (750, 318, 34, pygame.K_UP), "runter": (750, 442, 34, pygame.K_DOWN), "links": (688, 380, 34, pygame.K_LEFT),
            "rechts": (812, 380, 34, pygame.K_RIGHT), "OK": (900, 330, 42, pygame.K_RETURN), "ZURÜCK": (900, 436, 42, pygame.K_ESCAPE)}
PFEILE = {"hoch": -90, "runter": 90, "links": 180, "rechts": 0}


def _knopf(knoepfe, x, y):
    return next((n for n, (kx, ky, r, _) in knoepfe.items() if math.hypot(x - kx, y - ky) <= r * 1.15), None)


class Finger:
    groesse = (BREITE, HOEHE)  # tatsaechliche Zeichenflaeche

    def __init__(self):
        self.an = False
        self.finger = {}  # Fingernummer -> [Rolle, Start-x, Start-y, x, y]
        self.dreh, self.rad, self.klick = 0.0, 0, False
        self._bilder = {}

    def _knoepfe(self, spielt):
        """Die Knoepfe bleiben am rechten Rand, alle ausser PAUSE auch am unteren."""
        dx, dy = self.groesse[0] - BREITE, self.groesse[1] - HOEHE
        return {n: (x + dx, y + dy * (n != "PAUSE"), r, t) for n, (x, y, r, t) in (IM_SPIEL if spielt else IM_MENUE).items()}

    def ereignis(self, ev, spielt, vorfuehrung=False):
        x, y = ev.x * self.groesse[0], ev.y * self.groesse[1]
        if ev.type == pygame.FINGERUP:
            self.finger.pop(ev.finger_id, None)
        elif ev.type == pygame.FINGERMOTION and ev.finger_id in self.finger:
            f = self.finger[ev.finger_id]
            if f[0] != "stick":  # auch vom Feuerknopf aus: zielen und schiessen mit einem Daumen
                self.dreh += (x - f[3]) * DREHUNG
            f[3:] = x, y
        elif ev.type == pygame.FINGERDOWN:
            war_an, self.an = self.an, True
            knoepfe = self._knoepfe(spielt)
            name = _knopf(knoepfe, x, y)
            taste = knoepfe[name][3] if name else None
            if vorfuehrung:
                taste = pygame.K_RETURN  # beendet nur die Vorfuehrung
            elif not war_an:
                return  # die erste Beruehrung blendet die Knoepfe ein, niemand hat sie schon gesehen
            if taste is not None:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=taste, unicode="", mod=0))
            elif name == "WAFFE":
                self.rad = 1
            elif spielt:
                self.klick |= name == "FEUER"
                self.finger[ev.finger_id] = [name or ("stick" if x < STICK_BIS * self.groesse[0] / BREITE else "blick"), x, y, x, y]

    def eingabe(self, e):
        """Traegt die Finger in die Eingabe dieses Bilds ein, zusaetzlich zu Tastatur und Maus."""
        for rolle, x0, y0, x, y in self.finger.values():
            weg = math.hypot(x - x0, y - y0)
            if rolle == "stick" and weg > TOT:
                dx, dy = (x - x0) / weg, (y - y0) / weg
                e.links, e.rechts = e.links or dx < -0.38, e.rechts or dx > 0.38
                e.hoch, e.runter = e.hoch or dy < -0.38, e.runter or dy > 0.38
                e.aktion2 = weg > RENNEN  # der Stick bestimmt das Tempo, auch bei Dauerlauf
        e.klick = e.klick or self.klick or any(f[0] == "FEUER" for f in self.finger.values())
        e.maus_rel = (e.maus_rel[0] + self.dreh, e.maus_rel[1])
        e.rad = e.rad or self.rad
        self.dreh, self.rad, self.klick = 0.0, 0, False

    def _bild(self, name, r):
        if (name, r) not in self._bilder:
            b = pygame.Surface((2 * r, 2 * r), pygame.SRCALPHA)
            pygame.draw.circle(b, (20, 10, 10, 110), (r, r), r)
            pygame.draw.circle(b, (255, 190, 90, 170), (r, r), r, 3)
            if name in PFEILE:
                w = math.radians(PFEILE[name])
                pygame.draw.polygon(b, (255, 220, 160, 220), [(r + r * 0.5 * math.cos(w + v), r + r * 0.5 * math.sin(w + v)) for v in (0, 2.2, -2.2)])
            elif name:
                t = pygame.font.Font(None, 24).render(name, True, (255, 220, 160))
                b.blit(t, t.get_rect(center=(r, r)))
            self._bilder[name, r] = b
        return self._bilder[name, r]

    def zeichne(self, ziel, spielt):
        if not self.an:
            return
        for name, (x, y, r, _) in self._knoepfe(spielt).items():
            ziel.blit(self._bild(name, r), (x - r, y - r))
        for rolle, x0, y0, x, y in self.finger.values() if spielt else ():
            if rolle == "stick":
                weg = max(1.0, math.hypot(x - x0, y - y0) / RENNEN)
                ziel.blit(self._bild("", RENNEN), (x0 - RENNEN, y0 - RENNEN))
                ziel.blit(self._bild("", 30), (x0 + (x - x0) / weg - 30, y0 + (y - y0) / weg - 30))
