# -*- coding: utf-8 -*-
"""
M5 CLOUD MEDIA PLAYER
=====================
M5Stack M5StickS3 (SKU K150)  —  UIFlow2 / MicroPython

Облачный медиаплеер. Фотографии и музыка хранятся в GitHub-репозитории.
Устройство само находит файлы через GitHub REST API. Никакой подготовки
медиафайлов не требуется: просто загрузите фото/треки в папки images/ и
music/ репозитория и нажмите Commit.

Управление (полностью аппаратное, без тач-интерфейса):
  BtnA (передняя) короткое   — повторить текущий трек (или начать первый)
  BtnA (передняя) длинное    — следующий трек
  BtnB (боковая)  короткое   — следующая фотография
  BtnB (боковая)  длинное    — вкл/выкл автопрокрутку фото
  BtnA + BtnB (удержание 2с) — обновить списки с GitHub

ВАЖНО: не храните настоящий пароль Wi-Fi в GitHub. Пароль задаётся в
локальной конфигурации ниже (или в отдельном файле config.py на устройстве).
"""

import M5
from M5 import BtnA, BtnB
import time
import os
import gc
import network
import socket
import ssl
import requests2


# =====================================================================
# 1. CONFIGURATION
# =====================================================================
# Всё, что нужно править пользователю, собрано здесь. При желании можно
# вынести настройки в отдельный файл config.py на устройстве — он будет
# импортирован и переопределит значения ниже (см. config.example.py).
CONFIG = {
    # --- Wi-Fi (локальные секреты, НЕ в GitHub) ---
    "WIFI_SSID": "YOUR_WIFI_SSID",
    "WIFI_PASSWORD": "YOUR_WIFI_PASSWORD",

    # --- GitHub (публичный репозиторий с медиафайлами) ---
    "GITHUB_USER": "rgromadsky-cpu",
    "GITHUB_REPO": "stickstickGOLDA",
    "GITHUB_BRANCH": "main",

    # --- Экран ---
    # StickS3: rotation 0 = 135x240 (портрет). Для горизонтального 240x135
    # используем 1 (или 3, чтобы развернуть на 180 градусов).
    "DISPLAY_ROTATION": 1,

    # --- Аудио (StickS3: только WAV через M5.Speaker) ---
    "VOLUME": 70,              # громкость 0..100 (маппится в Speaker.setVolumePercentage)
    "AUTO_NEXT_TRACK": True,   # автопереход к следующему треку по окончании

    # --- Кнопки / тайминги ---
    "LONG_PRESS_MS": 600,      # порог "длинного" нажатия
    "COMBO_MS": 2000,          # удержание A+B для обновления списков
    "AUTOPLAY_MS": 2500,       # интервал автопрокрутки фото

    # --- Изображения ---
    # "contain" — вписать с сохранением пропорций (по центру).
    # "native"  — рисовать в оригинальном размере по центру (без масштабирования),
    #             аварийный режим, если декодер ведёт себя иначе.
    "IMAGE_FIT": "contain",
    "SHOW_PHOTO_COUNTER": True,  # кратко показывать "N/M" после смены фото

    # --- Сеть ---
    "HTTP_TIMEOUT": 15,        # таймаут сокета, сек
    "WIFI_TIMEOUT_MS": 15000,  # ожидание подключения Wi-Fi
}

# Локальное переопределение через config.py (если он загружен на устройство).
try:
    from config import CONFIG as _USER_CONFIG
    CONFIG.update(_USER_CONFIG)
except ImportError:
    pass
except Exception:
    pass


# =====================================================================
# 2. Глобальное состояние и константы
# =====================================================================
BLACK = 0x000000
WHITE = 0xFFFFFF
GRAY = 0x9A9A9A
RED = 0xFF5050
GREEN = 0x40C040

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".bmp")
# StickS3: M5.Speaker декодирует только WAV (PCM). MP3/AMR не поддерживаются
# этой прошивкой (ADF audio.Player на StickS3 не инициализируется).
MUSIC_EXTS = (".wav",)

TMP_DIR = "/flash/m5media"
TMP_PATH = "/flash/m5media/photo.tmp"
TMP_MUSIC_PATH = "/flash/m5media/music.wav"

screen_w = 240
screen_h = 135
FONT_S = None
FONT_B = None

wlan = None
audio_ok = False
track_active = False  # загруженный трек играет/должен играть (для автоперехода)

