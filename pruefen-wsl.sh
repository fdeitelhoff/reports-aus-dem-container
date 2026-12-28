#!/bin/bash
# Vollständige Prüfsuite für Teil 2 unter WSL 2 / Linux (Evaluierungsmodus von LLCP).
#
# Aufruf im Projektstamm einer sauberen Kopie (ohne .serie/, bin/, obj/):
#   bash pruefen-wsl.sh
# Voraussetzungen: dotnet im PATH mit Microsoft.NETCore.App und Microsoft.AspNetCore.App >= 10.0.16
# (CVE-2026-128145), Python >= 3.9, Poppler, Fontconfig, DejaVu Sans, Arimo, freier Port 5082.
# Ausgabe: neues Verzeichnis $HOME/teil2-run.XXXXXXXX mit Belegen und logs/ (Exitcodes in logs/exitcodes.tsv).
# Exitcode: 0, wenn alle Schritte bestanden; sonst 1.
cd "$(dirname "$(readlink -f "$0")")" || exit 2
umask 077
unset LL_LICENSE REPORT_TEMPLATE_DIR
MIN_PATCH=16
FAILED=0

if [ -e .serie ] || [ -e teil2/bin ] || [ -e teil2/obj ]; then
  echo "Abbruch: Bitte in einer sauberen Kopie ohne .serie/, teil2/bin und teil2/obj starten." >&2; exit 2
fi
if ss -ltnH "sport = :5082" | grep -q .; then
  echo "Abbruch: Port 5082 ist belegt. Fremde Prozesse werden nicht beendet." >&2; exit 2
fi
for fw in Microsoft.NETCore.App Microsoft.AspNetCore.App; do
  patch=$(dotnet --list-runtimes | awk -v fw="$fw" '$1 == fw && $2 ~ /^10\.0\./ {split($2, v, "."); if (v[3] > max) max = v[3]} END {print max + 0}')
  if [ "$patch" -lt "$MIN_PATCH" ]; then
    echo "Abbruch: $fw 10.0.$patch gefunden, benötigt wird mindestens 10.0.$MIN_PATCH (CVE-2026-128145)." >&2; exit 2
  fi
done

run_dir="$(mktemp -d "$HOME/teil2-run.XXXXXXXX")"
LOG="$run_dir/logs"; mkdir -p "$LOG"
echo "run_dir=$run_dir"
step() {
  local name=$1; shift
  printf '$ %s\n' "$*" > "$LOG/$name.log"
  "$@" >> "$LOG/$name.log" 2>&1
  local rc=$?
  printf '%s\trc=%s\t%s\n' "$name" "$rc" "$*" >> "$LOG/exitcodes.tsv"
  printf '### %s  rc=%s\n' "$name" "$rc"
  tail -n "${TAIL:-4}" "$LOG/$name.log"
  [ "$rc" -eq 0 ] || FAILED=1
  return "$rc"
}
pid_of() { python3 -c 'import json; print(json.load(open(".serie/teil2/prozess.json"))["pid"])' 2>/dev/null; }
note() { echo "$*" | tee -a "$LOG/protokoll.txt"; }

TAIL=6 step s01-dotnet-version dotnet --version
TAIL=4 step s02-list-runtimes dotnet --list-runtimes
TAIL=6 step s03-build python3 serie.py build teil2 || { echo "Build fehlgeschlagen, Abbruch."; exit 1; }
TAIL=6 step s04-audit-vulnerable dotnet package list --project teil2/Reporting.Teil2.csproj --include-transitive --vulnerable --no-restore
TAIL=14 step s05-nuget-why-bcl dotnet nuget why teil2/Reporting.Teil2.csproj Microsoft.Bcl.Cryptography
# Isolierte .NET-Prüfung des dritten Mandanten gegen das gerade gebaute TemplateRepository.
step s06-katalogpruefung-restore dotnet restore pruefung/Katalogpruefung --locked-mode
TAIL=14 step s07-katalogpruefung dotnet run --no-restore --project pruefung/Katalogpruefung -c Release -- \
  teil2/bin/Release/net10.0/Reporting.Teil2.dll teil2/vorlagen

cp -a teil2/vorlagen "$run_dir/vorlagen"
export REPORT_TEMPLATE_DIR="$run_dir/vorlagen"
cp "$REPORT_TEMPLATE_DIR/repository.json" "$run_dir/original.json"
restore_catalog() {
  cp "$run_dir/original.json" "$REPORT_TEMPLATE_DIR/repository.json.neu" &&
    mv "$REPORT_TEMPLATE_DIR/repository.json.neu" "$REPORT_TEMPLATE_DIR/repository.json"
}
cleanup() {
  restore_catalog
  python3 serie.py stop teil2 > "$LOG/cleanup-stop.log" 2>&1
  echo "Aufräumen: Katalog wiederhergestellt, eigene Instanz gestoppt (rc=$?)."
}
trap cleanup EXIT

