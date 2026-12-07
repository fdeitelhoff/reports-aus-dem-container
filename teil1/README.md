# Von der Buchung zum PDF

Das Begleitprojekt liefert über eine lokale ASP.NET-Core-API die Leistungsabrechnung einer fiktiven Dienstleistungsplattform. Alle Kunden, Verträge, Buchungen und Preise sind synthetisch. Der Artikel verwendet List & Label Cross Platform 32.0.0 und die mitgelieferte externe Vorlage `listlabel/Abrechnung.json`. Ohne Produktschlüssel trägt die Ausgabe das Wasserzeichen der Evaluation. Eine unabhängig geprüfte zweite Implementierung des Layouts mit PDFsharp/MigraDoc dient dem Vergleich.

## Ausführen unter Linux

Vorausgesetzt werden .NET SDK 10, NuGet-Zugriff, Linux x64 mit Globalisierungsdaten, Fontconfig, Freetype und den Schriften DejaVu Sans sowie Arimo. Für die Prüfung kommen curl, Python 3 sowie Popplers `pdfinfo` und `pdftotext` hinzu (Debian/Ubuntu-Paket `poppler-utils`). Die LLCP-Pakete werden unter den Lizenzbedingungen von combit zur Evaluierung installiert. Für die hier getestete Ausgabe mit Wasserzeichen ist kein Produktschlüssel nötig. Alle Befehle beginnen im entpackten Projektordner. [Microsoft .NET 10](https://dotnet.microsoft.com/download/dotnet/10.0) · [combit, Evaluierung](https://docu.combit.net/crossplatform/en/docs/)

Im ersten Terminal:

```sh
dotnet restore listlabel --locked-mode
LL_LAYOUT="$PWD/listlabel/Abrechnung.json" dotnet run --no-restore --project listlabel -- --urls http://127.0.0.1:5080
```

Im zweiten Terminal im selben Ordner:

```sh
sh abrufen.sh
```

Das Skript speichert die Antwort als `november.pdf`, liest den Text aus und ruft `pruefen.py` auf. Der Prüfer fordert den Bericht erneut an. Er kontrolliert den PDF-Produzenten, die beiden Seiten, das Testwasserzeichen auf beiden Seiten, jede Position, die Standortzuordnung sowie Zwischen- und Gesamtsummen. Die erwarteten Werte stehen unabhängig vom C#-Rechenweg im Prüfskript. Der Test fordert auch die Fehlerantworten 400, 404 und 422 an. Er ist auf die wasserzeichenbehaftete Evaluierung zugeschnitten. Den Dienst mit Strg+C beenden.

## Was in den Bericht eingeht

`seed.sql` erzeugt beim Start eine neue, rein speicherbasierte SQLite-Datenbank. Eine offene Verbindung erhält sie für die Lebensdauer des Prozesses. Jeder Firmenkunde besitzt im Beispiel genau einen Vertrag. Ein Preisdatensatz bezeichnet eine Tariffassung in ganzen Eurocent. Eine Tarifänderung wird als neue Fassung mit neuer Kennung erfasst. Diese Konvention demonstriert die historische Preisbindung. Steuern, Teilstornos und rückwirkende Tarifkorrekturen gehören nicht zum Datenmodell. Ein Storno ist hier eine vollständig stornierte Buchung vor dem Monatsabschluss.

`Billing.cs` selektiert mit einer parametrisierten EF-Core-Abfrage die Buchungen des Kunden im halboffenen Monatsintervall. `LEFT JOIN` erhält Buchungen mit fehlender Preiszuordnung im Ergebnis. Der Anwendungscode weist den Preis jeder zurückgelieferten Zeile nach und berechnet die Beträge, bevor der Renderer startet. Der Adapter in `listlabel/ReportPdf.cs` bindet die aus den fertigen Standortgruppen erzeugten Zeilen über den ObjectDataProvider an die JSON-Vorlage. `Program.cs` liefert das vollständige Exportergebnis als `application/pdf`. Bei fehlender Preiszuordnung endet die Verarbeitung vor dem Export. `listlabel/README.md` beschreibt auch den Generator für eine neue Layoutdatei.

| Buchung | Kunde / Vertrag | Tag | Standort | Beitrag zu K-17 im November |
| --- | --- | --- | --- | --- |
| B-101 | K-17 / V-7 | 03.11. | Nord | 2 × 49,00 = 98,00 EUR |
| B-102 | K-17 / V-7 | 10.11. | Süd | 1 × 32,00 = 32,00 EUR |
| B-103 | K-17 / V-7 | 20.11. | Nord | 1 × 49,00, storniert, ergibt 0,00 EUR |
| B-104 | K-17 / V-7 | 01.12. | Nord | Folgemonat |
| B-105 | K-99 / V-8 | 15.11. | West | Anderer Kunde |
| B-201 | K-23 / V-9 | 09.11. | Ost | Anderer Kunde. Fehlerfall ohne Preis |

Nord steht auf Seite 1 und ergibt 98,00 EUR. Süd beginnt auf Seite 2 und ergibt 32,00 EUR. Unter der letzten Gruppe steht der Gesamtbetrag von 130,00 EUR. Für K-23 antwortet der Dienst mit HTTP 422 und `Buchung B-201: Preis fehlt.`. Der Antworttyp ist `application/problem+json`. Ein ungültiger Monat ergibt HTTP 400, eine leere Auswahl HTTP 404.

## Container-Baurezept

Der Docker-Build-Kontext ist der entpackte Projektordner. Das Dockerfile baut den List-&-Label-Dienst mit derselben JSON-Vorlage und installiert Fontconfig, Freetype, DejaVu Sans und Arimo (fonts-croscore) im Ubuntu-24.04-Runtime-Image. Es startet über die im Microsoft-Image vorhandene nicht privilegierte UID. Beide Images sind per Tag und Manifest-Digest fixiert. Die genaue Ausgabe der Ubuntu-Pakete ergibt sich aus dem Paketindex beim Bau.

```sh
docker build -t buchung-pdf .
docker run --rm -p 127.0.0.1:5080:8080 buchung-pdf
```

Im zweiten Terminal lässt sich derselbe Aufruf `sh abrufen.sh` verwenden. Das Projekt demonstriert den lokalen Datenpfad ohne Benutzeranmeldung.

## Unabhängige Referenzausgabe

PDFsharp/MigraDoc 6.2.4 (MIT) verwendet dieselben Buchungen, dieselbe Abfrage und exakt denselben Endpunkt. In `Abrechnung.mdddl` stehen Stile, Seitenformat, Ränder und Fußzeile. `ReferencePdf.cs` erzeugt die Tabellen aus den Standortgruppen und setzt den Seitenwechsel. Der Fontresolver erwartet die Dateien `/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` und `DejaVuSans-Bold.ttf`. Nach dem Beenden des LLCP-Dienstes startet man im Projektstamm:

```sh
dotnet restore --locked-mode
dotnet run --no-restore --urls http://127.0.0.1:5080
```

In einem zweiten Terminal prüft `sh abrufen.sh referenz` die PDFsharp-Metadaten, die Fußzeilen und dieselben fachlichen Werte. `Dockerfile.referenz` enthält das zugehörige Containerrezept. Die explizite Pkcs-Paketversion aktualisiert eine transitive Abhängigkeit des Referenzrenderers.

## Was am 1. Dezember 2026 geprüft wurde

* Debian GNU/Linux 13.7, x86-64, .NET SDK 10.0.404, Microsoft.NETCore.App und Microsoft.AspNetCore.App 10.0.15, Microsoft.EntityFrameworkCore.Sqlite 10.0.15. Die mitgelieferte native SQLite-Bibliothek meldete 3.53.3.
* List & Label Cross Platform 32.0.0 mit SkiaSharp.NativeAssets.Linux 4.151.1 und HarfBuzzSharp.NativeAssets.Linux 14.2.1.1. In einem Lauf erzeugte der Dienst die Layoutvorlage über das Objektmodell. Ein weiterer Prozess las die gespeicherte Vorlage ein und lieferte erneut HTTP 200. Der Produzent in der PDF-Metadatenzeile meldete List & Label Cross Platform 32.0.0.0. Der Prüfer fand auf beiden A4-Seiten das Wasserzeichen und im Bericht 130,00 EUR. Die Schlusszeile steht nur auf Seite 2.
* Ein weiterer Prüflauf beschränkte die Linux-Schriften auf DejaVu und Croscore bei aktiven Systemregeln in Fontconfig. Die fachlichen Prüfungen bestanden, die PDF band DejaVu Sans, DejaVu Sans Bold und Arimo Bold ein, und Poppler erkannte die Testwasserzeichen auf beiden Seiten. Das Ubuntu-Paket [fonts-croscore](https://packages.ubuntu.com/noble/all/fonts-croscore/filelist) liefert Arimo.
* PDF-Inhaltsprüfung mit Poppler 25.03.0 und Python 3.12.14. Für beide Renderer lieferte K-23 HTTP 422 mit der Kennung der preislosen Buchung. Der API-Test prüfte außerdem HTTP 400 für Monat 13 und HTTP 404 für einen Monat ohne Buchungen.
* Die Ubuntu-Manifeste der SDK- und Runtime-Images wurden aus der Microsoft Container Registry einschließlich linux/amd64 verifiziert. Ein lokaler Build der Projektdateien und der veröffentlichte Dienst wurden direkt unter Debian getestet. Für Imagebau und OCI-Start stand keine nutzbare Container-Engine zur Verfügung. Ein RootlessKit-Versuch scheiterte vor dem Start an den fehlenden Host-Helfern für die UID/GID-Zuordnung.

[Projekt und Version der Referenzbibliothek](https://www.nuget.org/packages/PDFsharp-MigraDoc/6.2.4) · [Schriftauflösung unter Linux](https://docs.pdfsharp.net/MigraDoc/DOM/Document/MigraDocSettings.html) · [List & Label Cross Platform 32.0.0](https://www.nuget.org/packages/combit.ListLabel32.CrossPlatform/32.0.0)
