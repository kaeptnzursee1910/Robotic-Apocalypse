"""Robofight starten:  .venv\\Scripts\\python.exe src\\main.py     Selbsttest: src\\main.py --selftest   Demo: src\\main.py --demo"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.autopilot import autopilot  # noqa: E402
from src.basis import laufen  # noqa: E402
from src.spiel import Spiel  # noqa: E402


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    spiel = Spiel()
    if "--selftest" in argv:
        # R11: Selftest laeuft stumm (Musik/SFX) — wie die pytest-Tests
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        # R19: Selftest darf die echte Highscore-Datei nicht anfassen.
        os.environ.setdefault(
            "ROBOFIGHT_HIGHSCORE",
            os.path.join(tempfile.gettempdir(), "robofight_selftest_highscore.json"))
        laufen(spiel, True, lambda n: autopilot(spiel), frames=900)
        ok = spiel.zustand in ("spiel", "gewonnen")
        print("Selbsttest:", "ok" if ok else "FEHLER", f"(Zustand {spiel.zustand}, Punkte {spiel.punkte})")
        return 0 if ok else 1
    if "--demo" in argv:
        os.environ.pop("SDL_VIDEODRIVER", None)
        return laufen(spiel, True, lambda n: autopilot(spiel), frames=10 ** 9)
    return laufen(spiel)


if __name__ == "__main__":
    sys.exit(main())