images = []
music = []
image_index = -1
music_index = -1
autoplay = False

cur_ext = ""
toast_until = 0


# =====================================================================
# 3. UI MANAGER (минималистичный вывод)
# =====================================================================
def ui_clear():
    M5.Lcd.fillScreen(BLACK)


def _draw_text(text, x, y, color, font):
    M5.Lcd.setTextColor(color, BLACK)
    M5.Lcd.drawString(text, x, y, font)


def ui_center(text, color=WHITE, font=None):
    if font is None:
        font = FONT_B
    w = M5.Lcd.textWidth(text, font)
    h = M5.Lcd.fontHeight(font)
    x = (screen_w - w) // 2
    y = (screen_h - h) // 2
    if x < 0:
        x = 0
    _draw_text(text, x, y, color, font)


def ui_center2(text_main, text_sub, color=WHITE):
    # две строки по центру: основная и подсказка поменьше
    h1 = M5.Lcd.fontHeight(FONT_B)
    h2 = M5.Lcd.fontHeight(FONT_S)
    total = h1 + 4 + h2
    y1 = (screen_h - total) // 2
    w1 = M5.Lcd.textWidth(text_main, FONT_B)
    x1 = (screen_w - w1) // 2
    if x1 < 0:
        x1 = 0
    _draw_text(text_main, x1, y1, color, FONT_B)
    w2 = M5.Lcd.textWidth(text_sub, FONT_S)
    x2 = (screen_w - w2) // 2
    if x2 < 0:
        x2 = 0
    _draw_text(text_sub, x2, y1 + h1 + 4, GRAY, FONT_S)


def _toast_draw(text):
    font = FONT_S
    w = M5.Lcd.textWidth(text, font)
    h = M5.Lcd.fontHeight(font)
    x = (screen_w - w) // 2
    if x < 0:
        x = 0
    y = screen_h - h - 3
    M5.Lcd.fillRect(x - 2, y - 2, w + 4, h + 4, BLACK)
    _draw_text(text, x, y, WHITE, font)


def toast(text):
    global toast_until
    _toast_draw(text)
    toast_until = time.ticks_ms() + 1200


def toast_check():
    global toast_until
    if toast_until and time.ticks_diff(time.ticks_ms(), toast_until) >= 0:
        toast_until = 0
        redraw_photo()


# =====================================================================
# 4. WIFI MANAGER
# =====================================================================
def _ensure_wlan():
    global wlan
    if wlan is None:
        wlan = network.WLAN(network.STA_IF)
        wlan.active(True)


def wifi_connected():
    return wlan is not None and wlan.isconnected()


def wifi_connect(timeout_ms=None):
    global wlan
    if timeout_ms is None:
        timeout_ms = CONFIG["WIFI_TIMEOUT_MS"]
    _ensure_wlan()
    if wlan.isconnected():
        return True
    wlan.connect(CONFIG["WIFI_SSID"], CONFIG["WIFI_PASSWORD"])
    t0 = time.ticks_ms()
    while not wlan.isconnected():
        if time.ticks_diff(time.ticks_ms(), t0) > timeout_ms:
            return False
        time.sleep_ms(200)
    return True


def wifi_ensure():
    # быстрая перепроверка/переподключение (используется перед сетевой операцией)
    if wifi_connected():
        return True
    return wifi_connect()


# =====================================================================
# 5. GITHUB API
# =====================================================================
def _quote_segment(s):
    safe = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~"
    out = ""
    for c in s:
        if c in safe:
            out += c
        else:
            for b in c.encode("utf-8"):
                out += "%%%02X" % b
    return out


def _quote_path(path):
    return "/".join(_quote_segment(p) for p in path.split("/"))


def _raw_url(path):
    # Для файлов > 1 МБ GitHub API возвращает download_url = None, поэтому
    # собираем прямой raw-URL из пути (работает для файлов любого размера).
    return "https://raw.githubusercontent.com/{}/{}/{}/{}".format(
        CONFIG["GITHUB_USER"], CONFIG["GITHUB_REPO"],
        CONFIG["GITHUB_BRANCH"], _quote_path(path))


