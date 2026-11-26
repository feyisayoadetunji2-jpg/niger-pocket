/**
 * Automated Test Harness for NaijaPocket Frontend Auth & Bypass/Explorer Mode
 * Loads index.html and app.js into a standard DOM execution environment.
 * Tests actual button clicks, event handlers, DOM transitions, and security boundaries.
 */
const fs = require('fs');
const path = require('path');

// 1. Read index.html and app.js
const html = fs.readFileSync(path.join(__dirname, '../web/index.html'), 'utf8');
const configJs = fs.readFileSync(path.join(__dirname, '../web/config.js'), 'utf8');
const appJs = fs.readFileSync(path.join(__dirname, '../web/app.js'), 'utf8');

// 2. Build DOM simulation
class SimpleDOMElement {
  constructor(tag, id = '', className = '') {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.className = className;
    this.classList = {
      _classes: new Set(className ? className.split(/\s+/) : []),
      add: (c) => this.classList._classes.add(c),
      remove: (c) => this.classList._classes.delete(c),
      toggle: (c, force) => {
        if (force === undefined) {
          if (this.classList._classes.has(c)) this.classList._classes.delete(c);
          else this.classList._classes.add(c);
        } else if (force) {
          this.classList._classes.add(c);
        } else {
          this.classList._classes.delete(c);
        }
      },
      contains: (c) => this.classList._classes.has(c)
    };
    this.children = [];
    this.attributes = {};
    this.dataset = {};
    this.style = {};
    this._textContent = '';
    this._innerHTML = '';
    this.value = '';
    this.disabled = false;
    this.required = false;
    this.open = false;
    this.listeners = {};
  }

  querySelectorAll(sel) {
    return [];
  }

  querySelector(sel) {
    return null;
  }

  get textContent() { return this._textContent; }
  set textContent(v) { this._textContent = String(v ?? ''); }

  get innerHTML() { return this._innerHTML || this._textContent; }
  set innerHTML(v) { this._innerHTML = String(v ?? ''); this._textContent = v.replace(/<[^>]*>/g, ''); }

  addEventListener(event, fn) {
    if (!this.listeners[event]) this.listeners[event] = [];
    this.listeners[event].push(fn);
  }

  click() {
    if (this.onclick) this.onclick({ target: this, preventDefault: () => {} });
    if (this.listeners['click']) {
      for (const fn of this.listeners['click']) fn({ target: this, preventDefault: () => {} });
    }
  }

  showModal() { this.open = true; }
  close() { this.open = false; }
}

const elementsById = new Map();
const elementsByAttr = [];

// Extract elements with IDs or data-auth from HTML
const idRegex = /<([a-z0-9-]+)([^>]*?id=["']([^"']+)["'][^>]*?)>/gi;
let m;
while ((m = idRegex.exec(html)) !== null) {
  const tag = m[1];
  const attrs = m[2];
  const id = m[3];
  const el = new SimpleDOMElement(tag, id);
  if (attrs.includes('hidden')) el.classList.add('hidden');
  const classMatch = attrs.match(/class=["']([^"']+)["']/i);
  if (classMatch) {
    for (const c of classMatch[1].split(/\s+/)) el.classList.add(c);
  }
  const dataAuthMatch = attrs.match(/data-auth=["']([^"']+)["']/i);
  if (dataAuthMatch) el.dataset.auth = dataAuthMatch[1];
  elementsById.set(id, el);
  elementsByAttr.push(el);
}

// Extract any other elements with data-auth
const authRegex = /<([a-z0-9-]+)([^>]*?data-auth=["']([^"']+)["'][^>]*?)>/gi;
while ((m = authRegex.exec(html)) !== null) {
  const tag = m[1];
  const attrs = m[2];
  const authVal = m[3];
  const idMatch = attrs.match(/id=["']([^"']+)["']/i);
  const id = idMatch ? idMatch[1] : '';
  let el = id ? elementsById.get(id) : null;
  if (!el) {
    el = new SimpleDOMElement(tag, id);
    el.dataset.auth = authVal;
    elementsByAttr.push(el);
  }
}

// Global mocks
const mockSupabase = {
  auth: {
    user: null,
    session: null,
    signInWithPassword: async ({ email, password }) => {
      if (email === 'verified@naijapocket.ng' && password === 'CorrectPassword123!') {
        const s = {
          access_token: 'valid-jwt-token',
          user: { id: 'usr-real-123', email, user_metadata: { full_name: 'Verified User' } }
        };
        mockSupabase.auth.session = s;
        return { data: { session: s, user: s.user }, error: null };
      }
      return { data: { session: null, user: null }, error: new Error('Invalid login credentials') };
    },
    signUp: async ({ email, password, options }) => {
      if (!email || !password) return { data: null, error: new Error('Email and password required') };
      return {
        data: {
          session: null,
          user: { id: 'usr-new-456', email, user_metadata: options.data }
        },
        error: null
      };
    },
    signOut: async () => {
      mockSupabase.auth.session = null;
      return { error: null };
    },
    getSession: async () => ({ data: { session: mockSupabase.auth.session } }),
    getUser: async () => ({ data: { user: mockSupabase.auth.session ? mockSupabase.auth.session.user : null } }),
    onAuthStateChange: () => {},
    resend: async () => ({ error: null })
  }
};

