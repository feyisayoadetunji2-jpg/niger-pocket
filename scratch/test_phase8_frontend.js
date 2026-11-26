/**
 * Phase 8 Frontend Verification Test
 * Verifies HTML, DOM elements, CSS classes, JavaScript logic, and UI flows for:
 * 1. Notification Bell & Unread Badge Counter
 * 2. In-App Notification Dropdown & Mark All Read
 * 3. Notification Preferences Dialog & 7 Granular Toggles
 * 4. Essential Security Notice Disclaimer (Security emails bypass opt-outs)
 * 5. CSS Styles & Layouts
 * 6. JavaScript Logic & API Endpoints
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

console.log('=== RUNNING PHASE 8 FRONTEND VERIFICATION TESTS ===\n');

// 1. Notification Bell & Dropdown Elements
console.log('Test Group 1: Notification Bell & Dropdown Elements');
assert(html.includes('id="notifBellBtn"'), 'Notification bell button #notifBellBtn exists');
assert(html.includes('id="notifBadge"'), 'Unread count badge #notifBadge exists');
assert(html.includes('id="notifDropdown"'), 'Notification dropdown #notifDropdown exists');
assert(html.includes('id="notifMarkAllReadBtn"'), 'Button #notifMarkAllReadBtn exists');
assert(html.includes('id="notifList"'), 'Notification items list #notifList exists');
assert(html.includes('id="openNotifPrefsBtn"'), 'Button #openNotifPrefsBtn exists');

// 2. Notification Preferences Dialog Elements
console.log('\nTest Group 2: Notification Preferences Dialog & Toggles');
assert(html.includes('id="notificationPrefsDialog"'), 'Dialog #notificationPrefsDialog exists');
assert(html.includes('id="notificationPrefsForm"'), 'Form #notificationPrefsForm exists');
assert(html.includes('id="prefMasterEmail"'), 'Master email toggle #prefMasterEmail exists');
assert(html.includes('id="prefBudgetAlerts"'), 'Budget alerts toggle #prefBudgetAlerts exists');
assert(html.includes('id="prefSavingsMilestones"'), 'Savings milestones toggle #prefSavingsMilestones exists');
assert(html.includes('id="prefMonthlySummary"'), 'Monthly summary toggle #prefMonthlySummary exists');
assert(html.includes('id="prefBillReminders"'), 'Bill reminders toggle #prefBillReminders exists');
assert(html.includes('id="prefAjoReminders"'), 'Ajo reminders toggle #prefAjoReminders exists');
assert(html.includes('id="prefChallengeCheckins"'), 'Challenge checkins toggle #prefChallengeCheckins exists');
assert(html.includes('id="savePrefsBtn"'), 'Save preferences button #savePrefsBtn exists');
assert(html.includes('id="cancelPrefsBtn"'), 'Cancel preferences button #cancelPrefsBtn exists');

// 3. Security Notice & Educational Trust Guardrail
console.log('\nTest Group 3: Security Notices Guardrail');
assert(html.includes('Essential Security Notice'), 'Header for Essential Security Notice exists');
assert(html.includes('Password resets, email verification, and account security notices are always delivered'), 'Disclaimer that security notices always send is displayed');

// 4. CSS Styles Verification
console.log('\nTest Group 4: CSS Styles for Notifications');
assert(css.includes('.notif-wrapper'), '.notif-wrapper defined in CSS');
assert(css.includes('.notif-bell-btn'), '.notif-bell-btn defined in CSS');
assert(css.includes('.notif-badge'), '.notif-badge defined in CSS');
assert(css.includes('.notif-dropdown'), '.notif-dropdown defined in CSS');
assert(css.includes('.notif-item'), '.notif-item defined in CSS');
assert(css.includes('.notif-item.unread'), '.notif-item.unread defined in CSS');
assert(css.includes('.pref-toggle-label'), '.pref-toggle-label defined in CSS');

// 5. JavaScript Logic & API Wiring
console.log('\nTest Group 5: JavaScript Logic & Endpoints');
assert(js.includes('loadNotifications()'), 'loadNotifications function is defined');
assert(js.includes('/notifications/'), 'API call to /notifications/ exists');
assert(js.includes('/notifications/mark-all-read/'), 'API call to /notifications/mark-all-read/ exists');
assert(js.includes('/notifications/preferences/'), 'API call to /notifications/preferences/ exists');
assert(js.includes('prefMasterEmail'), 'prefMasterEmail referenced in app.js');
assert(js.includes('prefBudgetAlerts'), 'prefBudgetAlerts referenced in app.js');
assert(js.includes('prefSavingsMilestones'), 'prefSavingsMilestones referenced in app.js');
assert(js.includes('prefBillReminders'), 'prefBillReminders referenced in app.js');
assert(js.includes('prefAjoReminders'), 'prefAjoReminders referenced in app.js');
assert(js.includes('prefChallengeCheckins'), 'prefChallengeCheckins referenced in app.js');

// Summary
console.log(`\n========================================`);
console.log(`Total: ${passed + failed} | Passed: ${passed} | Failed: ${failed}`);
console.log(`========================================\n`);

if (failed > 0) {
  process.exit(1);
}