def fetch_folder(folder, exts):
    """Возвращает список словарей {name, path, size, url} или None при ошибке.
    Пустая папка (HTTP 404) даёт пустой список []."""
    url = "https://api.github.com/repos/{}/{}/contents/{}?ref={}".format(
        CONFIG["GITHUB_USER"], CONFIG["GITHUB_REPO"], folder,
        CONFIG["GITHUB_BRANCH"])
    try:
        resp = requests2.get(
            url,
            headers={"User-Agent": "M5MediaPlayer/1.0",
                     "Accept": "application/vnd.github+json"},
            timeout=CONFIG["HTTP_TIMEOUT"])
        code = resp.status_code
        if code == 404:
            resp.close()
            return []
        if code != 200:
            resp.close()
            return None
        data = resp.json()
        resp.close()
    except Exception:
        return None

    gc.collect()
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        if item.get("type") != "file":
            continue
        name = item.get("name") or ""
        ln = name.lower()
        ok = False
        for e in exts:
            if ln.endswith(e):
                ok = True
                break
        if not ok:
            continue
        u = item.get("download_url") or _raw_url(item.get("path"))
        out.append({"name": name, "path": item.get("path"),
                    "size": item.get("size", 0), "url": u})
    out.sort(key=lambda d: d["name"].lower())
    return out


# =====================================================================
# 6. HTTP STREAMER (потоковая запись в файл без загрузки в RAM)
# =====================================================================
def _readline(sock, buf):
    while True:
        idx = buf.find(b"\n")
        if idx >= 0:
            line = bytes(buf[:idx + 1])
            buf[:] = buf[idx + 1:]
            return line
        try:
            chunk = sock.recv(2048)
        except Exception:
            chunk = b""
        if not chunk:
            if len(buf):
                line = bytes(buf)
                buf[:] = b""
                return line
            return b""
        buf.extend(chunk)


def _write_body(sock, out_path, buf, length):
    try:
        f = open(out_path, "wb")
    except Exception:
        return 0
    received = 0
    try:
        if len(buf):
            if length >= 0:
                take = len(buf)
                if take > length:
                    take = length
                f.write(buf[:take])
                received += take
                buf[:] = buf[take:]
            else:
                f.write(buf)
                received += len(buf)
                buf[:] = b""
        while True:
            if length >= 0 and received >= length:
                break
            want = 4096
            if length >= 0:
                rem = length - received
                if rem < want:
                    want = rem
            try:
                chunk = sock.recv(want)
            except Exception:
                break
            if not chunk:
                break
            f.write(chunk)
            received += len(chunk)
        f.flush()
    except Exception:
        # запись не удалась (например, кончилось место на флеше) — считаем провал
        pass
    finally:
        try:
            f.close()
        except Exception:
            pass
    if length >= 0:
        return 1 if received >= length else 0
    return 1


def _download_once(url, out_path):
    if not url.startswith("https://"):
        return 0
    rest = url[8:]
    slash = rest.find("/")
    if slash < 0:
        host = rest
        path = "/"
    else:
        host = rest[:slash]
        path = rest[slash:]
    try:
        addrs = socket.getaddrinfo(host, 443)
    except Exception:
        return 0
    if not addrs:
        return 0
    addr = addrs[0][-1]

    s = socket.socket()
    s.settimeout(CONFIG["HTTP_TIMEOUT"])
    try:
        s.connect(addr)
    except Exception:
        try:
            s.close()
        except Exception:
            pass
        return 0

    try:
        try:
            s = ssl.wrap_socket(s, server_hostname=host)
        except Exception:
            s = ssl.wrap_socket(s)
    except Exception:
        try:
            s.close()
        except Exception:
            pass
        return 0

    try:
        req = ("GET {} HTTP/1.1\r\n"
               "Host: {}\r\n"
               "User-Agent: M5MediaPlayer/1.0\r\n"
               "Accept: */*\r\n"
               "Connection: close\r\n"
               "\r\n").format(path, host)
        s.send(req.encode())

        buf = bytearray()
        line = _readline(s, buf)
        if line == b"":
            return 0
        parts = line.split()
        if len(parts) < 2:
            return 0
        try:
            code = int(parts[1].decode())
        except Exception:
            return 0

        headers = {}
        while True:
            hline = _readline(s, buf)
            if hline == b"" or hline in (b"\r\n", b"\n"):
                break
            if b":" in hline:
                k, v = hline.split(b":", 1)
                headers[k.strip().lower()] = v.strip()

        if code in (301, 302, 303, 307, 308):
            loc = headers.get(b"location")
            if loc:
                return loc.decode()
            return 0
        if code != 200:
            return 0

        length = -1
        if b"content-length" in headers:
            try:
                length = int(headers[b"content-length"].decode())
            except Exception:
                length = -1
        return _write_body(s, out_path, buf, length)
    finally:
        try:
            s.close()
        except Exception:
            pass


