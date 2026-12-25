# -*- coding: utf-8 -*-
"""
DIAGNOSTICS — проверка модулей и оборудования M5StickS3 (UIFlow2).

Запустите этот скрипт в UIFlow2 (Custom Python), чтобы проверить, что на
вашей прошивке доступны все нужные модули и API, на которые опирается
main.py. Результат выводится на экран и в консоль (print).

Это НЕ медиаплеер, а только проверка совместимости. Ничего не перезаписывает.
"""

import M5
from M5 import BtnA, BtnB
import time
import os
import gc
import sys

BLACK = 0x000000
WHITE = 0xFFFFFF
GREEN = 0x40C040
RED = 0xFF5050
GRAY = 0x9A9A9A

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("OK  " if ok else "FAIL") + "  " + name + (("  -> " + detail) if detail else ""))


def report():
    M5.Lcd.fillScreen(BLACK)
    y = 2
    font = M5.Lcd.FONTS.Montserrat12
    for name, ok, detail in results:
        color = GREEN if ok else RED
        M5.Lcd.setTextColor(color, BLACK)
        M5.Lcd.drawString(("+" if ok else "-") + " " + name[:40], 2, y, font)
        y += 16
        if y > 120:
            break
    print("\n=== SUMMARY ===")
    n_ok = sum(1 for _, ok, _ in results if ok)
    print("passed {}/{}".format(n_ok, len(results)))


def main():
    M5.begin()
    M5.Lcd.setRotation(1)  # горизонтальная ориентация 240x135
    M5.Lcd.fillScreen(BLACK)
    M5.Lcd.setTextColor(WHITE, BLACK)
    M5.Lcd.drawString("DIAGNOSTICS...", 2, 2, M5.Lcd.FONTS.Montserrat14)

    # --- плата / экран ---
    try:
        w, h = M5.Lcd.width(), M5.Lcd.height()
        check("Display size", w > 0 and h > 0, "{}x{}".format(w, h))
    except Exception as e:
        check("Display size", False, str(e))

    # --- шрифты ---
    try:
        fonts = dir(M5.Lcd.FONTS)
        has14 = "Montserrat14" in fonts
        has18 = "Montserrat18" in fonts
        check("Fonts Montserrat14/18", has14 and has18,
              "14={} 18={}".format(has14, has18))
    except Exception as e:
        check("Fonts Montserrat14/18", False, str(e))

    # --- методы отрисовки изображений ---
    for meth in ("drawJpg", "drawPng", "drawBmp", "drawImage"):
        try:
            check("M5.Lcd." + meth, hasattr(M5.Lcd, meth))
        except Exception as e:
            check("M5.Lcd." + meth, False, str(e))

    # --- кнопки ---
    for name, obj in (("BtnA", BtnA), ("BtnB", BtnB)):
        try:
            ok = all(hasattr(obj, m) for m in
                     ("wasPressed", "wasReleased", "isPressed", "wasHold"))
            check(name + " methods", ok)
        except Exception as e:
            check(name + " methods", False, str(e))

    # --- audio.Player ---
    try:
        from audio import Player
        check("audio.Player import", True)
        p = Player(None)
        for m in ("play", "stop", "pause", "resume", "set_vol", "get_state",
                  "is_playing", "pos"):
            check("Player." + m, hasattr(p, m))
    except ImportError:
        check("audio.Player import", False, "ImportError (нет ADF-стека)")
    except Exception as e:
        check("audio.Player import", False, str(e))

    # --- network (Wi-Fi) ---
    try:
        import network
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)
        check("network.WLAN", True)
        check("WLAN.isconnected", hasattr(wlan, "isconnected"))
    except Exception as e:
        check("network.WLAN", False, str(e))

    # --- HTTP-модуль ---
    try:
        import requests2
        check("requests2", True)
    except ImportError:
        check("requests2", False, "ImportError")
    except Exception as e:
        check("requests2", False, str(e))

    # --- ssl / socket (для потоковой загрузки) ---
    try:
        import ssl, socket
        check("ssl/socket", True)
    except Exception as e:
        check("ssl/socket", False, str(e))

    # --- файловая система ---
    try:
        st = os.statvfs("/flash")
        free_kb = st[0] * st[3] // 1024
        check("Flash free", free_kb > 0, "{} KB free".format(free_kb))
    except Exception as e:
        check("Flash free", False, str(e))

    # --- память ---
    gc.collect()
    check("RAM free", gc.mem_free() > 0, "{} B free".format(gc.mem_free()))
    try:
        import micropython
        check("micropython.mem_info", True)
        micropython.mem_info()
    except Exception:
        check("micropython.mem_info", False)

    # --- вывод итогов ---
    report()


try:
    main()
except Exception as e:
    print("DIAG FATAL:", e)
    sys.print_exception(e)
