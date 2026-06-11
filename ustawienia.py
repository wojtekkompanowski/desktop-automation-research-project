# ustawienia.py
import os

ASSETS_DIR = "assets"


def asset_path(filename):
    """Zwraca ścieżkę do pliku z katalogu assets."""
    return os.path.join(ASSETS_DIR, filename)


# Neutralne nazwy zasobów
PRIMARY_SCAN_TEMPLATE = asset_path("target_pattern_primary.png")
SECONDARY_SCAN_TEMPLATE = asset_path("target_pattern_secondary.png")

ACTION_SEQUENCE_IMAGES = [
    asset_path("action_step_1.png"),
    asset_path("action_step_2.png"),
    asset_path("action_step_3.png"),
]

OCCUPIED_MARKER_BLUE = asset_path("occupied_marker_blue.png")
OCCUPIED_MARKER_GREEN = asset_path("occupied_marker_green.png")
OCCUPIED_MARKER_RED = asset_path("occupied_marker_red.png")

TARGET_PANEL_ANCHOR = asset_path("panel_anchor.png")
PATH_INDICATOR_GREEN = asset_path("path_indicator_green.png")
PATH_INDICATOR_BLUE = asset_path("path_indicator_blue.png")

SCAN_TEMPLATE_LIBRARY = [
    SECONDARY_SCAN_TEMPLATE,
    PRIMARY_SCAN_TEMPLATE,
    asset_path("region_center.png"),
    asset_path("region_day_center.png"),
    asset_path("region_day_upper_left.png"),
    asset_path("region_day_lower_left.png"),
    asset_path("region_day_upper_right.png"),
    asset_path("region_upper_left.png"),
    asset_path("region_lower_left.png"),
    asset_path("region_upper_right.png"),
    asset_path("region_lower_right.png"),
]

# Parametry działania
CONFIDENCE = 0.4
DYSTANS_GRUPOWANIA = 45

# Kody klawiszy (DirectInput)
KLUCZ_GORA = 0xC8
KLUCZ_DOL = 0xD0
KLUCZ_LEWO = 0xCB
KLUCZ_PRAWO = 0xCD

MAX_KROKOW_POZIOM = 6
MAX_PASOW = 8
