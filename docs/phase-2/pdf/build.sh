#!/usr/bin/env bash
# Build a PDF from a Markdown report (pandoc + pdflatex).
# usage: build.sh [report.md] [left header] [right header]
#   default: ../m2-interim-report.md, "AP2 — Interim Report", "Construction-site detection"
# pandoc is not installed system-wide: set PANDOC=/path/to/pandoc (pip install pypandoc-binary).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MD="$(realpath "${1:-$HERE/../m2-interim-report.md}")"
LEFT="${2:-AP2 — Interim Report}"; RIGHT="${3:-Construction-site detection}"
PANDOC="${PANDOC:-pandoc}"
HDR="$(mktemp --suffix=.tex)"; trap 'rm -f "$HDR"' EXIT
printf '\\newcommand{\\reportleft}{%s}\n\\newcommand{\\reportright}{%s}\n' "$LEFT" "$RIGHT" > "$HDR"
cd "$(dirname "$MD")"
"$PANDOC" "$(basename "$MD")" -o "$(basename "${MD%.md}").pdf" \
  --from=markdown-implicit_figures+wikilinks_title_after_pipe --pdf-engine=pdflatex \
  --shift-heading-level-by=-1 --lua-filter="$HERE/figures.lua" -H "$HDR" -H "$HERE/header.tex" \
  -V papersize=a4 -V geometry:margin=2.3cm -V fontsize=11pt -V fontfamily=tgpagella -V colorlinks=true
echo "wrote $(pwd)/$(basename "${MD%.md}").pdf"
