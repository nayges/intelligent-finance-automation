"""Generates the importable n8n workflow JSON files in this folder (run: python workflows/build_workflows.py).

Kept as code so node ids are stable and the three workflows stay consistent. Validated against a real
n8n instance by workflows/live-check/run.sh (results in workflows/live-check/last-run.txt).
"""
import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
NS = uuid.UUID("7a2d3b5f-6c8e-4f90-8b1c-2d3e4f5a6b7c")
API = "={{ $env.FINANCE_API_URL }}"
KEY_CRED = {"httpHeaderAuth": {"id": "REPLACE_WITH_API_KEY_CREDENTIAL_ID", "name": "Finance API key (X-API-Key)"}}
HOOK_CRED = {"httpHeaderAuth": {"id": "REPLACE_WITH_WEBHOOK_SECRET_CREDENTIAL_ID", "name": "Finance webhook secret (X-Webhook-Secret)"}}


def node(wf, name, type_, params, pos, version=1, **extra):
    n = {"parameters": params, "name": name, "type": f"n8n-nodes-base.{type_}", "typeVersion": version, "position": pos,
         "id": str(uuid.uuid5(NS, wf + name))}
    n.update(extra)
    return n


def note(wf, text):
    return node(wf, "Sticky Note", "stickyNote", {"content": text, "width": 460, "height": 240}, [0, -320])


def webhook(wf, name, path, method="POST"):
    return node(wf, name, "webhook", {"httpMethod": method, "path": path, "responseMode": "responseNode", "options": {}}, [0, 0], 2, webhookId=path)


def http(wf, name, method, path, cred, pos, body=None):
    p = {"method": method, "url": f"{API}{path}", "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
         "options": {"timeout": 15000, "response": {"response": {"fullResponse": True, "neverError": True}}}}
    if body is not None:
        p.update({"sendBody": True, "specifyBody": "json", "jsonBody": body})
    return node(wf, name, "httpRequest", p, pos, 4.2, credentials=cred)


def respond(wf, name, body, code, pos):
    return node(wf, name, "respondToWebhook", {"respondWith": "json", "responseBody": body, "options": {"responseCode": code}}, pos, 1.1)


def link(*pairs):
    c = {}
    for src, dst in pairs:
        c.setdefault(src, {"main": [[]]})["main"][0].append({"node": dst, "type": "main", "index": 0})
    return c


def workflow(name, nodes, connections):
    return {"name": name, "nodes": nodes, "connections": connections, "active": False,
            "settings": {"executionOrder": "v1"}, "pinData": {}, "meta": {"source": "intelligent-finance-automation"}}



