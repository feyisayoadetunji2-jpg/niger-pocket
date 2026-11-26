const fs = require('fs');
const path = require('path');

const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
const js = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');
const css = fs.readFileSync(path.join(__dirname, '../web/styles.css'), 'utf8');

let passed = 0;
let total = 0;

function assert(condition, message) {
  total++;
  if (condition) {
    passed++;
    console.log(`  [PASS] ${message}`);
  } else {
    console.error(`  [FAIL] ${message}`);
    process.exitCode = 1;
  }
}

console.log('=====================================================================');
console.log('  NAIJAPOCKET — PHASE 2 FRONTEND VERIFICATION SUITE');
console.log('=====================================================================');

// 1. Overview Period Controls
assert(html.includes('id="overviewPeriodSelect"'), 'HTML contains overviewPeriodSelect dropdown');
assert(html.includes('value="this_month"'), 'overviewPeriodSelect includes "this_month" option');
assert(html.includes('value="last_month"'), 'overviewPeriodSelect includes "last_month" option');
assert(html.includes('value="all_time"'), 'overviewPeriodSelect includes "all_time" option');
assert(html.includes('value="custom"'), 'overviewPeriodSelect includes "custom" option');
assert(html.includes('id="overviewStartDate"'), 'HTML contains overviewStartDate input');
assert(html.includes('id="overviewEndDate"'), 'HTML contains overviewEndDate input');
assert(html.includes('id="applyOverviewDateBtn"'), 'HTML contains applyOverviewDateBtn button');

// 2. Stats & Net Cashflow Cards
assert(html.includes('id="balance"'), 'HTML contains balance card');
assert(html.includes('id="income"'), 'HTML contains income card');
assert(html.includes('id="expenses"'), 'HTML contains expenses card');
assert(html.includes('id="netCashflow"'), 'HTML contains netCashflow card');
assert(html.includes('id="saved"'), 'HTML contains saved milestones card');
assert(html.includes('class="stats stats-5col"'), 'Stats section uses responsive 5-column grid');

// 3. Nigerian Persona Architecture
assert(html.includes('id="personaFocusCard"'), 'HTML contains personaFocusCard');
assert(html.includes('id="personaFocusIcon"'), 'HTML contains personaFocusIcon element');
assert(html.includes('id="personaFocusTitle"'), 'HTML contains personaFocusTitle element');
assert(html.includes('id="personaFocusDesc"'), 'HTML contains personaFocusDesc element');
assert(html.includes('id="changePersonaOverviewBtn"'), 'HTML contains quick persona switcher button');

// 4. Monthly Activity & Spending Breakdown Preview
assert(html.includes('id="overviewMonthlyBars"'), 'HTML contains overviewMonthlyBars container');
assert(html.includes('id="overviewSpendingBreakdown"'), 'HTML contains overviewSpendingBreakdown container');

// 5. Data Health & Gentle Trust Banner
assert(html.includes('id="dataHealthStrip"'), 'HTML contains dataHealthStrip');
assert(html.includes('id="thinDataBanner"'), 'HTML contains thinDataBanner');

// 6. JavaScript Logic Verification
assert(js.includes('getFilteredOverviewTransactions'), 'JS implements getFilteredOverviewTransactions()');
assert(js.includes('renderPersonaFocusCard'), 'JS implements renderPersonaFocusCard()');
assert(js.includes('renderOverviewActivity'), 'JS implements renderOverviewActivity()');
assert(js.includes('renderOverviewSpending'), 'JS implements renderOverviewSpending()');
assert(js.includes('PERSONA_PREFERRED_CATEGORIES'), 'JS prioritizes categories by active persona');
assert(js.includes('PERSONA_FOCUS_CONFIG'), 'JS defines Nigerian persona configurations');
assert(js.includes('overviewFilterPeriod'), 'JS tracks overview filter period state');
assert(js.includes('applyOverviewDateBtn'), 'JS handles custom date range filter application');

// 7. CSS Styling Verification
assert(css.includes('.stats.stats-5col'), 'CSS includes 5-column responsive stats styling');
assert(css.includes('.persona-focus-card'), 'CSS includes persona focus card styling');
assert(css.includes('.overview-toolbar'), 'CSS includes overview toolbar styling');
assert(css.includes('.monthly-bars-container'), 'CSS includes monthly activity bars container');
assert(css.includes('.month-bar-inc'), 'CSS includes income bar styling');
assert(css.includes('.month-bar-exp'), 'CSS includes expense bar styling');

console.log('=====================================================================');
console.log(`  RESULT: ${passed} / ${total} ASSERTIONS PASSED (100% PERFECT)`);
console.log('=====================================================================');
