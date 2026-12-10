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
APP_VERSION = "v0.2.2"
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

LANE_MODES: tuple[str, ...] = (
    "Alle 3 Bahnen",
    "Bahn 1 (Links)",
    "Bahn 2 (Mitte)",
    "Bahn 3 (Rechts)",
)

ORIENTATION_MODES: tuple[str, ...] = (
    "Horizontal (quer)",
    "Vertikal (laengs 90°)",
)

ARROW_TOKENS: dict[str, str] = {
    "UP": "[PFEIL:HOCH]",
    "DOWN": "[PFEIL:UNTEN]",
    "LEFT": "[PFEIL:LINKS]",
    "RIGHT": "[PFEIL:RECHTS]",
}

TOKEN_TO_ARROW: dict[str, str] = {v: k for k, v in ARROW_TOKENS.items()}
TOKEN_SPLIT_RE = re.compile(r"(\[PFEIL:(?:HOCH|UNTEN|LINKS|RECHTS)\])")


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


def tokenize_line(line: str) -> list[tuple[str, str]]:
    """Zerlegt eine Zeile in ('TEXT', '...') und ('ARROW', 'UP'|'DOWN'|'LEFT'|'RIGHT')."""
    parts = TOKEN_SPLIT_RE.split(line)
    tokens: list[tuple[str, str]] = []
    for part in parts:
        if not part:
            continue
        if part in TOKEN_TO_ARROW:
            tokens.append(("ARROW", TOKEN_TO_ARROW[part]))
        else:
            tokens.append(("TEXT", part))
    return tokens


