# nextikett

Eigenständige Windows-Desktop-Anwendung von **nextfield** (*AI. Tech. Insights.*) zur direkten Ansteuerung von **Intermec EasyCoder PM4i** Etikettendruckern über **Intermec Fingerprint** und Raw TCP/IP (Port 9100) – unabhängig von lokalen Windows-Druckertreibern oder eingeschränkten ERP-/Citrix-Druckdialogen.

Aktuelle Version: **`v0.3.0`**

---

## Funktionen (`v0.3.0`)

- **Grafischer 1:1-WYSIWYG-Canvas-Editor (3-Zonen-HUD):** Maßstabsgetreue Live-Vorschau inklusive sichtbarem Randbereich, Werkzeugleiste links und dynamischem Eigenschaften-Inspektor rechts.
- **Drag & Drop:** Textfelder, Pfeile, Sterne und Rahmen lassen sich frei mit der Maus platzieren, anpassen und per `Entf`-Taste entfernen.
- **Stufenlos skalierbare Formen (Pillow → `PRPOS`/`PRLINE`):** Pfeile (`UP`, `DOWN`, `LEFT`, `RIGHT`), Sterne (`4-Zack`, `6-Zack`, `Vollstern`) und Rahmen werden als scharfe 1-Bit-Grafik gerendert und in native Intermec-Fingerprint-Befehle übersetzt.
- **Automatisch „✨ Sterne füllen“:** Platziert auf Klick bis zu 18 unterschiedlich große Sterne ausschließlich im freien Bereich außerhalb der Text- und Pfeil-Schutzboxen (erneuter Klick mischt neu).
- **Zuverlässiger Echtzeit-Wortumbruch:** Automatischer Zeilenumbruch für `Klein`, `Mittel` und `Gross` (harte 7-Zeilen-Sperre) mit einstellbarem Zeilenabstand (`-2,0 mm` bis `+8,0 mm`).
- **Automatische Umlaut-Normalisierung:** Wandelt `ä/ö/ü/ß` vor dem Versand sicher in ASCII (`ae/oe/ue/ss`) um.
- **Rückgängig (`Strg+Z`):** Bis zu 30 Arbeitsschritte zurücknehmbar.
- **Windows-Integration:** Eigenes Taskleisten-Icon via `AppUserModelID` und Multi-Resolution-`.ico`.

---

## Unterstützte Etikettentypen

| Etikettentyp | Abmessungen | Standard-Rand |
| --- | --- | --- |
| **Regal-Etikett EH** | 80 × 38 mm | 4,0 mm rundum |
| **Klebe-Etikett klein** | 49 × 25 mm | 3,5 mm rundum |

---

## Drucker- & Netzwerk-Konfiguration

Die Standardwerte sind in der `config.json` hinterlegt (IP und Port lassen sich zusätzlich direkt in der Fußzeile der App anpassen):

- **Druckermodell:** Intermec EasyCoder PM4i (Fingerprint 8.74.0)
- **Standard-IP:** `10.154.10.1`
- **Port:** `9100` (Raw TCP/IP)
- **Auflösung:** `203 dpi` (fest in `config.json`)

---

## Installation & Build (Windows)

### Voraussetzungen
- Python 3.14 (oder kompatibles Python 3.x mit Tkinter)
- Abhängigkeiten:
  ```powershell
  python -m pip install pillow pyinstaller