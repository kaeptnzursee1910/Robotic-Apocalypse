"""Controller: linker Stick laeuft, rechter dreht. In Menues druecken die Knoepfe die passenden Tasten.
Knopfnummern wie im "Standard Gamepad" der Browser; am PC uebersetzt SDL die Bauarten."""
import math
import sys

import pygame

A, B, LB, RB, RT, ZURUECK, START, HOCH, RUNTER, LINKS, RECHTS = 0, 1, 4, 5, 7, 8, 9, 12, 13, 14, 15
AUS_SDL = {0: A, 1: B, 9: LB, 10: RB, 4: ZURUECK, 6: START, 11: HOCH, 12: RUNTER, 13: LINKS, 14: RECHTS}
PFEILE = {HOCH: pygame.K_UP, RUNTER: pygame.K_DOWN, LINKS: pygame.K_LEFT, RECHTS: pygame.K_RIGHT}
TOT = 0.18  # abgenutzte Sticks stehen in Ruhe nicht genau in der Mitte

# shortcut: nur Controller, die der Browser als "standard" erkennt; andere brauchen eine Knopfbelegung zum Einstellen
JS = """window.controller_lesen = () => {
  for (const g of navigator.getGamepads ? navigator.getGamepads() : [])
    if (g && g.connected && g.mapping === "standard")
      return g.axes.slice(0, 4).join(",") + ";" + g.buttons.map((b, i) => b.pressed || b.value > 0.35 ? i : -1).filter(i => i >= 0).join(",");
  return "";
}"""


def stick(x, y):
    """Tote Zone abziehen; danach waechst die Auslenkung gleichmaessig von 0 bis 1."""
    weg = math.hypot(x, y)
    if weg <= TOT:
        return 0.0, 0.0
    f = min(1.0, (weg - TOT) / (0.95 - TOT)) / weg
    return x * f, y * f


class Controller:
    def __init__(self):
        self.geraet = self.lesen_js = None
        self.achsen, self.knoepfe, self.rad = (0.0, 0.0, 0.0, 0.0), set(), 0

    def _lesen(self):
        """(linker Stick x, y, rechter Stick x, y), gedrueckte Knoepfe."""
        if sys.platform == "emscripten":
            import platform
            if self.lesen_js is None:
                platform.window.eval(JS)
                self.lesen_js = platform.window.controller_lesen
            text = str(self.lesen_js() or "")
            if ";" not in text:
                return (0.0,) * 4, set()
            achsen, knoepfe = text.split(";")
            return tuple(float(a) for a in achsen.split(",")), {int(k) for k in knoepfe.split(",") if k}
        from pygame._sdl2 import controller as sdl
        if not sdl.get_init():
            sdl.init()
        if self.geraet is None or not self.geraet.attached():
            nr = next((i for i in range(pygame.joystick.get_count()) if sdl.is_controller(i)), None)
            self.geraet = None if nr is None else sdl.Controller(nr)
        if self.geraet is None:
            return (0.0,) * 4, set()
        knoepfe = {k for nr, k in AUS_SDL.items() if self.geraet.get_button(nr)}
        if self.geraet.get_axis(pygame.CONTROLLER_AXIS_TRIGGERRIGHT) > 0.35 * 32767:
            knoepfe.add(RT)
        return tuple(self.geraet.get_axis(i) / 32767 for i in range(4)), knoepfe

    def abfragen(self, spiel, spielt):
        """Einmal je Bild. True, wenn gerade jemand den Controller benutzt."""
        self.achsen, knoepfe = self._lesen()
        if not spielt:  # der linke Stick waehlt in Menues wie das Steuerkreuz
            x, y = self.achsen[:2]
            if max(abs(x), abs(y)) > 0.6:
                knoepfe.add((RECHTS if x > 0 else LINKS) if abs(x) > abs(y) else (RUNTER if y > 0 else HOCH))
        neu, self.knoepfe = knoepfe - self.knoepfe, knoepfe
        self.rad = (RB in neu) - (LB in neu) if spielt else 0
        im_spiel = spiel.zustand in ("spiel", "boss_rush")
        for k in neu:
            taste = None
            if spiel.vorfuehrung:
                taste = pygame.K_RETURN
            elif k == START:
                taste = pygame.K_p if im_spiel else pygame.K_RETURN
            elif not spielt:
                taste = pygame.K_RETURN if k == A else PFEILE.get(k)
                if k == B and (im_spiel or spiel.zustand == "menue"):  # auf Endbildschirmen beendet ESC das Programm
                    taste = pygame.K_ESCAPE
            if taste is not None:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=taste, unicode="", mod=0))
        return bool(knoepfe) or any(abs(a) > 0.5 for a in self.achsen)

    def eingabe(self, e):
        """Traegt den Controller in die Eingabe dieses Bilds ein, zusaetzlich zu Tastatur, Maus und Fingern."""
        x, y = stick(*self.achsen[:2])
        if x or y:
            e.stick = x, -y
        dreh = stick(self.achsen[2], 0.0)[0]
        e.drehung = dreh * abs(dreh)  # quadratisch: kleine Ausschlaege zielen fein
        e.klick = e.klick or RT in self.knoepfe or A in self.knoepfe
        e.karte = ZURUECK in self.knoepfe
        e.rad = e.rad or self.rad
