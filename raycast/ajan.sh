#!/bin/bash
# @raycast.schemaVersion 1
# @raycast.title Ajan
# @raycast.mode fullOutput
# @raycast.packageName Yerel Ajan
# @raycast.icon 🤖
# @raycast.argument1 { "type": "text", "placeholder": "Ne yapayım?" }
exec "$HOME/YerelAjan-V3/bin/ajan" --pencere "$1"
