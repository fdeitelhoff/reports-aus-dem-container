# Reports aus dem Container

Begleitprojekt zur Linux-Magazin-Serie „Reports aus dem Container“. Jeder Teil liegt in einem eigenen Ordner und lässt sich über das gemeinsame Skript [`serie.py`](serie.py) im Projektstamm bauen, starten, prüfen und beenden. Alle Kunden, Personen, Verträge, Buchungen und Preise sind synthetisch.

| Teil | Artikel | Ordner | Port |
| --- | --- | --- | --- |
| 1 | Von der Buchung zum PDF | [`teil1/`](teil1/) | 5080 |
| 2 | Ein Dienst für mehrere Dokumente | [`teil2/`](teil2/README.md) | 5082 |

Die Anleitung zu Teil 2 steht vollständig in [teil2/README.md](teil2/README.md). Die folgenden Abschnitte beschreiben Teil 1 und die gemeinsame Bedienung.

## Repository herunterladen

Entweder mit Git klonen oder auf GitHub über „Code“ → „Download ZIP“ als Archiv laden und entpacken. Alle Befehle in diesem Projekt werden im Projektstamm ausgeführt, also in dem Ordner, in dem `serie.py` liegt.

```sh
git clone https://github.com/fdeitelhoff/reports-aus-dem-container.git
cd reports-aus-dem-container
```

## Gemeinsame Befehle

```sh
python3 serie.py build  teil1|teil2|alle
python3 serie.py start  teil1|teil2|alle
python3 serie.py status teil1|teil2|alle
python3 serie.py test   teil1|teil2|alle
python3 serie.py stop   teil1|teil2|alle
python3 serie.py token  nordlicht-person      # lokales Demo-Token für Teil 2
```

Beide Dienste laufen unabhängig voneinander als eigene Prozesse. Das Skript startet sie im Hintergrund, legt Protokolle, Prozessdaten und lokale Schlüssel unter `.serie/` ab und beendet beim Stopp nur Prozesse, die es selbst in diesem Projektordner gestartet hat. Teil 1 erhält weder den Token-Schlüssel noch das Datenverzeichnis von Teil 2. Der Inhalt von `.serie/` gehört nicht in eine Weitergabe.

## Teil 1 · Von der Buchung zum PDF

Eine ASP.NET-Core-API liest Buchungen aus SQLite, berechnet die Positionen einer Monatsabrechnung und liefert das mit List & Label Cross Platform gerenderte PDF.

### Voraussetzungen

Linux x86-64 oder WSL 2 mit einer Linux-Distribution. Benötigt werden:

* .NET SDK 10 mit dem Befehl `dotnet` im PATH
* Python ab 3.9
* Poppler (`pdfinfo`, `pdftotext`) und curl
* Fontconfig, FreeType, ICU sowie die Schriften DejaVu Sans und Arimo

Unter Debian und Ubuntu enthalten die Pakete `poppler-utils`, `fonts-dejavu-core` und `fonts-croscore` die genannten Programme und Schriften. Der erste Restore lädt die in den Lockfiles festgelegten NuGet-Pakete. Eine Container-Engine wird nicht benötigt. Teil 2 stellt zusätzliche Anforderungen an die .NET-Laufzeit, siehe [teil2/README.md](teil2/README.md#voraussetzungen).

### Starten, prüfen, beenden

Im Projektstamm, neben `serie.py`:

```sh
python3 serie.py start teil1
python3 serie.py test teil1
python3 serie.py stop teil1
```

Beim ersten Start baut das Skript den Dienst im Release-Modus und startet ihn im Hintergrund auf Port 5080. Ist der Port bereits belegt, bricht der Start mit einer Fehlermeldung ab.

Die Novemberabrechnung von K-17 steht danach unter folgender Adresse bereit:

http://127.0.0.1:5080/abrechnungen/K-17/2026-11.pdf

Der Prüfer erwartet zwei Seiten. Er findet B-103 als Storno mit dem Einzelpreis 49,00 EUR und dem Betrag 0,00 EUR, die Zwischensummen Nord 98,00 EUR und Süd 32,00 EUR sowie genau einmal den Gesamtbetrag 130,00 EUR. Außerdem fordert er die Fehlerantworten an: HTTP 422 mit „Buchung B-201: Preis fehlt.“ für K-23, HTTP 400 für einen ungültigen Monat und HTTP 404 für einen Monat ohne Buchungen.

```sh
curl -sS -i http://127.0.0.1:5080/abrechnungen/K-23/2026-11.pdf
```

Dienstprotokoll und Prozessdaten liegen in `.serie/teil1/`.

### Synthetische Daten

`teil1/seed.sql` erzeugt beim Start eine speicherbasierte SQLite-Datenbank mit den Beispielkunden, Verträgen, Preisen und Buchungen. Die Tabelle der Buchungen und ihr Beitrag zur Abrechnung stehen in [teil1/README.md](teil1/README.md).

## List & Label im Evaluierungsmodus

Getestet ist die Ausgabe von List & Label Cross Platform 32.0.0 im Evaluierungsmodus ohne Produktschlüssel. Jede PDF-Seite trägt deshalb ein diagonales Wasserzeichen, und die Prüfer beider Teile setzen dieses Wasserzeichen voraus. Die Pakete werden unter den Lizenzbedingungen von combit installiert. Nutzungsrechte für ein Deployment sind mit combit zu klären.

## Was in diesem Repository liegt

| Pfad | Inhalt |
| --- | --- |
| `serie.py` | Build, Start, Status, Test und Stopp für Teil 1 und Teil 2, Demo-Token für Teil 2 |
| `teil1/Program.cs`, `teil1/Billing.cs` | ASP.NET-Core-Endpunkt und Abrechnungslogik |
| `teil1/seed.sql` | Synthetische Beispieldaten |
| `teil1/listlabel/` | List-&-Label-Renderer mit der JSON-Vorlage `Abrechnung.json` |
| `teil1/pruefen.py`, `teil1/abrufen.sh` | Fachlicher Prüfer und Abrufskript |
| `teil1/ReferencePdf.cs`, `teil1/Abrechnung.mdddl` | Vergleichsrenderer mit PDFsharp/MigraDoc |
| `teil1/Dockerfile`, `teil1/Dockerfile.referenz` | Container-Baurezepte |
| `teil2/` | Dienst für Abrechnung und persönliche Nutzungsübersicht mit Vorlagenkatalog, siehe [teil2/README.md](teil2/README.md) |
| `pruefen-wsl.sh`, `gegenproben.py`, `auswertung.py`, `absenderproben.py` | Vollständige Prüfsuite für Teil 2 |
| `pruefung/Katalogpruefung/` | Isolierte Prüfung des Vorlagenkatalogs von Teil 2 |
| `Zusatzproben/gegenprobe.py` | Zusätzliche SQL- und XLSX-Gegenprobe zu Teil 2 |

Einzelheiten zum Vergleichsrenderer und zur Layouterzeugung stehen in [teil1/README.md](teil1/README.md) und [teil1/listlabel/README.md](teil1/listlabel/README.md).

## Nicht geprüft

* **Docker-Build:** Die Dockerfiles in `teil1/` wurden weder gebaut noch als Container gestartet. Sie sind ungeprüfte Rezepte. Teil 2 wurde ebenfalls nicht im Container ausgeführt.
* **Lizenzierter Export:** Die Ausgabe ohne Wasserzeichen mit einem Lizenzwert in `LL_LICENSE` wurde nicht getestet. Die Prüfer erwarten das Evaluierungswasserzeichen.
