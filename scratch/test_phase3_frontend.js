/**
 * Phase 3 & 3B Frontend Perfection Verification Test
 * Tests HTML, DOM elements, and UI flows for:
 * 1. Income Streams & Irregular Income UI (Phase 3)
 * 2. Income Source Dialog & Frequency Badges
 * 3. Dynamic Transaction Entry (Transfer & Income stream dropdowns)
 * 4. Tracking Accounts & Balances Panel (Phase 3B)
 * 5. Cash Quick Entry Modal (#cashDialog)
 * 6. Reconciliation Modal (#reconcileDialog)
 * 7. Search, Scope, Category, and Stream Filters
 */
const fs = require('fs');
const path = require('path');

const htmlPath = path.join(__dirname, '..', 'web', 'index.html');
const jsPath = path.join(__dirname, '..', 'web', 'app.js');
const cssPath = path.join(__dirname, '..', 'web', 'styles.css');

const html = fs.readFileSync(htmlPath, 'utf8');
const js = fs.readFileSync(jsPath, 'utf8');
const css = fs.readFileSync(cssPath, 'utf8');

let passed = 0;
let failed = 0;

function assert(condition, message) {
  if (condition) {
    passed++;
    console.log(`  ✓ PASS: ${message}`);
  } else {
    failed++;
    console.error(`  ✗ FAIL: ${message}`);
  }
}

console.log('=== RUNNING PHASE 3 & 3B FRONTEND VERIFICATION TESTS ===\n');

// 1. Income Sources Elements in HTML
console.log('Test Group 1: Income Sources HTML & Modal Elements');
assert(html.includes('id="openAddIncomeSourceBtn"'), 'Button to add income stream exists');
assert(html.includes('id="incomeSourcesList"'), 'Container for income streams grid exists');
assert(html.includes('id="txIncomeSourceFilter"'), 'Transaction toolbar includes income stream filter dropdown');
assert(html.includes('id="incomeSourceDialog"'), 'Modal dialog for adding income stream exists');
assert(html.includes('id="incomeSourceForm"'), 'Form for income stream exists');
assert(html.includes('id="incSrcName"'), 'Input for income stream name exists');
assert(html.includes('id="incSrcFrequency"'), 'Select for income stream frequency exists');
assert(html.includes('id="incSrcAmount"'), 'Input for income stream estimated amount exists');

// 2. Tracking Accounts, Cash & Reconcile Modals (Phase 3B)
console.log('\nTest Group 2: Tracking Accounts, Cash & Reconcile Modals');
assert(html.includes('id="accountsGrid"'), 'Accounts grid container exists in dashboard');
assert(html.includes('id="accountDialog"'), 'Tracking account creation modal exists');
assert(html.includes('id="cashDialog"'), 'Dedicated cash quick entry modal exists');
assert(html.includes('id="cashAction"'), 'Cash action select exists');
assert(html.includes('value="cash_spent"'), 'Cash spent action exists');
assert(html.includes('value="cash_received"'), 'Cash received action exists');
assert(html.includes('value="cash_kept"'), 'Cash kept action exists');
assert(html.includes('value="deposited_to_bank"'), 'Cash deposit action exists');
assert(html.includes('value="withdrawn_from_bank"'), 'Cash withdrawal action exists');
assert(html.includes('id="reconcileDialog"'), 'Account reconciliation modal exists');
assert(html.includes('id="reconcileStmtBalance"'), 'Statement ending balance input exists');
assert(html.includes('id="runReconcileCheckBtn"'), 'Compare balances button exists');
assert(html.includes('id="reconcileCreateAdj"'), 'Adjustment transaction checkbox exists');

// 3. CSS Styling for Phase 3 Elements
console.log('\nTest Group 3: CSS Styles for Income Streams, Badges & Accounts');
assert(css.includes('.income-sources-card'), '.income-sources-card style defined');
assert(css.includes('.income-sources-grid'), '.income-sources-grid style defined');
assert(css.includes('.income-source-card'), '.income-source-card style defined');
assert(css.includes('.frequency-tag'), '.frequency-tag style defined');
assert(css.includes('.frequency-tag.daily'), 'Daily frequency tag style defined');
assert(css.includes('.frequency-tag.weekly'), 'Weekly frequency tag style defined');
assert(css.includes('.frequency-tag.monthly'), 'Monthly frequency tag style defined');
assert(css.includes('.frequency-tag.occasional'), 'Occasional frequency tag style defined');
assert(css.includes('.income-source-tag'), 'Income source metadata badge style defined');
assert(css.includes('.account-card'), '.account-card style defined');
assert(css.includes('.reconcile-result-box'), '.reconcile-result-box style defined');

// 4. JavaScript Logic in app.js
console.log('\nTest Group 4: JavaScript Logic & UI Handlers');
assert(js.includes('let incomeSourcesList = [];'), 'incomeSourcesList state declared');
assert(js.includes('let txIncomeSourceFilterVal = \'\';'), 'txIncomeSourceFilterVal state declared');
assert(js.includes("call('/income-sources/')"), 'load() fetches income sources from API');
assert(js.includes('function renderIncomeSourcesGrid()'), 'renderIncomeSourcesGrid function defined');
assert(js.includes('function populateIncomeSourceDropdowns()'), 'populateIncomeSourceDropdowns function defined');
assert(js.includes('function openAddIncomeSource('), 'openAddIncomeSource function defined');
assert(js.includes('id="sourceIdLabel"'), 'openAddTx includes dynamic income source stream selector');
assert(js.includes('id="destAccLabel"'), 'openAddTx includes dynamic transfer destination account selector');
assert(js.includes('entityType === \'income_source\''), 'confirmDelete handles income_source deactivation');
assert(js.includes('const expTotal = Math.max(0, rawExpTotal - refTotal);'), 'renderTransactionsList nets refunds against expenses');
assert(js.includes('badgeClass = \'refund\''), 'renderTransactionsList handles refund badge styling');
assert(js.includes('txIncomeSourceFilterVal'), 'renderTransactionsList filters by income source');

console.log(`\n==================================================`);
console.log(`Phase 3 & 3B Frontend Test Summary: ${passed} passed, ${failed} failed.`);
console.log(`==================================================`);
if (failed > 0) process.exit(1);
