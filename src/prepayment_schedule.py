"""
Prepayment release schedule for month-end close.

For each prepaid invoice in the register, spreads the cost straight-line over the months of
service, works out this period's release and the closing prepayment balance, and writes:
  - a 12-month release schedule (what hits the P&L each month)
  - a balanced release journal for the period (Dr expense / Cr prepayments)
  - the closing balance listing that supports the balance sheet reconciliation

Usage:
    python src/prepayment_schedule.py --period-end 2026-11-30
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

PREPAYMENTS_GL = "1300"


def months_between(start: pd.Timestamp, end: pd.Timestamp) -> int:
    """Whole calendar months from start month to end month, inclusive."""
    return (end.year - start.year) * 12 + (end.month - start.month) + 1


def build(register: pd.DataFrame, period_end: pd.Timestamp) -> pd.DataFrame:
    df = register.copy()
    df["service_months"] = [months_between(s, e) for s, e in zip(df["service_start"], df["service_end"])]
    df["monthly_release"] = (df["invoice_amount"] / df["service_months"]).round(2)
    elapsed = [months_between(s, period_end) for s in df["service_start"]]
    df["months_released"] = [max(0, min(m, n)) for m, n in zip(elapsed, df["service_months"])]
    df["released_to_date"] = (df["monthly_release"] * df["months_released"]).round(2)
    # last month picks up any rounding so the prepayment clears to exactly zero
    df.loc[df["months_released"] == df["service_months"], "released_to_date"] = df["invoice_amount"]
    in_period = (df["service_start"] <= period_end) & (df["service_end"] >= period_end.replace(day=1))
    prior = [max(0, min(m - 1, n)) for m, n in zip(elapsed, df["service_months"])]
    df["release_this_period"] = (df["released_to_date"] - (df["monthly_release"] * pd.Series(prior, index=df.index)).round(2)).where(in_period, 0).round(2)
    df["closing_balance"] = (df["invoice_amount"] - df["released_to_date"]).round(2)
    return df


def schedule(df: pd.DataFrame, period_end: pd.Timestamp, months: int = 12) -> pd.DataFrame:
    cols = pd.period_range(period_end.to_period("M"), periods=months, freq="M")
    out = df[["ref", "supplier", "description"]].copy()
    for p in cols:
        start, end = p.start_time, p.end_time.normalize()
        active = (df["service_start"] <= end) & (df["service_end"] >= start)
        out[str(p)] = df["monthly_release"].where(active, 0.0)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--period-end", required=True)
    ap.add_argument("--data", default="sample_data")
    ap.add_argument("--out", default="output")
    a = ap.parse_args()
    period_end = pd.Timestamp(a.period_end)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    reg = pd.read_csv(Path(a.data) / "prepayments_register.csv", parse_dates=["service_start", "service_end"],
                      dtype={"gl_expense": str})
    df = build(reg, period_end)

    rel = df[df["release_this_period"] > 0]
    dr = rel.groupby(["gl_expense", "cost_centre"], as_index=False)["release_this_period"].sum()
    dr.columns = ["gl_account", "cost_centre", "debit"]
    dr["credit"] = 0.0
    cr = pd.DataFrame([dict(gl_account=PREPAYMENTS_GL, cost_centre="BALANCE SHEET", debit=0.0, credit=dr["debit"].sum())])
    jnl = pd.concat([dr, cr], ignore_index=True)
    jnl.insert(0, "journal_date", period_end.date().isoformat())
    jnl["description"] = f"Prepayment release {period_end:%b %Y}"
    assert round(jnl["debit"].sum() - jnl["credit"].sum(), 2) == 0

    df.to_csv(out / "prepayments_balances.csv", index=False, date_format="%Y-%m-%d")
    schedule(df, period_end).to_csv(out / "prepayments_12m_schedule.csv", index=False)
    jnl.to_csv(out / "prepayments_journal.csv", index=False)

    print(f"Prepayments for period ending {period_end:%d %b %Y}")
    print("-" * 52)
    print(f"Prepaid invoices in register {len(df):>10}")
    print(f"Released to P&L this period  £{df['release_this_period'].sum():>12,.2f}")
    print(f"Closing balance (Dr {PREPAYMENTS_GL})    £{df['closing_balance'].sum():>12,.2f}")
    print(f"Fully released this period   {int(((df['closing_balance'] == 0) & (df['release_this_period'] > 0)).sum()):>10}")
    print(f"Not yet started (future)     {int((df['months_released'] == 0).sum()):>10}")
    print(f"\nFiles written to {out}/: prepayments_balances.csv, prepayments_12m_schedule.csv, prepayments_journal.csv")


if __name__ == "__main__":
    main()
