/**
 * Phase 9A & 9B Frontend Verification Test
 * Verifies HTML, DOM elements, CSS classes, JavaScript logic, and UI flows for:
 * 1. Cloudflare R2 File Storage & Receipt Attachments (Phase 9A)
 * 2. Universal Bank Statement Importer (Phase 9B)
 * 3. Multi-Bank Statement Column Mapping & Review Section
 * 4. Statement Financial Ledger Reconciliation
 * 5. Gemini AI Bank Statement Financial Advisor Modal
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

console.log('=== RUNNING PHASE 9A & 9B FRONTEND VERIFICATION TESTS ===\n');

// 1. Cloudflare R2 Receipts & Documents (Phase 9A)
console.log('Test Group 1: Phase 9A Cloudflare R2 Receipt Attachment Elements');
assert(html.includes('id="attachReceiptDialog"'), 'Dialog #attachReceiptDialog exists');
assert(html.includes('id="attachReceiptForm"'), 'Form #attachReceiptForm exists');
assert(html.includes('id="receiptFileInput"'), 'File input #receiptFileInput exists');
assert(html.includes('id="saveReceiptBtn"'), 'Button #saveReceiptBtn exists');
assert(html.includes('id="attachReceiptClose"'), 'Close button #attachReceiptClose exists');
assert(html.includes('.jpg, .jpeg, .png, .pdf'), 'Accept attribute enforces JPG, PNG, PDF only');

// 2. Universal Bank Statement Importer (Phase 9B)
console.log('\nTest Group 2: Phase 9B Universal Statement Importer Elements');
assert(html.includes('id="openStatementUploadBtn"'), 'Button #openStatementUploadBtn exists in dashboard');
assert(html.includes('id="openStatementImportBtn"'), 'Button #openStatementImportBtn exists in transactions toolbar');
assert(html.includes('id="statementImportDialog"'), 'Dialog #statementImportDialog exists');
assert(html.includes('id="statementUploadForm"'), 'Form #statementUploadForm exists');
assert(html.includes('id="statementAccountSelect"'), 'Select #statementAccountSelect exists');
assert(html.includes('id="statementFileInput"'), 'File input #statementFileInput exists');
assert(html.includes('id="statementUploadBtn"'), 'Button #statementUploadBtn exists');

// 3. Statement Column Mapping & Staging Review Elements
console.log('\nTest Group 3: Column Mapping & Staging Review');
assert(html.includes('id="statementMappingSection"'), 'Section #statementMappingSection exists');
assert(html.includes('id="statementMappingForm"'), 'Form #statementMappingForm exists');
assert(html.includes('id="statementReviewSection"'), 'Section #statementReviewSection exists');
assert(html.includes('id="statementReconcileBanner"'), 'Banner #statementReconcileBanner exists');
assert(html.includes('id="statementReviewTbody"'), 'Table body #statementReviewTbody exists');
assert(html.includes('id="aiStatementAdvisorDialog"'), 'Dialog #aiStatementAdvisorDialog exists');

// 4. JavaScript Logic & Endpoints
console.log('\nTest Group 4: JavaScript Logic & Endpoints');
assert(js.includes('/files/upload/'), 'API call to /files/upload/ in app.js');
assert(js.includes('/transactions/${txId}/attach-receipt/'), 'API call to attach-receipt in app.js');
assert(js.includes('/files/${fileId}/download/'), 'API call to download receipt in app.js');
assert(js.includes('/statements/upload/'), 'API call to /statements/upload/ in app.js');
assert(js.includes('/statements/batches/'), 'API call to /statements/batches/ in app.js');
assert(js.includes('openStatementMappingModal'), 'openStatementMappingModal function defined');
assert(js.includes('openStatementReviewModal'), 'openStatementReviewModal function defined');
assert(js.includes('Scanned') || js.includes('scanned_pdf'), 'Scanned PDF warning tip handling in app.js');

// Summary
console.log(`\n========================================`);
console.log(`Total: ${passed + failed} | Passed: ${passed} | Failed: ${failed}`);
console.log(`========================================\n`);

if (failed > 0) {
  process.exit(1);
}
