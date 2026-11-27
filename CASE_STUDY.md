# Case study (fictional)

> **Everything in this case study is invented** to explain how the software would be used. "Northwind Flow Inc.", its
> vendors and staff do not exist. The measurements quoted are from the synthetic test corpus in this repo, not from a
> real deployment — there has been no real deployment.

## Situation
Northwind Flow is a fictional 120-person equipment distributor in Toronto. Two AP clerks key ~1,000 invoices a month from
six regular suppliers in Canada, the UK and Germany. Pain points the (fictional) controller lists: re-keying, PO price
creep nobody notices, a duplicate payment last year, and month-end approvals chased by e-mail.

## What was set up (in the demo)
* Vendor master and open POs loaded (`sample-data/master_data.json`).
* Invoices arrive by upload or by the n8n e-mail intake workflow.
* Policy: price tolerance 1 % (min 0.01), second approver above 5,000, duplicates window 7 days.
* Clerks correct; approvers approve; the controller overrides warnings and exports the journal.

## What the synthetic run shows
On the 50-invoice corpus (`python -m app.seed`):
* 27 of 50 invoices (54 %) needed no human touch before approval ("touchless"); 23 went to the exception queue —
  22 were seeded problems, one was an OCR line drop on a clean scan.
* All 4 duplicates, all 6 PO price/quantity problems, all tax/total/currency errors were caught.
* Estimated redirectable clerk time: 4.3 hours per 50 invoices, using the assumptions in `docs/METRICS.md`.

## What it would *not* tell the controller
* How it performs on their real supplier layouts — that needs a pilot on a few hundred real, labelled invoices.
* Cash savings: the time estimate is capacity, not a budget reduction; duplicate-payment avoidance is counted as "caught",
  not as money saved.

## Suggested pilot (if this were real)
Shadow mode for one month (system runs, humans still key), compare fields and decisions, tune vendor-specific rules,
then switch on approvals for the top vendors only.
