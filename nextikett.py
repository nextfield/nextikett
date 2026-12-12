import ctypes
import json
import math
import os
import re
import socket
import sys
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any

APP_TITLE = "nextikett"
APP_VERSION = "v0.2.3"
APP_USER_MODEL_ID = "nextfield.nextikett.desktop.v023"
MAX_TEXT_LINES = 7

UMLAUT_MAP = str.maketrans({
    "ä": "ae",
    "ö": "oe",
    "ü": "ue",
    "ß": "ss",
    "Ä": "Ae",
    "Ö": "Oe",
    "Ü": "Ue",
})

ARROW_LABELS: dict[str, str] = {
    "UP": "HOCH",
    "DOWN": "UNTEN",
    "LEFT": "LINKS",
    "RIGHT": "RECHTS",
}

LABEL_TO_ARROW: dict[str, str] = {v: k for k, v in ARROW_LABELS.items()}

# Erkennt sowohl [PFEIL:HOCH:Mittel] als auch aeltere [PFEIL:HOCH] Tokens
TOKEN_SPLIT_RE = re.compile(
    r"(\[PFEIL:(?:HOCH|UNTEN|LINKS|RECHTS)(?::(?:Klein|Mittel|Gross|XL))?\])"
)
TOKEN_PARSE_RE = re.compile(
    r"^\[PFEIL:(HOCH|UNTEN|LINKS|RECHTS)(?::(Klein|Mittel|Gross|XL))?\]$"
)


