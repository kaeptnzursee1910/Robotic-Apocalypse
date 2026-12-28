"""Spielrahmen fuer pygame-Spiele (2D): Zustaende, feste Zeitschritte, Eingabe-Objekt, Selbsttest. GEPRUEFTER BAUSTEIN.

Jedes Spiel erbt von SpielBasis und implementiert aktualisiere(dt, e) und zeichne(screen). Der Rahmen kuemmert sich um Menue,
Neustart, Pause (P/ESC im Spiel; ESC beendet aus Menue/Endbildschirmen), Zeit aus dt (nie aus der Systemuhr) und den Selbsttest ohne Fenster.
Zustaende: "menue" -> "spiel" -> "gewonnen" | "verloren" (Leertaste/Enter startet neu).
Eingabe: Eingabe(links, rechts, hoch, runter, aktion, aktion2, drehe_links, drehe_rechts, maus, maus_rel, klick);
in Tests direkt gebaut, im Spiel aus der Tastatur gelesen. (Robofight-Erweiterung: Dreh-Tasten + Maus relativ.)
"""
import asyncio
import os
import sys
from dataclasses import dataclass

import pygame

BREITE, HOEHE = 960, 540
FARBEN = {"hintergrund": (24, 28, 36), "text": (236, 240, 245), "leise": (160, 170, 185), "akzent": (90, 170, 255), "gut": (110, 210, 140),
          "gefahr": (255, 120, 110), "gelb": (245, 200, 80), "flaeche": (44, 52, 66)}


@dataclass
class Eingabe:
    links: bool = False
    rechts: bool = False
    hoch: bool = False
    runter: bool = False
    aktion: bool = False        # Leertaste: springen/schiessen/starten
    aktion2: bool = False       # rennen
    drehe_links: bool = False   # Q / Pfeil links (Robofight)
    drehe_rechts: bool = False  # E / Pfeil rechts (Robofight)
    maus: tuple = (0, 0)
    maus_rel: tuple = (0, 0)    # Mausbewegung seit dem letzten Schritt (Robofight: Umsehen)
    waffe: int = -1             # Waffenauswahl 0..3 (Robofight Schritt 20; -1 = unveraendert)
    rad: int = 0                # Mausrad-Delta dieses Schritts (Robofight Schritt 20)
    klick: bool = False         # Mausklick in diesem Schritt (Flanke)
    stick: tuple = (0.0, 0.0)   # Laufstick (seitlich, vorwaerts), Laenge 0..1: das Tempo waechst linear, 1 = rennen
    drehung: float = 0.0        # Drehstick -1..1
    karte: bool = False         # Kartenknopf am Controller

    @classmethod
    def von_tastatur(cls, klick: bool = False, getippt=(), dauerlauf: bool = False) -> "Eingabe":
        """getippt: seit dem letzten Bild gedrueckte Tasten; schon wieder losgelassene gingen sonst verloren."""
        gedrueckt = pygame.key.get_pressed()

        def k(*tasten):
            return any(gedrueckt[t] or t in getippt for t in tasten)
        return cls(links=k(pygame.K_a), rechts=k(pygame.K_d), hoch=k(pygame.K_w, pygame.K_UP),
                   runter=k(pygame.K_s, pygame.K_DOWN), aktion=k(pygame.K_SPACE),
                   aktion2=k(pygame.K_LSHIFT, pygame.K_RSHIFT) != dauerlauf,  # Dauerlauf: Umschalt geht
                   drehe_links=k(pygame.K_q, pygame.K_LEFT), drehe_rechts=k(pygame.K_e, pygame.K_RIGHT),
                   maus=pygame.mouse.get_pos(), klick=klick)


