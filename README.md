# nextikett

**nextikett** (`v0.3.1`) ist ein schlankes Desktop-Tool für Windows zur visuellen Gestaltung und direkten **Intermec Fingerprint**-Druckausgabe von Etiketten über TCP/IP. Entwickelt von **nextfield**.

---

## Features (`v0.3.1`)

* **Drag-&-Drop-Vorschau:** Maßstabsgetreuer Canvas mit gestricheltem Druckbereich, Live-Überlaufwarnung (rot) und direkter Objektbearbeitung im rechten Eigenschaften-Inspektor.
* **Vorschau-Zoom:** Stufenloser Zoom von **50 % bis 300 %** über Buttons oder `Strg + Mausrad` inkl. Scrollbars und exakter Drag-&-Drop-Positionierung.
* **Textfelder:** Bis zu 7 Zeilen, automatischer Wortumbruch, drei Schriftgrößen (`Klein`, `Mittel`, `Gross`), Zeilenabstand, Ausrichtung (`left`, `center`, `right`) und optionale Umlaut-Ersetzung (`ä → ae`, `ß → ss`).
* **EAN-13-Barcode-Generator:** Eingabe von 12 Ziffern (automatische Prüfziffer) oder 13 Ziffern (mit Prüfziffernprüfung), Export als PNG sowie direktes Einfügen in die Vorschau.
* **PNG-Grafik-Import:** Lädt PNG-Dateien (sowie JPG/BMP), wandelt sie automatisch in eine druckfähige 1-Bit-Grafik um und skaliert sie proportional.
* **Symbol-Picker:** 16 fertige Symbole (z. B. Herz, Haken, Warnung, Blitz, `%`, `€`, Schneeflocke, Krone) mit einem Klick einfügbar.
* **Formen:** Pfeile (`UP`, `DOWN`, `LEFT`, `RIGHT`), Sterne (`4-Zack`, `6-Zack`, `Vollstern`), Rahmen mit einstellbarer Linienstärke sowie eine Funktion **„Sterne füllen“**, die freien Raum automatisch außerhalb von Text- und Grafikboxen bestückt.
* **Direktdruck:** Erzeugt Fingerprint-Befehle (`CLL`, `DIR 1`, `FONT`, `MAG`, `PRPOS`, `PT`, `PRLINE`, `PRINTFEED`) und sendet sie direkt per Socket an den Drucker – inklusive Verbindungsprüfung und Kopienwahl.
* **Bedienung:** Rückgängig-Funktion (`Strg + Z`) und Element löschen (`Entf`).

---

## Voraussetzungen (für Ausführung aus dem Quellcode)

* Python 3.10 oder neuer
* [Pillow](https://python-pillow.org/) (`pip install pillow`)
* `tkinter` (bei Standard-Python unter Windows bereits enthalten)

---

## Installation & Start

### Variante A: Fertige `.exe` (Windows)
1. `nextikett_v0.3.1.exe` aus den GitHub-Releases herunterladen.
2. **`config.json`** in denselben Ordner wie die `.exe` legen.
3. `nextikett_v0.3.1.exe` starten.

### Variante B: Aus dem Quellcode
```powershell
pip install pillow
python nextikett.py