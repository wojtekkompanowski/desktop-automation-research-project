# silnik.py
import os
import sys
import time
import json
import random
import re
import hashlib
import ctypes
import pyautogui
import numpy as np
import cv2
import mss
import torch
import easyocr
import win32gui
import win32con
import pygetwindow as gw
from collections import namedtuple
import ustawienia as cfg


def log(category, message):
    print(f"[{category}] {message}")


# =========================================================================
# ŚCIEŻKI APLIKACJI
# =========================================================================
APPDATA_DIR_NAME = "DesktopAutomationDemo"
TARGET_WINDOW_TITLE = "Rise of Kingdoms"

FOLDER_APPDATA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APPDATA_DIR_NAME)
CONFIG_FILE_APPDATA = os.path.join(FOLDER_APPDATA, "configuration.json")

if not os.path.exists(FOLDER_APPDATA):
    os.makedirs(FOLDER_APPDATA)

def pobierz_sciezke_zasobu(sciezka_wzgledna):
    """ Zwraca absolutną ścieżkę do pliku, uwzględniając folder tymczasowy PyInstallera """
    try:
        baza_sciezki = sys._MEIPASS
    except AttributeError:
        baza_sciezki = os.path.abspath(".")
    return os.path.join(baza_sciezki, sciezka_wzgledna)


# =========================================================================
# ⚙️ ZMIENNE STANU GLOBALNEGO ORAZ INICJALIZACJA OCR
# =========================================================================
kierunek_poziomy = 1
kroki_w_poziomie = 0
licznik_pasow_w_gore = 0

BotBox = namedtuple('BotBox', ['left', 'top', 'width', 'height'])

if torch.cuda.is_available():
    torch.cuda.empty_cache()

try:
    sciezka_modeli = pobierz_sciezke_zasobu("modele_ocr")
    reader = easyocr.Reader(['pl', 'en'], gpu=torch.cuda.is_available(), model_storage_directory=sciezka_modeli)
    log("OCR", "Engine initialized")
except Exception as e:
    log("WARNING", f"OCR initialization fallback: {e}")
    reader = easyocr.Reader(['pl', 'en'], gpu=torch.cuda.is_available())


GLOBAL_STOP_EVENT = None
AKTYWNE_KLAWISZE = set()
SAVE_DEBUG_IMAGES = False


def _zapisz_obraz_debug(sciezka, obraz):
    if not SAVE_DEBUG_IMAGES:
        return False
    return cv2.imwrite(sciezka, obraz)


def czy_stop_zadany():
    return GLOBAL_STOP_EVENT is not None and GLOBAL_STOP_EVENT.is_set()


def sleep_przerywalny(sekundy, krok=0.05):
    end = time.time() + max(0.0, sekundy)
    while time.time() < end:
        if czy_stop_zadany():
            return False
        time.sleep(min(krok, max(0.0, end - time.time())))
    return not czy_stop_zadany()


import math


def _ogranicz_wspolrzedne_ekranu(x, y, margines=8):
    try:
        szer, wys = pyautogui.size()
    except Exception:
        return int(x), int(y)

    if szer <= (margines * 2) or wys <= (margines * 2):
        return int(x), int(y)

    x = max(margines, min(int(x), szer - margines - 1))
    y = max(margines, min(int(y), wys - margines - 1))
    return x, y


def _ustaw_kursor_natywnie(x, y):
    try:
        ctypes.windll.user32.SetCursorPos(int(x), int(y))
        return True
    except Exception:
        return False


def _opis_kierunku(kierunek):
    return "prawo" if kierunek == 1 else "lewo"


def oblicz_podpis_kopalni(target_pos, padding=4):
    """
    Zwraca stabilny podpis wizualny kopalni, niezależny od pozycji na ekranie.
    """
    try:
        img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
        if img_gra is None:
            return None

        left = max(0, int(target_pos.left - okno_x - padding))
        top = max(0, int(target_pos.top - okno_y - padding))
        right = min(img_gra.shape[1], int(target_pos.left - okno_x + target_pos.width + padding))
        bottom = min(img_gra.shape[0], int(target_pos.top - okno_y + target_pos.height + padding))

        wycinek = img_gra[top:bottom, left:right]
        if wycinek.size == 0:
            return None

        wycinek = cv2.resize(wycinek, (48, 48), interpolation=cv2.INTER_AREA)
        wycinek = cv2.GaussianBlur(wycinek, (3, 3), 0)
        szary = cv2.cvtColor(wycinek, cv2.COLOR_BGR2GRAY)
        szary = cv2.equalizeHist(szary)
        return hashlib.sha1(szary.tobytes()).hexdigest()
    except Exception as e:
        log("ERROR", f"Could not compute object signature: {e}")
        return None


def ludzki_ruch_do(target_x, target_y, duration=None):
    """
    Zaawansowany, niewykrywalny ruch myszy imitujący ludzką rękę za pomocą krzywych Béziera,
    zmiennego przyspieszenia, mikro-drgań (tremor) oraz mechanizmu overshoot (przestrzelenia).
    """
    if czy_stop_zadany():
        return False

    start_x, start_y = pyautogui.position()
    start_x, start_y = _ogranicz_wspolrzedne_ekranu(start_x, start_y)
    _ustaw_kursor_natywnie(start_x, start_y)
    target_x, target_y = _ogranicz_wspolrzedne_ekranu(target_x, target_y)

    # Jeśli mysz już jest dokładnie na celu, nie ma potrzeby ruchu
    if start_x == target_x and start_y == target_y:
        return True

    # 1. Obliczanie dystansu euklidesowego
    odleglosc = math.hypot(target_x - start_x, target_y - start_y)

    # Dynamiczna liczba kroków zależna od odległości, bez przesadnego zwalniania ruchu.
    kroki = max(14, int(odleglosc / random.uniform(6, 10)))

    # 2. Generowanie punktów kontrolnych dla Krzywej Béziera trzeciego stopnia
    # Punkty kontrolne p1 i p2 określają stopień zakrzywienia (łuku) ścieżki
    odchylenie = odleglosc * random.uniform(0.08, 0.22)

    p0 = (start_x, start_y)

    # Punkt kontrolny 1 (bliżej punktu startowego)
    p1_x = start_x + (target_x - start_x) * random.uniform(0.2, 0.4) + random.uniform(-odchylenie, odchylenie)
    p1_y = start_y + (target_y - start_y) * random.uniform(0.2, 0.4) + random.uniform(-odchylenie, odchylenie)
    p1 = (p1_x, p1_y)

    # Punkt kontrolny 2 (bliżej celu)
    p2_x = start_x + (target_x - start_x) * random.uniform(0.6, 0.8) + random.uniform(-odchylenie, odchylenie)
    p2_y = start_y + (target_y - start_y) * random.uniform(0.6, 0.8) + random.uniform(-odchylenie, odchylenie)
    p2 = (p2_x, p2_y)

    # Szansa na overshoot (człowiek przy szybkim ruchu często nie trafia idealnie i musi skorygować pozycję)
    ma_overshoot = odleglosc > 120 and random.random() < 0.38
    if ma_overshoot:
        # Przestrzeliwujemy lekko wzdłuż wektora poruszania się
        kat = math.atan2(target_y - start_y, target_x - start_x)
        wielkosc_overshoot = random.uniform(5, 14)
        p3 = (target_x + wielkosc_overshoot * math.cos(kat), target_y + wielkosc_overshoot * math.sin(kat))
    else:
        p3 = (target_x, target_y)

    # 3. Odczyt bazowej prędkości bota
    if duration is not None:
        m_speed = max(0.02, float(duration))
    else:
        m_speed = pobierz_ustawienie("predkosc_myszki")
        if not m_speed or m_speed <= 0:
            m_speed = 0.08
        m_speed = max(0.04, float(m_speed) * 0.55)

    sciezka_punktow = []

    # 4. Generowanie matematycznej ścieżki i dodawanie szumu
    for idx in range(kroki + 1):
        t_linear = idx / kroki

        # Złożone wygładzanie prędkości (Ease-In-Out Cubic) - powolny start, szybki środek, zwolnienie pod koniec
        if t_linear < 0.5:
            t_eased = 4 * t_linear * t_linear * t_linear
        else:
            t_eased = 1 - (-2 * t_linear + 2) ** 3 / 2

        # Dodanie drobnego mikro-szumu do parametru czasu (człowiek nie utrzyma idealnego przyspieszenia fizycznego)
        t_eased += random.uniform(-0.008, 0.008)
        t_eased = max(0.0, min(1.0, t_eased))

        # Obliczanie współrzędnych punktu na krzywej Béziera
        cx = (1 - t_eased) ** 3 * p0[0] + 3 * (1 - t_eased) ** 2 * t_eased * p1[0] + 3 * (1 - t_eased) * t_eased ** 2 * \
             p2[0] + t_eased ** 3 * p3[0]
        cy = (1 - t_eased) ** 3 * p0[1] + 3 * (1 - t_eased) ** 2 * t_eased * p1[1] + 3 * (1 - t_eased) * t_eased ** 2 * \
             p2[1] + t_eased ** 3 * p3[1]

        # Hand Tremor - naturalne, fizjologiczne drżenie ręki człowieka (nie dotyczy samego startu i końca)
        if idx > 0 and idx < kroki:
            cx += random.uniform(-0.7, 0.7)
            cy += random.uniform(-0.7, 0.7)

        sciezka_punktow.append(_ogranicz_wspolrzedne_ekranu(int(cx), int(cy)))

    # 5. Wykonanie fizycznego przesunięcia kursora
    calkowity_czas = m_speed * random.uniform(0.7, 1.0)
    bazowy_sleep = calkowity_czas / kroki

    for px, py in sciezka_punktow:
        if czy_stop_zadany():
            return False

        try:
            pyautogui.moveTo(px, py)
        except pyautogui.FailSafeException:
            log("SYSTEM", "Input fail-safe triggered")
            return False

        # Niejednorodne próbkowanie czasu - każdy krok ma minimalnie inne opóźnienie
        time.sleep(bazowy_sleep * random.uniform(0.45, 0.9))

    # 6. Obsługa powrotu i korekty po overshoot
    if ma_overshoot and not czy_stop_zadany():
        # Mikro-pauza imitująca czas reakcji układu nerwowego na korektę (40-90 ms)
        time.sleep(random.uniform(0.02, 0.04))

        curr_x, curr_y = pyautogui.position()
        kroki_korekty = random.randint(2, 4)

        for j in range(1, kroki_korekty + 1):
            tk = j / kroki_korekty
            kx = int(curr_x + (target_x - curr_x) * tk + random.uniform(-0.4, 0.4))
            ky = int(curr_y + (target_y - curr_y) * tk + random.uniform(-0.4, 0.4))
            try:
                pyautogui.moveTo(kx, ky)
            except pyautogui.FailSafeException:
                log("SYSTEM", "Input fail-safe triggered")
                return False
            time.sleep(random.uniform(0.008, 0.02))

    # Końcowe upewnienie się, że trafiliśmy w cel przed wyjściem z funkcji
    if not czy_stop_zadany():
        try:
            pyautogui.moveTo(target_x, target_y)
        except pyautogui.FailSafeException:
            log("SYSTEM", "Input fail-safe triggered")
            return False

    return not czy_stop_zadany()


