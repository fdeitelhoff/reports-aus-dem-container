"""Ergänzende Belege für Teil 2. Nur gegen die eigene lokale V5-Instanz ausführen."""
import argparse
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import serie

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "teil2"))
from pruefen import XLSX, book_cells, check, fetch, payload, text_pdf, values

BASE = serie.SERVICES["teil2"].url
MONTH = "2026-11"
TARIFFS = {
    "nordlicht": ("B", Decimal("49"), Decimal("32")),
    "uferwerk": ("U", Decimal("17.50"), Decimal("12.50")),
}


def save_json(path, data):
    # Decimal bleibt dezimalgenau. Der Zelltyp steht bei jedem Excel-Wert separat.
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n",
                    encoding="utf-8")


def table(tenant, kind):
    prefix, workshop, advice = TARIFFS[tenant]
    site, other_site = ("Nord", "Süd") if tenant == "nordlicht" else ("Hafen", "Kai")
    titles = ["Buchung", "Standort", "Leistung", "Status", "Menge"]
    active = [prefix + "-101", site, "Werkstatt", "gebucht", 2]
    cancelled = [prefix + "-103", site, "Werkstatt", "storniert", 1]
    if kind == "nutzung":
        return titles, [active, cancelled], ["Genutzt", 2]
    rows = [
        active + [workshop, 2 * workshop],
        cancelled + [workshop, Decimal(0)],
        [prefix + "-102", other_site, "Beratung", "gebucht", 1, advice, advice],
    ]
    return titles + ["Preis EUR", "Betrag EUR"], rows, ["Gesamt", 2 * workshop + advice]


def check_sheet(path, data, tenant, kind):
    rows = book_cells(data)
    save_json(path.with_suffix(".cells.json"), rows)
    titles, expected, footer = table(tenant, kind)
    nonempty = [[cell for cell in row if cell[2] not in (None, "")] for row in rows]
    nonempty = [row for row in nonempty if row]
    check(len(nonempty) == len(expected) + 2, "Zusätzliche oder fehlende Tabellenzeile")
    check(values(nonempty[0]) == titles, "Spaltenüberschriften")
    for row, wanted in zip(nonempty[1:-1], expected):
        check(values(row) == wanted, f"{wanted[0]}: {values(row)}")
        for column, (addr, typ, _) in zip("EFG", row[4:]):
            check(typ == "n" and re.fullmatch(column + r"\d+", addr), f"{wanted[0]}: {addr}, {typ}")
    check(values(nonempty[-1]) == footer, f"Summenzeile: {values(nonempty[-1])}")
    check(nonempty[-1][-1][1] == "n", "Zelltyp der Summe")


def pdf_line(fields):
    return " ".join(f"{value:.2f}".replace(".", ",") if isinstance(value, Decimal)
                    else str(value) for value in fields)


def check_pdf(path, data, tenant, kind, sender, version):
    subprocess.run(["pdftoppm", "-png", "-r", "120", str(path), str(path.with_suffix(""))],
                   check=True)
    text = text_pdf(data)
    path.with_suffix(".txt").write_text(text, encoding="utf-8")
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    titles, expected, footer = table(tenant, kind)
    check(sender in lines, "Absender " + sender)
    revision = ("Berichtsmonat " if version == "1.1" else "") + MONTH + " | Vorlagenstand " + version
    check(revision in lines, "Kopfzeile " + revision)
    check(pdf_line(titles) in lines, "Tabellenkopf")
    bookings = [line for line in lines if re.search(r"\b[BU]-\d+\b", line)]
    check(bookings == [pdf_line(row) for row in expected], "Buchungszeilen " + str(bookings))
    totals = [line for line in lines if line.split()[0] in ("Gesamt", "Genutzt")]
    check(totals == [pdf_line(footer)], "Summenzeile " + str(totals))


def request(profile, path, body=None, expected=200):
    status, headers, data = fetch(BASE, path, profile, body)
    check(status == expected, f"{profile} {path}: HTTP {status}, erwartet {expected}")
    return headers, data


