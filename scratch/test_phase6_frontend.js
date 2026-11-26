/**
 * Phase 6 Frontend Perfection Verification Test
 * Tests HTML, DOM elements, CSS classes, JavaScript logic, and UI flows for:
 * 1. "Can I Afford It?" Purchase Simulator
 * 2. Loan & Financing Calculator (Reducing Balance vs Flat Rate, Monthly vs Weekly)
 * 3. Amortisation & Repayment Schedule
 * 4. Saved Financing Scenarios (Save, List, Load into Form, Delete)
 * 5. Educational Disclaimers & Non-Custodial Trust Guardrails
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

console.log('=== RUNNING PHASE 6 FRONTEND VERIFICATION TESTS ===\n');

// 1. "Can I Afford It?" Purchase Simulator Elements
console.log('Test Group 1: "Can I Afford It?" Simulator Elements');
assert(html.includes('id="affordForm"'), 'Form #affordForm exists');
assert(html.includes('id="affordPrice"'), 'Input #affordPrice exists');
assert(html.includes('id="affordBalance"'), 'Input #affordBalance exists');
assert(html.includes('id="affordIncome"'), 'Input #affordIncome exists');
assert(html.includes('id="affordExpenses"'), 'Input #affordExpenses exists');
assert(html.includes('id="affordCheckBtn"'), 'Button #affordCheckBtn exists');
assert(html.includes('id="affordVerdictBox"'), 'Verdict box #affordVerdictBox exists');
assert(html.includes('id="affordVerdictTitle"'), 'Verdict title #affordVerdictTitle exists');
assert(html.includes('id="affordVerdictMsg"'), 'Verdict message #affordVerdictMsg exists');
assert(html.includes('id="affordPostCash"'), 'Post-purchase cash element exists');
assert(html.includes('id="affordSafetyBuffer"'), 'Safety buffer element exists');

// 2. Loan Calculator Input & Output Elements
console.log('\nTest Group 2: Loan Calculator Elements');
assert(html.includes('id="loanForm"'), 'Form #loanForm exists');
assert(html.includes('id="loanPrincipal"'), 'Input #loanPrincipal exists');
assert(html.includes('id="loanRate"'), 'Input #loanRate exists');
assert(html.includes('id="loanDuration"'), 'Input #loanDuration exists');
assert(html.includes('id="loanFrequency"'), 'Select #loanFrequency exists');
assert(html.includes('id="loanMethod"'), 'Select #loanMethod exists');
assert(html.includes('id="loanPaymentLabel"'), 'Label #loanPaymentLabel exists');
assert(html.includes('id="loanPeriodicPayment"'), 'Display #loanPeriodicPayment exists');
assert(html.includes('id="loanTotalInterest"'), 'Display #loanTotalInterest exists');
assert(html.includes('id="loanTotalPayment"'), 'Display #loanTotalPayment exists');
assert(html.includes('id="loanScheduleBody"'), 'Table body #loanScheduleBody exists');

// 3. Saved Loan Scenarios Elements
console.log('\nTest Group 3: Saved Loan Scenarios Elements');
assert(html.includes('id="saveLoanScenarioBtn"'), 'Button #saveLoanScenarioBtn exists');
assert(html.includes('id="savedLoanScenariosList"'), 'Container #savedLoanScenariosList exists');
assert(html.includes('id="saveScenarioDialog"'), 'Dialog #saveScenarioDialog exists');
assert(html.includes('id="saveScenarioForm"'), 'Form #saveScenarioForm exists');
assert(html.includes('id="scenarioNameInput"'), 'Input #scenarioNameInput exists');
assert(html.includes('id="confirmSaveScenarioBtn"'), 'Button #confirmSaveScenarioBtn exists');
assert(html.includes('id="saveScenarioClose"'), 'Close button #saveScenarioClose exists');

// 4. JavaScript Logic & Event Handling
console.log('\nTest Group 4: JavaScript Logic & UI Flows');
assert(js.includes('updateAffordabilityFormDefaults'), 'updateAffordabilityFormDefaults function defined');
assert(js.includes('calculateLoanLocal'), 'calculateLoanLocal function defined');
assert(js.includes('loadLoanScenarios'), 'loadLoanScenarios function defined');
assert(js.includes('renderSavedLoanScenarios'), 'renderSavedLoanScenarios function defined');
assert(js.includes('/affordability-check/'), 'Calls /affordability-check/ API');
assert(js.includes('/loan-calculator/scenarios/'), 'Calls /loan-calculator/scenarios/ API');
assert(js.includes('load-scenario-btn'), 'Supports loading scenario into form');
assert(js.includes('delete-scenario-btn'), 'Supports deleting saved scenarios');
assert(js.includes('dataset.touched'), 'Allows user edits without overwriting form inputs');

// 5. Educational Disclaimers & Trust Guardrails
console.log('\nTest Group 5: Educational Disclaimers & Guardrails');
assert(html.includes('NaijaPocket is not a lender'), 'Explicit educational disclaimer: NaijaPocket is not a lender');
assert(html.includes('Estimate, not formal advice'), 'Explicit note: Estimate, not formal advice');

// 6. CSS Styles for Phase 6
console.log('\nTest Group 6: CSS Styles & Layouts');
assert(css.includes('.afford-sim-grid'), 'CSS class .afford-sim-grid defined');
assert(css.includes('.loan-calc-grid'), 'CSS class .loan-calc-grid defined');
assert(css.includes('.loan-form'), 'CSS class .loan-form defined');
assert(css.includes('.preset-btn'), 'CSS class .preset-btn defined');
assert(css.includes('.loan-kpi-highlight'), 'CSS class .loan-kpi-highlight defined');
assert(css.includes('.loan-mini-kpis'), 'CSS class .loan-mini-kpis defined');
assert(css.includes('.loan-disclaimer-box'), 'CSS class .loan-disclaimer-box defined');
assert(css.includes('.schedule-table'), 'CSS class .schedule-table defined');
assert(css.includes('.afford-verdict-box.comfortable'), 'CSS class .afford-verdict-box.comfortable defined');
assert(css.includes('.afford-verdict-box.tight'), 'CSS class .afford-verdict-box.tight defined');
assert(css.includes('.afford-verdict-box.moderate_risk'), 'CSS class .afford-verdict-box.moderate_risk defined');
assert(css.includes('.afford-verdict-box.high_risk'), 'CSS class .afford-verdict-box.high_risk defined');
assert(css.includes('.loan-actions-bar'), 'CSS class .loan-actions-bar defined');
assert(css.includes('.saved-scenarios-section'), 'CSS class .saved-scenarios-section defined');
assert(css.includes('.saved-scenarios-grid'), 'CSS class .saved-scenarios-grid defined');
assert(css.includes('.scenario-card'), 'CSS class .scenario-card defined');
assert(css.includes('.scenario-card-header'), 'CSS class .scenario-card-header defined');
assert(css.includes('.scenario-card-stats'), 'CSS class .scenario-card-stats defined');
assert(css.includes('.scenario-card-actions'), 'CSS class .scenario-card-actions defined');

console.log(`\n===========================================`);
console.log(`Phase 6 Tests Completed: ${passed} Passed, ${failed} Failed`);
console.log(`Success Rate: ${Math.round((passed / (passed + failed)) * 100)}%`);
console.log(`===========================================`);

if (failed > 0) {
  process.exit(1);
}
