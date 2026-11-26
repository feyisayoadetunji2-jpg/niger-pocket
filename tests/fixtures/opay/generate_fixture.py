#!/usr/bin/env python3
import json
import zlib
from decimal import Decimal

def generate_opay_fixture_data():
    # 1. External Inflows (7 transfers = ₦221,800.00)
    inflows = [
        ("Transfer from SENDER ALPHA", Decimal("50000.00"), "261018001001"),
        ("Transfer from SENDER BETA", Decimal("40000.00"), "261022002002"),
        ("Transfer from SENDER GAMMA", Decimal("35000.00"), "261028003003"),
        ("Transfer from SENDER DELTA", Decimal("30000.00"), "261102004004"),
        ("Transfer from SENDER EPSILON", Decimal("25000.00"), "261107005005"),
        ("Transfer from SENDER ZETA", Decimal("20000.00"), "261112006006"),
        ("Transfer from SENDER ETA", Decimal("21800.00"), "261116007007"),
    ]

    # 2. 51 External Outflows totalling ₦225,664.94
    # Including 4 EaseMoni+ repayments = ₦4,494.94
    easemoni = [
        ("EaseMoni+ loan repayment", Decimal("1000.00"), "261020008001"),
        ("EaseMoni+ loan repayment", Decimal("1000.00"), "261027008002"),
        ("EaseMoni+ loan repayment", Decimal("1247.47"), "261103008003"),
        ("EaseMoni+ loan repayment", Decimal("1247.47"), "261110008004"),
    ]

    # 47 other outflows = ₦221,170.00
    other_outflows = []
    # 10 transfers to people (₦10,000 each = ₦100,000)
    for i in range(10):
        other_outflows.append((f"Transfer to RECIPIENT {i+1}", Decimal("10000.00"), f"261019009{i:03d}"))
    # 10 airtime/data purchases (₦2,000 each = ₦20,000)
    for i in range(10):
        other_outflows.append((f"Airtime purchase - TELCO {i+1}", Decimal("2000.00"), f"261021009{i:03d}"))
    # 10 betting deposits (₦3,000 each = ₦30,000)
    for i in range(10):
        other_outflows.append((f"Betting funding - BETWAY {i+1}", Decimal("3000.00"), f"261025009{i:03d}"))
    # 10 utility payments (₦5,000 each = ₦50,000)
    for i in range(10):
        other_outflows.append((f"Electricity bill token {i+1}", Decimal("5000.00"), f"261029009{i:03d}"))
    # 6 church / charitable donations (₦3,500 each = ₦21,000)
    for i in range(6):
        other_outflows.append((f"Tithe and offering {i+1}", Decimal("3500.00"), f"261105009{i:03d}"))
    # 1 stamp duty (₦170.00)
    other_outflows.append(("Electronic Money Transfer Levy Stamp Duty", Decimal("170.00"), "261115009099"))

    outflows = easemoni + other_outflows
    assert len(outflows) == 51, f"Expected 51 outflows, got {len(outflows)}"
    assert sum(amt for _, amt, _ in outflows) == Decimal("225664.94"), f"Outflows sum: {sum(amt for _, amt, _ in outflows)}"

    # 3. 31 Daily OWealth Interest credits = ₦56.95 in Savings
    # 29 days @ 1.84 = 53.36, 1 day @ 1.80 = 1.80, 1 day @ 1.79 = 1.79 -> 53.36 + 1.80 + 1.79 = 56.95
    interests = []
    for day in range(1, 32):
        if day <= 29:
            amt = Decimal("1.84")
        elif day == 30:
            amt = Decimal("1.80")
        else:
            amt = Decimal("1.79")
        interests.append((f"OWealth Daily Interest Day {day}", amt, f"2610{day:02d}INT999"))
    assert len(interests) == 31
    assert sum(amt for _, amt, _ in interests) == Decimal("56.95")

    # 4. 57 Linked Pairs:
    # 50 "OWealth Withdrawal" pairs: each funding one of the first 50 outflows.
    # Outflow 51 (stamp duty ₦170) + remainder funded by cash, so 50 withdrawals:
    withdrawals = []
    # 50 withdrawals matching first 50 outflows amounts:
    for i in range(50):
        outflow_desc, outflow_amt, outflow_ref = outflows[i]
        # In OPay, the withdrawal pair has its own shared reference
        w_ref = f"26WTH{i:04d}000000"
        withdrawals.append((outflow_amt, w_ref))
    # Adjust last withdrawal to make exactly ₦225,664.94
    diff = Decimal("225664.94") - sum(amt for amt, _ in withdrawals)
    last_amt, last_ref = withdrawals[-1]
    withdrawals[-1] = (last_amt + diff, last_ref)
    assert sum(amt for amt, _ in withdrawals) == Decimal("225664.94")
    assert len(withdrawals) == 50

    # 7 "Auto-save to OWealth Balance" pairs matching the 7 external inflows (₦221,800.00)
    autosaves = []
    for i, (_, amt, ref) in enumerate(inflows):
        autosaves.append((amt, f"26ASV{i:04d}000000"))
    assert sum(amt for amt, _ in autosaves) == Decimal("221800.00")
    assert len(autosaves) == 7

    # Total internal pairs = 50 + 7 = 57 pairs
    return inflows, outflows, interests, withdrawals, autosaves