def stream_download(url, out_path, max_redirects=3):
    _ensure_tmp_dir()
    current = url
    for _ in range(max_redirects + 1):
        res = _download_once(current, out_path)
        if res == 1:
            return True
        if isinstance(res, str):
            current = res
            continue
        return False
    return False


# =====================================================================
# 7. IMAGE MANAGER
# =====================================================================
def _png_size(f):
    try:
        f.seek(0)
        if f.read(8) != b"\x89PNG\r\n\x1a\n":
            return (0, 0)
        d = f.read(16)
        if len(d) < 16 or d[4:8] != b"IHDR":
            return (0, 0)
        w = (d[8] << 24) | (d[9] << 16) | (d[10] << 8) | d[11]
        h = (d[12] << 24) | (d[13] << 16) | (d[14] << 8) | d[15]
        return (w, h)
    except Exception:
        return (0, 0)


def _bmp_size(f):
    try:
        f.seek(0)
        d = f.read(26)
        if len(d) < 26 or d[0:2] != b"BM":
            return (0, 0)
        w = d[18] | (d[19] << 8) | (d[20] << 16) | (d[21] << 24)
        h = d[22] | (d[23] << 8) | (d[24] << 16) | (d[25] << 24)
        if h & 0x80000000:
            h = -(h & 0x7FFFFFFF)
        if h < 0:
            h = -h
        return (w, h)
    except Exception:
        return (0, 0)


def _jpg_size(f):
    try:
        f.seek(0)
        if f.read(2) != b"\xff\xd8":
            return (0, 0)
        guard = 0
        while guard < 1000:
            guard += 1
            b = f.read(1)
            if not b:
                return (0, 0)
            if b != b"\xff":
                continue
            while True:
                m = f.read(1)
                if not m:
                    return (0, 0)
                if m != b"\xff":
                    break
            mm = m[0]
            if mm == 0xD8 or mm == 0xD9:
                continue
            if mm == 0x01 or (0xD0 <= mm <= 0xD7):
                continue
            if 0xC0 <= mm <= 0xCF and mm not in (0xC4, 0xC8, 0xCC):
                seg = f.read(7)
                if len(seg) < 7:
                    return (0, 0)
                h = (seg[3] << 8) | seg[4]
                w = (seg[5] << 8) | seg[6]
                return (w, h)
            l = f.read(2)
            if len(l) < 2:
                return (0, 0)
            seglen = (l[0] << 8) | l[1]
            if seglen < 2:
                return (0, 0)
            f.seek(seglen - 2, 1)
        return (0, 0)
    except Exception:
        return (0, 0)


def image_size(path, ext):
    try:
        f = open(path, "rb")
    except Exception:
        return (0, 0)
    try:
        if ext == "png":
            return _png_size(f)
        if ext == "bmp":
            return _bmp_size(f)
        if ext in ("jpg", "jpeg"):
            return _jpg_size(f)
    finally:
        try:
            f.close()
        except Exception:
            pass
    return (0, 0)


def draw_img(path, ext, x, y, maxw, maxh):
    if ext in ("jpg", "jpeg"):
        M5.Lcd.drawJpg(path, x, y, maxw, maxh)
    elif ext == "png":
        M5.Lcd.drawPng(path, x, y, maxw, maxh)
    elif ext == "bmp":
        M5.Lcd.drawBmp(path, x, y, maxw, maxh)
    else:
        M5.Lcd.drawImage(path, x, y, maxw, maxh)


def draw_photo(path, ext):
    M5.Lcd.fillScreen(BLACK)
    w, h = image_size(path, ext)
    sw = screen_w
    sh = screen_h
    if w <= 0 or h <= 0:
        # размер неизвестен — рисуем как есть в (0,0)
        draw_img(path, ext, 0, 0, 0, 0)
        return
    if CONFIG["IMAGE_FIT"] == "native":
        x = (sw - w) // 2
        y = (sh - h) // 2
        draw_img(path, ext, x, y, 0, 0)
        return
    sx = sw / w
    sy = sh / h
    scale = sx if sx < sy else sy
    if scale > 1.0:
        scale = 1.0
    dw = int(w * scale)
    dh = int(h * scale)
    x = (sw - dw) // 2
    y = (sh - dh) // 2
    # maxW/maxH = целевые размеры "вписать" (декодер сохраняет пропорции);
    # передаём точные dw/dh, чтобы не было двойного масштабирования.
    draw_img(path, ext, x, y, dw, dh)


