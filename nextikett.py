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
from tkinter import messagebox, ttk
from typing import Any

from PIL import Image, ImageDraw

APP_TITLE = "nextikett"
APP_VERSION = "v0.3.0"
APP_USER_MODEL_ID = "nextfield.nextikett.desktop.v030"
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


@dataclass
class CanvasItem:
    item_id: int
    kind: str  # "text" | "arrow" | "star" | "box"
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
        version = str(app_cfg.get("version", APP_VERSION))
        self.root.title(f"{app_cfg.get('name', APP_TITLE)} {version} – nextfield")
        self._load_logos(
            str(app_cfg.get("icon", "logo_n.png")),
            str(app_cfg.get("window_icon", "logo_n_nextfield_circle_256x256.ico")),
        )

        labels = list(self.config["labels"].keys())
        self.label_var = tk.StringVar(value=labels[0])
        self.copies_var = tk.StringVar(value="1")

        self._build_ui(version, labels)
        self._reset_standard_layout()

        self.root.bind("<Control-z>", lambda _e: self._undo())
        self.root.bind("<Delete>", self._on_delete_key)
        self.root.geometry("1120x680")
        self.root.minsize(980, 600)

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

        ttk.Button(tools, text="+ Textfeld", width=16, command=self._add_text).pack(pady=3)
        ttk.Button(tools, text="+ Pfeil", width=16, command=self._add_arrow).pack(pady=3)
        ttk.Button(tools, text="+ Stern", width=16, command=self._add_star).pack(pady=3)
        ttk.Button(tools, text="+ Rahmen", width=16, command=self._add_box).pack(pady=3)
        ttk.Separator(tools, orient="horizontal").pack(fill="x", pady=8)
        ttk.Button(tools, text="✨ Sterne füllen", width=16, command=self._fill_random_stars).pack(
            pady=3
        )
        ttk.Button(tools, text="Sterne löschen", width=16, command=self._clear_stars).pack(pady=3)
        ttk.Separator(tools, orient="horizontal").pack(fill="x", pady=8)
        ttk.Button(tools, text="↺ Standard-Layout", width=16, command=self._reset_standard_layout).pack(
            pady=3
        )
        ttk.Button(tools, text="Alles leeren", width=16, command=self._clear_all).pack(pady=3)

        # 2. Mitte: Maßstabsgetreuer Canvas
        canvas_frame = ttk.LabelFrame(workspace, text="Vorschau (Drag & Drop)", padding=8)
        canvas_frame.grid(row=0, column=1, sticky="nsew")
        canvas_frame.columnconfigure(0, weight=1)
        canvas_frame.rowconfigure(0, weight=1)

        self.canvas = tk.Canvas(canvas_frame, bg="#2B2F36", highlightthickness=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _e: self._redraw_canvas())
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_release)

        # 3. Rechts: Kontext-Inspektor
        self.inspector_frame = ttk.LabelFrame(workspace, text="Eigenschaften", padding=10, width=280)
        self.inspector_frame.grid(row=0, column=2, sticky="ns", padx=(8, 0))
        self.inspector_frame.grid_propagate(False)
        self.inspector_frame.configure(width=285)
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
        cfg = self._label_cfg()
        margin_l = float(cfg["margin_left_mm"])
        h = float(cfg["height_mm"])
        w = float(cfg["width_mm"])
        usable_w = max(10.0, w - margin_l - float(cfg["margin_right_mm"]))
        self._push_undo()
        self.items = []
        txt = "AKTION\nMarkt Lichtenau" if w > 60 else "-30%\nRABATT"
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="text",
            x_mm=margin_l,
            y_mm=max(float(cfg["margin_top_mm"]), (h - 16.0) / 2.0),
            text=txt,
            font_key="Mittel" if w > 60 else "Klein",
            line_spacing_mm=float(self.config["printer"].get("line_spacing_mm", 0.5)),
            width_mm=usable_w,
        )
        item.text = self._wrap_text_to_width(item.text, item.font_key, item.width_mm)
        _, bh = self._item_bbox_mm(item)
        item.y_mm = max(float(cfg["margin_top_mm"]), (h - bh) / 2.0)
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
        """Zuverlässiger Echtzeit-Wortumbruch für Klein, Mittel und Gross (max. 7 Zeilen)."""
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
            max_len = max(len(l) for l in lines)
            w_mm = max(8.0, min(item.width_mm, max_len * float(font_cfg["char_width_mm"]) + 1.0))
            line_h = float(font_cfg["line_height_mm"])
            h_mm = len(lines) * line_h + max(0, len(lines) - 1) * item.line_spacing_mm
            return w_mm, max(3.5, h_mm)
        if item.kind in ("arrow", "star"):
            return item.size_mm, item.size_mm
        return item.width_mm, item.height_mm

    # --- OBJEKTE HINZUFÜGEN ---
    def _add_text(self) -> None:
        cfg = self._label_cfg()
        self._push_undo()
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="text",
            x_mm=float(cfg["margin_left_mm"]),
            y_mm=float(cfg["margin_top_mm"]),
            text="Neuer Text",
            font_key="Mittel",
            line_spacing_mm=float(self.config["printer"].get("line_spacing_mm", 0.5)),
            width_mm=float(cfg["width_mm"]) - float(cfg["margin_left_mm"]) - float(cfg["margin_right_mm"]),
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
        cfg = self._label_cfg()
        self._push_undo()
        ml = float(cfg["margin_left_mm"])
        mt = float(cfg["margin_top_mm"])
        item = CanvasItem(
            item_id=self._alloc_id(),
            kind="box",
            x_mm=ml,
            y_mm=mt,
            width_mm=float(cfg["width_mm"]) - ml - float(cfg["margin_right_mm"]),
            height_mm=float(cfg["height_mm"]) - mt - float(cfg["margin_bottom_mm"]),
            thickness_dots=3,
        )
        self.items.append(item)
        self.selected_id = item.item_id
        self._redraw_canvas()
        self._refresh_inspector()

    def _fill_random_stars(self) -> None:
        """Bestueckt nur den freien Raum ausserhalb bestehender Text-/Pfeil-Schutzboxen."""
        cfg = self._label_cfg()
        self._push_undo()
        self.items = [i for i in self.items if not i.is_auto_star]

        min_x = float(cfg["margin_left_mm"])
        max_x = float(cfg["width_mm"]) - float(cfg["margin_right_mm"])
        min_y = float(cfg["margin_top_mm"])
        max_y = float(cfg["height_mm"]) - float(cfg["margin_bottom_mm"])

        def collides(nx: float, ny: float, sz: float, pad: float = 1.6) -> bool:
            for other in self.items:
                if other.kind == "box":
                    continue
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

    # --- CANVAS ZEICHNEN & DRAG ---
    def _canvas_origin_and_scale(self) -> tuple[float, float, float]:
        cfg = self._label_cfg()
        lw = float(cfg["width_mm"])
        lh = float(cfg["height_mm"])
        cw = max(200, self.canvas.winfo_width() - 40)
        ch = max(150, self.canvas.winfo_height() - 40)
        scale = min(cw / lw, ch / lh, 11.0)
        ox = (self.canvas.winfo_width() - lw * scale) / 2.0
        oy = (self.canvas.winfo_height() - lh * scale) / 2.0
        return ox, oy, scale

    def _redraw_canvas(self) -> None:
        self.canvas.delete("all")
        self._tk_image_refs.clear()
        cfg = self._label_cfg()
        lw, lh = float(cfg["width_mm"]), float(cfg["height_mm"])
        ox, oy, sc = self._canvas_origin_and_scale()

        # Etiketten-Hintergrund + Schatten
        self.canvas.create_rectangle(
            ox + 4, oy + 4, ox + lw * sc + 4, oy + lh * sc + 4, fill="#191C20", outline=""
        )
        self.canvas.create_rectangle(
            ox, oy, ox + lw * sc, oy + lh * sc, fill="#FFFFFF", outline="#B0B7C0", width=1.5
        )
        # Gestrichelte Randzone
        ml, mr = float(cfg["margin_left_mm"]), float(cfg["margin_right_mm"])
        mt, mb = float(cfg["margin_top_mm"]), float(cfg["margin_bottom_mm"])
        self.canvas.create_rectangle(
            ox + ml * sc,
            oy + mt * sc,
            ox + (lw - mr) * sc,
            oy + (lh - mb) * sc,
            outline="#74B9BE",
            dash=(4, 4),
        )

        # Alle Objekte zeichnen
        for item in self.items:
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
                pt = max(7, round(float(font_cfg.get("preview_pt", 14)) * (sc / CANVAS_PX_PER_MM)))
                font_spec = ("Arial", pt, "bold" if item.font_key == "Gross" else "normal")
                lines = item.text.split("\n")
                line_step = (float(font_cfg["line_height_mm"]) + item.line_spacing_mm) * sc
                for idx, line in enumerate(lines):
                    ly = y1 + idx * line_step
                    if item.align == "left":
                        self.canvas.create_text(
                            x1, ly, text=line, anchor="nw", justify="left", font=font_spec, fill="#000000"
                        )
                    elif item.align == "center":
                        self.canvas.create_text(
                            (x1 + x2) / 2.0, ly, text=line, anchor="n", justify="center", font=font_spec, fill="#000000"
                        )
                    else:
                        self.canvas.create_text(
                            x2, ly, text=line, anchor="ne", justify="right", font=font_spec, fill="#000000"
                        )
            elif item.kind in ("arrow", "star"):
                bmp = draw_shape_bitmap(item, sc)
                rgba = Image.new("RGBA", bmp.size, (0, 0, 0, 0))
                black = Image.new("RGBA", bmp.size, (0, 0, 0, 255))
                rgba.paste(black, (0, 0), bmp.point(lambda v: 255 if v else 0, mode="L"))
                photo = self._pil_to_photoimage(rgba)
                self._tk_image_refs.append(photo)
                self.canvas.create_image(x1, y1, anchor="nw", image=photo)

            if is_sel:
                self.canvas.create_rectangle(
                    x1 - 2, y1 - 2, x2 + 2, y2 + 2, outline="#008996", dash=(3, 2), width=1.5
                )

    def _pil_to_photoimage(self, rgba_img: Image.Image) -> tk.PhotoImage:
        """Erzeugt ein Tkinter-PhotoImage aus Pillow RGBA ohne externe ImageTk-Abhaengigkeit."""
        buf = io.BytesIO()
        rgba_img.save(buf, format="PNG")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))

    def _hit_test(self, cx: float, cy: float) -> CanvasItem | None:
        ox, oy, sc = self._canvas_origin_and_scale()
        for item in reversed(self.items):
            x1 = ox + item.x_mm * sc
            y1 = oy + item.y_mm * sc
            bw, bh = self._item_bbox_mm(item)
            if x1 - 4 <= cx <= x1 + bw * sc + 4 and y1 - 4 <= cy <= y1 + bh * sc + 4:
                return item
        return None

    def _on_canvas_click(self, event: tk.Event[Any]) -> None:
        hit = self._hit_test(event.x, event.y)
        self.selected_id = hit.item_id if hit else None
        if hit:
            self._push_undo()
            self._drag_data = {
                "id": hit.item_id,
                "start_x": event.x,
                "start_y": event.y,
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
        dx_mm = (event.x - self._drag_data["start_x"]) / sc
        dy_mm = (event.y - self._drag_data["start_y"]) / sc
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
        ttk.Label(
            self.inspector_frame,
            text=(
                f"Etikett:\n{self.label_var.get()}\n\n"
                f"Größe: {cfg['width_mm']:.0f} × {cfg['height_mm']:.0f} mm\n"
                f"Objekte: {len(self.items)}\n\n"
                "Klicke ein Element an, um\nText, Richtung oder Größe\nanzupassen."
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
            txt_w = tk.Text(self.inspector_frame, height=6, width=28, font=("Consolas", 10))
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
                item.text = self._wrap_text_to_width(item.text, item.font_key, item.width_mm)
                self._inspector_updating = True
                txt_w.delete("1.0", "end")
                txt_w.insert("1.0", item.text)
                self._inspector_updating = False
                self._redraw_canvas()

            f_cb.bind("<<ComboboxSelected>>", on_font_change)

            ttk.Label(self.inspector_frame, text="Textfeld-Breite (mm):").pack(anchor="w")
            w_var = tk.DoubleVar(value=item.width_mm)
            w_scale = ttk.Scale(
                self.inspector_frame,
                from_=12.0,
                to=float(self._label_cfg()["width_mm"]) - 4.0,
                variable=w_var,
                command=lambda v: (
                    setattr(item, "width_mm", float(v)),
                    on_text_edit(),
                ),
            )
            w_scale.pack(fill="x", pady=(2, 8))

            ttk.Label(self.inspector_frame, text="Zeilenabstand (mm):").pack(anchor="w")
            sp_var = tk.StringVar(value=f"{item.line_spacing_mm:.1f}")
            sp_spin = ttk.Spinbox(
                self.inspector_frame,
                from_=-2.0,
                to=8.0,
                increment=0.5,
                textvariable=sp_var,
                command=lambda: (
                    setattr(item, "line_spacing_mm", float(sp_var.get().replace(",", "."))),
                    self._redraw_canvas(),
                ),
            )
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
            # Canvas y_mm=0 ist OBEN; Fingerprint y=0 ist UNTEN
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
                t = max(2, item.thickness_dots)
                bottom_y = max(0, top_y_dots - h_dots)
                cmds.append(f"PRPOS {x_dots},{bottom_y}")
                cmds.append(f"PRBOX {w_dots},{h_dots},{t}")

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