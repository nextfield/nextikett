import base64
import copy
import ctypes
import io
import json
import math
import os
import random
import re
import socket
import sys
import tkinter as tk
from dataclasses import dataclass, field
from tkinter import filedialog, messagebox, ttk
from typing import Any

from PIL import Image, ImageDraw, ImageFont

APP_TITLE = "nextikett"
APP_VERSION = "v0.3.1"
APP_USER_MODEL_ID = "nextfield.nextikett.desktop.v031"
MAX_TEXT_LINES = 7
CANVAS_PX_PER_MM = 7.2

UMLAUT_MAP = str.maketrans({
    "ä": "ae",
    "ö": "oe",
    "ü": "ue",
    "ß": "ss",
    "Ä": "Ae",
    "Ö": "Oe",
    "Ü": "Ue",
})

# Kalibrierungsfaktor fuer die visuelle Arial-Schriftgroesse im Canvas relativ zur echten line_height_mm
PREVIEW_FONT_HEIGHT_FACTOR = 1.05

# Abgestufte Schriftgroessen fuer das Text-Eingabefeld im rechten Inspektor
INSPECTOR_FONT_MAP = {
    "Klein": ("Consolas", 9, "normal"),
    "Mittel": ("Consolas", 11, "normal"),
    "Gross": ("Consolas", 13, "bold"),
}

EAN13_L = {
    "0": "0001101", "1": "0011001", "2": "0010011", "3": "0111101", "4": "0100011",
    "5": "0110001", "6": "0101111", "7": "0111011", "8": "0110111", "9": "0001011",
}
EAN13_G = {
    "0": "0100111", "1": "0110011", "2": "0011011", "3": "0100001", "4": "0011101",
    "5": "0111001", "6": "0000101", "7": "0010001", "8": "0001001", "9": "0010111",
}
EAN13_R = {k: "".join("1" if b == "0" else "0" for b in v) for k, v in EAN13_L.items()}
EAN13_PARITY = {
    "0": "LLLLLL", "1": "LLGLGG", "2": "LLGGLG", "3": "LLGGGL", "4": "LGLLGG",
    "5": "LGGLLG", "6": "LGGGLL", "7": "LGLGLG", "8": "LGLGGL", "9": "LGGLGL",
}

SYMBOL_DEFS: list[tuple[str, str, str]] = [
    ("herz", "♥", "Herz"),
    ("haken", "✔", "Haken"),
    ("kreuz", "✖", "Kreuz"),
    ("warnung", "⚠", "Warnung"),
    ("info", "ℹ", "Info"),
    ("blitz", "⚡", "Blitz"),
    ("prozent", "%", "Prozent"),
    ("euro", "€", "Euro"),
    ("schnee", "❄", "Schneeflocke"),
    ("punkt", "●", "Vollkreis"),
    ("ring", "◯", "Kreis"),
    ("karo", "◆", "Karo"),
    ("plus", "✚", "Plus"),
    ("minus", "▬", "Minus"),
    ("tag", "🏷", "Preisschild"),
    ("krone", "♛", "Krone"),
]


def set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            pass


def resource_path(relative_path: str) -> str:
    base_path = str(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base_path, relative_path)


def config_path() -> str:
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


def ean13_check_digit(digits12: str) -> str:
    """Berechnet die EAN-13-Pruefziffer aus den ersten 12 Ziffern."""
    odd_sum = sum(int(digits12[i]) for i in range(0, 12, 2))
    even_sum = sum(int(digits12[i]) for i in range(1, 12, 2))
    return str((10 - ((odd_sum + even_sum * 3) % 10)) % 10)


