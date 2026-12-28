"""Vergleiche die SQLite-Verknüpfungen und die Zahlenzellen aus dem Test zu Teil 2.

Aufruf mit der entpackten Rückgabe:
    python3 gegenprobe.py Projekt Belege/04-gesamtlauf/standard
Alternativ nur die SQL-Probe mit dem Pfad zum Projektordner starten.
Verwendet ausschließlich die Python-Standardbibliothek und vertrauenswürdige Beispieldaten.
"""
import argparse
import re
import sqlite3
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile


def pruefe(wahr, text):
    if not wahr:
        raise ValueError(text)


def euro(betrag):
    return f"{betrag:.2f}".replace(".", ",") + " EUR"


def verbindungen(teil):
    # Die interpolierten C#-Parameter durch benannte SQLite-Parameter ersetzen.
    quelltext = (teil / "Data.cs").read_text(encoding="utf-8")
    muster = r'SqlQuery<BookingRow>\(\$"""(.*?)"""\)'
    treffer = re.findall(muster, quelltext, flags=re.DOTALL)
    pruefe(len(treffer) == 1, "Die Buchungsabfrage in Data.cs hat sich geändert.")
    sql = re.sub(r"{(tenant|from|until|kind|subject)}", r":\1", treffer[0])
    werte = {"tenant": "nordlicht", "from": "2026-11-01", "until": "2026-12-01",
             "kind": "abrechnung", "subject": "K-17"}
    varianten = [
        ("Projektabfrage", "", 3, 13000),
        ("Ohne Mandant am Vertrag", "b.Tenant=c.Tenant AND ", 6, 26000),
        ("Ohne Mandant am Tarif", "b.Tenant=p.Tenant AND ", 6, 17750),
    ]
    db = sqlite3.connect(":memory:")
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript((teil / "seed.sql").read_text(encoding="utf-8"))
        db.execute("PRAGMA query_only = ON")
        for name, bedingung, anzahl, erwartet in varianten:
            if bedingung:
                pruefe(sql.count(bedingung) == 1, "Die Verknüpfung in Data.cs hat sich geändert.")
            abfrage = sql.replace(bedingung, "", 1) if bedingung else sql
            zeilen = db.execute(abfrage, werte).fetchall()
            # Die Stornoregel aus Data.Read für diesen Kontrollversuch in Cent nachrechnen.
            pruefe(all(r[6] is not None for r in zeilen), "Einzelpreis fehlt.")
            cent = sum(0 if r[3] == "storniert" else r[5] * r[6] for r in zeilen)
            print(f"{name}: {len(zeilen)} Zeilen, {euro(Decimal(cent) / 100)}")
            pruefe((len(zeilen), cent) == (anzahl, erwartet), name)
        # Bei K-23 fehlt der Preis für die einzige Buchung des Monats.
        kunde = dict(werte, subject="K-23")
        pruefe(sql.count("LEFT JOIN Price") == 1, "JOIN mit der Preistabelle hat sich geändert.")
        ohne_preis = db.execute(sql, kunde).fetchall()
        inner = sql.replace("LEFT JOIN Price", "INNER JOIN Price", 1)
        ohne_zeile = db.execute(inner, kunde).fetchall()
        pruefe(len(ohne_preis) == 1 and ohne_preis[0][0] == "B-201" and ohne_preis[0][6] is None,
               "K-23: B-201 ohne Preis erwartet.")
        pruefe(not ohne_zeile, "K-23: INNER JOIN muss hier alle Zeilen verlieren.")
        print("K-23: LEFT JOIN liefert B-201 ohne Preis, INNER JOIN liefert keine Zeile.")
    finally:
        db.close()


def zahlen(datei):
    with ZipFile(datei) as zipdatei:
        blatt = ElementTree.fromstring(zipdatei.read("xl/worksheets/sheet1.xml"))
    ergebnis = {}
    for zelle in blatt.findall(".//{*}c"):
        adr = zelle.get("r")
        pruefe(zelle.find("{*}f") is None, f"{datei.name} enthält eine Formel in {adr}.")
        wert = zelle.findtext("{*}v")
        if zelle.get("t", "n") == "n" and wert:
            ergebnis[adr] = Decimal(wert)
    return ergebnis


def summen(ordner):
    for mandant, summe, stornopreis in [("nordlicht", "130", "49"), ("uferwerk", "47.5", "17.5")]:
        beleg = zahlen(ordner / f"{mandant}-abrechnung-K-17-2026-11-v1.0.xlsx")
        nutzung = zahlen(ordner / f"{mandant}-nutzung-P-1-2026-11-v1.0.xlsx")
        betrag = sum(beleg[f"G{i}"] for i in (2, 3, 4))
        produkt = sum(beleg[f"E{i}"] * beleg[f"F{i}"] for i in (2, 3, 4))
        pruefe(betrag == beleg["G5"] == Decimal(summe), mandant + " Gesamtsumme")
        pruefe(beleg["G3"] == 0 and beleg["F3"] == Decimal(stornopreis) == produkt - betrag,
               mandant + " Storno")
        pruefe(nutzung == {"E2": 2, "E3": 1, "E4": 2}, mandant + " Nutzung")
        print(f"{mandant}: G2 bis G4 = {euro(betrag)}, Menge mal Preis = {euro(produkt)}")
        print(f"{mandant}: E2 + E3 = {nutzung['E2'] + nutzung['E3']}, Genutzt = {nutzung['E4']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projekt", type=Path, help="Projektordner mit dem Unterordner teil2")
    parser.add_argument("belege", type=Path, nargs="?", help="Ordner mit den vier XLSX-Exporten")
    args = parser.parse_args()
    verbindungen(args.projekt / "teil2")
    if args.belege:
        summen(args.belege)


if __name__ == "__main__":
    main()
