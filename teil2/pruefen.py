"""Vertragstest gegen den laufenden Teil-2-Dienst mit denselben lokalen Demoprofilen."""
import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from xml.etree import ElementTree as ET

from demo_token import token

NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def fetch(base, path, profile=None, payload=None):
    headers = {"Accept": "*/*"}
    if profile:
        headers["Authorization"] = "Bearer " + token(profile)
    if payload is not None:
        headers["Content-Type"] = "application/json"
    request = Request(base + path, headers=headers,
                      data=None if payload is None else json.dumps(payload).encode())
    try:
        response = build_opener(ProxyHandler({})).open(request, timeout=60)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers, response.read()


def payload(kind="abrechnung", fmt="pdf", subject="K-17", version="1.0", month="2026-11"):
    field = "customerId" if kind == "abrechnung" else "personId"
    return {field: subject, "format": fmt, "month": month, "templateVersion": version}


def book_cells(data):
    """Liest echte Werte einschließlich ihres OOXML-Zelltyps aus allen Arbeitsblättern."""
    with zipfile.ZipFile(io.BytesIO(data)) as book:
        check(book.testzip() is None, "XLSX ist beschädigt")
        strings = []
        if "xl/sharedStrings.xml" in book.namelist():
            strings = ["".join(item.itertext()) for item in
                       ET.fromstring(book.read("xl/sharedStrings.xml")).findall("s:si", NS)]
        rows = []
        for name in sorted(book.namelist()):
            if not re.fullmatch(r"xl/worksheets/sheet[0-9]+\.xml", name):
                continue
            sheet = ET.fromstring(book.read(name))
            for row in sheet.findall(".//s:sheetData/s:row", NS):
                parsed = []
                for cell in row.findall("s:c", NS):
                    typ = cell.get("t", "n")
                    value = cell.findtext("s:v", "", NS)
                    if typ == "s":
                        value = strings[int(value)]
                    elif typ == "inlineStr":
                        value = "".join(cell.find("s:is", NS).itertext())
                    elif typ == "n" and value:
                        value = Decimal(value)
                    parsed.append((cell.get("r"), typ, value))
                rows.append(parsed)
        return rows


def numbers(row):
    return [value for _, typ, value in row if typ == "n" and isinstance(value, Decimal)]


def values(row):
    return [value for _, _, value in row]


def text_pdf(pdf):
    check(pdf.startswith(b"%PDF-"), "Falsche PDF-Signatur")
    meta = subprocess.check_output(["pdfinfo", "-"], input=pdf).decode()
    check("List & Label" in meta, "LLCP muss das PDF erzeugen")
    return subprocess.check_output(["pdftotext", "-layout", "-", "-"], input=pdf).decode()