def normalize_ean13(raw: str) -> str:
    """Akzeptiert 12 Ziffern (ergaenzt Pruefziffer) oder 13 Ziffern (prueft Pruefziffer)."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 12:
        return digits + ean13_check_digit(digits)
    if len(digits) == 13:
        expected = ean13_check_digit(digits[:12])
        if digits[12] != expected:
            raise ValueError(f"Falsche Prüfziffer: erwartet {expected}, erhalten {digits[12]}.")
        return digits
    raise ValueError("Bitte genau 12 oder 13 Ziffern eingeben.")


def render_ean13_image(ean13: str, module_px: int = 3, bar_height_px: int = 90) -> Image.Image:
    """Rendert einen standardkonformen EAN-13-Barcode als scharfe 1-Bit-Grafik (0=weiss, 1=schwarz)."""
    first = ean13[0]
    left_digits = ean13[1:7]
    right_digits = ean13[7:13]
    parity = EAN13_PARITY[first]

    bits = "101"
    for d, p in zip(left_digits, parity):
        bits += EAN13_L[d] if p == "L" else EAN13_G[d]
    bits += "01010"
    for d in right_digits:
        bits += EAN13_R[d]
    bits += "101"

    quiet_modules = 9
    text_h = max(18, module_px * 8)
    guard_extra = max(6, module_px * 3)
    w_px = (len(bits) + quiet_modules * 2) * module_px
    h_px = bar_height_px + guard_extra + text_h

    img = Image.new("1", (w_px, h_px), 0)
    draw = ImageDraw.Draw(img)

    guard_positions = set(range(0, 3)) | set(range(45, 50)) | set(range(92, 95))
    x0 = quiet_modules * module_px
    for idx, bit in enumerate(bits):
        if bit == "1":
            bh = bar_height_px + (guard_extra if idx in guard_positions else 0)
            draw.rectangle(
                [x0 + idx * module_px, 0, x0 + (idx + 1) * module_px - 1, bh],
                fill=1,
            )

    try:
        font = ImageFont.truetype("arial.ttf", max(12, module_px * 6))
    except OSError:
        font = ImageFont.load_default()

    ty = bar_height_px + 2
    draw.text((module_px * 2, ty), first, fill=1, font=font)
    draw.text((x0 + 4 * module_px, ty), left_digits, fill=1, font=font)
    draw.text((x0 + 50 * module_px, ty), right_digits, fill=1, font=font)
    return img


def render_symbol_bitmap(symbol_key: str, px: int = 128) -> Image.Image:
    """Rendert ein Symbol als scharfe 1-Bit-Grafik (0=weiss, 1=schwarz)."""
    img = Image.new("1", (px, px), 0)
    d = ImageDraw.Draw(img)
    c = px / 2.0
    p = px * 0.10
    lw = max(3, round(px * 0.10))

    if symbol_key == "herz":
        r = px * 0.22
        d.ellipse([c - r * 1.8, p + px * 0.06, c + r * 0.15, p + px * 0.06 + r * 2.0], fill=1)
        d.ellipse([c - r * 0.15, p + px * 0.06, c + r * 1.8, p + px * 0.06 + r * 2.0], fill=1)
        d.polygon(
            [(p + px * 0.04, c - px * 0.02), (px - p - px * 0.04, c - px * 0.02), (c, px - p)],
            fill=1,
        )
    elif symbol_key == "haken":
        d.line(
            [(p, c + px * 0.04), (c - px * 0.08, px - p - px * 0.06), (px - p, p + px * 0.06)],
            fill=1,
            width=lw,
        )
    elif symbol_key == "kreuz":
        d.line([(p + 4, p + 4), (px - p - 4, px - p - 4)], fill=1, width=lw)
        d.line([(px - p - 4, p + 4), (p + 4, px - p - 4)], fill=1, width=lw)
    elif symbol_key == "warnung":
        d.polygon([(c, p), (px - p, px - p), (p, px - p)], outline=1, width=lw)
        d.line([(c, px * 0.36), (c, px * 0.66)], fill=1, width=lw)
        d.ellipse([c - lw * 0.55, px * 0.72, c + lw * 0.55, px * 0.72 + lw * 1.1], fill=1)
    elif symbol_key == "info":
        d.ellipse([p, p, px - p, px - p], outline=1, width=lw)
        d.ellipse([c - lw * 0.55, px * 0.25, c + lw * 0.55, px * 0.25 + lw * 1.1], fill=1)
        d.line([(c, px * 0.44), (c, px * 0.76)], fill=1, width=lw)
    elif symbol_key == "blitz":
        pts = [
            (px * 0.58, p), (px * 0.22, px * 0.54), (px * 0.48, px * 0.54),
            (px * 0.38, px - p), (px * 0.78, px * 0.44), (px * 0.52, px * 0.44),
        ]
        d.polygon(pts, fill=1)
    elif symbol_key in ("prozent", "euro"):
        ch = "%" if symbol_key == "prozent" else "€"
        try:
            fnt = ImageFont.truetype("arialbd.ttf", round(px * 0.78))
        except OSError:
            fnt = ImageFont.load_default()
        bbox = d.textbbox((0, 0), ch, font=fnt)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text(((px - tw) / 2 - bbox[0], (px - th) / 2 - bbox[1]), ch, fill=1, font=fnt)
    elif symbol_key == "schnee":
        r = c - p
        slw = max(2, round(px * 0.06))
        for deg in (0, 60, 120):
            ang = math.radians(deg)
            dx, dy = math.cos(ang) * r, math.sin(ang) * r
            d.line([(c - dx, c - dy), (c + dx, c + dy)], fill=1, width=slw)
            for s in (-1, 1):
                bx, by = c + s * dx * 0.62, c + s * dy * 0.62
                for off in (-35, 35):
                    oa = math.radians(deg + off)
                    d.line(
                        [
                            (bx, by),
                            (bx + s * math.cos(oa) * r * 0.28, by + s * math.sin(oa) * r * 0.28),
                        ],
                        fill=1,
                        width=slw,
                    )
    elif symbol_key == "punkt":
        d.ellipse([p, p, px - p, px - p], fill=1)
    elif symbol_key == "ring":
        d.ellipse([p, p, px - p, px - p], outline=1, width=lw)
    elif symbol_key == "karo":
        d.polygon([(c, p), (px - p, c), (c, px - p), (p, c)], fill=1)
    elif symbol_key == "plus":
        d.line([(c, p), (c, px - p)], fill=1, width=lw)
        d.line([(p, c), (px - p, c)], fill=1, width=lw)
    elif symbol_key == "minus":
        d.line([(p, c), (px - p, c)], fill=1, width=lw)
    elif symbol_key == "tag":
        d.polygon(
            [
                (p, c),
                (px * 0.42, p + 6),
                (px - p, p + 6),
                (px - p, px - p - 6),
                (px * 0.42, px - p - 6),
            ],
            outline=1,
            width=lw,
        )
        d.ellipse([px * 0.30, c - 7, px * 0.30 + 14, c + 7], fill=1)
    elif symbol_key == "krone":
        d.polygon(
            [
                (p, px - p),
                (p, px * 0.34),
                (px * 0.33, px * 0.56),
                (c, p + 4),
                (px * 0.67, px * 0.56),
                (px - p, px * 0.34),
                (px - p, px - p),
            ],
            fill=1,
        )

    return img


@dataclass
class CanvasItem:
    item_id: int
    kind: str  # "text" | "arrow" | "star" | "box" | "image"
    x_mm: float
    y_mm: float  # gemessen von OBEN auf dem Canvas (0 = oberer Rand)
    text: str = ""
    font_key: str = "Mittel"
    line_spacing_mm: float = 0.5
    align: str = "left"  # "left" | "center" | "right"
    direction: str = "RIGHT"  # "UP" | "DOWN" | "LEFT" | "RIGHT"
    size_mm: float = 6.0
    star_style: str = "4-Zack"  # "4-Zack" | "6-Zack" | "Vollstern"
    width_mm: float = 30.0
    height_mm: float = 12.0
    thickness_dots: int = 3
    is_auto_star: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


def draw_shape_bitmap(item: CanvasItem, px_per_mm: float) -> Image.Image:
    """Rendert Pfeil oder Stern als scharfe 1-Bit-Grafik (0 = weiss, 1 = schwarz)."""
    size_px = max(8, round(item.size_mm * px_per_mm))
    img = Image.new("1", (size_px, size_px), 0)
    draw = ImageDraw.Draw(img)
    c = size_px / 2.0
    pad = max(1.0, size_px * 0.08)
    r = max(2.0, c - pad)
    lw = max(2, round(size_px * 0.12))

    if item.kind == "arrow":
        d = item.direction
        if d == "RIGHT":
            pts = [
                (pad, c - r * 0.22), (c + r * 0.05, c - r * 0.22),
                (c + r * 0.05, pad), (size_px - pad, c),
                (c + r * 0.05, size_px - pad), (c + r * 0.05, c + r * 0.22),
                (pad, c + r * 0.22),
            ]
        elif d == "LEFT":
            pts = [
                (size_px - pad, c - r * 0.22), (c - r * 0.05, c - r * 0.22),
                (c - r * 0.05, pad), (pad, c),
                (c - r * 0.05, size_px - pad), (c - r * 0.05, c + r * 0.22),
                (size_px - pad, c + r * 0.22),
            ]
        elif d == "UP":
            pts = [
                (c - r * 0.22, size_px - pad), (c - r * 0.22, c - r * 0.05),
                (pad, c - r * 0.05), (c, pad),
                (size_px - pad, c - r * 0.05), (c + r * 0.22, c - r * 0.05),
                (c + r * 0.22, size_px - pad),
            ]
        else:  # DOWN
            pts = [
                (c - r * 0.22, pad), (c - r * 0.22, c + r * 0.05),
                (pad, c + r * 0.05), (c, size_px - pad),
                (size_px - pad, c + r * 0.05), (c + r * 0.22, c + r * 0.05),
                (c + r * 0.22, pad),
            ]
        draw.polygon(pts, fill=1)

    elif item.kind == "star":
        if item.star_style == "4-Zack":
            draw.line([(c, pad), (c, size_px - pad)], fill=1, width=lw)
            draw.line([(pad, c), (size_px - pad, c)], fill=1, width=lw)
            dr = r * 0.48
            draw.line([(c - dr, c - dr), (c + dr, c + dr)], fill=1, width=max(1, lw // 2))
            draw.line([(c - dr, c + dr), (c + dr, c - dr)], fill=1, width=max(1, lw // 2))
        elif item.star_style == "6-Zack":
            for angle_deg in (0, 60, 120):
                ang = math.radians(angle_deg)
                dx = math.cos(ang) * r
                dy = math.sin(ang) * r
                draw.line([(c - dx, c - dy), (c + dx, c + dy)], fill=1, width=max(1, lw - 1))
        else:  # Vollstern (5-zackig gefuellt)
            pts = []
            for i in range(10):
                ang = math.radians(-90 + i * 36)
                rad = r if i % 2 == 0 else r * 0.42
                pts.append((c + math.cos(ang) * rad, c + math.sin(ang) * rad))
            draw.polygon(pts, fill=1)

    return img


def draw_box_bitmap(w_dots: int, h_dots: int, thickness_dots: int) -> Image.Image:
    """Rendert einen Rahmen als 1-Bit-Grafik fuer zuverlaessige PRPOS/PRLINE-Ausgabe."""
    w = max(4, w_dots)
    h = max(4, h_dots)
    t = max(1, min(thickness_dots, w // 2, h // 2))
    img = Image.new("1", (w, h), 0)
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w - 1, t - 1], fill=1)
    draw.rectangle([0, h - t, w - 1, h - 1], fill=1)
    draw.rectangle([0, 0, t - 1, h - 1], fill=1)
    draw.rectangle([w - t, 0, w - 1, h - 1], fill=1)
    return img


def bitmap_to_fingerprint_prline(
    img: Image.Image, origin_x_dots: int, top_y_dots_from_bottom: int
) -> list[str]:
    """Wandelt eine 1-Bit-Grafik zeilenweise in schnelle PRPOS + PRLINE Befehle um."""
    w, h = img.size
    pixels = img.load()
    if pixels is None:
        return []
    cmds: list[str] = ["DIR 1"]
    for py in range(h):
        printer_y = top_y_dots_from_bottom - py
        if printer_y < 0:
            break
        px = 0
        while px < w:
            if pixels[px, py]:
                start_x = px
                while px < w and pixels[px, py]:
                    px += 1
                run_len = px - start_x
                cmds.append(f"PRPOS {origin_x_dots + start_x},{printer_y}")
                cmds.append(f"PRLINE {run_len},1")
            else:
                px += 1
    return cmds


class NextikettV3App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.config: dict[str, Any] = self.load_config()
        self._header_logo: tk.PhotoImage | None = None
        self._window_icon: tk.PhotoImage | None = None

        self.items: list[CanvasItem] = []
        self.next_id: int = 1
        self.selected_id: int | None = None
        self.undo_stack: list[list[CanvasItem]] = []
        self._drag_data: dict[str, Any] = {}
        self._inspector_updating = False
        self._tk_image_refs: list[tk.PhotoImage] = []

        app_cfg = self.config.get("app", {})
        self.root.title(f"{app_cfg.get('name', APP_TITLE)} {APP_VERSION} – nextfield")
        self._load_logos(
            str(app_cfg.get("icon", "logo_n.png")),
            str(app_cfg.get("window_icon", "logo_n_nextfield_circle_256x256.ico")),
        )

        labels = list(self.config["labels"].keys())
        self.label_var = tk.StringVar(value=labels[0])
        self.copies_var = tk.StringVar(value="1")
        self.zoom_factor: float = 1.0
        self.zoom_label_var = tk.StringVar(value="100 %")

        self._build_ui(APP_VERSION, labels)
        self._reset_standard_layout()

        self.root.bind("<Control-z>", lambda _e: self._undo())
        self.root.bind("<Delete>", self._on_delete_key)
        self.root.geometry("1160x700")
        self.root.minsize(1020, 620)

    def _load_logos(self, icon_name: str, ico_name: str) -> None:
        ico_file = resource_path(ico_name)
        if os.path.isfile(ico_file):
            try:
                self.root.iconbitmap(ico_file)
            except tk.TclError:
                pass
        png_file = resource_path(icon_name)
        if os.path.isfile(png_file):
            try:
                raw = tk.PhotoImage(file=png_file)
                self._window_icon = raw
                self.root.iconphoto(True, raw)
                factor = max(1, round(raw.height() / 28))
                self._header_logo = raw.subsample(factor, factor) if factor > 1 else raw
            except tk.TclError:
                pass

    def load_config(self) -> dict[str, Any]:
        path = config_path()
        if not os.path.exists(path):
            messagebox.showerror("Konfiguration fehlt", f"config.json nicht gefunden:\n{path}")
            sys.exit(1)
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _label_cfg(self) -> dict[str, Any]:
        return self.config["labels"][self.label_var.get()]

    def _printable_rect_mm(self) -> tuple[float, float, float, float]:
        """Liefert den nutzbaren Druckbereich (min_x, min_y, max_x, max_y) relativ zum Etikett."""
        cfg = self._label_cfg()
        lw = float(cfg["width_mm"])
        lh = float(cfg["height_mm"])
        ml = float(cfg["margin_left_mm"])
        mr = float(cfg["margin_right_mm"])
        mt = float(cfg["margin_top_mm"])
        mb = float(cfg["margin_bottom_mm"])
        return ml, mt, max(ml + 1.0, lw - mr), max(mt + 1.0, lh - mb)

    def _build_ui(self, version: str, labels: list[str]) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # --- TOP BAR ---
        top = ttk.Frame(self.root, padding=(12, 8))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(3, weight=1)

        if self._header_logo is not None:
            ttk.Label(top, image=self._header_logo).grid(row=0, column=0, padx=(0, 8))
        ttk.Label(top, text=f"nextikett {version}", font=("Segoe UI", 13, "bold")).grid(
            row=0, column=1, padx=(0, 18)
        )

        label_box = ttk.Combobox(
            top, textvariable=self.label_var, values=tuple(labels), state="readonly", width=30
        )
        label_box.grid(row=0, column=2, padx=(0, 14))
        label_box.bind("<<ComboboxSelected>>", lambda _e: self._on_label_changed())

        right_top = ttk.Frame(top)
        right_top.grid(row=0, column=3, sticky="e")

        ttk.Button(right_top, text="↩ Rückgängig", command=self._undo).pack(side="left", padx=4)
        ttk.Label(right_top, text="Kopien:").pack(side="left", padx=(10, 4))
        ttk.Spinbox(right_top, from_=1, to=99, textvariable=self.copies_var, width=4).pack(
            side="left", padx=(0, 12)
        )
        ttk.Button(right_top, text="Etikett drucken", command=self.print_label).pack(side="left")

        # --- 3-ZONEN ARBEITSBEREICH ---
        workspace = ttk.Frame(self.root, padding=(10, 4))
        workspace.grid(row=1, column=0, sticky="nsew")
        workspace.columnconfigure(1, weight=1)
        workspace.rowconfigure(0, weight=1)

        # 1. Links: Werkzeugleiste
        tools = ttk.LabelFrame(workspace, text="Werkzeuge", padding=8)
        tools.grid(row=0, column=0, sticky="ns", padx=(0, 8))

        btn_w = 20
        ttk.Button(tools, text="+ Textfeld", width=btn_w, command=self._add_text).pack(pady=3)
        ttk.Button(tools, text="+ Pfeil", width=btn_w, command=self._add_arrow).pack(pady=3)
        ttk.Button(tools, text="+ Stern", width=btn_w, command=self._add_star).pack(pady=3)
        ttk.Button(tools, text="+ Rahmen", width=btn_w, command=self._add_box).pack(pady=3)
        ttk.Button(tools, text="+ EAN-13", width=btn_w, command=self._open_ean13_dialog).pack(pady=3)
        ttk.Button(tools, text="+ PNG-Grafik", width=btn_w, command=self._import_png).pack(pady=3)
        ttk.Button(tools, text="+ Symbol", width=btn_w, command=self._open_symbol_picker).pack(pady=3)
        ttk.Separator(tools, orient="horizontal").pack(fill="x", pady=8)
        ttk.Button(tools, text="✨ Sterne füllen", width=btn_w, command=self._fill_random_stars).pack(
            pady=3
        )
        ttk.Button(tools, text="Sterne löschen", width=btn_w, command=self._clear_stars).pack(pady=3)
        ttk.Separator(tools, orient="horizontal").pack(fill="x", pady=8)
        ttk.Button(
            tools, text="↺ Standard-Layout", width=btn_w, command=self._reset_standard_layout
        ).pack(pady=3)
        ttk.Button(tools, text="Alles leeren", width=btn_w, command=self._clear_all).pack(pady=3)

        # 2. Mitte: Maßstabsgetreuer Canvas mit Zoom & Scrollbars
        canvas_frame = ttk.LabelFrame(workspace, text="Vorschau (Drag & Drop)", padding=8)
        canvas_frame.grid(row=0, column=1, sticky="nsew")
        canvas_frame.columnconfigure(0, weight=1)
        canvas_frame.rowconfigure(1, weight=1)

        zoom_bar = ttk.Frame(canvas_frame)
        zoom_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(zoom_bar, text="Zoom:").pack(side="left", padx=(0, 6))
        ttk.Button(zoom_bar, text="−", width=3, command=lambda: self._change_zoom(-0.25)).pack(
            side="left", padx=2
        )
        ttk.Label(zoom_bar, textvariable=self.zoom_label_var, width=6, anchor="center").pack(
            side="left", padx=2
        )
        ttk.Button(zoom_bar, text="+", width=3, command=lambda: self._change_zoom(0.25)).pack(
            side="left", padx=2
        )
        ttk.Button(zoom_bar, text="100 %", width=6, command=lambda: self._set_zoom(1.0)).pack(
            side="left", padx=(8, 0)
        )
        ttk.Label(
            zoom_bar, text="(Tipp: Strg + Mausrad)", foreground="#666666"
        ).pack(side="left", padx=(10, 0))

        self.canvas = tk.Canvas(canvas_frame, bg="#2B2F36", highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew")

        v_scroll = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.canvas.yview)
        v_scroll.grid(row=1, column=1, sticky="ns")
        h_scroll = ttk.Scrollbar(canvas_frame, orient="horizontal", command=self.canvas.xview)
        h_scroll.grid(row=2, column=0, sticky="ew")
        self.canvas.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        self.canvas.bind("<Configure>", lambda _e: self._redraw_canvas())
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.canvas.bind("<Control-MouseWheel>", self._on_mousewheel_zoom)

        # 3. Rechts: Kontext-Inspektor
        self.inspector_frame = ttk.LabelFrame(workspace, text="Eigenschaften", padding=10, width=295)
        self.inspector_frame.grid(row=0, column=2, sticky="ns", padx=(8, 0))
        self.inspector_frame.grid_propagate(False)
        self.inspector_frame.configure(width=295)
        self._build_inspector_empty()

        # --- FOOTER (Verbindung & Status) ---
        printer_cfg = self.config["printer"]
        footer = ttk.Frame(self.root, padding=(12, 6))
        footer.grid(row=2, column=0, sticky="ew")
        ttk.Label(footer, text="Drucker IP:", foreground="#555555").pack(side="left")
        self.ip_var = tk.StringVar(value=str(printer_cfg.get("ip", "10.154.10.1")))
        ttk.Entry(footer, textvariable=self.ip_var, width=15).pack(side="left", padx=(4, 10))
        ttk.Label(footer, text="Port:", foreground="#555555").pack(side="left")
        self.port_var = tk.StringVar(value=str(printer_cfg.get("port", 9100)))
        ttk.Entry(footer, textvariable=self.port_var, width=6).pack(side="left", padx=(4, 10))
        ttk.Button(footer, text="Verbindung prüfen", command=self.test_connection).pack(side="left")

        self.status_var = tk.StringVar(value="Bereit – Elemente anklicken und per Maus verschieben.")
        ttk.Label(
            self.root, textvariable=self.status_var, relief="sunken", anchor="w", padding=(8, 4)
        ).grid(row=3, column=0, sticky="ew")

    # --- UNDO & HELPERS ---
    def _push_undo(self) -> None:
        self.undo_stack.append(copy.deepcopy(self.items))
        if len(self.undo_stack) > 30:
            self.undo_stack.pop(0)

    def _undo(self) -> None:
        if not self.undo_stack:
            return
        self.items = self.undo_stack.pop()
        self.selected_id = None
        self._redraw_canvas()
        self._refresh_inspector()
        self.status_var.set("Letzte Änderung rückgängig gemacht.")

    def _get_item(self, item_id: int | None) -> CanvasItem | None:
        if item_id is None:
            return None
        return next((i for i in self.items if i.item_id == item_id), None)

    def _on_label_changed(self) -> None:
        self._reset_standard_layout()

    def _clear_all(self) -> None:
        self._push_undo()
        self.items.clear()
        self.selected_id = None
        self._redraw_canvas()
        self._refresh_inspector()

    def _clear_stars(self) -> None:
        self._push_undo()
        self.items = [i for i in self.items if i.kind != "star"]
        if self._get_item(self.selected_id) is None:
            self.selected_id = None
        self._redraw_canvas()
        self._refresh_inspector()

    def _reset_standard_layout(self) -> None:
        min_x, min_y, max_x, max_y = self._printable_rect_mm()
        usable_w = max(10.0, max_x - min_x)
        h = float(self._label_cfg()["height_mm"])
        w = float(self._label_cfg()["width_mm"])
        self._push_undo()
        self.items = []
        txt = "AKTION\nMarkt Lichtenau" if w > 60 else "-30%\nRABATT"
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="text",
            x_mm=min_x,
            y_mm=min_y,
            text=txt,
            font_key="Mittel" if w > 60 else "Klein",
            line_spacing_mm=float(self.config["printer"].get("line_spacing_mm", 0.5)),
            width_mm=usable_w,
        )
        item.text = self._wrap_text_to_width(item.text, item.font_key, item.width_mm)
        _, bh = self._item_bbox_mm(item)
        item.y_mm = max(min_y, min(max_y - bh, (h - bh) / 2.0))
        self.items.append(item)
        self.selected_id = item.item_id
        self._redraw_canvas()
        self._refresh_inspector()

    def _alloc_id(self) -> int:
        val = self.next_id
        self.next_id += 1
        return val

    # --- WRAP & BOUNDING BOX ---
    def _wrap_text_to_width(self, text: str, font_key: str, max_width_mm: float) -> str:
        """Zuverlaessiger Echtzeit-Wortumbruch fuer Klein, Mittel und Gross (max. 7 Zeilen)."""
        char_w = float(self.config["fonts"][font_key]["char_width_mm"])
        max_chars = max(1, int(math.floor(max(2.0, max_width_mm) / char_w)))
        out_lines: list[str] = []

        for raw_line in text.split("\n"):
            if len(out_lines) >= MAX_TEXT_LINES:
                break
            if raw_line == "":
                out_lines.append("")
                continue

            words = re.split(r"(\s+)", raw_line)
            current = ""
            for token in words:
                if len(out_lines) >= MAX_TEXT_LINES:
                    break
                if current == "" and token.isspace():
                    continue
                if len(current + token) <= max_chars:
                    current += token
                else:
                    if current:
                        out_lines.append(current.rstrip(" "))
                        if len(out_lines) >= MAX_TEXT_LINES:
                            current = ""
                            break
                        current = "" if token.isspace() else token
                    else:
                        part = token
                        while len(part) > max_chars and len(out_lines) < MAX_TEXT_LINES:
                            out_lines.append(part[:max_chars])
                            part = part[max_chars:]
                        current = part
            if current and len(out_lines) < MAX_TEXT_LINES:
                out_lines.append(current)

        return "\n".join(out_lines[:MAX_TEXT_LINES])

    def _item_bbox_mm(self, item: CanvasItem) -> tuple[float, float]:
        if item.kind == "text":
            font_cfg = self.config["fonts"][item.font_key]
            lines = item.text.split("\n") if item.text else [""]
            line_h = float(font_cfg["line_height_mm"])
            h_mm = len(lines) * line_h + max(0, len(lines) - 1) * item.line_spacing_mm
            return item.width_mm, max(3.5, h_mm)
        if item.kind in ("arrow", "star"):
            return item.size_mm, item.size_mm
        return item.width_mm, item.height_mm

    def _text_overflows(self, item: CanvasItem) -> bool:
        """Prueft, ob Text die eingestellte Textfeld-Breite oder den Etikettenrand ueberschreitet."""
        if item.kind != "text":
            return False
        font_cfg = self.config["fonts"][item.font_key]
        char_w = float(font_cfg["char_width_mm"])
        lines = item.text.split("\n") if item.text else [""]
        max_line_w = max(len(l) for l in lines) * char_w
        _, _, max_x, max_y = self._printable_rect_mm()
        _, bh = self._item_bbox_mm(item)
        return (
            max_line_w > item.width_mm + 0.5
            or item.x_mm + item.width_mm > max_x + 0.2
            or item.y_mm + bh > max_y + 0.2
        )

    # --- OBJEKTE HINZUFÜGEN ---
    def _add_text(self) -> None:
        min_x, min_y, max_x, _ = self._printable_rect_mm()
        self._push_undo()
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="text",
            x_mm=min_x,
            y_mm=min_y,
            text="Neuer Text",
            font_key="Mittel",
            line_spacing_mm=float(self.config["printer"].get("line_spacing_mm", 0.5)),
            width_mm=max(12.0, max_x - min_x),
        )
        self.items.append(item)
        self.selected_id = item.item_id
        self._redraw_canvas()
        self._refresh_inspector()

    def _add_arrow(self) -> None:
        cfg = self._label_cfg()
        self._push_undo()
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="arrow",
            x_mm=float(cfg["width_mm"]) / 2.0 - 4.0,
            y_mm=float(cfg["height_mm"]) / 2.0 - 4.0,
            direction="RIGHT",
            size_mm=8.0,
        )
        self.items.append(item)
        self.selected_id = item.item_id
        self._redraw_canvas()
        self._refresh_inspector()

    def _add_star(self) -> None:
        cfg = self._label_cfg()
        self._push_undo()
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="star",
            x_mm=float(cfg["width_mm"]) / 2.0 - 3.0,
            y_mm=float(cfg["height_mm"]) / 2.0 - 3.0,
            size_mm=6.0,
            star_style="4-Zack",
        )
        self.items.append(item)
        self.selected_id = item.item_id
        self._redraw_canvas()
        self._refresh_inspector()

    def _add_box(self) -> None:
        min_x, min_y, max_x, max_y = self._printable_rect_mm()
        self._push_undo()
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="box",
            x_mm=min_x,
            y_mm=min_y,
            width_mm=max(8.0, max_x - min_x),
            height_mm=max(6.0, max_y - min_y),
            thickness_dots=3,
        )
        self.items.insert(0, item)
        self.selected_id = item.item_id
        self._redraw_canvas()
        self._refresh_inspector()

    def _open_ean13_dialog(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("EAN-13 Barcode-Generator")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        frame = ttk.Frame(win, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="EAN-13 (12 oder 13 Ziffern):").pack(anchor="w")
        ean_var = tk.StringVar(value="2000090001428")
        entry = ttk.Entry(frame, textvariable=ean_var, width=28, font=("Consolas", 11))
        entry.pack(fill="x", pady=(4, 10))
        entry.focus_set()

        ttk.Label(frame, text="Breite auf Etikett (mm):").pack(anchor="w")
        w_var = tk.StringVar(value="34")
        ttk.Spinbox(frame, from_=20, to=75, increment=1, textvariable=w_var, width=8).pack(
            anchor="w", pady=(4, 12)
        )

        def build_barcode() -> tuple[str, Image.Image] | None:
            try:
                code = normalize_ean13(ean_var.get())
                img = render_ean13_image(code, module_px=4, bar_height_px=110)
                return code, img
            except ValueError as exc:
                messagebox.showerror("Ungültiger EAN-13", str(exc), parent=win)
                return None

        def do_save() -> None:
            res = build_barcode()
            if not res:
                return
            code, img = res
            path = filedialog.asksaveasfilename(
                parent=win,
                title="EAN-13 speichern unter…",
                defaultextension=".png",
                initialfile=f"ean13_{code}.png",
                filetypes=[("PNG-Bild", "*.png")],
            )
            if not path:
                return
            export_img = img.point(lambda v: 0 if v else 255, mode="L")
            export_img.save(path, format="PNG")
            self.status_var.set(f"EAN-13 gespeichert: {os.path.basename(path)}")

        def do_insert() -> None:
            res = build_barcode()
            if not res:
                return
            code, img = res
            try:
                width_mm = max(20.0, float(w_var.get().replace(",", ".")))
            except ValueError:
                width_mm = 34.0
            aspect = img.height / img.width
            height_mm = round(width_mm * aspect, 1)
            min_x, min_y, _, _ = self._printable_rect_mm()
            self._push_undo()
            item = CanvasItem(
                item_id=self._alloc_id(),
                kind="image",
                x_mm=min_x,
                y_mm=min_y,
                width_mm=width_mm,
                height_mm=height_mm,
                meta={"bitmap": img, "label": f"EAN-13 {code}", "aspect": aspect},
            )
            self.items.append(item)
            self.selected_id = item.item_id
            self._redraw_canvas()
            self._refresh_inspector()
            self.status_var.set(f"EAN-13 {code} in Vorschau eingefügt.")
            win.destroy()

        btn_row = ttk.Frame(frame)
        btn_row.pack(fill="x")
        ttk.Button(btn_row, text="Speichern unter…", command=do_save).pack(side="left", padx=(0, 8))
        ttk.Button(btn_row, text="In Vorschau einfügen", command=do_insert).pack(side="left")

    def _import_png(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="PNG-Grafik importieren",
            filetypes=[("PNG-Bilder", "*.png"), ("Alle Bilder", "*.png *.jpg *.jpeg *.bmp")],
        )
        if not path:
            return

        try:
            raw = Image.open(path).convert("RGBA")
            white_bg = Image.new("RGBA", raw.size, (255, 255, 255, 255))
            composited = Image.alpha_composite(white_bg, raw).convert("L")
            bmp = composited.point(lambda v: 1 if v < 160 else 0, mode="1")
        except Exception as exc:
            messagebox.showerror("Import-Fehler", f"Grafik konnte nicht geladen werden:\n{exc}")
            return

        min_x, min_y, max_x, max_y = self._printable_rect_mm()
        max_w = max(10.0, max_x - min_x)
        max_h = max(8.0, max_y - min_y)
        aspect = bmp.height / max(1, bmp.width)

        width_mm = min(24.0, max_w)
        height_mm = width_mm * aspect
        if height_mm > min(24.0, max_h):
            height_mm = min(24.0, max_h)
            width_mm = height_mm / max(0.01, aspect)

        self._push_undo()
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="image",
            x_mm=min_x,
            y_mm=min_y,
            width_mm=round(width_mm, 1),
            height_mm=round(height_mm, 1),
            meta={
                "bitmap": bmp,
                "label": os.path.basename(path),
                "aspect": aspect,
            },
        )
        self.items.append(item)
        self.selected_id = item.item_id
        self._redraw_canvas()
        self._refresh_inspector()
        self.status_var.set(f"Grafik importiert: {os.path.basename(path)}")

    def _open_symbol_picker(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Symbol wählen")
        win.resizable(False, False)
        win.transient(self.root)
        win.grab_set()

        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Symbol anklicken zum Einfügen:", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, columnspan=4, sticky="w", pady=(0, 8)
        )

        def insert_symbol(key: str, label: str) -> None:
            bmp = render_symbol_bitmap(key, px=128)
            min_x, min_y, _, _ = self._printable_rect_mm()
            self._push_undo()
            item = CanvasItem(
                item_id=self._alloc_id(),
                kind="image",
                x_mm=min_x + 2.0,
                y_mm=min_y + 2.0,
                width_mm=8.0,
                height_mm=8.0,
                meta={"bitmap": bmp, "label": f"Symbol: {label}", "aspect": 1.0},
            )
            self.items.append(item)
            self.selected_id = item.item_id
            self._redraw_canvas()
            self._refresh_inspector()
            self.status_var.set(f"Symbol eingefügt: {label}")
            win.destroy()

        cols = 4
        for idx, (key, glyph, label) in enumerate(SYMBOL_DEFS):
            r = 1 + idx // cols
            col = idx % cols
            btn = tk.Button(
                frame,
                text=f"{glyph}\n{label}",
                width=11,
                height=3,
                font=("Segoe UI Symbol", 10),
                relief="groove",
                command=lambda k=key, lbl=label: insert_symbol(k, lbl),
            )
            btn.grid(row=r, column=col, padx=3, pady=3)

    def _fill_random_stars(self) -> None:
        """Bestueckt nur den freien Raum ausserhalb bestehender Text-/Pfeil-Schutzboxen."""
        min_x, min_y, max_x, max_y = self._printable_rect_mm()
        self._push_undo()
        self.items = [i for i in self.items if not i.is_auto_star]

        def collides(nx: float, ny: float, sz: float, pad: float = 1.8) -> bool:
            for other in self.items:
                if other.kind == "box":
                    continue
                if other.kind == "text":
                    font_cfg = self.config["fonts"][other.font_key]
                    lines = other.text.split("\n") if other.text else [""]
                    ow = min(
                        other.width_mm,
                        max(len(l) for l in lines) * float(font_cfg["char_width_mm"]) + 1.5,
                    )
                    _, oh = self._item_bbox_mm(other)
                else:
                    ow, oh = self._item_bbox_mm(other)
                if not (
                    nx + sz + pad < other.x_mm
                    or nx > other.x_mm + ow + pad
                    or ny + sz + pad < other.y_mm
                    or ny > other.y_mm + oh + pad
                ):
                    return True
            return False

        placed = 0
        styles = ("4-Zack", "6-Zack", "Vollstern")
        for _ in range(320):
            if placed >= 18:
                break
            sz = random.uniform(2.5, 5.5)
            nx = random.uniform(min_x, max(min_x, max_x - sz))
            ny = random.uniform(min_y, max(min_y, max_y - sz))
            if not collides(nx, ny, sz):
                self.items.append(
                    CanvasItem(
                        item_id=self._alloc_id(),
                        kind="star",
                        x_mm=nx,
                        y_mm=ny,
                        size_mm=round(sz, 1),
                        star_style=random.choice(styles),
                        is_auto_star=True,
                    )
                )
                placed += 1

        self._redraw_canvas()
        self.status_var.set(f"{placed} Sterne im freien Bereich platziert (Klick mischt neu).")

    # --- ZOOM, CANVAS ZEICHNEN & DRAG ---
    def _change_zoom(self, delta: float) -> None:
        self._set_zoom(self.zoom_factor + delta)

    def _set_zoom(self, factor: float) -> None:
        self.zoom_factor = max(0.5, min(3.0, round(factor, 2)))
        self.zoom_label_var.set(f"{int(round(self.zoom_factor * 100))} %")
        self._redraw_canvas()

    def _on_mousewheel_zoom(self, event: tk.Event[Any]) -> None:
        step = 0.25 if event.delta > 0 else -0.25
        self._change_zoom(step)

    def _canvas_origin_and_scale(self) -> tuple[float, float, float]:
        cfg = self._label_cfg()
        lw = float(cfg["width_mm"])
        lh = float(cfg["height_mm"])
        cw = max(200, self.canvas.winfo_width() - 40)
        ch = max(150, self.canvas.winfo_height() - 40)
        base_scale = min(cw / lw, ch / lh, 11.0)
        scale = base_scale * self.zoom_factor
        content_w = lw * scale + 40
        content_h = lh * scale + 40
        area_w = max(self.canvas.winfo_width(), content_w)
        area_h = max(self.canvas.winfo_height(), content_h)
        ox = (area_w - lw * scale) / 2.0
        oy = (area_h - lh * scale) / 2.0
        return ox, oy, scale

    def _redraw_canvas(self) -> None:
        self.canvas.delete("all")
        self._tk_image_refs.clear()
        cfg = self._label_cfg()
        lw, lh = float(cfg["width_mm"]), float(cfg["height_mm"])
        min_x, min_y, max_x, max_y = self._printable_rect_mm()
        ox, oy, sc = self._canvas_origin_and_scale()

        # Etiketten-Hintergrund + Schatten
        self.canvas.create_rectangle(
            ox + 4, oy + 4, ox + lw * sc + 4, oy + lh * sc + 4, fill="#191C20", outline=""
        )
        self.canvas.create_rectangle(
            ox, oy, ox + lw * sc, oy + lh * sc, fill="#FFFFFF", outline="#B0B7C0", width=1.5
        )
        # Gestrichelte Randzone (Druckbereich relativ zum Etikett)
        self.canvas.create_rectangle(
            ox + min_x * sc,
            oy + min_y * sc,
            ox + max_x * sc,
            oy + max_y * sc,
            outline="#74B9BE",
            dash=(4, 4),
        )

        ordered_items = [i for i in self.items if i.kind == "box"] + [
            i for i in self.items if i.kind != "box"
        ]

        for item in ordered_items:
            x1 = ox + item.x_mm * sc
            y1 = oy + item.y_mm * sc
            bw_mm, bh_mm = self._item_bbox_mm(item)
            x2 = x1 + bw_mm * sc
            y2 = y1 + bh_mm * sc
            is_sel = item.item_id == self.selected_id

            if item.kind == "box":
                self.canvas.create_rectangle(
                    x1, y1, x2, y2, outline="#000000", width=max(1, round(item.thickness_dots * 0.6))
                )
            elif item.kind == "text":
                font_cfg = self.config["fonts"][item.font_key]
                line_h_mm = float(font_cfg["line_height_mm"])
                font_px = max(8, round(line_h_mm * sc * PREVIEW_FONT_HEIGHT_FACTOR))
                font_spec = ("Arial", -font_px, "bold" if item.font_key == "Gross" else "normal")
                lines = item.text.split("\n")
                line_step = (line_h_mm + item.line_spacing_mm) * sc
                overflow = self._text_overflows(item)
                fill_col = "#C62828" if overflow else "#000000"

                if overflow or is_sel:
                    self.canvas.create_rectangle(
                        x1 - 1,
                        y1 - 1,
                        x2 + 1,
                        y2 + 1,
                        outline="#D93025" if overflow else "#008996",
                        dash=(3, 2),
                        width=1.5,
                    )

                for idx, line in enumerate(lines):
                    ly = y1 + idx * line_step
                    if item.align == "left":
                        self.canvas.create_text(
                            x1, ly, text=line, anchor="nw", justify="left", font=font_spec, fill=fill_col
                        )
                    elif item.align == "center":
                        self.canvas.create_text(
                            (x1 + x2) / 2.0,
                            ly,
                            text=line,
                            anchor="n",
                            justify="center",
                            font=font_spec,
                            fill=fill_col,
                        )
                    else:
                        self.canvas.create_text(
                            x2, ly, text=line, anchor="ne", justify="right", font=font_spec, fill=fill_col
                        )
            elif item.kind in ("arrow", "star"):
                bmp = draw_shape_bitmap(item, sc)
                rgba = Image.new("RGBA", bmp.size, (0, 0, 0, 0))
                black = Image.new("RGBA", bmp.size, (0, 0, 0, 255))
                rgba.paste(black, (0, 0), bmp.point(lambda v: 255 if v else 0, mode="L"))
                photo = self._pil_to_photoimage(rgba)
                self._tk_image_refs.append(photo)
                self.canvas.create_image(x1, y1, anchor="nw", image=photo)
            elif item.kind == "image" and "bitmap" in item.meta:
                src_bmp: Image.Image = item.meta["bitmap"]
                pw = max(8, round(bw_mm * sc))
                ph = max(8, round(bh_mm * sc))
                resized = src_bmp.resize((pw, ph), resample=Image.NEAREST)
                rgba = Image.new("RGBA", resized.size, (0, 0, 0, 0))
                black = Image.new("RGBA", resized.size, (0, 0, 0, 255))
                rgba.paste(black, (0, 0), resized.point(lambda v: 255 if v else 0, mode="L"))
                photo = self._pil_to_photoimage(rgba)
                self._tk_image_refs.append(photo)
                self.canvas.create_image(x1, y1, anchor="nw", image=photo)

            if is_sel and item.kind != "text":
                self.canvas.create_rectangle(
                    x1 - 2, y1 - 2, x2 + 2, y2 + 2, outline="#008996", dash=(3, 2), width=1.5
                )

        total_w = max(self.canvas.winfo_width(), lw * sc + 40)
        total_h = max(self.canvas.winfo_height(), lh * sc + 40)
        self.canvas.configure(scrollregion=(0, 0, total_w, total_h))

    def _pil_to_photoimage(self, rgba_img: Image.Image) -> tk.PhotoImage:
        """Erzeugt ein Tkinter-PhotoImage aus Pillow RGBA ohne externe ImageTk-Abhaengigkeit."""
        buf = io.BytesIO()
        rgba_img.save(buf, format="PNG")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))

    def _hit_test(self, cx: float, cy: float) -> CanvasItem | None:
        ox, oy, sc = self._canvas_origin_and_scale()
        for item in reversed(self.items):
            if item.kind == "box":
                continue
            x1 = ox + item.x_mm * sc
            y1 = oy + item.y_mm * sc
            bw, bh = self._item_bbox_mm(item)
            if x1 - 4 <= cx <= x1 + bw * sc + 4 and y1 - 4 <= cy <= y1 + bh * sc + 4:
                return item

        edge_tol = 6.0
        for item in reversed(self.items):
            if item.kind != "box":
                continue
            x1 = ox + item.x_mm * sc
            y1 = oy + item.y_mm * sc
            bw, bh = self._item_bbox_mm(item)
            x2 = x1 + bw * sc
            y2 = y1 + bh * sc
            in_outer = x1 - edge_tol <= cx <= x2 + edge_tol and y1 - edge_tol <= cy <= y2 + edge_tol
            near_h_edge = abs(cy - y1) <= edge_tol or abs(cy - y2) <= edge_tol
            near_v_edge = abs(cx - x1) <= edge_tol or abs(cx - x2) <= edge_tol
            if in_outer and (near_h_edge or near_v_edge):
                return item
        return None

    def _on_canvas_click(self, event: tk.Event[Any]) -> None:
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        hit = self._hit_test(cx, cy)
        self.selected_id = hit.item_id if hit else None
        if hit:
            self._push_undo()
            self._drag_data = {
                "id": hit.item_id,
                "start_x": cx,
                "start_y": cy,
                "orig_x_mm": hit.x_mm,
                "orig_y_mm": hit.y_mm,
            }
        else:
            self._drag_data = {}
        self._redraw_canvas()
        self._refresh_inspector()

    def _on_canvas_drag(self, event: tk.Event[Any]) -> None:
        item = self._get_item(self._drag_data.get("id"))
        if not item:
            return
        _, _, sc = self._canvas_origin_and_scale()
        cx = self.canvas.canvasx(event.x)
        cy = self.canvas.canvasy(event.y)
        dx_mm = (cx - self._drag_data["start_x"]) / sc
        dy_mm = (cy - self._drag_data["start_y"]) / sc
        cfg = self._label_cfg()
        bw, bh = self._item_bbox_mm(item)
        item.x_mm = max(
            0.0,
            min(
                float(cfg["width_mm"]) - min(bw, float(cfg["width_mm"])),
                self._drag_data["orig_x_mm"] + dx_mm,
            ),
        )
        item.y_mm = max(
            0.0,
            min(
                float(cfg["height_mm"]) - min(bh, float(cfg["height_mm"])),
                self._drag_data["orig_y_mm"] + dy_mm,
            ),
        )
        self._redraw_canvas()

    def _on_canvas_release(self, _event: tk.Event[Any]) -> None:
        self._drag_data = {}

    def _on_delete_key(self, event: tk.Event[Any]) -> None:
        if isinstance(event.widget, (tk.Entry, tk.Text, ttk.Entry, ttk.Spinbox)):
            return
        if self.selected_id is not None:
            self._delete_selected()

    def _delete_selected(self) -> None:
        if self.selected_id is None:
            return
        self._push_undo()
        self.items = [i for i in self.items if i.item_id != self.selected_id]
        self.selected_id = None
        self._redraw_canvas()
        self._refresh_inspector()

    # --- RECHTER KONTEXT-INSPEKTOR ---
    def _clear_inspector(self) -> None:
        for w in self.inspector_frame.winfo_children():
            w.destroy()

    def _build_inspector_empty(self) -> None:
        self._clear_inspector()
        cfg = self._label_cfg()
        min_x, min_y, max_x, max_y = self._printable_rect_mm()
        ttk.Label(
            self.inspector_frame,
            text=(
                f"Etikett:\n{self.label_var.get()}\n\n"
                f"Größe: {cfg['width_mm']:.0f} × {cfg['height_mm']:.0f} mm\n"
                f"Druckbereich: {max_x - min_x:.0f} × {max_y - min_y:.0f} mm\n"
                f"Objekte: {len(self.items)}\n\n"
                "Klicke ein Element an, um\nText, Richtung oder Größe\nanzupassen.\n\n"
                "Tipp: Rahmen lassen sich\nüber ihre Außenlinie greifen."
            ),
            foreground="#555555",
            justify="left",
        ).pack(anchor="w")

    def _refresh_inspector(self) -> None:
        item = self._get_item(self.selected_id)
        if not item:
            self._build_inspector_empty()
            return

        self._clear_inspector()
        self._inspector_updating = True

        if item.kind == "text":
            ttk.Label(
                self.inspector_frame, text="Text (max. 7 Zeilen):", font=("Segoe UI", 9, "bold")
            ).pack(anchor="w")
            txt_w = tk.Text(
                self.inspector_frame,
                height=6,
                width=28,
                font=INSPECTOR_FONT_MAP.get(item.font_key, ("Consolas", 10, "normal")),
            )
            txt_w.pack(fill="x", pady=(3, 8))
            txt_w.insert("1.0", item.text)

            def on_text_edit(_e: Any = None) -> None:
                if self._inspector_updating:
                    return
                raw = txt_w.get("1.0", "end-1c")
                wrapped = self._wrap_text_to_width(raw, item.font_key, item.width_mm)
                item.text = wrapped
                if wrapped != raw:
                    pos = txt_w.index(tk.INSERT)
                    txt_w.delete("1.0", "end")
                    txt_w.insert("1.0", wrapped)
                    try:
                        txt_w.mark_set(tk.INSERT, pos)
                    except tk.TclError:
                        pass
                self._redraw_canvas()

            txt_w.bind("<KeyRelease>", on_text_edit)

            ttk.Label(self.inspector_frame, text="Schriftgröße:").pack(anchor="w")
            f_var = tk.StringVar(value=item.font_key)
            f_cb = ttk.Combobox(
                self.inspector_frame,
                textvariable=f_var,
                values=tuple(self.config["fonts"].keys()),
                state="readonly",
            )
            f_cb.pack(fill="x", pady=(2, 8))

            def on_font_change(_e: Any = None) -> None:
                item.font_key = f_var.get()
                txt_w.configure(
                    font=INSPECTOR_FONT_MAP.get(item.font_key, ("Consolas", 10, "normal"))
                )
                item.text = self._wrap_text_to_width(item.text, item.font_key, item.width_mm)
                self._inspector_updating = True
                txt_w.delete("1.0", "end")
                txt_w.insert("1.0", item.text)
                self._inspector_updating = False
                self._redraw_canvas()

            f_cb.bind("<<ComboboxSelected>>", on_font_change)

            ttk.Label(self.inspector_frame, text="Textfeld-Breite (mm):").pack(anchor="w")
            w_var = tk.DoubleVar(value=item.width_mm)
            ttk.Scale(
                self.inspector_frame,
                from_=12.0,
                to=float(self._label_cfg()["width_mm"]) - 4.0,
                variable=w_var,
                command=lambda v: (
                    setattr(item, "width_mm", float(v)),
                    on_text_edit(),
                ),
            ).pack(fill="x", pady=(2, 8))

            ttk.Label(self.inspector_frame, text="Zeilenabstand (mm):").pack(anchor="w")
            sp_var = tk.StringVar(value=f"{item.line_spacing_mm:.1f}")

            def on_spacing_change(_e: Any = None) -> None:
                try:
                    item.line_spacing_mm = float(sp_var.get().replace(",", "."))
                    self._redraw_canvas()
                except ValueError:
                    pass

            sp_spin = ttk.Spinbox(
                self.inspector_frame,
                from_=-2.0,
                to=8.0,
                increment=0.5,
                textvariable=sp_var,
                command=on_spacing_change,
            )
            sp_spin.bind("<KeyRelease>", on_spacing_change)
            sp_spin.pack(fill="x", pady=(2, 8))

            ttk.Label(self.inspector_frame, text="Ausrichtung:").pack(anchor="w")
            al_var = tk.StringVar(value=item.align)
            al_cb = ttk.Combobox(
                self.inspector_frame,
                textvariable=al_var,
                values=("left", "center", "right"),
                state="readonly",
            )
            al_cb.pack(fill="x", pady=(2, 10))
            al_cb.bind(
                "<<ComboboxSelected>>",
                lambda _e: (setattr(item, "align", al_var.get()), self._redraw_canvas()),
            )

        elif item.kind == "arrow":
            ttk.Label(
                self.inspector_frame, text="Vektor-Pfeil", font=("Segoe UI", 9, "bold")
            ).pack(anchor="w", pady=(0, 6))
            ttk.Label(self.inspector_frame, text="Richtung:").pack(anchor="w")
            d_var = tk.StringVar(value=item.direction)
            d_cb = ttk.Combobox(
                self.inspector_frame,
                textvariable=d_var,
                values=("UP", "DOWN", "LEFT", "RIGHT"),
                state="readonly",
            )
            d_cb.pack(fill="x", pady=(2, 10))
            d_cb.bind(
                "<<ComboboxSelected>>",
                lambda _e: (setattr(item, "direction", d_var.get()), self._redraw_canvas()),
            )

            ttk.Label(self.inspector_frame, text="Größe (mm):").pack(anchor="w")
            s_var = tk.DoubleVar(value=item.size_mm)
            ttk.Scale(
                self.inspector_frame,
                from_=3.0,
                to=22.0,
                variable=s_var,
                command=lambda v: (
                    setattr(item, "size_mm", round(float(v), 1)),
                    self._redraw_canvas(),
                ),
            ).pack(fill="x", pady=(2, 10))

        elif item.kind == "star":
            ttk.Label(
                self.inspector_frame, text="Stern-Grafik", font=("Segoe UI", 9, "bold")
            ).pack(anchor="w", pady=(0, 6))
            ttk.Label(self.inspector_frame, text="Form:").pack(anchor="w")
            st_var = tk.StringVar(value=item.star_style)
            st_cb = ttk.Combobox(
                self.inspector_frame,
                textvariable=st_var,
                values=("4-Zack", "6-Zack", "Vollstern"),
                state="readonly",
            )
            st_cb.pack(fill="x", pady=(2, 10))
            st_cb.bind(
                "<<ComboboxSelected>>",
                lambda _e: (setattr(item, "star_style", st_var.get()), self._redraw_canvas()),
            )

            ttk.Label(self.inspector_frame, text="Größe (mm):").pack(anchor="w")
            s_var = tk.DoubleVar(value=item.size_mm)
            ttk.Scale(
                self.inspector_frame,
                from_=2.0,
                to=16.0,
                variable=s_var,
                command=lambda v: (
                    setattr(item, "size_mm", round(float(v), 1)),
                    self._redraw_canvas(),
                ),
            ).pack(fill="x", pady=(2, 10))

        elif item.kind == "box":
            ttk.Label(self.inspector_frame, text="Rahmen", font=("Segoe UI", 9, "bold")).pack(
                anchor="w", pady=(0, 6)
            )
            ttk.Label(self.inspector_frame, text="Breite (mm):").pack(anchor="w")
            bw_var = tk.DoubleVar(value=item.width_mm)
            ttk.Scale(
                self.inspector_frame,
                from_=8.0,
                to=float(self._label_cfg()["width_mm"]),
                variable=bw_var,
                command=lambda v: (setattr(item, "width_mm", float(v)), self._redraw_canvas()),
            ).pack(fill="x", pady=(2, 8))
            ttk.Label(self.inspector_frame, text="Höhe (mm):").pack(anchor="w")
            bh_var = tk.DoubleVar(value=item.height_mm)
            ttk.Scale(
                self.inspector_frame,
                from_=6.0,
                to=float(self._label_cfg()["height_mm"]),
                variable=bh_var,
                command=lambda v: (setattr(item, "height_mm", float(v)), self._redraw_canvas()),
            ).pack(fill="x", pady=(2, 8))
            ttk.Label(self.inspector_frame, text="Linienstärke (Dots):").pack(anchor="w")
            t_var = tk.StringVar(value=str(item.thickness_dots))
            ttk.Spinbox(
                self.inspector_frame,
                from_=1,
                to=10,
                textvariable=t_var,
                command=lambda: (
                    setattr(item, "thickness_dots", max(1, int(float(t_var.get())))),
                    self._redraw_canvas(),
                ),
            ).pack(fill="x", pady=(2, 8))

        elif item.kind == "image":
            label_text = str(item.meta.get("label", "Grafik"))
            ttk.Label(
                self.inspector_frame, text="Grafik / Barcode", font=("Segoe UI", 9, "bold")
            ).pack(anchor="w", pady=(0, 4))
            ttk.Label(
                self.inspector_frame, text=label_text, foreground="#555555", wraplength=250
            ).pack(anchor="w", pady=(0, 8))

            src_bmp: Image.Image | None = item.meta.get("bitmap")
            aspect = float(
                item.meta.get("aspect", (src_bmp.height / src_bmp.width) if src_bmp else 1.0)
            )
            dim_var = tk.StringVar(value=f"{item.width_mm:.1f} × {item.height_mm:.1f} mm")

            ttk.Label(self.inspector_frame, text="Breite (mm, proportional):").pack(anchor="w")
            iw_var = tk.DoubleVar(value=item.width_mm)

            def on_img_width(v: str) -> None:
                nw = round(float(v), 1)
                item.width_mm = nw
                item.height_mm = round(nw * aspect, 1)
                dim_var.set(f"{item.width_mm:.1f} × {item.height_mm:.1f} mm")
                self._redraw_canvas()

            ttk.Scale(
                self.inspector_frame,
                from_=8.0,
                to=float(self._label_cfg()["width_mm"]),
                variable=iw_var,
                command=on_img_width,
            ).pack(fill="x", pady=(2, 6))
            ttk.Label(self.inspector_frame, textvariable=dim_var, foreground="#555555").pack(
                anchor="w", pady=(0, 8)
            )

        ttk.Separator(self.inspector_frame, orient="horizontal").pack(fill="x", pady=8)
        ttk.Button(
            self.inspector_frame, text="Element löschen (Entf)", command=self._delete_selected
        ).pack(fill="x")
        self._inspector_updating = False

    # --- DRUCKEN (INTERMEC FINGERPRINT) ---
    def build_fingerprint_payload(self) -> bytes:
        printer_cfg = self.config["printer"]
        dpi = int(printer_cfg.get("dpi", 203))
        dots_per_mm = dpi / 25.4
        replace_umlauts = bool(printer_cfg.get("replace_umlauts", True))
        encoding = str(printer_cfg.get("encoding", "ascii"))
        label_h_mm = float(self._label_cfg()["height_mm"])

        cmds: list[str] = ["CLL", "DIR 1"]

        for item in self.items:
            x_dots = mm_to_dots(item.x_mm, dpi)
            top_y_dots = mm_to_dots(label_h_mm - item.y_mm, dpi)

            if item.kind == "text":
                font_cfg = self.config["fonts"][item.font_key]
                line_h_mm = float(font_cfg["line_height_mm"])
                char_w_mm = float(font_cfg["char_width_mm"])
                cmds.append(f'FONT "{font_cfg["font_name"]}"')
                cmds.append(f'MAG {font_cfg["mag_x"]},{font_cfg["mag_y"]}')
                for idx, raw_line in enumerate(item.text.split("\n")[:MAX_TEXT_LINES]):
                    safe = normalize_text(raw_line, replace_umlauts=replace_umlauts)
                    line_y_mm = label_h_mm - (
                        item.y_mm + (idx + 1) * line_h_mm + idx * item.line_spacing_mm
                    )
                    line_w_mm = len(safe) * char_w_mm
                    if item.align == "center":
                        lx_mm = item.x_mm + max(0.0, (item.width_mm - line_w_mm) / 2.0)
                    elif item.align == "right":
                        lx_mm = item.x_mm + max(0.0, item.width_mm - line_w_mm)
                    else:
                        lx_mm = item.x_mm
                    cmds.append(
                        f"PRPOS {max(0, mm_to_dots(lx_mm, dpi))},{max(0, mm_to_dots(line_y_mm, dpi))}"
                    )
                    cmds.append(f'PT "{safe}"')

            elif item.kind in ("arrow", "star"):
                bmp = draw_shape_bitmap(item, dots_per_mm)
                cmds.extend(bitmap_to_fingerprint_prline(bmp, x_dots, top_y_dots))

            elif item.kind == "box":
                w_dots = mm_to_dots(item.width_mm, dpi)
                h_dots = mm_to_dots(item.height_mm, dpi)
                bmp = draw_box_bitmap(w_dots, h_dots, item.thickness_dots)
                cmds.extend(bitmap_to_fingerprint_prline(bmp, x_dots, top_y_dots))

            elif item.kind == "image" and "bitmap" in item.meta:
                src_bmp = item.meta["bitmap"]
                w_dots = max(8, mm_to_dots(item.width_mm, dpi))
                h_dots = max(8, mm_to_dots(item.height_mm, dpi))
                bmp = src_bmp.resize((w_dots, h_dots), resample=Image.NEAREST)
                cmds.extend(bitmap_to_fingerprint_prline(bmp, x_dots, top_y_dots))

        try:
            copies = max(1, int(float(self.copies_var.get())))
        except ValueError:
            copies = 1
        cmds.append(f"PRINTFEED {copies}")
        return ("\r\n".join(cmds) + "\r\n").encode(encoding, errors="replace")

    def test_connection(self) -> None:
        ip = self.ip_var.get().strip()
        port = int(self.port_var.get())
        timeout = float(self.config["printer"].get("timeout_seconds", 5))
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                pass
            self.status_var.set(f"OK: Drucker {ip}:{port} erreichbar.")
            messagebox.showinfo("Verbindung OK", f"Drucker {ip}:{port} antwortet.")
        except Exception as exc:
            self.status_var.set(f"Fehler: {exc}")
            messagebox.showerror("Verbindung fehlgeschlagen", str(exc))

    def print_label(self) -> None:
        try:
            payload = self.build_fingerprint_payload()
            ip = self.ip_var.get().strip()
            port = int(self.port_var.get())
            timeout = float(self.config["printer"].get("timeout_seconds", 5))
            with socket.create_connection((ip, port), timeout=timeout) as sock:
                sock.sendall(payload)
            self.status_var.set("Druckauftrag erfolgreich gesendet.")
        except Exception as exc:
            self.status_var.set(f"Druckfehler: {exc}")
            messagebox.showerror("Druckfehler", str(exc))


if __name__ == "__main__":
    set_windows_app_id()
    root = tk.Tk()
    NextikettV3App(root)
    root.mainloop()