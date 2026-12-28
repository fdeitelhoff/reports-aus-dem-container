# Teil 2 · Ein Dienst für mehrere Dokumente

Begleitprojekt zu Teil 2 der Linux-Magazin-Serie „Reports aus dem Container“: **Vorlagen und Zugriffe zentral steuern.**

Ein Firmenkunde und eine einzelne Person brauchen unterschiedliche Ansichten derselben Buchungen. Der Dienst in diesem Ordner liefert beide Dokumentarten aus einer gemeinsamen SQLite-Datenbank: die Leistungsabrechnung für das Controlling und die persönliche Nutzungsübersicht. combit List & Label Cross Platform (LLCP) gibt Briefkopf, PDF und Excel-Tabelle aus. Welche Daten ein Abruf erhält, bestimmen der Mandant und die Rolle aus einem signierten Token. Vorlagen, Signets und Absendernamen stehen in einem Katalog außerhalb des Programmcodes.

Alle Namen, Kennungen, Buchungen und Tarife sind synthetisch.

## Projekt herunterladen

Dieser Ordner ist Teil eines gemeinsamen Repositorys für die ganze Serie. Für Teil 2 wird das **vollständige Repository** gebraucht, weil das Steuerskript und die Prüfsuite im Projektstamm liegen.

* Mit Git: `git clone https://github.com/fdeitelhoff/reports-aus-dem-container.git`
* Ohne Git: auf GitHub über „Code“ → „Download ZIP“ das ganze Repository laden und entpacken.

Alle Befehle auf dieser Seite werden im **Projektstamm** ausgeführt, also in dem Ordner mit [`serie.py`](../serie.py), nicht in `teil2/`. Teil 1 liegt daneben in [`teil1/`](../teil1/) und ist im [README des Projektstamms](../README.md) beschrieben.

## Voraussetzungen

* Linux x86-64 oder WSL 2 mit einer Linux-Distribution
* .NET SDK 10 mit den Laufzeiten Microsoft.NETCore.App und Microsoft.AspNetCore.App **ab 10.0.16**
* Python ab 3.9 (die Prozessverwaltung nutzt pidfd)
* Poppler (`pdfinfo`, `pdftotext`, `pdftoppm`, `pdfimages`), curl und `ss` aus iproute2
* Fontconfig, FreeType, ICU sowie die Schriften DejaVu Sans und Arimo
* Zugriff auf die NuGet-Paketquelle für den ersten Restore der gesperrten Pakete

Unter Debian und Ubuntu enthalten die Pakete `poppler-utils`, `fonts-dejavu-core` und `fonts-croscore` die genannten Programme und Schriften. Eine Container-Engine wird nicht benötigt.

**Laufzeit ab 10.0.16:** `Microsoft.AspNetCore.Authentication.JwtBearer` zieht transitiv `Microsoft.Bcl.Cryptography` in einer verwundbaren Version ein (CVE-2026-128145, GHSA-jhxf-6qff-p2jg). Eine dokumentierte direkte Referenz in [`Reporting.Teil2.csproj`](Reporting.Teil2.csproj) hebt dieses Paket auf 10.0.16. Die Paketkorrektur allein schützt die Laufzeit aber nicht, deshalb muss der Dienst zusätzlich mit den Laufzeiten ab 10.0.16 laufen. `dotnet --list-runtimes` zeigt die installierten Versionen. Ist die Systemlaufzeit älter, lässt sich ein offizielles SDK von builds.dotnet.microsoft.com in ein privates Verzeichnis entpacken und nur für die aktuelle Shell einbinden. Die Prüfsumme steht dort in `releases.json`.

```sh
export DOTNET_ROOT="$HOME/dotnet-10.0.405"   # Beispielpfad: SDK 10.0.405 mit Laufzeit 10.0.16
export PATH="$DOTNET_ROOT:$PATH"
dotnet --list-runtimes
```

**Evaluierungsmodus:** Das Beispiel nutzt List & Label Cross Platform 32.0.0 unter den Lizenzbedingungen von combit im Evaluierungsmodus ohne Produktschlüssel. Jede PDF-Seite trägt ein Wasserzeichen, und die Prüfer setzen es voraus. `LL_LICENSE` bleibt für alle Befehle ungesetzt.

## Die synthetischen Daten

Die beiden Mandanten Nordlicht und Uferwerk vergeben dieselben lokalen Kennungen: die Kundennummer K-17 und die Personenkennung P-1. Daten- und Preisschlüssel enthalten deshalb immer den Mandanten. Das Beispiel nutzt den Berichtsmonat November 2026.

