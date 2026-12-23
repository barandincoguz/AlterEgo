#!/bin/bash
# @raycast.schemaVersion 1
# @raycast.title Ajan
# @raycast.mode fullOutput
# @raycast.packageName AlterEgo
# @raycast.icon 🤖
# @raycast.argument1 { "type": "text", "placeholder": "Ne yapayım?" }
DIR="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
exec "$DIR/bin/alterego" --pencere -- "$1"
