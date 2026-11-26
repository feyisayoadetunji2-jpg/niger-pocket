# Supported Bank Statement Formats Matrix (Phase F8)

NaijaPocket is a **universal** bank statement importer. It is designed to reliably ingest statements from traditional commercial banks, modern fintechs, microfinance banks, and international standards.

In accordance with Phase F8 requirements, support status is strictly and honestly documented below based on verified automated tests and golden comparison fixtures.

---

## 1. Supported Formats Matrix

| Institution / Standard | Format(s) | Supported File Types | Status | Fixture Nature | ₦0.00 Reconciliation | Last Verified | Notes |
|:---|:---|:---|:---|:---|:---|:---|:---|
| **OPay** | PDF (Layout-Aware) | `.pdf` | **Supported** | Real Anonymized Sample | Verified | 2026-11-24 | Multi-stream separation (Wallet vs Savings OWealth), 57 internal transfer pairs, balance chain. |
| **GTBank** (Guaranty Trust) | CSV / Excel / PDF | `.csv`, `.xlsx`, `.pdf` | **Supported** | Faithful Multi-Column | Verified | 2026-11-24 | Multi-column (Debit & Credit), EMTL stamp duty (₦50.00), transfer charges, salary credits. |
| **Access Bank** | CSV / Signed Amount | `.csv` | **Supported** | Faithful Signed Amount | Verified | 2026-11-24 | Single signed Amount column (-debit, +credit), SMS alert charges, dividend credits. |
| **Zenith Bank** | CSV (Semicolon / Comma Decimal) | `.csv` | **Supported** | Faithful Semicolon Format | Verified | 2026-11-24 | Semicolon delimiters, European comma decimals (`8500,00`), Withdrawal & Deposit columns. |
| **Kuda Bank** | CSV / Digital PDF | `.csv`, `.pdf` | **Supported** | Faithful Microfinance Export | Verified | 2026-11-24 | Spend + Save automated vault transfers, card transactions, intra-bank transfers. |
| **PalmPay** | CSV / Wallet Export | `.csv` | **Supported** | Faithful Wallet Export | Verified | 2026-11-24 | Daily cash interest, airtime coupons, betting wallet funding & payout, wallet balance progression. |
| **First Bank of Nigeria** | CSV / PDF | `.csv`, `.pdf` | **Supported** | Faithful Multi-Column | Verified | 2026-11-24 | Reversals of failed ATM dispenses, merchant refunds, loan disbursements & repayments. |
| **Universal OFX** | OFX 1.0 & 2.0 | `.ofx`, `.qfx`, `.qbo` | **Supported** | Standard Financial Spec | Verified | 2026-11-24 | Banking `STMTTRN` tags, `FITID` deduplication, `TRNTYPE` normalization. |
| **Universal MT940** | SWIFT MT940 | `.mt940`, `.sta`, `.940` | **Supported** | Standard SWIFT Spec | Verified | 2026-11-24 | Tag `:60F:` opening balance, Tag `:61:` transaction line, Tag `:62F:` closing balance. |
| **Universal CAMT.053**| ISO 20022 XML | `.xml` | **Supported** | Standard ISO 20022 Spec | Verified | 2026-11-24 | `OPBD` opening balance, `CLBD` closing balance, `Ntry` debit/credit entry records. |
| **United Bank for Africa (UBA)** | CSV / PDF | `.csv`, `.pdf` | **Unverified** | No Real Golden Fixture | Pending Sample | 2026-11-24 | Marked honestly as Unverified until owner/tester sample is supplied. |
| **Stanbic IBTC** | CSV / PDF | `.csv`, `.pdf` | **Unverified** | No Real Golden Fixture | Pending Sample | 2026-11-24 | Marked honestly as Unverified until owner/tester sample is supplied. |
| **Fidelity Bank** | CSV / PDF | `.csv`, `.pdf` | **Unverified** | No Real Golden Fixture | Pending Sample | 2026-11-24 | Marked honestly as Unverified until owner/tester sample is supplied. |
| **Scanned Images & Photos** | Scanned PDF / Images | `.jpg`, `.png`, scan `.pdf`| **Unsupported** | Scanned / No Text Layer | Refused Loudly | 2026-11-24 | Refused immediately with explicit guidance to prevent OCR balance hallucinations. |
| **Password-Protected PDFs** | Encrypted PDF | `.pdf` | **Unsupported** | Password Encrypted | Refused Loudly | 2026-11-24 | Refused immediately with prompt to unlock or export unencrypted statement. |

---

## 2. Invariant Accuracy Rules Across All Adapters

Every supported adapter must satisfy the four universal rules:
1. **Direction Correctness:** External inflows must never be labeled as expenses, and outflows must never be labeled as income.
2. **Balance-Chain Verification:** Every transaction row must mathematically satisfy:
   $$\text{Previous Balance} - \text{Debit} + \text{Credit} = \text{Balance After}$$
3. **Per-Account ₦0.00 Reconciliation:** Statement opening balance plus total credits minus total debits must equal statement closing balance with zero discrepancy.
4. **Honest Classification:** Zero blind fallbacks to Transportation or Salary. Nuanced Nigerian financial types (loan repayment, interest income, bank charge, loan disbursement, internal transfer) are cleanly preserved.
