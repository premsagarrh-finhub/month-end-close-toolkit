# Month-End Close Toolkit

**The working files and scripts I'd use to run a 5-day month-end close:** a close timetable, OpEx accruals with automated exception flags, a prepayment release schedule, upload-ready journals and balance sheet reconciliations.

Built twice, on purpose: once in **Excel** (what most finance teams use) and once in **Python** (to show how the repetitive parts can be automated). Both produce **the same numbers from the same data**.

![Close dashboard](images/close_dashboard.png)

> All data is fictional and generated for this repo. No employer or client information is used.

---

## The problem it solves

Month-end usually slips for the same reasons: accruals are estimated from memory, goods received but not yet invoiced get missed, prepayments are released by hand, and reconciliations are left until the last day. This toolkit turns each of those into a repeatable, checkable step.

## What's inside

| Component | Excel tab | Python | What it does |
|---|---|---|---|
| **Close checklist** | `Close Checklist` | | 20 tasks from WD-2 to WD+5 with owners, due dates from `WORKDAY`, status, overdue flags and % complete |
| **GRNI accruals** | `GRNI Accruals` | `src/opex_accruals.py` | Goods received not invoiced at cut-off, valued at PO price, from PO, goods receipt and invoice data |
| **Recurring accruals** | `Recurring Accruals` | `src/opex_accruals.py` | Non-PO costs (utilities, audit fee, subcontractors) accrued at the 3-month run rate or a documented manager override |
| **Exception tests** | `GRNI Accruals` | `output/exceptions_report.csv` | 5 automatic checks, each with a suggested action (see below) |
| **Prepayments** | `Prepayments` | `src/prepayment_schedule.py` | Straight-line release, closing balances and a 12-month P&L release schedule |
| **Journals** | `Journals` | `output/*_journal.csv` | Balanced, upload-ready accruals (reversing) and prepayment journals by GL and cost centre |
| **Balance sheet recs** | `BS Recs` | | Ledger vs schedule, reconciling items, materiality test, preparer / reviewer sign-off |

## Results for the November 2026 sample close

| | |
|---|---:|
| PO lines reviewed | 26 |
| GRNI accrual | £33,280 |
| Recurring non-PO accrual | £18,920 |
| **Total OpEx accrual (Cr 2100)** | **£52,200** |
| Exceptions flagged for review | 9 |
| Prepayment release to P&L | £14,500 |
| Prepayments closing balance (Dr 1300) | £41,000 |
| Accruals and prepayments reconciliations | Reconciled |

## Automation: one command instead of an afternoon of VLOOKUPs

![Script output](images/script_run.png)

```bash
pip install -r requirements.txt
python src/opex_accruals.py --period-end 2026-11-30
python src/prepayment_schedule.py --period-end 2026-11-30
```

To run your own month, drop your own system exports into `sample_data/` (same column names) and change `--period-end`.

## Exception tests (why this is more than a calculator)

| Test | Rule | Suggested action |
|---|---|---|
| **Aged GRNI** | Received more than 90 days ago and still not invoiced | Chase supplier, or review for write-back |
| **Invoiced not received** | Invoiced quantity > received quantity | Check for a missing goods receipt; if goods not received, treat as a prepayment |
| **Price variance** | Invoice unit price more than 5% from PO price | Query with procurement before approving the invoice |
| **Over-receipt** | Received quantity > ordered quantity | Confirm with warehouse, amend the PO |
| **Missing cost centre** | PO has no cost centre | Get it from the budget holder before posting |

Thresholds live on the `Inputs` tab (Excel) or at the top of the script (Python), so they can follow your own policy.

## Controls built in

- **Cut-off:** receipts and invoices dated after period end are excluded automatically. The sample includes a December receipt and a December invoice to prove it.
- **Journals must balance** and **must agree to their source schedules**. Check cells read `OK`, and the Python script stops with an error if a journal doesn't balance.
- **Accruals auto-reverse** on day 1 of the next month, so nothing is double-counted when the invoice arrives.
- **Prepayments clear to exactly zero** in the final month, with no rounding pennies left on the balance sheet.
- **Every reconciliation difference is explained or flagged.** The accruals rec shows a real-world reconciling item: last month's accrual that wasn't reversed.
- **Overrides are documented.** Any manager override to a run-rate accrual has a stated reason.

## Repo structure

```
├── Month_End_Close_Toolkit.xlsx    Excel version (10 tabs, 700+ formulas, no hard-coded results)
├── src/
│   ├── opex_accruals.py            GRNI + recurring accruals, exception tests, journal
│   └── prepayment_schedule.py      release schedule, balances, journal
├── sample_data/                    fictional PO, goods receipt, invoice, recurring cost and prepayment data
├── output/                         files produced by the scripts for Nov 2026
└── images/
```

## Skills demonstrated

`Month-end close` · `Accruals & GRNI` · `Prepayments` · `Journal preparation` · `Balance sheet reconciliations` · `Cut-off testing` · `Internal controls` · `Excel (SUMIFS, MINIFS, WORKDAY, data validation)` · `Python (pandas)` · `Process automation`

---

*Author: Premsagar Heroor, FP&A & Financial Analyst (ACCA part-qualified, CA Finalist). See also: [Cohort Unit Economics & Scenario Model](https://github.com/premsagarrh-finhub/cohort-unit-economics-model) · [LinkedIn](https://www.linkedin.com/in/premsagarheroor)*
