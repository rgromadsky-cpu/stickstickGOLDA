# -*- coding: utf-8 -*-
"""
config.example.py — ПРИМЕР локальной конфигурации для M5 Cloud Media Player.

Скопируйте этот файл на устройство под именем config.py (через файловый
менеджер UIFlow2 Web IDE, в корень /flash), отредактируйте значения и
сохраните. main.py при запуске попробует `import config` и переопределит
свои настройки вашими значениями.

ВНИМАНИЕ: настоящий пароль Wi-Fi хранится ТОЛЬКО на устройстве в config.py.
НЕ загружайте config.py с реальными данными в GitHub-репозиторий —
для этого и нужен .gitignore (config.py в нём исключён).
"""

CONFIG = {
    # --- Wi-Fi (локальные секреты, НЕ в GitHub) ---
    "WIFI_SSID": "MyHomeWiFi",
    "WIFI_PASSWORD": "super_secret_password",

    # --- GitHub (публичный репозиторий с медиафайлами) ---
    "GITHUB_USER": "rgromadsky-cpu",
    "GITHUB_REPO": "stickstickGOLDA",
    "GITHUB_BRANCH": "main",

    # --- Экран ---
    # 1 = горизонтальная ориентация 240x135 (3 = развернуть на 180 градусов)
    "DISPLAY_ROTATION": 1,

    # --- Аудио (StickS3: только WAV через M5.Speaker) ---
    "VOLUME": 70,             # 0..100, маппится в Speaker.setVolumePercentage
    "AUTO_NEXT_TRACK": True,  # автопереход к следующему треку

    # --- Кнопки / тайминги ---
    "LONG_PRESS_MS": 600,
    "COMBO_MS": 2000,
    "AUTOPLAY_MS": 2500,

    # --- Изображения ---
    "IMAGE_FIT": "contain",        # "contain" | "native"
    "SHOW_PHOTO_COUNTER": True,

    # --- Сеть ---
    "HTTP_TIMEOUT": 15,
    "WIFI_TIMEOUT_MS": 15000,
}