const recordedApiFetches = [];

const mockWindow = {
  location: { origin: 'http://localhost:8000', pathname: '/', hash: '', search: '' },
  scrollTo: () => {},
  Intl: Intl,
  supabase: {
    createClient: () => mockSupabase
  },
  NAIJAPOCKET_CONFIG: {
    SUPABASE_URL: "https://mock.supabase.co",
    SUPABASE_ANON_KEY: "mock-anon-key",
    API_BASE_URL: "http://localhost:8000/api"
  },
  fetch: async (url, opts) => {
    recordedApiFetches.push({ url, opts });
    return {
      ok: true,
      status: 200,
      json: async () => []
    };
  },
  setInterval: () => {},
  setTimeout: (fn) => fn()
};

const mockDocument = {
  getElementById: (id) => {
    if (!elementsById.has(id)) {
      elementsById.set(id, new SimpleDOMElement('div', id));
    }
    return elementsById.get(id);
  },
  querySelectorAll: (selector) => {
    if (selector === '[data-auth]') {
      return elementsByAttr.filter(el => el.dataset && el.dataset.auth);
    }
    if (selector.includes('.nav-item') || selector.includes('.dash-tab') || selector.includes('.dash-view') || selector.includes('.stg-row-check') || selector.includes('.public-nav a')) {
      return [];
    }
    return [];
  },
  querySelector: (sel) => {
    if (sel.startsWith('#')) return mockDocument.getElementById(sel.slice(1));
    return new SimpleDOMElement('div');
  },
  body: new SimpleDOMElement('body')
};

// 3. Execute app.js in sandbox VM context
const vm = require('vm');
const context = {
  window: mockWindow,
  document: mockDocument,
  console: console,
  Intl: Intl,
  Date: Date,
  Math: Math,
  String: String,
  Number: Number,
  Boolean: Boolean,
  Array: Array,
  Object: Object,
  Set: Set,
  Map: Map,
  RegExp: RegExp,
  Promise: Promise,
  URLSearchParams: URLSearchParams,
  setTimeout: (fn) => fn(),
  setInterval: () => {},
  fetch: mockWindow.fetch,
  confirm: () => true,
  alert: (msg) => console.log('[UI Alert]:', msg)
};
context.global = context;
context.window.global = context;

vm.createContext(context);

// Evaluate config and app
vm.runInContext(configJs, context);
vm.runInContext(appJs, context);

console.log("\n========================================================");
console.log("RUNNING AUTOMATED TEST SUITE FOR BUTTONS & AUTH");
console.log("========================================================\n");

let passed = 0;
let total = 0;
function assert(desc, condition) {
  total++;
  if (condition) {
    passed++;
    console.log(`  ✔ [PASS] ${desc}`);
  } else {
    console.error(`  ✖ [FAIL] ${desc}`);
    process.exitCode = 1;
  }
}

const getVar = (name) => vm.runInContext(name, context);

// TEST 1: Bypass / Explorer Mode Button Click
console.log("--- TEST 1: Click Bypass / Explorer Mode ---");
const heroBypassBtn = mockDocument.getElementById('heroBypassBtn');
assert("heroBypassBtn exists in DOM", !!heroBypassBtn);
heroBypassBtn.click();

assert("isBypassMode is set to true", getVar('isBypassMode') === true);
assert("publicSite is hidden", mockDocument.getElementById('publicSite').classList.contains('hidden'));
assert("privateApp is visible (not hidden)", !mockDocument.getElementById('privateApp').classList.contains('hidden'));
assert("userName displayed is 'Dashboard Explorer'", mockDocument.getElementById('userName').textContent === 'Dashboard Explorer');

// TEST 2: Live Data Integrity - Zero Demo Data
console.log("\n--- TEST 2: Live Data Alone - Zero Mock Objects ---");
assert("No hardcoded demo accounts injected", !getVar('accounts').some(a => String(a.id).startsWith('acc-demo-')));
assert("No hardcoded demo transactions injected", !getVar('tx').some(t => String(t.id).startsWith('demo-tx-')));
assert("No hardcoded demo budgets injected", !getVar('bud').some(b => String(b.id).startsWith('demo-b-')));
assert("No hardcoded demo goals injected", !getVar('goals').some(g => String(g.id).startsWith('demo-g-')));
assert("Bypass queries live backend endpoints", recordedApiFetches.some(f => f.url && f.url.includes('/transactions/')));

// TEST 3: Pure Live Data Boundaries
console.log("\n--- TEST 3: Pure Live Data Boundaries ---");
assert("No real user session token is present during bypass", getVar('session') === null);

// TEST 4: Click Exit Bypass Mode
console.log("\n--- TEST 4: Click Exit Bypass Mode ---");
const exitDemoBtn = mockDocument.getElementById('exitDemoBtn');
if (exitDemoBtn) exitDemoBtn.click();
else mockWindow.exitBypassMode();