| Empfänger | Nordlicht | Uferwerk |
| --- | --- | --- |
| Controlling für K-17 | B-101, B-103 und B-102 ergeben 130,00 EUR. | U-101, U-103 und U-102 ergeben 47,50 EUR. |
| Persönliche Übersicht P-1 | B-101 und B-103, zwei genutzte Einheiten | U-101 und U-103, zwei genutzte Einheiten |

Die stornierte Buchung weist in der Spalte „Menge“ jeweils eine Einheit aus. Diese Einheit zählt bei „Genutzt“ nicht mit. Die Leistungsabrechnung zeigt dafür den Einzelpreis und einen Betrag von 0,00 EUR. Die persönliche Übersicht enthält keine Preise. Für K-23 fehlt der Preis der aktiven Buchung B-201, die Abrechnung antwortet deshalb mit HTTP 422.

[`seed.sql`](seed.sql) enthält 1.000 Firmenkunden, je 500 pro Mandant, mit dem Datenstand `demo-2026-12-01-r1`. Für die Beispiele genügen K-17 und K-23. Die übrigen Kennungen `K-S0001` bis `K-S0498` füllen den Datensatz auf.

## Schnellstart: starten, prüfen, beenden

```sh
unset LL_LICENSE
python3 serie.py start teil2
python3 serie.py test teil2
python3 serie.py stop teil2
```

Beim ersten Start baut das Skript den Dienst im Release-Modus und startet ihn im Hintergrund auf `http://127.0.0.1:5082`. Ist der Port belegt, bricht der Start mit einer Fehlermeldung ab. `GET /healthz` ist die schreibfreie Bereitschaftsprüfung. Beim ersten Start erzeugt das Skript einen zufälligen lokalen Token-Schlüssel unter `.serie/schluessel/` und das Datenverzeichnis `.serie/teil2/daten/` mit der SQLite-Datenbank und den gespeicherten Exporten. Das Dienstprotokoll liegt in `.serie/teil2/dienst.log`.

Der Test [`pruefen.py`](pruefen.py) ruft die API mit den regulären Demoprofilen auf. Er liest PDF-Text mit Poppler und Arbeitsblätter als OOXML-ZIP. Für die Abrechnung prüft er Menge, Einzelpreis und Zeilenbetrag als echte Zahlen sowie die Gesamtsummen. Uferwerks Einzelpreis von 17,50 EUR belegt die Umrechnung von Cent in Euro. Die Gegenproben betreffen einen leeren Monat, fehlende Berechtigungen, Eingabefehler wie HTTP 422 für B-201, gespeicherte Dateien und deren Metadaten.

## Beispielabrufe

> **Lokale Demoanmeldung:** `python3 serie.py token PROFIL` stellt mit dem lokalen Schlüssel ein signiertes Token aus, das zehn Minuten gilt. Die Profile sind fest in [`demo_token.py`](demo_token.py) hinterlegt. Das ersetzt keinen Identitätsanbieter und ist nur für den lokalen Test gedacht.

| Profil | Rolle |
| --- | --- |
| `nordlicht-finanz`, `uferwerk-finanz` | Controlling: Leistungsabrechnungen des eigenen Mandanten |
| `nordlicht-person`, `uferwerk-person` | Person P-1: nur die eigene Nutzungsübersicht |
| `nordlicht-worker`, `uferwerk-worker` | Technischer Dienst: beide Berichtstypen innerhalb des eigenen Mandanten |

Bei laufendem Dienst erzeugt der folgende Aufruf die persönliche Nutzungsübersicht von P-1 bei Nordlicht als PDF:

```sh
jwt="$(python3 serie.py token nordlicht-person)"
curl --fail-with-body --silent --show-error \
  -H "Authorization: Bearer $jwt" -H "Content-Type: application/json" \
  --data '{"month":"2026-11","personId":"P-1","format":"pdf","templateVersion":"1.1"}' \
  -o p1-november.pdf http://127.0.0.1:5082/api/reports/nutzung/render
pdftotext -layout p1-november.pdf - | head -n 30
```

Die Leistungsabrechnung von K-17 für das Controlling als Excel-Arbeitsmappe:

```sh
jwt="$(python3 serie.py token nordlicht-finanz)"
curl --fail-with-body --silent --show-error \
  -H "Authorization: Bearer $jwt" -H "Content-Type: application/json" \
  --data '{"month":"2026-11","customerId":"K-17","format":"xlsx","templateVersion":"1.0"}' \
  -D - -o k17-november.xlsx http://127.0.0.1:5082/api/reports/abrechnung/render
```

`-D -` zeigt die Antwortheader, darunter `X-Report-Id` und `X-Report-Sha256`. Der Finanzrolle fehlt die Berechtigung für persönliche Nutzungsübersichten, die Person darf keine Abrechnung abrufen. Für Uferwerk gelten die entsprechenden `uferwerk-*`-Profile mit denselben Kennungen.

