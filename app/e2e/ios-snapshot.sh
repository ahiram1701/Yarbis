#!/usr/bin/env bash
# Capturas de Yarbis en Safari de un iPhone simulado (Mobile Safari real, no el WebKit
# de escritorio de Playwright). Se ejecuta en macOS desde .github/workflows/ios-snapshot.yml.
# Uso: e2e/ios-snapshot.sh <carpeta de salida>   (desde app/)
set -euo pipefail

OUT="${1:-ios-shots}"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
TMP="$(mktemp -d)"
PORT=8799
TOKEN=e2e-token
ENGINE="http://127.0.0.1:$PORT"

uv run --project ../engine yarbis serve --fake-provider --port "$PORT" --token "$TOKEN" \
  --home "$TMP/home" --workspace "$TMP/ws" >"$OUT/engine.log" 2>&1 &
pnpm exec vite --port 1420 --strictPort --host 127.0.0.1 >"$OUT/vite.log" 2>&1 &

for _ in $(seq 120); do
  curl -sf "$ENGINE/api/health" >/dev/null && curl -sf http://127.0.0.1:1420 >/dev/null && break
  sleep 1
done

api() { curl -sf -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" "$@"; }
seed() {
  local id
  id=$(api -X POST "$ENGINE/api/conversations" -d '{}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
  api -X POST "$ENGINE/api/conversations/$id/messages" -d "{\"text\": \"$1\"}" >/dev/null
  sleep 2
  echo "$id"
}
seed "Oraqlo" >/dev/null
seed "Plan de viaje a Oaxaca con presupuesto y lista de pendientes para la semana" >/dev/null
LAST=$(seed "Receta de mole")

# Un iPhone disponible en el Xcode del runner.
UDID=$(xcrun simctl list devices available -j | python3 -c '
import json, sys
devices = json.load(sys.stdin)["devices"]
phones = [d for runtime, ds in devices.items() if "iOS" in runtime for d in ds if d["name"].startswith("iPhone")]
print(phones[-1]["udid"])')
xcrun simctl boot "$UDID" || true
xcrun simctl bootstatus "$UDID" -b
xcrun simctl ui "$UDID" appearance dark || true

QUERY="engine=$(python3 -c "import urllib.parse; print(urllib.parse.quote('$ENGINE', safe=''))")&token=$TOKEN"
shot() {
  xcrun simctl openurl "$UDID" "http://127.0.0.1:1420/?$QUERY&$1"
  sleep "${3:-12}"
  xcrun simctl io "$UDID" screenshot "$OUT/$2.png"
}
shot "menu=1" "1-barra-lateral" 25
shot "c=$LAST" "2-chat"
xcrun simctl list devices | grep "$UDID" >"$OUT/device.txt" || true
echo "Capturas en $OUT"
