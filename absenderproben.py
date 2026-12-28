"""Gegenproben für den konfigurierbaren Absendernamen (senderName) in Teil 2.

Nur gegen die eigene, mit REPORT_TEMPLATE_DIR gestartete lokale Instanz ausführen.

  faelle  --vorlagen DIR --out NEU   Altkatalog ohne senderName, ungültige Namen und Request-Manipulation
                                     auf Wegwerfkatalogen. Stellt den Standardkatalog immer wieder her.
  frueher --referenz LAUF --out NEU  Lädt die Exporte eines früheren gegenproben-Laufs erneut und
                                     vergleicht sie Byte für Byte mit den damals gespeicherten Dateien.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import serie

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "teil2"))
from pruefen import XLSX, check, fetch, payload, text_pdf

BASE = serie.SERVICES["teil2"].url
PROBLEM = "application/problem+json"
DEFAULTS = {"nordlicht": "Nordlicht", "uferwerk": "Uferwerk"}


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def lines_of(pdf):
    return [" ".join(line.split()) for line in text_pdf(pdf).splitlines() if line.strip()]


def replace_atomically(directory, data):
    """Schreibt den Katalog neben das Original und tauscht ihn per rename aus."""
    tmp = directory / "repository.json.neu"
    tmp.write_bytes(data)
    os.replace(tmp, directory / "repository.json")


def export_count():
    # Nur lesend: Anzahl gespeicherter Exporte in der lokalen Demo-Datenbank dieser Instanz.
    db = serie.STATE / "teil2" / "daten" / "teil2.sqlite"
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as con:
        return con.execute("SELECT COUNT(*) FROM Export").fetchone()[0]


def render(tenant, kind="abrechnung", fmt="pdf", body=None):
    role, subject = ("person", "P-1") if kind == "nutzung" else ("finanz", "K-17")
    return fetch(BASE, f"/api/reports/{kind}/render", f"{tenant}-{role}",
                 body if body is not None else payload(kind, fmt, subject, "1.0", "2026-11"))


def expect_sender(folder, label, tenant, kind, name):
    status, headers, data = render(tenant, kind)
    check(status == 200, f"{label}: HTTP {status}, erwartet 200")
    (folder / f"{label}.pdf").write_bytes(data)
    lines = lines_of(data)
    (folder / f"{label}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    check(name in lines, f"{label}: Absender {name} fehlt")
    others = {"Nordlicht", "Uferwerk", "Nordstern"} - {name}
    check(not any(line in others for line in lines), f"{label}: fremder Absender im Dokument")
    return {"status": status, "absender": name, "id": headers.get("X-Report-Id")}


def expect_problem(folder, label, tenant, kind, fragment):
    before = export_count()
    status, headers, data = render(tenant, kind)
    (folder / f"{label}.antwort").write_bytes(data)
    check(status == 500, f"{label}: HTTP {status}, erwartet 500")
    check(headers.get_content_type() == PROBLEM, f"{label}: Medientyp {headers.get_content_type()}")
    check(not data.startswith(b"%PDF") and not data.startswith(b"PK"), f"{label}: Antwort enthält ein Dokument")
    check(headers.get("X-Report-Id") is None, f"{label}: Export-ID trotz Fehler")
    problem = json.loads(data)
    check(fragment in problem.get("detail", "") and tenant in problem.get("detail", ""),
          f"{label}: unklare Begründung {problem.get('detail')!r}")
    check(export_count() == before, f"{label}: Export wurde trotz Fehler gespeichert")
    return {"status": status, "contentType": headers.get_content_type(), "detail": problem["detail"],
            "gespeicherteExporteVorher": before, "gespeicherteExporteNachher": export_count()}


def faelle(args):
    directory = args.vorlagen.resolve()
    owned = serie.owned("teil2")
    check(owned, "Zuerst python3 serie.py start teil2 mit REPORT_TEMPLATE_DIR starten.")
    # Nur den einen Eintrag aus der Prozessumgebung lesen, keine weiteren Variablen anzeigen.
    environ = Path(f"/proc/{owned['pid']}/environ").read_bytes().split(b"\0")
    configured = [e.split(b"=", 1)[1].decode() for e in environ if e.startswith(b"REPORT_TEMPLATE_DIR=")]
    check(configured == [str(directory)], "Der laufende Dienst verwendet ein anderes Vorlagenverzeichnis.")
    args.out.mkdir(parents=True, exist_ok=False)
    catalog_path = directory / "repository.json"
    original = catalog_path.read_bytes()
    (args.out / "repository.standard.json").write_bytes(original)
    default = json.loads(original)
    for tenant, name in DEFAULTS.items():
        check(default["brands"][tenant].get("senderName") == name, f"Ausgangskatalog {tenant}")
    records = []

    def case(label, variant, checks, raw=None):
        # variant: Katalog als Python-Objekt. raw: exakte Bytes (für doppelte Schlüssel oder das Original).
        folder = args.out / label
        folder.mkdir()
        record = {"fall": label}
        try:
            if raw is not None or variant is not None:
                data = raw if raw is not None else (json.dumps(variant, ensure_ascii=False, indent=2) + "\n").encode()
                (folder / "repository.json").write_bytes(data)
                replace_atomically(directory, data)
                check(catalog_path.read_bytes() == data, f"{label}: Katalog nicht wie geschrieben aktiv")
            record["ergebnisse"] = [action(folder) for action in checks]
            record["status"] = "OK"
        except (AssertionError, KeyError, ValueError, OSError, subprocess.CalledProcessError) as error:
            record.update(status="FEHLER", detail=str(error))
        records.append(record)
        save_json(args.out / "pruefungen.json", records)
        print(label, record["status"], record.get("detail", ""), flush=True)

    def with_name(tenant, value, drop=False):
        variant = copy.deepcopy(default)
        if drop:
            variant["brands"][tenant].pop("senderName")
        else:
            variant["brands"][tenant]["senderName"] = value
        return variant

    try:
        legacy = copy.deepcopy(default)
        for tenant in DEFAULTS:
            legacy["brands"][tenant].pop("senderName")
        case("altkatalog-ohne-sendername", legacy, [
            lambda f: expect_sender(f, "nordlicht-abrechnung", "nordlicht", "abrechnung", "Nordlicht"),
            lambda f: expect_sender(f, "nordlicht-nutzung", "nordlicht", "nutzung", "Nordlicht"),
            lambda f: expect_sender(f, "uferwerk-abrechnung", "uferwerk", "abrechnung", "Uferwerk"),
            lambda f: expect_sender(f, "uferwerk-nutzung", "uferwerk", "nutzung", "Uferwerk")])
        invalid = [
            ("leer", "", "ist leer"),
            ("nur-leerraum", "   ", "ist leer"),
            ("null", None, "muss eine Zeichenkette sein"),
            ("zahl", 42, "muss eine Zeichenkette sein"),
            ("fuehrender-leerraum", " Nordlicht", "Leerraum"),
            ("steuerzeichen", "Nord\u0007licht", "Steuer- oder Formatzeichen"),
            ("bidi-formatzeichen", "Nord\u202elicht", "Steuer- oder Formatzeichen"),
            ("zu-lang", "N" * 81, "länger als 80"),
        ]
        for label, value, fragment in invalid:
            case(f"nordlicht-ungueltig-{label}", with_name("nordlicht", value), [
                lambda f, fr=fragment: expect_problem(f, "nordlicht-abrechnung", "nordlicht", "abrechnung", fr),
                lambda f, fr=fragment: expect_problem(f, "nordlicht-nutzung", "nordlicht", "nutzung", fr),
                # Kein Rückgriff auf andere Mandanten: Uferwerk bleibt unverändert nutzbar.
                lambda f: expect_sender(f, "uferwerk-abrechnung", "uferwerk", "abrechnung", "Uferwerk")])
        case("uferwerk-ungueltig-leer", with_name("uferwerk", ""), [
            lambda f: expect_problem(f, "uferwerk-abrechnung", "uferwerk", "abrechnung", "ist leer"),
            lambda f: expect_sender(f, "nordlicht-abrechnung", "nordlicht", "abrechnung", "Nordlicht")])

        # Doppelte Schlüssel lassen sich mit einem dict nicht ausdrücken. Deshalb roher JSON-Text:
        # Ein Platzhalterwert wird textuell durch zwei Schlüssel-Wert-Paare ersetzt.
        def duplicate_fixture(pairs):
            marker = "__DOPPELTER_SCHLUESSEL__"
            text = json.dumps(with_name("nordlicht", marker), ensure_ascii=False, indent=2) + "\n"
            needle = f'"senderName": "{marker}"'
            check(text.count(needle) == 1, "Platzhalter für doppelten Schlüssel nicht eindeutig")
            text = text.replace(needle, ", ".join(f'"{key}": "{value}"' for key, value in pairs))
            data = text.encode("utf-8")
            # Nachweis, dass beide Schlüssel im Rohtext erhalten sind (ein dict würde sie zusammenfassen).
            seen = []
            def hook(items):
                if any(key == "id" and value == default["brands"]["nordlicht"]["id"] for key, value in items):
                    seen.extend(items)
                return dict(items)
            json.loads(data, object_pairs_hook=hook)
            names = [(key, value) for key, value in seen if key.lower() == "sendername"]
            check(names == list(pairs), f"Rohfixture enthält nicht beide Schlüssel: {names}")
            return data, names

        for label, pairs in (("doppelt-gleich", [("senderName", "Nordlicht"), ("senderName", "Nordglanz")]),
                             ("doppelt-gross-klein", [("senderName", "Nordlicht"), ("SenderName", "Nordglanz")])):
            data, names = duplicate_fixture(pairs)
            fragment = "senderName für Mandant nordlicht ist mehrfach angegeben"
            case(f"nordlicht-{label}", None, [
                lambda f, n=names: {"schluesselImRohtext": n},
                lambda f: expect_problem(f, "nordlicht-abrechnung", "nordlicht", "abrechnung", fragment),
                lambda f: expect_problem(f, "nordlicht-nutzung", "nordlicht", "nutzung", fragment),
                lambda f: expect_sender(f, "uferwerk-abrechnung", "uferwerk", "abrechnung", "Uferwerk"),
                lambda f: expect_sender(f, "uferwerk-nutzung", "uferwerk", "nutzung", "Uferwerk")], raw=data)

        def tampered(folder):
            # Positivkontrolle mit gültigem Katalog: derselbe Body ohne Zusatzfeld liefert ein PDF.
            status, _, data = render("nordlicht", body=payload("abrechnung", "pdf", "K-17", "1.0", "2026-11"))
            check(status == 200 and data.startswith(b"%PDF"), f"Kontrollabruf ohne Zusatzfeld: HTTP {status}")
            results = [{"feld": None, "status": status}]
            for field, value in (("senderName", "Fremd"), ("tenant", "uferwerk"),
                                 ("signet", "afa6d72e-3394-46e5-9f3c-322f42c5f582"), ("path", "../x.png")):
                body = payload("abrechnung", "pdf", "K-17", "1.0", "2026-11") | {field: value}
                status, headers, data = render("nordlicht", body=body)
                check(status == 400 and not data.startswith(b"%PDF"), f"Feld {field}: HTTP {status}")
                results.append({"feld": field, "status": status})
            return results
        # Mit den exakten Originalbytes, also einem gültigen Katalog, nicht mit dem zuletzt aktiven Wegwerfkatalog.
        case("request-body-ohne-einfluss", None, [tampered], raw=original)
    finally:
        replace_atomically(directory, original)
    restored = catalog_path.read_bytes()
    check(restored == original, "Standardkatalog nicht wiederhergestellt")
    case("standard-wiederhergestellt", None, [
        lambda f: {"sha256": hashlib.sha256(restored).hexdigest()},
        lambda f: expect_sender(f, "nordlicht-abrechnung", "nordlicht", "abrechnung", "Nordlicht"),
        lambda f: expect_sender(f, "nordlicht-nutzung", "nordlicht", "nutzung", "Nordlicht"),
        lambda f: expect_sender(f, "uferwerk-abrechnung", "uferwerk", "abrechnung", "Uferwerk"),
        lambda f: expect_sender(f, "uferwerk-nutzung", "uferwerk", "nutzung", "Uferwerk")])
    return int(any(r["status"] != "OK" for r in records))


def frueher(args):
    check(serie.owned("teil2"), "Zuerst python3 serie.py start teil2 ausführen.")
    args.out.mkdir(parents=True, exist_ok=False)
    records = []
    for meta_path in sorted(args.referenz.glob("*.metadata.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        original = (args.referenz / meta_path.name.removesuffix(".metadata.json")).read_bytes()
        profile = meta["tenant"] + ("-finanz" if meta["kind"] == "abrechnung" else "-person")
        url = "/api/exports/" + meta["id"]
        status, headers, data = fetch(BASE, url + "/file", profile)
        mstatus, _, mraw = fetch(BASE, url + "/metadata", profile)
        record = {"datei": meta_path.name.removesuffix(".metadata.json"), "profil": profile, "id": meta["id"],
                  "http": status, "sha256Original": hashlib.sha256(original).hexdigest(),
                  "sha256Abruf": hashlib.sha256(data).hexdigest(), "bytegleich": data == original,
                  "metadatenUnveraendert": mstatus == 200 and json.loads(mraw) == meta}
        record["status"] = "OK" if status == 200 and record["bytegleich"] and record["metadatenUnveraendert"] \
            and record["sha256Abruf"] == meta["sha256"] else "FEHLER"
        records.append(record)
        print(record["datei"], record["status"], flush=True)
    save_json(args.out / "fruehere-exporte.json", records)
    check(len(records) == 12, f"{len(records)} statt 12 frühere Exporte")
    return int(any(r["status"] != "OK" for r in records))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="aktion", required=True)
    one = commands.add_parser("faelle")
    one.add_argument("--vorlagen", type=Path, required=True)
    one.add_argument("--out", type=Path, required=True)
    two = commands.add_parser("frueher")
    two.add_argument("--referenz", type=Path, required=True)
    two.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    os.environ["REPORT_JWT_KEY"] = serie.environment("teil2")["REPORT_JWT_KEY"]
    try:
        return faelle(args) if args.aktion == "faelle" else frueher(args)
    except AssertionError as error:
        print("FEHLER:", error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
