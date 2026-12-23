#!/bin/bash
# Canlı gerileme testi: penceresiz (--arkaplan) açılış, küçültülmüş ve kapatılmış pencere durumlarında
# Dock simgesine tıklamak ana pencereyi getirmeli. Kurulu AlterEgo.app'i yeniden başlatır.
set -u
APP="$HOME/Applications/AlterEgo.app"
durum() { osascript -e 'tell application "System Events" to tell (first process whose bundle identifier is "tr.alterego.app")
  set n to 0
  repeat with w in windows
    if name of w is "AlterEgo" and value of attribute "AXMinimized" of w is false then set n to n + 1
  end repeat
  return n
end tell' 2>/dev/null; }
tikla() { osascript -e 'tell application "System Events" to tell process "Dock" to click (first UI element of list 1 whose name is "AlterEgo" and subrole is "AXApplicationDockItem")' >/dev/null; sleep 1.5; }
HATA=0
bekle() { [ "$(durum)" = 1 ] && echo "✓ $1" || { echo "✗ $1"; HATA=1; }; }

osascript -e 'tell application id "tr.alterego.app" to quit' >/dev/null 2>&1
for _ in $(seq 40); do pgrep -f "$APP/Contents/MacOS/" >/dev/null || break; sleep .25; done
open -g -a "$APP" --args --arkaplan; sleep 4
[ "$(durum)" = 0 ] || { echo "✗ arka plan açılışı pencere göstermemeliydi"; HATA=1; }
tikla; bekle "penceresiz açılıştan sonra Dock tıklaması"
osascript -e 'tell application "System Events" to tell (first process whose bundle identifier is "tr.alterego.app") to set value of attribute "AXMinimized" of window "AlterEgo" to true' >/dev/null; sleep 1
tikla; bekle "küçültülmüş pencerede Dock tıklaması"
osascript -e 'tell application "System Events" to tell (first process whose bundle identifier is "tr.alterego.app") to click (first button of window "AlterEgo" whose subrole is "AXCloseButton")' >/dev/null; sleep 1
tikla; bekle "kapatılmış pencerede Dock tıklaması"
exit $HATA