TAIL=3 step s08-start python3 serie.py start teil2 || { echo "Start fehlgeschlagen, Abbruch."; exit 1; }
PID=$(pid_of)
note "PID nach Start: $PID"
ss -ltnpH "sport = :5082" | sed -E 's/.*users:/users:/' | tee -a "$LOG/protokoll.txt"
# Tatsächlich geladene Laufzeit: versionierte Pfade aus /proc/PID/maps (nur relevante Einträge).
grep -oE '/[^ ]*/shared/Microsoft\.(NETCore|AspNetCore)\.App/[0-9.]+/(libcoreclr\.so|Microsoft\.AspNetCore\.dll|System\.Private\.CoreLib\.dll)' \
  "/proc/$PID/maps" | sort -u | sed "s#$HOME#~#g" > "$LOG/laufzeit-maps.txt"
cat "$LOG/laufzeit-maps.txt"
for fw in Microsoft.NETCore.App Microsoft.AspNetCore.App; do
  loaded=$(grep -oE "$fw/[0-9.]+" "$LOG/laufzeit-maps.txt" | sort -u | cut -d/ -f2)
  patch=${loaded##*.}
  if [ -n "$loaded" ] && [ "$(echo "$loaded" | wc -l)" -eq 1 ] && [ "$patch" -ge "$MIN_PATCH" ]; then
    note "Geladen: $fw $loaded (>= 10.0.$MIN_PATCH)"
  else
    note "FEHLER: geladene Version von $fw nicht eindeutig >= 10.0.$MIN_PATCH: '$loaded'"; FAILED=1
  fi
done

step s09-test python3 serie.py test teil2
TAIL=2 step s10-gegenproben-standard python3 gegenproben.py --out "$run_dir/standard"
TAIL=2 step s11-auswertung-standard python3 auswertung.py "$run_dir/standard"

# Nur in der externen Kopie: Nordlicht -> Nordstern über eine temporäre Nachbardatei und os.replace.
python3 - "$REPORT_TEMPLATE_DIR" <<'PY'
import json, os, sys
d = sys.argv[1]
catalog = json.load(open(os.path.join(d, "repository.json"), encoding="utf-8"))
assert catalog["brands"]["nordlicht"]["senderName"] == "Nordlicht"
catalog["brands"]["nordlicht"]["senderName"] = "Nordstern"
tmp = os.path.join(d, "repository.json.neu")
with open(tmp, "w", encoding="utf-8") as out:
    out.write(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n")
os.replace(tmp, os.path.join(d, "repository.json"))
PY
cp "$REPORT_TEMPLATE_DIR/repository.json" "$run_dir/umbenannt.json"
(cd "$run_dir" && diff -u original.json umbenannt.json > katalog-umbenennung.diff)
[ "$(grep -c '^[-+] ' "$run_dir/katalog-umbenennung.diff")" -eq 2 ] && note "Katalogdiff: genau eine Zeile geändert" \
  || { note "FEHLER: Katalogdiff nicht minimal"; FAILED=1; }
[ "$(pid_of)" = "$PID" ] && note "PID vor zweitem Lauf unverändert: $PID" || { note "FEHLER: PID geändert"; FAILED=1; }

TAIL=2 step s12-gegenproben-umbenannt python3 gegenproben.py --out "$run_dir/umbenannt" --nordlicht-name Nordstern
TAIL=2 step s13-auswertung-umbenannt python3 auswertung.py "$run_dir/umbenannt" --nordlicht-name Nordstern --vergleich "$run_dir/standard"
TAIL=2 step s14-fruehere-exporte python3 absenderproben.py frueher --referenz "$run_dir/standard" --out "$run_dir/fruehere-exporte"

restore_catalog
step s15-cmp-original cmp "$run_dir/original.json" "$REPORT_TEMPLATE_DIR/repository.json"
[ "$(pid_of)" = "$PID" ] && note "PID nach Wiederherstellung unverändert: $PID" || { note "FEHLER: PID geändert"; FAILED=1; }
TAIL=18 step s16-absenderfaelle python3 absenderproben.py faelle --vorlagen "$REPORT_TEMPLATE_DIR" --out "$run_dir/absenderfaelle"
step s17-cmp-projektkatalog cmp teil2/vorlagen/repository.json "$REPORT_TEMPLATE_DIR/repository.json"
TAIL=3 step s18-test-erneut python3 serie.py test teil2
[ "$(pid_of)" = "$PID" ] && note "PID vor Stopp unverändert: $PID" || { note "FEHLER: PID geändert"; FAILED=1; }
step s19-stop python3 serie.py stop teil2
trap - EXIT
restore_catalog
if ss -ltnH "sport = :5082" | grep -q .; then note "FEHLER: Port 5082 nach Stopp belegt"; FAILED=1; else note "Port 5082 nach Stopp frei"; fi

echo "== Exitcodes"; cut -f1,2 "$LOG/exitcodes.tsv"
[ "$FAILED" -eq 0 ] && echo "Ergebnis: alle Schritte bestanden" || echo "Ergebnis: mindestens ein Schritt fehlgeschlagen"
exit "$FAILED"
