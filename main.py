import customtkinter as ctk
import threading
import time
import pyautogui
import random
import json
import os
from datetime import datetime
from pynput import keyboard
import sys
import ctypes
import platform


def log(category, message):
    print(f"[{category}] {message}")


try:
    if platform.system() == "Windows":
        # Dla nowszych systemów Windows (8.1 / 10 / 11)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        # Alternatywa dla starszych systemów Windows (7 / 8)
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

FOLDER_APPDATA = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DesktopAutomationDemo")

if not os.path.exists(FOLDER_APPDATA):
    os.makedirs(FOLDER_APPDATA)

# Pliki zapisu stanów użytkownika muszą pozostać v stałym folderze roboczym (lokalnie obok exe)
CONFIG_FILE = os.path.join(FOLDER_APPDATA, "configuration.json")
HISTORY_FILE = os.path.join(FOLDER_APPDATA, "historia.json")


# --- FUNKCJA ZASOBU PYINSTALLER ---
def pobierz_sciezke_zasobu(sciezka_wzgledna):
    """ Zwraca absolutną ścieżkę do pliku, uwzględniając folder tymczasowy PyInstallera """
    try:
        baza_sciezki = sys._MEIPASS
    except AttributeError:
        baza_sciezki = os.path.abspath(".")
    return os.path.join(baza_sciezki, sciezka_wzgledna)


def inicjalizuj_pliki_startowe():
    """
    Inicjalizuje pliki w folderze AppData.
    🔒 Zabezpieczenie: Historia tworzy się jako całkowicie czysta i pusta struktura [],
    a konfiguracja zawiera Twoje domyślne, nienaruszone parametry startowe.
    """

    domyslna_konfiguracja = {
        "ludzkie_przerwy": True,
        "ruch_myszka": False,
        "predkosc_myszki": 0.08,
        "czulosc_opencv": 0.55,
        "antyafk_szansa": 0.05,
        "max_krokow_poziom": 4,
        "max_pasow_w_gore": 8,
        "czas_ruchu_strzalek": 0.45,
        "czas_powrotu_dol": 2.5
    }

    # 1. Obsługa pliku konfiguracji
    if not os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(domyslna_konfiguracja, f, indent=4, ensure_ascii=False)
            log("SYSTEM", "Created default configuration")
        except Exception as e:
            log("ERROR", f"Could not create configuration: {e}")

    # 2. 🔒 Obsługa pliku historii (Lista [] gwarantuje poprawne działanie historii JSON)
    if not os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump([], f)
            log("SYSTEM", "Created session history")
        except Exception as e:
            log("ERROR", f"Could not create session history: {e}")

# Uruchamiamy automatyczne generowanie czystego środowiska przed odczytem konfiguracji
inicjalizuj_pliki_startowe()

# Dynamicznie ładujemy plik translacji i silnika z zasobów spakowanych v EXE
sys.path.append(pobierz_sciezke_zasobu("."))
import silnik as automation_runtime
from tlumaczenia import TRANSLACJE  # 🌐 IMPORT TRANSLACJI Z OSOBNEGO PLIKU

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

WERSJA_APLIKACJI = "1.2"
APP_STATUS = "status_demo_ready"


def ustaw_appuser_model_id():
    try:
        myappid = f"mojafirma.desktopautomationdemo.version.{WERSJA_APLIKACJI}"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception:
        pass


ustaw_appuser_model_id()


class AutomationApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        # --- ŁADOWANIE IKONY OKNA I TASKBARA ---
        try:
            def pobierz_ikone_z_zasobow(nazwa_pliku):
                kandydaci = []
                if hasattr(sys, "_MEIPASS"):
                    kandydaci.append(os.path.join(sys._MEIPASS, nazwa_pliku))
                kandydaci.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), nazwa_pliku))
                kandydaci.append(os.path.abspath(nazwa_pliku))

                for sciezka in kandydaci:
                    if os.path.exists(sciezka):
                        return sciezka
                return None

            sciezka_do_ico = pobierz_ikone_z_zasobow("ikona.ico")
            if sciezka_do_ico:
                try:
                    self.iconbitmap(sciezka_do_ico)
                except Exception as e:
                    log("WARNING", f"Could not set window icon: {e}")

                try:
                    from PIL import Image, ImageTk
                    ikona_pil = Image.open(sciezka_do_ico)
                    self._ikona_okna = ImageTk.PhotoImage(ikona_pil)
                    self.iconphoto(True, self._ikona_okna)
                except Exception as e:
                    log("WARNING", f"Could not set taskbar icon: {e}")
            else:
                log("WARNING", "Application icon not found")
        except Exception as e:
            log("WARNING", f"Could not load application icon: {e}")

        # --- KONFIGURACJA OKNA ---
        self.title(f"Desktop Automation Demo v{WERSJA_APLIKACJI}")
        self.geometry("450x450")
        self.resizable(False, False)

        self.protocol("WM_DELETE_WINDOW", self.bezpieczne_zamkniecie_okna)

        self.stop_event = threading.Event()
        automation_runtime.GLOBAL_STOP_EVENT = self.stop_event
        self.worker_thread = None
        self.lock_przelaczania = threading.Lock()

        # Stany modułu
        self.jezyk = "pl"  # Domyślny język startowy
        self.ostatnie_klikniecie_f10 = 0
        self.w_trakcie_zmiany_trybu = False
        self.zamykanie_modulu_w_toku = False

        self.czarna_lista_celow = {}
        self.cele_wyslane_ttl = {}
        self.aktywny_tryb = None
        self.okno_informacji = None
        self._okno_informacji_img = None

        # ✨ STANY STATUSÓW (Zarządzanie kluczami tekstowymi)
        self.aktualny_klucz_statusu = APP_STATUS

        # Zmienne statystyk bieżącej sesji
        self.czas_startu = 0
        self.laczny_czas_pracy_sekundy = 0
        self.ilosc_klejnotow = 0
        self.formatowany_czas = "00:00:00"

        # Wczytanie konfiguracji JSON
        self.config = self.wczytaj_konfiguracje()

        # --- PASEK NAWIGACJI (GÓRA) ---
        self.ramka_nawigacji = ctk.CTkFrame(self, height=40, fg_color="transparent")
        self.ramka_nawigacji.pack(fill="x", padx=10, pady=5)

        self.btn_widok_kopalnie = ctk.CTkButton(self.ramka_nawigacji, text="", width=110,
                                                command=lambda: self.pokaz_widok("kopalnie"))
        self.btn_widok_kopalnie.pack(side="left", padx=3)

        self.btn_widok_polowanie = ctk.CTkButton(self.ramka_nawigacji, text="", width=110,
                                                 command=lambda: self.pokaz_widok("polowanie"), fg_color="#2b2b2b")
        self.btn_widok_polowanie.pack(side="left", padx=3)

        # 🌐 PRZYCISK ZMIANY JĘZYKA W LOCIE
        self.btn_jezyk = ctk.CTkButton(self.ramka_nawigacji, text="🇵🇱 PL / 🇬🇧 EN", width=95,
                                       fg_color="#2b2b2b", hover_color="#3a3a3a", command=self.przelacz_jezyk)
        self.btn_jezyk.pack(side="right", padx=3)

        # --- KONTENERY NA WIDOKI (ZAKŁADKI) ---
        self.widok_kopalnie = ctk.CTkFrame(self, fg_color="transparent")
        self.widok_polowanie = ctk.CTkFrame(self, fg_color="transparent")
        self.ramka_ustawienia = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.ramka_statystyki = ctk.CTkFrame(self, fg_color="transparent")

        # Budowanie wnętrza widoków
        self.zbuduj_widok_kopalnie()
        self.zbuduj_widok_polowanie()
        self.zbuduj_menu_ustawien()
        self.zbuduj_menu_statystyk()

        # Odświeżenie napisów zgodnie dymisnym językiem
        self.odswiez_teksty_jezykowe()

        # Startujemy domyślnie na zakładce kopalni
        self.pokaz_widok("kopalnie")

        # --- START NASŁUCHIWACZA KLAWIATURY PYNPUT ---
        self.listener = keyboard.Listener(on_press=self.obsluz_skrot_pynput)
        self.listener.start()

    # --- MECHANIZM SYSTEMU JĘZYKÓW ---

    def przelacz_jezyk(self):
        self.jezyk = "en" if self.jezyk == "pl" else "pl"
        self.odswiez_teksty_jezykowe()

    def odswiez_teksty_jezykowe(self):
        txt = TRANSLACJE[self.jezyk]

        # Pasek górny
        self.btn_widok_kopalnie.configure(text=txt["kopalnie_tab"])
        self.btn_widok_polowanie.configure(text=txt["polowanie_tab"])

        # Widok Kopalnie
        self.label_tytul.configure(text=txt["tytul_kopalnie"])
        self.label_skroty.configure(text=txt["skroty_info"])
        if hasattr(self, "btn_informacje"):
            self.btn_informacje.configure(text=txt["btn_info"])

        if self.aktywny_tryb == "kopalnie":
            self.btn_kopalnie.configure(text=txt["stop_bot_k"])
        else:
            self.btn_kopalnie.configure(text=txt["start_bot_k"])

        # Widok Polowanie
        self.label_tytul_polowanie.configure(text=txt["tytul_polowanie"])
        self.btn_polowanie.configure(text=txt["btn_zablokowany"])
        self.napis_info_p.configure(text=txt["info_polowanie_blokada"])

        # Widok Ustawienia
        self.label_menu_ust.configure(text=txt["tytul_ustawienia"])
        self.switch_przerwy.configure(text=txt["switch_afk"])
        self.switch_ruch.configure(text=txt["switch_ruch_mysz"])
        self.label_suwak_mysz.configure(text=f"{txt['suwak_myszy']}: {self.config['predkosc_myszki']}s")
        self.label_suwak_cv.configure(text=f"{txt['suwak_cv']}: {self.config['czulosc_opencv']}")
        self.label_suwak_kroki.configure(text=f"{txt['suwak_krokow']}: {self.config['max_krokow_poziom']}")
        self.label_suwak_strzalki.configure(text=f"{txt['suwak_strzalki']}: {self.config['czas_ruchu_strzalek']}s")
        self.label_suwak_pasow.configure(text=f"{txt['suwak_pasow']}: {self.config['max_pasow_w_gore']}")
        self.label_suwak_dol.configure(text=f"{txt['suwak_dol']}: {self.config['czas_powrotu_dol']}s")
        self.btn_wroc.configure(text=txt["btn_wroc"])

        # Widok Statystyki
        self.label_menu_stat.configure(text=txt["tytul_staty"])
        self.label_sekcja_sesja.configure(text=txt["sekcja_sesja"])
        self.lbl_staty_czas.configure(text=f"{txt['czas_pracy']}: {self.formatowany_czas}")
        self.lbl_staty_klejnoty.configure(text=f"{txt['klejnoty']}: {self.ilosc_klejnotow} 💎")
        self.label_sekcja_hist.configure(text=txt["sekcja_historia"])
        self.btn_wroc_z_stat.configure(text=txt["btn_wroc_menu"])

        # 🌐 AKTUALIZACJA STATUSU NA PODSTAWIE KLUCZY LOGICZNYCH
        if self.aktualny_klucz_statusu == APP_STATUS:
            if self.aktywny_tryb == "kopalnie":
                self.label_status.configure(text=txt["status_pracuje_k"])
            elif self.aktywny_tryb == "polowanie":
                self.label_status.configure(text=txt["status_pracuje_p"])
            else:
                domyslny_status_publiczny = (
                    "Status: Wersja publiczna gotowa do uruchomienia."
                    if self.jezyk == "pl"
                    else "Status: Public build ready to run."
                )
                self.label_status.configure(text=txt.get(APP_STATUS, domyslny_status_publiczny))
        else:
            if self.aktualny_klucz_statusu in txt:
                self.label_status.configure(text=txt[self.aktualny_klucz_statusu])

    # --- MECHANIZM PRZEŁĄCZANIA KART/WIDOKÓW ---

    def pokaz_widok(self, nazwa_widoku):
        self.widok_kopalnie.pack_forget()
        self.widok_polowanie.pack_forget()
        self.ramka_ustawienia.pack_forget()
        self.ramka_statystyki.pack_forget()

        self.btn_widok_kopalnie.configure(fg_color="#2b2b2b")
        self.btn_widok_polowanie.configure(fg_color="#2b2b2b")

        if nazwa_widoku == "kopalnie":
            self.widok_kopalnie.pack(fill="both", expand=True, padx=10, pady=5)
            self.btn_widok_kopalnie.configure(fg_color="#1f538d")
        elif nazwa_widoku == "polowanie":
            self.widok_polowanie.pack(fill="both", expand=True, padx=10, pady=5)
            self.btn_widok_polowanie.configure(fg_color="#1f538d")

    def pokaz_ustawienia(self):
        self.widok_kopalnie.pack_forget()
        self.widok_polowanie.pack_forget()
        self.ramka_statystyki.pack_forget()
        self.ramka_ustawienia.pack(fill="both", expand=True, padx=10, pady=5)

    def pokaz_statystyki(self):
        self.widok_kopalnie.pack_forget()
        self.widok_polowanie.pack_forget()
        self.ramka_ustawienia.pack_forget()
        self.wczytaj_i_wyswietl_historie_json()
        self.ramka_statystyki.pack(fill="both", expand=True, padx=10, pady=5)

    def zamknij_okno_informacji(self):
        if self.okno_informacji and self.okno_informacji.winfo_exists():
            try:
                self.okno_informacji.destroy()
            except Exception:
                pass
        self.okno_informacji = None
        self._okno_informacji_img = None

    def _sciezka_informacyjnego_obrazka(self):
        kandydaci = [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "instruction_preview.png"),
            pobierz_sciezke_zasobu(os.path.join("assets", "instruction_preview.png")),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "instruction_preview.png"),
        ]
        for sciezka in kandydaci:
            if os.path.exists(sciezka):
                return sciezka
        return None

    def otworz_informacje(self):
        if self.okno_informacji and self.okno_informacji.winfo_exists():
            self.okno_informacji.lift()
            self.okno_informacji.focus_force()
            return

        okno = ctk.CTkToplevel(self)
        self.okno_informacji = okno
        okno.title("Instrukcja / Guide")
        okno.geometry("980x700")
        okno.resizable(False, False)
        okno.transient(self)
        okno.grab_set()
        okno.protocol("WM_DELETE_WINDOW", self.zamknij_okno_informacji)

        glowna = ctk.CTkFrame(okno, fg_color="transparent")
        glowna.pack(fill="both", expand=True, padx=18, pady=18)
        glowna.grid_columnconfigure(0, weight=3)
        glowna.grid_columnconfigure(1, weight=2)
        glowna.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            glowna,
            text="INSTRUKCJA URUCHOMIENIA APLIKACJI / HOW TO START THE APP",
            font=ctk.CTkFont(size=20, weight="bold"),
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))

        ctk.CTkLabel(
            glowna,
            text="Wersja polska i angielska. Po prawej zostawione jest miejsce na Twoje zdjęcie przykładu.",
            text_color="gray",
            justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(34, 10))

        lewa = ctk.CTkFrame(glowna, fg_color="#12161d", corner_radius=14)
        lewa.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        lewa.grid_columnconfigure(0, weight=1)

        prawa = ctk.CTkFrame(glowna, fg_color="#12161d", corner_radius=14)
        prawa.grid(row=1, column=1, sticky="nsew")
        prawa.grid_columnconfigure(0, weight=1)

        sekcja_pl = ctk.CTkFrame(lewa, fg_color="#161b22", corner_radius=12)
        sekcja_pl.pack(fill="x", padx=14, pady=(14, 10))
        ctk.CTkLabel(sekcja_pl, text="POLSKI", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=14, pady=(12, 6))
        ctk.CTkLabel(
            sekcja_pl,
            text=(
                "1. Otwórz główny widok aplikacji.\n"
                "2. W ustawieniach wybierz sposób sterowania: myszką albo klawiaturą.\n"
                "3. Ustaw rozdzielczość okna docelowego na 1920x1080.\n"
                "4. Ustaw skalę ekranu systemu na 100%.\n"
                "5. Ustaw widok roboczy dokładnie jak na przykładzie.\n"
                "6. Okno docelowe musi być aktywne jako główne okno.\n"
                "7. Podczas pracy automatyzacji nie ruszaj myszką."
            ),
            justify="left",
            anchor="w",
            wraplength=430,
        ).pack(fill="x", padx=14, pady=(0, 14))

        sekcja_en = ctk.CTkFrame(lewa, fg_color="#161b22", corner_radius=12)
        sekcja_en.pack(fill="x", padx=14, pady=(0, 14))
        ctk.CTkLabel(sekcja_en, text="ENGLISH", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=14, pady=(12, 6))
        ctk.CTkLabel(
            sekcja_en,
            text=(
                "1. Open the main application view.\n"
                "2. In settings choose the control mode: mouse or keyboard.\n"
                "3. Set the target window resolution to 1920x1080.\n"
                "4. Set the Windows display scale to 100%.\n"
                "5. Align the working view exactly like the example.\n"
                "6. The target window must be the active main window.\n"
                "7. Do not move the mouse while the automation is running."
            ),
            justify="left",
            anchor="w",
            wraplength=430,
        ).pack(fill="x", padx=14, pady=(0, 14))

        obraz_frame = ctk.CTkFrame(prawa, fg_color="#161b22", corner_radius=12)
        obraz_frame.pack(fill="both", expand=True, padx=14, pady=(14, 10))
        ctk.CTkLabel(
            obraz_frame,
            text="TU WSTAW ZDJĘCIE PRZYKŁADU / PLACE YOUR EXAMPLE IMAGE HERE",
            font=ctk.CTkFont(size=14, weight="bold"),
            justify="center",
            wraplength=340,
        ).pack(padx=16, pady=(16, 10))

        sciezka_zdjecia = self._sciezka_informacyjnego_obrazka()
        if sciezka_zdjecia:
            try:
                from PIL import Image
                obraz = Image.open(sciezka_zdjecia)
                self._okno_informacji_img = ctk.CTkImage(light_image=obraz, dark_image=obraz, size=(360, 420))
                ctk.CTkLabel(obraz_frame, text="", image=self._okno_informacji_img).pack(padx=12, pady=8)
            except Exception as e:
                ctk.CTkLabel(
                    obraz_frame,
                    text=f"Nie udało się wczytać obrazu:\n{e}",
                    justify="center",
                    text_color="orange",
                    wraplength=320,
                ).pack(padx=16, pady=20)
        else:
            ctk.CTkLabel(
                obraz_frame,
                text="Brak pliku obrazu.\nWgraj go dokładnie pod ścieżkę poniżej.",
                justify="center",
                text_color="orange",
                wraplength=320,
            ).pack(padx=16, pady=20)

        ctk.CTkLabel(
            prawa,
            text=(
                "Dokładna ścieżka pliku:\n"
                "assets/przyklad.png"
            ),
            text_color="gray",
            justify="left",
            anchor="w",
            wraplength=340,
        ).pack(fill="x", padx=16, pady=(0, 8))

        ctk.CTkLabel(
            prawa,
            text="Zapisz plik jako PNG. Po podmianie obrazka przebuduj bota, żeby trafił do EXE.",
            text_color="gray",
            justify="left",
            anchor="w",
            wraplength=340,
        ).pack(fill="x", padx=16, pady=(0, 14))

    def _sciezka_informacyjnego_obrazka(self):
        kandydaci = [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "przyklad.png"),
            pobierz_sciezke_zasobu(os.path.join("assets", "przyklad.png")),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "przyklad.png"),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "instruction_preview.png"),
            pobierz_sciezke_zasobu(os.path.join("assets", "instruction_preview.png")),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "instruction_preview.png"),
        ]
        for sciezka in kandydaci:
            if os.path.exists(sciezka):
                return sciezka
        return None

    def otworz_informacje(self):
        if self.okno_informacji and self.okno_informacji.winfo_exists():
            self.okno_informacji.lift()
            self.okno_informacji.focus_force()
            return

        okno = ctk.CTkToplevel(self)
        self.okno_informacji = okno
        okno.title("Instrukcja / Guide")
        okno.geometry("1320x820")
        okno.resizable(False, False)
        okno.configure(fg_color="#070b10")
        okno.transient(self)
        okno.grab_set()
        okno.protocol("WM_DELETE_WINDOW", self.zamknij_okno_informacji)

        shell = ctk.CTkFrame(
            okno,
            fg_color="#0c1118",
            corner_radius=18,
            border_width=1,
            border_color="#1f2a36",
        )
        shell.pack(fill="both", expand=True, padx=18, pady=18)
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(
            shell,
            fg_color="#101823",
            corner_radius=16,
            border_width=1,
            border_color="#243244",
        )
        header.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 12))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header,
            text="INSTRUKCJA STARTU / START GUIDE",
            font=ctk.CTkFont(size=24, weight="bold"),
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(14, 2))
        ctk.CTkLabel(
            header,
            text="Dwujęzyczna karta uruchomienia, ustawień i poprawnego ustawienia kamery.",
            text_color="#9fb2c7",
            justify="left",
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 14))

        badges = ctk.CTkFrame(header, fg_color="transparent")
        badges.grid(row=0, column=1, rowspan=2, sticky="e", padx=18, pady=14)
        for napis, kolor in [("PL / EN", "#1f538d"), ("1920x1080", "#2a6f3e"), ("100%", "#7a4b19")]:
            ctk.CTkLabel(
                badges,
                text=napis,
                fg_color=kolor,
                text_color="white",
                corner_radius=999,
                padx=12,
                pady=5,
                font=ctk.CTkFont(size=12, weight="bold"),
            ).pack(side="left", padx=(0, 8))

        content = ctk.CTkFrame(shell, fg_color="transparent")
        content.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 16))
        content.grid_columnconfigure(0, weight=4)
        content.grid_columnconfigure(1, weight=3)
        content.grid_rowconfigure(0, weight=1)

        left = ctk.CTkScrollableFrame(
            content,
            fg_color="#0f151d",
            corner_radius=16,
            border_width=1,
            border_color="#233142",
        )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        left.grid_columnconfigure(0, weight=1)

        right = ctk.CTkFrame(
            content,
            fg_color="#0f151d",
            corner_radius=16,
            border_width=1,
            border_color="#233142",
        )
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        def _karta_instrukcji(rodzic, tytul, etykieta, punkty, akcent):
            karta = ctk.CTkScrollableFrame(
                rodzic,
                fg_color="#141b24",
                corner_radius=14,
                border_width=1,
                border_color="#273445",
                orientation="horizontal",
                width=720,
                height=260,
            )
            karta.pack(fill="x", padx=16, pady=(16, 0))
            karta.grid_columnconfigure(0, weight=1)

            naglowek = ctk.CTkFrame(karta, fg_color="transparent")
            naglowek.pack(fill="x", padx=16, pady=(14, 10))
            ctk.CTkLabel(
                naglowek,
                text=tytul,
                font=ctk.CTkFont(size=17, weight="bold"),
                anchor="w",
            ).pack(side="left")
            ctk.CTkLabel(
                naglowek,
                text=etykieta,
                fg_color=akcent,
                text_color="white",
                corner_radius=999,
                padx=10,
                pady=4,
                font=ctk.CTkFont(size=11, weight="bold"),
            ).pack(side="right")

            for numer, punkt in enumerate(punkty, start=1):
                wiersz = ctk.CTkFrame(karta, fg_color="transparent")
                wiersz.pack(fill="x", padx=16, pady=(0, 8))
                ctk.CTkLabel(
                    wiersz,
                    text=f"{numer}.",
                    width=28,
                    anchor="w",
                    text_color="#7ab8ff",
                    font=ctk.CTkFont(size=13, weight="bold"),
                ).pack(side="left", anchor="n")
                ctk.CTkLabel(
                    wiersz,
                    text=punkt,
                    justify="left",
                    anchor="w",
                    wraplength=660,
                    font=ctk.CTkFont(size=12),
                ).pack(side="left", fill="x", expand=True)

            return karta

        _karta_instrukcji(
            left,
            "POLSKI",
            "SZYBKI START",
            [
                "Otwórz główny widok i uruchom moduł z menu głównego.",
                "W ustawieniach wybierz tryb sterowania: myszka albo klawiatura.",
                "Ustaw rozdzielczość okna docelowego na 1920x1080.",
                "Ustaw skalę ekranu Windows na 100%.",
                "Ustaw widok roboczy dokładnie tak, jak pokazuje przykład po prawej.",
                "Okno docelowe musi być aktywne jako główne okno i aktualne urządzenie wejścia.",
                "Podczas pracy automatyzacji nie ruszaj myszką ani klawiaturą.",
            ],
            "#1f538d",
        )

        _karta_instrukcji(
            left,
            "ENGLISH",
            "QUICK START",
            [
                "Open the main view and start the module from the main menu.",
                "In settings choose the control mode: mouse or keyboard.",
                "Set the target window resolution to 1920x1080.",
                "Set the Windows display scale to 100%.",
                "Align the working view exactly like the example shown on the right.",
                "The target window must be active and keep the current input focus.",
                "Do not move the mouse or keyboard while the automation is running.",
            ],
            "#265c37",
        )

        ctk.CTkLabel(
            right,
            text="PRZYKŁAD USTAWIENIA KAMERY / CAMERA SETUP EXAMPLE",
            font=ctk.CTkFont(size=15, weight="bold"),
            justify="center",
        ).grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 10))

        image_box = ctk.CTkFrame(
            right,
            fg_color="#0b1017",
            corner_radius=14,
            border_width=1,
            border_color="#324357",
        )
        image_box.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 10))
        image_box.grid_columnconfigure(0, weight=1)
        image_box.grid_rowconfigure(1, weight=1)

        sciezka_zdjecia = self._sciezka_informacyjnego_obrazka()
        if sciezka_zdjecia:
            try:
                from PIL import Image, ImageOps

                obraz = Image.open(sciezka_zdjecia).convert("RGBA")
                obraz = ImageOps.contain(obraz, (520, 580))
                self._okno_informacji_img = ctk.CTkImage(
                    light_image=obraz,
                    dark_image=obraz,
                    size=obraz.size,
                )
                ctk.CTkLabel(
                    image_box,
                    text="",
                    image=self._okno_informacji_img,
                ).grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 14))
            except Exception as e:
                ctk.CTkLabel(
                    image_box,
                    text=f"Nie udało się wczytać obrazu:\n{e}",
                    justify="center",
                    text_color="#ffb56b",
                    wraplength=360,
                ).grid(row=1, column=0, sticky="nsew", padx=18, pady=24)
        else:
            ctk.CTkLabel(
                image_box,
                text="Brak pliku obrazu.\nWgraj go dokładnie pod wskazaną ścieżkę.",
                justify="center",
                text_color="#ffb56b",
                wraplength=360,
            ).grid(row=1, column=0, sticky="nsew", padx=18, pady=24)

    # --- BUDOWANIE WNĘTRZA WIDOKÓW (UI) ---

    def zbuduj_widok_kopalnie(self):
        self.ramka_ikon_menu = ctk.CTkFrame(self.widok_kopalnie, fg_color="transparent")
        self.ramka_ikon_menu.place(x=395, y=5)  # Stabilne zakotwiczenie całej paczki przycisków

        # 2. Przycisk Ustawień (⚙️) umieszczamy wewnątrz nowej ramki
        self.btn_informacje = ctk.CTkButton(self.ramka_ikon_menu, text="i", width=35, height=35,
                                            fg_color="transparent", text_color="#7ab8ff",
                                            hover_color="#2b2b2b", font=ctk.CTkFont(size=18, weight="bold"),
                                            command=self.otworz_informacje)
        self.btn_informacje.pack(side="top", pady=(0, 8))

        # 2. Przycisk Ustawień (⚙️) umieszczamy wewnątrz nowej ramki
        self.btn_ustawienia = ctk.CTkButton(self.ramka_ikon_menu, text="⚙️", width=35, height=35,
                                            fg_color="transparent", text_color="gray",
                                            hover_color="#2b2b2b", font=ctk.CTkFont(size=18),
                                            command=self.pokaz_ustawienia)
        # pady=(0, 8) daje idealne 8 pikseli czystego odstępu pod przyciskiem
        self.btn_ustawienia.pack(side="top", pady=(0, 8))

        # 3. Przycisk Statystyk (📊) umieszczamy dokładnie pod nim
        self.btn_statystyki = ctk.CTkButton(self.ramka_ikon_menu, text="📊", width=35, height=35,
                                            fg_color="transparent", text_color="gray",
                                            hover_color="#2b2b2b", font=ctk.CTkFont(size=18),
                                            command=self.pokaz_statystyki)
        self.btn_statystyki.pack(side="top")

        self.label_tytul = ctk.CTkLabel(self.widok_kopalnie, text="", font=ctk.CTkFont(size=18, weight="bold"))
        self.label_tytul.pack(padx=20, pady=15)

        self.linia = ctk.CTkLabel(self.widok_kopalnie, text="--------------------------------------------------",
                                  text_color="gray")
        self.linia.pack(padx=20, pady=2)

        self.label_skroty = ctk.CTkLabel(self.widok_kopalnie, text="", text_color="gray", font=ctk.CTkFont(size=11))
        self.label_skroty.pack(padx=20, pady=0)

        self.btn_kopalnie = ctk.CTkButton(
            self.widok_kopalnie,
            text="",
            state="normal",
            fg_color="#1f538d",
            command=lambda: self.przelacz_modul("kopalnie")
        )
        self.btn_kopalnie.pack(pady=10)

        self.label_status = ctk.CTkLabel(self.widok_kopalnie, text="", text_color="orange")
        self.label_status.pack(padx=20, pady=5)

    def zbuduj_widok_polowanie(self):
        self.label_tytul_polowanie = ctk.CTkLabel(self.widok_polowanie, text="",
                                                  font=ctk.CTkFont(size=17, weight="bold"))
        self.label_tytul_polowanie.pack(padx=20, pady=20)

        self.btn_polowanie = ctk.CTkButton(
            self.widok_polowanie,
            text="🔒 Zablokowane",
            state="disabled",
            fg_color="#3a3a3a",
            text_color="gray",
            height=40,
            command=lambda: self.przelacz_modul("polowanie")
        )
        self.btn_polowanie.pack(pady=15)

        self.napis_info_p = ctk.CTkLabel(
            self.widok_polowanie,
            text="",
            text_color="#ffb703",
            font=ctk.CTkFont(size=13, weight="bold")
        )
        self.napis_info_p.pack(pady=15)

    def zbuduj_menu_ustawien(self):
        self.label_menu_ust = ctk.CTkLabel(self.ramka_ustawienia, text="", font=ctk.CTkFont(size=16, weight="bold"))
        self.label_menu_ust.pack(pady=15)

        self.switch_przerwy = ctk.CTkSwitch(self.ramka_ustawienia, text="",
                                            command=self.aktualizuj_konfiguracje_w_locie)
        self.switch_przerwy.pack(anchor="w", padx=40, pady=10)
        if self.config["ludzkie_przerwy"]: self.switch_przerwy.select()

        self.switch_ruch = ctk.CTkSwitch(self.ramka_ustawienia, text="",
                                         command=self.aktualizuj_konfiguracje_w_locie)
        self.switch_ruch.pack(anchor="w", padx=40, pady=10)
        if self.config["ruch_myszka"]:
            self.switch_ruch.select()

        self.label_suwak_mysz = ctk.CTkLabel(self.ramka_ustawienia, text="")
        self.label_suwak_mysz.pack(anchor="w", padx=40, pady=2)
        self.slider_mysz = ctk.CTkSlider(self.ramka_ustawienia, from_=0.0, to=0.5, number_of_steps=10,
                                         command=lambda v: self.aktualizuj_konfiguracje_w_locie())
        self.slider_mysz.set(self.config["predkosc_myszki"])
        self.slider_mysz.pack(fill="x", padx=40, pady=2)

        self.label_suwak_cv = ctk.CTkLabel(self.ramka_ustawienia, text="")
        self.label_suwak_cv.pack(anchor="w", padx=40, pady=5)
        self.slider_cv = ctk.CTkSlider(self.ramka_ustawienia, from_=0.40, to=0.85, number_of_steps=9,
                                       command=lambda v: self.aktualizuj_konfiguracje_w_locie())
        self.slider_cv.set(self.config["czulosc_opencv"])
        self.slider_cv.pack(fill="x", padx=40, pady=2)

        self.label_suwak_kroki = ctk.CTkLabel(self.ramka_ustawienia, text="")
        self.label_suwak_kroki.pack(anchor="w", padx=40, pady=5)
        self.slider_kroki = ctk.CTkSlider(self.ramka_ustawienia, from_=2, to=15, number_of_steps=13,
                                          command=lambda v: self.aktualizuj_konfiguracje_w_locie())
        self.slider_kroki.set(self.config["max_krokow_poziom"])
        self.slider_kroki.pack(fill="x", padx=40, pady=2)

        self.label_suwak_strzalki = ctk.CTkLabel(self.ramka_ustawienia, text="")
        self.label_suwak_strzalki.pack(anchor="w", padx=40, pady=5)
        self.slider_strzalki = ctk.CTkSlider(self.ramka_ustawienia, from_=0.20, to=2.00, number_of_steps=18,
                                             command=lambda v: self.aktualizuj_konfiguracje_w_locie())
        self.slider_strzalki.set(self.config["czas_ruchu_strzalek"])
        self.slider_strzalki.pack(fill="x", padx=40, pady=2)

        self.label_suwak_pasow = ctk.CTkLabel(self.ramka_ustawienia, text="")
        self.label_suwak_pasow.pack(anchor="w", padx=40, pady=5)
        self.slider_pasow = ctk.CTkSlider(self.ramka_ustawienia, from_=1, to=15, number_of_steps=14,
                                          command=lambda v: self.aktualizuj_konfiguracje_w_locie())
        self.slider_pasow.set(self.config["max_pasow_w_gore"])
        self.slider_pasow.pack(fill="x", padx=40, pady=2)

        self.label_suwak_dol = ctk.CTkLabel(self.ramka_ustawienia, text="")
        self.label_suwak_dol.pack(anchor="w", padx=40, pady=5)
        self.slider_dol = ctk.CTkSlider(self.ramka_ustawienia, from_=2.0, to=8.0, number_of_steps=12,
                                        command=lambda v: self.aktualizuj_konfiguracje_w_locie())
        self.slider_dol.set(self.config["czas_powrotu_dol"])
        self.slider_dol.pack(fill="x", padx=40, pady=2)

        self.btn_wroc = ctk.CTkButton(self.ramka_ustawienia, text="", command=lambda: self.pokaz_widok("kopalnie"),
                                      height=35)
        self.btn_wroc.pack(pady=20)

    def zbuduj_menu_statystyk(self):
        # 1. Nagłówek menu
        self.label_menu_stat = ctk.CTkLabel(self.ramka_statystyki, text="", font=ctk.CTkFont(size=16, weight="bold"))
        self.label_menu_stat.pack(pady=10)

        # 2. Ramka bieżącej sesji
        self.ramka_biezaca = ctk.CTkFrame(self.ramka_statystyki, fg_color="#1e1e1e", corner_radius=8)
        self.ramka_biezaca.pack(fill="x", padx=10, pady=5)

        self.label_sekcja_sesja = ctk.CTkLabel(self.ramka_biezaca, text="", font=ctk.CTkFont(size=11, weight="bold"),
                                               text_color="gray")
        self.label_sekcja_sesja.pack(pady=2)

        self.lbl_staty_czas = ctk.CTkLabel(self.ramka_biezaca, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_staty_czas.pack(pady=2)
        self.lbl_staty_klejnoty = ctk.CTkLabel(self.ramka_biezaca, text="", text_color="#00d2ff",
                                               font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_staty_klejnoty.pack(pady=2)

        # 3. Napis sekcji historii
        self.label_sekcja_hist = ctk.CTkLabel(self.ramka_statystyki, text="", font=ctk.CTkFont(size=12, weight="bold"))
        self.label_sekcja_hist.pack(pady=5)

        # 4. PRZYCISK POWROTU - pakujemy go na sam dół ZAMIAST na końcu kodu.
        # Dzięki temu rezerwuje sobie betonowe miejsce i nic go nie wypchnie.
        self.btn_wroc_z_stat = ctk.CTkButton(self.ramka_statystyki, text="",
                                             command=lambda: self.pokaz_widok("kopalnie"), height=35)
        self.btn_wroc_z_stat.pack(side="bottom", pady=15)

        # 5. KONTENER HISTORII (KLUCZOWA ZMIANA)
        # Usunąłem sztywne height=160. Dodałem fill="both" oraz expand=True.
        # Teraz lista zajmie DOKŁADNIE tyle miejsca, ile zostało wolnego w oknie 450x450.
        self.kontener_listy_historii = ctk.CTkScrollableFrame(
            self.ramka_statystyki,
            fg_color="#1a1a1a",
            corner_radius=5
        )
        self.kontener_listy_historii.pack(fill="both", expand=True, padx=10, pady=5)

    def wczytaj_i_wyswietl_historie_json(self):
        for widget in self.kontener_listy_historii.winfo_children():
            widget.destroy()

        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    wpisy = json.load(f)

                    # Zabezpieczenie: jeśli wczytane dane nie są listą, przerywamy wyświetlanie
                    if not isinstance(wpisy, list):
                        return

                    for wpis in reversed(wpisy):
                        ramka_wpisu = ctk.CTkFrame(self.kontener_listy_historii, fg_color="#2b2b2b", corner_radius=5)
                        ramka_wpisu.pack(fill="x", pady=4)

                        txt = f"📅 {wpis['data']} | ⏳ {wpis['czas']} | 💎 +{wpis['klejnoty']}"
                        ctk.CTkLabel(ramka_wpisu, text=txt, font=ctk.CTkFont(size=12)).pack(padx=10, pady=5)
            except Exception as e:
                log("ERROR", f"Could not read session history: {e}")

    def zapisz_sesje_do_historii(self, czas_str, klejnoty_int):
        nowy_wpis = {
            "data": datetime.now().strftime("%d.%m.%Y %H:%M"),
            "czas": czas_str,
            "klejnoty": klejnoty_int
        }

        wpisy = []
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    wczytane = json.load(f)
                    if isinstance(wczytane, list):
                        wpisy = wczytane
            except Exception:
                # W razie uszkodzonego JSON-a, zaczynamy od nowej, czystej listy
                wpisy = []

        wpisy.append(nowy_wpis)
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(wpisy, f, indent=4, ensure_ascii=False)

            # Opcjonalnie: od razu odświeżamy widok w GUI po zapisie
            self.wczytaj_i_wyswietl_historie_json()
        except Exception as e:
            log("ERROR", f"Could not save session history: {e}")

    # --- STOPER I PODBIJANIE DANYCH ---
    def odswiez_stoper(self):
        if self.aktywny_tryb is not None:
            aktualny_bieg = int(time.time() - self.czas_startu)
            pelny_czas = self.laczny_czas_pracy_sekundy + aktualny_bieg

            h = pelny_czas // 3600
            m = (pelny_czas % 3600) // 60
            s = pelny_czas % 60

            self.formatowany_czas = f"{h:02d}:{m:02d}:{s:02d}"
            self.odswiez_teksty_jezykowe()
            self.after(1000, self.odswiez_stoper)

    def dodaj_klejnoty_do_licznika(self, ilosc):
        self.ilosc_klejnotow += ilosc
        txt = TRANSLACJE[self.jezyk]
        self.lbl_staty_klejnoty.configure(text=f"{txt['klejnoty']}: {self.ilosc_klejnotow} 💎")

    # --- KONFIGURACJA ---
    def czysc_wyslane_kopalnie(self):
        teraz = time.monotonic()
        for podpis, wygasa in list(self.cele_wyslane_ttl.items()):
            if wygasa <= teraz:
                del self.cele_wyslane_ttl[podpis]

    def czy_kopalnia_wyslana_niedawno(self, podpis):
        if not podpis:
            return False

        self.czysc_wyslane_kopalnie()
        wygasa = self.cele_wyslane_ttl.get(podpis)
        return bool(wygasa and wygasa > time.monotonic())

    def zapamietaj_wyslana_kopalnie(self, podpis, ttl_sekund=300):
        if podpis:
            self.cele_wyslane_ttl[podpis] = time.monotonic() + ttl_sekund

    def wczytaj_konfiguracje(self):
        domyslne = {
            "ludzkie_przerwy": True,
            "ruch_myszka": False,
            "predkosc_myszki": 0.08,
            "czulosc_opencv": 0.65,
            "antyafk_szansa": 0.05,
            "max_krokow_poziom": 5,
            "max_pasow_w_gore": 8,
            "czas_ruchu_strzalek": 0.45,
            "czas_powrotu_dol": 4.5,
        }

        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f:
                    wczytane = json.load(f)
                    if isinstance(wczytane, dict):
                        domyslne.update(wczytane)
            except:
                pass
        return domyslne

    def aktualizuj_konfiguracje_w_locie(self):
        self.config["ludzkie_przerwy"] = bool(self.switch_przerwy.get())
        self.config["ruch_myszka"] = bool(self.switch_ruch.get())
        self.config["predkosc_myszki"] = round(self.slider_mysz.get(), 2)
        self.config["czulosc_opencv"] = round(self.slider_cv.get(), 2)
        self.config["antyafk_szansa"] = 0.05 if self.config["ludzkie_przerwy"] else 0.0

        self.config["max_krokow_poziom"] = int(self.slider_kroki.get())
        self.config["czas_ruchu_strzalek"] = round(self.slider_strzalki.get(), 2)
        self.config["max_pasow_w_gore"] = int(self.slider_pasow.get())
        self.config["czas_powrotu_dol"] = round(self.slider_dol.get(), 1)

        self.odswiez_teksty_jezykowe()

        try:
            with open(CONFIG_FILE, "w") as f:
                json.dump(self.config, f, indent=4)
        except:
            pass

    def obsluz_skrot_pynput(self, key):
        if key == keyboard.Key.f10:
            teraz = time.monotonic()
            if teraz - self.ostatnie_klikniecie_f10 < 0.25:
                return

            self.ostatnie_klikniecie_f10 = teraz
            log("SYSTEM", "F10 hotkey received")
            self.after(0, self.obsluz_f10)

    def obsluz_f10(self):
        if self.zamykanie_modulu_w_toku:
            log("SYSTEM", "Stop already in progress")
            return

        if self.aktywny_tryb is not None or (self.worker_thread and self.worker_thread.is_alive()):
            self.zatrzymaj_modul_natychmiastowo("F10")
        else:
            self.przelacz_modul("kopalnie")

    def zatrzymaj_modul_natychmiastowo(self, powod="F10"):
        if self.zamykanie_modulu_w_toku:
            return

        log("SYSTEM", "Stop signal received")
        self.zamykanie_modulu_w_toku = True
        self.stop_event.set()

        try:
            automation_runtime.release_pressed_inputs()
        except Exception:
            pass

        self.btn_kopalnie.configure(state="disabled")
        self.btn_polowanie.configure(state="disabled")

        def monitoruj_zatrzymanie():
            try:
                while self.worker_thread and self.worker_thread.is_alive():
                    self.worker_thread.join(timeout=0.1)
                    time.sleep(0.05)
            except Exception:
                pass

            self.after(0, self._finalizuj_zatrzymanie_modulu)

        threading.Thread(target=monitoruj_zatrzymanie, daemon=True).start()

    def _finalizuj_zatrzymanie_modulu(self):
        self.worker_thread = None
        self.aktywny_tryb = None
        self.zamykanie_modulu_w_toku = False
        self.stop_event.clear()
        self.odswiez_teksty_jezykowe()

        self.btn_kopalnie.configure(state="normal", fg_color="#1f538d")
        self.btn_polowanie.configure(state="disabled", fg_color="#3a3a3a", text_color="gray")

    # --- STEROWANIE PRACĄ BOTA ---

    def przelacz_modul(self, wybrany_tryb):
        if self.w_trakcie_zmiany_trybu:
            return

        if self.zamykanie_modulu_w_toku:
            log("SYSTEM", "Stop already in progress")
            return

        txt = TRANSLACJE[self.jezyk]

        self.w_trakcie_zmiany_trybu = True
        try:
            # --- ZATRZYMYWANIE ---
            if self.aktywny_tryb == wybrany_tryb:
                log("SYSTEM", "Stop requested")
                self.zatrzymaj_modul_natychmiastowo(f"tryb {wybrany_tryb}")
                return

            # --- STARTOWANIE ---
            if self.aktywny_tryb is not None or (self.worker_thread and self.worker_thread.is_alive()):
                log("WARNING", "Another worker is already running")
                return

            self.aktywny_tryb = wybrany_tryb
            self.czas_startu = time.time()
            self.odswiez_stoper()

            if wybrany_tryb == "kopalnie":
                self.btn_kopalnie.configure(text=txt["stop_bot_k"], fg_color="red")
                self.btn_polowanie.configure(state="disabled")

                def odpal_kopalnie():
                    with self.lock_przelaczania:
                        if self.worker_thread and self.worker_thread.is_alive():
                            return

                        self.stop_event.clear()  # Clear TYLKO tutaj
                        self.worker_thread = threading.Thread(target=self.glowna_petla_skanowania, daemon=True)
                        self.worker_thread.start()

                odpal_kopalnie()

        finally:
            self.w_trakcie_zmiany_trybu = False

    def safe_format_session_time(self):
        if self.czas_startu > 0 and self.aktywny_tryb is not None:
            biezacy_czas = int(time.time() - self.czas_startu)
            razem = self.laczny_czas_pracy_sekundy + biezacy_czas
        else:
            razem = self.laczny_czas_pracy_sekundy

        h = razem // 3600
        m = (razem % 3600) // 60
        s = razem % 60
        return f"{h:02d}:{m:02d}:{s:02d}"

    def bezpieczne_zamkniecie_okna(self):
        log("SYSTEM", "Application shutdown requested")
        dokladny_koncowy_czas = self.safe_format_session_time()
        self.zapisz_sesje_do_historii(dokladny_koncowy_czas, self.ilosc_klejnotow)
        log("SYSTEM", "Application stopped")
        self.destroy()

    def przerwijalny_sleep(self, sekundy):
        end = time.time() + sekundy
        while time.time() < end:
            if self.stop_event.is_set():
                return False
            time.sleep(0.1)
        return True

    # --- PĘTLE LOGICZNE BOTA ---

    def glowna_petla_skanowania(self):
        log("SYSTEM", "Initializing target window")
        if not automation_runtime.activate_target_window():
            log("ERROR", "Target window initialization failed")
            return
        # Zmieniono sleep na przerwijalny
        if not self.przerwijalny_sleep(0.5): return

        while not self.stop_event.is_set():
            log("CV", "Scanning frame")

            if not automation_runtime.read_capacity_state():
                log("SYSTEM", "Capacity limit reached; retrying in 60 seconds")
                # Zamiast pętli for z sleep(1), używamy jednego przerwijalnego sleepa
                if not self.przerwijalny_sleep(60): break
                continue

            znaleziono_wolna = False
            try:
                cele = automation_runtime.find_targets()

                if len(cele) > 20:
                    log("WARNING", f"Detection limit exceeded: {len(cele)} objects")
                    automation_runtime.perform_exploration_step()
                    continue

                if cele:
                    for cel in cele:
                        if self.stop_event.is_set(): break

                        if not automation_runtime.read_capacity_state():
                            log("SYSTEM", "Capacity limit reached")
                            break

                        p = pyautogui.center(cel)
                        obecny_x = int(p.x)
                        obecny_y = int(p.y)

                        blisko_poprzedniej = any(
                            abs(obecny_x - stary_x) < 35 and abs(obecny_y - stary_y) < 35
                            for (stary_x, stary_y) in self.czarna_lista_celow.keys()
                        )

                        if blisko_poprzedniej:
                            continue

                        podpis_celu = automation_runtime.compute_target_signature(cel)
                        if self.czy_kopalnia_wyslana_niedawno(podpis_celu):
                            continue

                        if automation_runtime.is_target_available(cel):
                            log("CV", "Matching object accepted")

                            if not automation_runtime.ludzki_ruch_do(obecny_x, obecny_y):
                                break
                            # Zastąpiono sleep(random)
                            if not self.przerwijalny_sleep(random.uniform(0.2, 0.4)): break
                            if self.stop_event.is_set():
                                break
                            pyautogui.click(obecny_x, obecny_y)
                            if not self.przerwijalny_sleep(0.8): break

                            popup_potwierdzony = automation_runtime.confirm_target_panel()
                            wartosc_kopalni = 0
                            if popup_potwierdzony:
                                _, przesuniecie = automation_runtime.pobierz_czysty_ekran_gry()

                                wartosc_kopalni = automation_runtime.read_target_value(cel, przesuniecie)

                                if automation_runtime.execute_action_sequence(cel):
                                    self.czarna_lista_celow[(obecny_x, obecny_y)] = True
                                    self.zapamietaj_wyslana_kopalnie(podpis_celu)
                                    if wartosc_kopalni > 0:
                                        self.after(0, lambda w=wartosc_kopalni: self.dodaj_klejnoty_do_licznika(w))

                                    znaleziono_wolna = True
                                    if not self.przerwijalny_sleep(1.5): break
                                    continue
                                else:
                                    log("ERROR", "Sequence failed")
                            else:
                                log("WARNING", "Anchor point not confirmed")
                                if automation_runtime.execute_action_sequence(cel):
                                    self.czarna_lista_celow[(obecny_x, obecny_y)] = True
                                    self.zapamietaj_wyslana_kopalnie(podpis_celu)
                                    znaleziono_wolna = True
                                    if not self.przerwijalny_sleep(1.5): break
                                    continue

                                if self.stop_event.is_set():
                                    break
                                if not self.przerwijalny_sleep(random.uniform(0.2, 0.4)): break
                                if self.stop_event.is_set():
                                    break
                                pyautogui.click(obecny_x, obecny_y)
                                if not self.przerwijalny_sleep(0.8): break

                if not znaleziono_wolna and not self.stop_event.is_set():
                    log("CV", "No matching objects available")
                    self.czarna_lista_celow.clear()
                    automation_runtime.perform_exploration_step()

            except Exception as e:
                log("ERROR", f"Worker loop failed: {e!r}")
                if not self.stop_event.is_set():
                    self.przerwijalny_sleep(0.5)

            # Zastąpiono pętlę for 2x sleep(1) na jeden przerwijalny sleep
            if not self.przerwijalny_sleep(2): break

        log("SYSTEM", "Worker stopped")

    def glowna_petla_scenariuszy(self):
        automation_runtime.activate_target_window()
        time.sleep(0.5)

        while self.aktywny_tryb == "polowanie":
            log("ACTION", "Executing scenario step")


if __name__ == "__main__":
    app = AutomationApp()
    app.mainloop()
