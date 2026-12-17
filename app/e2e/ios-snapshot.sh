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
pnpm exec vite build >"$OUT/build.log" 2>&1
pnpm exec vite preview --port 1420 --strictPort --host 127.0.0.1 >"$OUT/vite.log" 2>&1 &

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
  # El primer arranque de Safari en el simulador a veces tarda: se reintenta.
  for _ in 1 2 3; do
    xcrun simctl openurl "$UDID" "http://127.0.0.1:1420/?$QUERY&$1" && break
    sleep 15
  done
  sleep "${3:-12}"
  xcrun simctl io "$UDID" screenshot "$OUT/$2.png"
}
# Primera carga (Safari arranca en frio), luego las capturas.
shot "c=$LAST" "0-calentamiento" 20
shot "c=$LAST" "2-chat"
shot "menu=1" "1-barra-lateral"
# Apariencias a revisar: se eligen por la API de ajustes (la de un usuario real incluida).
look() {
  api "$ENGINE/api/settings" | LOOK="$1" python3 -c '
import json, os, sys
s = json.load(sys.stdin)["settings"]
s["appearance"].update(json.loads(os.environ["LOOK"]))
json.dump(s, sys.stdout)' >"$TMP/look.json"
  api -X PUT "$ENGINE/api/settings" --data @"$TMP/look.json" >/dev/null
}
look '{"preset": "oled", "corners": "round", "theme": "system"}'
shot "menu=1" "3-oled-oscuro" 8
xcrun simctl ui "$UDID" appearance light || true
shot "menu=1" "4-oled-claro" 8
shot "c=$LAST" "5-oled-claro-chat" 8
xcrun simctl ui "$UDID" appearance dark || true
if look '{"preset": "holo", "theme": "dark"}'; then
  shot "menu=1" "6-holograma-barra" 8
  shot "c=$LAST" "7-holograma-chat" 8
fi
if look '{"preset": "holo", "theme": "dark", "holo_hue": "ambar", "holo_intensity": "alta"}'; then
  shot "c=$LAST" "8-holograma-ambar" 8
fi
if look '{"preset": "oceano", "theme": "dark", "assistant_avatar": "live:particulas", "avatar_shape": "rounded"}'; then
  shot "menu=1" "9-avatar-vivo-barra" 8
  shot "c=$LAST" "10-avatar-vivo-chat" 8
fi
# Seguimientos: uno ya ejecutado (marca en el chat) y dos pendientes (ficha bajo la cabecera).
DUE=$(python3 -c 'from datetime import datetime,timedelta,timezone;print((datetime.now(timezone.utc)+timedelta(days=1)).isoformat())')
FID=$(api -X POST "$ENGINE/api/conversations/$LAST/followups" -d "{\"instruction\": \"como quedo el mole\", \"due_at\": \"$DUE\"}" \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])') || true
[ -n "${FID:-}" ] && api -X POST "$ENGINE/api/followups/$FID/run" >/dev/null && sleep 2
for what in '"si ya llegaron los chiles", "kind": "check", "repeat_minutes": 360' '"comprar el ajonjoli", "kind": "remind"'; do
  api -X POST "$ENGINE/api/conversations/$LAST/followups" -d "{\"instruction\": $what, \"due_at\": \"$DUE\"}" >/dev/null || true
done
if look '{"preset": "holo", "theme": "dark"}'; then
  shot "c=$LAST" "11-seguimientos-chat" 8
fi
xcrun simctl list devices | grep "$UDID" >"$OUT/device.txt" || true
echo "Capturas en $OUT"
