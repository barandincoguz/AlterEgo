#!/bin/bash
# @raycast.schemaVersion 1
# @raycast.title Ajan
# @raycast.mode fullOutput
# @raycast.packageName AlterEgo
# @raycast.icon 🤖
# @raycast.argument1 { "type": "text", "placeholder": "Ne yapayım?" }
exec "$HOME/AlterEgo/bin/alterego" --pencere "$1"