## API-Vertrag

| Pfad | Ergebnis |
| --- | --- |
| `GET /api/reports` | Für den authentifizierten Empfänger verfügbare Berichtstypen mit Ausgabeformaten und Vorlagenversionen |
| `GET /api/reports/{kind}/parameters` | Erforderliche Parameter und zulässige Versionen für die angegebene Dokumentart |
| `POST /api/reports/abrechnung/render` | Bericht für `customerId`, `month` (JJJJ-MM), `format` (`pdf` oder `xlsx`) und `templateVersion` |
| `POST /api/reports/nutzung/render` | Persönliche Übersicht für `personId`, `month`, `format` und `templateVersion` |
| `GET /api/exports/{id}/metadata` | Empfängerkennung, Mandant, Monat, Dokumentart, Ausgabeformat, Vorlagenversion, Datenstand, UTC-Zeit und SHA-256 |
| `GET /api/exports/{id}/file` | Beim ersten Export gespeicherte Originalbytes |

Die POST-Antwort enthält die Datei mit dem passenden MIME-Typ. Der Header `X-Report-Id` führt zum gespeicherten Ergebnis. `X-Report-Subject` bezeichnet den fachlichen Empfänger (z. B. K-17), `X-Report-Tenant` den Mandanten. Hinzu kommen `X-Report-Kind`, `X-Report-Month`, `X-Report-Template-Version`, `X-Report-Data-Version` und `X-Report-Sha256`. Ein neuer Export erzeugt eine neue ID. Der gespeicherte Stand lässt sich auch nach einem Neustart mit demselben Datenverzeichnis und autorisiertem Profil erneut laden.

[`Program.cs`](Program.cs) validiert die JWT-Signatur (HS256), Aussteller, Zielgruppe und Lebensdauer über die ASP.NET-Core-Middleware. Der lokale Schlüssel hat mindestens 32 Zufallsbytes. Identitätsanbieter, Schlüsselverwaltung und Mehrbenutzerbetrieb gehören nicht zu diesem Beispiel. Die SQL-Abfrage in [`Data.cs`](Data.cs) verwendet den Mandanten aus dem signierten Claim und grenzt den Monat halboffen ab. Die persönliche Rolle erhält ausschließlich die Positionen zum eigenen `sub`. Ergebnisse sind zusätzlich an Eigentümer und aktuelle Berechtigung gebunden.

## Vorlagen außerhalb des Dienstes pflegen

Der Katalog [`vorlagen/repository.json`](vorlagen/repository.json) ordnet jeder Dokumentart und Revision eine feste Projekt-ID, einen relativen Pfad und einen SHA-256-Wert zu. Zu jedem Mandanten gehören ein eigenes PNG-Signet und der Absendername `senderName` für den Briefkopf. Beide stammen aus dem Katalogeintrag des authentifizierten Mandanten. Der Adapter `TemplateRepository` implementiert `IRepository` von List & Label. Die Engine lädt die Projektdatei über deren logische Repository-ID, und der Adapter prüft die Ressourcenbytes anhand der hinterlegten Hashwerte. Die Arbeitsmappe verwendet die LLCP-Open-XML-Exportoptionen und numerische Felder.

Mit `REPORT_TEMPLATE_DIR=/absoluter/pfad/zur/vorlagenkopie` nutzt der Dienst eine externe Kopie des vollständigen Vorlagenordners. Der Dienst liest den Katalog bei jedem Export neu, ein geänderter Absendername wirkt deshalb ohne Neustart. Schema, Pflege neuer Revisionen, Regeln für `senderName` und das Fehlerverhalten beschreibt [vorlagen/README.md](vorlagen/README.md).

## Vollständige Prüfsuite unter WSL 2

Die Suite [`pruefen-wsl.sh`](../pruefen-wsl.sh) prüft den kompletten Stand. Sie startet nur in einer **sauberen Kopie** ohne `.serie/`, `teil2/bin` und `teil2/obj`. Am besten verwendet man dafür einen eigenen, frischen Klon und führt darin vorher keinen anderen Befehl aus, denn schon `serie.py status` legt `.serie/` an.

```sh
git clone https://github.com/fdeitelhoff/reports-aus-dem-container.git teil2-pruefung
cd teil2-pruefung
unset LL_LICENSE REPORT_TEMPLATE_DIR
bash pruefen-wsl.sh
```

Das Skript bricht ab, wenn Port 5082 belegt ist oder eine Laufzeit älter als 10.0.16 ist. Es legt ein neues Verzeichnis `$HOME/teil2-run.XXXXXXXX` an, gibt dessen Pfad als `run_dir=…` aus und protokolliert jeden der 19 Schritte mit Exitcode in `logs/exitcodes.tsv`. Eine Aufräumfunktion stellt bei jedem Abbruch den Katalog wieder her und stoppt nur die eigene Instanz. Der Ablauf:

