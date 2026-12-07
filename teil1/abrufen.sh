set -eu
url=http://127.0.0.1:5080/abrechnungen
curl -fsS "$url/K-17/2026-11.pdf" -o november.pdf
pdftotext -layout november.pdf -
python3 pruefen.py --renderer "${1:-listlabel}"
