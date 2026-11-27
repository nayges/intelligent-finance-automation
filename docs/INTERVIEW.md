# Interview guide

This project was built with an AI coding assistant under my direction (see [AI_ASSISTED_DEVELOPMENT.md](AI_ASSISTED_DEVELOPMENT.md)).
I can explain the design and trade-offs below and walk through the code, but I should not claim I wrote every line myself.

**Why rule-based extraction instead of an LLM or a document-AI service?**
No API key or paid service is needed to run it, results are deterministic and testable, and — most importantly for
finance — the extractor returns nothing rather than a plausible guess. The cost is coverage: it knows four layouts. An LLM
could be added behind the same validation layer, which would still recompute every total with `Decimal` and refuse
mismatches.

**How do you avoid floating-point errors?**
Amounts are parsed straight into `Decimal`, stored as `NUMERIC(14,2)`, rounded with `ROUND_HALF_UP` only at defined
points (line amounts, tax), and serialised as strings in JSON. Tests include the classic `0.1 + 0.2` case and a sum that
differs between float and decimal. The n8n reminder works in integer cents (BigInt).

**What stops a duplicate payment?**
Three layers: identical file hash; same vendor + normalised invoice number (blocking, not overridable); same vendor + same
total within 7 days (warning). Plus the system never pays, and each invoice can be exported only once.

**Why are some exceptions overridable and others not?**
A price variance can be legitimate (an agreed surcharge) — a controller can accept it with a written reason that goes in
the audit trail. A total that doesn't add up, an unknown currency or a duplicate is never legitimate; the only ways forward
are correcting the data or rejecting.

**How does separation of duties work?**
Approval checks the audit history: the uploader and anyone who corrected the invoice cannot approve it. Above 5,000 two
distinct approvers are needed. A correction after an approval invalidates it, so nobody can approve and then change the amount.

**How did you measure accuracy without real data?**
A deterministic generator produces invoices *and* ground truth. The first-pass extraction is stored immutably so human
corrections don't inflate the score. I also report three regenerated variants, which drop to ~97 %, because the rules were
tuned on the main corpus — reporting only the tuned number would be misleading.

**What would you do before using this on real invoices?**
Shadow-mode pilot with labelled real invoices, vendor-specific templates, three-way match with goods receipts, SSO, encrypted
document storage with retention, and an ERP import that still requires a human to post.
