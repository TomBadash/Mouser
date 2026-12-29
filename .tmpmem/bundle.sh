# usage: bundle.sh <src> <label>; measures the built .app
APP="$1/dist/Mouser.app/Contents/MacOS/Mouser"; L=$2
C="$HOME/Library/Application Support/Mouser"; rm -rf "$C"
s() { for p in $(pgrep -f 'Contents/MacOS/Mouser|/Mouser( |$)'); do f=$(footprint -p $p 2>/dev/null | grep -m1 -i 'footprint:' ); echo "APP $L | $1 | $(ps -o comm= -p $p | sed 's|.*/dist/||') | $f"; done; }
"$APP" --start-hidden > app.log 2>&1 & 
sleep 25; s "hidden"
P=$(pgrep -f 'Contents/MacOS/Mouser' | head -1); vmmap --summary $P 2>/dev/null | grep -E "^(MALLOC|IOSurface|IOAccel|CoreAnim|__DATA|__LINK|Stack|TOTAL|VM_ALL|CG|owned|Image)" | head -30
"$APP" > app2.log 2>&1 & sleep 20; s "window open"; screencapture -x "shot-$L.png"
osascript -e 'with timeout of 10 seconds' -e 'tell application id "io.github.tombadash.mouser.ui" to quit' -e 'end timeout' 2>&1 | head -2
osascript -e 'with timeout of 10 seconds' -e 'tell application id "io.github.tombadash.mouser" to quit' -e 'end timeout' 2>&1 | head -2
sleep 10; s "after quit event"; screencapture -x "shot2-$L.png"
echo "--- app log"; tail -40 app.log; tail -30 "$HOME/Library/Logs/Mouser/mouser.log"; pkill -f Contents/MacOS/Mouser; true
