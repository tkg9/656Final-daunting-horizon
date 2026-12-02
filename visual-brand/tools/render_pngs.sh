#!/bin/zsh
# Render the PNG app icons from logo/stagecraft-mark.svg (macOS: Chrome + sips).
# Inputs: logo/stagecraft-mark.svg. Outputs: logo/icon-512.png, logo/apple-touch-icon.png, logo/favicon-32.png.
# Run from the repo root: visual-brand/tools/render_pngs.sh
set -e
cd "$(dirname "$0")/../logo"
chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
tmp=$(mktemp -d)
print '<body style="margin:0;background:transparent"><img src="'"$PWD"'/stagecraft-mark.svg" width="512" height="512" style="display:block">' > "$tmp/mark.html"
"$chrome" --headless=new --disable-gpu --hide-scrollbars --default-background-color=00000000 --window-size=512,512 --screenshot="$PWD/icon-512.png" "file://$tmp/mark.html" 2>/dev/null
sips -z 180 180 icon-512.png --out apple-touch-icon.png >/dev/null
sips -z 32 32 icon-512.png --out favicon-32.png >/dev/null
rm -rf "$tmp"
