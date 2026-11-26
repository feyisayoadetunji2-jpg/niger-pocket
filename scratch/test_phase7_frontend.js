/**
 * Phase 7 Frontend Verification Test
 * Verifies HTML, DOM elements, CSS classes, JavaScript logic, and UI flows for:
 * 1. Reports & Analytics (Savings Rate, Net Cash Flow, Category Breakdown, Excluded Transfers)
 * 2. Monthly Trend Comparison Bars (Inflow vs Outflow)
 * 3. Irregular Income Forecasting & Low-Income Buffer Multiplier
 * 4. Safe CSV & PDF Server-side Export Triggers
 * 5. Rule-Based NaijaPocket Intelligence (Fact, Estimate, Suggestion tags)
 * 6. 100-Point Financial Health Score (5 Pillars, Non-Credit-Score Disclaimer)
 * 7. Business Scope Performance (Revenue minus Operating Costs, Transfers Excluded)
 * 8. Financial Education Centre (8 Nigerian Lessons, Category Pills, Interactive Modal)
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

console.log('=== RUNNING PHASE 7 FRONTEND VERIFICATION TESTS ===\n');

// 1. Reports DOM Elements
console.log('Test Group 1: Reports & Analytics Elements');
assert(html.includes('id="view-reports"'), 'Reports view #view-reports exists');
assert(html.includes('id="reportRangeFilter"'), 'Date range selector #reportRangeFilter exists');
assert(html.includes('id="exportCsvBtn"'), 'Export CSV button #exportCsvBtn exists');
assert(html.includes('id="exportPdfBtn"'), 'Export PDF button #exportPdfBtn exists');
assert(html.includes('id="repSavingsRate"'), 'Savings Rate KPI #repSavingsRate exists');
assert(html.includes('id="repNetCashflow"'), 'Net Cash Flow KPI #repNetCashflow exists');
assert(html.includes('id="repTopExpense"'), 'Top Expense KPI #repTopExpense exists');
assert(html.includes('id="repTopExpenseAmount"'), 'Top Expense Amount #repTopExpenseAmount exists');
assert(html.includes('id="repCategoryBreakdown"'), 'Category breakdown container #repCategoryBreakdown exists');

// 2. Monthly Trend Bars & Irregular Income Forecasting Elements
console.log('\nTest Group 2: Monthly Trends & Irregular Income Forecasting');
assert(html.includes('id="repMonthlyTrendBars"'), 'Monthly trend bars container #repMonthlyTrendBars exists');
assert(html.includes('id="forecastConfidenceBadge"'), 'Forecast confidence badge #forecastConfidenceBadge exists');
assert(html.includes('id="forecastInflowDisplay"'), 'Forecast projected inflow #forecastInflowDisplay exists');
assert(html.includes('id="forecastBufferDisplay"'), 'Forecast safety buffer #forecastBufferDisplay exists');
assert(html.includes('id="forecastVolatilityDisplay"'), 'Forecast volatility rating #forecastVolatilityDisplay exists');
assert(html.includes('id="forecastVolatilityDesc"'), 'Forecast volatility description #forecastVolatilityDesc exists');
assert(html.includes('id="forecastBasisText"'), 'Forecast basis note #forecastBasisText exists');

// 3. Business Scope Performance Elements
console.log('\nTest Group 3: Business Scope Performance');
assert(html.includes('id="bizRevenueDisplay"'), 'Business revenue KPI #bizRevenueDisplay exists');
assert(html.includes('id="bizExpensesDisplay"'), 'Business expenses KPI #bizExpensesDisplay exists');
assert(html.includes('id="bizProfitDisplay"'), 'Business profit KPI #bizProfitDisplay exists');
assert(html.includes('transfers excluded'), 'Explicit note that transfers are excluded from business profit');

// 4. Rule-Based Intelligence & Financial Health Score
console.log('\nTest Group 4: Intelligence & Financial Health Score');
assert(html.includes('id="repInsightsList"'), 'Rule-based insights container #repInsightsList exists');
assert(html.includes('id="healthScoreDisplay"'), 'Financial Health Score display #healthScoreDisplay exists');
assert(html.includes('id="healthBandBadge"'), 'Health score band badge #healthBandBadge exists');
assert(html.includes('id="healthPillarsContainer"'), 'Health score 5-pillar breakdown container #healthPillarsContainer exists');
assert(html.includes('NOT a credit score'), 'Non-credit-score educational disclaimer present in reports');

// 5. Financial Education Centre Elements
console.log('\nTest Group 5: Financial Education Centre');
assert(html.includes('id="view-education"'), 'Education view #view-education exists');
assert(html.includes('data-edu-cat="all"'), 'Education category pill "all" exists');
assert(html.includes('data-edu-cat="Budgeting"'), 'Education category pill "Budgeting" exists');
assert(html.includes('data-edu-cat="Borrowing &amp; Debt"'), 'Education category pill "Borrowing & Debt" exists');
assert(html.includes('data-edu-cat="Savings"'), 'Education category pill "Savings" exists');
assert(html.includes('data-edu-cat="Business"'), 'Education category pill "Business" exists');
assert(html.includes('data-edu-cat="Security"'), 'Education category pill "Security" exists');
assert(html.includes('id="educationLessonsGrid"'), 'Lessons grid container #educationLessonsGrid exists');
assert(html.includes('id="educationLessonDialog"'), 'Education lesson dialog #educationLessonDialog exists');
assert(html.includes('id="eduLessonTitle"'), 'Lesson dialog title #eduLessonTitle exists');
assert(html.includes('id="eduLessonCategory"'), 'Lesson dialog category #eduLessonCategory exists');
assert(html.includes('id="eduLessonContent"'), 'Lesson dialog content #eduLessonContent exists');
assert(html.includes('id="eduLessonDoneBtn"'), 'Lesson dialog close button #eduLessonDoneBtn exists');

// 6. CSS Styles Verification
console.log('\nTest Group 6: CSS Styles');
assert(css.includes('.monthly-trend-container'), '.monthly-trend-container defined in CSS');
assert(css.includes('.trend-bar-fill.inflow'), '.trend-bar-fill.inflow defined in CSS');
assert(css.includes('.trend-bar-fill.outflow'), '.trend-bar-fill.outflow defined in CSS');
assert(css.includes('.forecast-grid'), '.forecast-grid defined in CSS');
assert(css.includes('.forecast-stat-card'), '.forecast-stat-card defined in CSS');
assert(css.includes('.insight-tag.fact'), '.insight-tag.fact defined in CSS');
assert(css.includes('.insight-tag.estimate'), '.insight-tag.estimate defined in CSS');
assert(css.includes('.insight-tag.suggestion'), '.insight-tag.suggestion defined in CSS');
assert(css.includes('.education-filter-bar'), '.education-filter-bar defined in CSS');
assert(css.includes('.education-grid'), '.education-grid defined in CSS');

// 7. JavaScript Logic Verification
console.log('\nTest Group 7: JavaScript Logic & Data');
assert(js.includes('function renderReports()'), 'renderReports function defined in app.js');
assert(js.includes('function renderEducation()'), 'renderEducation function defined in app.js');
assert(js.includes('function getExportUrl('), 'getExportUrl function defined in app.js');
assert(js.includes('getExportUrl(\'pdf\')'), 'PDF export invocation in app.js');
assert(js.includes('getExportUrl(\'csv\')'), 'CSV export invocation in app.js');
assert(js.includes('DEFAULT_LESSONS'), 'DEFAULT_LESSONS collection defined in app.js');

// Count lessons in DEFAULT_LESSONS
const lessonMatches = js.match(/id:\s*['"]edu-\d+['"]/g) || [];
assert(lessonMatches.length >= 8, `DEFAULT_LESSONS contains at least 8 lessons (found ${lessonMatches.length})`);

// Check Nigerian educational topics
assert(js.includes('Managing Black Tax & Family Financial Expectations'), 'Lesson on Black Tax / Family Support included');
assert(js.includes('Spotting Digital Financial Scams & Fake Bank Alerts'), 'Lesson on Spotting Scams / Fake alerts included');
assert(js.includes('Separating Personal vs Business Money for Traders & Creators'), 'Lesson on Small Business Cash Flow included');
assert(js.includes('The 50/30/20 Budgeting Rule Adapted for Nigerian Realities'), 'Lesson on Nigerian Budgeting (50/30/20) included');
assert(js.includes('Managing Irregular & Freelance Income in Nigeria'), 'Lesson on Irregular Income included');
assert(js.includes('Flat Rate vs Reducing Balance Loans'), 'Lesson on Loan Interest Comparison included');
assert(js.includes('Ajo & Esusu Group Savings: Doing It Safely'), 'Lesson on Ajo/Esusu included');
assert(js.includes('Building an Emergency Fund in an Inflationary Economy'), 'Lesson on Emergency Fund included');

// Summary
console.log(`\n========================================`);
console.log(`Total: ${passed + failed} | Passed: ${passed} | Failed: ${failed}`);
console.log(`========================================\n`);

if (failed > 0) {
  process.exit(1);
}
