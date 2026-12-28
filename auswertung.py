"""Unabhängige Auswertung eines gegenproben-Laufs ohne laufenden Dienst.

PDF: Poppler (pdfinfo, pdftotext -layout/-raw, pdfimages). XLSX: zipfile und xml.etree.
Vergleicht eingebettete Signets pixelgenau mit den Referenz-PNGs, prüft Wasserzeichen, Preisfreiheit
der persönlichen Übersicht, ausgeblendete Blätter/Spalten, Revisionen und optional einen zweiten Lauf.
"""
import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile
import zlib
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
SIGNETS = ROOT / "teil2" / "vorlagen" / "signets"
NS = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
TRIAL = "List&LabelCPTrialVersion"
NAMES = ("Nordlicht", "Uferwerk", "Nordstern")
MONEY = re.compile(r"\d+,\d{2}")
results = []


def record(check, ok, evidence, detail=""):
    results.append({"pruefung": check, "status": "OK" if ok else "FEHLER", "beleg": evidence, "detail": detail})


def png_pixels(path):
    """Minimaler PNG-Decoder für 8-Bit-RGB/RGBA ohne Interlacing. Liefert (Breite, Höhe, RGB-Bytes)."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path}: keine PNG-Datei")
    pos, idat, header = 8, b"", None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat += chunk
        pos += 12 + length
    width, height, depth, colour, _, _, interlace = header
    if depth != 8 or colour not in (2, 6) or interlace:
        raise ValueError(f"{path}: nicht unterstütztes PNG-Format {header}")
    bpp = 3 if colour == 2 else 4
    raw, stride, out, prev = zlib.decompress(idat), width * bpp, bytearray(), bytearray(width * bpp)
    for y in range(height):
        filt, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b, c = prev[i], prev[i - bpp] if i >= bpp else 0
            if filt == 1: line[i] = (line[i] + a) & 255
            elif filt == 2: line[i] = (line[i] + b) & 255
            elif filt == 3: line[i] = (line[i] + (a + b) // 2) & 255
            elif filt == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        out += line if bpp == 3 else bytes(v for j, v in enumerate(line) if j % 4 != 3)
    return width, height, bytes(out)


def run(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True).stdout.decode("utf-8")


def norm_lines(text):
    return [" ".join(line.split()) for line in text.splitlines() if line.strip()]


def parse_name(path):
    m = re.fullmatch(r"(nordlicht|uferwerk)-(abrechnung|nutzung)-(K-17|P-1)-2026-11-v(1\.[01])\.(pdf|xlsx)", path.name)
    return m.groups() if m else None


def business_lines(lines):
    return [l for l in lines if re.search(r"\b[BU]-\d+\b", l) or l.split()[0] in ("Gesamt", "Genutzt")]


def inspect_pdf(path, names, info):
    tenant, kind, subject, version, _ = parse_name(path)
    rel = path.name
    meta = run("pdfinfo", str(path))
    selected = [l for l in meta.splitlines() if l.split(":")[0] in ("Producer", "Pages", "Page size", "PDF version")]
    path.with_suffix(".pdfinfo.txt").write_text("\n".join(selected) + "\n", encoding="utf-8")
    pages = int(re.search(r"^Pages:\s+(\d+)", meta, re.M).group(1))
    record(f"{rel}: LLCP-Produzent, A4", "List & Label" in meta and "595 x 842" in meta, rel[:-4] + ".pdfinfo.txt")
    raw_pages = run("pdftotext", "-raw", str(path), "-").rstrip("\f").split("\f")
    path.with_suffix(".raw.txt").write_text("\f".join(raw_pages), encoding="utf-8")
    marks = [TRIAL in re.sub(r"\s+", "", p) for p in raw_pages]
    record(f"{rel}: Testwasserzeichen auf jeder Seite (pdftotext -raw)", len(marks) == pages and all(marks),
           rel[:-4] + ".raw.txt", f"{sum(marks)}/{pages} Seiten")
    lines = norm_lines(path.with_suffix(".txt").read_text(encoding="utf-8"))
    sender = names[tenant]
    record(f"{rel}: Absender {sender}, kein fremder Absender",
           sender in lines and not any(l in set(NAMES) - {sender} for l in lines), rel[:-4] + ".txt")
    # Eingebettete Bilder: genau ein Signet je Seite, pixelgleich mit dem Mandanten-PNG.
    listing = run("pdfimages", "-list", str(path)).splitlines()[2:]
    folder = path.parent / (path.stem + ".bilder")
    folder.mkdir(exist_ok=True)
    run("pdfimages", "-png", "-p", str(path), str(folder / "bild"))
    extracted = sorted(folder.glob("*.png"))
    reference = png_pixels(SIGNETS / f"{tenant}.png")
    foreign = png_pixels(SIGNETS / ("uferwerk.png" if tenant == "nordlicht" else "nordlicht.png"))
    same = [png_pixels(p) == reference for p in extracted]
    record(f"{rel}: eingebettetes Signet pixelgleich mit signets/{tenant}.png",
           len(listing) == pages and len(extracted) == pages and all(same)
           and not any(png_pixels(p) == foreign for p in extracted),
           f"{folder.name}/", f"{len(extracted)} Bild(er), Liste: {[' '.join(l.split()[:5]) for l in listing]}")
    info[rel] = {"lines": lines, "business": business_lines(lines), "signets": [png_pixels(p) for p in extracted]}
    if kind == "nutzung":
        text = "\n".join(lines)
        bad = [w for w in ("EUR", "Preis", "Betrag", "Gesamt") if w in text] + MONEY.findall(text)
        record(f"{rel}: persönliche Übersicht ohne Preise und Beträge", not bad, rel[:-4] + ".txt", str(bad))
        header = [l for l in lines if l.startswith("Buchung")]
        record(f"{rel}: Spalten genau Buchung Standort Leistung Status Menge",
               header == ["Buchung Standort Leistung Status Menge"], rel[:-4] + ".txt", str(header))


def inspect_xlsx(path, names):
    tenant, kind, *_ = parse_name(path)
    rel = path.name
    report = {}
    with zipfile.ZipFile(path) as book:
        parts = sorted(book.namelist())
        report["teile"] = parts
        wb = ET.fromstring(book.read("xl/workbook.xml"))
        sheets = [{"name": s.get("name"), "state": s.get("state", "visible")} for s in wb.findall(".//s:sheet", NS)]
        report["blaetter"] = sheets
        report["definedNames"] = ["".join(d.itertext()) for d in wb.findall(".//s:definedName", NS)]
        sheet_parts = [p for p in parts if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", p)]
        hidden_cols, hidden_rows, headers, used_cols, numeric = [], [], [], set(), []
        for part in sheet_parts:
            root = ET.fromstring(book.read(part))
            hidden_cols += [c.attrib for c in root.findall(".//s:cols/s:col", NS) if c.get("hidden") in ("1", "true")]
            hidden_rows += [r.get("r") for r in root.findall(".//s:sheetData/s:row", NS) if r.get("hidden") in ("1", "true")]
            headers += [ET.tostring(h, encoding="unicode") for h in root.findall(".//s:headerFooter", NS)]
            for c in root.findall(".//s:c", NS):
                used_cols.add(re.match(r"[A-Z]+", c.get("r")).group())
                if c.get("t", "n") == "n" and c.findtext("s:v", "", NS):
                    numeric.append((c.get("r"), c.findtext("s:v", "", NS)))
        all_text = "".join(book.read(p).decode("utf-8", "replace") for p in parts if p.endswith((".xml", ".rels")))
        report.update(ausgeblendeteSpalten=hidden_cols, ausgeblendeteZeilen=hidden_rows, kopfFusszeilen=headers,
                      genutzteSpalten=sorted(used_cols), zahlenzellen=numeric)
    record(f"{rel}: genau ein sichtbares Arbeitsblatt, keine ausgeblendeten Blätter/Spalten/Zeilen",
           len(sheets) == 1 and sheets[0]["state"] == "visible" and not hidden_cols and not hidden_rows,
           rel + ".struktur.json", json.dumps(sheets, ensure_ascii=False))
    # Korrektur nach erstem Lauf: LLCP legt in der Evaluierung eine Zeichnung mit dem Testwasserzeichen an.
    # Diese Form ist zulässig. Bilder (pic/blip), Mediendateien und jede andere Form gelten weiter als Fehler.
    media = [p for p in parts if p.startswith("xl/media/")]
    shapes, pictures, shape_texts = [], 0, []
    with zipfile.ZipFile(path) as book:
        for part in (p for p in parts if re.fullmatch(r"xl/drawings/drawing\d+\.xml", p)):
            xml = book.read(part).decode("utf-8")
            pictures += len(re.findall(r"<xdr:pic\b|<a:blip\b", xml))
            shapes += re.findall(r'<xdr:cNvPr [^>]*name="([^"]*)"', xml)
            shape_texts += re.findall(r"<a:t>([^<]*)</a:t>", xml)
    watermark_only = all(s.startswith("TrialWatermark") for s in shapes) and \
        all(t == "List &amp; Label CP Trial Version" for t in shape_texts)
    report.update(zeichnungsformen=shapes, zeichnungstexte=shape_texts, bilder=pictures, medien=media)
    letter = [n for n in NAMES if n in all_text] + [w for w in ("Vorlagenstand", "Berichtsmonat") if w in all_text]
    record(f"{rel}: kein Briefkopf, kein Signet, keine Kopf-/Fußzeile in der Tabelle",
           not media and not pictures and watermark_only and not headers and not letter,
           rel + ".struktur.json", f"Medien {media}, Bilder {pictures}, Formen {shapes}, Texte {letter}")
    record(f"{rel}: Testwasserzeichen als Zeichnungsform (Beobachtung)", bool(shapes) and watermark_only,
           rel + ".struktur.json", f"{shapes}")
    if kind == "nutzung":
        cells = json.loads(path.with_suffix(".cells.json").read_text(encoding="utf-8"))
        titles = [c[2] for c in cells[0]] if cells else []
        flat = [c for row in cells for c in row]
        strings = " ".join(str(c[2]) for c in flat)
        record(f"{rel}: Kopfzeile genau Buchung Standort Leistung Status Menge, nur Spalten A–E",
               titles == ["Buchung", "Standort", "Leistung", "Status", "Menge"] and set(used_cols) <= set("ABCDE"),
               rel[:-5] + ".cells.json", f"{titles}, Spalten {sorted(used_cols)}")
        record(f"{rel}: keine Preise/Beträge, Zahlen nur in Spalte E",
               all(re.match(r"E\d+$", a) for a, _ in numeric) and not any(w in strings for w in ("EUR", "Preis", "Betrag")),
               rel[:-5] + ".cells.json", str(numeric))
    (path.parent / (rel + ".struktur.json")).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8")


def compare_revisions(info):
    for tenant in ("nordlicht", "uferwerk"):
        for kind, subject in (("abrechnung", "K-17"), ("nutzung", "P-1")):
            a = info[f"{tenant}-{kind}-{subject}-2026-11-v1.0.pdf"]
            b = info[f"{tenant}-{kind}-{subject}-2026-11-v1.1.pdf"]
            ok = ("2026-11 | Vorlagenstand 1.0" in a["lines"] and "Berichtsmonat 2026-11 | Vorlagenstand 1.1" in b["lines"]
                  and not any("Berichtsmonat" in l for l in a["lines"]) and a["business"] == b["business"])
            record(f"Revision {tenant} {kind}: Kopfzeilen 1.0/1.1, gleiche Buchungs- und Summenzeilen", ok,
                   f"{tenant}-{kind}-{subject}-2026-11-v1.0.txt / v1.1.txt", json.dumps(a["business"], ensure_ascii=False))


def compare_runs(info, other_dir, names, other_names):
    for rel, mine in sorted(info.items()):
        other_txt = other_dir / rel.replace(".pdf", ".txt")
        theirs = norm_lines(other_txt.read_text(encoding="utf-8"))
        tenant = rel.split("-")[0]
        swapped = [l.replace(names[tenant], other_names[tenant]) if l == names[tenant] else l for l in mine["lines"]]
        record(f"Laufvergleich {rel}: Buchungen/Summen gleich, Absender {other_names[tenant]} -> {names[tenant]}",
               business_lines(theirs) == mine["business"] and swapped == theirs, f"{other_dir.name}/{rel[:-4]}.txt")
        folder = other_dir / (Path(rel).stem + ".bilder")
        record(f"Laufvergleich {rel}: Signet pixelgleich mit dem Vergleichslauf",
               [png_pixels(p) for p in sorted(folder.glob("*.png"))] == mine["signets"], f"{other_dir.name}/{folder.name}/")
    for cells in sorted(other_dir.glob("*.cells.json")):
        mine_cells = json.loads((OUT / cells.name).read_text(encoding="utf-8"))
        record(f"Laufvergleich {cells.name}: Zelladressen, Typen und Werte identisch",
               mine_cells == json.loads(cells.read_text(encoding="utf-8")), cells.name)


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lauf", type=Path)
    parser.add_argument("--nordlicht-name", default="Nordlicht")
    parser.add_argument("--uferwerk-name", default="Uferwerk")
    parser.add_argument("--vergleich", type=Path, help="Früherer Lauf (bereits ausgewertet) für den Laufvergleich")
    parser.add_argument("--vergleich-nordlicht-name", default="Nordlicht")
    args = parser.parse_args()
    OUT = args.lauf
    names = {"nordlicht": args.nordlicht_name, "uferwerk": args.uferwerk_name}
    info = {}
    pdfs, books = sorted(OUT.glob("*.pdf")), sorted(OUT.glob("*.xlsx"))
    record("Vollständigkeit: 8 PDFs und 4 XLSX", len(pdfs) == 8 and len(books) == 4, OUT.name, f"{len(pdfs)}/{len(books)}")
    for path in pdfs:
        inspect_pdf(path, names, info)
    for path in books:
        inspect_xlsx(path, names)
    compare_revisions(info)
    if args.vergleich:
        compare_runs(info, args.vergleich, names, {"nordlicht": args.vergleich_nordlicht_name, "uferwerk": "Uferwerk"})
    (OUT / "auswertung.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    failed = [r for r in results if r["status"] != "OK"]
    for r in failed:
        print("FEHLER", r["pruefung"], r["detail"])
    print(f"{len(results) - len(failed)}/{len(results)} Prüfungen OK")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