def _przesun_mysz_bezpiecznie(target_x, target_y, duration=None):
    """
    Wrapper dla ruchu myszy, który pozwala skrócić czas przeciągania tam, gdzie to potrzebne.
    """
    return ludzki_ruch_do(target_x, target_y, duration=duration)

def _znacznik_debug_kopalni():
    return time.strftime("%Y%m%d_%H%M%S") + f"_{int((time.time() % 1) * 1000):03d}"


def _zapisz_debug_kopalni(
    wycinek_kwadrat,
    hole_rect,
    naglowek,
    metadane,
    maski,
):
    """
    Zapisuje diagnostykę filtra kopalni do AppData.
    maski: lista słowników z kluczami: nazwa, maska, kolor, prog, liczba.
    """
    if not SAVE_DEBUG_IMAGES:
        return

    try:
        folder_debug = os.path.join(FOLDER_APPDATA, "debug_kopalnie")
        os.makedirs(folder_debug, exist_ok=True)

        base = os.path.join(folder_debug, f"kopalnia_{_znacznik_debug_kopalni()}")

        podglad = wycinek_kwadrat.copy()
        wysokosc, szerokosc = podglad.shape[:2]
        if szerokosc > 0 and wysokosc > 0:
            cv2.rectangle(podglad, (0, 0), (szerokosc - 1, wysokosc - 1), (120, 120, 120), 1)
            x_start, y_start, x_end, y_end = hole_rect
            if x_end > x_start and y_end > y_start:
                cv2.rectangle(podglad, (x_start, y_start), (x_end - 1, y_end - 1), (0, 255, 255), 2)
            cv2.putText(
                podglad,
                naglowek[:70],
                (6, 18),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (0, 255, 255),
                1,
                cv2.LINE_AA,
            )

        _zapisz_obraz_debug(base + "_scan.png", podglad)

        donut_view = wycinek_kwadrat.copy()
        x_start, y_start, x_end, y_end = hole_rect
        if x_end > x_start and y_end > y_start:
            donut_view[y_start:y_end, x_start:x_end] = (0, 0, 0)
        _zapisz_obraz_debug(base + "_donut_view.png", donut_view)

        combined = wycinek_kwadrat.copy()
        linie_info = [naglowek, ""]
        linie_info.extend(metadane)

        for pozycja, wpis in enumerate(maski, start=1):
            maska = wpis.get("maska")
            nazwa = wpis.get("nazwa", f"maska_{pozycja}")
            kolor = wpis.get("kolor", (0, 0, 255))
            prog = wpis.get("prog", "?")
            liczba = wpis.get("liczba", "?")

            if maska is None:
                continue

            slug = re.sub(r"[^a-z0-9]+", "_", nazwa.lower()).strip("_")
            _zapisz_obraz_debug(base + f"_{pozycja:02d}_{slug}_mask.png", maska)

            overlay = wycinek_kwadrat.copy()
            overlay[maska == 255] = kolor
            _zapisz_obraz_debug(base + f"_{pozycja:02d}_{slug}_overlay.png", overlay)

            combined[maska == 255] = kolor
            linie_info.append(f"{nazwa}: piksele={liczba}, prog={prog}")

        _zapisz_obraz_debug(base + "_combined_overlay.png", combined)

        with open(base + "_info.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(linie_info))

        log("SYSTEM", "Diagnostic images saved")
    except Exception as e:
        log("WARNING", f"Could not save diagnostic images: {e}")


# =========================================================================
# FUNKCJE ANALIZY OBRAZU
# =========================================================================

def _znajdz_komponenty_liniowe(maska, min_pikseli, max_grubosc=18, max_pikseli=2500, min_dlugosc=36):
    komponenty = []
    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(maska, connectivity=8)

    for idx in range(1, num_labels):
        x, y, w, h, area = stats[idx]
        area = int(area)
        w = int(w)
        h = int(h)
        grubosc = min(w, h)
        dlugosc = max(w, h)

        if area < int(min_pikseli) or area > int(max_pikseli):
            continue
        if grubosc > int(max_grubosc):
            continue
        if dlugosc < int(min_dlugosc):
            continue

        komponenty.append(
            {
                "idx": idx,
                "x": int(x),
                "y": int(y),
                "w": w,
                "h": h,
                "area": area,
                "grubosc": int(grubosc),
                "dlugosc": int(dlugosc),
            }
        )

    return komponenty


# =========================================================================
# 🎮 LOGIKA GRY (W 100% TWOJA STARA WERSJA)
# =========================================================================

def pobierz_ustawienie(klucz):
    domyslne = {
        "ludzkie_przerwy": True,
        "ruch_myszka": False,
        "predkosc_myszki": 0.08,
        "czulosc_opencv": 0.65,
        "antyafk_szansa": 0.05,
        "max_krokow_poziom": 6,
        "max_pasow_w_gore": 8,
        "czas_ruchu_strzalek": 0.45,
        "czas_powrotu_dol": 2.5
    }
    try:
        if os.path.exists(CONFIG_FILE_APPDATA):
            with open(CONFIG_FILE_APPDATA, "r", encoding="utf-8") as f:
                data = json.load(f)
                wartosc = data.get(klucz)
                if wartosc is None:
                    return domyslne.get(klucz)
                return wartosc
    except Exception as e:
        log("WARNING", f"Could not read configuration; using defaults: {e}")
    return domyslne.get(klucz)


def _czas_z_jitterem(bazowy, odchylenie=None, minimum=0.1):
    bazowy = float(bazowy)
    if odchylenie is None:
        odchylenie = max(0.05, bazowy * 0.2)
    dolna = max(minimum, bazowy - odchylenie)
    gorna = max(dolna, bazowy + odchylenie)
    return random.uniform(dolna, gorna)


def pobierz_czysty_ekran_gry():
    okna = gw.getWindowsWithTitle(TARGET_WINDOW_TITLE)

    if not okna:
        log("ERROR", "Target window not found")
        return None, (0, 0)

    okno = okna[0]
    if okno.isMinimized:
        okno.restore()
        time.sleep(0.2)

    x, y, width, height = okno.left, okno.top, okno.width, okno.height
    RAMKA_BOKI = 8
    RAMKA_GORA = 1
    x += RAMKA_BOKI
    y += RAMKA_GORA
    width -= (RAMKA_BOKI * 2)
    height -= (RAMKA_BOKI + RAMKA_GORA)

    with mss.mss() as sct:
        monitor = {"top": y, "left": x, "width": width, "height": height}
        sct_img = sct.grab(monitor)
        img_np = np.array(sct_img)
        img_cv = cv2.cvtColor(img_np, cv2.COLOR_BGRA2BGR)

    return img_cv, (x, y)


def press_key(hexKeyCode):
    if czy_stop_zadany():
        return False
    AKTYWNE_KLAWISZE.add(hexKeyCode)
    ctypes.windll.user32.keybd_event(0, hexKeyCode, 0x0008 | 0x0001, 0)
    return True


def release_key(hexKeyCode):
    AKTYWNE_KLAWISZE.discard(hexKeyCode)
    ctypes.windll.user32.keybd_event(0, hexKeyCode, 0x0008 | 0x0001 | 0x0002, 0)
    return True


def zwolnij_aktywnie_nacisniete_klawisze():
    for klucz in list(AKTYWNE_KLAWISZE):
        try:
            release_key(klucz)
        except Exception:
            pass


def szukaj_kopalni_100p():
    img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
    if img_gra is None:
        return []

    pelna_wysokosc, pelna_szerokosc, _ = img_gra.shape
    MARGINES_GORA = 0.13
    MARGINES_DOL = 0.14
    MARGINES_LEWO = 0.13
    MARGINES_PRAWO = 0.10

    roi_top = int(pelna_wysokosc * MARGINES_GORA)
    roi_bottom = int(pelna_wysokosc * (1 - MARGINES_DOL))
    roi_left = int(pelna_szerokosc * MARGINES_LEWO)
    roi_right = int(pelna_szerokosc * (1 - MARGINES_PRAWO))

    img_bezpieczna_strefa = img_gra[roi_top:roi_bottom, roi_left:roi_right]
    wszystkie_surowe_trafienia = []
    PROG_PODOBIENSTWA = pobierz_ustawienie("czulosc_opencv")

    for sciezka_wzorca in cfg.SCAN_TEMPLATE_LIBRARY:
        try:
            wzorzec = cv2.imread(pobierz_sciezke_zasobu(sciezka_wzorca))
            if wzorzec is None: continue
            h, w, _ = wzorzec.shape
            res = cv2.matchTemplate(img_bezpieczna_strefa, wzorzec, cv2.TM_CCOEFF_NORMED)
            loc = np.where(res >= PROG_PODOBIENSTWA)

            for pt in zip(*loc[::-1]):
                global_pos = BotBox(
                    int(pt[0] + roi_left + okno_x),
                    int(pt[1] + roi_top + okno_y),
                    int(w), int(h)
                )
                wszystkie_surowe_trafienia.append(global_pos)
        except Exception as e:
            log("WARNING", f"Could not process CV template: {e}")
            continue

    unikalne_budynki = []
    for trafienie in wszystkie_surowe_trafienia:
        czy_to_duplikat = False
        for zapisany in unikalne_budynki:
            odleglosc = ((trafienie.left - zapisany.left) ** 2 + (trafienie.top - zapisany.top) ** 2) ** 0.5
            if odleglosc < cfg.DYSTANS_GRUPOWANIA:
                czy_to_duplikat = True
                break
        if not czy_to_duplikat:
            unikalne_budynki.append(trafienie)

    log("CV", f"Detected {len(unikalne_budynki)} matching object(s)")
    return unikalne_budynki


def sprawdz_kolejke_100p():
    """Odczytuje stan kolejki przy użyciu obrazu z pamięci RAM (Odporne na monitory)."""
    try:
        img_gra, _ = pobierz_czysty_ekran_gry()
        if img_gra is None:
            return False

        gra_wysokosc, gra_szerokosc, _ = img_gra.shape

        # 🌟 ZAKOTWICZENIE DO PRAWEGO GÓRNEGO ROGU (zamiast proporcji)
        # Zawsze odliczamy stałą wartość od prawej krawędzi okna
        ODLEGLOSC_OD_PRAWEJ = 75
        ODLEGLOSC_OD_GORY = 179
        SZEROKOSC_WYCINKA = 55
        WYSOKOSC_WYCINKA = 25

        OFFSET_X = max(0, gra_szerokosc - ODLEGLOSC_OD_PRAWEJ)
        OFFSET_Y = max(0, ODLEGLOSC_OD_GORY)

        img_licznik = img_gra[OFFSET_Y:OFFSET_Y + WYSOKOSC_WYCINKA, OFFSET_X:OFFSET_X + SZEROKOSC_WYCINKA]

        # Opcjonalny zapis wycinka do weryfikacji na innym PC (szukaj go w folderze AppData bota)
        try:
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_licznik_wojska.png"), img_licznik)
        except:
            pass

        # 🌟 PREPROCESSING OBRAZU DLA OCR (tak jak przy klejnotach)
        szary = cv2.cvtColor(img_licznik, cv2.COLOR_BGR2GRAY)
        powiekszony = cv2.resize(szary, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        _, czarno_bialy = cv2.threshold(powiekszony, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        wyniki = reader.readtext(czarno_bialy, detail=0, allowlist='012345/')
        if wyniki:
            odczytany_tekst = "".join(wyniki).strip()
            # Szukamy pierwszej cyfry w tekście
            match = re.search(r'(\d)', odczytany_tekst)
            if match:
                liczba_wojsk = int(match.group(1))
                log("OCR", f"Detected text: {liczba_wojsk}/5")
                return liczba_wojsk < 5

        log("WARNING", "OCR result unavailable; using fallback")
        return True
    except Exception as e:
        log("ERROR", f"OCR failed: {e}")
        return True


def czy_kopalnia_wolna(target_pos):
    """Analizuje czy kopalnia jest wolna przy użyciu maski ringowej (donut)."""
    try:
        img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
        if img_gra is None:
            return True

        srodek_x = int(target_pos.left - okno_x + (target_pos.width / 2))
        srodek_y = int(target_pos.top - okno_y + (target_pos.height / 2))

        h_max, w_max, _ = img_gra.shape

        # ---------------------------------------------------------------------
        # DETEKCJA 1: Kilofy
        # ---------------------------------------------------------------------
        kopalnia_left = max(0, int(target_pos.left - okno_x))
        kopalnia_top = max(0, int(target_pos.top - okno_y))
        wycinek_kilofow = img_gra[kopalnia_top:min(h_max, kopalnia_top + int(target_pos.height)),
                                 kopalnia_left:min(w_max, kopalnia_left + int(target_pos.width))]

        if wycinek_kilofow.size > 0:
            for wzorzec_path, msg in [
                (pobierz_sciezke_zasobu(cfg.OCCUPIED_MARKER_BLUE), "zajety niebieski znacznik"),
                (pobierz_sciezke_zasobu(cfg.OCCUPIED_MARKER_GREEN), "zajety zielony znacznik"),
                (pobierz_sciezke_zasobu(cfg.OCCUPIED_MARKER_RED), "zajety czerwony znacznik")
            ]:
                wzorzec = cv2.imread(wzorzec_path)
                if wzorzec is not None:
                    res = cv2.matchTemplate(wycinek_kilofow, wzorzec, cv2.TM_CCOEFF_NORMED)
                    _, max_val, _, _ = cv2.minMaxLoc(res)
                    if max_val >= 0.75:
                        log("CV", "Object rejected by occupancy filter")
                        return False

        # ---------------------------------------------------------------------
        # DETEKCJA 2: Budowa wycentrowanego kwadratu 360°
        # ---------------------------------------------------------------------
        PROMIEN_SKANU = 90

        kwadrat_left = max(0, srodek_x - PROMIEN_SKANU)
        kwadrat_top = max(0, srodek_y - PROMIEN_SKANU)
        kwadrat_right = min(w_max, srodek_x + PROMIEN_SKANU)
        kwadrat_bottom = min(h_max, srodek_y + PROMIEN_SKANU)

        wycinek_kwadrat = img_gra[kwadrat_top:kwadrat_bottom, kwadrat_left:kwadrat_right]
        if wycinek_kwadrat.size == 0:
            return True

        kwadrat_hsv = cv2.cvtColor(wycinek_kwadrat, cv2.COLOR_BGR2HSV)
        hole_rect = (0, 0, 0, 0)

        lower_neon_green = np.array([45, 140, 160])
        upper_neon_green = np.array([75, 255, 255])

        maska_zielona = cv2.inRange(kwadrat_hsv, lower_neon_green, upper_neon_green)
        zielone_piksele = np.sum(maska_zielona == 255)

        if zielone_piksele >= 12:
            log("CV", "Object rejected by occupancy filter")
            _zapisz_debug_kopalni(
                wycinek_kwadrat,
                hole_rect,
                "Zielony filtr odrzucił kopalnię",
                [
                    f"globalny punkt: x={int(target_pos.left)}, y={int(target_pos.top)}, w={int(target_pos.width)}, h={int(target_pos.height)}",
                    f"lokalny square: left={kwadrat_left}, top={kwadrat_top}, right={kwadrat_right}, bottom={kwadrat_bottom}",
                    f"zielone piksele: {int(zielone_piksele)} / próg 12",
                ],
                [
                    {
                        "nazwa": "zielona",
                        "maska": maska_zielona,
                        "kolor": (0, 255, 0),
                        "prog": 12,
                        "liczba": int(zielone_piksele),
                    }
                ],
            )
            return False

        # ---------------------------------------------------------------------
        # DETEKCJA 3: Maska Donuta (Linie BIAŁE i NIEBIESKIE)
        # ---------------------------------------------------------------------
        hsv_z_dziurka = kwadrat_hsv.copy()

        kop_w_wycinku_w = int(target_pos.width)
        kop_w_wycinku_h = int(target_pos.height)

        centr_w = wycinek_kwadrat.shape[1] // 2
        centr_h = wycinek_kwadrat.shape[0] // 2

        margines_hole_x = max(12, int(kop_w_wycinku_w * 0.18))
        margines_hole_y_gora = max(12, int(kop_w_wycinku_h * 0.18))
        margines_hole_y_dol = max(18, int(kop_w_wycinku_h * 0.24))

        x_start = max(0, centr_w - (kop_w_wycinku_w // 2) - margines_hole_x)
        y_start = max(0, centr_h - (kop_w_wycinku_h // 2) - margines_hole_y_gora)
        x_end = min(wycinek_kwadrat.shape[1], centr_w + (kop_w_wycinku_w // 2) + margines_hole_x)
        y_end = min(wycinek_kwadrat.shape[0], centr_h + (kop_w_wycinku_h // 2) + margines_hole_y_dol)

        hsv_z_dziurka[y_start:y_end, x_start:x_end] = [0, 0, 0]

        hole_rect = (x_start, y_start, x_end, y_end)

        zakresy_linii = {
            "NIEBIESKA (Własna/Sojusz)": (np.array([95, 110, 130]), np.array([125, 255, 255]), 20),
            "BIAŁA (Neutralna/Inna)": (np.array([0, 0, 235]), np.array([180, 20, 255]), 18)
        }

        ustawienia_linii = {}
        for nazwa_koloru, (dolny, gorny, min_pikseli) in zakresy_linii.items():
            ustawienia_linii[nazwa_koloru] = {
                "dolny": dolny,
                "gorny": gorny,
                "min_pikseli": int(min_pikseli),
                "min_komponent": 220 if "NIEBIESKA" in nazwa_koloru else 180,
                "max_grubosc": 18 if "NIEBIESKA" in nazwa_koloru else 16,
                "max_pikseli": 2500 if "NIEBIESKA" in nazwa_koloru else 2200,
                "min_dlugosc": 36 if "NIEBIESKA" in nazwa_koloru else 34,
            }

        maski_linii = []
        for nazwa_koloru, cfg_linii in ustawienia_linii.items():
            maska = cv2.inRange(hsv_z_dziurka, cfg_linii["dolny"], cfg_linii["gorny"])
            wykryte_piksele = int(np.sum(maska == 255))
            komponenty_liniowe = _znajdz_komponenty_liniowe(
                maska,
                min_pikseli=max(cfg_linii["min_pikseli"] * 10, cfg_linii["min_komponent"]),
                max_grubosc=cfg_linii["max_grubosc"],
                max_pikseli=cfg_linii["max_pikseli"],
                min_dlugosc=cfg_linii["min_dlugosc"],
            )
            najlepszy_komponent = max(komponenty_liniowe, key=lambda komponent: komponent["area"], default=None)
            maski_linii.append(
                {
                    "nazwa": nazwa_koloru,
                    "maska": maska,
                    "kolor": (0, 0, 255) if "NIEBIESKA" in nazwa_koloru else (255, 0, 255),
                    "prog": cfg_linii["min_komponent"],
                    "liczba": wykryte_piksele,
                    "komponenty": komponenty_liniowe,
                    "najlepszy_komponent": najlepszy_komponent,
                }
            )

        for wpis in maski_linii:
            najlepszy_komponent = wpis["najlepszy_komponent"]
            if najlepszy_komponent is not None:
                log("CV", "Object rejected by path filter")
                _zapisz_debug_kopalni(
                    wycinek_kwadrat,
                    hole_rect,
                    f"Linia {wpis['nazwa']} przekroczyła próg",
                    [
                        f"globalny punkt: x={int(target_pos.left)}, y={int(target_pos.top)}, w={int(target_pos.width)}, h={int(target_pos.height)}",
                        f"lokalny square: left={kwadrat_left}, top={kwadrat_top}, right={kwadrat_right}, bottom={kwadrat_bottom}",
                        f"hole: x={x_start}:{x_end}, y={y_start}:{y_end}",
                        f"zielone piksele: {int(zielone_piksele)} / próg 12",
                    ],
                    [
                        {
                            "nazwa": "zielona",
                            "maska": maska_zielona,
                            "kolor": (0, 255, 0),
                            "prog": 12,
                            "liczba": int(zielone_piksele),
                        },
                        *maski_linii,
                    ],
                )
                return False

        return True
    except Exception as e:
        log("ERROR", f"CV filter failed: {e}")
        return True


def czy_to_kopalnia():
    try:
        if czy_stop_zadany():
            return False
        img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
        if img_gra is None: return False

        sciezka_wzorca = pobierz_sciezke_zasobu(cfg.TARGET_PANEL_ANCHOR)
        wzorzec = cv2.imread(sciezka_wzorca)
        w, h, _ = wzorzec.shape

        # Szukamy dopasowania
        pos = pyautogui.locate(sciezka_wzorca, img_gra, confidence=0.7, grayscale=True)

        # Tworzymy kopię obrazu do rysowania debuga
        img_debug = img_gra.copy()

        if pos:
            # Znaleziono - rysujemy zielony prostokąt
            cv2.rectangle(img_debug, (pos.left, pos.top), (pos.left + pos.width, pos.top + pos.height), (0, 255, 0), 3)
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_OK.png"), img_debug)

            g_left, g_top = pos.left + okno_x, pos.top + okno_y
            log("OCR", "Anchor point found")
            return True
        else:
            # Nie znaleziono - rysujemy czerwony "X" lub ramkę
            cv2.putText(img_debug, "BRAK DOPASOWANIA", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_FAIL.png"), img_debug)

            log("WARNING", "Anchor point not found")
            return False

    except Exception as e:
        log("ERROR", f"Anchor detection failed: {e}")
        return False


def czy_to_kopalnia(proby=4, opoznienie=0.3, prog_dopasowania=0.58):
    try:
        sciezka_wzorca = pobierz_sciezke_zasobu(cfg.TARGET_PANEL_ANCHOR)
        wzorzec = cv2.imread(sciezka_wzorca)
        if wzorzec is None:
            log("ERROR", "Anchor template could not be loaded")
            return False

        wzorzec_szary = cv2.cvtColor(wzorzec, cv2.COLOR_BGR2GRAY)
        wysokosc_wzorca, szerokosc_wzorca = wzorzec_szary.shape[:2]
        najlepszy_wynik = -1.0
        najlepsza_pozycja = None
        ostatni_debug = None

        for numer_proby in range(1, proby + 1):
            if czy_stop_zadany():
                return False

            img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
            if img_gra is None:
                if numer_proby < proby and not sleep_przerywalny(opoznienie):
                    return False
                continue

            img_szary = cv2.cvtColor(img_gra, cv2.COLOR_BGR2GRAY)
            search_x1 = int(img_gra.shape[1] * 0.15)
            search_x2 = int(img_gra.shape[1] * 0.85)
            search_y1 = int(img_gra.shape[0] * 0.30)
            search_y2 = int(img_gra.shape[0] * 0.95)

            search_roi = img_szary[search_y1:search_y2, search_x1:search_x2]
            if (
                search_roi.shape[0] < wysokosc_wzorca
                or search_roi.shape[1] < szerokosc_wzorca
            ):
                if numer_proby < proby and not sleep_przerywalny(opoznienie):
                    return False
                continue

            wynik = cv2.matchTemplate(search_roi, wzorzec_szary, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc_local = cv2.minMaxLoc(wynik)
            max_loc = (max_loc_local[0] + search_x1, max_loc_local[1] + search_y1)

            ostatni_debug = img_gra.copy()
            cv2.rectangle(ostatni_debug, (search_x1, search_y1), (search_x2, search_y2), (120, 120, 120), 1)
            if max_val > najlepszy_wynik:
                najlepszy_wynik = float(max_val)
                najlepsza_pozycja = max_loc

            lewy_gorny = max_loc
            prawy_dol = (max_loc[0] + szerokosc_wzorca, max_loc[1] + wysokosc_wzorca)

            if max_val >= prog_dopasowania:
                cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 255, 0), 3)
                cv2.putText(
                    ostatni_debug,
                    f"match={max_val:.3f}",
                    (max(10, lewy_gorny[0]), max(35, lewy_gorny[1] - 12)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    (0, 255, 0),
                    2,
                )
                _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_OK.png"), ostatni_debug)

                g_left, g_top = lewy_gorny[0] + okno_x, lewy_gorny[1] + okno_y
                log("OCR", "Anchor point found")
                return True

            cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 200, 255), 2)
            cv2.putText(
                ostatni_debug,
                f"match={max_val:.3f} < {prog_dopasowania:.2f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
            )
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_FAIL.png"), ostatni_debug)

            if numer_proby < proby and not sleep_przerywalny(opoznienie):
                return False

        if ostatni_debug is not None and najlepsza_pozycja is not None:
            lewy_gorny = najlepsza_pozycja
            prawy_dol = (najlepsza_pozycja[0] + szerokosc_wzorca, najlepsza_pozycja[1] + wysokosc_wzorca)
            cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 0, 255), 2)
            cv2.putText(
                ostatni_debug,
                f"best={najlepszy_wynik:.3f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
            )
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_FAIL.png"), ostatni_debug)

        log("WARNING", "Anchor point not found")
        return False

    except Exception as e:
        log("ERROR", f"Anchor detection failed: {e!r}")
        return False


def czy_to_kopalnia(proby=4, opoznienie=0.3, prog_dopasowania=0.58, prog_panelu=0.008):
    try:
        sciezka_wzorca = pobierz_sciezke_zasobu(cfg.TARGET_PANEL_ANCHOR)
        wzorzec = cv2.imread(sciezka_wzorca)
        if wzorzec is None:
            log("ERROR", "Anchor template could not be loaded")
            return False

        wzorzec_szary = cv2.cvtColor(wzorzec, cv2.COLOR_BGR2GRAY)
        wysokosc_wzorca, szerokosc_wzorca = wzorzec_szary.shape[:2]
        najlepszy_wynik = -1.0
        najlepszy_panel_ratio = 0.0
        najlepsza_pozycja = None
        ostatni_debug = None

        for numer_proby in range(1, proby + 1):
            if czy_stop_zadany():
                return False

            img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
            if img_gra is None:
                if numer_proby < proby and not sleep_przerywalny(opoznienie):
                    return False
                continue

            img_szary = cv2.cvtColor(img_gra, cv2.COLOR_BGR2GRAY)
            wynik = cv2.matchTemplate(img_szary, wzorzec_szary, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(wynik)

            ostatni_debug = img_gra.copy()
            if max_val > najlepszy_wynik:
                najlepszy_wynik = float(max_val)
                najlepsza_pozycja = max_loc

            lewy_gorny = max_loc
            prawy_dol = (max_loc[0] + szerokosc_wzorca, max_loc[1] + wysokosc_wzorca)

            panel_left = min(img_gra.shape[1], max(0, max_loc[0] + szerokosc_wzorca + 10))
            panel_top = max(0, max_loc[1] - 10)
            panel_right = min(img_gra.shape[1], max_loc[0] + szerokosc_wzorca + 260)
            panel_bottom = min(img_gra.shape[0], max_loc[1] + wysokosc_wzorca + 40)

            panel_ratio = 0.0
            if panel_right > panel_left and panel_bottom > panel_top:
                panel_roi = img_gra[panel_top:panel_bottom, panel_left:panel_right]
                panel_hsv = cv2.cvtColor(panel_roi, cv2.COLOR_BGR2HSV)
                light_mask = (panel_hsv[:, :, 2] > 180) & (panel_hsv[:, :, 1] < 120)
                panel_ratio = float(light_mask.sum()) / float(light_mask.size)
                najlepszy_panel_ratio = max(najlepszy_panel_ratio, panel_ratio)

            if max_val >= prog_dopasowania and panel_ratio >= prog_panelu:
                cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 255, 0), 3)
                cv2.putText(
                    ostatni_debug,
                    f"match={max_val:.3f} panel={panel_ratio:.3f}",
                    (max(10, lewy_gorny[0]), max(35, lewy_gorny[1] - 12)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    (0, 255, 0),
                    2,
                )
                _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_OK.png"), ostatni_debug)

                g_left, g_top = lewy_gorny[0] + okno_x, lewy_gorny[1] + okno_y
                log("OCR", "Anchor point found")
                return True

            cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 200, 255), 2)
            cv2.putText(
                ostatni_debug,
                f"match={max_val:.3f} panel={panel_ratio:.3f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
            )
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_FAIL.png"), ostatni_debug)

            if numer_proby < proby and not sleep_przerywalny(opoznienie):
                return False

        if ostatni_debug is not None and najlepsza_pozycja is not None:
            lewy_gorny = najlepsza_pozycja
            prawy_dol = (najlepsza_pozycja[0] + szerokosc_wzorca, najlepsza_pozycja[1] + wysokosc_wzorca)
            cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 0, 255), 2)
            cv2.putText(
                ostatni_debug,
                f"best={najlepszy_wynik:.3f} panel={najlepszy_panel_ratio:.3f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
            )
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_FAIL.png"), ostatni_debug)

        log("WARNING", "Anchor point not found")
        return False

    except Exception as e:
        log("ERROR", f"Anchor detection failed: {e!r}")
        return False


def czy_to_kopalnia(proby=4, opoznienie=0.3, prog_dopasowania=0.58, prog_panelu=0.008):
    try:
        sciezka_wzorca = pobierz_sciezke_zasobu(cfg.TARGET_PANEL_ANCHOR)
        wzorzec = cv2.imread(sciezka_wzorca)
        if wzorzec is None:
            log("ERROR", "Anchor template could not be loaded")
            return False

        wzorzec_szary = cv2.cvtColor(wzorzec, cv2.COLOR_BGR2GRAY)
        wysokosc_wzorca, szerokosc_wzorca = wzorzec_szary.shape[:2]
        najlepszy_wynik = -1.0
        najlepszy_panel_ratio = 0.0
        najlepsza_pozycja = None
        ostatni_debug = None

        for numer_proby in range(1, proby + 1):
            if czy_stop_zadany():
                return False

            img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
            if img_gra is None:
                if numer_proby < proby and not sleep_przerywalny(opoznienie):
                    return False
                continue

            img_szary = cv2.cvtColor(img_gra, cv2.COLOR_BGR2GRAY)
            search_x1 = int(img_gra.shape[1] * 0.15)
            search_x2 = int(img_gra.shape[1] * 0.85)
            search_y1 = int(img_gra.shape[0] * 0.30)
            search_y2 = int(img_gra.shape[0] * 0.95)

            search_roi = img_szary[search_y1:search_y2, search_x1:search_x2]
            if search_roi.shape[0] < wysokosc_wzorca or search_roi.shape[1] < szerokosc_wzorca:
                if numer_proby < proby and not sleep_przerywalny(opoznienie):
                    return False
                continue

            wynik = cv2.matchTemplate(search_roi, wzorzec_szary, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc_local = cv2.minMaxLoc(wynik)
            max_loc = (max_loc_local[0] + search_x1, max_loc_local[1] + search_y1)

            ostatni_debug = img_gra.copy()
            cv2.rectangle(ostatni_debug, (search_x1, search_y1), (search_x2, search_y2), (120, 120, 120), 1)
            if max_val > najlepszy_wynik:
                najlepszy_wynik = float(max_val)
                najlepsza_pozycja = max_loc

            lewy_gorny = max_loc
            prawy_dol = (max_loc[0] + szerokosc_wzorca, max_loc[1] + wysokosc_wzorca)

            panel_left = min(img_gra.shape[1], max(0, max_loc[0] + szerokosc_wzorca + 10))
            panel_top = max(0, max_loc[1] - 10)
            panel_right = min(img_gra.shape[1], max_loc[0] + szerokosc_wzorca + 260)
            panel_bottom = min(img_gra.shape[0], max_loc[1] + wysokosc_wzorca + 40)

            panel_ratio = 0.0
            if panel_right > panel_left and panel_bottom > panel_top:
                panel_roi = img_gra[panel_top:panel_bottom, panel_left:panel_right]
                panel_hsv = cv2.cvtColor(panel_roi, cv2.COLOR_BGR2HSV)
                light_mask = (panel_hsv[:, :, 2] > 180) & (panel_hsv[:, :, 1] < 120)
                panel_ratio = float(light_mask.sum()) / float(light_mask.size)
                najlepszy_panel_ratio = max(najlepszy_panel_ratio, panel_ratio)

            if max_val >= prog_dopasowania and panel_ratio >= prog_panelu:
                cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 255, 0), 3)
                cv2.putText(
                    ostatni_debug,
                    f"match={max_val:.3f} panel={panel_ratio:.3f}",
                    (max(10, lewy_gorny[0]), max(35, lewy_gorny[1] - 12)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.9,
                    (0, 255, 0),
                    2,
                )
                _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_OK.png"), ostatni_debug)

                g_left, g_top = lewy_gorny[0] + okno_x, lewy_gorny[1] + okno_y
                log("OCR", "Anchor point found")
                return True

            cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 200, 255), 2)
            cv2.putText(
                ostatni_debug,
                f"match={max_val:.3f} panel={panel_ratio:.3f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
            )
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_FAIL.png"), ostatni_debug)

            if numer_proby < proby and not sleep_przerywalny(opoznienie):
                return False

        if ostatni_debug is not None and najlepsza_pozycja is not None:
            lewy_gorny = najlepsza_pozycja
            prawy_dol = (najlepsza_pozycja[0] + szerokosc_wzorca, najlepsza_pozycja[1] + wysokosc_wzorca)
            cv2.rectangle(ostatni_debug, lewy_gorny, prawy_dol, (0, 0, 255), 2)
            cv2.putText(
                ostatni_debug,
                f"best={najlepszy_wynik:.3f} panel={najlepszy_panel_ratio:.3f}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 0, 255),
                2,
            )
            _zapisz_obraz_debug(os.path.join(FOLDER_APPDATA, "debug_weryfikacja_FAIL.png"), ostatni_debug)

        log("WARNING", "Anchor point not found")
        return False

    except Exception as e:
        log("ERROR", f"Anchor detection failed: {e!r}")
        return False


def obsluz_sekwencje_guzikow(kopalnia_pos=None):
    for idx, nazwa_pliku in enumerate(cfg.ACTION_SEQUENCE_IMAGES):
        log("ACTION", f"Executing step {idx + 1}")
        znaleziono = False

        if idx == 0:
            time.sleep(1.2)
        else:
            time.sleep(0.5)

        if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2]:
            time.sleep(1.5)

        for i in range(10):
            try:
                if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2] and i < 2:
                    time.sleep(1.0)

                img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
                if img_gra is None:
                    time.sleep(0.5)
                    continue

                wzorzec = cv2.imread(pobierz_sciezke_zasobu(nazwa_pliku))
                if wzorzec is None:
                    time.sleep(0.5)
                    continue

                h, w, _ = wzorzec.shape
                bazowy_conf = 0.45 if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2] else 0.65
                conf_kroku = max(0.35, bazowy_conf - (max(0, i - 2) * 0.05))

                res = cv2.matchTemplate(img_gra, wzorzec, cv2.TM_CCOEFF_NORMED)
                min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(res)

                if max_val >= conf_kroku:
                    center_x_lokalny = max_loc[0] + int(w / 2)
                    center_y_lokalny = max_loc[1] + int(h / 2)
                    global_x = center_x_lokalny + okno_x
                    global_y = center_y_lokalny + okno_y

                    ludzki_ruch_do(global_x, global_y)
                    time.sleep(random.uniform(0.2, 0.5))
                    pyautogui.click()

                    znaleziono = True
                    time.sleep(random.uniform(1.5, 2.5))
                    break

                if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2] and i == 6:
                    log("WARNING", "Action step retry required")
                    try:
                        stary_wzorzec = cv2.imread(pobierz_sciezke_zasobu(cfg.ACTION_SEQUENCE_IMAGES[1]))
                        res_stary = cv2.matchTemplate(img_gra, stary_wzorzec, cv2.TM_CCOEFF_NORMED)
                        _, _, _, max_loc_stary = cv2.minMaxLoc(res_stary)
                        ludzki_ruch_do(max_loc_stary[0] + okno_x + 10, max_loc_stary[1] + okno_y + 10)
                        pyautogui.click()
                    except:
                        pass

            except Exception as e:
                log("WARNING", f"Action step retry failed: {e}")

            time.sleep(0.4)

        # 🌟 ZABEZPIECZENIE AWARYJNE
        if not znaleziono:
            log("ERROR", f"Action step {idx + 1} failed")

            # Zapisujemy zrzut ekranu, żebyś mógł zdiagnozować, dlaczego nie widział guzika
            try:
                sciezka_bledu = os.path.join(FOLDER_APPDATA, f"DEBUG_BLAD_{os.path.basename(nazwa_pliku)}.png")
                _zapisz_obraz_debug(sciezka_bledu, img_gra)
                log("SYSTEM", "Diagnostic image saved")
            except:
                pass

            # Uruchamiamy czyszczenie ekranu przed powrotem do szukania kopalni
            awaryjne_zamkniecie_okien()
            return False

    log("SUCCESS", "Sequence completed")
    return True


