"""
OpEx accruals engine for month-end close.

Builds the period-end accrual from two sources:
  1. GRNI (goods received not invoiced): PO lines where more has been received than invoiced
     by the cut-off date, valued at PO price.
  2. Recurring non-PO costs (utilities, audit fee, subcontractors) where no invoice has arrived,
     estimated from the 3-month run rate unless a manager override is given.

It then flags exceptions that need a human decision, and writes a balanced, reversing
accruals journal ready to upload to the ledger.

Usage:
    python src/opex_accruals.py --period-end 2026-11-30
    python src/opex_accruals.py --period-end 2026-11-30 --data sample_data --out output
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

ACCRUALS_GL = "2100"          # Balance sheet: accruals
AGED_GRNI_DAYS = 90           # GRNI older than this needs chasing / write-back review
PRICE_TOLERANCE = 0.05        # invoice unit price vs PO price
MATERIALITY = 0               # accruals below this are listed but not posted (0 = post everything)


def load(data: Path, period_end: pd.Timestamp):
    pos = pd.read_csv(data / "purchase_orders.csv", dtype={"gl_account": str, "cost_centre": str})
    grn = pd.read_csv(data / "goods_receipts.csv", parse_dates=["receipt_date"])
    inv = pd.read_csv(data / "supplier_invoices.csv", parse_dates=["invoice_date"])
    rec = pd.read_csv(data / "recurring_costs.csv", dtype={"gl_account": str})

    # Cut-off: only receipts and invoices dated on or before period end count
    grn = grn[grn["receipt_date"] <= period_end]
    inv = inv[inv["invoice_date"] <= period_end]
    return pos, grn, inv, rec


def grni_accruals(pos, grn, inv, period_end):
    received = grn.groupby("po_number").agg(qty_received=("qty_received", "sum"),
                                            first_receipt=("receipt_date", "min"))
    invoiced = inv.groupby("po_number").agg(qty_invoiced=("qty_invoiced", "sum"),
                                            amount_invoiced=("amount", "sum"))
    df = pos.merge(received, on="po_number", how="left").merge(invoiced, on="po_number", how="left")
    df[["qty_received", "qty_invoiced", "amount_invoiced"]] = df[["qty_received", "qty_invoiced", "amount_invoiced"]].fillna(0)
    df["cost_centre"] = df["cost_centre"].fillna("")

    df["uninvoiced_qty"] = df["qty_received"] - df["qty_invoiced"]
    df["accrual"] = (df["uninvoiced_qty"].clip(lower=0) * df["unit_price"]).round(2)
    df["days_since_receipt"] = (period_end - df["first_receipt"]).dt.days
    df["invoice_unit_price"] = (df["amount_invoiced"] / df["qty_invoiced"]).where(df["qty_invoiced"] > 0)
    df["source"] = "GRNI"
    return df


def recurring_accruals(rec):
    rec = rec.copy()
    rec["run_rate"] = rec[["aug_actual", "sep_actual", "oct_actual"]].mean(axis=1).round(0)
    rec["override_amount"] = pd.to_numeric(rec["override_amount"], errors="coerce")
    rec["basis"] = rec["override_amount"].notna().map({True: "Manager override", False: "3-month average"})
    rec["accrual"] = rec["override_amount"].fillna(rec["run_rate"]).where(rec["invoice_received"].str.upper() == "N", 0)
    rec.loc[rec["invoice_received"].str.upper() == "Y", "basis"] = "Invoice received - no accrual"
    rec["source"] = "Recurring"
    return rec


def exceptions(df):
    rows = []
    for _, r in df.iterrows():
        def add(kind, detail, action):
            rows.append(dict(po_number=r["po_number"], supplier=r["supplier"], exception=kind,
                             detail=detail, suggested_action=action, accrual=r["accrual"]))
        if r["cost_centre"] == "":
            add("MISSING_COST_CENTRE", "PO has no cost centre", "Get cost centre from budget holder before posting")
        if r["qty_invoiced"] > r["qty_received"]:
            add("INVOICED_NOT_RECEIVED", f"Invoiced {r['qty_invoiced']:.0f} vs received {r['qty_received']:.0f}",
                "Check for missing GRN; if goods not received, treat as prepayment")
        if r["qty_received"] > r["qty_ordered"]:
            add("OVER_RECEIPT", f"Received {r['qty_received']:.0f} vs ordered {r['qty_ordered']:.0f}",
                "Confirm with warehouse; raise PO amendment")
        if r["accrual"] > 0 and r["days_since_receipt"] > AGED_GRNI_DAYS:
            add("AGED_GRNI", f"{r['days_since_receipt']:.0f} days since first receipt",
                "Chase supplier for invoice or review for write-back")
        if pd.notna(r["invoice_unit_price"]) and abs(r["invoice_unit_price"] / r["unit_price"] - 1) > PRICE_TOLERANCE:
            add("PRICE_VARIANCE", f"Invoice price {r['invoice_unit_price']:.2f} vs PO {r['unit_price']:.2f}",
                "Query with procurement before approving invoice")
    return pd.DataFrame(rows)


def journal(grni, rec, period_end):
    lines = pd.concat([
        grni.loc[grni["accrual"] > MATERIALITY, ["gl_account", "cost_centre", "accrual", "source"]],
        rec.loc[rec["accrual"] > MATERIALITY, ["gl_account", "cost_centre", "accrual", "source"]],
    ])
    lines["cost_centre"] = lines["cost_centre"].replace("", "UNASSIGNED")
    dr = lines.groupby(["gl_account", "cost_centre"], as_index=False)["accrual"].sum()
    dr = dr.rename(columns={"accrual": "debit"})
    dr["credit"] = 0.0
    total = dr["debit"].sum()
    cr = pd.DataFrame([dict(gl_account=ACCRUALS_GL, cost_centre="BALANCE SHEET", debit=0.0, credit=total)])
    jnl = pd.concat([dr, cr], ignore_index=True)
    jnl.insert(0, "journal_date", period_end.date().isoformat())
    jnl["description"] = f"Month-end OpEx accrual {period_end:%b %Y} (auto-reverse 1st of next month)"
    jnl["reversing"] = "Y"
    assert round(jnl["debit"].sum() - jnl["credit"].sum(), 2) == 0, "Journal does not balance"
    return jnl


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--period-end", required=True)
    ap.add_argument("--data", default="sample_data")
    ap.add_argument("--out", default="output")
    a = ap.parse_args()

    period_end = pd.Timestamp(a.period_end)
    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    pos, grn, inv, rec = load(data, period_end)
    grni = grni_accruals(pos, grn, inv, period_end)
    recur = recurring_accruals(rec)
    exc = exceptions(grni)
    jnl = journal(grni, recur, period_end)

    detail = pd.concat([
        grni[["source", "po_number", "supplier", "description", "gl_account", "cost_centre",
              "qty_ordered", "qty_received", "qty_invoiced", "unit_price", "accrual"]],
        recur.rename(columns={"basis": "po_number"})[["source", "po_number", "supplier", "description",
                                                      "gl_account", "cost_centre", "accrual"]],
    ])
    detail[detail["accrual"] > 0].to_csv(out / "accruals_detail.csv", index=False)
    exc.to_csv(out / "exceptions_report.csv", index=False)
    jnl.to_csv(out / "accruals_journal.csv", index=False)

    g, r = grni["accrual"].sum(), recur["accrual"].sum()
    print(f"OpEx accruals for period ending {period_end:%d %b %Y}")
    print("-" * 52)
    print(f"PO lines reviewed            {len(grni):>10}")
    print(f"GRNI accrual                 £{g:>12,.2f}   ({(grni['accrual'] > 0).sum()} lines)")
    print(f"Recurring non-PO accrual     £{r:>12,.2f}   ({(recur['accrual'] > 0).sum()} lines)")
    print(f"Total accrual (Cr {ACCRUALS_GL})      £{g + r:>12,.2f}")
    print(f"Journal lines / balanced      {len(jnl):>10} / {'YES' if round(jnl['debit'].sum() - jnl['credit'].sum(), 2) == 0 else 'NO'}")
    print("-" * 52)
    print(f"Exceptions needing review    {len(exc):>10}")
    if len(exc):
        for k, v in exc["exception"].value_counts().items():
            print(f"  {k:<26} {v:>8}")
    print(f"\nFiles written to {out}/: accruals_detail.csv, exceptions_report.csv, accruals_journal.csv")


if __name__ == "__main__":
    main()
