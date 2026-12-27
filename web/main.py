"""Einstieg der Browser-Fassung (pygbag). Bauen: siehe web/bauen.py."""
import asyncio
import os
import platform
import traceback

os.environ["SDL_TOUCH_MOUSE_EVENTS"] = "0"  # sonst waere jede Beruehrung auch ein Mausklick, also ein Schuss
import pygame


async def main():
    stil = platform.window.document.documentElement.style
    stil.touchAction = stil.webkitUserSelect = "none"  # Wischen soll nicht die Seite schieben, vergroessern oder Text markieren
    platform.window.document.body.style.background = "#000"  # Raender, falls Bild und Bildschirm nicht ganz zusammenpassen
    pygame.init()
    schirm = pygame.display.set_mode((960, 540))
    schrift = pygame.font.Font(None, 40)
    bild = schrift.render("ROBOTIC APOCALYPSE LÄDT ...", True, (230, 60, 40))
    schirm.blit(bild, bild.get_rect(center=(480, 270)))
    pygame.display.flip()
    await asyncio.sleep(0.05)
    try:
        from src import basis, engine
        from src.spiel import Spiel
        engine.setze_aufloesung("retro")  # Python rechnet im Browser zwei- bis dreimal so lange; F2 stellt schaerfer
        await basis.laufen_async(Spiel())
    except Exception:  # sonst bliebe die Seite ohne jeden Hinweis stehen
        text = traceback.format_exc()
        print(text)
        schirm = pygame.display.set_mode((960, 540))
        for i, zeile in enumerate(text.splitlines()[-18:]):
            schirm.blit(pygame.font.Font(None, 22).render(zeile, True, (255, 200, 190), (30, 0, 0)), (10, 10 + i * 28))
        pygame.display.flip()


asyncio.run(main())