def wykonaj_ruch_eksploracyjny():
    global kierunek_poziomy, kroki_w_poziomie, licznik_pasow_w_gore

    aktywuj_i_wysun_gre()
    time.sleep(0.2)

    szansa_na_afk = pobierz_ustawienie("antyafk_szansa")
    user_max_krokow = pobierz_ustawienie("max_krokow_poziom")
    user_max_pasow = pobierz_ustawienie("max_pasow_w_gore")
    user_czas_ruchu_strzalek = max(0.1, float(pobierz_ustawienie("czas_ruchu_strzalek")))
    user_czas_dol = pobierz_ustawienie("czas_powrotu_dol")

    if random.random() < szansa_na_afk:
        sekundy_pauzy = random.randint(30, 60)
        log("SYSTEM", f"Worker paused for {sekundy_pauzy} seconds")
        start_pauzy = time.time()
        while time.time() - start_pauzy < sekundy_pauzy:
            if random.random() < 0.4:
                w, h = pyautogui.size()
                ludzki_ruch_do(random.randint(int(w * 0.2), int(w * 0.8)), random.randint(int(h * 0.2), int(h * 0.8)))
            time.sleep(random.randint(5, 12))
    elif random.random() < 0.15:
        time.sleep(random.uniform(3.0, 7.0))

    if kroki_w_poziomie < user_max_krokow:
        klucz = cfg.KLUCZ_PRAWO if kierunek_poziomy == 1 else cfg.KLUCZ_LEWO
        press_key(klucz)
        time.sleep(_czas_z_jitterem(user_czas_ruchu_strzalek, odchylenie=max(0.05, user_czas_ruchu_strzalek * 0.2), minimum=0.1))
        release_key(klucz)
        kroki_w_poziomie += 1
    else:
        licznik_pasow_w_gore += 1
        if licznik_pasow_w_gore >= user_max_pasow:
            log("ACTION", "Resetting scan position")
            press_key(cfg.KLUCZ_DOL)
            time.sleep(_czas_z_jitterem(user_czas_dol, odchylenie=max(0.1, user_czas_dol * 0.15), minimum=0.2))
            release_key(cfg.KLUCZ_DOL)
            licznik_pasow_w_gore = 0
            kroki_w_poziomie = 0
            kierunek_poziomy = 1
            time.sleep(random.uniform(3.0, 4.5))
            return
        else:
            log("ACTION", "Advancing scan region")
            press_key(cfg.KLUCZ_GORA)
            time.sleep(_czas_z_jitterem(user_czas_ruchu_strzalek, odchylenie=max(0.05, user_czas_ruchu_strzalek * 0.25), minimum=0.1))
            release_key(cfg.KLUCZ_GORA)
            kroki_w_poziomie = 0
            kierunek_poziomy *= -1
            time.sleep(random.uniform(2.0, 3.0))
            return
    time.sleep(random.uniform(1.5, 2.5))