assert("isBypassMode is now false", getVar('isBypassMode') === false);
assert("publicSite is visible again", !mockDocument.getElementById('publicSite').classList.contains('hidden'));
assert("privateApp is hidden", mockDocument.getElementById('privateApp').classList.contains('hidden'));
assert("Transactions cleared on exit", getVar('tx').length === 0);
assert("Accounts cleared on exit", getVar('accounts').length === 0);

// TEST 5: Click Login Button (data-auth="login")
console.log("\n--- TEST 5: Click Login Button ---");
const loginBtn = elementsByAttr.find(el => el.dataset && el.dataset.auth === 'login');
assert("Login button with data-auth='login' exists", !!loginBtn);
loginBtn.click();

const authDialog = mockDocument.getElementById('authDialog');
assert("authDialog opened", authDialog.open === true);
assert("mode is set to 'login'", getVar('mode') === 'login');
assert("signupTab is unselected", !mockDocument.getElementById('signupTab').classList.contains('selected'));
assert("loginTab is selected", mockDocument.getElementById('loginTab').classList.contains('selected'));
assert("nameLabel is hidden in login mode", mockDocument.getElementById('nameLabel').classList.contains('hidden'));
assert("authSubmit button text contains 'Log in'", mockDocument.getElementById('authSubmit').textContent.includes('Log in'));

// TEST 6: Test Invalid Login Credentials
console.log("\n--- TEST 6: Submit Invalid Credentials ---");
mockDocument.getElementById('email').value = 'wrong@email.com';
mockDocument.getElementById('password').value = 'WrongPassword999';
const authForm = mockDocument.getElementById('authForm');
assert("authForm exists", !!authForm);

// Submit form
(async () => {
  await authForm.onsubmit({ preventDefault: () => {} });
  assert("Invalid credentials displayed helpful error message", mockDocument.getElementById('authMessage').textContent.includes('Invalid login credentials'));
  assert("Session remains null after invalid login", getVar('session') === null);
  assert("User remains on public site (not authenticated)", !mockDocument.getElementById('publicSite').classList.contains('hidden'));

  // TEST 7: Test Valid Login Credentials
  console.log("\n--- TEST 7: Submit Valid Credentials ---");
  mockDocument.getElementById('email').value = 'verified@naijapocket.ng';
  mockDocument.getElementById('password').value = 'CorrectPassword123!';
  await authForm.onsubmit({ preventDefault: () => {} });

  assert("Successful login created session", !!getVar('session') && getVar('session').access_token === 'valid-jwt-token');
  assert("isBypassMode is false for real user login", getVar('isBypassMode') === false);
  assert("publicSite is hidden for authenticated user", mockDocument.getElementById('publicSite').classList.contains('hidden'));
  assert("privateApp is visible for authenticated user", !mockDocument.getElementById('privateApp').classList.contains('hidden'));
  assert("authDialog is closed", authDialog.open === false);
  assert("userName displays authenticated user name", mockDocument.getElementById('userName').textContent === 'Verified User');

  // TEST 8: Log out
  console.log("\n--- TEST 8: Log out ---");
  const logoutBtn = mockDocument.getElementById('logout');
  assert("logout button exists", !!logoutBtn);
  await logoutBtn.onclick();
  assert("session is cleared after logout", getVar('session') === null);
  assert("publicSite is visible after logout", !mockDocument.getElementById('publicSite').classList.contains('hidden'));
  assert("privateApp is hidden after logout", mockDocument.getElementById('privateApp').classList.contains('hidden'));

  // TEST 9: Click Sign-up Button (data-auth="signup")
  console.log("\n--- TEST 9: Click Sign-up Button ---");
  const signupBtn = elementsByAttr.find(el => el.dataset && el.dataset.auth === 'signup');
  assert("Sign-up button with data-auth='signup' exists", !!signupBtn);
  signupBtn.click();

  assert("authDialog opened for signup", authDialog.open === true);
  assert("mode is set to 'signup'", getVar('mode') === 'signup');
  assert("signupTab is selected", mockDocument.getElementById('signupTab').classList.contains('selected'));
  assert("loginTab is unselected", !mockDocument.getElementById('loginTab').classList.contains('selected'));
  assert("nameLabel is visible for signup", !mockDocument.getElementById('nameLabel').classList.contains('hidden'));
  assert("authSubmit text contains 'Create my account'", mockDocument.getElementById('authSubmit').textContent.includes('Create my account'));

  // TEST 10: Submit Registration
  console.log("\n--- TEST 10: Submit Registration ---");
  mockDocument.getElementById('name').value = 'Amaka Okafor';
  mockDocument.getElementById('email').value = 'amaka@example.com';
  mockDocument.getElementById('password').value = 'SecurePass987!';
  await authForm.onsubmit({ preventDefault: () => {} });

  assert("Registration triggered confirmation message containing email", mockDocument.getElementById('authMessage').innerHTML.includes('Account created!'));
  assert("Switched mode to login after registration", getVar('mode') === 'login');

  console.log("\n========================================================");
  console.log(`SUMMARY: ${passed} / ${total} TESTS PASSED`);
  console.log("========================================================\n");

  if (passed === total) {
    process.exit(0);
  } else {
    process.exit(1);
  }
})();