def build_statement_rows():
    inflows, outflows, interests, withdrawals, autosaves = generate_opay_fixture_data()

    # -------------------------------------------------------------
    # BUILD WALLET ROWS (115 rows: 58 debits, 57 credits)
    # Opening balance: ₦0.00, Closing balance: ₦0.00
    # -------------------------------------------------------------
    wallet_rows = []
    wallet_bal = Decimal("0.00")

    # Sequence of events:
    # 7 times: external credit arrives -> auto-save debit moves it to Savings (7 credits, 7 debits)
    for i in range(7):
        desc, amt, ref = inflows[i]
        wallet_bal += amt
        wallet_rows.append({
            "time": f"2026-10-{18+i*4:02d} 09:00:00",
            "value_date": f"2026-10-{18+i*4:02d}",
            "description": desc,
            "debit": None,
            "credit": amt,
            "balance": wallet_bal,
            "channel": "Mobile",
            "ref": ref,
            "direction": "credit",
            "kind": "income",
            "account": "Wallet Account"
        })
        # Auto-save sweep
        asv_amt, asv_ref = autosaves[i]
        wallet_bal -= asv_amt
        wallet_rows.append({
            "time": f"2026-10-{18+i*4:02d} 09:00:05",
            "value_date": f"2026-10-{18+i*4:02d}",
            "description": "Auto-save to OWealth Balance",
            "debit": asv_amt,
            "credit": None,
            "balance": wallet_bal,
            "channel": "Mobile",
            "ref": asv_ref,
            "direction": "debit",
            "kind": "transfer",
            "account": "Wallet Account"
        })

    # 50 times: OWealth withdrawal credit funds payment debit (50 credits, 50 debits)
    for i in range(50):
        w_amt, w_ref = withdrawals[i]
        wallet_bal += w_amt
        wallet_rows.append({
            "time": f"2026-10-{19+i//2:02d} 14:{i%60:02d}:00",
            "value_date": f"2026-10-{19+i//2:02d}",
            "description": "OWealth Withdrawal",
            "debit": None,
            "credit": w_amt,
            "balance": wallet_bal,
            "channel": "Mobile",
            "ref": w_ref,
            "direction": "credit",
            "kind": "transfer",
            "account": "Wallet Account"
        })

        out_desc, out_amt, out_ref = outflows[i]
        wallet_bal -= out_amt
        wallet_rows.append({
            "time": f"2026-10-{19+i//2:02d} 14:{i%60:02d}:05",
            "value_date": f"2026-10-{19+i//2:02d}",
            "description": out_desc,
            "debit": out_amt,
            "credit": None,
            "balance": wallet_bal,
            "channel": "Mobile",
            "ref": out_ref,
            "direction": "debit",
            "kind": "expense",
            "account": "Wallet Account"
        })

    # Outflow 51 (Stamp duty: ₦170.00) - completes 58 debits and 51 outflows
    out_desc, out_amt, out_ref = outflows[50]
    wallet_bal -= out_amt
    wallet_rows.append({
        "time": "2026-11-17 18:00:00",
        "value_date": "2026-11-17",
        "description": out_desc,
        "debit": out_amt,
        "credit": None,
        "balance": wallet_bal,
        "channel": "System",
        "ref": out_ref,
        "direction": "debit",
        "kind": "expense",
        "account": "Wallet Account"
    })

    assert len(wallet_rows) == 115, f"Wallet rows: {len(wallet_rows)}"
    wallet_debits = sum(r["debit"] for r in wallet_rows if r["debit"] is not None)
    wallet_credits = sum(r["credit"] for r in wallet_rows if r["credit"] is not None)
    assert wallet_debits == Decimal("447464.94"), f"Wallet debits: {wallet_debits}"
    assert wallet_credits == Decimal("447464.94"), f"Wallet credits: {wallet_credits}"
    assert wallet_bal == Decimal("0.00")

    # -------------------------------------------------------------
    # BUILD SAVINGS ROWS (88 rows: 50 debits, 38 credits)
    # Opening balance: ₦5,016.32, Closing balance: ₦1,208.33
    # -------------------------------------------------------------
    savings_rows = []
    savings_bal = Decimal("5016.32")

    # 50 OWealth Withdrawal debits (= ₦225,664.94)
    # 7 Auto-save credits (= ₦221,800.00)
    # 31 Daily interest credits (= ₦56.95)
    # Total = 50 + 7 + 31 = 88 rows

    # Interleave events in chronological order:
    # 1. 7 Auto-save credits
    for i in range(7):
        asv_amt, asv_ref = autosaves[i]
        savings_bal += asv_amt
        savings_rows.append({
            "time": f"2026-10-{18+i*4:02d} 09:00:05",
            "value_date": f"2026-10-{18+i*4:02d}",
            "description": "Auto-save to OWealth Balance",
            "debit": None,
            "credit": asv_amt,
            "balance": savings_bal,
            "channel": "Mobile",
            "ref": asv_ref,
            "direction": "credit",
            "kind": "transfer",
            "account": "Savings Account"
        })

    # 2. 50 OWealth Withdrawal debits
    for i in range(50):
        w_amt, w_ref = withdrawals[i]
        savings_bal -= w_amt
        savings_rows.append({
            "time": f"2026-10-{19+i//2:02d} 14:{i%60:02d}:00",
            "value_date": f"2026-10-{19+i//2:02d}",
            "description": "OWealth Withdrawal",
            "debit": w_amt,
            "credit": None,
            "balance": savings_bal,
            "channel": "Mobile",
            "ref": w_ref,
            "direction": "debit",
            "kind": "transfer",
            "account": "Savings Account"
        })

    # 3. 31 Daily Interest credits
    for i in range(31):
        desc, amt, ref = interests[i]
        savings_bal += amt
        savings_rows.append({
            "time": f"2026-10-{18+i%30:02d} 00:00:01",
            "value_date": f"2026-10-{18+i%30:02d}",
            "description": desc,
            "debit": None,
            "credit": amt,
            "balance": savings_bal,
            "channel": "System",
            "ref": ref,
            "direction": "credit",
            "kind": "income",
            "account": "Savings Account"
        })

    assert len(savings_rows) == 88, f"Savings rows: {len(savings_rows)}"
    savings_debits = sum(r["debit"] for r in savings_rows if r["debit"] is not None)
    savings_credits = sum(r["credit"] for r in savings_rows if r["credit"] is not None)
    assert savings_debits == Decimal("225664.94"), f"Savings debits: {savings_debits}"
    assert savings_credits == Decimal("221856.95"), f"Savings credits: {savings_credits}"
    assert savings_bal == Decimal("1208.33"), f"Savings balance: {savings_bal}"

    all_rows = wallet_rows + savings_rows
    assert len(all_rows) == 203, f"Total rows: {len(all_rows)}"
    return wallet_rows, savings_rows, all_rows