def redraw_photo():
    if images and image_index >= 0 and cur_ext:
        draw_photo(TMP_PATH, cur_ext)
    else:
        M5.Lcd.fillScreen(BLACK)


def show_image(item):
    global cur_ext
    ok = stream_download(item["url"], TMP_PATH)
    if not ok:
        if not wifi_connected():
            wifi_ensure()
            ok = stream_download(item["url"], TMP_PATH)
    if not ok:
        toast("IMAGE ERROR")
        return
    gc.collect()
    name = item["name"]
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    cur_ext = ext
    draw_photo(TMP_PATH, ext)
    gc.collect()
    if CONFIG["SHOW_PHOTO_COUNTER"]:
        toast("{}/{}".format(image_index + 1, len(images)))


def next_photo():
    global image_index
    if not images:
        toast("NO IMAGES")
        return
    image_index = (image_index + 1) % len(images)
    show_image(images[image_index])


# =====================================================================
# 8. AUDIO MANAGER
# =====================================================================
def audio_init():
    global audio_ok
    try:
        M5.Speaker.begin()
        M5.Speaker.setPA(True)  # включить усилитель (AW8737A) — без него тишина
        M5.Speaker.setVolumePercentage(CONFIG["VOLUME"] / 100.0)
        audio_ok = True
    except Exception:
        audio_ok = False


def play_track(url):
    global track_active
    if not audio_ok:
        return False
    try:
        M5.Speaker.stop()
    except Exception:
        pass
    # Скачиваем WAV во временный файл, затем проигрываем.
    # M5.Speaker не стримит по сети — нужен локальный файл.
    try:
        ok = stream_download(url, TMP_MUSIC_PATH)
    except Exception:
        ok = False
    if not ok:
        return False
    gc.collect()
    try:
        M5.Speaker.playWavFile(TMP_MUSIC_PATH)
        track_active = True
        return True
    except Exception:
        track_active = False
        return False


def audio_update():
    global music_index, track_active
    if not audio_ok or not CONFIG["AUTO_NEXT_TRACK"]:
        return
    if music_index < 0 or not music:
        return
    if track_active and not M5.Speaker.isPlaying():
        # трек доиграл до конца
        track_active = False
        if len(music) > 1:
            next_track()


def next_track():
    global music_index
    if not music:
        toast("NO MUSIC")
        return
    music_index = (music_index + 1) % len(music)
    if play_track(music[music_index]["url"]):
        toast("Track: " + music[music_index]["name"])
    else:
        toast("AUDIO ERROR")


# =====================================================================
# 9. ДЕЙСТВИЯ КНОПОК
# =====================================================================
def action_a_short():
    global music_index
    if not music:
        toast("NO MUSIC")
        return
    if music_index < 0:
        music_index = 0
    if play_track(music[music_index]["url"]):
        toast("Track: " + music[music_index]["name"])
    else:
        toast("AUDIO ERROR")


def action_a_long():
    next_track()


def action_b_short():
    next_photo()


def action_b_long():
    global autoplay
    autoplay = not autoplay
    toast("AUTO " + ("ON" if autoplay else "OFF"))


def action_combo():
    toast("Refreshing...")
    refresh()


def refresh():
    global images, music, image_index, music_index
    if not wifi_ensure():
        toast("WIFI ERROR")
        return
    imgs = fetch_folder("images", IMAGE_EXTS)
    mus = fetch_folder("music", MUSIC_EXTS)
    if imgs is None or mus is None:
        toast("GITHUB ERROR")
        return
    images = imgs
    music = mus
    if music_index >= len(music):
        music_index = len(music) - 1 if music else -1
    if images:
        image_index = 0
        show_image(images[0])
    else:
        image_index = -1
        ui_clear()
        ui_center2("NO IMAGES", "A: play music" if music else "")
    toast("{} photo, {} track".format(len(images), len(music)))