def set_windows_app_id() -> None:
    """Registriert eine feste AppUserModelID, damit Windows 11 'An Taskleiste anheften' anbietet."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def resource_path(relative_path: str) -> str:
    """Ermittelt den Pfad zu Ressourcen (lokal und im PyInstaller-Bundle)."""
    base_path = str(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base_path, relative_path)


def config_path() -> str:
    """config.json liegt immer editierbar neben der .py bzw. .exe."""
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(os.path.abspath(sys.executable))
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, "config.json")


def normalize_text(text: str, replace_umlauts: bool = True) -> str:
    cleaned = text.replace('"', "'")
    if replace_umlauts:
        cleaned = cleaned.translate(UMLAUT_MAP)
    return cleaned


def mm_to_dots(mm: float, dpi: int) -> int:
    return round((mm / 25.4) * dpi)


def tokenize_line(line: str, fallback_size: str = "Mittel") -> list[tuple[str, str, str]]:
    """Zerlegt eine Zeile in ('TEXT', text, '') und ('ARROW', dir_code, size_key)."""
    parts = TOKEN_SPLIT_RE.split(line)
    tokens: list[tuple[str, str, str]] = []
    for part in parts:
        if not part:
            continue
        match = TOKEN_PARSE_RE.match(part)
        if match:
            dir_code = LABEL_TO_ARROW[match.group(1)]
            size_key = match.group(2) or fallback_size
            tokens.append(("ARROW", dir_code, size_key))
        else:
            tokens.append(("TEXT", part, ""))
    return tokens


class NextikettApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.config: dict[str, Any] = self.load_config()
        self._window_icon: tk.PhotoImage | None = None
        self._header_logo: tk.PhotoImage | None = None
        self._syncing_text = False

        app_cfg: dict[str, Any] = self.config.get("app", {})
        version = str(app_cfg.get("version", APP_VERSION))
        self.root.title(f"{app_cfg.get('name', APP_TITLE)} {version} – nextfield")

        self._load_logos(
            str(app_cfg.get("icon", "logo_n.png")),
            str(app_cfg.get("window_icon", "logo_n_nextfield_circle_256x256.ico")),
        )
        self._build_ui(version)
        self._apply_auto_wrap_and_feedback()
        self._fit_window()

    def _load_logos(self, icon_name: str, ico_name: str) -> None:
        ico_file = resource_path(ico_name)
        if os.path.isfile(ico_file):
            try:
                self.root.iconbitmap(ico_file)
            except tk.TclError:
                pass

        candidates = [
            resource_path(icon_name),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo_n.png"),
        ]
        icon_file = next((p for p in candidates if os.path.isfile(p)), None)
        if not icon_file:
            return

        try:
            raw_img = tk.PhotoImage(file=icon_file)
            self._window_icon = raw_img
            self.root.iconphoto(True, raw_img)

            height = int(raw_img.height())
            factor = max(1, round(height / 30))
            self._header_logo = raw_img.subsample(factor, factor) if factor > 1 else raw_img
        except tk.TclError:
            pass

    def _fit_window(self) -> None:
        self.root.update_idletasks()
        req_w = max(720, self.root.winfo_reqwidth() + 24)
        req_h = self.root.winfo_reqheight() + 20
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        final_w = min(req_w, int(screen_w * 0.92))
        final_h = min(req_h, int(screen_h * 0.92))
        self.root.geometry(f"{final_w}x{final_h}")
        self.root.minsize(680, min(req_h, int(screen_h * 0.85)))

    def load_config(self) -> dict[str, Any]:
        path = config_path()
        if not os.path.exists(path):
            messagebox.showerror(
                "Konfiguration fehlt",
                f"Die Datei config.json wurde nicht gefunden:\n{path}",
            )
            sys.exit(1)
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _build_ui(self, version: str) -> None:
        printer_cfg: dict[str, Any] = self.config["printer"]
        labels: list[str] = [str(k) for k in self.config["labels"].keys()]
        fonts: list[str] = [str(k) for k in self.config["fonts"].keys()]
        arrow_sizes: list[str] = [
            str(k) for k in self.config.get("arrow_sizes", {"Mittel": {}}).keys()
        ]

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

        main = ttk.Frame(self.root, padding=14)
        main.grid(row=0, column=0, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        # 0. Header mit logo_n.png
        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        header.columnconfigure(1, weight=1)

        if self._header_logo is not None:
            header_logo: tk.PhotoImage = self._header_logo
            ttk.Label(header, image=header_logo).grid(
                row=0, column=0, padx=(0, 8), sticky="w"
            )

        ttk.Label(
            header,
            text=f"nextikett {version}",
            font=("Segoe UI", 14, "bold"),
        ).grid(row=0, column=1, sticky="w")

        ttk.Label(
            header,
            text="nextfield | Intermec PM4i",
            foreground="#007A87",
        ).grid(row=0, column=2, sticky="e")

        # 1. Etikett, Zeilenabstand & Kopien
        opt_frame = ttk.LabelFrame(main, text="Etikett & Layout", padding=10)
        opt_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        opt_frame.columnconfigure(1, weight=1)

        ttk.Label(opt_frame, text="Etikettentyp:").grid(row=0, column=0, sticky="w")
        self.label_var = tk.StringVar(value=labels[0])
        label_box = ttk.Combobox(
            opt_frame,
            textvariable=self.label_var,
            values=tuple(labels),
            state="readonly",
        )
        label_box.grid(row=0, column=1, padx=(6, 14), sticky="ew")
        label_box.bind("<<ComboboxSelected>>", lambda _e: self._apply_auto_wrap_and_feedback())

        ttk.Label(opt_frame, text="Zeilenabstand (mm):").grid(row=0, column=2, sticky="w")
        init_spacing = float(printer_cfg.get("line_spacing_mm", 0.0))
        self.line_spacing_var = tk.StringVar(value=f"{init_spacing:.1f}")
        spacing_spin = ttk.Spinbox(
            opt_frame,
            from_=-2.0,
            to=8.0,
            increment=0.5,
            textvariable=self.line_spacing_var,
            width=5,
            command=self._refresh_layout_feedback,
        )
        spacing_spin.grid(row=0, column=3, padx=(6, 14), sticky="w")
        spacing_spin.bind("<KeyRelease>", lambda _e: self._refresh_layout_feedback())

        ttk.Label(opt_frame, text="Kopien:").grid(row=0, column=4, sticky="w")
        self.copies_var = tk.StringVar(value="1")
        copies_spin = ttk.Spinbox(
            opt_frame, from_=1.0, to=99.0, increment=1.0, textvariable=self.copies_var, width=5
        )
        copies_spin.grid(row=0, column=5, padx=(6, 0), sticky="w")

        # 2. Texteingabe + Zeilen-Schriftgrößen + skalierbare Vektor-Pfeile
        editor_frame = ttk.LabelFrame(
            main, text="Text & Schriftgroesse pro Zeile (max. 7 Zeilen, automatischer Umbruch)", padding=10
        )
        editor_frame.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
        editor_frame.columnconfigure(0, weight=1)
        editor_frame.rowconfigure(0, weight=1)

        self.text_input = tk.Text(
            editor_frame,
            height=MAX_TEXT_LINES,
            font=("Consolas", 11),
            wrap="none",
            padx=6,
            pady=4,
        )
        self.text_input.grid(row=0, column=0, sticky="nsew")
        self.text_input.insert("1.0", "AKTION\nMarkt Lichtenau\nNur solange Vorrat reicht")
        self.text_input.bind("<Return>", self._on_return_key)
        self.text_input.bind("<KP_Enter>", self._on_return_key)
        self.text_input.bind("<KeyRelease>", self._on_key_release)

        # Mitte: Pro Zeile ein Schriftgrößen-Dropdown
        size_col = ttk.Frame(editor_frame)
        size_col.grid(row=0, column=1, padx=(8, 8), sticky="ns")

        self.line_font_vars: list[tk.StringVar] = []
        self.line_font_boxes: list[ttk.Combobox] = []
        default_sizes = ["Gross", "Mittel", "Klein", "Klein", "Klein", "Klein", "Klein"]

        for idx in range(MAX_TEXT_LINES):
            row_f = ttk.Frame(size_col)
            row_f.grid(row=idx, column=0, pady=1, sticky="ew")
            ttk.Label(row_f, text=f"Z{idx + 1}:", width=3).pack(side="left")

            init_val = default_sizes[idx] if default_sizes[idx] in fonts else fonts[0]
            var = tk.StringVar(value=init_val)
            cb = ttk.Combobox(
                row_f,
                textvariable=var,
                values=tuple(fonts),
                width=7,
                state="readonly",
            )
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_auto_wrap_and_feedback())
            self.line_font_vars.append(var)
            self.line_font_boxes.append(cb)

        # Rechts: Skalierbare Vektor-Pfeile (Größenwahl + 4 Richtungsbuttons)
        arrow_col = ttk.LabelFrame(editor_frame, text="Vektor-Pfeile", padding=6)
        arrow_col.grid(row=0, column=2, sticky="ns")

        ttk.Label(arrow_col, text="Pfeilgroesse:").grid(row=0, column=0, sticky="w")
        default_arrow_size = "Mittel" if "Mittel" in arrow_sizes else arrow_sizes[0]
        self.arrow_size_var = tk.StringVar(value=default_arrow_size)
        arrow_size_box = ttk.Combobox(
            arrow_col,
            textvariable=self.arrow_size_var,
            values=tuple(arrow_sizes),
            width=8,
            state="readonly",
        )
        arrow_size_box.grid(row=1, column=0, pady=(2, 6), sticky="ew")

        ttk.Button(
            arrow_col, text="↑ Hoch", width=10, command=lambda: self._insert_arrow("UP")
        ).grid(row=2, column=0, pady=2)
        ttk.Button(
            arrow_col, text="↓ Unten", width=10, command=lambda: self._insert_arrow("DOWN")
        ).grid(row=3, column=0, pady=2)
        ttk.Button(
            arrow_col, text="← Links", width=10, command=lambda: self._insert_arrow("LEFT")
        ).grid(row=4, column=0, pady=2)
        ttk.Button(
            arrow_col, text="→ Rechts", width=10, command=lambda: self._insert_arrow("RIGHT")
        ).grid(row=5, column=0, pady=2)

        # Info-Zeile für Kapazität & Leeren-Button unter dem Textfeld
        helper_bar = ttk.Frame(editor_frame)
        helper_bar.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        helper_bar.columnconfigure(0, weight=1)

        self.capacity_var = tk.StringVar(value="")
        self.capacity_label = ttk.Label(
            helper_bar, textvariable=self.capacity_var, foreground="#007A87"
        )
        self.capacity_label.grid(row=0, column=0, sticky="w")

        ttk.Button(
            helper_bar,
            text="Leeren",
            command=self._clear_text,
        ).grid(row=0, column=1, sticky="e")

        # 3. Haupt-Druckbutton
        action_bar = ttk.Frame(main)
        action_bar.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        action_bar.columnconfigure(0, weight=1)

        ttk.Button(
            action_bar,
            text="Etikett drucken",
            command=self.print_label,
        ).grid(row=0, column=1, sticky="e")

        # 4. Dezente Verbindungszeile ganz unten (über der Statusleiste)
        conn_bar = ttk.Frame(main)
        conn_bar.grid(row=4, column=0, sticky="ew", pady=(0, 6))

        ttk.Label(conn_bar, text="Drucker IP:", foreground="#555555").pack(side="left")
        self.ip_var = tk.StringVar(value=str(printer_cfg.get("ip", "10.154.10.1")))
        ttk.Entry(conn_bar, textvariable=self.ip_var, width=15).pack(
            side="left", padx=(4, 10)
        )

        ttk.Label(conn_bar, text="Port:", foreground="#555555").pack(side="left")
        self.port_var = tk.StringVar(value=str(printer_cfg.get("port", 9100)))
        ttk.Entry(conn_bar, textvariable=self.port_var, width=6).pack(
            side="left", padx=(4, 10)
        )

        ttk.Button(
            conn_bar, text="Verbindung pruefen", command=self.test_connection
        ).pack(side="left")

        # 5. Statusleiste ganz unten
        self.status_var = tk.StringVar(value="Bereit.")
        ttk.Label(
            main, textvariable=self.status_var, relief="sunken", anchor="w", padding=(6, 4)
        ).grid(row=5, column=0, sticky="ew")

    def _get_line_spacing_mm(self) -> float:
        try:
            val = float(self.line_spacing_var.get().replace(",", "."))
            return max(-2.0, min(8.0, val))
        except ValueError:
            return 0.0

    def _get_arrow_spec_mm(self, size_key: str) -> tuple[float, int]:
        arrows_cfg: dict[str, Any] = self.config.get("arrow_sizes", {})
        spec = arrows_cfg.get(size_key) or arrows_cfg.get("Mittel") or {"size_mm": 5.8, "thickness_dots": 3}
        return float(spec["size_mm"]), int(spec["thickness_dots"])

    def _measure_line_width_mm(self, line: str, font_key: str) -> float:
        font_cfg: dict[str, Any] = self.config["fonts"][font_key]
        char_w_mm = float(font_cfg.get("char_width_mm", 3.0))
        width_mm = 0.0
        for kind, val, arrow_sz in tokenize_line(line, fallback_size=font_key):
            if kind == "ARROW":
                sz_mm, _ = self._get_arrow_spec_mm(arrow_sz)
                width_mm += sz_mm + 0.8
            else:
                width_mm += len(val) * char_w_mm
        return width_mm

    def _get_printable_box_mm(self) -> tuple[float, float]:
        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        usable_w = max(
            5.0,
            float(label_cfg["width_mm"])
            - float(label_cfg["margin_left_mm"])
            - float(label_cfg["margin_right_mm"]),
        )
        usable_h = max(
            5.0,
            float(label_cfg["height_mm"])
            - float(label_cfg["margin_top_mm"])
            - float(label_cfg["margin_bottom_mm"]),
        )
        return usable_w, usable_h

    def _max_chars_for_font(self, font_key: str) -> int:
        usable_w, _ = self._get_printable_box_mm()
        char_w = float(self.config["fonts"][font_key].get("char_width_mm", 3.0))
        return max(1, int(math.floor(usable_w / char_w)))

    def _insert_arrow(self, direction: str) -> None:
        size_key = self.arrow_size_var.get()
        token = f"[PFEIL:{ARROW_LABELS[direction]}:{size_key}]"
        self.text_input.insert(tk.INSERT, token)
        self.text_input.focus_set()
        self._apply_auto_wrap_and_feedback()

    def _clear_text(self) -> None:
        self.text_input.delete("1.0", "end")
        self.text_input.focus_set()
        self._refresh_layout_feedback()

    def _on_return_key(self, _event: tk.Event[Any]) -> str | None:
        """Blockiert hart das Springen in eine 8. Zeile."""
        current_lines = self.text_input.get("1.0", "end-1c").split("\n")
        if len(current_lines) >= MAX_TEXT_LINES:
            self.status_var.set(f"Maximale Zeilenanzahl ({MAX_TEXT_LINES} Zeilen) erreicht.")
            return "break"
        return None

    def _on_key_release(self, event: tk.Event[Any]) -> None:
        if self._syncing_text:
            return
        # Navigationstasten nicht beim Tippen unterbrechen
        if event.keysym in ("Left", "Right", "Up", "Down", "Home", "End", "Shift_L", "Shift_R", "Control_L", "Control_R"):
            return
        self._apply_auto_wrap_and_feedback()

    def _split_line_units(self, line: str, fallback_size: str) -> list[str]:
        """Zerlegt eine Zeile in unteilbare Einheiten (Woerter, Leerzeichen und Pfeil-Tokens)."""
        units: list[str] = []
        for kind, val, arrow_sz in tokenize_line(line, fallback_size=fallback_size):
            if kind == "ARROW":
                units.append(f"[PFEIL:{ARROW_LABELS[val]}:{arrow_sz}]")
            else:
                for piece in re.split(r"(\s+)", val):
                    if piece:
                        units.append(piece)
        return units

    def _apply_auto_wrap_and_feedback(self) -> None:
        """Bricht den gesamten Text permanent live nach Zeilenschriftgroesse um (max. 7 Zeilen)."""
        if self._syncing_text:
            return

        usable_w, _ = self._get_printable_box_mm()
        raw_text = self.text_input.get("1.0", "end-1c")
        raw_lines = raw_text.split("\n")

        # Cursor-Position merken (Zeichen-Offset im Gesamttext)
        try:
            cursor_offset = len(self.text_input.get("1.0", tk.INSERT))
        except tk.TclError:
            cursor_offset = len(raw_text)

        new_lines: list[str] = []
        new_fonts: list[str] = []
        truncated = False

        for orig_idx, line in enumerate(raw_lines):
            if len(new_lines) >= MAX_TEXT_LINES:
                truncated = True
                break

            font_key = self.line_font_vars[min(orig_idx, MAX_TEXT_LINES - 1)].get()

            if line == "":
                new_lines.append("")
                new_fonts.append(font_key)
                continue

            if self._measure_line_width_mm(line, font_key) <= usable_w + 0.05:
                new_lines.append(line)
                new_fonts.append(font_key)
                continue

            # Zeile ist zu breit -> an Wort-/Token-Grenzen umbrechen
            units = self._split_line_units(line, fallback_size=font_key)
            current = ""
            for unit in units:
                if len(new_lines) >= MAX_TEXT_LINES:
                    truncated = True
                    break

                # Fuehrendes Leerzeichen am Anfang einer umgebrochenen Zeile ueberspringen
                if current == "" and unit.isspace():
                    continue

                candidate = current + unit
                if self._measure_line_width_mm(candidate, font_key) <= usable_w + 0.05:
                    current = candidate
                else:
                    if current != "":
                        new_lines.append(current.rstrip(" "))
                        new_fonts.append(font_key)
                        if len(new_lines) >= MAX_TEXT_LINES:
                            truncated = True
                            current = ""
                            break
                        current = "" if unit.isspace() else unit
                    else:
                        # Einzelnes extrem langes Wort zeichenweise kuerzen
                        if unit.startswith("[PFEIL:"):
                            new_lines.append(unit)
                            new_fonts.append(font_key)
                        else:
                            part = ""
                            for ch in unit:
                                if self._measure_line_width_mm(part + ch, font_key) <= usable_w + 0.05:
                                    part += ch
                                else:
                                    new_lines.append(part)
                                    new_fonts.append(font_key)
                                    if len(new_lines) >= MAX_TEXT_LINES:
                                        truncated = True
                                        part = ""
                                        break
                                    part = ch
                            current = part

            if current != "" and len(new_lines) < MAX_TEXT_LINES:
                new_lines.append(current)
                new_fonts.append(font_key)

        if not new_lines:
            new_lines = [""]
            new_fonts = [self.line_font_vars[0].get()]

        final_text = "\n".join(new_lines[:MAX_TEXT_LINES])
        if final_text != raw_text:
            self._syncing_text = True
            self.text_input.delete("1.0", "end")
            self.text_input.insert("1.0", final_text)
            for idx in range(MAX_TEXT_LINES):
                if idx < len(new_fonts):
                    self.line_font_vars[idx].set(new_fonts[idx])

            # Cursor wieder moeglichst exakt an der Schreibposition platzieren
            target_offset = min(cursor_offset, len(final_text))
            self.text_input.mark_set(tk.INSERT, f"1.0 + {target_offset} chars")
            self._syncing_text = False

        if truncated:
            self.status_var.set(f"Hinweis: Maximal {MAX_TEXT_LINES} Zeilen moeglich.")

        self._refresh_layout_feedback()

    def _refresh_layout_feedback(self) -> None:
        raw_lines = self.text_input.get("1.0", "end-1c").split("\n")
        if not raw_lines:
            raw_lines = [""]

        usable_w, usable_h = self._get_printable_box_mm()
        extra_spacing = self._get_line_spacing_mm()
        used_h = 0.0
        warnings: list[str] = []

        for idx in range(MAX_TEXT_LINES):
            font_key = self.line_font_vars[idx].get()
            if idx < len(raw_lines):
                self.line_font_boxes[idx].configure(state="readonly")
                line_txt = raw_lines[idx]
                line_w = self._measure_line_width_mm(line_txt, font_key)
                line_h = float(self.config["fonts"][font_key]["line_height_mm"])
                used_h += line_h + (extra_spacing if idx > 0 else 0.0)
                if line_w > usable_w + 0.15:
                    warnings.append(f"Z{idx + 1} zu breit")
            else:
                self.line_font_boxes[idx].configure(state="disabled")

        if used_h > usable_h + 0.2:
            warnings.append(f"Hoehe ueberschritten ({used_h:.1f}/{usable_h:.1f} mm)")

        z1_max = self._max_chars_for_font(self.line_font_vars[0].get())
        if warnings:
            self.capacity_label.configure(foreground="#B00020")
            self.capacity_var.set("Achtung: " + " | ".join(warnings))
        else:
            self.capacity_label.configure(foreground="#007A87")
            self.capacity_var.set(
                f"Passt aufs Etikett ({used_h:.1f}/{usable_h:.1f} mm Hoehe | Z1 max. {z1_max} Zeichen)"
            )

    def _get_copies(self) -> int:
        try:
            return max(1, int(float(self.copies_var.get())))
        except ValueError:
            return 1

    def _render_vector_arrow(
        self,
        arrow_dir: str,
        origin_x: int,
        origin_y: int,
        box_size_dots: int,
        thickness_dots: int,
    ) -> list[str]:
        """Zeichnet einen Vektor-Pfeil in Intermec Fingerprint mit vollstaendiger LINE dx,dy,w Syntax."""
        pad = max(2, box_size_dots // 8)
        s = max(10, box_size_dots - 2 * pad)
        half = s // 2
        head = max(4, int(s * 0.40))

        x0 = origin_x + pad
        y0 = origin_y + pad
        cx = x0 + half
        cy = y0 + half
        w = max(2, thickness_dots)

        cmds: list[str] = ["DIR 1"]
        if arrow_dir == "UP":
            cmds.append(f"PRPOS {cx},{y0}")
            cmds.append(f"LINE 0,{s},{w}")
            cmds.append(f"PRPOS {cx},{y0 + s}")
            cmds.append(f"LINE {-head},{-head},{w}")
            cmds.append(f"PRPOS {cx},{y0 + s}")
            cmds.append(f"LINE {head},{-head},{w}")
        elif arrow_dir == "DOWN":
            cmds.append(f"PRPOS {cx},{y0 + s}")
            cmds.append(f"LINE 0,{-s},{w}")
            cmds.append(f"PRPOS {cx},{y0}")
            cmds.append(f"LINE {-head},{head},{w}")
            cmds.append(f"PRPOS {cx},{y0}")
            cmds.append(f"LINE {head},{head},{w}")
        elif arrow_dir == "RIGHT":
            cmds.append(f"PRPOS {x0},{cy}")
            cmds.append(f"LINE {s},0,{w}")
            cmds.append(f"PRPOS {x0 + s},{cy}")
            cmds.append(f"LINE {-head},{head},{w}")
            cmds.append(f"PRPOS {x0 + s},{cy}")
            cmds.append(f"LINE {-head},{-head},{w}")
        elif arrow_dir == "LEFT":
            cmds.append(f"PRPOS {x0 + s},{cy}")
            cmds.append(f"LINE {-s},0,{w}")
            cmds.append(f"PRPOS {x0},{cy}")
            cmds.append(f"LINE {head},{head},{w}")
            cmds.append(f"PRPOS {x0},{cy}")
            cmds.append(f"LINE {head},{-head},{w}")

        return cmds

    def build_fingerprint_payload(self) -> bytes:
        printer_cfg: dict[str, Any] = self.config["printer"]
        dpi = int(printer_cfg.get("dpi", 203))
        replace_umlauts = bool(printer_cfg.get("replace_umlauts", True))
        encoding = str(printer_cfg.get("encoding", "ascii"))
        extra_spacing_mm = self._get_line_spacing_mm()
        extra_spacing_dots = mm_to_dots(extra_spacing_mm, dpi)

        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        total_height_mm = float(label_cfg["height_mm"])
        margin_l_mm = float(label_cfg["margin_left_mm"])
        margin_t_mm = float(label_cfg["margin_top_mm"])
        margin_b_mm = float(label_cfg["margin_bottom_mm"])

        raw_lines = self.text_input.get("1.0", "end-1c").split("\n")[:MAX_TEXT_LINES]
        if not raw_lines:
            raw_lines = [""]

        usable_h_mm = max(5.0, total_height_mm - margin_t_mm - margin_b_mm)
        fitted_lines: list[tuple[int, str]] = []
        total_block_h_mm = 0.0

        for idx, raw_line in enumerate(raw_lines):
            font_key = self.line_font_vars[idx].get()
            line_h_mm = float(self.config["fonts"][font_key]["line_height_mm"])
            add_mm = line_h_mm + (extra_spacing_mm if fitted_lines else 0.0)
            if total_block_h_mm + add_mm > usable_h_mm + 0.2 and fitted_lines:
                break
            fitted_lines.append((idx, raw_line))
            total_block_h_mm += add_mm

        lines_cmd: list[str] = ["CLL", "DIR 1"]
        start_x_dots = mm_to_dots(margin_l_mm, dpi)

        # Gesamten Textblock vertikal mittig auf der horizontalen Mittelachse platzieren
        center_y_mm = total_height_mm / 2.0
        block_top_mm = center_y_mm + (total_block_h_mm / 2.0)
        current_y_dots = mm_to_dots(block_top_mm, dpi)

        for render_pos, (idx, raw_line) in enumerate(fitted_lines):
            font_key = self.line_font_vars[idx].get()
            font_cfg: dict[str, Any] = self.config["fonts"][font_key]
            step_dots = mm_to_dots(float(font_cfg["line_height_mm"]), dpi) + (
                extra_spacing_dots if render_pos > 0 else 0
            )
            char_dots = mm_to_dots(float(font_cfg.get("char_width_mm", 3.0)), dpi)

            current_y_dots -= step_dots
            tokens = tokenize_line(raw_line, fallback_size=font_key)
            if not tokens:
                continue

            lines_cmd.append(f'FONT "{font_cfg["font_name"]}"')
            lines_cmd.append(f'MAG {font_cfg["mag_x"]},{font_cfg["mag_y"]}')

            cursor_x = start_x_dots
            for kind, val, arrow_sz in tokens:
                if kind == "ARROW":
                    sz_mm, thick_dots = self._get_arrow_spec_mm(arrow_sz)
                    arrow_box_dots = max(12, mm_to_dots(sz_mm, dpi))
                    lines_cmd.extend(
                        self._render_vector_arrow(
                            val,
                            cursor_x,
                            max(0, current_y_dots),
                            arrow_box_dots,
                            thick_dots,
                        )
                    )
                    cursor_x += arrow_box_dots + mm_to_dots(0.8, dpi)
                else:
                    safe = normalize_text(val, replace_umlauts=replace_umlauts)
                    lines_cmd.append(f"PRPOS {cursor_x},{max(0, current_y_dots)}")
                    lines_cmd.append(f'PT "{safe}"')
                    cursor_x += len(safe) * char_dots

        copies = self._get_copies()
        lines_cmd.append(f"PRINTFEED {copies}")

        payload_str = "\r\n".join(lines_cmd) + "\r\n"
        return payload_str.encode(encoding, errors="replace")

    def _send_bytes(self, data: bytes) -> None:
        ip = self.ip_var.get().strip()
        port = int(self.port_var.get())
        timeout = float(self.config["printer"].get("timeout_seconds", 5))
        with socket.create_connection((ip, port), timeout=timeout) as sock:
            sock.sendall(data)

    def test_connection(self) -> None:
        ip = self.ip_var.get().strip()
        port = int(self.port_var.get())
        timeout = float(self.config["printer"].get("timeout_seconds", 5))
        self.status_var.set(f"Pruefe Verbindung zu {ip}:{port} ...")
        self.root.update_idletasks()
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                pass
            self.status_var.set(f"OK: Drucker {ip}:{port} ist erreichbar.")
            messagebox.showinfo("Verbindung OK", f"Drucker {ip}:{port} antwortet.")
        except Exception as exc:
            self.status_var.set(f"Fehler: {exc}")
            messagebox.showerror(
                "Verbindung fehlgeschlagen",
                f"Keine Verbindung zu {ip}:{port}:\n{exc}",
            )

    def print_label(self) -> None:
        try:
            payload = self.build_fingerprint_payload()
            self._send_bytes(payload)
            self.status_var.set("Druckauftrag erfolgreich gesendet.")
        except Exception as exc:
            self.status_var.set(f"Druckfehler: {exc}")
            messagebox.showerror("Druckfehler", f"Senden fehlgeschlagen:\n{exc}")


if __name__ == "__main__":
    set_windows_app_id()
    root = tk.Tk()
    app = NextikettApp(root)
    root.mainloop()