1. Build und Paketaudit (`dotnet package list --vulnerable`), danach die isolierte Katalogprüfung in [`pruefung/Katalogpruefung`](../pruefung/Katalogpruefung/) mit einem dritten Mandanten ohne `senderName`.
2. Start mit einer externen Vorlagenkopie. Die tatsächlich geladenen Laufzeitbibliotheken werden aus `/proc/PID/maps` gelesen.
3. `serie.py test teil2`, [`gegenproben.py`](../gegenproben.py) und [`auswertung.py`](../auswertung.py) für den Standardkatalog.
4. Umbenennung von Nordlicht in Nordstern im laufenden Dienst, gefolgt vom zweiten Lauf mit Laufvergleich und der Prüfung der zwölf früheren Exporte. Uferwerk bleibt unverändert.
5. Wiederherstellung des Katalogs, danach [`absenderproben.py`](../absenderproben.py) mit den Absenderfällen, ein erneuter Vertragstest und der Stopp.

Pro Katalogstand entstehen acht PDFs für die Versionen 1.0 und 1.1 sowie vier XLSX-Dateien für Version 1.0. `pruefungen.json` enthält die Ergebnisse der 17 automatischen Prüfgruppen. Zu jedem Export gehören Metadaten mit der Prüfsumme der Originaldatei, Seitenansichten und Textauszüge von Poppler sowie `.cells.json`-Dateien mit Adresse, Typ und Wert jeder Zelle. Zahlen stehen dort als Dezimalzeichenfolge, damit die Genauigkeit erhalten bleibt.

### Zusätzliche SQL-Gegenprobe

[`Zusatzproben/gegenprobe.py`](../Zusatzproben/gegenprobe.py) führt die Buchungsabfrage aus `Data.cs` direkt gegen `seed.sql` aus und zeigt, was ohne Mandant in den Verknüpfungen herauskäme. Außerdem rechnet sie die Zahlenzellen der erzeugten Arbeitsmappen nach. Im selben Klon, mit dem von der Suite ausgegebenen Verzeichnis:

```sh
run_dir="$HOME/teil2-run.XXXXXXXX"   # Pfad aus der Ausgabe run_dir=…
python3 Zusatzproben/gegenprobe.py . "$run_dir/standard"
python3 Zusatzproben/gegenprobe.py . "$run_dir/umbenannt"
```

### Sichtprüfung

Die Sichtprüfung bleibt ein eigener Schritt. Dafür die gerenderten Seiten mit den beiden Signets unter `vorlagen/signets/` vergleichen und die persönlichen Tabellen auf überzählige oder ausgeblendete Spalten prüfen. Die automatischen Vergleiche gehen von der dokumentierten Zeilenstruktur aus.

## Dateien

| Pfad | Inhalt |
| --- | --- |
| [`Program.cs`](Program.cs) | Endpunkte, JWT-Prüfung, Berechtigungen, gespeicherte Exporte |
| [`Data.cs`](Data.cs), [`Models.cs`](Models.cs) | SQLite-Zugriff mit Mandantenbindung |
| [`Outputs.cs`](Outputs.cs) | Vorlagenkatalog, `TemplateRepository` und LLCP-Ausgabe |
| [`seed.sql`](seed.sql) | Synthetische Buchungen beider Mandanten |
| [`vorlagen/`](vorlagen/README.md) | Katalog, LLCP-Projekte in zwei Revisionen, Signets |
| [`demo_token.py`](demo_token.py) | Lokale Ausstellung der Demo-Tokens |
| [`pruefen.py`](pruefen.py) | Vertragstest für `serie.py test teil2` |
| [`Reporting.Teil2.csproj`](Reporting.Teil2.csproj), [`packages.lock.json`](packages.lock.json) | Projekt und gesperrte Paketversionen |
| [`../serie.py`](../serie.py) | Gemeinsames Steuerskript für Teil 1 und Teil 2 |
| [`../pruefen-wsl.sh`](../pruefen-wsl.sh) und die Skripte daneben | Vollständige Prüfsuite |

## Nicht geprüft

* **Container:** Teil 2 wurde nicht in Docker oder einer anderen Container-Engine ausgeführt.
* **Lizenzierter Export:** Die Ausgabe ohne Wasserzeichen mit einem Lizenzwert in `LL_LICENSE` wurde nicht getestet.
* **Andere Plattformen:** Getestet ist Linux x86-64 unter WSL 2. Windows ohne WSL und macOS werden vom Steuerskript nicht unterstützt.
