#!/usr/bin/env bash
# Live check of the three workflows against a real n8n and the running AP API (demo mode). RESETS the demo database.
# Needs: n8n CLI (N8N_BIN), backend on $FINANCE_API_URL (default http://127.0.0.1:8120), jq, curl.
# Uses a throw-away n8n user folder. No e-mail, ERP or bank is involved.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$HERE/../.."
N8N_BIN="${N8N_BIN:-n8n}"; export N8N_PORT="${N8N_PORT:-5291}"
export N8N_USER_FOLDER="${N8N_USER_FOLDER:-/tmp/n8n-finance-live}" N8N_DIAGNOSTICS_ENABLED=false N8N_ENFORCE_SETTINGS_FILE_PERMISSIONS=false
export FINANCE_API_URL="${FINANCE_API_URL:-http://127.0.0.1:8120}" N8N_BLOCK_ENV_ACCESS_IN_NODE=false N8N_RUNNERS_ENABLED=false
API=$FINANCE_API_URL; N="http://localhost:$N8N_PORT/webhook"; FIX="$ROOT/tests/e2e/fixtures"
rm -rf "$N8N_USER_FOLDER"
"$N8N_BIN" --version
"$N8N_BIN" import:credentials --input="$HERE/test-credentials.json" 2>&1 | tail -1
"$N8N_BIN" import:workflow --separate --input="$ROOT/workflows/" 2>&1 | tail -1
"$N8N_BIN" update:workflow --all --active=true >/dev/null 2>&1
"$N8N_BIN" start > /tmp/n8n-finance-live.log 2>&1 & N8N_PID=$!
trap 'kill $N8N_PID 2>/dev/null' EXIT
for _ in $(seq 1 120); do grep -q "Editor is now accessible" /tmp/n8n-finance-live.log && break; sleep 1; done
echo "activated: $(grep -c 'Activated workflow' /tmp/n8n-finance-live.log)/3"
pass=0; fail=0
check() { if [[ "$2" == "$3" ]]; then echo "PASS $1"; pass=$((pass+1)); else echo "FAIL $1 (got '$2', want '$3')"; fail=$((fail+1)); fi; }
send() { curl -s -w '\n%{http_code}' -XPOST "$N/ap-invoice" -H "X-Message-ID: $2" -F "file=@$1"; }

curl -s -XPOST "$API/api/demo/reset" >/dev/null
curl -s -XPOST "$API/api/demo/load" -H 'Content-Type: application/json' -d '{"include_invoices": false}' >/dev/null
R=$(send "$FIX/kfc-clean-invoice.txt" msg-001); check "1 attachment ingested -> 201" "$(tail -1 <<<"$R")" 201
check "1 invoice validated and matched" "$(head -1 <<<"$R" | jq -r .invoice_status)" ready_for_approval
ID=$(head -1 <<<"$R" | jq .invoice_id)
R=$(send "$FIX/kfc-clean-invoice.txt" msg-001); check "1 same Message-ID is idempotent (created=false)" "$(head -1 <<<"$R" | jq .created)" false
check "1 same Message-ID returns the same invoice" "$(head -1 <<<"$R" | jq .invoice_id)" "$ID"
R=$(send "$FIX/kfc-clean-invoice.txt" msg-002); check "1 vendor re-sent the same file -> duplicate_file" "$(head -1 <<<"$R" | jq -r '.exceptions | join(",")')" duplicate_file
printf 'MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff' > /tmp/not-an-invoice.bin
check "1 executable attachment rejected -> 415" "$(send /tmp/not-an-invoice.bin msg-003 | tail -1)" 415

R=$(curl -s "$N/ap-exception-digest"); check "2 digest counts blocking exceptions" "$(jq .blocking <<<"$R")" 1
check "2 digest groups by type" "$(jq .by_code.duplicate_file <<<"$R")" 1

R=$(curl -s "$N/ap-export-reminder"); check "3 nothing approved yet" "$(jq .approved_not_exported <<<"$R")" 0
curl -s -XPOST "$API/api/approvals" -H 'Content-Type: application/json' -d "{\"invoice_id\": $ID, \"decision\": \"approved\", \"approver\": \"Live Check Approver\"}" >/dev/null
R=$(curl -s "$N/ap-export-reminder"); check "3 approved invoice listed" "$(jq .approved_not_exported <<<"$R")" 1
check "3 exact total in cents" "$(jq -r .totals.CAD <<<"$R")" 1522.50
check "3 reminder did not export anything" "$(curl -s "$API/api/exports" | jq length)" 0
echo "RESULT: $pass passed, $fail failed"
[[ $fail -eq 0 ]]