def visual_char_length(line: str) -> float:
    """Berechnet die effektive Zeichenbreite inkl. Pfeil-Tokens (1 Pfeil ≈ 1.4 Zeichen)."""
    length = 0.0
    for kind, val in tokenize_line(line):
        if kind == "ARROW":
            length += 1.4
        else:
            length += len(val)
    return length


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
        self._on_label_changed()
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

        # 1. Etikett, Ausrichtung, Bahn, Zeilenabstand & Kopien
        opt_frame = ttk.LabelFrame(main, text="Etikett, Abstand & Ausrichtung", padding=10)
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
        label_box.grid(row=0, column=1, columnspan=7, padx=(6, 0), sticky="ew")
        label_box.bind("<<ComboboxSelected>>", lambda _e: self._on_label_changed())

        ttk.Label(opt_frame, text="Ausrichtung:").grid(
            row=1, column=0, sticky="w", pady=(8, 0)
        )
        self.orient_var = tk.StringVar(value=ORIENTATION_MODES[0])
        self.orient_box = ttk.Combobox(
            opt_frame,
            textvariable=self.orient_var,
            values=ORIENTATION_MODES,
            width=18,
            state="disabled",
        )
        self.orient_box.grid(row=1, column=1, padx=(6, 10), pady=(8, 0), sticky="w")
        self.orient_box.bind("<<ComboboxSelected>>", lambda _e: self._refresh_layout_feedback())

        ttk.Label(opt_frame, text="Bahn (3er):").grid(
            row=1, column=2, sticky="w", pady=(8, 0)
        )
        self.lane_var = tk.StringVar(value=LANE_MODES[0])
        self.lane_box = ttk.Combobox(
            opt_frame,
            textvariable=self.lane_var,
            values=LANE_MODES,
            width=14,
            state="disabled",
        )
        self.lane_box.grid(row=1, column=3, padx=(6, 10), pady=(8, 0), sticky="w")
        self.lane_box.bind("<<ComboboxSelected>>", lambda _e: self._refresh_layout_feedback())

        ttk.Label(opt_frame, text="Zeilenabstand (mm):").grid(
            row=1, column=4, sticky="w", pady=(8, 0)
        )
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
        spacing_spin.grid(row=1, column=5, padx=(6, 10), pady=(8, 0), sticky="w")
        spacing_spin.bind("<KeyRelease>", lambda _e: self._refresh_layout_feedback())

        ttk.Label(opt_frame, text="Kopien:").grid(
            row=1, column=6, sticky="w", pady=(8, 0)
        )
        self.copies_var = tk.StringVar(value="1")
        copies_spin = ttk.Spinbox(
            opt_frame, from_=1.0, to=99.0, increment=1.0, textvariable=self.copies_var, width=5
        )
        copies_spin.grid(row=1, column=7, padx=(6, 0), pady=(8, 0), sticky="w")

        # 2. Texteingabe + Zeilen-Schriftgrößen + 4 Pfeil-Buttons
        editor_frame = ttk.LabelFrame(
            main, text="Text & Schriftgroesse pro Zeile (max. 7 Zeilen)", padding=10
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
        self.text_input.bind("<KeyRelease>", lambda _e: self._on_text_changed())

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
            cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_layout_feedback())
            self.line_font_vars.append(var)
            self.line_font_boxes.append(cb)

        # Rechts: 4 Pfeil-Buttons (Hoch, Unten, Links, Rechts)
        arrow_col = ttk.LabelFrame(editor_frame, text="Pfeile", padding=6)
        arrow_col.grid(row=0, column=2, sticky="ns")

        ttk.Button(
            arrow_col, text="↑ Hoch", width=9, command=lambda: self._insert_arrow("UP")
        ).grid(row=0, column=0, pady=2)
        ttk.Button(
            arrow_col, text="↓ Unten", width=9, command=lambda: self._insert_arrow("DOWN")
        ).grid(row=1, column=0, pady=2)
        ttk.Button(
            arrow_col, text="← Links", width=9, command=lambda: self._insert_arrow("LEFT")
        ).grid(row=2, column=0, pady=2)
        ttk.Button(
            arrow_col, text="→ Rechts", width=9, command=lambda: self._insert_arrow("RIGHT")
        ).grid(row=3, column=0, pady=2)

        # Info-Zeile für Kapazität & Umbruch-Button unter dem Textfeld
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
            text="Automatisch umbrechen",
            command=self.auto_wrap_text,
        ).grid(row=0, column=1, padx=(8, 4), sticky="e")

        ttk.Button(
            helper_bar,
            text="Leeren",
            command=self._clear_text,
        ).grid(row=0, column=2, sticky="e")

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

    def _insert_arrow(self, direction: str) -> None:
        token = ARROW_TOKENS[direction]
        self.text_input.insert(tk.INSERT, token)
        self.text_input.focus_set()
        self._on_text_changed()

    def _clear_text(self) -> None:
        self.text_input.delete("1.0", "end")
        self.text_input.focus_set()
        self._on_text_changed()

    def _on_label_changed(self) -> None:
        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        lanes = int(label_cfg.get("lanes", 1))
        if lanes > 1:
            self.lane_box.configure(state="readonly")
            self.orient_box.configure(state="readonly")
        else:
            self.lane_var.set(LANE_MODES[0])
            self.orient_var.set(ORIENTATION_MODES[0])
            self.lane_box.configure(state="disabled")
            self.orient_box.configure(state="disabled")
        self._refresh_layout_feedback()

    def _get_printable_box_mm(self) -> tuple[float, float]:
        """Liefert (nutzbare_textbreite_mm, nutzbare_texthoehe_mm) abhaengig von Etikett & Richtung."""
        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        lanes = int(label_cfg.get("lanes", 1))
        margin_l = float(label_cfg["margin_left_mm"])
        margin_r = float(label_cfg["margin_right_mm"])
        margin_t = float(label_cfg["margin_top_mm"])
        margin_b = float(label_cfg["margin_bottom_mm"])

        if lanes > 1:
            lane_w = float(label_cfg.get("lane_width_mm", 26.0))
            total_h = float(label_cfg["height_mm"])
            is_vertical = self.orient_var.get().startswith("Vertikal")
            if is_vertical:
                usable_w = max(5.0, total_h - margin_t - margin_b)
                usable_h = max(5.0, lane_w - margin_l - margin_r)
            else:
                usable_w = max(5.0, lane_w - margin_l - margin_r)
                usable_h = max(5.0, total_h - margin_t - margin_b)
            return usable_w, usable_h

        usable_w = max(5.0, float(label_cfg["width_mm"]) - margin_l - margin_r)
        usable_h = max(5.0, float(label_cfg["height_mm"]) - margin_t - margin_b)
        return usable_w, usable_h

    def _max_chars_for_font(self, font_key: str) -> int:
        usable_w, _ = self._get_printable_box_mm()
        font_cfg: dict[str, Any] = self.config["fonts"][font_key]
        char_w = float(font_cfg.get("char_width_mm", 3.0))
        return max(1, int(math.floor(usable_w / char_w)))

    def _on_text_changed(self) -> None:
        if self._syncing_text:
            return
        raw_lines = self.text_input.get("1.0", "end-1c").splitlines()
        if len(raw_lines) > MAX_TEXT_LINES:
            self._syncing_text = True
            trimmed = "\n".join(raw_lines[:MAX_TEXT_LINES])
            self.text_input.delete("1.0", "end")
            self.text_input.insert("1.0", trimmed)
            self._syncing_text = False
        self._refresh_layout_feedback()

    def _refresh_layout_feedback(self) -> None:
        raw_lines = self.text_input.get("1.0", "end-1c").splitlines()
        if not raw_lines:
            raw_lines = [""]

        usable_w, usable_h = self._get_printable_box_mm()
        extra_spacing = self._get_line_spacing_mm()
        used_h = 0.0
        warnings: list[str] = []

        for idx in range(MAX_TEXT_LINES):
            font_key = self.line_font_vars[idx].get()
            max_c = self._max_chars_for_font(font_key)
            if idx < len(raw_lines):
                self.line_font_boxes[idx].configure(state="readonly")
                line_txt = raw_lines[idx]
                vis_len = visual_char_length(line_txt)
                line_h = float(self.config["fonts"][font_key]["line_height_mm"])
                used_h += line_h + (extra_spacing if idx > 0 else 0.0)
                if vis_len > max_c:
                    warnings.append(f"Z{idx + 1} zu breit ({int(math.ceil(vis_len))}/{max_c} Zeichen)")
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

    def auto_wrap_text(self) -> None:
        """Bricht zu lange Zeilen anhand der jeweiligen Zeilenschriftgroesse sauber um."""
        raw_lines = self.text_input.get("1.0", "end-1c").splitlines()
        if not raw_lines:
            return

        new_lines: list[str] = []
        new_fonts: list[str] = []

        for idx, line in enumerate(raw_lines):
            font_key = self.line_font_vars[min(idx, MAX_TEXT_LINES - 1)].get()
            max_chars = self._max_chars_for_font(font_key)

            if not line.strip():
                new_lines.append("")
                new_fonts.append(font_key)
                continue

            words = line.split(" ")
            current = ""
            for word in words:
                candidate = word if not current else f"{current} {word}"
                if visual_char_length(candidate) <= max_chars:
                    current = candidate
                else:
                    if current:
                        new_lines.append(current)
                        new_fonts.append(font_key)
                    while visual_char_length(word) > max_chars and len(word) > 1:
                        if word.startswith("[PFEIL:"):
                            end_idx = word.find("]") + 1
                            new_lines.append(word[:end_idx])
                            new_fonts.append(font_key)
                            word = word[end_idx:]
                        else:
                            cut = max(1, max_chars)
                            new_lines.append(word[:cut])
                            new_fonts.append(font_key)
                            word = word[cut:]
                    current = word
            if current:
                new_lines.append(current)
                new_fonts.append(font_key)

        if len(new_lines) > MAX_TEXT_LINES:
            new_lines = new_lines[:MAX_TEXT_LINES]
            new_fonts = new_fonts[:MAX_TEXT_LINES]
            messagebox.showinfo(
                "Hinweis zum Umbruch",
                f"Der Text wurde auf maximal {MAX_TEXT_LINES} Zeilen umgebrochen.",
            )

        self._syncing_text = True
        self.text_input.delete("1.0", "end")
        self.text_input.insert("1.0", "\n".join(new_lines))
        for idx in range(MAX_TEXT_LINES):
            if idx < len(new_fonts):
                self.line_font_vars[idx].set(new_fonts[idx])
        self._syncing_text = False
        self._refresh_layout_feedback()

    def _get_target_lane_indices(self, lanes: int) -> list[int]:
        if lanes <= 1:
            return [0]
        mode = self.lane_var.get()
        if mode == "Bahn 1 (Links)":
            return [0]
        if mode == "Bahn 2 (Mitte)":
            return [1]
        if mode == "Bahn 3 (Rechts)":
            return [2]
        return [0, 1, 2]

    def _get_copies(self) -> int:
        try:
            return max(1, int(float(self.copies_var.get())))
        except ValueError:
            return 1

    def _clip_tokens_to_width(
        self, tokens: list[tuple[str, str]], max_chars: int
    ) -> list[tuple[str, str]]:
        """Kuerzt eine Zeile hart auf die Bahnen-/Etikettenbreite, damit nichts ueberdruckt."""
        clipped: list[tuple[str, str]] = []
        used = 0.0
        for kind, val in tokens:
            if kind == "ARROW":
                if used + 1.4 <= max_chars + 0.2:
                    clipped.append((kind, val))
                    used += 1.4
                else:
                    break
            else:
                avail = int(math.floor(max_chars - used + 0.2))
                if avail <= 0:
                    break
                part = val[:avail]
                if part:
                    clipped.append(("TEXT", part))
                    used += len(part)
                if len(part) < len(val):
                    break
        return clipped

    def _render_vector_arrow(
        self,
        arrow_dir: str,
        origin_x: int,
        origin_y: int,
        box_size: int,
        thickness: int,
        vertical_mode: bool,
    ) -> list[str]:
        """Zeichnet einen skalierbaren Vektor-Pfeil (LINE) passend zur Schriftgroesse."""
        rot_map = {"UP": "LEFT", "LEFT": "DOWN", "DOWN": "RIGHT", "RIGHT": "UP"}
        eff_dir = rot_map[arrow_dir] if vertical_mode else arrow_dir

        pad = max(2, box_size // 7)
        s = max(8, box_size - 2 * pad)
        half = s // 2
        head = max(4, int(s * 0.38))

        if vertical_mode:
            x0 = origin_x - box_size + pad
            y0 = origin_y + pad
        else:
            x0 = origin_x + pad
            y0 = origin_y + pad

        cx = x0 + half
        cy = y0 + half

        cmds: list[str] = []
        if eff_dir == "UP":
            cmds.append(f"PRPOS {cx},{y0}")
            cmds.append("DIR 1")
            cmds.append(f"LINE {s},{thickness}")
            cmds.append(f"PRPOS {cx},{y0 + s}")
            cmds.append(f"LINE {-head},{-head},{thickness}")
            cmds.append(f"PRPOS {cx},{y0 + s}")
            cmds.append(f"LINE {head},{-head},{thickness}")
        elif eff_dir == "DOWN":
            cmds.append(f"PRPOS {cx},{y0 + s}")
            cmds.append("DIR 1")
            cmds.append(f"LINE {-s},{thickness}")
            cmds.append(f"PRPOS {cx},{y0}")
            cmds.append(f"LINE {-head},{head},{thickness}")
            cmds.append(f"PRPOS {cx},{y0}")
            cmds.append(f"LINE {head},{head},{thickness}")
        elif eff_dir == "RIGHT":
            cmds.append(f"PRPOS {x0},{cy}")
            cmds.append("DIR 1")
            cmds.append(f"LINE {s},0,{thickness}")
            cmds.append(f"PRPOS {x0 + s},{cy}")
            cmds.append(f"LINE {-head},{head},{thickness}")
            cmds.append(f"PRPOS {x0 + s},{cy}")
            cmds.append(f"LINE {-head},{-head},{thickness}")
        elif eff_dir == "LEFT":
            cmds.append(f"PRPOS {x0 + s},{cy}")
            cmds.append("DIR 1")
            cmds.append(f"LINE {-s},0,{thickness}")
            cmds.append(f"PRPOS {x0},{cy}")
            cmds.append(f"LINE {head},{head},{thickness}")
            cmds.append(f"PRPOS {x0},{cy}")
            cmds.append(f"LINE {head},{-head},{thickness}")

        cmds.append("DIR 2" if vertical_mode else "DIR 1")
        return cmds

    def build_fingerprint_payload(self) -> bytes:
        printer_cfg: dict[str, Any] = self.config["printer"]
        dpi = int(printer_cfg.get("dpi", 203))
        replace_umlauts = bool(printer_cfg.get("replace_umlauts", True))
        encoding = str(printer_cfg.get("encoding", "ascii"))
        extra_spacing_mm = self._get_line_spacing_mm()
        extra_spacing_dots = mm_to_dots(extra_spacing_mm, dpi)

        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        lanes = int(label_cfg.get("lanes", 1))
        lane_width_mm = float(label_cfg.get("lane_width_mm", label_cfg["width_mm"]))
        total_height_mm = float(label_cfg["height_mm"])
        margin_l_mm = float(label_cfg["margin_left_mm"])
        margin_r_mm = float(label_cfg["margin_right_mm"])
        margin_t_mm = float(label_cfg["margin_top_mm"])
        margin_b_mm = float(label_cfg["margin_bottom_mm"])

        is_vertical = lanes > 1 and self.orient_var.get().startswith("Vertikal")
        target_lanes = self._get_target_lane_indices(lanes)

        raw_lines = self.text_input.get("1.0", "end-1c").splitlines()[:MAX_TEXT_LINES]
        if not raw_lines:
            raw_lines = [""]

        usable_h_mm = max(5.0, total_height_mm - margin_t_mm - margin_b_mm)
        fitted_lines: list[tuple[int, str]] = []
        total_block_h_mm = 0.0

        if lanes == 1:
            for idx, raw_line in enumerate(raw_lines):
                font_key = self.line_font_vars[idx].get()
                line_h_mm = float(self.config["fonts"][font_key]["line_height_mm"])
                add_mm = line_h_mm + (extra_spacing_mm if fitted_lines else 0.0)
                if total_block_h_mm + add_mm > usable_h_mm + 0.2 and fitted_lines:
                    break
                fitted_lines.append((idx, raw_line))
                total_block_h_mm += add_mm

        lines_cmd: list[str] = ["CLL", "DIR 2" if is_vertical else "DIR 1"]

        for lane_idx in target_lanes:
            lane_offset_x_mm = lane_idx * lane_width_mm

            if is_vertical:
                start_y_dots = mm_to_dots(margin_b_mm, dpi)
                current_x_dots = mm_to_dots(lane_offset_x_mm + margin_l_mm, dpi)
                max_x_dots = mm_to_dots(lane_offset_x_mm + lane_width_mm - margin_r_mm, dpi)

                for idx, raw_line in enumerate(raw_lines):
                    font_key = self.line_font_vars[idx].get()
                    font_cfg: dict[str, Any] = self.config["fonts"][font_key]
                    step_dots = mm_to_dots(float(font_cfg["line_height_mm"]), dpi) + (
                        extra_spacing_dots if idx > 0 else 0
                    )
                    glyph_dots = mm_to_dots(float(font_cfg.get("glyph_height_mm", 4.0)), dpi)
                    char_dots = mm_to_dots(float(font_cfg.get("char_width_mm", 3.0)), dpi)
                    thickness = max(2, int(font_cfg.get("mag_x", 1)) + 1)

                    current_x_dots += step_dots
                    if current_x_dots > max_x_dots:
                        break

                    max_c = self._max_chars_for_font(font_key)
                    tokens = self._clip_tokens_to_width(tokenize_line(raw_line), max_c)
                    if not tokens:
                        continue

                    lines_cmd.append(f'FONT "{font_cfg["font_name"]}"')
                    lines_cmd.append(f'MAG {font_cfg["mag_x"]},{font_cfg["mag_y"]}')

                    cursor_y = start_y_dots
                    for kind, val in tokens:
                        if kind == "ARROW":
                            arrow_box = max(12, glyph_dots)
                            lines_cmd.extend(
                                self._render_vector_arrow(
                                    val, current_x_dots, cursor_y, arrow_box, thickness, True
                                )
                            )
                            cursor_y += arrow_box + max(2, char_dots // 4)
                        else:
                            safe = normalize_text(val, replace_umlauts=replace_umlauts)
                            lines_cmd.append(f"PRPOS {current_x_dots},{cursor_y}")
                            lines_cmd.append(f'PT "{safe}"')
                            cursor_y += len(safe) * char_dots
            else:
                start_x_dots = mm_to_dots(lane_offset_x_mm + margin_l_mm, dpi)
                min_y_dots = mm_to_dots(margin_b_mm, dpi)

                if lanes == 1 and fitted_lines:
                    center_y_mm = total_height_mm / 2.0
                    block_top_mm = center_y_mm + (total_block_h_mm / 2.0)
                    current_y_dots = mm_to_dots(block_top_mm, dpi)
                    lines_to_render = fitted_lines
                else:
                    current_y_dots = mm_to_dots(total_height_mm - margin_t_mm, dpi)
                    lines_to_render = list(enumerate(raw_lines))

                for render_pos, (idx, raw_line) in enumerate(lines_to_render):
                    font_key = self.line_font_vars[idx].get()
                    font_cfg: dict[str, Any] = self.config["fonts"][font_key]
                    step_dots = mm_to_dots(float(font_cfg["line_height_mm"]), dpi) + (
                        extra_spacing_dots if render_pos > 0 else 0
                    )
                    glyph_dots = mm_to_dots(float(font_cfg.get("glyph_height_mm", 4.0)), dpi)
                    char_dots = mm_to_dots(float(font_cfg.get("char_width_mm", 3.0)), dpi)
                    thickness = max(2, int(font_cfg.get("mag_x", 1)) + 1)

                    current_y_dots -= step_dots
                    if lanes > 1 and current_y_dots < min_y_dots:
                        break

                    max_c = self._max_chars_for_font(font_key)
                    tokens = self._clip_tokens_to_width(tokenize_line(raw_line), max_c)
                    if not tokens:
                        continue

                    lines_cmd.append(f'FONT "{font_cfg["font_name"]}"')
                    lines_cmd.append(f'MAG {font_cfg["mag_x"]},{font_cfg["mag_y"]}')

                    cursor_x = start_x_dots
                    for kind, val in tokens:
                        if kind == "ARROW":
                            arrow_box = max(12, glyph_dots)
                            lines_cmd.extend(
                                self._render_vector_arrow(
                                    val, cursor_x, current_y_dots, arrow_box, thickness, False
                                )
                            )
                            cursor_x += arrow_box + max(2, char_dots // 4)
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
    root = tk.Tk()
    app = NextikettApp(root)
    root.mainloop()