# =====================================================================
# 10. BUTTON MANAGER (короткие/длинные нажатия, debounce, конфликты)
# =====================================================================
class ButtonManager:
    def __init__(self):
        self.long_ms = CONFIG["LONG_PRESS_MS"]
        self.combo_ms = CONFIG["COMBO_MS"]
        self.a_start = 0
        self.b_start = 0
        self.a_disp = False
        self.b_disp = False
        self.combo_start = 0
        self.combo_fired = False

    def update(self):
        now = time.ticks_ms()
        a_down = BtnA.isPressed()
        b_down = BtnB.isPressed()
        both = a_down and b_down

        # --- комбо A+B ---
        if both:
            if self.combo_start == 0:
                self.combo_start = now
                self.combo_fired = False
                # пока зажаты обе — гасим одиночные длинные нажатия
                self.a_disp = True
                self.b_disp = True
            elif (not self.combo_fired and
                  time.ticks_diff(now, self.combo_start) >= self.combo_ms):
                self.combo_fired = True
                action_combo()
        else:
            self.combo_start = 0
            self.combo_fired = False

        # --- кнопка A ---
        if BtnA.wasPressed():
            self.a_start = now
            self.a_disp = False
        if a_down and not both and not self.a_disp:
            if time.ticks_diff(now, self.a_start) >= self.long_ms:
                self.a_disp = True
                action_a_long()
        if BtnA.wasReleased():
            if not self.a_disp and not both:
                action_a_short()

        # --- кнопка B ---
        if BtnB.wasPressed():
            self.b_start = now
            self.b_disp = False
        if b_down and not both and not self.b_disp:
            if time.ticks_diff(now, self.b_start) >= self.long_ms:
                self.b_disp = True
                action_b_long()
        if BtnB.wasReleased():
            if not self.b_disp and not both:
                action_b_short()


buttons = ButtonManager()


# =====================================================================
# 11. MAIN LOOP
# =====================================================================
def _ensure_tmp_dir():
    try:
        os.mkdir(TMP_DIR)
    except OSError:
        pass  # уже существует — это нормально


def init_display():
    global screen_w, screen_h, FONT_S, FONT_B
    M5.begin()
    M5.Lcd.setRotation(CONFIG["DISPLAY_ROTATION"])
    screen_w = M5.Lcd.width()
    screen_h = M5.Lcd.height()
    FONT_S = M5.Lcd.FONTS.Montserrat14
    FONT_B = M5.Lcd.FONTS.Montserrat18


def do_boot():
    global images, music, image_index, music_index
    ui_clear()
    ui_center("WiFi connecting...", GRAY)
    if not wifi_connect():
        ui_clear()
        ui_center2("WIFI ERROR", "check config / AP", RED)
        return False

    ui_clear()
    ui_center("GitHub connecting...", GRAY)
    images = fetch_folder("images", IMAGE_EXTS)
    music = fetch_folder("music", MUSIC_EXTS)
    if images is None or music is None:
        ui_clear()
        ui_center2("GITHUB ERROR", "check repo / internet", RED)
        return False

    audio_init()
    image_index = -1
    music_index = -1

    if images:
        ui_clear()
        ui_center("{} photo, {} track".format(len(images), len(music)), GRAY)
        time.sleep_ms(500)
        image_index = 0
        show_image(images[0])
        if not music:
            toast("NO MUSIC")
    else:
        ui_clear()
        ui_center2("NO IMAGES", "A: play music" if music else "")
    return True


def run_loop():
    global autoplay
    last_autoplay = time.ticks_ms()
    while True:
        M5.update()
        now = time.ticks_ms()
        buttons.update()
        if autoplay and time.ticks_diff(now, last_autoplay) >= CONFIG["AUTOPLAY_MS"]:
            last_autoplay = now
            next_photo()
        audio_update()
        toast_check()
        time.sleep_ms(10)


def main():
    init_display()
    _ensure_tmp_dir()
    while True:
        if do_boot():
            run_loop()
        else:
            # не зависаем на пустом экране — повторяем попытку
            time.sleep_ms(5000)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("FATAL:", e)
        try:
            M5.Lcd.fillScreen(BLACK)
            M5.Lcd.setTextColor(RED, BLACK)
            if FONT_S is not None:
                M5.Lcd.drawString("ERROR", 4, 4, FONT_S)
        except Exception:
            pass
