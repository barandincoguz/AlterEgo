#!/bin/bash
# @raycast.schemaVersion 1
# @raycast.title Ajan Arayüzü
# @raycast.mode silent
# @raycast.packageName AlterEgo
# @raycast.argument1 { "type": "text", "placeholder": "İsteğe bağlı metin", "optional": true }
DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [ -n "${1:-}" ]; then
  exec "$DIR/bin/alterego-ui" --sor "$1"
else
  exec "$DIR/bin/alterego-ui"
fi
