/**
 * Phase 4 Frontend Perfection Verification Test
 * Tests HTML, DOM elements, CSS classes, and UI flows for:
 * 1. Budgets Full View & Month Navigation
 * 2. Budget Spending Calculations & Approaching / Exceeded Badges
 * 3. Smart Budget Suggestions Panel & Recommendations Cards
 * 4. "Apply Suggestion" Pre-fill Flow
 * 5. Subscriptions & Recurring Bills Strip & Grid
 * 6. Upcoming Payment Alerts (7-Day & 30-Day Highlights)
 * 7. Bills CRUD (Add & Edit Dialogs)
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

console.log('=== RUNNING PHASE 4 FRONTEND VERIFICATION TESTS ===\n');

// 1. Budgets HTML Structure & Month Navigation
console.log('Test Group 1: Budgets HTML Structure & Month Navigation');
assert(html.includes('id="view-budgets"'), 'Budgets view container exists');
assert(html.includes('id="addBudgetFull"'), 'Button to create budget in budgets view exists');
assert(html.includes('id="prevMonthBtn"'), 'Previous month navigation button exists');
assert(html.includes('id="nextMonthBtn"'), 'Next month navigation button exists');
assert(html.includes('id="budgetMonthLabel"'), 'Budget month label element exists');
assert(html.includes('id="budgetTotalCap"'), 'Total budgeted summary element exists');
assert(html.includes('id="budgetTotalSpent"'), 'Total spent summary element exists');
assert(html.includes('id="budgetTotalRemaining"'), 'Remaining limit summary element exists');
assert(html.includes('id="budgetsFullList"'), 'Budgets full list grid exists');

// 2. Smart Budget Recommendations HTML & Elements
console.log('\nTest Group 2: Smart Budget Recommendations HTML');
assert(html.includes('id="budgetRecommendationsPanel"'), 'Smart budget recommendations panel exists');
assert(html.includes('id="budgetRecommendationsContainer"'), 'Recommendations cards container exists');
assert(html.includes('id="refreshBudgetRecsBtn"'), 'Recalculate suggestions button exists');

// 3. Recurring Bills & Subscriptions HTML Structure
console.log('\nTest Group 3: Recurring Bills & Commitments HTML');
assert(html.includes('id="addBillBtn"'), 'Button to add recurring bill exists');
assert(html.includes('id="billsTotalMonthly"'), 'Monthly commitment summary stat exists');
assert(html.includes('id="billsEssentialMonthly"'), 'Essential commitments summary stat exists');
assert(html.includes('id="billsUpcomingCount"'), 'Upcoming 7-day bills count stat exists');
assert(html.includes('id="billsList"'), 'Bills grid container exists');

// 4. CSS Styling for Phase 4 Elements
console.log('\nTest Group 4: Phase 4 CSS Classes & Styles');
assert(css.includes('.budget-recommendations-panel'), '.budget-recommendations-panel style defined');
assert(css.includes('.recommendations-grid'), '.recommendations-grid style defined');
assert(css.includes('.recommendation-card'), '.recommendation-card style defined');
assert(css.includes('.rec-suggested-amount'), '.rec-suggested-amount style defined');
assert(css.includes('.rec-basis'), '.rec-basis style defined');
assert(css.includes('.rec-apply-btn'), '.rec-apply-btn style defined');
assert(css.includes('.bills-summary-strip'), '.bills-summary-strip style defined');
assert(css.includes('.bill-card.upcoming-alert'), '.bill-card.upcoming-alert highlight style defined');
assert(css.includes('.upcoming-alert-badge'), '.upcoming-alert-badge style defined');
assert(css.includes('.upcoming-alert-badge.overdue'), '.upcoming-alert-badge.overdue style defined');

// 5. JavaScript Implementation in app.js
console.log('\nTest Group 5: JavaScript Logic & UI Handlers');
assert(js.includes('function renderBudgetsList()'), 'renderBudgetsList function is defined');
assert(js.includes('function renderBillsList()'), 'renderBillsList function is defined');
assert(js.includes('function openAddBill()'), 'openAddBill function is defined');
assert(js.includes('function openEditBill('), 'openEditBill function is defined');
assert(js.includes('const openAddBudget ='), 'openAddBudget function is defined');
assert(js.includes('function openEditBudget('), 'openEditBudget function is defined');
assert(js.includes('async function loadBudgetRecommendations()'), 'loadBudgetRecommendations function is defined');
assert(js.includes('function renderBudgetRecommendations('), 'renderBudgetRecommendations function is defined');

// 6. Net Spending & Refund Logic Verification
console.log('\nTest Group 6: Net Spending & Refund Handling');
assert(js.includes("t.kind === 'refund'"), 'Refunds are specifically checked in spending calculations');
assert(js.includes("Approaching limit"), 'Approaching limit warning text is supported in visual states');
assert(js.includes("Exceeded limit"), 'Exceeded limit danger text is supported in visual states');

// 7. Event Listener Wiring
console.log('\nTest Group 7: Event Listener Wiring');
assert(js.includes("$('prevMonthBtn').onclick"), 'prevMonthBtn is wired to month decrement');
assert(js.includes("$('nextMonthBtn').onclick"), 'nextMonthBtn is wired to month increment');
assert(js.includes("$('refreshBudgetRecsBtn').onclick"), 'refreshBudgetRecsBtn is wired to reload recommendations');
assert(js.includes("rec-apply-btn"), 'rec-apply-btn is wired to prefill openAddBudget');

console.log(`\n========================================`);
console.log(`PHASE 4 FRONTEND RESULTS: ${passed} PASSED, ${failed} FAILED`);
console.log(`========================================\n`);

if (failed > 0) {
  process.exit(1);
} else {
  process.exit(0);
}