def export(folder, tenant, kind, fmt, version, sender):
    role, subject = ("person", "P-1") if kind == "nutzung" else ("finanz", "K-17")
    profile = tenant + "-" + role
    body = payload(kind, fmt, subject, version, MONTH)
    headers, data = request(profile, f"/api/reports/{kind}/render", body)
    path = folder / f"{tenant}-{kind}-{subject}-{MONTH}-v{version}.{fmt}"
    path.write_bytes(data)
    report_id = headers.get("X-Report-Id", "")
    check(re.fullmatch(r"[a-fA-F0-9]{32}", report_id), "Export-ID")
    result = "/api/exports/" + report_id
    _, raw = request(profile, result + "/metadata")
    meta = json.loads(raw)
    expected = dict(id=report_id, tenant=tenant, kind=kind, subject=subject, month=MONTH,
                    templateVersion=version, dataVersion="demo-2026-12-01-r1", format=fmt,
                    contentType=XLSX if fmt == "xlsx" else "application/pdf",
                    sha256=hashlib.sha256(data).hexdigest())
    save_json(folder / (path.name + ".metadata.json"),
              {key: meta.get(key) for key in [*expected, "createdUtc"]})
    for key, value in expected.items():
        check(meta.get(key) == value, "Metadatenfeld " + key)
    check(meta.get("createdUtc"), "Zeitstempel")
    check(headers.get_content_type() == expected["contentType"], "Content-Type")
    check(headers.get("X-Report-Sha256") == expected["sha256"], "Hash im HTTP-Header")
    _, stored = request(profile, result + "/file")
    check(stored == data, "Originalabruf")
    other = "uferwerk" if tenant == "nordlicht" else "nordlicht"
    for suffix in ("/file", "/metadata"):
        request(other + "-" + role, result + suffix, expected=404)
    if fmt == "pdf":
        check_pdf(path, data, tenant, kind, sender, version)
    else:
        check_sheet(path, data, tenant, kind)


def check_access(tenant, role):
    profile = tenant + "-" + role
    kind = "abrechnung" if role == "finanz" else "nutzung"
    _, catalog = request(profile, "/api/reports")
    check([item["kind"] for item in json.loads(catalog)] == [kind], "Katalog " + profile)
    _, raw = request(profile, f"/api/reports/{kind}/parameters")
    parameters = json.loads(raw)
    key = "customerId" if kind == "abrechnung" else "personId"
    check(set(parameters["required"]) == {key, "month", "format", "templateVersion"}, "Parameter")
    check({"pdf", "xlsx"} <= set(parameters["formats"]), "Formate")
    check({"1.0", "1.1"} <= set(parameters["versions"]), "Revisionen")
    if role == "person":
        request(profile, "/api/reports/abrechnung/render", payload(), 403)
        request(profile, "/api/reports/nutzung/render", payload("nutzung", "pdf", "P-2"), 403)
    else:
        request(profile, "/api/reports/nutzung/render", payload("nutzung", "pdf", "P-1"), 403)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Neues Verzeichnis für diesen Lauf")
    parser.add_argument("--nordlicht-name", default="Nordlicht")
    parser.add_argument("--uferwerk-name", default="Uferwerk")
    args = parser.parse_args()
    if not serie.owned("teil2"):
        parser.error("Zuerst in diesem Ordner python3 serie.py start teil2 ausführen.")
    os.umask(0o077)
    args.out.mkdir(parents=True, exist_ok=False)
    os.environ["REPORT_JWT_KEY"] = serie.environment("teil2")["REPORT_JWT_KEY"]
    records = []

    def run(label, action, *arguments):
        try:
            action(*arguments)
            record = {"case": label, "status": "OK"}
        except (AssertionError, KeyError, ValueError, OSError, BadZipFile, ParseError,
                subprocess.CalledProcessError) as error:
            record = {"case": label, "status": "FEHLER", "detail": str(error)}
        records.append(record)
        save_json(args.out / "pruefungen.json", records)
        print(label, record["status"], record.get("detail", ""), flush=True)

    run("Katalog ohne Anmeldung 401", request, None, "/api/reports", None, 401)
    for tenant, name in [("nordlicht", args.nordlicht_name), ("uferwerk", args.uferwerk_name)]:
        for role in ("person", "finanz"):
            run(f"{tenant}-{role} Katalog, Parameter und 403", check_access, tenant, role)
        for kind in ("nutzung", "abrechnung"):
            for fmt, version in (("pdf", "1.0"), ("xlsx", "1.0"), ("pdf", "1.1")):
                run(f"{tenant} {kind} {fmt} {version}", export, args.out, tenant, kind, fmt, version, name)
    print("Sichtprüfung separat dokumentieren. PDF-Seiten und Signets visuell vergleichen.")
    return int(any(item["status"] != "OK" for item in records))


if __name__ == "__main__":
    sys.exit(main())
