"""Prüft die HTTP-Antworten und liest das ausgelieferte PDF mit Poppler."""
import argparse
import json
import re
import subprocess
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("base", nargs="?", default="http://127.0.0.1:5080")
parser.add_argument("--renderer", choices=("listlabel", "referenz"), default="listlabel")
args = parser.parse_args()
base = args.base
http = build_opener(ProxyHandler({}))


def require(condition, message):
    if not condition:
        raise SystemExit("FEHLER: " + message)


def get(customer, month):
    try:
        response = http.open(f"{base.rstrip('/')}/abrechnungen/{customer}/{month}.pdf",
                             timeout=15)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.headers.get_content_type(), response.read()


def text_of(pdf, mode="-layout"):
    return subprocess.run(["pdftotext", mode, "-", "-"], input=pdf,
                          check=True, capture_output=True).stdout.decode("utf-8")


def pages_of(pdf, mode="-layout"):
    return text_of(pdf, mode).rstrip("\f").split("\f")


def verify_page(text, raw, site, page_no, expected_rows, subtotal):
    require(f"Standort {site}" in text, f"Standort {site} auf Seite {page_no}")
    require("V-7" in text and "K-17" in text and "2026-11" in text,
            "Berichtskopf")
    actual_ids = re.findall(r"^\s*(B-\d+)\b", text, re.MULTILINE)
    require(actual_ids == [row[0] for row in expected_rows],
            f"Buchungen Seite {page_no}: {actual_ids}")
    for expected in expected_rows:
        row = next(line for line in text.splitlines() if expected[0] in line)
        tokens = [token for token in row.split() if token != "EUR"]
        require(tokens == expected, f"Positionswerte: {row}")
    require(f"Zwischensumme {site}: {subtotal} EUR" in text, f"Summe {site}")
    if args.renderer == "listlabel":
        # Die Reihenfolge des diagonalen Textes ist nur in der Rohausgabe von Poppler stabil.
        watermark = re.sub(r"\s+", "", raw)
        require("List&LabelCPTrialVersion" in watermark, f"Testwasserzeichen Seite {page_no}")
    else:
        require(f"Seite {page_no} / 2" in text, f"Fußzeile Seite {page_no}")


status, kind, pdf = get("K-17", "2026-11")
require((status, kind) == (200, "application/pdf") and pdf.startswith(b"%PDF-"),
        "HTTP-Status, Medientyp oder PDF-Signatur")
metadata = subprocess.run(["pdfinfo", "-"], input=pdf, check=True,
                          capture_output=True).stdout.decode("utf-8")
producer = "List & Label" if args.renderer == "listlabel" else "PDFsharp"
require(any("Producer:" in line and producer in line for line in metadata.splitlines()),
        "PDF-Produzent " + producer)
pages = pages_of(pdf)
require(len(pages) == 2, f"{len(pages)} Seiten")
raw = pages_of(pdf, "-raw") if args.renderer == "listlabel" else pages
require(len(raw) == 2, f"{len(raw)} Seiten in der Rohausgabe")
verify_page(pages[0], raw[0], "Nord", 1, [
    ["B-101", "Werkstatt", "gebucht", "2", "49,00", "98,00"],
    ["B-103", "Werkstatt", "storniert", "1", "49,00", "0,00"]], "98,00")
verify_page(pages[1], raw[1], "Süd", 2, [
    ["B-102", "Beratung", "gebucht", "1", "32,00", "32,00"]], "32,00")
total = re.compile(r"^\s*Gesamt(?:betrag)?:\s*130,00 EUR", re.MULTILINE)
require(not total.search(pages[0]) and len(total.findall(pages[1])) == 1,
        "Gesamtbetrag genau einmal auf der letzten Seite")
print("200 application/pdf | 2 Seiten | Nord 98,00 | Süd 32,00 | Gesamt 130,00 EUR")

status, kind, body = get("K-23", "2026-11")
require((status, kind) == (422, "application/problem+json"), "Fehlerfall K-23")
problem = json.loads(body)
require(problem.get("status") == 422 and problem.get("detail") == "Buchung B-201: Preis fehlt.",
        "Diagnose zur fehlenden Preisreferenz")
print("422 application/problem+json | " + problem["detail"])

status, _, _ = get("K-17", "2026-13")
require(status == 400, "Monat 13")
status, _, _ = get("K-17", "2025-11")
require(status == 404, "Monat ohne Buchungen")
print("400 ungültiger Monat | 404 keine Buchungen")
