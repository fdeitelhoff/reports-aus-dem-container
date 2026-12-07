# List & Label Cross Platform als PDF-Renderer

Dies ist der im Artikel eingesetzte PDF-Renderer. Das Projekt verwendet den ASP.NET-Core-Endpunkt, die SQLite-Befüllung und den Abrechnungscode aus dem übergeordneten Verzeichnis. Die LLCP-Vorlage `Abrechnung.json` enthält den Layoutaufbau und die Feldverweise. Für jede Buchung erhält die Engine die fertig berechneten Beträge. Bei einem neuen Standort steuert `Abrechnungszeile.Seitenwechsel` den Seitenumbruch. Die Fußzeilenbedingung `LastFooterThisTable()` gibt die Gesamtsumme am Ende der letzten Tabellenseite aus.

## Reproduzieren

Die folgenden Befehle gelten im Stammverzeichnis des entpackten Begleitprojekts, in dem `seed.sql` liegt. Erforderlich sind .NET SDK 10, NuGet-Zugriff, eine Linux-x64-Umgebung mit Fontconfig und den Schriften DejaVu Sans sowie Arimo. Der Hersteller erlaubt den Testbetrieb mit Wasserzeichen. Für die Ausgabe ohne Wasserzeichen sieht er eine Enterprise-Lizenz vor. Ein passender Lizenzwert lässt sich über die Umgebungsvariable `LL_LICENSE` bereitstellen.

```sh
dotnet restore listlabel --locked-mode
LL_LAYOUT="$PWD/listlabel/Abrechnung.json" dotnet run --no-restore \
    --project listlabel -- --urls http://127.0.0.1:5080
```

In einem zweiten Terminal lässt sich der Report abrufen und der Seiteninhalt kontrollieren.

```sh
curl --fail --silent --show-error \
    http://127.0.0.1:5080/abrechnungen/K-17/2026-11.pdf -o ll-abrechnung.pdf
pdfinfo ll-abrechnung.pdf
pdftotext -layout ll-abrechnung.pdf -
```

`ReportPdf.BuildLayout` erzeugt die Layoutdatei über das combit-Objektmodell. Wer sie neu erzeugen will, beendet den Dienst und startet ihn ohne `LL_LAYOUT` mit einem freien Zielpfad. `LL_LAYOUT_EXPORT` schreibt nur eine neue Datei. Ein vorhandener Dateiname löst einen Fehler aus.

```sh
LL_LAYOUT_EXPORT="$PWD/abrechnung-neu.json" dotnet run --no-restore \
    --project listlabel -- --urls http://127.0.0.1:5080
```

## Beobachtet am 1. Dezember 2026

Auf Debian 13.7 x86-64 mit .NET SDK 10.0.404 ließ sich das Projekt im Release-Modus ohne Warnungen und Fehler bauen. Zwei getrennte Prozessstarts prüften den gesamten Ablauf. Der erste erzeugte das Dokumentenlayout als JSON und exportierte den Bericht. Der zweite las die gespeicherte Projektdatei ein und exportierte über dieselbe HTTP-Route erneut. Beide lieferten HTTP 200 und `application/pdf`. Poppler erkannte zwei Seiten A4 und als Producer combit List & Label Cross Platform 32.0.0.0. Auf beiden Seiten stand das Evaluierungswasserzeichen. `pdffonts` meldete eingebettete DejaVu Sans, DejaVu Sans Bold und Arimo Bold.

Auf Seite 1 enthielt der Bericht B-101 mit 98,00 EUR sowie B-103 als Storno zu 0,00 EUR. Die Zwischensumme für Nord betrug 98,00 EUR. Auf Seite 2 erschienen B-102 und die Zwischensumme Süd mit 32,00 EUR. Die Gesamtsumme 130,00 EUR stand genau einmal auf der zweiten Seite. Für K-23 im November kam HTTP 422 mit „Buchung B-201: Preis fehlt.“. K-17 im leeren Oktober lieferte HTTP 404. Der ungültige Monat 2026-99 brachte HTTP 400.

Das Herstellerpaket 32.0.0 enthält Assemblies für net10.0 und net11.0. Hier wurden ausschließlich net10.0 und der Lauf ohne Lizenzschlüssel geprüft. Das Projekt pinnt SkiaSharp.NativeAssets.Linux 4.151.1 und HarfBuzzSharp.NativeAssets.Linux 14.2.1.1. Im getesteten Linux-Build waren `libSkiaSharp.so`, `libHarfBuzzSharp.so` und die SQLite-Bibliothek `libe_sqlite3.so` vorhanden. Die Ausgabe von `ldd` für Skia enthielt unter anderem `libfontconfig.so.1`, `libfreetype.so.6` und `libpng16.so.16`. Eine Container-Runtime stand für den Docker-Build nicht zur Verfügung. Der Test erfolgte direkt unter Linux.

## Herstellerquellen

* [combit.ListLabel32.CrossPlatform 32.0.0](https://www.nuget.org/packages/combit.ListLabel32.CrossPlatform/32.0.0)
* [combit, Einführung, Testbetrieb und Lizenz](https://docu.combit.net/crossplatform/en/docs/)
* [combit, programmatische Layout-Erzeugung und PDF-Export](https://docu.combit.net/crossplatform/en/docs/object-model/dynamic-report-construction.html)
* [combit, Korrektur der Docker- und SDK-Version für Release 32](https://forum.combit.net/t/ll32-information-on-the-linux-docker-example-for-cross-platform/13176)
* [Microsoft, Bedeutung von requireLicenseAcceptance](https://learn.microsoft.com/en-us/nuget/reference/nuspec#requirelicenseacceptance)

Das Online-Handbuch trägt die Versionsangabe 32.1. Maßgeblich für Paketversion und API-Abgleich dieses Beispiels sind das Manifest und die XML-Dokumentation aus dem NuGet-Paket 32.0.0.
