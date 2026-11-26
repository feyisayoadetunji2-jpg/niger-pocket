import re
import html
import uuid
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone, date
from api.services import db_client, to_decimal, TWO_PLACES, calculate_financial_summary

# ==============================================================================
# 1. LAUNCH GUIDES REPOSITORY (THE 8 CANONICAL NIGERIAN FINANCIAL GUIDES)
# ==============================================================================
STANDARD_DISCLAIMER = (
    "Standard disclaimer: This guide is provided for general financial literacy and educational "
    "purposes only and does not constitute financial, investment, or legal advice. NaijaPocket does "
    "not broker loans, endorse specific investment assets, or sell financial products."
)

LAUNCH_GUIDES = [
    {
        "id": "c1-guide-01",
        "slug": "emergency-fund-high-inflation",
        "title": "Emergency Fund in a High-Inflation Economy",
        "summary": "Why holding paper cash in high inflation loses purchasing power, and how to structure a 3-6 month essential buffer using liquid high-yield vaults.",
        "takeaway": "Never keep emergency funds in physical cash or zero-yield current accounts; hold 3-6 months essential expenses in accessible yield-bearing accounts.",
        "reading_time": "4 min read",
        "reading_time_minutes": 4,
        "difficulty": "beginner",
        "category": "saving-money",
        "tags": ["emergency-fund", "inflation", "high-yield", "cbn", "savings"],
        "last_reviewed_date": "2026-11-20",
        "calculator": {
            "type": "emergency_fund",
            "name": "Inflation-Adapted Emergency Buffer Calculator",
            "description": "Calculates your target emergency fund in months of essential living costs, with an optional NBS headline inflation overlay."
        },
        "citations": [
            {
                "claim": "Nigeria headline CPI inflation recorded at 33.88%",
                "source": "National Bureau of Statistics (NBS) CPI Report",
                "date": "2024-10-31",
                "url": "https://nigerianstat.gov.ng"
            },
            {
                "claim": "Central Bank of Nigeria Monetary Policy Rate at 27.25%",
                "source": "Central Bank of Nigeria (CBN) MPC Communique No. 155",
                "date": "2024-11-26",
                "url": "https://www.cbn.gov.ng"
            }
        ],
        "content": """### Surviving Emergencies in Nigeria Without Falling Into Predatory Debt

When headline inflation reaches 33.88% (NBS), holding large sums of physical paper cash under your mattress or in a 0% current bank account is a guaranteed loss of purchasing power. However, having zero liquid buffer is even more dangerous: an unexpected generator repair, hospital bill, or family emergency forces you to borrow from loan apps charging 20% to 35% monthly interest.

#### 1. Define 'Essential Expenses' Only
An emergency fund is not your total monthly spending. It is strictly your **bare-bones survival burn rate**:
- Food staples (rice, beans, cooking oil, garri).
- Electricity tokens and generator fuel (petrol/diesel).
- Essential local transportation or fuel for work commute.
- Minimum communication/data to earn a living.

#### 2. The 3-Tier Nigerian Emergency Bucket
1. **Tier 1 (Instant Cash - 1 Month):** Kept in a commercial bank account or fintech wallet with an active debit card for midnight emergencies.
2. **Tier 2 (Liquid Yield Vault - 2 to 3 Months):** Kept in an interest-bearing locked vault (e.g., Money Market Fund or fintech high-yield vault) earning 15% to 22% annual yield. Liquid within 24 to 48 hours.
3. **Tier 3 (Bulk Inflation Hedge):** Non-perishable staple food inventory purchased in bulk at the start of pay cycles to lock in current market prices.

#### 3. How to Start Today
Start with a **₦50,000 Starter Cushion**. Once that is secured, build towards 3 months of essential expenses. Use the interactive calculator below to determine your exact target.
"""
    },
    {
        "id": "c1-guide-02",
        "slug": "50-30-20-nigerian-incomes",
        "title": "50/30/20 Adapted to Nigerian Incomes",
        "summary": "Why the classic Western 50/30/20 budgeting rule fails under Nigerian cost-of-living realities, and how to apply the 65/20/15 framework.",
        "takeaway": "Traditional 50% needs budgeting fails in Nigeria; adapt your baseline to 65% survival needs, 20% flexible wants/black tax, and 15% non-negotiable savings.",
        "reading_time": "5 min read",
        "reading_time_minutes": 5,
        "difficulty": "beginner",
        "category": "budgeting",
        "tags": ["budgeting", "50-30-20", "black-tax", "fuel", "cost-of-living"],
        "last_reviewed_date": "2026-11-20",
        "calculator": {
            "type": "adapted_budget",
            "name": "Adapted Nigerian Budget Ratio Calculator",
            "description": "Calculates realistic spending limits based on the 65/20/15 rule adapted to local realities."
        },
        "citations": [
            {
                "claim": "Food inflation in Nigeria exceeds 39%, heavily weighting household consumption baskets",
                "source": "National Bureau of Statistics (NBS) Consumer Price Index",
                "date": "2024-10-31",
                "url": "https://nigerianstat.gov.ng"
            }
        ],
        "content": """### Why the Traditional 50/30/20 Rule Breaks Down in Lagos and Abuja

The classic personal finance textbook rule says:
- 50% for Needs
- 30% for Wants
- 20% for Savings

For the vast majority of urban Nigerians, food alone consumes 40% to 50% of monthly earnings. Add public transport or fuel at ₦1,050/litre, electricity tariffs, and housing rent, and **essential needs easily hit 65% to 75%** of net income. Attempting to fit a Nigerian reality into a 50% needs box causes guilt and budget abandonment.

#### The Realistic Nigerian Adaptation: 65 / 20 / 15
1. **65% Essential Survival (Needs):**
   - Food and groceries.
   - Transport / fuel / public bus fares.
   - Generator fuel and electricity tokens.
   - Rent amortization (saving monthly toward annual lump-sum rent).
2. **20% Flexible Wants & Family Black Tax:**
   - Airtime, mobile data, streaming, dining out.
   - **Family Support ('Black Tax'):** Treat family contributions as a dedicated budget line with an explicit ceiling so you never give away your survival money.
3. **15% Non-Negotiable Savings & Buffer:**
   - 10% toward emergency buffer and locked savings.
   - 5% shock buffer for unpredictable generator breakdowns or transit price surges.

#### Core Execution Rule: Pay Yourself First
Save the 15% immediately when your salary or client payment clears. Never save 'whatever is left at the end of the month'—in high inflation, there is never anything left.
"""
    },
    {
        "id": "c1-guide-03",
        "slug": "debt-snowball-vs-avalanche",
        "title": "Debt Snowball vs Avalanche: Escaping the Nigerian Debt Cycle",
        "summary": "Compare the psychology of debt snowball with the mathematical efficiency of debt avalanche to eliminate loan apps and high-interest borrowing.",
        "takeaway": "Use Debt Avalanche if you have high-rate predatory loans (> 15%/month) to stop interest bleeding; use Debt Snowball if you need quick psychological wins.",
        "reading_time": "5 min read",
        "reading_time_minutes": 5,
        "difficulty": "intermediate",
        "category": "debt-loans",
        "tags": ["debt", "snowball", "avalanche", "loan-apps", "payoff"],
        "last_reviewed_date": "2026-11-20",
        "calculator": {
            "type": "debt_payoff",
            "name": "Debt Payoff Strategy Comparator",
            "description": "Compares total interest paid and payoff order under Snowball vs Avalanche strategies."
        },
        "citations": [
            {
                "claim": "FCCPC regulations require digital lenders to disclose all annual interest rates and prohibit abusive recovery",
                "source": "Federal Competition and Consumer Protection Commission (FCCPC)",
                "date": "2023-08-01",
                "url": "https://fccpc.gov.ng"
            }
        ],
        "content": """### Taking Control: Snowball vs Avalanche

When debt accumulates across multiple platforms—quick-credit fintech apps, friends and family loans, and bank overdrafts—panic often sets in. Choosing a structured repayment strategy prevents missed deadlines and predatory harassment.

#### Method 1: The Debt Avalanche (Mathematical Winner)
- **Strategy:** Pay minimums on all obligations, but direct all surplus cash toward the debt with the **highest annual interest rate (APR)**.
- **Best For:** Borrowers with predatory loan app debt charging 15% to 30% monthly. Mathematically, this saves the highest amount in compounding interest charges.

#### Method 2: The Debt Snowball (Psychological Momentum)
- **Strategy:** Pay minimums on all obligations, but direct all surplus cash toward the debt with the **smallest absolute balance**, regardless of interest rate.
- **Best For:** Borrowers feeling paralyzed or overwhelmed. Knocking out a ₦15,000 loan completely in 2 weeks creates a psychological win and frees up cash flow.

#### The Nigerian Hybrid Rule
If any of your lenders are unlicensed digital loan apps threatening harassment, prioritize clearing or restructuring them immediately to protect your peace of mind and reputation, regardless of balance size.
"""
    },
    {
        "id": "c1-guide-04",
        "slug": "reading-a-bank-statement",
        "title": "Reading a Bank Statement: Uncovering Hidden Fees & Leakages",
        "summary": "How to decode complex Nigerian bank narrations, identify electronic transfer levies, card maintenance fees, and spot unauthorized debits.",
        "takeaway": "Review monthly statements for hidden SMS alert charges, electronic levy deductions, and unrecognized POS charges that quietly drain your balance.",
        "reading_time": "4 min read",
        "reading_time_minutes": 4,
        "difficulty": "beginner",
        "category": "personal-finance",
        "tags": ["bank-statement", "fees", "cbn-guide", "reconciliation", "sms-charges"],
        "last_reviewed_date": "2026-11-20",
        "calculator": None,
        "citations": [
            {
                "claim": "CBN Guide to Charges by Banks and Other Financial Institutions caps electronic transfer fees and card maintenance",
                "source": "Central Bank of Nigeria (CBN) Guide to Bank Charges",
                "date": "2020-01-01",
                "url": "https://www.cbn.gov.ng"
            }
        ],
        "content": """### Stop Unexplained Bank Leakages

Many bank customers in Nigeria lose between ₦2,000 and ₦8,000 every month in unnoticed micro-charges: SMS alert fees, electronic transfer levies, card maintenance charges, and failed POS reversals.

#### 1. Understanding Standard CBN-Regulated Fees
Under the Central Bank of Nigeria Guide to Bank Charges:
- **Electronic Funds Transfers (NIP):** ₦10 for transfers below ₦5,000; ₦25 for ₦5,001 to ₦50,000; ₦50 for transfers above ₦50,000 (plus 7.5% VAT).
- **Electronic Money Transfer Levy (EMTL):** A statutory ₦50 one-off levy on electronic inflows of ₦10,000 and above.
- **Card Maintenance Fee:** ₦50 quarterly for naira debit cards, or $10 annually for dollar cards.

#### 2. Decoding Obscure Statement Narrations
- `NIP/CR/...` or `TRF/...`: Inward instant credit from another bank.
- `NIP/DR/...`: Outward transfer you made via mobile app or USSD.
- `VAT ON CHG`: The 7.5% government value-added tax applied to bank transaction fees.
- `SMS NOTIFICATION CHG`: Billed monthly at ₦4 per SMS. Tip: Opt for free email alerts instead of SMS alerts to save up to ₦1,200 annually.

#### 3. How NaijaPocket Helps
Import your monthly PDF or CSV bank statements into NaijaPocket. Our parser automatically categorizes bank charges and reconciles opening vs closing balances down to ₦0.00.
"""
    },
    {
        "id": "c1-guide-05",
        "slug": "flat-rate-vs-reducing-balance-loans",
        "title": "Flat-Rate vs Reducing-Balance Loans: The Math That Protects You",
        "summary": "Understand the true cost of commercial credit in Nigeria: why a 20% flat-rate loan actually costs nearly double a 25% reducing-balance loan.",
        "takeaway": "Never accept a loan based on the headline flat rate; compute the APR or amortization schedule—a 20% flat rate equals ~36% reducing APR.",
        "reading_time": "5 min read",
        "reading_time_minutes": 5,
        "difficulty": "intermediate",
        "category": "debt-loans",
        "tags": ["loans", "flat-rate", "reducing-balance", "apr", "interest-trap"],
        "last_reviewed_date": "2026-11-20",
        "calculator": {
            "type": "loan_comparison",
            "name": "Dual Loan Calculator: Flat vs Reducing Balance",
            "description": "Compares monthly repayments and total interest between flat-rate and reducing-balance loans."
        },
        "citations": [
            {
                "claim": "CBN Consumer Protection Framework mandates clear APR disclosure to prospective borrowers",
                "source": "Central Bank of Nigeria Consumer Protection Department",
                "date": "2019-11-07",
                "url": "https://www.cbn.gov.ng"
            }
        ],
        "content": """### The Mathematical Trap of Flat-Rate Financing

When taking a loan for business inventory, vehicle financing, or personal emergencies, how the lender calculates interest matters far more than the nominal percentage advertised on the billboard.

#### The Deception of Flat Rate
In a **flat-rate loan**, interest is calculated on the initial principal for the entire duration of the agreement.
For example, on a ₦1,000,000 loan at 20% annual flat rate for 12 months:
- Interest: ₦1,000,000 × 20% = ₦200,000
- Total Repayment: ₦1,200,000 (₦100,000 monthly)
Even in Month 11, when you have repaid ₦900,000 and only owe ₦100,000, you are still paying interest on the full ₦1,000,000!
**The Effective Annual Rate (APR) is actually approximately 36.6%!**

#### The Fairness of Reducing Balance (Amortization)
In a **reducing-balance loan**, interest is only charged on the outstanding balance remaining at each payment cycle. As you repay principal, your monthly interest charge shrinks.

#### Rule of Thumb
Always multiply a flat rate by roughly **1.8 to 1.85** to find its true reducing-balance equivalent APR. Use our built-in calculator below to compare both offers side-by-side.
"""
    },
    {
        "id": "c1-guide-06",
        "slug": "ajo-esusu-risks-benefits",
        "title": "Ajo and Esusu: Traditional Rotational Savings Done Right",
        "summary": "An objective guide to rotational communal thrift (Ajo/Esusu/Adashe): social discipline benefits vs inflation decay risks.",
        "takeaway": "Rotational Ajo groups enforce social discipline, but early positions gain an interest-free loan while late positions suffer 10 months of inflation loss.",
        "reading_time": "4 min read",
        "reading_time_minutes": 4,
        "difficulty": "beginner",
        "category": "saving-money",
        "tags": ["ajo", "esusu", "adashe", "thrift", "communal-savings"],
        "last_reviewed_date": "2026-11-20",
        "calculator": None,
        "citations": [
            {
                "claim": "Record-only invariant: NaijaPocket provides tracking only and never collects, holds, or moves communal funds",
                "source": "NaijaPocket Financial Architecture Guidelines",
                "date": "2026-11-01",
                "url": "https://naijapocket.app"
            }
        ],
        "content": """### Communal Thrift in the Modern Economy

Rotational savings schemes—known as **Ajo** in Yoruba, **Esusu** in Igbo, and **Adashe** in Hausa—have underpinned Nigerian community commerce for centuries.

#### The Core Strength: Peer Accountability
The undeniable benefit of Ajo is social commitment. When missing a contribution means delaying your colleague's or market neighbor's child tuition, peer accountability ensures saving becomes non-negotiable.

#### The Mathematical Drawback: Inflation & Time Value
If 10 people contribute ₦50,000 monthly for 10 months:
- **Position 1** receives ₦500,000 in Month 1. They essentially receive an interest-free loan that can immediately purchase goods at Month 1 prices.
- **Position 10** receives ₦500,000 in Month 10. Due to monthly inflation, their ₦500,000 buys significantly less than it did at the start of the cycle, with zero interest earned.

#### 3 Rules for Safe Ajo Participation
1. **Never join anonymous or online Ajo groups:** Only participate with people you have verifiable, physical, long-standing relationships with.
2. **Negotiate positions strategically:** If you have an urgent capital need, request an early position. If you take a late position, verify if a yield bonus is provided.
3. **Track every cycle independently:** Never rely on memory. Record your group, slots, and payment confirmations in NaijaPocket's Ajo tracker.
"""
    },
    {
        "id": "c1-guide-07",
        "slug": "fx-basics-official-vs-parallel",
        "title": "FX Basics: Understanding Official (NAFEM) vs Parallel Market Rates",
        "summary": "Why Nigeria operates a dual currency market, how the NAFEM window works, Bureau De Change (BDC) spreads, and legal FX compliance.",
        "takeaway": "Official NAFEM rates govern bank/interbank transactions, while parallel rates reflect BDC cash markets; always budget based on your actual acquisition channel.",
        "reading_time": "4 min read",
        "reading_time_minutes": 4,
        "difficulty": "intermediate",
        "category": "forex-currency",
        "tags": ["forex", "nafem", "parallel-market", "cbn", "bdc", "fx-spread"],
        "last_reviewed_date": "2026-11-20",
        "calculator": {
            "type": "fx_spread",
            "name": "NAFEM vs Parallel FX Spread Calculator",
            "description": "Calculates the spread and cost differential between official interbank and parallel bureau de change rates."
        },
        "citations": [
            {
                "claim": "Central Bank of Nigeria collapsed multiple exchange windows into the Nigerian Autonomous Foreign Exchange Market (NAFEM)",
                "source": "Central Bank of Nigeria Circular on Foreign Exchange Market Operations",
                "date": "2023-06-14",
                "url": "https://www.cbn.gov.ng"
            }
        ],
        "content": """### Navigating Nigeria's Foreign Exchange Landscape

For students paying foreign tuition, tech professionals receiving dollar remittances, and traders importing inventory, understanding exchange rates is crucial for financial survival.

#### 1. What is the Official (NAFEM) Window?
In June 2023, the Central Bank of Nigeria consolidated previous windows into the **Nigerian Autonomous Foreign Exchange Market (NAFEM)**. This is a willing-buyer, willing-seller interbank platform managed through commercial banks and authorized dealers.

#### 2. What is the Parallel (BDC) Market?
The parallel market operates through licensed Bureau De Change (BDC) operators and open street foreign exchange vendors. It reflects immediate physical cash supply and demand without bank documentation or queue delays.

#### 3. Understanding the Spread
The difference between the parallel rate (e.g. ₦1,735/$1) and the official NAFEM rate (e.g. ₦1,610/$1) is known as the **FX Spread**.
- When planning commercial imports, relying on official quotes when you cannot access bank dollars leads to severe cash deficits.
- In NaijaPocket, our External Economic Context Registry displays both rates separately and **never blends them**, giving you realistic transparency for your transactions.
"""
    },
    {
        "id": "c1-guide-08",
        "slug": "spotting-loan-app-investment-scams",
        "title": "Spotting Loan-App and Investment Scams: A Verification Checklist",
        "summary": "Protect your money and dignity: verify licensed digital lenders with the FCCPC, identify Ponzi warning signs, and prevent WhatsApp investment fraud.",
        "takeaway": "Any platform promising guaranteed returns or demanding access to your full phone contacts for lending is predatory; always verify regulatory licensing.",
        "reading_time": "5 min read",
        "reading_time_minutes": 5,
        "difficulty": "beginner",
        "category": "investment-education",
        "tags": ["scams", "ponzi", "fccpc", "loan-apps", "safety", "fraud"],
        "last_reviewed_date": "2026-11-20",
        "calculator": None,
        "citations": [
            {
                "claim": "FCCPC maintains a public registry of approved and delisted digital money lenders in Nigeria",
                "source": "Federal Competition and Consumer Protection Commission (FCCPC) Approved DML List",
                "date": "2024-03-01",
                "url": "https://fccpc.gov.ng"
            },
            {
                "claim": "Securities and Exchange Commission (SEC) warns that unregistered investment schemes promising guaranteed returns violate the Investments and Securities Act",
                "source": "Securities and Exchange Commission Nigeria Investor Alerts",
                "date": "2024-05-15",
                "url": "https://sec.gov.ng"
            }
        ],
        "content": """### Guarding Your Hard-Earned Money Against Predators

In difficult economic conditions, fraudulent schemes multiply. Scammers prey on financial anxiety with two primary traps: illegal predatory loan apps and fake high-yield investment schemes.

#### Part 1: How to Spot Predatory Loan Apps
Illegal lenders violate Nigerian law through coercive, defamatory practices:
1. **Demanding Full Contacts Permission:** Unlicensed apps require read access to your entire phone contacts list to send defaming messages ('debtor', 'thief') to your friends and employer if you are late.
2. **Hidden 7-Day Tenors:** They advertise 91-day loans, but deduct fees upfront and demand repayment in 7 days at 30% weekly interest.
3. **Verification Checklist:** Always verify the lender is on the **FCCPC Approved Digital Money Lenders List** (fccpc.gov.ng) before downloading.

#### Part 2: The Red Flags of Investment Scams (Ponzi Schemes)
- **The Word 'Guaranteed':** Legitimate investments (Treasury bills, equity, mutual funds) carry market or inflation risk. Anyone offering 'Guaranteed 20% Monthly Profit' is operating a Ponzi scheme using new deposits to pay early investors.
- **WhatsApp/Telegram VIP Groups:** Legitimate fund managers do not manage client assets through anonymous social media groups.
- **Crypto 'Doublers':** Never send cryptocurrency to any address with the promise that a trading bot will multiply it and send it back.

#### The Golden Safety Rule
If an investment promise sounds too good to be true, it is not an investment—it is a trap. When in doubt, consult a licensed SEC-registered financial advisor.
"""
    }
]

