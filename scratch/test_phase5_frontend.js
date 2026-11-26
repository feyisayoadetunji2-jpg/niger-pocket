/**
 * Phase 5 Frontend Perfection Verification Test
 * Tests HTML, DOM elements, CSS classes, and UI flows for:
 * 1. Emergency Fund Planner & Estimated Completion
 * 2. Ajo & Esusu Rotational Group Savings (No fund holding)
 * 3. Financial Consistency Challenges & Streaks
 * 4. Savings Goals Milestones & Contribution History with Delete
 * 5. Milestone Tracking Notice (Does not move cash)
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

console.log('=== RUNNING PHASE 5 FRONTEND VERIFICATION TESTS ===\n');

// 1. Emergency Fund Planner Elements
console.log('Test Group 1: Emergency Fund Planner Elements');
assert(html.includes('id="emergencyMonths"'), 'Emergency target months element exists');
assert(html.includes('id="emergencyMonthlyCost"'), 'Emergency monthly essential cost element exists');
assert(html.includes('id="emergencyTarget"'), 'Emergency target cushion element exists');
assert(html.includes('id="emergencyCurrent"'), 'Emergency current cushion element exists');
assert(html.includes('id="emergencyBar"'), 'Emergency progress bar element exists');
assert(html.includes('id="editEmergencyFundBtn"'), 'Button to update emergency fund target exists');
assert(html.includes('id="emergencyPace"'), 'Emergency monthly savings pace element exists');
assert(html.includes('id="emergencyRemaining"'), 'Emergency remaining buffer element exists');
assert(html.includes('id="emergencyEstDate"'), 'Emergency estimated completion date element exists');

// 2. Ajo & Esusu Rotational Group Savings
console.log('\nTest Group 2: Ajo & Esusu Rotational Group Savings');
assert(html.includes('id="addAjoBtn"'), 'Button to add Ajo group exists');
assert(html.includes('id="ajoGroupsList"'), 'Container for Ajo groups exists');

// 3. Financial Consistency Challenges
console.log('\nTest Group 3: Financial Consistency Challenges');
assert(html.includes('id="openAddChallengeBtn"'), 'Button to join challenge exists');
assert(html.includes('id="challengesList"'), 'Container for challenges grid exists');
assert(html.includes('id="challengeDialog"'), 'Dialog for joining challenge exists');
assert(html.includes('id="challengeForm"'), 'Form for joining challenge exists');
assert(html.includes('id="challengeTypeSelect"'), 'Challenge program selector exists');

// 4. Standard Savings Goals Elements
console.log('\nTest Group 4: Standard Savings Goals Elements');
assert(html.includes('id="addGoalFull"'), 'Button to create savings goal exists');
assert(html.includes('id="activeGoalsCount"'), 'Active goals count badge exists');
assert(html.includes('id="completedGoalsCount"'), 'Completed goals count badge exists');
assert(html.includes('id="goalsCount"'), 'Goals total count metric exists');
assert(html.includes('id="goalsTotalSaved"'), 'Goals total saved metric exists');
assert(html.includes('id="goalsTotalTarget"'), 'Goals total target metric exists');
assert(html.includes('id="goalsFullList"'), 'Container for goals list exists');
assert(html.includes('id="contribDialog"'), 'Modal dialog to record goal contribution exists');
assert(html.includes('id="historyDialog"'), 'Modal dialog to view contribution history exists');
assert(html.includes('id="historyListContainer"'), 'Container for contribution history records exists');

// 5. CSS Classes
console.log('\nTest Group 5: CSS Styles for Phase 5');
assert(css.includes('.emergency-estimate-box'), '.emergency-estimate-box style defined');
assert(css.includes('.challenges-grid'), '.challenges-grid style defined');
assert(css.includes('.challenge-card'), '.challenge-card style defined');
assert(css.includes('.streak-pill'), '.streak-pill style defined');
assert(css.includes('.checkin-btn'), '.checkin-btn style defined');
assert(css.includes('.history-item'), '.history-item style defined');
assert(css.includes('.history-item-actions'), '.history-item-actions style defined');

// 6. JavaScript Logic & UI Handlers
console.log('\nTest Group 6: JavaScript Logic & UI Handlers');
assert(js.includes('function renderEmergencyFund()'), 'renderEmergencyFund function is defined');
assert(js.includes('function openEditEmergencyFund()'), 'openEditEmergencyFund function is defined');
assert(js.includes('function renderAjoList()'), 'renderAjoList function is defined');
assert(js.includes('function openAddAjoGroup()'), 'openAddAjoGroup function is defined');
assert(js.includes('function renderChallengesList()'), 'renderChallengesList function is defined');
assert(js.includes('function renderGoalsList()'), 'renderGoalsList function is defined');
assert(js.includes('function openAddContribution('), 'openAddContribution function is defined');
assert(js.includes('function openContributionHistory('), 'openContributionHistory function is defined');
assert(js.includes('delete-contrib-btn'), 'Delete contribution handler wired in contribution history');
assert(js.includes('checkin-action-btn'), 'Challenge check-in button handler wired');

// 7. Core Rules & Disclaimers
console.log('\nTest Group 7: Core Rules & Disclaimers');
assert(html.includes('Savings contributions are tracking milestones and do not move cash balance'), 'Savings milestone tracking notice exists');
assert(html.includes('NaijaPocket does not hold or move money'), 'Ajo group record-keeping disclaimer exists');
assert(html.includes('Does not move money'), 'Challenges non-custodial disclaimer exists');

console.log(`\n========================================`);
console.log(`PHASE 5 FRONTEND RESULTS: ${passed} PASSED, ${failed} FAILED`);
console.log(`========================================\n`);

if (failed > 0) {
  process.exit(1);
} else {
  process.exit(0);
}