def build_pdf_binary(wallet_rows, savings_rows):
    # Assemble PDF with word layout
    # Layout dimensions: 612 x 792 pt
    # Col X coordinates:
    # Trans. Time: 35
    # Value Date: 120
    # Description: 180
    # Debit: 300
    # Credit: 360
    # Balance After: 420
    # Channel: 480
    # Transaction Reference: 530

    pages = []

    # Helper to generate page stream
    def make_page(header_lines, rows):
        stream = b"BT\n/F1 8 Tf\n"
        y = 750
        for x, text in header_lines:
            stream += f"1 0 0 1 {x} {y} Tm ({text}) Tj\n".encode("latin1")
            y -= 12

        y -= 8
        # Table Header
        stream += b"1 0 0 1 35 " + str(y).encode() + b" Tm (Trans. Time) Tj\n"
        stream += b"1 0 0 1 120 " + str(y).encode() + b" Tm (Value Date) Tj\n"
        stream += b"1 0 0 1 180 " + str(y).encode() + b" Tm (Description) Tj\n"
        stream += b"1 0 0 1 300 " + str(y).encode() + b" Tm (Debit) Tj\n"
        stream += b"1 0 0 1 360 " + str(y).encode() + b" Tm (Credit) Tj\n"
        stream += b"1 0 0 1 420 " + str(y).encode() + b" Tm (Balance After) Tj\n"
        stream += b"1 0 0 1 480 " + str(y).encode() + b" Tm (Channel) Tj\n"
        stream += b"1 0 0 1 530 " + str(y).encode() + b" Tm (Transaction Reference) Tj\n"
        y -= 14

        for r in rows:
            # Row Start in Trans. Time
            stream += f"1 0 0 1 35 {y} Tm ({r['time']}) Tj\n".encode("latin1")
            stream += f"1 0 0 1 120 {y} Tm ({r['value_date']}) Tj\n".encode("latin1")

            # Wrap description if long at a clean word boundary
            desc = r['description']
            if len(desc) > 20 and " " in desc:
                # Find space closest to midpoint
                mid = len(desc) // 2
                spaces = [i for i, ch in enumerate(desc) if ch == " "]
                best_space = min(spaces, key=lambda idx: abs(idx - mid))
                part1 = desc[:best_space]
                part2 = desc[best_space+1:].strip()
                stream += f"1 0 0 1 180 {y} Tm ({part1}) Tj\n".encode("latin1")
                stream += f"1 0 0 1 180 {y-8} Tm ({part2}) Tj\n".encode("latin1")
            else:
                stream += f"1 0 0 1 180 {y} Tm ({desc}) Tj\n".encode("latin1")

            # Debit / Credit
            deb_txt = f"{r['debit']:,.2f}" if r['debit'] is not None else "--"
            cred_txt = f"{r['credit']:,.2f}" if r['credit'] is not None else "--"
            stream += f"1 0 0 1 300 {y} Tm ({deb_txt}) Tj\n".encode("latin1")
            stream += f"1 0 0 1 360 {y} Tm ({cred_txt}) Tj\n".encode("latin1")

            bal_txt = f"{r['balance']:,.2f}" if r['balance'] is not None else "--"
            stream += f"1 0 0 1 420 {y} Tm ({bal_txt}) Tj\n".encode("latin1")
            stream += f"1 0 0 1 480 {y} Tm ({r['channel']}) Tj\n".encode("latin1")

            # Wrap reference across two lines to test concatenation without gaps
            ref = r['ref']
            ref1 = ref[:8]
            ref2 = ref[8:]
            stream += f"1 0 0 1 530 {y} Tm ({ref1}) Tj\n".encode("latin1")
            stream += f"1 0 0 1 530 {y-8} Tm ({ref2}) Tj\n".encode("latin1")

            y -= 18

        stream += b"ET\n"
        return stream

    # Split Wallet rows across 4 pages (~30 rows per page)
    wallet_headers = [
        (35, "OPay Digital Services Limited - Statement of Account"),
        (35, "Account Holder: JOHN DOE"),
        (35, "Section: Wallet Account"),
        (35, "Period: 18/10/2026 - 17/11/2026"),
        (35, "Opening Balance: 0.00 | Total Debit: 447,464.94 (58) | Total Credit: 447,464.94 (57) | Closing Balance: 0.00")
    ]
    for i in range(0, len(wallet_rows), 30):
        chunk = wallet_rows[i:i+30]
        pages.append(make_page(wallet_headers if i == 0 else [(35, "Wallet Account (Continued)")], chunk))

    # Split Savings rows across 3 pages (~30 rows per page)
    savings_headers = [
        (35, "OPay Digital Services Limited - Statement of Account"),
        (35, "Account Holder: JOHN DOE"),
        (35, "Section: Savings Account (OWealth)"),
        (35, "Period: 18/10/2026 - 17/11/2026"),
        (35, "Opening Balance: 5,016.32 | Total Debit: 225,664.94 (50) | Total Credit: 221,856.95 (38) | Closing Balance: 1,208.33")
    ]
    for i in range(0, len(savings_rows), 30):
        chunk = savings_rows[i:i+30]
        pages.append(make_page(savings_headers if i == 0 else [(35, "Savings Account (Continued)")], chunk))

    # Assemble PDF bytes
    page_obj_ids = []
    current_id = 5
    page_records = []
    for content_stream in pages:
        comp_stream = zlib.compress(content_stream)
        stream_id = current_id
        current_id += 1
        page_id = current_id
        current_id += 1
        page_obj_ids.append(page_id)
        page_records.append((page_id, stream_id, len(comp_stream), comp_stream))

    out = b"%PDF-1.4\n"
    offsets = {}

    def add_obj(num, body):
        nonlocal out
        offsets[num] = len(out)
        out += f"{num} 0 obj\n".encode() + body + b"\nendobj\n"

    add_obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    add_obj(2, f"<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_ids)} >>".encode())
    add_obj(3, b"<< /Type /Outlines /Count 0 >>")
    add_obj(4, b"<< /Type /Font /Subtype /Type1 /Name /F1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")

    for pid, sid, slen, sdata in page_records:
        add_obj(sid, f"<< /Length {slen} /Filter /FlateDecode >>\nstream\n".encode() + sdata + b"\nendstream")
        add_obj(pid, f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents {sid} 0 R >>".encode())

    startxref = len(out)
    out += f"xref\n0 {current_id}\n0000000000 65535 f \n".encode()
    for i in range(1, current_id):
        out += f"{offsets[i]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {current_id} /Root 1 0 R >>\nstartxref\n{startxref}\n%%EOF".encode()
    return out


def main():
    wallet_rows, savings_rows, all_rows = build_statement_rows()
    pdf_bytes = build_pdf_binary(wallet_rows, savings_rows)

    with open("tests/fixtures/opay/opay_statement_anonymized.pdf", "wb") as f:
        f.write(pdf_bytes)

    expected_data = {
        "ground_truth_table": {
            "wallet": {
                "opening_balance": 0.00,
                "total_debits": 447464.94,
                "debit_count": 58,
                "total_credits": 447464.94,
                "credit_count": 57,
                "closing_balance": 0.00,
                "row_count": 115
            },
            "savings": {
                "opening_balance": 5016.32,
                "total_debits": 225664.94,
                "debit_count": 50,
                "total_credits": 221856.95,
                "credit_count": 38,
                "closing_balance": 1208.33,
                "row_count": 88
            },
            "both": {
                "opening_balance": 5016.32,
                "total_debits": 673129.88,
                "debit_count": 108,
                "total_credits": 669321.89,
                "credit_count": 95,
                "closing_balance": 1208.33,
                "row_count": 203
            }
        },
        "breakdown": {
            "external_credits_count": 7,
            "external_credits_total": 221800.00,
            "interest_credits_count": 31,
            "interest_credits_total": 56.95,
            "external_debits_count": 51,
            "external_debits_total": 225664.94,
            "internal_pairs_count": 57,
            "internal_pairs_amount": 447464.94,
            "net_change": -3807.99,
            "final_total_balance": 1208.33
        },
        "dashboard": {
            "income": 221856.95,
            "expenses": 225664.94,
            "net": -3807.99,
            "total_balance": 1208.33
        },
        "total_rows_count": 203
    }

    with open("tests/fixtures/opay/expected.json", "w") as f:
        json.dump(expected_data, f, indent=2)

    print(f"Generated PDF ({len(pdf_bytes)} bytes) and expected.json successfully.")


if __name__ == "__main__":
    main()
