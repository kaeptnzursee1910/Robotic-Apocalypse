# Robotic Apocalypse

Ego-Shooter in Python und pygame, der sich nach den Regeln von Doom 2 spielt. Grafik, Klang, Musik und Level sind eigene Arbeit.

## Starten

`start.bat` doppelklicken. Beim ersten Mal muss die Umgebung angelegt werden:

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Im Browser

Spielen: https://kaeptnzursee1910.github.io/Robotic-Apocalypse/ (mit Tastatur und Maus oder mit den Fingern, das Laden dauert etwas). Das Bild nimmt die Form des Bildschirms an, von 4:3 (Tablet) bis zum breiten Handy; im Hochformat bleiben oben und unten Ränder. Die Auflösung startet grob, F2 stellt sie schärfer. Esc gibt die Maus frei und pausiert. Spielstände und Bestenliste liegen im Speicher des Browsers.

Auf Tablet und Handy erscheinen nach der ersten Berührung Knöpfe: links ziehen läuft, je weiter, desto schneller, rechts wischen sieht sich um, FEUER schießt und zielt beim Ziehen, WAFFE wechselt, PAUSE öffnet das Menü. Auf dem iPad ist so auch kein Mauszeiger im Bild.

Neu bauen, mit einem Python, in dem `pygbag==0.9.3` installiert ist (Ergebnis in `docs/`):

```powershell
python web/bauen.py
```

## Im Menü

| Taste | Wirkung |
|---|---|
| Leertaste | Spiel starten (Etage 1 bis 6) |
| 1 bis 5 | Schwierigkeit |
| Links/Rechts, Hoch/Runter im Menü | Episode, Schwierigkeit |
| F nach dem Sieg | Mit allen Waffen in die nächste Episode |
| B | Bonus-Episode (Etage 7 und 8, danach Boss-Rush) |
| C | Episode 2 „Außenring“ (elf Karten) |
| G | Episode 3 „Glutkern“ (neun Karten) |
| E | Erfolge |

Nach 25 Sekunden ohne Eingabe führt das Spiel sich selbst vor.

## Im Spiel

| Taste | Wirkung |
|---|---|
| WASD oder Pfeil hoch/runter | Laufen |
| Umschalt | Langsam gehen (Option „Immer rennen“ aus: Rennen) |
| Maus, Q/E oder Pfeil links/rechts | Umsehen |
| Mausklick oder Leertaste | Schießen |
| 1 bis 8, Mausrad | Waffe wählen; 3 wechselt zwischen Super-Schrot und Schrotflinte, 6 zwischen Säge und Faust |
| Tab | Karte mit Etagenbilanz; + und − vergrößern und verkleinern sie |
| P oder Esc | Pause als Menü: W/S oder Pfeile wählen, Leertaste nimmt; dort auch Speichern und Laden auf vier Plätzen; ein belegter Platz wird erst nach Rückfrage ersetzt (F6 speichert sofort). Kurztasten O (Optionen), N (Neustart), Q (Beenden) |
| F6 / F9 | Speichern / Laden |
| F7 | Speicherplatz 1 bis 4 wählen |
| F1, F2, F3, F5 | Auflösung von grob bis scharf |
| F4 | Weiche oder harte Pixel |
| F11 | Vollbild |
| M | Musik an/aus |

Mit Controller (Xbox, PlayStation und ähnliche): linker Stick läuft, je weiter, desto schneller; rechter Stick sieht sich um; RT oder A schießt; LB/RB wechselt die Waffe; Start pausiert; Zurück/Ansicht zeigt die Karte. In Menüs wählen Steuerkreuz oder linker Stick, A nimmt, B geht zurück. Im Browser meldet sich der Controller erst nach dem ersten Knopfdruck. Das Drehtempo folgt der Option „Maus-Empfindlichkeit“.

Türen, Schalter und Aufzüge gehen von selbst an, wenn du sie berührst; auf rot-weiße Zielscheiben musst du schießen. Farbige Türen brauchen den passenden Schlüssel.

Tipp-Codes: `iddqd`, `idkfa`, `idfa`, `iddt` (Karte), `idbehold` mit `v`, `s`, `i`, `r`, `l` oder `a`, `idclev1` bis `idclev32`. Ein Lauf mit Codes zählt nicht für die Bestenliste. Auf „Nightmare“ geht nur `idclev`.

## Nach dem Sieg

B zeigt die Besetzung, N startet New Game+.

