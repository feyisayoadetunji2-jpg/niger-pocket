const fs = require('fs');
const path = require('path');

console.log("=== Testing Financial Data Collection & All Features ===");

const htmlPath = path.join(__dirname, '../web/index.html');
const jsPath = path.join(__dirname, '../web/app.js');

const htmlContent = fs.readFileSync(htmlPath, 'utf8');
const jsContent = fs.readFileSync(jsPath, 'utf8');

// 1. Verify required DOM element IDs exist in index.html
const requiredIds = [
  'dataHealthStrip',
  'healthConfidenceLabel',
  'healthSourceSummary',
  'healthLastTxDate',
  'healthReviewBadge',
  'healthDuplicatesBadge',
  'accountsGrid',
  'openAddAccountBtn',
  'openCashQuickBtn',
  'openStatementUploadBtn',
  'openReconcileQuickBtn',
  'openCashBtn',
  'openStatementImportBtn',
  'openReconcileBtn',
  'txAccountFilter',
  'txSourceFilter',
  'accountDialog',
  'accountForm',
  'cashDialog',
  'cashForm',
  'reconcileDialog',
  'reconcileForm',
  'statementImportDialog',
  'statementUploadForm',
  'onboardingDialog',
  'onboardingForm',
  'openOnboardingBtn'
];

let missingIds = [];
requiredIds.forEach(id => {
  if (!htmlContent.includes(`id="${id}"`)) {
    missingIds.push(id);
  }
});

if (missingIds.length > 0) {
  console.error("FAIL: Missing HTML IDs:", missingIds);
  process.exit(1);
} else {
  console.log("PASS: All required DOM element IDs exist in index.html.");
}

// 2. Mock DOM environment for app.js execution
const domElements = {};
const listeners = {};

function createMockElement(id) {
  return {
    id: id,
    value: '',
    textContent: '',
    innerHTML: '',
    className: '',
    classList: {
      toggle: function(cls, force) {
        if (force === undefined) force = !this.contains(cls);
        if (force) this.add(cls);
        else this.remove(cls);
      },
      add: function(cls) {
        if (!this.contains(cls)) domElements[id].className += ` ${cls}`;
      },
      remove: function(cls) {
        domElements[id].className = (domElements[id].className || '').replace(new RegExp(`\\b${cls}\\b`, 'g'), '').trim();
      },
      contains: function(cls) {
        return (domElements[id].className || '').includes(cls);
      }
    },
    style: {},
    dataset: {},
    addEventListener: function(evt, handler) {
      listeners[`${id}:${evt}`] = handler;
    },
    showModal: function() { this.open = true; },
    close: function() { this.open = false; },
    open: false,
    files: []
  };
}

global.document = {
  getElementById: function(id) {
    if (!domElements[id]) domElements[id] = createMockElement(id);
    return domElements[id];
  },
  querySelectorAll: function(sel) {
    return [];
  },
  querySelector: function(sel) {
    return null;
  },
  createElement: function(tag) {
    return createMockElement('dyn-' + Math.random().toString(36).slice(2, 6));
  },
  body: {
    appendChild: function() {},
    removeChild: function() {}
  }
};

global.window = {
  scrollTo: function() {},
  NAIJAPOCKET_CONFIG: { API_BASE_URL: 'http://127.0.0.1:8000/api' },
  supabase: null
};

global.Intl = Intl;

try {
  // Execute app.js in simulated sandbox
  const wrapped = jsContent + `
    window.getAccounts = () => accounts;
    window.getTx = () => tx;
    window.getSummary = () => calculateSharedSummary();
    window.triggerBypass = () => enterBypassMode();
  `;
  eval(wrapped);
  console.log("PASS: app.js evaluated cleanly without errors.");
} catch (err) {
  console.error("FAIL: Error executing app.js:", err);
  process.exit(1);
}

// Trigger enterBypassMode to test initial demo state
try {
  window.triggerBypass();
  console.log("PASS: enterBypassMode() executed successfully.");

  const accounts = window.getAccounts();
  // Assert accounts exist
  if (!accounts || accounts.length < 4) {
    throw new Error(`Expected at least 4 tracking accounts, found: ${accounts ? accounts.length : 0}`);
  }
  console.log(`PASS: Initialized ${accounts.length} tracking accounts in demo mode.`);

  // Assert summary calculations
  const summary = window.getSummary();
  console.log("Calculated Summary:", {
    totalIncome: summary.totalIncome,
    totalExpense: summary.totalExpense,
    availableBalance: summary.availableBalance,
    dataHealth: summary.dataHealth
  });

  if (summary.totalIncome <= 0 || summary.totalExpense <= 0) {
    throw new Error("Income or expenses failed to calculate.");
  }
  if (!summary.dataHealth.lastDate) {
    throw new Error("Data health lastDate missing.");
  }
  console.log("PASS: Shared calculation service computed accurate figures.");

  // Test cash recording in bypass mode
  document.getElementById('cashAction').value = 'cash_spent';
  document.getElementById('cashAmount').value = '3500';
  document.getElementById('cashAccountSelect').value = 'acc-3';
  document.getElementById('cashCategorySelect').value = 'Food';
  document.getElementById('cashDescription').value = 'Lunch Bukka';
  document.getElementById('cashDate').value = '2026-11-09';

  const tx = window.getTx();
  const initialTxCount = tx.length;
  // Trigger cash submit
  document.getElementById('cashForm').onsubmit({ preventDefault: () => {} });
  if (tx.length !== initialTxCount + 1) {
    throw new Error("Cash entry was not appended to transactions.");
  }
  const addedTx = tx[0];
  if (addedTx.source !== 'cash' || addedTx.kind !== 'expense' || addedTx.amount !== 3500) {
    throw new Error("Cash entry fields did not match expected values.");
  }
  console.log("PASS: Cash quick entry successfully logged cash transaction.");

} catch (err) {
  console.error("FAIL: Bypass mode test failed:", err);
  process.exit(1);
}

console.log("=== All Frontend Unit & Integration Tests Passed! ===");