GUIDES_BY_SLUG = {g["slug"]: g for g in LAUNCH_GUIDES}

# ==============================================================================
# 2. INTERACTIVE CALCULATOR ENGINE
# ==============================================================================
def evaluate_guide_calculator(calc_type, inputs, user_id=None, custom_db=None):
    """
    Deterministically computes interactive guide calculator results.
    Can auto-fill essential living spending from user's recorded ledger transactions.
    """
    calc_type = (calc_type or "").strip().lower()

    if calc_type == "emergency_fund":
        months = int(inputs.get("months", 3))
        months = max(1, min(24, months))

        spending_input = inputs.get("monthly_essential_spending")
        source_label = "Manual user input"

        if spending_input is not None and spending_input != "":
            monthly_spending = to_decimal(spending_input)
            source_label = "Manual user input"
        elif user_id:
            # Auto-compute from user's actual recorded expenses over the last 30 days
            monthly_spending = None
            try:
                db = custom_db or db_client()
                today = date.today()
                thirty_days_ago = (today.replace(day=1) if today.day > 28 else today).isoformat()
                rows = db.table("transactions").select("*").eq("user_id", str(user_id)).eq("kind", "expense").gte("transaction_date", thirty_days_ago).execute().data
                if rows:
                    total_spent = sum(to_decimal(r.get("amount", 0)) for r in rows)
                    if total_spent > 0:
                        monthly_spending = total_spent
                        source_label = f"Auto-computed from your recorded monthly expenses (₦{monthly_spending:,.2f})"
            except Exception:
                pass

            if monthly_spending is None:
                return {
                    "calculator_type": "emergency_fund",
                    "months": months,
                    "monthly_essential_spending": None,
                    "target_buffer": None,
                    "inflation_adjusted_target": None,
                    "source_label": "Not enough recorded data",
                    "has_sufficient_data": False,
                    "message": "Not enough recorded expense data to estimate essential monthly spending. Please enter your monthly expenses manually above.",
                    "economic_context": "National Bureau of Statistics (NBS) headline inflation at 33.88% indicates your liquid buffer needs annual review."
                }
        else:
            return {
                "calculator_type": "emergency_fund",
                "months": months,
                "monthly_essential_spending": None,
                "target_buffer": None,
                "inflation_adjusted_target": None,
                "source_label": "Manual input required",
                "has_sufficient_data": False,
                "message": "Please enter your monthly essential expenses to calculate your emergency fund buffer.",
                "economic_context": "National Bureau of Statistics (NBS) headline inflation at 33.88% indicates your liquid buffer needs annual review."
            }

        target_buffer = (Decimal(months) * monthly_spending).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        # External economic context: NBS 33.88% annual inflation impact
        inflation_adjusted_target = (target_buffer * Decimal("1.3388")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        return {
            "calculator_type": "emergency_fund",
            "months": months,
            "monthly_essential_spending": float(monthly_spending),
            "target_buffer": float(target_buffer),
            "inflation_adjusted_target": float(inflation_adjusted_target),
            "source_label": source_label,
            "economic_context": "National Bureau of Statistics (NBS) headline inflation at 33.88% indicates your liquid buffer needs annual review.",
            "recommendation": f"Aim to build a liquid cushion of ₦{target_buffer:,.2f} across 1 month instant cash and {months-1} months in high-yield vaults."
        }

    elif calc_type == "adapted_budget":
        income = to_decimal(inputs.get("monthly_net_income", 300000))
        needs_ratio = to_decimal(inputs.get("needs_ratio", "0.65"))
        wants_ratio = to_decimal(inputs.get("wants_ratio", "0.20"))
        savings_ratio = to_decimal(inputs.get("savings_ratio", "0.15"))

        needs_amount = (income * needs_ratio).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        wants_amount = (income * wants_ratio).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        savings_amount = (income * savings_ratio).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        return {
            "calculator_type": "adapted_budget",
            "monthly_net_income": float(income),
            "framework": "Nigerian 65/20/15 Rule",
            "needs_amount": float(needs_amount),
            "needs_pct": f"{float(needs_ratio * 100):.0f}%",
            "wants_amount": float(wants_amount),
            "wants_pct": f"{float(wants_ratio * 100):.0f}%",
            "savings_amount": float(savings_amount),
            "savings_pct": f"{float(savings_ratio * 100):.0f}%",
            "recommendation": f"Allocate ₦{needs_amount:,.2f} to essentials, protect ₦{savings_amount:,.2f} immediately on payday, and cap discretionary spending at ₦{wants_amount:,.2f}."
        }

    elif calc_type == "loan_comparison":
        principal = to_decimal(inputs.get("principal", 1000000))
        rate_pct = to_decimal(inputs.get("annual_rate_percent", 20))
        tenor_months = int(inputs.get("tenor_months", 12))
        tenor_months = max(1, tenor_months)

        # 1. Flat Rate: Interest = P * r * (months / 12)
        annual_rate = rate_pct / Decimal("100.0")
        flat_interest = (principal * annual_rate * (Decimal(tenor_months) / Decimal("12.0"))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        flat_total = principal + flat_interest
        flat_monthly = (flat_total / Decimal(tenor_months)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        # Approximate flat-to-reducing APR multiplier ~ 1.83
        effective_flat_apr = (rate_pct * Decimal("1.83")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        # 2. Reducing Balance: Standard Amortization
        monthly_rate = annual_rate / Decimal("12.0")
        if monthly_rate > 0:
            numerator = monthly_rate * ((Decimal("1.0") + monthly_rate) ** tenor_months)
            denominator = ((Decimal("1.0") + monthly_rate) ** tenor_months) - Decimal("1.0")
            reducing_monthly = (principal * (numerator / denominator)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            reducing_total = (reducing_monthly * Decimal(tenor_months)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            reducing_interest = (reducing_total - principal).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        else:
            reducing_monthly = (principal / Decimal(tenor_months)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            reducing_total = principal
            reducing_interest = Decimal("0.00")

        savings = max(Decimal("0.00"), flat_interest - reducing_interest)

        return {
            "calculator_type": "loan_comparison",
            "principal": float(principal),
            "annual_rate_percent": float(rate_pct),
            "tenor_months": tenor_months,
            "flat_rate": {
                "monthly_repayment": float(flat_monthly),
                "total_interest": float(flat_interest),
                "total_payment": float(flat_total),
                "effective_apr": f"{float(effective_flat_apr):.1f}%"
            },
            "reducing_balance": {
                "monthly_repayment": float(reducing_monthly),
                "total_interest": float(reducing_interest),
                "total_payment": float(reducing_total),
                "nominal_apr": f"{float(rate_pct):.1f}%"
            },
            "total_savings_with_reducing": float(savings),
            "recommendation": f"Choosing a reducing-balance loan saves you ₦{savings:,.2f} in interest over {tenor_months} months."
        }

    elif calc_type == "fx_spread":
        usd_amount = to_decimal(inputs.get("usd_amount", 1000))
        official_rate = to_decimal(inputs.get("official_rate", 1610))
        parallel_rate = to_decimal(inputs.get("parallel_rate", 1735))

        official_cost = (usd_amount * official_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        parallel_cost = (usd_amount * parallel_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        spread_per_usd = (parallel_rate - official_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        total_spread_cost = (parallel_cost - official_cost).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        return {
            "calculator_type": "fx_spread",
            "usd_amount": float(usd_amount),
            "official_rate_ngn": float(official_rate),
            "parallel_rate_ngn": float(parallel_rate),
            "spread_per_usd": float(spread_per_usd),
            "official_cost_ngn": float(official_cost),
            "parallel_cost_ngn": float(parallel_cost),
            "total_spread_cost_ngn": float(total_spread_cost),
            "recommendation": f"Acquiring ${usd_amount:,.2f} via parallel BDC incurs an extra ₦{total_spread_cost:,.2f} premium over official NAFEM rates."
        }

    raise ValueError(f"Unknown calculator type '{calc_type}'")


# ==============================================================================
# 3. USER PROGRESS & BOOKMARKS SERVICE
# ==============================================================================
def get_user_progress_map(user_id, custom_db=None):
    """Returns a dictionary of {guide_slug: progress_dict} for a user."""
    if not user_id:
        return {}
    try:
        db = custom_db or db_client()
        res = db.table("user_education_progress").select("*").eq("user_id", str(user_id)).execute()
        return {r["guide_slug"]: r for r in res.data} if res.data else {}
    except Exception as exc:
        return {}


def toggle_user_bookmark(user_id, guide_slug, custom_db=None):
    """Toggles bookmark status for a given user and guide."""
    if not user_id:
        raise ValueError("Authenticated user required")
    if guide_slug not in GUIDES_BY_SLUG:
        raise ValueError(f"Guide '{guide_slug}' not found")

    db = custom_db or db_client()
    now_iso = datetime.now(timezone.utc).isoformat()
    existing = db.table("user_education_progress").select("*").eq("user_id", str(user_id)).eq("guide_slug", guide_slug).execute().data

    if existing:
        row = existing[0]
        new_val = not bool(row.get("is_bookmarked", False))
        db.table("user_education_progress").update({
            "is_bookmarked": new_val,
            "last_read_at": now_iso
        }).eq("id", row["id"]).execute()
        row["is_bookmarked"] = new_val
        return row
    else:
        new_row = {
            "id": str(uuid.uuid4()),
            "user_id": str(user_id),
            "guide_slug": guide_slug,
            "is_bookmarked": True,
            "is_completed": False,
            "progress_pct": 0,
            "last_read_at": now_iso
        }
        res = db.table("user_education_progress").insert(new_row).execute().data
        return res[0] if res else new_row


def update_user_progress(user_id, guide_slug, progress_pct, is_completed=None, custom_db=None):
    """Updates reading progress percentage and completion status."""
    if not user_id:
        raise ValueError("Authenticated user required")
    if guide_slug not in GUIDES_BY_SLUG:
        raise ValueError(f"Guide '{guide_slug}' not found")

    pct = max(0, min(100, int(progress_pct)))
    completed = bool(is_completed) if is_completed is not None else (pct >= 90)

    db = custom_db or db_client()
    now_iso = datetime.now(timezone.utc).isoformat()
    existing = db.table("user_education_progress").select("*").eq("user_id", str(user_id)).eq("guide_slug", guide_slug).execute().data

    if existing:
        row = existing[0]
        db.table("user_education_progress").update({
            "progress_pct": pct,
            "is_completed": completed,
            "last_read_at": now_iso
        }).eq("id", row["id"]).execute()
        row["progress_pct"] = pct
        row["is_completed"] = completed
        return row
    else:
        new_row = {
            "user_id": str(user_id),
            "guide_slug": guide_slug,
            "progress_pct": pct,
            "is_completed": completed,
            "is_bookmarked": False,
            "last_read_at": now_iso
        }
        res = db.table("user_education_progress").insert(new_row).execute().data
        return res[0] if res else new_row
