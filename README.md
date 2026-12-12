# nextikett

**nextfield** · *AI. Tech. Insights.*  
Eigenständiges Desktop-Tool zum direkten Bedrucken industrieller Etikettendrucker (**Intermec EasyCoder PM4i**) über **Intermec Fingerprint** und **Raw TCP/IP (Port 9100)** – entwickelt für restriktive Windows-11-Umgebungen ohne klassische Druckertreiber oder Terminal-Freigaben.

---

## Überblick & Funktionen (v0.2.3)

- **Direkte Netzwerk-Ansteuerung:** Sendet Fingerprint-Druckbefehle direkt über TCP/IP (`Port 9100`) an den Drucker (`203 DPI` fest hinterlegt) – unabhängig von lokalen Windows-Druckerwarteschlangen oder Citrix-Spoolern.
- **Zeilenweise Schriftgrößenwahl (`Klein`, `Mittel`, `Gross`):** Jede Textzeile (bis zu maximal 7 Zeilen) besitzt ein eigenes Dropdown, sodass Überschriften, Preise und Zusatzinfos frei auf einem Etikett kombiniert werden können.
- **Permanenter Echtzeit-Wortumbruch & 7-Zeilen-Limit:** Bricht während des Tippens automatisch an Wortgrenzen um, sobald eine Zeile die maximale Breite ihrer gewählten Schriftgröße erreicht, und begrenzt die Eingabe strikt auf maximal 7 Zeilen.
- **In der Größe verstellbare Vektor-Pfeile (`↑`, `↓`, `←`, `→`):** Über das Dropdown *Pfeilgroesse* (`Klein`, `Mittel`, `Gross`, `XL`) und die vier Richtungs-Buttons rechts neben dem Textfeld lassen sich skalierbare Pfeil-Tokens (`[PFEIL:HOCH:Mittel]`) einfügen, die vom Drucker als saubere Vektorgrafiken (`LINE dx,dy,w`) gerendert werden.
- **Einstellbarer Zeilenabstand (`mm`):** Über das Feld *Zeilenabstand (mm)* direkt in der Oberfläche (sowie als Standardwert `line_spacing_mm` in `config.json`) lässt sich der zusätzliche Abstand zwischen den Zeilen von `-2.0 mm` bis `+8.0 mm` feinjustieren; Höhenberechnung und vertikale Zentrierung passen sich automatisch an.
- **Vertikal mittige Textblock-Ausrichtung:** Bei *Regal-Etikett EH* und *Klebe-Etikett klein* wird der gesamte Textblock unabhängig von der Zeilenanzahl (1 bis 7 Zeilen) automatisch vertikal zentriert (entlang der horizontalen Mittelachse) und linksbündig platziert.
- **Automatische Umlaut-Normalisierung:** Wandelt deutsche Umlaute vor dem Versand in Drucker-sichere ASCII-Zeichenfolgen um (`ä → ae`, `ö → oe`, `ü → ue`, `ß → ss`).
- **Windows-11-Taskleisten-Integration & aufgeräumtes HUD:** Registriert eine feste `AppUserModelID` (*An Taskleiste anheften* verfügbar) und bündelt `IP`, `Port` und `Verbindung pruefen` kompakt in einer Fußzeile direkt über der Statusleiste.

---

## Verifizierte Etikettenprofile (`config.json`)

| Etikettentyp | Abmessungen | Ausrichtung & Praxis-Kapazität (203 DPI) |
| :--- | :--- | :--- |
| **Regal-Etikett EH** | `80 mm × 38 mm` | Vertikal mittig, linksbündig · `Gross`: ca. 14 Zeichen (max. 2–3 Zeilen) · `Mittel`: ca. 22 Zeichen (3–4 Zeilen) · `Klein`: ca. 33 Zeichen (bis zu 7 Zeilen) |
| **Klebe-Etikett klein** | `49 mm × 25 mm` | Vertikal mittig, linksbündig · `Gross`: max. 4 Zeichen (1 Zeile) · `Mittel`: ca. 8 Zeichen (max. 2 Zeilen) · `Klein`: ca. 15 Zeichen (bis zu 4 Zeilen) |

*(Hinweis: Die Unterstützung für 3-bahnige Hängeetiketten `78 × 82 mm` wurde in `v0.2.3` vorübergehend aus der Oberfläche entfernt und bleibt in der Projektdokumentation hinterlegt.)*

---

## Projektstruktur

```text
nextikett/
├── nextikett.py                          # Hauptanwendung (Tkinter GUI, Live-Auto-Wrap & Fingerprint-Client)
├── config.json                           # Externe Konfiguration (Netzwerk, 203 DPI, Zeilenabstand, Etiketten, Schriften & Pfeilgrößen)
├── logo_n.png                            # Header-Logo für die Benutzeroberfläche
├── logo_n_nextfield_circle_256x256.ico   # Multi-Resolution Windows-Anwendungs- und Fenster-Icon
├── README.md                             # Projektdokumentation
├── LICENSE                               # MIT-Lizenz
└── .gitignore                            # Ausschluss von Build- und Cache-Dateien (dist/, build/, *.spec)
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
pyinstaller --noconfirm --onefile --windowed --name "nextikett v0.2.3" --icon "logo_n_nextfield_circle_256x256.ico" --add-data "logo_n.png;." --add-data "logo_n_nextfield_circle_256x256.ico;." nextikett.py
```
Für den Einsatz auf dem Zielrechner werden anschließend lediglich `dist/nextikett v0.2.3.exe` und `config.json` im selben Verzeichnis benötigt.

---

## Lizenz & Projektkontext

Veröffentlicht unter der **MIT-Lizenz** · Entwickelt unter **nextfield** ([nextfield.de](https://www.nextfield.de) · [GitHub](https://github.com/nextfield)).