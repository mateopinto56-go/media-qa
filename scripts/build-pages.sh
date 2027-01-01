#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
test -f README.md -a ! -L README.md
source_url=$(git remote get-url origin)
source_url=${source_url%.git}
[[ "$source_url" =~ ^https://github\.com/mateopinto56-go/[A-Za-z0-9._-]+$ ]] || { echo 'The origin remote must be https://github.com/mateopinto56-go/<repo>'; exit 1; }
[[ -z "${GITHUB_REPOSITORY:-}" || "$GITHUB_REPOSITORY" == "${source_url#https://github.com/}" ]] || { echo 'The origin remote is not the workflow repository'; exit 1; }
export PAGES_SOURCE_URL="$source_url"
test ! -e _site || { echo '_site already exists; remove it before building'; exit 1; }
mkdir _site
# The picture for when somebody shares the page. It is a copy of ours: the address that GitHub gives to its own changes with the picture, and the old one stops working.
cp docs/social.png _site/social.png
pandoc README.md --from=gfm-raw_html --to=html5 --standalone \
  --lua-filter=scripts/pages-links.lua --template=scripts/pages.html --metadata pagetitle="media-qa: check a video before you publish it" \
  --metadata canonical="https://mateopinto56-go.github.io/${source_url##*/}/" --metadata description="Check a video before you publish it: loudness (EBU R128), caption coverage (WCAG 1.2.2) and a basic flash test (WCAG 2.3.1). It can miss flashes. Python and ffmpeg." \
  --metadata image="https://mateopinto56-go.github.io/${source_url##*/}/social.png" \
  --output=_site/index.html
# Long commands scroll sideways: with the keyboard too.
perl -pi -e 's/<pre(?=[\s>])/<pre tabindex="0"/g' _site/index.html
# No active tags in the output.
if grep -Eiq '<(script|iframe|object|embed)|<[a-z][^>]* on[a-z]+=' _site/index.html; then echo 'Active HTML in the output'; exit 1; fi
grep -q '<main>' _site/index.html
# Our own page passes our own checks, or it is not published.
npx -y --allow-git=root github:mateopinto56-go/web-release-gates#v0.11.0 _site
npx -y --allow-git=root --package=github:mateopinto56-go/web-release-gates#v0.11.0 link-preview _site
