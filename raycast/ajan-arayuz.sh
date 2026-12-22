#!/bin/bash
# @raycast.schemaVersion 1
# @raycast.title Ajan Arayüzü
# @raycast.mode silent
# @raycast.packageName Yerel Ajan
# @raycast.argument1 { "type": "text", "placeholder": "İsteğe bağlı metin", "optional": true }
DIR="$(cd "$(dirname "$0")/.." && pwd)"
if [ -n "${1:-}" ]; then
  exec "$DIR/bin/ajan-ui" --sor "$1"
else
  exec "$DIR/bin/ajan-ui"
fi