IF_WEBHOOK = lambda wf, src, pos: node(wf, "Called via webhook?", "if", {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose"},
    "conditions": [{"id": "c0", "leftValue": "={{ $('" + src + "').isExecuted }}", "rightValue": True, "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
    "combinator": "and"}, "options": {}}, pos, 2)


def intake():
    wf = "AP 1/3 - Invoice intake (e-mail attachment webhook)"
    hook = node(wf, "Invoice webhook", "webhook", {"httpMethod": "POST", "path": "ap-invoice", "responseMode": "responseNode",
                                                   "options": {"binaryPropertyName": "data", "rawBody": False}}, [0, 0], 2, webhookId="ap-invoice")
    fwd = node(wf, "Forward document to AP API", "httpRequest", {
        "method": "POST", "url": f"{API}/api/webhooks/invoices", "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
        "sendHeaders": True, "headerParameters": {"parameters": [{"name": "Idempotency-Key", "value": "={{ $json.headers['x-message-id'] || '' }}"}]},
        "sendBody": True, "contentType": "multipart-form-data",
        "bodyParameters": {"parameters": [{"parameterType": "formBinaryData", "name": "file", "inputDataFieldName": "={{ Object.keys($binary)[0] }}"}]},
        "options": {"timeout": 120000, "response": {"response": {"fullResponse": True, "neverError": True}}}}, [240, 0], 4.2, credentials=HOOK_CRED)
    nodes = [
        note(wf, "## Invoice intake\nConnect an IMAP/Gmail trigger (or any system) that POSTs the attachment as multipart `file` to this webhook, "
                 "with the mail Message-ID in `X-Message-ID`. The API runs OCR, extraction, validation and PO matching; a repeated Message-ID "
                 "returns the original invoice (idempotent). n8n never approves, exports or pays.\n\nNeeds: `FINANCE_API_URL`, Header Auth `X-Webhook-Secret`."),
        hook, fwd,
        respond(wf, "Respond with invoice status", "={{ JSON.stringify({ status: $json.statusCode, created: $json.body.created, invoice_id: $json.body.invoice && $json.body.invoice.id, "
                "invoice_status: $json.body.invoice && $json.body.invoice.status, exceptions: $json.body.invoice ? $json.body.invoice.exceptions.map(e => e.code) : [], detail: $json.body.detail }) }}",
                "={{ $json.statusCode }}", [480, 0]),
    ]
    return workflow(wf, nodes, link(("Invoice webhook", "Forward document to AP API"), ("Forward document to AP API", "Respond with invoice status")))


def exception_digest():
    wf = "AP 2/3 - Daily exception digest"
    code = ("const rows = $input.first().json.body;\n"
            "if (!Array.isArray(rows)) { return [{ json: { error: 'unexpected API response', status: $input.first().json.statusCode } }]; }\n"
            "const blocking = rows.filter(r => r.severity === 'blocking');\n"
            "const byCode = {}; for (const r of blocking) byCode[r.code] = (byCode[r.code] || 0) + 1;\n"
            "const oldest = blocking.map(r => r.created_at).sort()[0] || null;\n"
            "return [{ json: { generated_at: new Date().toISOString(), open: rows.length, blocking: blocking.length, by_code: byCode, oldest_open: oldest,\n"
            "  invoices: [...new Set(blocking.map(r => r.invoice_id))].sort((a, b) => a - b),\n"
            "  note: 'Digest for the AP team. Add a Slack/e-mail node to notify a person; vendors are never contacted.' } }];")
    nodes = [
        note(wf, "## Exception digest\nWeekdays 08:30 (or via webhook) reads open exceptions and summarises blocking ones by type for the AP team.\n\nNeeds: `FINANCE_API_URL`, Header Auth `X-API-Key` (any role)."),
        node(wf, "Weekdays 08:30", "scheduleTrigger", {"rule": {"interval": [{"field": "cronExpression", "expression": "30 8 * * 1-5"}]}}, [0, 200], 1.2),
        webhook(wf, "Digest webhook", "ap-exception-digest", "GET"),
        http(wf, "Get open exceptions", "GET", "/api/exceptions?status=open", KEY_CRED, [240, 100]),
        node(wf, "Build digest", "code", {"jsCode": code}, [480, 100], 2),
        IF_WEBHOOK(wf, "Digest webhook", [720, 100]),
        respond(wf, "Respond with digest", "={{ JSON.stringify($json) }}", 200, [960, 0]),
    ]
    c = link(("Weekdays 08:30", "Get open exceptions"), ("Digest webhook", "Get open exceptions"), ("Get open exceptions", "Build digest"),
             ("Build digest", "Called via webhook?"), ("Called via webhook?", "Respond with digest"))
    return workflow(wf, nodes, c)


def export_reminder():
    wf = "AP 3/3 - Export-ready reminder"
    code = ("const page = $input.first().json.body;\n"
            "if (!page || !Array.isArray(page.items)) { return [{ json: { error: 'unexpected API response', status: $input.first().json.statusCode } }]; }\n"
            "const totals = {};\n"
            "for (const i of page.items) { const c = i.currency; const [w, f = '0'] = i.total.split('.'); const cents = BigInt(w) * 100n + BigInt(f.padEnd(2, '0').slice(0, 2));\n"
            "  totals[c] = (totals[c] || 0n) + cents; }\n"
            "const fmt = {}; for (const [c, v] of Object.entries(totals)) fmt[c] = (v / 100n).toString() + '.' + (v % 100n).toString().padStart(2, '0');\n"
            "return [{ json: { generated_at: new Date().toISOString(), approved_not_exported: page.items.length, totals: fmt,\n"
            "  note: 'Reminder only. A controller must create the export in the app; this workflow never exports or pays.' } }];")
    nodes = [
        note(wf, "## Export-ready reminder\nFridays 15:00 (or via webhook) lists approved invoices that have not been exported yet, with exact per-currency totals "
                 "(integer cents, no floats). It does not create the export: that stays a human controller action.\n\nNeeds: `FINANCE_API_URL`, Header Auth `X-API-Key`."),
        node(wf, "Fridays 15:00", "scheduleTrigger", {"rule": {"interval": [{"field": "cronExpression", "expression": "0 15 * * 5"}]}}, [0, 200], 1.2),
        webhook(wf, "Reminder webhook", "ap-export-reminder", "GET"),
        http(wf, "Get approved invoices", "GET", "/api/invoices?status=approved&limit=500", KEY_CRED, [240, 100]),
        node(wf, "Summarise", "code", {"jsCode": code}, [480, 100], 2),
        IF_WEBHOOK(wf, "Reminder webhook", [720, 100]),
        respond(wf, "Respond with reminder", "={{ JSON.stringify($json) }}", 200, [960, 0]),
    ]
    c = link(("Fridays 15:00", "Get approved invoices"), ("Reminder webhook", "Get approved invoices"), ("Get approved invoices", "Summarise"),
             ("Summarise", "Called via webhook?"), ("Called via webhook?", "Respond with reminder"))
    return workflow(wf, nodes, c)


if __name__ == "__main__":
    for fname, wf in (("01-invoice-intake-webhook.json", intake()), ("02-exception-digest.json", exception_digest()), ("03-export-ready-reminder.json", export_reminder())):
        (HERE / fname).write_text(json.dumps(wf, indent=2) + "\n", encoding="utf-8")
        print("wrote", fname)