def aktywuj_i_wysun_gre():
    okna = gw.getWindowsWithTitle(TARGET_WINDOW_TITLE)
    if not okna:
        log("ERROR", "Target window not found")
        return False
    okno = okna[0]
    hwnd = okno._hWnd
    try:
        if okno.isMinimized:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            time.sleep(0.2)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
        win32gui.SetActiveWindow(hwnd)
        log("SYSTEM", "Target window activated")
        return True
    except Exception as e:
        log("WARNING", f"Direct window activation failed: {e}")
        try:
            bezpieczne_x, bezpieczne_y = _ogranicz_wspolrzedne_ekranu(okno.left + 15, okno.top + 15)
            _ustaw_kursor_natywnie(bezpieczne_x, bezpieczne_y)
            pyautogui.click()
            return True
        except pyautogui.FailSafeException:
            return False


def awaryjne_zamkniecie_okien():
    """Zamyka zacięte menu w grze poprzez kliknięcie w bezpieczne miejsce i użycie ESC"""
    log("WARNING", "Recovering from interrupted sequence")
    try:
        img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
        if img_gra is None: return

        # Klikamy 2 razy w "bezpieczne" miejsce (np. okolice lewego górnego rogu, tuż pod profilem)
        bezpieczne_x = okno_x + 50
        bezpieczne_y = okno_y + 150

        bezpieczne_x, bezpieczne_y = _ogranicz_wspolrzedne_ekranu(bezpieczne_x, bezpieczne_y)

        try:
            pyautogui.moveTo(bezpieczne_x, bezpieczne_y, duration=0.2)
            pyautogui.click()
            time.sleep(0.3)
            pyautogui.click()
        except pyautogui.FailSafeException:
            log("SYSTEM", "Input fail-safe triggered")
            return False

        # Opcjonalnie: Symulacja klawisza ESC (często zamyka okna w grach)
        # press_key(0x01) # 0x01 to kod ESCAPE w DirectInput
        # time.sleep(0.1)
        # release_key(0x01)

        time.sleep(1.0)
        log("SYSTEM", "Recovery completed")
    except Exception as e:
        log("ERROR", f"Recovery failed: {e}")


