import json
import os
import socket
import sys
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any

APP_TITLE = "nextikett"
APP_VERSION = "v0.1.2"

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


class NextikettApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.config: dict[str, Any] = self.load_config()
        self._window_icon: tk.PhotoImage | None = None
        self._header_logo: tk.PhotoImage | None = None

        app_cfg: dict[str, Any] = self.config.get("app", {})
        version = str(app_cfg.get("version", APP_VERSION))
        self.root.title(f"{app_cfg.get('name', APP_TITLE)} {version} – nextfield")

        self._load_logos(str(app_cfg.get("icon", "logo_n.png")))
        self._build_ui(version)
        self._on_label_changed()
        self._fit_window()

    def _load_logos(self, icon_name: str) -> None:
        # Windows-Titelleisten- und Taskleisten-Icon (.ico)
        ico_file = resource_path("logo_n_nextfield_circle_256x256.ico")
        if os.path.isfile(ico_file):
            try:
                self.root.iconbitmap(ico_file)
            except tk.TclError:
                pass

        # PNG-Logo für Header und iconphoto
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
        req_w = max(620, self.root.winfo_reqwidth() + 24)
        req_h = self.root.winfo_reqheight() + 20
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()

        final_w = min(req_w, int(screen_w * 0.9))
        final_h = min(req_h, int(screen_h * 0.9))
        self.root.geometry(f"{final_w}x{final_h}")
        self.root.minsize(580, min(req_h, int(screen_h * 0.85)))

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
        main.rowconfigure(3, weight=1)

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

        # 1. Verbindung & Testparameter
        conn_frame = ttk.LabelFrame(main, text="Drucker & Testparameter", padding=10)
        conn_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        conn_frame.columnconfigure(1, weight=1)

        ttk.Label(conn_frame, text="IP:").grid(row=0, column=0, sticky="w")
        self.ip_var = tk.StringVar(value=str(printer_cfg.get("ip", "10.154.10.1")))
        ttk.Entry(conn_frame, textvariable=self.ip_var, width=16).grid(
            row=0, column=1, padx=(4, 12), sticky="ew"
        )

        ttk.Label(conn_frame, text="Port:").grid(row=0, column=2, sticky="w")
        self.port_var = tk.StringVar(value=str(printer_cfg.get("port", 9100)))
        ttk.Entry(conn_frame, textvariable=self.port_var, width=7).grid(
            row=0, column=3, padx=(4, 12), sticky="w"
        )

        ttk.Label(conn_frame, text="DPI:").grid(row=0, column=4, sticky="w")
        self.dpi_var = tk.StringVar(value=str(printer_cfg.get("dpi", 203)))
        dpi_box = ttk.Combobox(
            conn_frame,
            textvariable=self.dpi_var,
            values=("203", "300"),
            width=6,
            state="readonly",
        )
        dpi_box.grid(row=0, column=5, padx=(4, 0), sticky="w")
        dpi_box.bind("<<ComboboxSelected>>", lambda _e: self.update_preview())

        # 2. Etikett, Bahn & Schriftgröße
        opt_frame = ttk.LabelFrame(main, text="Etiketten-Einstellungen", padding=10)
        opt_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        opt_frame.columnconfigure(1, weight=1)

        ttk.Label(opt_frame, text="Etikettentyp:").grid(row=0, column=0, sticky="w")
        self.label_var = tk.StringVar(value=labels[0])
        label_box = ttk.Combobox(
            opt_frame,
            textvariable=self.label_var,
            values=tuple(labels),
            state="readonly",
        )
        label_box.grid(row=0, column=1, columnspan=5, padx=(6, 0), sticky="ew")
        label_box.bind("<<ComboboxSelected>>", lambda _e: self._on_label_changed())

        ttk.Label(opt_frame, text="Schriftgröße:").grid(
            row=1, column=0, sticky="w", pady=(8, 0)
        )
        self.font_var = tk.StringVar(
            value="Mittel" if "Mittel" in fonts else fonts[0]
        )
        font_box = ttk.Combobox(
            opt_frame,
            textvariable=self.font_var,
            values=tuple(fonts),
            width=11,
            state="readonly",
        )
        font_box.grid(row=1, column=1, padx=(6, 12), pady=(8, 0), sticky="w")
        font_box.bind("<<ComboboxSelected>>", lambda _e: self.update_preview())

        ttk.Label(opt_frame, text="Bahn (3er):").grid(
            row=1, column=2, sticky="w", pady=(8, 0)
        )
        self.lane_var = tk.StringVar(value=LANE_MODES[0])
        self.lane_box = ttk.Combobox(
            opt_frame,
            textvariable=self.lane_var,
            values=LANE_MODES,
            width=15,
            state="disabled",
        )
        self.lane_box.grid(row=1, column=3, padx=(6, 12), pady=(8, 0), sticky="w")
        self.lane_box.bind("<<ComboboxSelected>>", lambda _e: self.update_preview())

        ttk.Label(opt_frame, text="Kopien:").grid(
            row=1, column=4, sticky="w", pady=(8, 0)
        )
        self.copies_var = tk.StringVar(value="1")
        copies_spin = ttk.Spinbox(
            opt_frame, from_=1.0, to=99.0, increment=1.0, textvariable=self.copies_var, width=5
        )
        copies_spin.grid(row=1, column=5, padx=(6, 0), pady=(8, 0), sticky="w")
        copies_spin.bind("<KeyRelease>", lambda _e: self.update_preview())
        copies_spin.bind("<<Increment>>", lambda _e: self.update_preview())
        copies_spin.bind("<<Decrement>>", lambda _e: self.update_preview())

        # 3. Texteingabe
        text_frame = ttk.LabelFrame(main, text="Eigener Text (mehrzeilig möglich)", padding=10)
        text_frame.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
        text_frame.columnconfigure(0, weight=1)
        text_frame.rowconfigure(0, weight=1)

        self.text_input = tk.Text(text_frame, height=4, font=("Segoe UI", 10))
        self.text_input.grid(row=0, column=0, sticky="nsew")
        self.text_input.insert("1.0", "Sonderposten\nMarkt Lichtenau")
        self.text_input.bind("<KeyRelease>", lambda _e: self.update_preview())

        # 4. Fingerprint-Vorschau
        prev_frame = ttk.LabelFrame(main, text="Fingerprint-Befehlsvorschau", padding=8)
        prev_frame.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        prev_frame.columnconfigure(0, weight=1)

        self.preview_text = tk.Text(
            prev_frame, height=6, font=("Consolas", 8), state="disabled", bg="#F4F6F8"
        )
        self.preview_text.grid(row=0, column=0, sticky="ew")

        # 5. Aktionsbuttons
        btn_frame = ttk.Frame(main)
        btn_frame.grid(row=5, column=0, sticky="ew", pady=(0, 8))
        btn_frame.columnconfigure(2, weight=1)

        ttk.Button(
            btn_frame, text="Verbindung prüfen", command=self.test_connection
        ).grid(row=0, column=0, sticky="w")

        ttk.Button(
            btn_frame, text="Testetikett (Kalibrierung)", command=self.send_calibration_label
        ).grid(row=0, column=1, padx=(8, 0), sticky="w")

        ttk.Button(
            btn_frame, text="Etikett drucken", command=self.print_label
        ).grid(row=0, column=3, sticky="e")

        # 6. Statusleiste
        self.status_var = tk.StringVar(value="Bereit.")
        ttk.Label(
            main, textvariable=self.status_var, relief="sunken", anchor="w", padding=(6, 4)
        ).grid(row=6, column=0, sticky="ew")

    def _on_label_changed(self) -> None:
        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        lanes = int(label_cfg.get("lanes", 1))
        if lanes > 1:
            self.lane_box.configure(state="readonly")
        else:
            self.lane_box.configure(state="disabled")
        self.update_preview()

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

    def build_fingerprint_payload(self) -> bytes:
        dpi = int(self.dpi_var.get())
        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        font_cfg: dict[str, Any] = self.config["fonts"][self.font_var.get()]
        replace_umlauts = bool(self.config["printer"].get("replace_umlauts", True))
        encoding = str(self.config["printer"].get("encoding", "ascii"))

        height_dots = mm_to_dots(float(label_cfg["height_mm"]), dpi)
        top_margin_dots = mm_to_dots(float(label_cfg["margin_top_mm"]), dpi)
        min_y = mm_to_dots(float(label_cfg["margin_bottom_mm"]), dpi)
        line_step_dots = mm_to_dots(float(font_cfg["line_height_mm"]), dpi)

        lanes = int(label_cfg.get("lanes", 1))
        lane_width_mm = float(label_cfg.get("lane_width_mm", label_cfg["width_mm"]))
        margin_left_mm = float(label_cfg["margin_left_mm"])
        target_lanes = self._get_target_lane_indices(lanes)

        raw_lines = self.text_input.get("1.0", "end-1c").splitlines()
        if not raw_lines:
            raw_lines = [""]

        lines_cmd = [
            "CLL",
            f'FONT "{font_cfg["font_name"]}"',
            f'MAG {font_cfg["mag_x"]},{font_cfg["mag_y"]}',
        ]

        for lane_idx in target_lanes:
            x_mm = (lane_idx * lane_width_mm) + margin_left_mm
            x_dots = mm_to_dots(x_mm, dpi)
            current_y = height_dots - top_margin_dots - line_step_dots

            for line in raw_lines:
                if current_y < min_y:
                    break
                safe_line = normalize_text(line, replace_umlauts=replace_umlauts)
                lines_cmd.append(f"PRPOS {x_dots},{max(0, current_y)}")
                lines_cmd.append(f'PT "{safe_line}"')
                current_y -= line_step_dots

        copies = self._get_copies()
        lines_cmd.append(f"PRINTFEED {copies}")

        payload_str = "\r\n".join(lines_cmd) + "\r\n"
        return payload_str.encode(encoding, errors="replace")

    def update_preview(self) -> None:
        try:
            payload = self.build_fingerprint_payload().decode("ascii", errors="replace")
        except Exception as exc:
            payload = f"Vorschau-Fehler: {exc}"
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")
        self.preview_text.insert("1.0", payload.strip())
        self.preview_text.configure(state="disabled")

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
        self.status_var.set(f"Prüfe Verbindung zu {ip}:{port} ...")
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

    def send_calibration_label(self) -> None:
        dpi = int(self.dpi_var.get())
        label_cfg: dict[str, Any] = self.config["labels"][self.label_var.get()]
        x_dots = mm_to_dots(float(label_cfg["margin_left_mm"]), dpi)
        y_top = mm_to_dots(float(label_cfg["height_mm"]) - float(label_cfg["margin_top_mm"]) - 5.0, dpi)
        y_sub = max(10, y_top - mm_to_dots(6.0, dpi))

        test_text = normalize_text(
            f"nextikett {APP_VERSION} | {dpi}dpi | ae oe ue ss",
            replace_umlauts=True,
        )
        cmds = (
            "CLL\r\n"
            'FONT "Swiss 721 BT"\r\n'
            "MAG 1,1\r\n"
            f"PRPOS {x_dots},{y_top}\r\n"
            f'PT "{test_text}"\r\n'
            "MAG 2,2\r\n"
            f"PRPOS {x_dots},{y_sub}\r\n"
            'PT "TEST MAG 2x2"\r\n'
            "PRINTFEED 1\r\n"
        ).encode("ascii")

        try:
            self._send_bytes(cmds)
            self.status_var.set("Kalibrierungs-Etikett gesendet.")
        except Exception as exc:
            self.status_var.set(f"Sendefehler: {exc}")
            messagebox.showerror("Druckfehler", f"Testetikett konnte nicht gesendet werden:\n{exc}")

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