def run(base):
    def get(path, profile=None, body=None, expected=200):
        status, hdr, data = fetch(base, path, profile, body)
        check(status == expected, f"{profile} {path}: HTTP {status}, erwartet {expected}: {data[:160]!r}")
        return hdr, data

    by_kind = {kind: f"/api/reports/{kind}/render" for kind in ("abrechnung", "nutzung")}
    get("/healthz")
    get("/api/reports", expected=401)
    for profile, kinds in [("nordlicht-finanz", ["abrechnung"]), ("nordlicht-person", ["nutzung"]),
                           ("uferwerk-worker", ["abrechnung", "nutzung"])]:
        _, body = get("/api/reports", profile)
        check([item["kind"] for item in json.loads(body)] == kinds, "Katalog für " + profile)
    _, body = get("/api/reports/abrechnung/parameters", "nordlicht-finanz")
    params = json.loads(body)
    check("customerId" in params["required"] and {"1.0", "1.1"}.issubset(params["versions"]),
          "Parameter und Versionen")
    print("Katalog und Parameter je Rolle geprüft; ohne Anmeldung HTTP 401.")

    hdr, pdf = get(by_kind["abrechnung"], "nordlicht-finanz", payload())
    check(hdr.get_content_type() == "application/pdf", "PDF-Medientyp")
    first = text_pdf(pdf)
    for label in ["B-101", "B-102", "B-103"]:
        check(label in first, "Fehlende Rechnungsposition " + label)
    check("130,00" in first and "U-101" not in first and "B-104" not in first, "Nordlicht-Abrechnung")
    metadata_url = "/api/exports/" + hdr["X-Report-Id"]
    _, body = get(metadata_url + "/metadata", "nordlicht-finanz")
    m = json.loads(body)
    expected = {"tenant": "nordlicht", "subject": "K-17", "month": "2026-11",
                "kind": "abrechnung", "format": "pdf", "templateVersion": "1.0",
                "dataVersion": "demo-2026-12-01-r1", "sha256": hashlib.sha256(pdf).hexdigest()}
    for key, value in expected.items():
        check(m[key] == value, "Metadaten: " + key)
    _, stored = get(metadata_url + "/file", "nordlicht-finanz")
    check(stored == pdf, "Erneut geladene Datei unterscheidet sich")
    get(metadata_url + "/file", "uferwerk-finanz", expected=404)
    get(metadata_url + "/metadata", "nordlicht-person", expected=404)
    print("PDF Nordlicht K-17: drei Novemberbuchungen, 130,00 EUR. Metadaten, Hash und Eigentümer geprüft.")

    _, alternate = get(by_kind["abrechnung"], "uferwerk-finanz", payload(version="1.1"))
    other = text_pdf(alternate)
    check("U-101" in other and "47,50" in other and "B-101" not in other, "Uferwerk-Kundenkontext")
    _, alternate_nord = get(by_kind["abrechnung"], "nordlicht-finanz", payload(version="1.1"))
    text_v11 = text_pdf(alternate_nord)
    check(text_v11 != first and "130,00" in text_v11, "Version 1.1 muss sichtbar vom ersten Layout abweichen")
    get(by_kind["abrechnung"], "nordlicht-person", payload(), expected=403)
    get(by_kind["nutzung"], "nordlicht-person", payload("nutzung", "pdf", "P-2"), expected=403)
    _, own_pdf = get(by_kind["nutzung"], "nordlicht-person", payload("nutzung", "pdf", "P-1"))
    personal = text_pdf(own_pdf)
    check("B-101" in personal and "B-103" in personal and "B-102" not in personal, "Personenfilter")
    print("Uferwerk K-17: 47,50 EUR. Eigene Nutzung enthält B-101 und B-103. Andere Person: HTTP 403.")

    xhdr, xfile = get(by_kind["abrechnung"], "nordlicht-finanz", payload(fmt="xlsx"))
    check(xhdr.get_content_type() == XLSX and xfile.startswith(b"PK"), "XLSX-Medientyp/Signatur")
    rows = book_cells(xfile)
    for booking, count, price, amount in [("B-101",2,49,98),("B-102",1,32,32),("B-103",1,49,0)]:
        matches = [row for row in rows if booking in values(row)]
        check(len(matches) == 1, "XLSX-Position " + booking)
        cells = {re.match(r"[A-Z]+", addr).group(): (typ, value)
                 for addr, typ, value in matches[0]}
        expected = [("n", Decimal(n)) for n in (count, price, amount)]
        observed = [cells.get(column) for column in "EFG"]
        check(observed == expected, f"OOXML-Zellen E/F/G für {booking}: {observed}")
    check(any(Decimal(130) in numbers(row) for row in rows), "Numerische Gesamtsumme fehlt")
    check(all("U-101" not in values(row) and "B-104" not in values(row) for row in rows), "XLSX-Filter")
    _, cents_file = get(by_kind["abrechnung"], "uferwerk-finanz", payload(fmt="xlsx"))
    cents_rows = book_cells(cents_file)
    check(any("U-101" in values(row) and Decimal("17.5") in numbers(row)
              and Decimal("35.0") in numbers(row) for row in cents_rows), "Teilbeträge in Euro")
    check(any(Decimal("47.5") in numbers(row) for row in cents_rows), "Dezimaler Gesamtbetrag")
    _, own_xlsx = get(by_kind["nutzung"], "nordlicht-person", payload("nutzung", "xlsx", "P-1"))
    own_rows = book_cells(own_xlsx)
    check(any("B-101" in values(row) and Decimal(2) in numbers(row) for row in own_rows)
          and all("B-102" not in values(row) for row in own_rows), "Personen-XLSX")
    print("XLSX: OOXML-Zahlen für Menge, Preis und Betrag; Summen 130 und 47,5. Personenfilter geprüft.")

    _, incomplete = get(by_kind["abrechnung"], "nordlicht-finanz", payload(subject="K-23"), 422)
    check("B-201" in json.loads(incomplete)["detail"], "Fachlicher Fehler")
    get(by_kind["abrechnung"], "nordlicht-finanz", payload(version="0.9"), 400)
    get(by_kind["abrechnung"], "nordlicht-finanz", payload(month="2026-13"), 400)
    get(by_kind["abrechnung"], "nordlicht-finanz", payload(subject="K-0"), 404)
    get(by_kind["abrechnung"], "nordlicht-finanz", payload(month="2025-11"), 404)
    print("Unbekannte Version/Monat 400, keine Buchungen 404, fehlender Preis 422.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5082")
    try:
        run(parser.parse_args().url.rstrip("/"))
    except (AssertionError, KeyError) as error:
        sys.exit(f"FEHLER: {error}")