def rozpoznaj_wartosc_kopalni(kopalnia, przesuniecie_okna):
    log("OCR", "Scanning text region")
    if czy_stop_zadany():
        return 10
    obraz_okna_gry, _ = pobierz_czysty_ekran_gry()
    if obraz_okna_gry is None: return 10

    try:
        wszystkie_teksty = reader.readtext(obraz_okna_gry)
        znaleziony_box = None
        for box, tekst, confidence in wszystkie_teksty:
            tekst_clean = tekst.lower().strip()
            if "rezerw" in tekst_clean or "rez" in tekst_clean:
                log("OCR", "Anchor point found")
                znaleziony_box = box
                break

        if znaleziony_box:
            x_prawy_koniec_napisu = int(znaleziony_box[1][0])
            y_gora_napisu = int(znaleziony_box[0][1])
            y_dol_napisu = int(znaleziony_box[2][1])
            wysokosc_napisu = y_dol_napisu - y_gora_napisu

            # Zwiększamy delikatnie marginesy, żeby nie ucięło zera
            x1 = x_prawy_koniec_napisu + 5
            y1 = y_gora_napisu - 8
            szerokosc_szukania = 200
            x2 = x1 + szerokosc_szukania
            y2 = y1 + wysokosc_napisu + 16

            h_max, w_max, _ = obraz_okna_gry.shape
            x1, x2 = max(0, x1), min(w_max, x2)
            y1, y2 = max(0, y1), min(h_max, y2)

            wycinek = obraz_okna_gry[y1:y2, x1:x2]
            szary = cv2.cvtColor(wycinek, cv2.COLOR_BGR2GRAY)
            powiekszony = cv2.resize(szary, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
            _, czarno_bialy = cv2.threshold(powiekszony, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

            # 🌟 Zdejmujemy allowlist, żeby EasyOCR złapało literę O zamiast ucinać znak
            wynik_liczby = reader.readtext(czarno_bialy)
            if wynik_liczby:
                odczytany_tekst = wynik_liczby[0][1]

                # 🌟 KRYTYCZNA POPRAWKA: Zamieniamy litery na cyfrę zero
                odczytany_tekst = odczytany_tekst.replace('O', '0').replace('o', '0').replace('Q', '0').replace('D',
                                                                                                                '0')

                czyste_cyfry = re.sub(r'[^0-9]', '', odczytany_tekst)
                if czyste_cyfry:
                    wartosc = int(czyste_cyfry)
                    log("OCR", f"Detected value: {wartosc}")
                    return wartosc

        log("WARNING", "OCR value not found; using fallback")
        return 10
    except Exception as e:
        log("ERROR", f"OCR failed: {e}")
        return 10


# =========================================================================
# 📦 EMULACJA INSTANCJI "BOT" DLA PEŁNEJ KOMPATYBILNOŚCI Z main.py
# =========================================================================
def obsluz_sekwencje_guzikow(kopalnia_pos=None):
    if czy_stop_zadany():
        return False

    for idx, nazwa_pliku in enumerate(cfg.ACTION_SEQUENCE_IMAGES):
        if czy_stop_zadany():
            return False

        log("ACTION", f"Executing step {idx + 1}")
        znaleziono = False

        if idx == 0:
            if not sleep_przerywalny(1.2):
                return False
        else:
            if not sleep_przerywalny(0.5):
                return False

        if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2]:
            if not sleep_przerywalny(1.5):
                return False

        for i in range(10):
            if czy_stop_zadany():
                return False

            try:
                if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2] and i < 2:
                    if not sleep_przerywalny(1.0):
                        return False

                img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
                if img_gra is None:
                    if not sleep_przerywalny(0.5):
                        return False
                    continue

                wzorzec = cv2.imread(pobierz_sciezke_zasobu(nazwa_pliku))
                if wzorzec is None:
                    if not sleep_przerywalny(0.5):
                        return False
                    continue

                h, w, _ = wzorzec.shape
                bazowy_conf = 0.45 if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2] else 0.65
                conf_kroku = max(0.35, bazowy_conf - (max(0, i - 2) * 0.05))

                res = cv2.matchTemplate(img_gra, wzorzec, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(res)

                if max_val >= conf_kroku:
                    center_x_lokalny = max_loc[0] + int(w / 2)
                    center_y_lokalny = max_loc[1] + int(h / 2)
                    global_x = center_x_lokalny + okno_x
                    global_y = center_y_lokalny + okno_y

                    if not ludzki_ruch_do(global_x, global_y):
                        return False
                    if not sleep_przerywalny(random.uniform(0.2, 0.5)):
                        return False
                    if czy_stop_zadany():
                        return False
                    pyautogui.click()

                    znaleziono = True
                    if not sleep_przerywalny(random.uniform(1.5, 2.5)):
                        return False
                    break

                if nazwa_pliku == cfg.ACTION_SEQUENCE_IMAGES[2] and i == 6:
                    log("WARNING", "Action step retry required")
                    try:
                        stary_wzorzec = cv2.imread(pobierz_sciezke_zasobu(cfg.ACTION_SEQUENCE_IMAGES[1]))
                        res_stary = cv2.matchTemplate(img_gra, stary_wzorzec, cv2.TM_CCOEFF_NORMED)
                        _, _, _, max_loc_stary = cv2.minMaxLoc(res_stary)
                        if ludzki_ruch_do(max_loc_stary[0] + okno_x + 10, max_loc_stary[1] + okno_y + 10):
                            if not czy_stop_zadany():
                                pyautogui.click()
                    except Exception:
                        pass

            except Exception as e:
                log("WARNING", f"Action step retry failed: {e}")

            if not sleep_przerywalny(0.4):
                return False

        if not znaleziono:
            log("ERROR", f"Action step {idx + 1} failed")

            try:
                sciezka_bledu = os.path.join(FOLDER_APPDATA, f"DEBUG_BLAD_{os.path.basename(nazwa_pliku)}.png")
                _zapisz_obraz_debug(sciezka_bledu, img_gra)
                log("SYSTEM", "Diagnostic image saved")
            except Exception:
                pass

            if not czy_stop_zadany():
                awaryjne_zamkniecie_okien()
            return False

    log("SUCCESS", "Sequence completed")
    return True


def wykonaj_ruch_eksploracyjny_myszka():
    global kierunek_poziomy, kroki_w_poziomie, licznik_pasow_w_gore

    if czy_stop_zadany():
        return False

    img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
    if img_gra is None:
        return False

    h_okna, w_okna = img_gra.shape[:2]
    start_x_baza = okno_x + (w_okna // 2)
    start_y_baza = okno_y + (h_okna // 2)
    user_max_krokow = pobierz_ustawienie("max_krokow_poziom")
    user_max_pasow = pobierz_ustawienie("max_pasow_w_gore")
    user_czas_dol = pobierz_ustawienie("czas_powrotu_dol")

    def przeciagnij_mape(start_x, start_y, cel_x, cel_y, czas_mnoznik=1.0):
        if czy_stop_zadany():
            return False

        if not _przesun_mysz_bezpiecznie(start_x, start_y, random.uniform(0.025, 0.05) * czas_mnoznik):
            return False

        if czy_stop_zadany():
            return False

        try:
            pyautogui.mouseDown(button='left')
        except pyautogui.FailSafeException:
            log("SYSTEM", "Input fail-safe triggered")
            return False
        try:
            if not sleep_przerywalny(random.uniform(0.006, 0.015) * czas_mnoznik):
                return False

            kroki_dragu = random.randint(2, 3)

            for i in range(1, kroki_dragu + 1):
                if czy_stop_zadany():
                    return False

                proporcja = i / kroki_dragu
                drzenie_x = random.randint(-10, 10) if i != kroki_dragu else 0
                drzenie_y = random.randint(-10, 10) if i != kroki_dragu else 0
                pos_x = int(start_x + (cel_x - start_x) * proporcja) + drzenie_x
                pos_y = int(start_y + (cel_y - start_y) * proporcja) + drzenie_y

                if not _przesun_mysz_bezpiecznie(pos_x, pos_y, random.uniform(0.011, 0.024) * czas_mnoznik):
                    return False

            if random.random() < 0.25:
                if not _przesun_mysz_bezpiecznie(cel_x + random.randint(-8, 8), cel_y + random.randint(-8, 8), random.uniform(0.012, 0.024) * czas_mnoznik):
                    return False
                if not _przesun_mysz_bezpiecznie(cel_x, cel_y, random.uniform(0.012, 0.024) * czas_mnoznik):
                    return False

            return True
        finally:
            try:
                pyautogui.mouseUp(button='left')
            except pyautogui.FailSafeException:
                pass

    def powrot_na_dol_mapy():
        if czy_stop_zadany():
            return False

        start_x = start_x_baza + random.randint(-int(w_okna * 0.10), int(w_okna * 0.10))
        start_y = start_y_baza + random.randint(-int(h_okna * 0.06), int(h_okna * 0.06))
        start_x = max(okno_x + 20, min(start_x, okno_x + w_okna - 20))
        start_y = max(okno_y + 20, min(start_y, okno_y + h_okna - 20))

        cel_x = start_x + random.randint(-int(w_okna * 0.04), int(w_okna * 0.04))
        cel_y = okno_y + int(h_okna * random.uniform(0.08, 0.20))
        cel_x = max(okno_x + 20, min(cel_x, okno_x + w_okna - 20))
        cel_y = max(okno_y + 20, min(cel_y, okno_y + h_okna - 20))

        log("ACTION", "Resetting scan position")

        if not _przesun_mysz_bezpiecznie(start_x, start_y, random.uniform(0.025, 0.05)):
            return False

        if czy_stop_zadany():
            return False

        try:
            pyautogui.mouseDown(button='left')
        except pyautogui.FailSafeException:
            log("SYSTEM", "Input fail-safe triggered")
            return False

        try:
            if not sleep_przerywalny(random.uniform(0.015, 0.03)):
                return False

            calkowity_czas = max(0.2, float(user_czas_dol) * 0.45)
            kroki_dragu = max(4, min(10, int(calkowity_czas / 0.24)))

            for i in range(1, kroki_dragu + 1):
                if czy_stop_zadany():
                    return False

                proporcja = i / kroki_dragu
                drzenie_x = random.randint(-8, 8) if i != kroki_dragu else 0
                drzenie_y = random.randint(-8, 8) if i != kroki_dragu else 0
                pos_x = int(start_x + (cel_x - start_x) * proporcja) + drzenie_x
                pos_y = int(start_y + (cel_y - start_y) * proporcja) + drzenie_y
                czas_kroku = max(0.025, (calkowity_czas / kroki_dragu) * random.uniform(0.7, 1.0))

                if not _przesun_mysz_bezpiecznie(pos_x, pos_y, czas_kroku):
                    return False

            return True
        finally:
            try:
                pyautogui.mouseUp(button='left')
            except pyautogui.FailSafeException:
                pass

    szansa_na_afk = pobierz_ustawienie("antyafk_szansa")

    if random.random() < szansa_na_afk:
        sekundy_pauzy = random.randint(30, 60)
        log("SYSTEM", f"Worker paused for {sekundy_pauzy} seconds")
        start_pauzy = time.time()
        while time.time() - start_pauzy < sekundy_pauzy:
            if czy_stop_zadany():
                return False
            if random.random() < 0.4:
                w, h = pyautogui.size()
                if not ludzki_ruch_do(random.randint(int(w * 0.2), int(w * 0.8)),
                                      random.randint(int(h * 0.2), int(h * 0.8))):
                    return False
            if not sleep_przerywalny(random.randint(5, 12)):
                return False
    elif random.random() < 0.15:
        if not sleep_przerywalny(random.uniform(3.0, 7.0)):
            return False

    if kroki_w_poziomie < user_max_krokow:
        start_x = start_x_baza + random.randint(-int(w_okna * 0.09), int(w_okna * 0.09))
        start_y = start_y_baza + random.randint(-int(h_okna * 0.08), int(h_okna * 0.08))
        start_x = max(okno_x + 20, min(start_x, okno_x + w_okna - 20))
        start_y = max(okno_y + 20, min(start_y, okno_y + h_okna - 20))

        if kierunek_poziomy == 1:
            cel_x = okno_x + int(w_okna * random.uniform(0.90, 0.98))
        else:
            cel_x = okno_x + int(w_okna * random.uniform(0.02, 0.10))
        cel_y = start_y + random.randint(-int(h_okna * 0.03), int(h_okna * 0.03))

        log("ACTION", "Advancing scan region")

        if not przeciagnij_mape(start_x, start_y, cel_x, cel_y):
            return False

        kroki_w_poziomie += 1
        if not sleep_przerywalny(random.uniform(0.12, 0.24)):
            return False
        return True

    licznik_pasow_w_gore += 1
    if licznik_pasow_w_gore >= user_max_pasow:
        log("ACTION", "Resetting scan position")
        if not powrot_na_dol_mapy():
            return False

        licznik_pasow_w_gore = 0
        kroki_w_poziomie = 0
        kierunek_poziomy = 1
        if not sleep_przerywalny(random.uniform(0.8, 1.2)):
            return False
        return True

    log("ACTION", "Advancing scan region")
    start_x = start_x_baza + random.randint(-int(w_okna * 0.10), int(w_okna * 0.10))
    start_y = start_y_baza + random.randint(-int(h_okna * 0.06), int(h_okna * 0.06))
    start_x = max(okno_x + 20, min(start_x, okno_x + w_okna - 20))
    start_y = max(okno_y + 20, min(start_y, okno_y + h_okna - 20))
    cel_x = start_x + random.randint(-int(w_okna * 0.04), int(w_okna * 0.04))
    cel_y = okno_y + int(h_okna * random.uniform(0.88, 0.98))
    cel_x = max(okno_x + 20, min(cel_x, okno_x + w_okna - 20))
    cel_y = max(okno_y + 20, min(cel_y, okno_y + h_okna - 20))

    if not przeciagnij_mape(start_x, start_y, cel_x, cel_y, czas_mnoznik=0.48):
        return False

    kroki_w_poziomie = 0
    kierunek_poziomy *= -1

    if not sleep_przerywalny(random.uniform(0.08, 0.16)):
        return False
    return True


def wykonaj_ruch_eksploracyjny():
    global kierunek_poziomy, kroki_w_poziomie, licznik_pasow_w_gore

    if czy_stop_zadany():
        return False

    if not aktywuj_i_wysun_gre():
        return False
    if not sleep_przerywalny(0.2):
        return False

    if bool(pobierz_ustawienie("ruch_myszka")):
        return wykonaj_ruch_eksploracyjny_myszka()
    szansa_na_afk = pobierz_ustawienie("antyafk_szansa")
    user_max_krokow = pobierz_ustawienie("max_krokow_poziom")
    user_max_pasow = pobierz_ustawienie("max_pasow_w_gore")
    user_czas_ruchu_strzalek = max(0.1, float(pobierz_ustawienie("czas_ruchu_strzalek")))
    user_czas_dol = pobierz_ustawienie("czas_powrotu_dol")

    if random.random() < szansa_na_afk:
        sekundy_pauzy = random.randint(30, 60)
        log("SYSTEM", f"Worker paused for {sekundy_pauzy} seconds")
        start_pauzy = time.time()
        while time.time() - start_pauzy < sekundy_pauzy:
            if czy_stop_zadany():
                return False
            if random.random() < 0.4:
                w, h = pyautogui.size()
                if not ludzki_ruch_do(random.randint(int(w * 0.2), int(w * 0.8)),
                                      random.randint(int(h * 0.2), int(h * 0.8))):
                    return False
            if not sleep_przerywalny(random.randint(5, 12)):
                return False
    elif random.random() < 0.15:
            if not sleep_przerywalny(random.uniform(3.0, 7.0)):
                return False

    if kroki_w_poziomie < user_max_krokow:
        klucz = cfg.KLUCZ_PRAWO if kierunek_poziomy == 1 else cfg.KLUCZ_LEWO
        czas_trzymania = _czas_z_jitterem(
            user_czas_ruchu_strzalek,
            odchylenie=max(0.05, user_czas_ruchu_strzalek * 0.2),
            minimum=0.1
        )
        log("ACTION", "Advancing scan region")
        if not press_key(klucz):
            return False
        if not sleep_przerywalny(czas_trzymania):
            release_key(klucz)
            return False
        release_key(klucz)
        kroki_w_poziomie += 1
    else:
        licznik_pasow_w_gore += 1
        if licznik_pasow_w_gore >= user_max_pasow:
            czas_trzymania_dol = _czas_z_jitterem(
                user_czas_dol,
                odchylenie=max(0.1, user_czas_dol * 0.15),
                minimum=0.2
            )
            log("ACTION", "Resetting scan position")
            if not press_key(cfg.KLUCZ_DOL):
                return False
            if not sleep_przerywalny(czas_trzymania_dol):
                release_key(cfg.KLUCZ_DOL)
                return False
            release_key(cfg.KLUCZ_DOL)
            licznik_pasow_w_gore = 0
            kroki_w_poziomie = 0
            kierunek_poziomy = 1
            if not sleep_przerywalny(random.uniform(0.8, 1.2)):
                return False
            return True

            for idx in range(1, user_max_pasow + 1):
                if not press_key(cfg.KLUCZ_DOL):
                    return False
                if not sleep_przerywalny(_czas_z_jitterem(user_czas_dol, odchylenie=max(0.1, user_czas_dol * 0.15), minimum=0.2)):
                    release_key(cfg.KLUCZ_DOL)
                    return False
                release_key(cfg.KLUCZ_DOL)
            licznik_pasow_w_gore = 0
            kroki_w_poziomie = 0
            kierunek_poziomy = 1
            if not sleep_przerywalny(random.uniform(1.5, 2.5)):
                return False
            return True
        else:
            czas_trzymania_gora = _czas_z_jitterem(
                user_czas_ruchu_strzalek,
                odchylenie=max(0.05, user_czas_ruchu_strzalek * 0.25),
                minimum=0.1
            )
            log("ACTION", "Advancing scan region")
            if not press_key(cfg.KLUCZ_GORA):
                return False
            if not sleep_przerywalny(czas_trzymania_gora):
                release_key(cfg.KLUCZ_GORA)
                return False
            release_key(cfg.KLUCZ_GORA)
            kroki_w_poziomie = 0
            kierunek_poziomy *= -1
            if not sleep_przerywalny(random.uniform(1.0, 1.8)):
                return False
            return True

    if not sleep_przerywalny(random.uniform(1.5, 2.5)):
        return False
    return True


def aktywuj_i_wysun_gre():
    if czy_stop_zadany():
        return False

    okna = gw.getWindowsWithTitle(TARGET_WINDOW_TITLE)
    if not okna:
        log("ERROR", "Target window not found")
        return False
    okno = okna[0]
    hwnd = okno._hWnd
    try:
        if okno.isMinimized:
            if czy_stop_zadany():
                return False
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            if not sleep_przerywalny(0.2):
                return False
        if czy_stop_zadany():
            return False
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
        win32gui.SetActiveWindow(hwnd)
        log("SYSTEM", "Target window activated")
        return not czy_stop_zadany()
    except Exception as e:
        log("WARNING", f"Direct window activation failed: {e}")
        try:
            if not czy_stop_zadany():
                bezpieczne_x, bezpieczne_y = _ogranicz_wspolrzedne_ekranu(okno.left + 15, okno.top + 15)
                _ustaw_kursor_natywnie(bezpieczne_x, bezpieczne_y)
                pyautogui.click()
                return not czy_stop_zadany()
            return False
        except pyautogui.FailSafeException:
            return False


def awaryjne_zamkniecie_okien():
    """Zamyka zaciete menu w grze poprzez klikniecie w bezpieczne miejsce i uzycie ESC"""
    if czy_stop_zadany():
        return False

    log("WARNING", "Recovering from interrupted sequence")
    try:
        img_gra, (okno_x, okno_y) = pobierz_czysty_ekran_gry()
        if img_gra is None or czy_stop_zadany():
            return False

        bezpieczne_x = okno_x + 50
        bezpieczne_y = okno_y + 150

        if not _przesun_mysz_bezpiecznie(bezpieczne_x, bezpieczne_y, 0.2):
            return False
        if czy_stop_zadany():
            return False
        pyautogui.click()
        if not sleep_przerywalny(0.3):
            return False
        if czy_stop_zadany():
            return False
        pyautogui.click()
        if not sleep_przerywalny(1.0):
            return False

        log("SYSTEM", "Recovery completed")
        return not czy_stop_zadany()
    except Exception as e:
        log("ERROR", f"Recovery failed: {e}")
        return False


# Neutralne aliasy API używane przez GUI publicznej wersji repo.
find_targets = szukaj_kopalni_100p
read_capacity_state = sprawdz_kolejke_100p
is_target_available = czy_kopalnia_wolna
confirm_target_panel = czy_to_kopalnia
compute_target_signature = oblicz_podpis_kopalni
execute_action_sequence = obsluz_sekwencje_guzikow
perform_exploration_step = wykonaj_ruch_eksploracyjny
activate_target_window = aktywuj_i_wysun_gre
read_target_value = rozpoznaj_wartosc_kopalni
release_pressed_inputs = zwolnij_aktywnie_nacisniete_klawisze
