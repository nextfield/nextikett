# nextikett

**nextfield** · *AI. Tech. Insights.*  
Eigenständiges Desktop-Tool zum Drucken individueller Etikettentexte auf Industrie-Etikettendruckern über **Intermec Fingerprint** und **Raw TCP/IP (Port 9100)** – entwickelt für restriktive Windows-11-Umgebungen ohne klassische Druckertreiber oder Terminal-Freigaben.

---

## Überblick & Funktionen

- **Direkte Netzwerk-Ansteuerung:** Sendet Fingerprint-Druckbefehle direkt über TCP/IP (`Port 9100`) an den Drucker – unabhängig von lokalen Windows-Druckerwarteschlangen oder Citrix-Spoolern.
- **Drei konfigurierbare Etikettenprofile (`config.json`):**
  - **Typ 1 – Regal-Etikett EH:** `80 mm × 38 mm`
  - **Typ 2 – Rabatt-Etikett rot:** `49 mm × 25 mm`
  - **Typ 3 – Hängeetikett EH (3-bahnig):** `78 mm × 82 mm` (3 Bahnen à `26 mm` mit gezielter Auswahl von `Bahn 1 (Links)`, `Bahn 2 (Mitte)`, `Bahn 3 (Rechts)` oder `Alle 3 Bahnen`)
- **Automatische Umlaut-Normalisierung:** Wandelt deutsche Umlaute und Sonderzeichen vor dem Versand in Drucker-sichere ASCII-Zeichenfolgen um (`ä → ae`, `ö → oe`, `ü → ue`, `ß → ss`).
- **Flexible Schriftgrößen & Vorschau:** Auswahl zwischen hinterlegten Schriftprofilen (`Klein`, `Mittel`, `Gross`), Kopienanzahl, Verbindungstest, Kalibrierungsdruck und Echtzeit-Fingerprint-Vorschau.
- **Standalone Windows-Executable:** Paketierbar via PyInstaller (`--onefile --windowed`) inklusive externer `config.json` für schnelle Anpassungen vor Ort ohne Neukompilierung.

---

## Projektstruktur

```text
nextikett/
├── nextikett.py                          # Hauptanwendung (Tkinter GUI & Fingerprint-Client)
├── config.json                           # Externe Konfiguration (Netzwerk, DPI, Etiketten & Schriften)
├── logo_n.png                            # Header-Logo für die Benutzeroberfläche
├── logo_n_nextfield_circle_256x256.ico   # Windows-Anwendungs- und Fenster-Icon
├── README.md                             # Projektdokumentation
└── .gitignore                            # Ausschluss von Build- und Cache-Dateien
```

---

## Installation & Verwendung

### Start aus dem Quellcode (Python 3.11+)
```bash
python nextikett.py
```

### Eigenständige Windows-`.exe` bauen (PyInstaller)
```powershell
pip install pyinstaller
pyinstaller --noconfirm --onefile --windowed --name "nextikett" --icon "logo_n_nextfield_circle_256x256.ico" --add-data "logo_n.png;." --add-data "logo_n_nextfield_circle_256x256.ico;." nextikett.py
```
Für den Einsatz auf dem Zielrechner werden anschließend lediglich `dist/nextikett.exe` und `config.json` im selben Verzeichnis benötigt.

---

## Konfiguration (`config.json`)

Über `config.json` lassen sich Ziel-IP, Port, Druckkopf-Auflösung (`203` oder `300` DPI), Schriftgrößen sowie Abmessungen und Sicherheitsränder der drei Etikettentypen jederzeit ohne Änderung am Quellcode anpassen.

---

## Lizenz & Projektkontext

Entwickelt unter **nextfield** ([nextfield.de](https://www.nextfield.de) · [GitHub](https://github.com/nextfield)).