class SpielBasis:
    TITEL = "Spiel"
    HILFE = "Pfeiltasten/WASD bewegen, Leertaste Aktion, P/ESC Pause"

    def __init__(self, breite: int = BREITE, hoehe: int = HOEHE):
        self.breite, self.hoehe = breite, hoehe
        self.zustand = "menue"
        self.pausiert = False  # R22: Pause-Menue (P/ESC waehrend des Spiels)
        self.zeit = 0.0
        self.punkte = 0
        self._schrift = {}

    # ---- vom Spiel zu ueberschreiben
    def neu(self) -> None:
        """Alles auf Anfang (Spieler, Gegner, Level)."""

    def aktualisiere(self, dt: float, e: Eingabe) -> None:
        """Einen Zeitschritt rechnen."""

    def zeichne(self, screen: pygame.Surface) -> None:
        """Spielbild zeichnen."""

    # ---- Rahmen
    def starte(self) -> None:
        self.neu()
        self.zeit, self.punkte = 0.0, 0
        self.zustand = "spiel"
        self.pausiert = False  # R22: Neustart hebt die Pause auf

    def schritt(self, dt: float, e: Eingabe) -> None:
        if self.zustand in ("spiel", "boss_rush") and not self.pausiert:  # R22/R32: Pause friert die Welt ein
            self.zeit += dt
            self.aktualisiere(dt, e)

    def gewonnen(self) -> None:
        self.zustand = "gewonnen"

    def verloren(self) -> None:
        self.zustand = "verloren"

    def menue_zusatz(self, screen) -> None:
        """R12-Hook: spielindividueller Menue-Inhalt (z. B. Schwierigkeitswahl).
        Standard: nichts. Wird im Menue-Zustand unter dem Start-Hinweis gezeichnet."""

    statistik_wartet = False  # im echten Fenster bleibt die Etagen-Statistik bis zum Tastendruck
    jedes_format = False  # True: zeichnet auf jede Flaeche ab 960x540, nicht nur auf breite x hoehe
    vorfuehrung = False  # Doom: das Titelbild spielt von selbst vor

    def vorfuehrung_starten(self) -> None:
        """Haken: Titelbild-Vorfuehrung (Standard: keine)."""

    def menue_taste(self, key) -> bool:
        """Haken: Menue mit Auswahlliste; True = Taste verbraucht, sonst gilt der Standard."""
        return False

    def menu_eingabe(self, key) -> None:
        """R12-Hook: Tastendruck im Menue-Zustand (KEYDOWN). Standard: ignorieren.
        Robofight nutzt das fuer die Schwierigkeitswahl."""

    def end_zusatz(self, screen) -> None:
        """R13-Hook: spielindividueller Inhalt auf den Endbildschirmen
        (gewonnen/verloren). Standard: nichts."""

    def schnell_eingabe(self, key) -> None:
        """F6/F9: Schnellspeichern/-laden. Standard: nichts."""

    def tipp_eingabe(self, zeichen) -> None:
        """Getippte Zeichen im laufenden Spiel (Robofight: Tipp-Codes)."""

    def end_eingabe(self, key) -> None:
        """R13-Hook: Tastendruck auf einem Endbildschirm (KEYDOWN).
        Standard: ignorieren. Robofight nutzt das fuer New Game+ (N)."""

    def starte_intro(self) -> None:
        """R33-Hook: Startet das Intro. Standard-Spiel ohne Story: direkt ins Spiel."""
        self.starte()

    def schlusstext_weiter(self) -> bool:
        """Textseite nach dem Sieg weiterblaettern; False, wenn keine offen ist."""
        return False

    def intro_weiter(self) -> None:
        """R33-Hook: Naechste Intro-Karte. Standard-Spiel ohne Story: nichts zu tun."""

    def pause_gewechselt(self, pausiert: bool) -> None:
        """R22-Hook: Pause an/aus (nur bei echter Zustandsaenderung aufgerufen).
        Standard: nichts. Robofight stoppt/ startet damit den Soundtrack."""

    def pause_eingabe(self, key) -> bool:
        """R34-Hook: Taste im offenen Pause-Menue zuerst versuchen (z. B. O fuer
        Optionen). Standard: ignorieren. True = verbraucht (die Laufschleife
        tut mit dieser Taste sonst nichts)."""
        return False

    def zeichne_pause(self, screen) -> None:
        """R22: Pause-Overlay mit Weiter/Neustart/Beenden. Vom Spiel ueberschreibbar."""
        dunkel = pygame.Surface((self.breite, self.hoehe), pygame.SRCALPHA)
        dunkel.fill((0, 0, 0, 165))
        screen.blit(dunkel, (0, 0))
        cx, cy = self.breite // 2, self.hoehe // 2
        self.text(screen, "PAUSE", cx, cy - 78, 64, FARBEN["gelb"], True)
        self.text(screen, "W / Leertaste / P / ESC : Weiter", cx, cy - 8, 26, mitte=True)
        self.text(screen, "N : Neustart", cx, cy + 30, 26, mitte=True)
        self.text(screen, "Q / B : Beenden", cx, cy + 66, 26, FARBEN["leise"], True)

    def text(self, screen, s: str, x: int, y: int, groesse: int = 24, farbe=None, mitte: bool = False) -> None:
        if groesse not in self._schrift:
            self._schrift[groesse] = pygame.font.Font(None, groesse)
        bild = self._schrift[groesse].render(str(s), True, farbe or FARBEN["text"])
        screen.blit(bild, bild.get_rect(center=(x, y)) if mitte else (x, y))

    def vorladen(self) -> None:
        """Einmal, sobald das erste Bild steht: Teures hier statt im ersten Spielbild rechnen."""

    def zeichne_alles(self, screen: pygame.Surface) -> None:
        if self.zustand == "menue":
            screen.fill(FARBEN["hintergrund"])
            self.text(screen, self.TITEL, self.breite // 2, self.hoehe // 3, 64, FARBEN["akzent"], True)
            self.text(screen, self.HILFE, self.breite // 2, self.hoehe // 2, 26, FARBEN["leise"], True)
            self.text(screen, "Leertaste startet", self.breite // 2, self.hoehe // 2 + 50, 32, mitte=True)
            self.menue_zusatz(screen)  # R12: z. B. Schwierigkeitsauswahl
            return
        self.zeichne(screen)
        self.text(screen, f"Punkte {self.punkte}", 12, 10, 28)
        if self.zustand in ("spiel", "boss_rush") and self.pausiert:
            self.zeichne_pause(screen)  # R22/R32: Overlay ueber dem eingefrorenen Spielbild
        if self.zustand in ("gewonnen", "verloren"):
            dunkel = pygame.Surface((self.breite, self.hoehe), pygame.SRCALPHA)
            dunkel.fill((0, 0, 0, 150))
            screen.blit(dunkel, (0, 0))
            self.text(screen, "GEWONNEN" if self.zustand == "gewonnen" else "VERLOREN", self.breite // 2, self.hoehe // 2 - 20, 72,
                      FARBEN["gut"] if self.zustand == "gewonnen" else FARBEN["gefahr"], True)
            self.text(screen, f"Punkte {self.punkte} - Leertaste: neues Spiel", self.breite // 2, self.hoehe // 2 + 40, 30, mitte=True)
            self.end_zusatz(screen)  # R13: z. B. New-Game+-Hinweis


def _bildschirmgroesse():
    """Physische Bildschirmgröße für randloses Vollbild. Unter Windows über Win32;
    pygame-Info() kann unter DPI-Skalierung abweichende (virtualisierte) Werte melden."""
    try:
        import ctypes
        u = ctypes.windll.user32
        return (int(u.GetSystemMetrics(0)), int(u.GetSystemMetrics(1)))
    except Exception:
        i = pygame.display.Info()
        return (i.current_w, i.current_h)


def bildmass(breite, hoehe):
    """Zeichenflaeche in der Form des Bildschirms, mindestens 960x540. Hochkant und sehr breit bleiben Balken."""
    form = max(4 / 3, min(2.35, breite / max(1, hoehe)))
    # in 8er-Schritten: Safaris Leisten aendern die Hoehe staendig um ein paar Punkte
    return (BREITE, round(BREITE / form / 8 - 0.01) * 8) if form < 1.77 else (max(BREITE, round(HOEHE * form / 8) * 8), HOEHE)


def _pause_setzen(spiel: "SpielBasis", val: bool) -> None:
    """R22: Pause-Zustand setzen und Hook melden (nur bei echter Aenderung)."""
    if spiel.pausiert != val:
        spiel.pausiert = val
        spiel.pause_gewechselt(val)


def pause_taste(spiel: "SpielBasis", key) -> bool:
    """R22: Tastenlogik der Laufschleife fuer P/ESC + Pause-Menue.
    - Im Spiel: P/ESC schaltet die Pause um.
    - Aus Menue/Endbildschirmen: ESC beendet (altes Verhalten); die anderen
      Pause-Tasten werden ignoriert.
    - Pause-Menue: P/ESC = Weiter, N = Neustart, Q/B = Beenden; Auswahl mit W/S und Leertaste/Enter in pause_eingabe.
    Rueckgabe True = Laufschleife beenden, sonst False."""
    if key == pygame.K_ESCAPE and spiel.zustand not in ("spiel", "boss_rush"):
        return True
    if key not in (pygame.K_p, pygame.K_ESCAPE, pygame.K_w, pygame.K_UP,
                   pygame.K_SPACE, pygame.K_RETURN, pygame.K_n, pygame.K_q, pygame.K_b,
                   # R34: Optionen-Menue (O umschalten, W/S waehlen, A/D aendern)
                   pygame.K_o, pygame.K_a, pygame.K_s, pygame.K_d,
                   pygame.K_LEFT, pygame.K_RIGHT, pygame.K_DOWN):
        return False
    if spiel.zustand not in ("spiel", "boss_rush"):
        return False
    if spiel.pausiert:
        if spiel.pause_eingabe(key):
            return False  # R34: Optionen-Menue hat die Taste verbraucht
        if key in (pygame.K_w, pygame.K_UP, pygame.K_SPACE, pygame.K_RETURN):
            _pause_setzen(spiel, False)  # Weiter
        elif key == pygame.K_n:
            spiel.starte()  # Neustart (starte hebt die Pause auf; Musik startet _etage_laden neu)
        elif key in (pygame.K_q, pygame.K_b):
            return True  # Beenden
        elif key in (pygame.K_p, pygame.K_ESCAPE):
            _pause_setzen(spiel, False)  # Weiter (Toggle)
        return False
    if key in (pygame.K_p, pygame.K_ESCAPE):
        _pause_setzen(spiel, True)  # Pause an
    return False


def schmelzen(ziel, alt, bild):
    """Doom-Uebergang: Streifen des alten Bilds rutschen versetzt nach unten. Naechstes Bild oder 0 = fertig."""
    b, h = ziel.get_size()
    streifen, offen, versatz = 8, False, 7
    for i, x in enumerate(range(0, b, streifen)):
        versatz = max(0, min(15, versatz + (i * i * 7 + i * 13) % 3 - 1))
        y = max(0, bild - versatz) ** 2 * 0.55
        if y < h:
            offen = True
            ziel.blit(alt, (x, int(y)), (x, 0, streifen, h - int(y)))
    return bild + 1 if offen else 0


WEB = sys.platform == "emscripten"  # Browser-Fassung, siehe web/
VORFUEHRUNG_NACH = 25000  # ms Ruhe im Menue


def _seite():
    """Das document der Browser-Seite; die pygbag-Fassung von platform reicht es durch."""
    import platform
    return platform.window.document


def takt(rest: float, ms: float) -> tuple:
    """Faellige Schritte zu 1/60 s und der Zeitrest fuers naechste Bild; ohne ihn liefe das Spiel bei 45 Bildern/s zu langsam."""
    rest += ms * 0.06
    schritte = round(rest)
    return schritte, rest - schritte


def laufen(spiel: SpielBasis, selftest: bool = False, skript=None, frames: int = 600) -> int:
    return asyncio.run(laufen_async(spiel, selftest, skript, frames))


async def laufen_async(spiel: SpielBasis, selftest: bool = False, skript=None, frames: int = 600) -> int:
    """Hauptschleife mit festem Zeitschritt 1/60 s. selftest=True: ohne Fenster, skript(frame) -> Eingabe liefert die Eingaben.
    Rueckgabe 0 = ok."""
    if selftest:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    pygame.init()
    screen = pygame.display.set_mode((spiel.breite, spiel.hoehe))
    pygame.display.set_caption(spiel.TITEL)
    gefangen = False
    szene, alt_bild, schmelz = None, None, 0  # Schmelz-Uebergang zwischen Szenen (Doom)
    uhr = pygame.time.Clock()
    dt, n, laeuft, nachholen, rest = 1.0 / 60.0, 0, True, 0, 0.0
    maus_da = False  # nur im Browser: ist der Mauszeiger gerade eingefangen?
    from src.controller import Controller
    from src.finger import Finger
    finger, controller = Finger(), Controller()
    mass = (spiel.breite, spiel.hoehe)

    def spielt():
        return spiel.zustand in ("spiel", "boss_rush") and not spiel.pausiert and not spiel.vorfuehrung
    # Vollbild-Umschaltung (Robofight-Erweiterung: F11) — reinenes Fensterthema, Kerl bleibt unberuehrt
    fs_text, fs_bis = "", -1
    fs_font = None
    fs_vollbild = False
    _sdl_vollb = None
    _fs_pos = None
    puffer_screen = None
    regung = pygame.time.get_ticks()  # letzte Eingabe: nach Ruhe im Menue startet die Vorfuehrung
    spiel.statistik_wartet = not selftest
    if selftest:
        spiel.starte()
    while laeuft:
        klick = False
        rad = 0
        getippt = set()
        if spiel.jedes_format and not selftest:
            alt = mass
            if WEB:
                import platform
                mass = bildmass(platform.window.innerWidth, platform.window.innerHeight)
                if mass != alt:
                    pygame.display.set_mode(mass)
                    platform.window.window_resize()  # pygbag passt die Seite an das neue Seitenverhaeltnis an
            else:
                mass = bildmass(*pygame.display.get_surface().get_size())
            if mass != alt:
                schmelz, puffer_screen, finger.groesse = 0, None, mass
        if not selftest and controller.abfragen(spiel, spielt()):
            regung = pygame.time.get_ticks()
        for ev in pygame.event.get():
            if ev.type == pygame.KEYDOWN:
                getippt.add(ev.key)
            elif WEB and ev.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                regung = pygame.time.get_ticks()
                finger.ereignis(ev, spielt(), spiel.vorfuehrung)
            if ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEMOTION):
                regung = pygame.time.get_ticks()
            if ev.type == pygame.QUIT:
                laeuft = False
            elif spiel.vorfuehrung and ev.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN):
                spiel.vorfuehrung_beenden()  # beliebige Taste, sonst nichts
            elif ev.type == pygame.KEYDOWN and spiel.zustand == "menue" and spiel.menue_taste(ev.key):
                pass
            elif ev.type == pygame.KEYDOWN and pause_taste(spiel, ev.key):
                laeuft = False  # R22: ESC aus Menue/Ende, oder Q/B im Pause-Menue
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11 and WEB:
                if _seite().fullscreenElement:
                    _seite().exitFullscreen()
                else:
                    _seite().documentElement.requestFullscreen()
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11 and not selftest:
                # Randloses Vollbild über SDL-Fenstereigenschaften (pygame._sdl2):
                # wechselt weder den Monitor-Modus (toggle_fullscreen crasht auf
                # manchen Systemen mit DISP_CHANGE_FAILED) noch braucht es den
                # SCALED-Renderer. Bildschirmgröße kommt von GetSystemMetrics
                # (physisch; pygame-Info() kann bei DPI-Skalierung falsch sein).
                # Die Zeichen-Pipeline unten skaliert bei abweichender
                # Flächengröße ohnehin auf die Spielauflösung.
                try:
                    if _sdl_vollb is None:
                        from pygame._sdl2 import video as _vid
                        _sdl_vollb = _vid.Window.from_display_module()
                    if not fs_vollbild:
                        _fs_pos = _sdl_vollb.position
                        _sdl_vollb.resizable = True
                        _sdl_vollb.borderless = True
                        _sdl_vollb.position = (0, 0)
                        _sdl_vollb.size = _bildschirmgroesse()
                        fs_vollbild = True
                        fs_text = "VOLLBILD AN (F11)"
                    else:
                        _sdl_vollb.size = (spiel.breite, spiel.hoehe)
                        _sdl_vollb.position = _fs_pos
                        _sdl_vollb.borderless = False
                        fs_vollbild = False
                        fs_text = "FENSTER (F11)"
                except Exception:
                    fs_text = "VOLLBILD NICHT MÖGLICH"
                fs_bis = n + 90  # ~1,5 s Hinweis
            elif ev.type == pygame.KEYDOWN and ev.key in (pygame.K_F6, pygame.K_F7, pygame.K_F9):
                spiel.schnell_eingabe(ev.key)
            elif ev.type == pygame.KEYDOWN and ev.key in (pygame.K_SPACE, pygame.K_RETURN):
                # R33: Menue -> Intro-Karten -> Spiel; sonst Neustart
                if spiel.zustand == "menue":
                    spiel.starte_intro()
                elif spiel.zustand == "intro":
                    spiel.intro_weiter()
                elif spiel.zustand == "besetzung":
                    spiel.besetzung_schuss()
                elif spiel.schlusstext_weiter():
                    pass
                elif spiel.zustand not in ("spiel", "boss_rush"):
                    spiel.starte()
            elif ev.type == pygame.KEYDOWN and spiel.zustand in ("spiel", "boss_rush") and ev.unicode:
                spiel.tipp_eingabe(ev.unicode)
            elif ev.type == pygame.KEYDOWN and spiel.zustand == "menue":
                spiel.menu_eingabe(ev.key)  # R12: Menue-Aktionen (Schwierigkeitswahl)
            elif ev.type == pygame.KEYDOWN and spiel.zustand in ("gewonnen", "verloren", "besetzung"):
                spiel.end_eingabe(ev.key)  # R13: Endbildschirm-Aktionen (z. B. New Game+)
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                klick = True
            elif ev.type == pygame.MOUSEWHEEL:  # Waffencyklus (Robofight Schritt 20)
                rad += ev.y
        screen = pygame.display.get_surface()
        mx, my = pygame.mouse.get_rel()
        # Doom: gehaltene linke Maustaste feuert dauerhaft (ein Klick zwischen zwei Bildern zaehlt mit)
        e = skript(n) if (selftest and skript) else Eingabe.von_tastatur(
            klick or pygame.mouse.get_pressed()[0], getippt, getattr(spiel, "optionen", {}).get("dauerlauf", False))
        if spiel.vorfuehrung:
            e = spiel.vorfuehrung_eingabe()
            regung = pygame.time.get_ticks()  # danach erst wieder eine Weile das Titelbild
        elif not selftest and spiel.zustand == "menue" and pygame.key.get_focused() and pygame.time.get_ticks() - regung > VORFUEHRUNG_NACH:
            spiel.vorfuehrung_starten()
        # Maus nur im laufenden Spiel fangen: in Menue, Pause und Hintergrund bleibt sie frei
        fangen = not selftest and pygame.key.get_focused() and spiel.zustand in ("spiel", "boss_rush") \
            and not getattr(spiel, "pausiert", False) and not spiel.vorfuehrung
        e.maus_rel = (mx, my) if (gefangen or selftest) else (0, 0)
        if fangen != gefangen:
            pygame.event.set_grab(fangen)
            pygame.mouse.set_visible(not fangen)
            if WEB:  # pygame blendet den Zeiger nur ueber dem Spielbild aus, nicht auf den Raendern der Seite
                _seite().documentElement.style.cursor = "none" if fangen else ""
            pygame.mouse.get_rel()  # Sprung beim Umschalten verwerfen
            gefangen = fangen
        if not selftest and screen is not None and not spiel.vorfuehrung:
            if e.waffe < 0:  # Zahlentasten 1..8 pollen (Schritt 20; R7: 5.; R17: 6. = Saege; R27: 7. = Plasma; R28: 8. = Railgun)
                kp = pygame.key.get_pressed()
                for i in range(8):
                    if kp[pygame.K_1 + i] or pygame.K_1 + i in getippt:
                        e.waffe = i
                        break
            e.rad = rad
            if spielt():
                finger.eingabe(e)
                controller.eingabe(e)
        rad = 0
        if schmelz:  # die Welt wartet, bis das alte Bild abgelaufen ist
            schmelz += nachholen  # bei wenig Bildern je Sekunde dauerte die Blende sonst ein Vielfaches
            nachholen = 0
        else:
            spiel.schritt(dt, e)
        for _ in range(nachholen):  # langsames Bild: Spielzeit bleibt Echtzeit statt Zeitlupe
            e.maus_rel, e.rad = (0, 0), 0
            spiel.schritt(dt, e)
        # Draw to a buffer of fixed size if the display surface has a different
        # size than the game resolution (e.g. fullscreen with DPI scaling),
        # then scale it up — content always fills the entire screen correctly.
        ziel = screen
        if screen is None:
            break
        if screen.get_size() != mass:
            if puffer_screen is None:
                puffer_screen = pygame.Surface(mass)
            ziel = puffer_screen
        neu = (spiel.zustand, getattr(spiel, "etage", 0), getattr(spiel, "_intermission", None) is None)
        if not selftest and szene not in (None, neu) and spiel.zustand != "verloren":  # Tod: erst umfallen
            alt_bild, schmelz = ziel.copy(), 1
        szene = neu
        spiel.zeichne_alles(ziel)
        if schmelz:
            schmelz = schmelzen(ziel, alt_bild, schmelz)
        elif not spiel.vorfuehrung:
            finger.zeichne(ziel, spielt())
        if fs_text and n < fs_bis:
            if fs_font is None:
                fs_font = pygame.font.Font(None, 22)
            hb = fs_font.render(fs_text, True, (236, 240, 245))
            ziel.blit(hb, hb.get_rect(center=(ziel.get_width() // 2, 8)))
        elif fs_text:
            fs_text = ""
        if ziel is not screen:
            skaliert = pygame.transform.scale(ziel, screen.get_size())
            screen.fill((0, 0, 0))
            screen.blit(skaliert, (0, 0))
        pygame.display.flip()
        if n == 0 and not selftest:
            spiel.vorladen()
        ms = uhr.tick(0 if selftest or WEB else 60)
        if WEB:
            await asyncio.sleep(0)  # der Browser zeigt das Bild und gibt den Takt vor
            maus_weg, maus_da = maus_da, bool(_seite().pointerLockElement)
            if maus_weg and not maus_da and gefangen:  # ESC nimmt sich der Browser: er gibt nur die Maus frei
                _pause_setzen(spiel, True)
            if not laeuft:  # eine Seite kann sich nicht beenden: zurueck ins Titelbild
                _pause_setzen(spiel, False)
                spiel.zustand, laeuft = "menue", True
        schritte, rest = takt(rest, ms)
        while WEB and schritte < 1:  # schneller Bildschirm (120 Hz): warten, sonst liefe das Spiel doppelt so schnell
            await asyncio.sleep(0)
            schritte, rest = takt(rest, uhr.tick())
        nachholen = 0 if selftest else max(0, min(2, schritte - 1))
        n += 1
        if selftest and n >= frames:
            laeuft = False
    pygame.quit()
    return 0


def start(spiel_klasse, skript=None, argv=None) -> int:
    """Standard-main: python spiel.py [--selftest]."""
    selftest = "--selftest" in (argv if argv is not None else sys.argv[1:])
    return laufen(spiel_klasse(), selftest, skript)