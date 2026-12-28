# Vorlagen und Mandantensignets

Teil der [Anleitung zu Teil 2](../README.md). Befehle mit `serie.py` werden im Projektstamm ausgeführt.

Der Reportingdienst öffnet für jeden Export den Katalog `repository.json`. Unter `projects` stehen Berichtsart und Version, unter `brands` der Mandant. Jeder Eintrag enthält eine stabile GUID, den relativen Dateipfad und den erwarteten SHA-256-Wert. Im List-&-Label-Repository lautet die ID beispielsweise `repository://{23a336e4-92f5-4ffc-9a05-4d3e2d044614}` für die Leistungsabrechnung 1.1.

Für ein eigenes Paket kopieren Sie den gesamten Ordner und geben dem laufenden Dienst dessen absoluten Pfad über `REPORT_TEMPLATE_DIR`. Der Prozess braucht nur Lesezugriff. In einem Container ließe sich derselbe Ordner deshalb als schreibgeschütztes Volume einhängen; ein Containerbetrieb ist in diesem Beispiel aber nicht getestet. Programm und Vorlagenpaket können dadurch getrennt ausgeliefert werden.

Für eine zusätzliche Revision legen Sie eine neue Projektdatei an und ergänzen diese unter der gewünschten Berichtsart mit neuer Versionsnummer, neuer GUID und Prüfsumme. Die GUID liefert zum Beispiel `python3 -c "import uuid; print(uuid.uuid4())"`, den Datei-Hash `sha256sum abrechnung/1.2.json`. Veröffentlichen Sie erst die Dateien und tauschen Sie den fertigen Katalog danach atomar aus. Lassen Sie vorhandene Einträge und deren referenzierte Dateien bestehen. Die Bindung eines Mandanten an sein Signet gilt gemeinsam für alle Vorlagen dieses Pakets. Bewahren Sie das vollständige Paket einschließlich Signets auf, wenn ein älterer Stand später reproduzierbar bleiben soll.

## Absendername je Mandant

Jeder Eintrag unter `brands` trägt neben dem Signet den Absendernamen `senderName`. Der Dienst liest beide Angaben aus dem Eintrag des Mandanten, der im signierten Token steht, und übergibt den Namen an die LLCP-Variable `Briefkopf`. Der Request-Body kann weder Mandant noch Namen, Pfad oder Asset-ID bestimmen.

```json
"brands": {
  "nordlicht": {
    "id": "1a1b4700-1c44-4e16-b9f0-d0047c103159",
    "path": "signets/nordlicht.png",
    "sha256": "eacf038bee1034422f86ebe70911d66663c4bea88716879499379a86b3b75cd6",
    "senderName": "Nordlicht"
  }
}
```

| Feld | Regel |
| --- | --- |
| `id` | Stabile GUID des Signets, nicht leer |
| `path` | Relativer Pfad innerhalb des Vorlagenordners |
| `sha256` | 64 Hexadezimalzeichen, Prüfsumme der Bilddatei |
| `senderName` | Zeichenkette mit 1 bis 80 Zeichen, ohne führenden oder abschließenden Leerraum, ohne Steuer- und Formatzeichen |

Ein älterer Katalog ohne `senderName` bleibt gültig. Fehlt das Feld bei `nordlicht` oder `uferwerk`, verwendet der Dienst wie bisher „Nordlicht“ beziehungsweise „Uferwerk“. Für jeden weiteren Mandanten ist das Feld Pflicht. Ein ausdrücklich angegebener Wert wird nie ersetzt. `null`, eine leere Zeichenkette, reiner Leerraum, eine Zahl oder ein Name mit Steuerzeichen gelten als Konfigurationsfehler. Der Export dieses Mandanten antwortet dann mit HTTP 500, Medientyp `application/problem+json` und der Begründung im Feld `detail`. Es entsteht weder eine Datei noch ein gespeichertes Ergebnis. Andere Mandanten arbeiten weiter. Einen Ersatz aus einem fremden Eintrag gibt es nicht.

### Absender in einem externen Paket ändern

1. Den vollständigen Vorlagenordner kopieren und dem Dienst dessen absoluten Pfad über `REPORT_TEMPLATE_DIR` übergeben.
2. Den Katalog als neue Datei im selben Ordner schreiben, etwa `repository.json.neu`, und mit `python3 -m json.tool repository.json.neu` auf gültiges JSON prüfen.
3. Die neue Datei mit `mv repository.json.neu repository.json` atomar an die Stelle des Katalogs setzen.

Der Dienst liest den Katalog bei jedem Export neu. Ein Neustart ist nicht nötig. Bereits erzeugte Exporte behalten ihre gespeicherten Originalbytes und damit den Namen zum Zeitpunkt des Exports. Ändert sich nur `senderName`, bleiben Projektdateien, GUIDs und Prüfsummen unverändert.

## Vom Katalog zum Dokument

Der Adapter übergibt die Projekt-ID an List & Label. Die Engine fordert das Projekt über `IRepository` an. Der Dienst liest die gewählte Bildressource über dieselbe Schnittstelle und setzt daraus die Zeichenvariable `Signet`. Die Vorlagen platzieren sie im PDF-Briefkopf. Beim XLSX-Export liefert List & Label die Tabellenzellen einschließlich der Summenzeile. Die PDF-Kopfgrafik würde die Weiterverarbeitung der Tabelle stören und entfällt in diesem Format.

Die fachliche Revision 1.1 kennzeichnet den Abrechnungszeitraum im Briefkopf ausdrücklich als „Berichtsmonat“. Abrechnung und Nutzungsübersicht haben eigene Layouts. Die Abrechnung exportiert Menge, Einzelpreis und Zeilenbetrag als Zahlen. Die Nutzungsübersicht enthält keine Preise und zählt für „Genutzt“ nur gebuchte Mengen. Beide Signets sind eigens erstellte synthetische Bilddateien.

Die isolierte Prüfung in [`pruefung/Katalogpruefung`](../../pruefung/Katalogpruefung/) testet zusätzlich einen dritten Mandanten ohne `senderName` direkt am kompilierten `TemplateRepository`. Über HTTP ist ein dritter Mandant bewusst nicht erreichbar.
