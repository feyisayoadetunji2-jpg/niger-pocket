const C = window.NAIJAPOCKET_CONFIG || {};
const ready = C.SUPABASE_URL && !C.SUPABASE_URL.includes('YOUR_') && C.SUPABASE_ANON_KEY && !C.SUPABASE_ANON_KEY.includes('YOUR_');
const sb = ready ? window.supabase.createClient(C.SUPABASE_URL, C.SUPABASE_ANON_KEY) : null;
const API = C.API_BASE_URL || 'http://127.0.0.1:8000/api';

/* State variables */
let session = null;
let mode = 'signup';
let currentView = 'overview';

let tx = [];
let bud = [];
let goals = [];
let goalContribs = {}; // goalId -> [ { id, amount, note, contribution_date } ]
let categoriesList = [];
let bills = [];
let ajoGroups = [];
let emergencyFundPlan = {
  monthly_essential_expense: 120000,
  target_months: 3,
  current_saved: 240000
};
let currentProfile = 'salary_earner';
let coachConsent = true;

// Core Financial Data Collection State (Phase 3 & 3B & 9B)
let accounts = [];
let incomeSourcesList = [];
let importBatches = [];
let challengesList = [];
let loanScenariosList = [];
let stagingImportRows = [];
let activeBatchId = null;
let txSourceFilterVal = 'all';
let txAccountFilterVal = '';
let txIncomeSourceFilterVal = '';
let onboardingData = null;
let overviewFilterPeriod = 'this_month';
let overviewCustomStart = '';
let overviewCustomEnd = '';

// Filter & pagination states
let txFilter = 'all'; // 'all', 'income', 'expense', 'transfer'
let txScopeFilterVal = 'all'; // 'all', 'personal', 'business'
let txSearchQuery = '';
let txCatFilterVal = '';
let txDateFilterVal = 'all';
let txSortOrderVal = 'date_desc';

// Budget & goal states
let currentBudgetMonth = new Date().toISOString().slice(0, 7); // YYYY-MM
let currentGoalTab = 'active'; // 'active' or 'completed'
let reportRangeVal = 'this_month';

// Confirm dialog state
let pendingConfirmAction = null;

const $ = id => document.getElementById(id);
const cash = n => new Intl.NumberFormat('en-NG', { style: 'currency', currency: 'NGN' }).format(Number(n || 0));
const headers = (isJson = true) => {
  const h = {};
  if (isJson) h['Content-Type'] = 'application/json';
  const token = session?.access_token || localStorage.getItem('naijapocket_token');
  if (token) {
    h['Authorization'] = 'Bearer ' + token;
  }
  return h;
};

function safe(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
const escapeHtml = safe;

const PROFILE_LABELS = {
  general: 'General Personal Finance',
  salary_earner: 'Salary Earner',
  freelancer: 'Freelancer / Gig Worker',
  trader: 'Trader / Vendor',
  business_owner: 'Small Business Owner',
  student: 'Student',
  self_employed: 'Self-Employed'
};

const DEFAULT_CATEGORIES = [
  { name: 'Salary', kind: 'income', icon: 'wallet' },
  { name: 'Business', kind: 'income', icon: 'briefcase' },
  { name: 'Freelance', kind: 'income', icon: 'laptop' },
  { name: 'Gifts', kind: 'income', icon: 'gift' },
  { name: 'Other income', kind: 'income', icon: 'plus-circle' },
  { name: 'Food', kind: 'expense', icon: 'utensils' },
  { name: 'Transportation', kind: 'expense', icon: 'bus' },
  { name: 'Rent', kind: 'expense', icon: 'home' },
  { name: 'Education', kind: 'expense', icon: 'book' },
  { name: 'Internet and airtime', kind: 'expense', icon: 'wifi' },
  { name: 'Health', kind: 'expense', icon: 'heart' },
  { name: 'Shopping', kind: 'expense', icon: 'shopping-bag' },
  { name: 'Entertainment', kind: 'expense', icon: 'film' },
  { name: 'Utilities', kind: 'expense', icon: 'zap' },
  { name: 'Bank fees', kind: 'expense', icon: 'file-text' },
  { name: 'Debt & loans', kind: 'expense', icon: 'credit-card' },
  { name: 'Savings & Vault Transfers', kind: 'transfer', icon: 'shield' },
  { name: 'Investment & Savings Interest', kind: 'income', icon: 'trending-up' },
  { name: 'Gambling & Betting', kind: 'expense', icon: 'play' },
  { name: 'Giving & Tithes', kind: 'expense', icon: 'heart' },
  { name: 'Transfers & Remittance', kind: 'expense', icon: 'send' },
  { name: 'Needs review', kind: 'expense', icon: 'help-circle' },
  { name: 'Other expenses', kind: 'expense', icon: 'more' },
  { name: 'Transfers', kind: 'transfer', icon: 'repeat' }
];

const DEFAULT_LESSONS = [
  {
    id: 'edu-1',
    title: 'Managing Irregular & Freelance Income in Nigeria',
    category: 'Income Management',
    read_time: '3 min read',
    summary: 'How freelancers, traders and side-hustlers can survive dry months by smoothing cash flow.',
    takeaway: 'Calculate your baseline survival expenses and pay yourself a steady salary into your personal account while excess revenue stays in a holding buffer.'
  },
  {
    id: 'edu-2',
    title: 'Flat Rate vs Reducing Balance Loans: Don\'t Get Trapped',
    category: 'Borrowing & Debt',
    read_time: '4 min read',
    summary: 'Why a "3% per month flat" loan actually costs nearly double what you think.',
    takeaway: 'A flat rate charges interest on your original principal forever. Reducing balance charges interest only on what remains unpaid. Always check the effective APR.'
  },
  {
    id: 'edu-3',
    title: 'Ajo & Esusu Group Savings: Doing It Safely',
    category: 'Group Savings',
    read_time: '3 min read',
    summary: 'Traditional Nigerian rotational savings can be powerful when structured with clear record-keeping.',
    takeaway: 'Ajo builds disciplined lump-sum capital without interest. Only join groups with verified trust, keep written records, and agree on slots in advance.'
  },
  {
    id: 'edu-4',
    title: 'Building an Emergency Fund in an Inflationary Economy',
    category: 'Savings',
    read_time: '4 min read',
    summary: 'Why a 3-month essential buffer is your primary defense against sudden car repairs or health crises.',
    takeaway: 'Having zero liquid savings forces people into predatory loan apps. Keep 1 to 3 months of essential costs in a dedicated savings vault before investing.'
  },
  {
    id: 'edu-5',
    title: 'Separating Personal vs Business Money for Traders & Creators',
    category: 'Business',
    read_time: '3 min read',
    summary: 'The number one reason small businesses fail in Nigeria is treating the till as a personal wallet.',
    takeaway: 'Keep business money separate from home money. Track scopes strictly in NaijaPocket so you never mistake operating capital for profit.'
  },
  {
    id: 'edu-6',
    title: 'Spotting Digital Financial Scams & Fake Bank Alerts',
    category: 'Security',
    read_time: '3 min read',
    summary: 'Protecting your hard-earned naira from SMS spoofing, Ponzi promises, and urgent transfer tricks.',
    takeaway: 'Never release goods or transfer funds based on an SMS alert. Always verify directly inside your official banking app.'
  },
  {
    id: 'edu-7',
    title: 'The 50/30/20 Budgeting Rule Adapted for Nigerian Realities',
    category: 'Budgeting',
    read_time: '4 min read',
    summary: 'How to adapt the classic 50% needs, 30% wants, 20% savings rule when inflation is high.',
    takeaway: 'A realistic Nigerian split is 60% essential survival (needs), 20% future security (savings, emergency fund), and 20% flexible living (family, wants).'
  },
  {
    id: 'edu-8',
    title: 'Managing Black Tax & Family Financial Expectations',
    category: 'Financial Discipline',
    read_time: '4 min read',
    summary: 'Supporting loved ones without going bankrupt or jeopardizing your own financial security.',
    takeaway: 'Create a dedicated monthly Family Responsibility budget line in NaijaPocket. When reached, communicate kindly and hold firm.'
  }
];

/* ========================================================
   VISIBILITY & AUTHENTICATION
   ======================================================== */
function showPublic() {
  $('publicSite').classList.remove('hidden');
  $('privateApp').classList.add('hidden');
  if ($('authDialog').open) $('authDialog').close();
}

function showPrivate() {
  $('publicSite').classList.add('hidden');
  $('privateApp').classList.remove('hidden');
  if ($('authDialog').open) $('authDialog').close();
}

function openAuth(next = 'signup') {
  setMode(next);
  if (!$('authDialog').open) $('authDialog').showModal();
}

document.querySelectorAll('[data-auth]').forEach(btn => btn.addEventListener('click', () => openAuth(btn.dataset.auth)));
if ($('authClose')) $('authClose').onclick = () => $('authDialog').close();
if ($('authDialog')) $('authDialog').addEventListener('click', e => { if (e.target === $('authDialog')) $('authDialog').close(); });

if ($('mobileMenu')) {
  $('mobileMenu').onclick = () => {
    const nav = document.querySelector('.public-nav');
    if (nav) nav.classList.toggle('open');
  };
}
document.querySelectorAll('.public-nav a').forEach(a => a.addEventListener('click', () => {
  const nav = document.querySelector('.public-nav');
  if (nav) nav.classList.remove('open');
}));

if ($('signupTab')) $('signupTab').onclick = () => setMode('signup');
if ($('loginTab')) $('loginTab').onclick = () => setMode('login');

let passwordMismatchEncountered = false;

function rehidePasswords() {
  document.querySelectorAll('.pw-wrap input').forEach(input => {
    input.type = 'password';
  });
  document.querySelectorAll('.pw-toggle').forEach(btn => {
    btn.setAttribute('aria-pressed', 'false');
    btn.setAttribute('aria-label', 'Show password');
    btn.textContent = '👁';
  });
}

window.addEventListener('pagehide', rehidePasswords);

function checkPasswordStrength(val) {
  const el = $('passwordStrengthMsg');
  if (!el || mode !== 'signup') return true;
  const hasLen = val.length >= 8;
  const hasLetter = /[a-zA-Z]/.test(val);
  const hasDigit = /[0-9]/.test(val);
  const valid = hasLen && hasLetter && hasDigit;
  if (!val) {
    el.textContent = 'Must be at least 8 characters with at least one letter and one number';
    el.className = 'pw-strength-msg';
  } else if (valid) {
    el.textContent = '✓ Password strength: Good (8+ chars with letters & numbers)';
    el.className = 'pw-strength-msg valid';
  } else {
    let missing = [];
    if (!hasLen) missing.push('min 8 chars');
    if (!hasLetter) missing.push('letters');
    if (!hasDigit) missing.push('numbers');
    el.textContent = `✕ Password needs: ${missing.join(', ')}`;
    el.className = 'pw-strength-msg invalid';
  }
  return valid;
}

function validatePasswordMatch(isBlur = false) {
  if (mode !== 'signup') return true;
  const pwdInput = $('password');
  const confirmInput = $('confirmPassword');
  const msgEl = $('passwordMatchMsg');
  if (!msgEl || !confirmInput) return true;
  const pwd = pwdInput ? pwdInput.value : '';
  const cpwd = confirmInput.value;

  if (!cpwd && !passwordMismatchEncountered && !isBlur) {
    msgEl.textContent = '';
    msgEl.className = 'pw-match-msg';
    confirmInput.removeAttribute('aria-invalid');
    return false;
  }

  if (pwd && cpwd && pwd === cpwd) {
    msgEl.textContent = '✓ Passwords match';
    msgEl.className = 'pw-match-msg match';
    confirmInput.setAttribute('aria-invalid', 'false');
    return true;
  } else if (cpwd || passwordMismatchEncountered || isBlur) {
    passwordMismatchEncountered = true;
    msgEl.textContent = '✕ Passwords do not match';
    msgEl.className = 'pw-match-msg mismatch';
    confirmInput.setAttribute('aria-invalid', 'true');
    confirmInput.setAttribute('aria-describedby', 'passwordMatchMsg');
    return false;
  }
  return false;
}

function setupPasswordUX() {
  document.querySelectorAll('.pw-toggle').forEach(btn => {
    btn.onclick = (e) => {
      e.preventDefault();
      const targetId = btn.getAttribute('data-target');
      const input = document.getElementById(targetId);
      if (!input) return;
      const wasHidden = input.type === 'password';
      const start = input.selectionStart;
      const end = input.selectionEnd;
      input.type = wasHidden ? 'text' : 'password';
      btn.setAttribute('aria-pressed', wasHidden ? 'true' : 'false');
      btn.setAttribute('aria-label', wasHidden ? 'Hide password' : 'Show password');
      btn.textContent = wasHidden ? '🙈' : '👁';
      input.focus();
      if (typeof start === 'number' && typeof end === 'number') {
        input.setSelectionRange(start, end);
      }
    };
  });

  const pwdInput = $('password');
  const confirmInput = $('confirmPassword');

  if (pwdInput) {
    pwdInput.addEventListener('input', () => {
      checkPasswordStrength(pwdInput.value);
      if (passwordMismatchEncountered) validatePasswordMatch(false);
    });
    pwdInput.addEventListener('blur', () => {
      if (confirmInput && confirmInput.value) validatePasswordMatch(true);
    });
  }

  if (confirmInput) {
    confirmInput.addEventListener('input', () => {
      if (passwordMismatchEncountered || confirmInput.value.length >= (pwdInput?.value.length || 8)) {
        validatePasswordMatch(false);
      }
    });
    confirmInput.addEventListener('blur', () => {
      validatePasswordMatch(true);
    });
  }
}

function setMode(m) {
  mode = m;
  $('signupTab').classList.toggle('selected', m === 'signup');
  $('loginTab').classList.toggle('selected', m === 'login');
  if ($('nameLabel')) $('nameLabel').classList.toggle('hidden', m !== 'signup');
  if ($('name')) $('name').required = m === 'signup';
  if ($('confirmPasswordGroup')) $('confirmPasswordGroup').classList.toggle('hidden', m !== 'signup');
  if ($('confirmPassword')) $('confirmPassword').required = m === 'signup';
  if ($('consentGroup')) $('consentGroup').classList.toggle('hidden', m !== 'signup');
  if ($('termsConsent')) $('termsConsent').required = m === 'signup';
  if ($('passwordStrengthMsg')) $('passwordStrengthMsg').classList.toggle('hidden', m !== 'signup');
  if ($('password')) $('password').autocomplete = m === 'signup' ? 'new-password' : 'current-password';
  if ($('confirmPassword')) $('confirmPassword').autocomplete = m === 'signup' ? 'new-password' : 'current-password';
  $('authHeading').textContent = m === 'signup' ? 'Take the first step.' : 'Welcome back.';
  $('authSubheading').textContent = m === 'signup' ? 'Create your account and make room for more financial clarity.' : 'Sign in to return to your private money space.';
  $('authSubmit').innerHTML = m === 'signup' ? 'Create my account <span>→</span>' : 'Log in to my space <span>→</span>';
  $('authMessage').textContent = ready ? 'Your information is protected behind your account.' : 'Connect Supabase in web/config.js to enable real account access.';
  if ($('resendVerificationContainer')) $('resendVerificationContainer').classList.add('hidden');
  passwordMismatchEncountered = false;
  if ($('passwordMatchMsg')) {
    $('passwordMatchMsg').textContent = '';
    $('passwordMatchMsg').className = 'pw-match-msg';
  }
  rehidePasswords();
}

setupPasswordUX();

if ($('authForm')) {
  $('authForm').onsubmit = async e => {
    e.preventDefault();
    const submit = $('authSubmit');
    const email = $('email') ? $('email').value.trim() : '';
    const password = $('password') ? $('password').value : '';
    const confirmPassword = $('confirmPassword') ? $('confirmPassword').value : '';
    const fullName = $('name') ? $('name').value.trim() : '';
    const termsConsent = $('termsConsent') ? $('termsConsent').checked : false;

    // Validate signup inputs
    if (mode === 'signup') {
      const hasLen = password.length >= 8;
      const hasLetter = /[a-zA-Z]/.test(password);
      const hasDigit = /[0-9]/.test(password);
      if (!hasLen || !hasLetter || !hasDigit) {
        if ($('authMessage')) {
          $('authMessage').innerHTML = `<span style="color:#ef4444;font-weight:700;">✕ Password must be at least 8 characters and contain both letters and numbers.</span>`;
        }
        if ($('password')) $('password').focus();
        return;
      }

      if (password !== confirmPassword) {
        passwordMismatchEncountered = true;
        validatePasswordMatch(true);
        if ($('authMessage')) {
          $('authMessage').innerHTML = `<span style="color:#ef4444;font-weight:700;">✕ Passwords do not match. Please verify your password.</span>`;
        }
        if ($('confirmPassword')) $('confirmPassword').focus();
        return;
      }

      if (!termsConsent) {
        if ($('authMessage')) {
          $('authMessage').innerHTML = `<span style="color:#ef4444;font-weight:700;">✕ You must agree to the Terms of Service and Privacy Policy to continue.</span>`;
        }
        if ($('termsConsent')) $('termsConsent').focus();
        return;
      }
    }

    // Always re-hide password fields on submission
    rehidePasswords();

    if (submit) {
      submit.disabled = true;
      submit.textContent = 'Authenticating…';
    }

    try {
      let authToken = null;
      let userData = null;

      // 1. Authenticate via Live Backend Auth API
      const endpoint = mode === 'signup' ? `${API}/auth/register/` : `${API}/auth/login/`;
      // Note: confirmPassword is strictly excluded from payload
      const bodyPayload = mode === 'signup'
        ? {
            email,
            password,
            full_name: fullName,
            terms_consent: true,
            policy_version: '2026.1',
            consented_at: new Date().toISOString()
          }
        : { email, password };

      try {
        const resp = await fetch(endpoint, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(bodyPayload)
        });
        if (resp.ok) {
          const authData = await resp.json();
          if (authData.token) {
            authToken = authData.token;
            userData = authData.user;
          }
        } else {
          const errData = await resp.json().catch(() => ({}));
          if (errData.error) throw new Error(errData.error);
        }
      } catch (backendErr) {
        if (sb && !authToken) {
          if (mode === 'signup') {
            const res = await sb.auth.signUp({
              email,
              password,
              options: { data: { full_name: fullName } }
            });
            if (res.data?.session) {
              authToken = res.data.session.access_token;
              userData = res.data.user;
            } else if (res.error) {
              throw res.error;
            }
          } else {
            const res = await sb.auth.signInWithPassword({ email, password });
            if (res.data?.session) {
              authToken = res.data.session.access_token;
              userData = res.data.user;
            } else if (res.error) {
              throw res.error;
            }
          }
        } else {
          throw backendErr;
        }
      }

      if (!authToken) {
        throw new Error('Unable to complete authentication. Please verify credentials.');
      }

      localStorage.setItem('naijapocket_token', authToken);
      if (userData) {
        localStorage.setItem('naijapocket_user', JSON.stringify(userData));
      }
      session = { access_token: authToken, user: userData };

      if ($('authDialog') && $('authDialog').open) $('authDialog').close();
      await load();
    } catch (err) {
      if ($('authMessage')) {
        $('authMessage').innerHTML = `<span style="color:#ef4444;font-weight:700;">${escapeHtml(err.message || 'Authentication failed. Please try again.')}</span>`;
      }
    } finally {
      if (submit) {
        submit.disabled = false;
        submit.innerHTML = mode === 'signup' ? 'Create my account <span>→</span>' : 'Log in to my space <span>→</span>';
      }
    }
  };
}

if ($('resendVerificationBtn')) {
  $('resendVerificationBtn').onclick = async () => {
    if (!sb) return;
    const email = $('email') ? $('email').value.trim() : '';
    if (!email) {
      if ($('authMessage')) $('authMessage').textContent = 'Please enter your email address above first.';
      return;
    }
    const btn = $('resendVerificationBtn');
    btn.disabled = true;
    btn.textContent = 'Sending email…';
    try {
      const redirectUrl = window.location.origin + window.location.pathname;
      const { error } = await sb.auth.resend({
        type: 'signup',
        email,
        options: {
          emailRedirectTo: redirectUrl
        }
      });
      if (error) throw error;
      if ($('authMessage')) {
        $('authMessage').innerHTML = `<span style="color:#059669;font-weight:700;">✓ Verification email resent!</span><br>A fresh link was sent to <b>${escapeHtml(email)}</b>. Please check your inbox and spam folder.`;
      }
    } catch (err) {
      if ($('authMessage')) {
        $('authMessage').textContent = err.message || 'Could not resend confirmation email. Please try again.';
      }
    } finally {
      btn.disabled = false;
      btn.textContent = '✉ Resend confirmation email';
    }
  };
}

/* API communication */
async function call(path, opts = {}) {
  const r = await fetch(API + path, { ...opts, headers: { ...headers(), ...(opts.headers || {}) } });
  const d = r.status === 204 ? null : await r.json();
  if (!r.ok) throw Error(d?.error || d?.detail || 'API request failed');
  return d;
}

/* Session loading for authenticated users */
async function load() {
  if (!session) {
    showPublic();
    return;
  }
  showPrivate();
  try {
    let name = session?.user?.user_metadata?.full_name || session?.user?.full_name || session?.user?.email || 'Member';
    if (session && sb && sb.auth && sb.auth.getUser) {
      try {
        const u = await sb.auth.getUser();
        if (u.data?.user) {
          name = u.data.user.user_metadata?.full_name || u.data.user.email || name;
        }
      } catch(e){}
    }
    $('userName').textContent = name;
    $('avatar').textContent = (name[0] || 'M').toUpperCase();
    $('greeting').textContent = `Welcome back, ${name.split(' ')[0]} 👋`;
    $('appSubhead').textContent = "Here's your live recorded financial snapshot.";

    let profileData = null;
    let accData = null;
    let onbData = null;
    let incSrcData = null;
    let chData = null;
    let scData = null;

    [tx, bud, goals, categoriesList, bills, ajoGroups, emergencyFundPlan, profileData, accData, onbData, incSrcData, chData, scData] = await Promise.all([
      call('/transactions/').catch(() => []),
      call('/budgets/').catch(() => []),
      call('/savings-goals/').catch(() => []),
      call('/categories/').catch(() => DEFAULT_CATEGORIES),
      call('/bills/').catch(() => []),
      call('/ajo/').catch(() => []),
      call('/emergency-fund/').catch(() => ({ monthly_essential_expense: 0, target_months: 3, current_saved: 0 })),
      call('/profiles/me/').catch(() => ({ profile_type: 'salary_earner' })),
      call('/accounts/').catch(() => []),
      call('/onboarding/').catch(() => ({ is_completed: true })),
      call('/income-sources/').catch(() => []),
      call('/challenges/').catch(() => []),
      call('/loan-calculator/scenarios/').catch(() => [])
    ]);

    accounts = accData || [];
    incomeSourcesList = incSrcData || [];
    challengesList = chData || [];
    loanScenariosList = scData || [];
    onboardingData = onbData;

    if (profileData?.profile_type) {
      currentProfile = profileData.profile_type;
    } else if (Array.isArray(profileData) && profileData.length > 0) {
      currentProfile = profileData[0];
    }
    updateProfileDisplay();
    populateCategoryDropdowns();
    populateAccountDropdowns();
    populateIncomeSourceDropdowns();
    render();
    renderSavedLoanScenarios();
    if (currentView === 'budgets') loadBudgetRecommendations();
    if (currentView === 'loans') {
      updateAffordabilityFormDefaults();
      calculateLoanLocal();
    }

    if (onboardingData && !onboardingData.is_completed) {
      openOnboardingModal();
    }
    loadNotifications();
  } catch (err) {
    console.error(err);
    if (err.message.toLowerCase().includes('token') || err.message.toLowerCase().includes('session')) {
      if (sb) await sb.auth.signOut();
      return;
    }
    alert('We could not load your financial workspace. Please refresh and try again.');
  }
}

/* ========================================================
   AUTHENTICATED SESSION CONTROLS
   ======================================================== */
if ($('logout')) {
  $('logout').onclick = async () => {
    localStorage.removeItem('naijapocket_token');
    localStorage.removeItem('naijapocket_user');
    if (sb) {
      try { await sb.auth.signOut(); } catch (e) {}
    }
    session = null;
    showPublic();
    session = null;
    tx = [];
    bud = [];
    goals = [];
    goalContribs = {};
    bills = [];
    ajoGroups = [];
    accounts = [];
    importBatches = [];
    stagingImportRows = [];
    showPublic();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };
}

/* ========================================================
   DASHBOARD VIEW NAVIGATION
   ======================================================== */
function switchView(viewName) {
  const validViews = ['overview', 'transactions', 'budgets', 'goals', 'loans', 'reports', 'education', 'market', 'blog', 'coach'];
  if (!validViews.includes(viewName)) viewName = 'overview';
  currentView = viewName;

  document.querySelectorAll('#sidebarNav .nav-item').forEach(el => {
    el.classList.toggle('active', el.dataset.view === viewName);
  });

  document.querySelectorAll('#dashTabs .dash-tab').forEach(el => {
    el.classList.toggle('active', el.dataset.view === viewName);
  });

  document.querySelectorAll('.dash-view').forEach(el => {
    el.classList.add('hidden');
    el.classList.remove('active');
  });

  const target = $(`view-${viewName}`);
  if (target) {
    target.classList.remove('hidden');
    target.classList.add('active');
  }

  if (viewName === 'market') loadMarketIntelligence();
  if (viewName === 'blog') loadInAppBlog();
  if (viewName === 'budgets') loadBudgetRecommendations();
  if (viewName === 'loans') {
    updateAffordabilityFormDefaults();
    loadLoanScenarios();
    calculateLoanLocal();
  }
  if (viewName === 'reports') {
    renderReports();
    renderHealthScore();
  }
  if (viewName === 'education') {
    renderEducation();
  }

  render();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}

document.querySelectorAll('[data-view]').forEach(btn => {
  btn.addEventListener('click', () => switchView(btn.dataset.view));
});

/* ========================================================
   FINANCIAL PROFILES & PERSONA EMPHASIS (PHASE 2)
   ======================================================== */
const PERSONA_FOCUS_CONFIG = {
  salary_earner: {
    icon: '💼',
    title: 'Salary Earner Focus',
    badge: 'Paycheck Pacing',
    desc: 'Pacing monthly spending until your next payday. Fund essential bills, rent, and emergency cushions before discretionary expenses.'
  },
  freelancer: {
    icon: '💻',
    title: 'Freelancer / Gig Focus',
    badge: 'Volatile Cashflow Buffer',
    desc: 'Income varies month to month. Build a 3-6 month essential runway and keep business client expenses separate from personal feeding.'
  },
  trader: {
    icon: '🏪',
    title: 'Trader / Merchant Focus',
    badge: 'Daily Turnover',
    desc: 'Tracking daily cash turnover vs shop restocking. Keep working capital safe from personal daily withdrawals.'
  },
  business_owner: {
    icon: '🏢',
    title: 'Small Business Owner Focus',
    badge: 'Capital Separation',
    desc: 'Maintain a strict wall between personal family living costs and enterprise inventory or supplier cashflow.'
  },
  student: {
    icon: '🎓',
    title: 'Student Allowance Focus',
    badge: 'Allowance Pacing',
    desc: 'Stretch your allowance across the semester. Track textbooks, campus feeding, and internet data before outings.'
  },
  self_employed: {
    icon: '🛠️',
    title: 'Self-Employed Focus',
    badge: 'Retainer & Tax Reserves',
    desc: 'Smooth uneven earning cycles. Reserve funds for equipment maintenance, health emergencies, and slow quarters.'
  },
  general: {
    icon: '🧭',
    title: 'General Personal Finance',
    badge: 'Clarity & Discipline',
    desc: 'Recording every Naira builds real financial awareness. Understand where money flows and build consistent savings habits.'
  }
};

const PERSONA_PREFERRED_CATEGORIES = {
  salary_earner: ['Salary', 'Food', 'Rent', 'Internet and airtime', 'Transportation', 'Health'],
  freelancer: ['Freelance', 'Client payment', 'Internet and airtime', 'Utilities', 'Transportation'],
  trader: ['Business', 'Other income', 'Food', 'Transportation', 'Utilities'],
  business_owner: ['Business', 'Utilities', 'Transportation', 'Other expenses'],
  student: ['Gifts', 'Other income', 'Education', 'Food', 'Internet and airtime', 'Transportation'],
  self_employed: ['Business', 'Freelance', 'Utilities', 'Transportation', 'Health'],
  general: ['Salary', 'Food', 'Transportation', 'Rent', 'Utilities', 'Internet and airtime']
};

function renderPersonaFocusCard() {
  const card = $('personaFocusCard');
  if (!card) return;
  const cfg = PERSONA_FOCUS_CONFIG[currentProfile] || PERSONA_FOCUS_CONFIG.general;
  if ($('personaFocusIcon')) $('personaFocusIcon').textContent = cfg.icon;
  if ($('personaFocusTitle')) $('personaFocusTitle').textContent = cfg.title;
  if ($('personaFocusBadge')) $('personaFocusBadge').textContent = cfg.badge;
  if ($('personaFocusDesc')) $('personaFocusDesc').textContent = cfg.desc;
}

function updateProfileDisplay() {
  const label = PROFILE_LABELS[currentProfile] || currentProfile;
  if ($('currentProfileLabel')) {
    $('currentProfileLabel').textContent = label;
  }
  renderPersonaFocusCard();
}

if ($('profileSelectorBtn')) {
  $('profileSelectorBtn').onclick = () => {
    const radio = document.querySelector(`input[name="prof"][value="${currentProfile}"]`);
    if (radio) radio.checked = true;
    $('profileDialog').showModal();
  };
}

if ($('changePersonaOverviewBtn')) {
  $('changePersonaOverviewBtn').onclick = () => {
    const radio = document.querySelector(`input[name="prof"][value="${currentProfile}"]`);
    if (radio) radio.checked = true;
    $('profileDialog').showModal();
  };
}

if ($('profileClose')) {
  $('profileClose').onclick = () => $('profileDialog').close();
}

if ($('saveProfileBtn')) {
  $('saveProfileBtn').onclick = async () => {
    const selected = document.querySelector('input[name="prof"]:checked')?.value || 'general';
    currentProfile = selected;
    updateProfileDisplay();
    $('profileDialog').close();

    if (session) {
      try {
        await call('/profiles/me/', {
          method: 'POST',
          body: JSON.stringify({ profile_type: selected, profiles: [selected] })
        });
      } catch (err) {
        console.warn('Profile sync notice:', err);
      }
    }
    populateCategoryDropdowns();
    render();
  };
}

/* ========================================================
   POPULATE DROPDOWNS (CATEGORIES & ACCOUNTS)
   ======================================================== */
function populateCategoryDropdowns() {
  const catFilter = $('txCatFilter');
  if (!catFilter) return;

  const currentSelection = catFilter.value;
  const categories = categoriesList.length ? categoriesList : DEFAULT_CATEGORIES;
  const preferred = PERSONA_PREFERRED_CATEGORIES[currentProfile] || [];

  const allNames = [...new Set(categories.map(c => c.name))];
  const sortedNames = allNames.sort((a, b) => {
    const aPref = preferred.indexOf(a);
    const bPref = preferred.indexOf(b);
    if (aPref !== -1 && bPref !== -1) return aPref - bPref;
    if (aPref !== -1) return -1;
    if (bPref !== -1) return 1;
    return a.localeCompare(b);
  });

  catFilter.innerHTML = '<option value="">All Categories</option>' +
    sortedNames.map(name => `<option value="${safe(name)}">${safe(name)}</option>`).join('');

  if (sortedNames.includes(currentSelection)) {
    catFilter.value = currentSelection;
  }

  // Populate cash category dropdown
  if ($('cashCategorySelect')) {
    $('cashCategorySelect').innerHTML = sortedNames.map(name => `<option value="${safe(name)}">${safe(name)}</option>`).join('');
  }
}

function populateAccountDropdowns() {
  const accFilter = $('txAccountFilter');
  const cashSelect = $('cashAccountSelect');
  const bankSelect = $('bankAccountSelect');
  const recSelect = $('reconcileAccountSelect');
  const stmtSelect = $('statementAccountSelect');

  const accOptions = accounts.map(a => `<option value="${safe(a.id)}">${safe(a.name)} (${safe(a.type)})</option>`).join('');

  if (accFilter) {
    const cur = accFilter.value;
    accFilter.innerHTML = '<option value="">All Accounts</option>' + accOptions;
    if (cur) accFilter.value = cur;
  }
  if (cashSelect) {
    const cashAccs = accounts.filter(a => a.type === 'cash' || a.type === 'business_cash');
    cashSelect.innerHTML = (cashAccs.length ? cashAccs : accounts).map(a => `<option value="${safe(a.id)}">${safe(a.name)}</option>`).join('');
  }
  if (bankSelect) {
    const bankAccs = accounts.filter(a => a.type === 'bank' || a.type === 'savings');
    bankSelect.innerHTML = (bankAccs.length ? bankAccs : accounts).map(a => `<option value="${safe(a.id)}">${safe(a.name)}</option>`).join('');
  }
  if (recSelect) {
    recSelect.innerHTML = accOptions || '<option value="">No accounts created</option>';
  }
  if (stmtSelect) {
    stmtSelect.innerHTML = accOptions || '<option value="">No accounts created</option>';
  }
}

/* ========================================================
   SHARED CALCULATION SERVICE (FRONTEND MIRROR)
   ======================================================== */
function calculateSharedSummary() {
  let totalInc = 0;
  let totalExp = 0;
  let totalRef = 0;

  const sourceCounts = { manual: 0, statement_import: 0, cash: 0, system_adjustment: 0 };
  const accBalMap = {};

  accounts.forEach(a => {
    accBalMap[a.id] = Number(a.opening_balance || 0);
  });

  let lastDate = null;
  let recentCount = 0;
  const now = new Date();
  const sevenDaysAgo = new Date(now.getTime() - 7 * 86400000).toISOString().slice(0, 10);
  const fpCounts = {};
  let incompleteCount = 0;

  tx.forEach(t => {
    const kind = t.kind || 'expense';
    const amt = Number(t.amount || 0);
    const src = t.source || 'manual';
    sourceCounts[src] = (sourceCounts[src] || 0) + 1;

    const d = t.transaction_date || '';
    if (d) {
      if (!lastDate || d > lastDate) lastDate = d;
      if (d >= sevenDaysAgo) recentCount++;
    }

    if (!t.category || !t.description) incompleteCount++;
    if (t.fingerprint) fpCounts[t.fingerprint] = (fpCounts[t.fingerprint] || 0) + 1;

    if (kind === 'income') totalInc += amt;
    else if (kind === 'expense') totalExp += amt;
    else if (kind === 'refund') totalRef += amt;
    else if (kind === 'adjustment') {
      if (amt >= 0) totalInc += amt;
      else totalExp += Math.abs(amt);
    }

    // Account balance tracking
    const fromId = t.account_id;
    const toId = t.destination_account_id;

    if (kind === 'transfer' || kind === 'savings_contribution') {
      if (fromId && fromId in accBalMap) accBalMap[fromId] -= amt;
      if (toId && toId in accBalMap) accBalMap[toId] += amt;
    } else if (kind === 'income' || kind === 'refund') {
      if (fromId && fromId in accBalMap) accBalMap[fromId] += amt;
    } else if (kind === 'expense') {
      if (fromId && fromId in accBalMap) accBalMap[fromId] -= amt;
    } else if (kind === 'adjustment') {
      if (fromId && fromId in accBalMap) accBalMap[fromId] += amt;
    }
  });

  const netExpense = Math.max(0, totalExp - totalRef);
  const netCashflow = totalInc - netExpense;

  let availableLiquid = 0;
  const liquidAccs = accounts.filter(a => !a.is_archived && ['bank', 'cash', 'business_cash'].includes(a.type));
  if (liquidAccs.length > 0) {
    availableLiquid = liquidAccs.reduce((s, a) => s + (accBalMap[a.id] || 0), 0);
  } else {
    availableLiquid = netCashflow;
  }

  const dupCount = Object.values(fpCounts).filter(c => c > 1).length;
  const pendingReviewCount = stagingImportRows.filter(r => r.status === 'pending').length;

  return {
    totalIncome: totalInc,
    totalExpense: netExpense,
    netCashflow,
    availableBalance: availableLiquid,
    accountBalances: accBalMap,
    sourceCounts,
    dataHealth: {
      lastDate,
      recentCount,
      pendingReviewCount,
      dupCount,
      incompleteCount,
      confidenceLabel: tx.length < 5 ? 'Thin recorded history' : (tx.length < 25 ? 'Moderately complete' : 'Substantial recorded history')
    }
  };
}

/* ========================================================
   RENDERING ENGINE (OVERVIEW, DATA HEALTH, ACCOUNTS)
   ======================================================== */
function getFilteredOverviewTransactions() {
  const ym = new Date().toISOString().slice(0, 7);
  const today = new Date();
  const ymPrev = new Date(today.getFullYear(), today.getMonth() - 1, 1).toISOString().slice(0, 7);

  if (overviewFilterPeriod === 'this_month') {
    return tx.filter(t => (t.transaction_date || '').startsWith(ym));
  } else if (overviewFilterPeriod === 'last_month') {
    return tx.filter(t => (t.transaction_date || '').startsWith(ymPrev));
  } else if (overviewFilterPeriod === 'custom') {
    return tx.filter(t => {
      const d = (t.transaction_date || '').slice(0, 10);
      if (overviewCustomStart && d < overviewCustomStart) return false;
      if (overviewCustomEnd && d > overviewCustomEnd) return false;
      return true;
    });
  }
  return [...tx];
}

function renderOverviewActivity() {
  const container = $('overviewMonthlyBars');
  if (!container) return;

  const monthlyData = {};
  tx.filter(t => t.status !== 'pending_review' && t.status !== 'excluded').forEach(t => {
    const ym = (t.transaction_date || '').slice(0, 7);
    if (!ym) return;
    if (!monthlyData[ym]) monthlyData[ym] = { inc: 0, exp: 0 };
    const amt = Number(t.amount || 0);
    if (t.kind === 'income') monthlyData[ym].inc += amt;
    else if (t.kind === 'expense') monthlyData[ym].exp += amt;
  });

  const sortedMonths = Object.keys(monthlyData).sort().slice(-4);
  if (sortedMonths.length === 0) {
    container.innerHTML = '<div class="empty">No recorded monthly movements yet.</div>';
    return;
  }

  container.innerHTML = sortedMonths.map(ym => {
    const d = monthlyData[ym];
    const maxVal = Math.max(d.inc, d.exp, 1);
    const incPct = Math.round((d.inc / maxVal) * 100);
    const expPct = Math.round((d.exp / maxVal) * 100);
    return `
      <div class="month-bar-row">
        <div class="month-bar-header">
          <span><b>${safe(ym)}</b></span>
          <span><span style="color:#10b981;">+${cash(d.inc)}</span> · <span style="color:#ef4444;">−${cash(d.exp)}</span></span>
        </div>
        <div class="month-bar-track" title="Income vs Expenses for ${safe(ym)}">
          <div class="month-bar-inc" style="width:${incPct}%;"></div>
          <div class="month-bar-exp" style="width:${expPct}%;"></div>
        </div>
      </div>
    `;
  }).join('');
}

function renderOverviewSpending(periodTx) {
  const container = $('overviewSpendingBreakdown');
  if (!container) return;

  const expTx = periodTx.filter(t => t.kind === 'expense' && t.status !== 'pending_review' && t.status !== 'excluded');
  const catTotals = {};
  expTx.forEach(t => {
    const c = t.category || 'Other expenses';
    catTotals[c] = (catTotals[c] || 0) + Number(t.amount || 0);
  });

  const sortedCats = Object.entries(catTotals).sort((a, b) => b[1] - a[1]).slice(0, 4);
  const totalExp = Object.values(catTotals).reduce((a, b) => a + b, 0) || 1;

  if (sortedCats.length === 0) {
    container.innerHTML = '<div class="empty">No expenses recorded for this period.</div>';
    return;
  }

  container.innerHTML = sortedCats.map(([cat, amt]) => {
    const share = Math.round((amt / totalExp) * 100);
    return `
      <div class="cat-breakdown-item">
        <div class="cat-header">
          <span>${safe(cat)}</span>
          <strong>${cash(amt)} (${share}%)</strong>
        </div>
        <div class="cat-bar"><span style="width: ${share}%;"></span></div>
      </div>
    `;
  }).join('');
}

function render() {
  const summary = calculateSharedSummary();
  const periodTx = getFilteredOverviewTransactions();

  // Overview Stats Cards with decimal rounding
  let periodInc = 0;
  let periodExp = 0;
  let periodRef = 0;

  periodTx.filter(t => t.status !== 'pending_review' && t.status !== 'excluded').forEach(t => {
    const k = t.kind || 'expense';
    const amt = Number(t.amount || 0);
    if (k === 'income') periodInc += amt;
    else if (k === 'expense') periodExp += amt;
    else if (k === 'refund') periodRef += amt;
    else if (k === 'adjustment') {
      if (amt >= 0) periodInc += amt;
      else periodExp += Math.abs(amt);
    }
  });

  const netPeriodExp = Math.max(0, periodExp - periodRef);
  const periodNetCashflow = periodInc - netPeriodExp;
  const savedTotal = goals.reduce((s, g) => s + Number(g.current_amount || 0), 0);

  // Available Liquid Balance always reflects sum of liquid accounts
  $('balance').textContent = cash(summary.availableBalance);
  $('income').textContent = cash(periodInc);
  $('expenses').textContent = cash(netPeriodExp);
  if ($('netCashflow')) $('netCashflow').textContent = cash(periodNetCashflow);
  $('saved').textContent = cash(savedTotal);

  // Update period labels
  const periodLabels = {
    this_month: 'This month (transfers excluded)',
    last_month: 'Last month (transfers excluded)',
    all_time: 'All time (transfers excluded)',
    custom: 'Custom range (transfers excluded)'
  };
  const labelText = periodLabels[overviewFilterPeriod] || 'Selected period';
  if ($('incomePeriodLabel')) $('incomePeriodLabel').textContent = labelText;
  if ($('expensePeriodLabel')) $('expensePeriodLabel').textContent = labelText;
  if ($('netCashflowLabel')) $('netCashflowLabel').textContent = `${cash(periodInc)} − ${cash(netPeriodExp)}`;

  if ($('overviewDateRangeLabel')) {
    const badgeLabels = {
      this_month: 'This Month',
      last_month: 'Last Month',
      all_time: 'All Time',
      custom: `${overviewCustomStart || 'Start'} to ${overviewCustomEnd || 'End'}`
    };
    $('overviewDateRangeLabel').textContent = badgeLabels[overviewFilterPeriod] || 'This Month';
  }

  // Render Data Health Banner
  renderDataHealth(summary);

  // Render Persona Focus Card
  renderPersonaFocusCard();

  // Render Tracking Accounts Strip
  renderAccountsGrid(summary);

  // Render Overview Activity & Monthly Spending
  renderOverviewActivity();
  renderOverviewSpending(periodTx);

  // Overview Transactions Preview
  $('transactions').className = '';
  const previewTx = periodTx.slice(0, 5);
  $('transactions').innerHTML = previewTx.map(t => {
    let sign = '−';
    let textClass = '';
    if (t.kind === 'income') {
      sign = '+';
      textClass = 'text-green';
    } else if (t.kind === 'transfer') {
      sign = '⇄';
      textClass = 'text-transfer';
    }
    const acc = accounts.find(a => a.id === t.account_id);
    const accName = acc ? acc.name.split(' ')[0] : 'Acct';

    return `
      <div class="row">
        <span><b>${safe(t.description || t.category)}</b> <small class="scope-tag ${t.scope || 'personal'}">${t.scope === 'business' ? 'Biz' : 'Personal'}</small> <small class="account-type-tag">${safe(accName)}</small><br><small>${safe(t.transaction_date || '')}</small></span>
        <strong class="${textClass}">${sign}${cash(t.amount)}</strong>
      </div>
    `;
  }).join('') || '<div class="empty">No recorded transactions for this period.</div>';

  // Overview Budgets Preview
  $('budgets').className = '';
  $('budgets').innerHTML = bud.slice(0, 4).map(b => `
    <div class="row">
      <span>${safe(b.category)}</span>
      <b>${cash(b.amount)}</b>
    </div>
  `).join('') || '<div class="empty">No budgets yet.</div>';

  // Overview Goals Preview
  $('goals').className = 'goal-grid';
  $('goals').innerHTML = goals.slice(0, 3).map(g => {
    const p = Math.min(100, Math.round((100 * Number(g.current_amount || 0)) / Number(g.target_amount || 1)));
    return `
      <div class="goal">
        <strong>${safe(g.name)}</strong>
        <p>${cash(g.current_amount)} of ${cash(g.target_amount)} (${p}%)</p>
        <div class="bar"><span style="width:${p}%"></span></div>
      </div>
    `;
  }).join('') || '<div class="empty">Create a goal to start tracking progress.</div>';

  // Render individual views
  renderIncomeSourcesGrid();
  populateIncomeSourceDropdowns();
  renderTransactionsList();
  renderBudgetsList();
  renderBillsList();
  renderEmergencyFund();
  renderAjoList();
  renderGoalsList();
  renderChallengesList();
  renderReports();
  renderEducation();
  renderHealthScore();
  updateAffordabilityFormDefaults();
}

/* --- Render Data Health & Completeness Banner --- */
function renderDataHealth(summary) {
  if (!$('dataHealthStrip')) return;
  const dh = summary.dataHealth;
  const sc = summary.sourceCounts;

  $('healthConfidenceLabel').textContent = dh.confidenceLabel;
  $('healthSourceSummary').textContent = `Sources: ${sc.manual || 0} manual · ${sc.cash || 0} cash entries · ${sc.statement_import || 0} statement imported · ${sc.system_adjustment || 0} adjustments.`;
  $('healthLastTxDate').textContent = dh.lastDate || 'None recorded';

  const stBadge = $('storageModeBadge');
  if (stBadge) {
    call('/storage-status/').then(st => {
      if (st.fallback_active) {
        stBadge.textContent = '⚡ SQLite Local Fallback';
        stBadge.title = `Cloud sync pending. Reason: ${st.last_fallback_reason || 'Tables not yet migrated'}. Apply supabase/schema.sql in Supabase SQL editor.`;
        stBadge.style.color = '#b45309';
        stBadge.style.background = '#fef3c7';
      } else {
        stBadge.textContent = '☁️ Supabase Cloud Active';
        stBadge.title = 'Records persist directly in Supabase Cloud PostgreSQL';
        stBadge.style.color = '#047857';
        stBadge.style.background = '#d1fae5';
      }
    }).catch(() => {
      stBadge.textContent = 'Storage: Active';
    });
  }

  const revBadge = $('healthReviewBadge');
  if (revBadge) {
    if (dh.pendingReviewCount > 0) {
      revBadge.textContent = `${dh.pendingReviewCount} Awaiting Review`;
      revBadge.classList.remove('hidden');
      revBadge.onclick = () => openStatementReviewModal();
    } else {
      revBadge.classList.add('hidden');
    }
  }

  const dupBadge = $('healthDuplicatesBadge');
  if (dupBadge) {
    if (dh.dupCount > 0) {
      dupBadge.textContent = `${dh.dupCount} Duplicates Flagged`;
      dupBadge.classList.remove('hidden');
    } else {
      dupBadge.classList.add('hidden');
    }
  }

  if ($('thinDataBanner')) {
    $('thinDataBanner').classList.toggle('hidden', tx.length >= 5);
  }
}

/* --- Overview Period Filter Controls --- */
if ($('overviewPeriodSelect')) {
  $('overviewPeriodSelect').onchange = e => {
    overviewFilterPeriod = e.target.value;
    if ($('overviewCustomRange')) {
      $('overviewCustomRange').classList.toggle('hidden', overviewFilterPeriod !== 'custom');
    }
    if (overviewFilterPeriod !== 'custom') {
      render();
    }
  };
}

if ($('applyOverviewDateBtn')) {
  $('applyOverviewDateBtn').onclick = () => {
    overviewCustomStart = $('overviewStartDate') ? $('overviewStartDate').value : '';
    overviewCustomEnd = $('overviewEndDate') ? $('overviewEndDate').value : '';
    render();
  };
}

/* --- Render Tracking Accounts Strip --- */
function renderAccountsGrid(summary) {
  const grid = $('accountsGrid');
  if (!grid) return;

  if (!accounts.length) {
    grid.innerHTML = '<div class="empty">No tracking accounts created yet. Click "+ Add Account" to set up your primary bank account or cash wallet.</div>';
    return;
  }

  grid.innerHTML = accounts.map(a => {
    const curBal = summary.accountBalances[a.id] !== undefined ? summary.accountBalances[a.id] : Number(a.opening_balance || 0);
    return `
      <div class="account-card" data-id="${safe(a.id)}">
        <div class="account-card-top">
          <h4>${safe(a.name)}</h4>
          <span class="account-type-tag ${safe(a.type)}">${safe(a.type)}</span>
        </div>
        <div class="account-card-balance">${cash(curBal)}</div>
        <div class="account-card-footer">
          <span>Opening: ${cash(a.opening_balance)}</span>
          <button type="button" class="link rec-acc-btn" data-id="${safe(a.id)}">Reconcile ⚖️</button>
        </div>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.rec-acc-btn').forEach(btn => {
    btn.onclick = () => openReconcileModal(btn.dataset.id);
  });
}

/* ========================================================
   TRACKING ACCOUNTS MANAGEMENT MODAL
   ======================================================== */
function openAddAccountModal() {
  $('accName').value = '';
  $('accType').value = 'bank';
  $('accOpeningBalance').value = '0';
  $('accountMessage').textContent = '';
  $('accountDialog').showModal();
}

if ($('openAddAccountBtn')) $('openAddAccountBtn').onclick = openAddAccountModal;
if ($('accountClose')) $('accountClose').onclick = () => $('accountDialog').close();

if ($('accountForm')) {
  $('accountForm').onsubmit = async e => {
    e.preventDefault();
    const name = $('accName').value.trim();
    const type = $('accType').value;
    const opening_balance = Number($('accOpeningBalance').value) || 0;

    if (!name) return;

    const res = await call('/accounts/', {
      method: 'POST',
      body: JSON.stringify({ name, type, opening_balance })
    });
    accounts.push(res);

    populateAccountDropdowns();
    $('accountDialog').close();
    render();
  };
}

/* ========================================================
   CASH QUICK ENTRY FLOW (PHASE 3B)
   ======================================================== */
function openCashModal() {
  populateAccountDropdowns();
  populateCategoryDropdowns();
  $('cashDate').value = new Date().toISOString().slice(0, 10);
  $('cashAmount').value = '';
  $('cashDescription').value = '';
  const msgEl = $('cashMessage');
  if (msgEl) {
    msgEl.textContent = '';
    msgEl.className = 'auth-message';
  }
  const saveBtn = $('saveCashBtn');
  if (saveBtn) {
    saveBtn.disabled = false;
    saveBtn.textContent = 'Save Cash Entry →';
  }
  updateCashFormFields();
  $('cashDialog').showModal();
}

function updateCashFormFields() {
  const act = $('cashAction').value;
  const isTransfer = act === 'deposited_to_bank' || act === 'withdrawn_from_bank' || act === 'moved_between_accounts';
  const isKept = act === 'cash_kept';

  const cashLabel = $('cashAccountLabel');
  const bankLabel = $('bankAccountLabel');
  const catLabel = $('cashCategoryLabel');
  const descLabel = $('cashDescLabel');

  if (bankLabel) bankLabel.classList.toggle('hidden', !isTransfer);
  if (catLabel) catLabel.classList.toggle('hidden', isTransfer || isKept);
  if (descLabel) descLabel.classList.toggle('hidden', isKept);

  if (cashLabel && cashLabel.childNodes[0]) {
    if (act === 'withdrawn_from_bank') {
      cashLabel.childNodes[0].nodeValue = 'To Cash Wallet ';
    } else if (act === 'deposited_to_bank') {
      cashLabel.childNodes[0].nodeValue = 'From Cash Wallet ';
    } else if (act === 'moved_between_accounts') {
      cashLabel.childNodes[0].nodeValue = 'From Account ';
    } else {
      cashLabel.childNodes[0].nodeValue = 'Cash Account ';
    }
  }

  if (bankLabel && bankLabel.childNodes[0]) {
    if (act === 'withdrawn_from_bank') {
      bankLabel.childNodes[0].nodeValue = 'Withdraw From (Bank Account) ';
    } else if (act === 'deposited_to_bank') {
      bankLabel.childNodes[0].nodeValue = 'Deposit To (Bank Account) ';
    } else if (act === 'moved_between_accounts') {
      bankLabel.childNodes[0].nodeValue = 'To Account ';
    } else {
      bankLabel.childNodes[0].nodeValue = 'Bank Account ';
    }
  }
}

if ($('cashAction')) $('cashAction').onchange = updateCashFormFields;
if ($('openCashBtn')) $('openCashBtn').onclick = openCashModal;
if ($('openCashQuickBtn')) $('openCashQuickBtn').onclick = openCashModal;
if ($('cashClose')) $('cashClose').onclick = () => $('cashDialog').close();

if ($('cashForm')) {
  $('cashForm').onsubmit = async e => {
    e.preventDefault();
    const action = $('cashAction').value;
    const rawAmt = $('cashAmount').value;
    const msgEl = $('cashMessage');
    if (msgEl) {
      msgEl.textContent = '';
      msgEl.className = 'auth-message';
    }

    if (rawAmt === '' || rawAmt === null || rawAmt === undefined) {
      if (msgEl) {
        msgEl.textContent = 'Please enter an amount.';
        msgEl.className = 'auth-message error';
      }
      return;
    }

    const amount = Number(rawAmt);
    if (isNaN(amount)) {
      if (msgEl) {
        msgEl.textContent = 'Please enter a valid numeric amount.';
        msgEl.className = 'auth-message error';
      }
      return;
    }

    if (action === 'cash_kept') {
      if (amount < 0) {
        if (msgEl) {
          msgEl.textContent = 'Cash balance cannot be negative.';
          msgEl.className = 'auth-message error';
        }
        return;
      }
    } else {
      if (amount <= 0) {
        if (msgEl) {
          msgEl.textContent = 'Please enter an amount greater than zero.';
          msgEl.className = 'auth-message error';
        }
        return;
      }
    }

    const cashAccId = $('cashAccountSelect').value;
    const bankAccId = $('bankAccountSelect').value;
    const isTransfer = action === 'deposited_to_bank' || action === 'withdrawn_from_bank' || action === 'moved_between_accounts';

    if (!cashAccId) {
      if (msgEl) {
        msgEl.textContent = 'Please select a cash account.';
        msgEl.className = 'auth-message error';
      }
      return;
    }

    if (isTransfer) {
      if (!bankAccId) {
        if (msgEl) {
          msgEl.textContent = 'Please select both source and destination accounts.';
          msgEl.className = 'auth-message error';
        }
        return;
      }
      if (cashAccId === bankAccId) {
        if (msgEl) {
          msgEl.textContent = 'Source and destination accounts must be different.';
          msgEl.className = 'auth-message error';
        }
        return;
      }
    }

    const category = $('cashCategorySelect').value || 'Cash';
    const description = $('cashDescription').value || 'Cash Movement';
    const dateVal = $('cashDate').value || new Date().toISOString().slice(0, 10);

    const saveBtn = $('saveCashBtn');
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = 'Saving…';
    }

    try {
      await call('/cash/', {
        method: 'POST',
        body: JSON.stringify({
          action,
          amount,
          cash_account_id: cashAccId,
          bank_account_id: bankAccId,
          category,
          description,
          transaction_date: dateVal
        })
      });
      [tx, accounts] = await Promise.all([call('/transactions/'), call('/accounts/')]);

      $('cashDialog').close();
      render();
    } catch (err) {
      if (msgEl) {
        msgEl.textContent = err.message || 'Error saving cash entry.';
        msgEl.className = 'auth-message error';
      }
    } finally {
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = 'Save Cash Entry →';
      }
    }
  };
}

/* ========================================================
   ACCOUNT RECONCILIATION FLOW (PHASE 3B)
   ======================================================== */
function openReconcileModal(accountId = null) {
  populateAccountDropdowns();
  if (accountId && $('reconcileAccountSelect')) {
    $('reconcileAccountSelect').value = accountId;
  }
  $('reconcileDate').value = new Date().toISOString().slice(0, 10);
  $('reconcileStmtBalance').value = '';
  $('reconcileResultBox').classList.add('hidden');
  $('reconcileSubmitBtn').classList.add('hidden');
  $('reconcileMessage').textContent = '';
  $('reconcileDialog').showModal();
}

if ($('openReconcileBtn')) $('openReconcileBtn').onclick = () => openReconcileModal();
if ($('openReconcileQuickBtn')) $('openReconcileQuickBtn').onclick = () => openReconcileModal();
if ($('reconcileClose')) $('reconcileClose').onclick = () => $('reconcileDialog').close();

if ($('runReconcileCheckBtn')) {
  $('runReconcileCheckBtn').onclick = () => {
    const accId = $('reconcileAccountSelect').value;
    const stmtBal = Number($('reconcileStmtBalance').value);
    const stmtDate = $('reconcileDate').value || new Date().toISOString().slice(0, 10);

    const acc = accounts.find(a => a.id === accId);
    if (!acc) return;

    // Calculate recorded balance as of stmtDate
    const summary = calculateSharedSummary();
    const curBal = summary.accountBalances[accId] !== undefined ? summary.accountBalances[accId] : Number(acc.opening_balance || 0);
    const diff = stmtBal - curBal;

    $('recRecordedBal').textContent = cash(curBal);
    $('recStatementBal').textContent = cash(stmtBal);
    $('recDifference').textContent = cash(diff);

    if (Math.abs(diff) < 0.01) {
      $('reconcileVerdictMsg').innerHTML = '✅ <b>Perfect match!</b> Your recorded ledger balances exactly with your statement.';
      $('reconcileAdjustmentOption').classList.add('hidden');
    } else {
      $('reconcileVerdictMsg').innerHTML = `⚠️ <b>Discrepancy of ${cash(Math.abs(diff))}.</b> Your statement differs from what you recorded.`;
      $('reconcileAdjustmentOption').classList.remove('hidden');
    }

    $('reconcileResultBox').classList.remove('hidden');
    $('reconcileSubmitBtn').classList.remove('hidden');
  };
}

if ($('reconcileForm')) {
  $('reconcileForm').onsubmit = async e => {
    e.preventDefault();
    const accId = $('reconcileAccountSelect').value;
    const stmtBal = Number($('reconcileStmtBalance').value);
    const stmtDate = $('reconcileDate').value;
    const createAdj = $('reconcileCreateAdj').checked;

    if (createAdj) {
      const summary = calculateSharedSummary();
      const curBal = summary.accountBalances[accId] || 0;
      const diff = stmtBal - curBal;

      if (Math.abs(diff) > 0.01) {
        await call(`/accounts/${accId}/reconcile/`, {
          method: 'POST',
          body: JSON.stringify({ statement_balance: stmtBal, statement_date: stmtDate, create_adjustment: true })
        });
        tx = await call('/transactions/');
      }
    }

    $('reconcileDialog').close();
    render();
  };
}

/* ========================================================
   BANK STATEMENT IMPORT FLOW (PHASE 9B)
   ======================================================== */
let lastUploadedStatementFile = null;
let activeStatementMeta = null;

function openStatementUploadModal() {
  populateAccountDropdowns();
  $('statementUploadForm').classList.remove('hidden');
  if ($('statementMappingSection')) $('statementMappingSection').classList.add('hidden');
  $('statementReviewSection').classList.add('hidden');
  const msgEl = $('statementUploadMessage');
  if (msgEl) {
    msgEl.textContent = '';
    msgEl.className = 'auth-message';
  }
  const fileInput = $('statementFileInput');
  if (fileInput) fileInput.value = '';
  lastUploadedStatementFile = null;
  activeStatementMeta = null;
  const btn = $('statementUploadBtn');
  if (btn) {
    btn.disabled = false;
    btn.textContent = 'Upload & Extract Transactions →';
  }
  $('statementImportDialog').showModal();
}

function openStatementReviewModal() {
  $('statementUploadForm').classList.add('hidden');
  if ($('statementMappingSection')) $('statementMappingSection').classList.add('hidden');
  renderStatementReviewTable();
  $('statementReviewSection').classList.remove('hidden');
  $('statementImportDialog').showModal();
}

function openStatementMappingModal(headers) {
  $('statementUploadForm').classList.add('hidden');
  $('statementReviewSection').classList.add('hidden');
  if ($('statementMappingSection')) {
    const opts = ['<option value="">-- None / Select --</option>']
      .concat((headers || []).map(h => `<option value="${safe(h)}">${safe(h)}</option>`))
      .join('');

    ['mapColDate', 'mapColDesc', 'mapColAmount', 'mapColDebit', 'mapColCredit', 'mapColBalance'].forEach(id => {
      const el = $(id);
      if (el) {
        el.innerHTML = opts;
      }
    });

    // Auto-select best matches if header names are recognizable
    (headers || []).forEach(h => {
      const hl = h.toLowerCase();
      if (hl.includes('date') && $('mapColDate') && !$('mapColDate').value) $('mapColDate').value = h;
      else if ((hl.includes('desc') || hl.includes('narr') || hl.includes('detail') || hl.includes('item') || hl.includes('particular')) && $('mapColDesc') && !$('mapColDesc').value) $('mapColDesc').value = h;
      else if (hl.includes('amount') && $('mapColAmount') && !$('mapColAmount').value) $('mapColAmount').value = h;
      else if ((hl.includes('debit') || hl.includes('out') || hl.includes('dr')) && $('mapColDebit') && !$('mapColDebit').value) $('mapColDebit').value = h;
      else if ((hl.includes('credit') || hl.includes('in') || hl.includes('cr')) && $('mapColCredit') && !$('mapColCredit').value) $('mapColCredit').value = h;
      else if ((hl.includes('bal') || hl.includes('total')) && $('mapColBalance') && !$('mapColBalance').value) $('mapColBalance').value = h;
    });

    const mapMsg = $('statementMappingMessage');
    if (mapMsg) {
      mapMsg.textContent = 'Columns detected: ' + (headers || []).join(', ');
      mapMsg.className = 'auth-message';
    }

    $('statementMappingSection').classList.remove('hidden');
  }
}

if ($('openStatementImportBtn')) $('openStatementImportBtn').onclick = openStatementUploadModal;
if ($('openStatementUploadBtn')) $('openStatementUploadBtn').onclick = openStatementUploadModal;
if ($('statementClose')) $('statementClose').onclick = () => $('statementImportDialog').close();

if ($('cancelMappingBtn')) {
  $('cancelMappingBtn').onclick = () => {
    if ($('statementMappingSection')) $('statementMappingSection').classList.add('hidden');
    $('statementUploadForm').classList.remove('hidden');
  };
}

if ($('cancelImportBtn')) {
  $('cancelImportBtn').onclick = async () => {
    if (confirm('Cancel and discard this statement import?')) {
      try {
        if (activeBatchId && !activeBatchId.startsWith('batch-')) {
          await call(`/statements/batches/${activeBatchId}/cancel/`, { method: 'POST' });
        }
      } catch (e) {
        console.warn('Batch cancel error:', e);
      }
      activeBatchId = null;
      stagingImportRows = [];
      activeStatementMeta = null;
      $('statementImportDialog').close();
    }
  };
}

if ($('deleteImportBatchBtn')) {
  $('deleteImportBatchBtn').onclick = async () => {
    if (!activeBatchId) return;
    const alsoDeleteTxs = confirm("Delete this import batch?\n\nPress OK to ALSO delete any transactions created by this batch from your records.\nPress Cancel to delete only the batch record.");
    try {
      await call(`/statements/batches/${activeBatchId}/?delete_transactions=${alsoDeleteTxs}`, { method: 'DELETE' });
      alert('Import batch deleted successfully.');
      activeBatchId = null;
      stagingImportRows = [];
      activeStatementMeta = null;
      $('statementImportDialog').close();
      load();
    } catch (err) {
      alert(err.message || 'Failed to delete batch.');
    }
  };
}

if ($('replaceImportBatchBtn')) {
  $('replaceImportBatchBtn').onclick = async () => {
    if (!activeBatchId) return;
    if (!confirm("Replace this batch?\n\nThis will remove previous transactions created by this statement so you can perform a clean re-import.")) return;
    try {
      await call(`/statements/batches/${activeBatchId}/replace/`, { method: 'POST' });
      alert('Previous batch cleared. You can now re-upload the statement.');
      activeBatchId = null;
      stagingImportRows = [];
      activeStatementMeta = null;
      openStatementUploadModal();
    } catch (err) {
      alert(err.message || 'Failed to replace batch.');
    }
  };
}

let statementActiveTab = 'all';
let statementSearchQuery = '';
let statementStatusFilterVal = 'all';

function formatLagosDate(dateStr, timeStr) {
  if (!dateStr) return '';
  try {
    const parts = dateStr.slice(0, 10).split('-');
    if (parts.length === 3) {
      const [y, m, d] = parts;
      const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
      const mName = months[parseInt(m, 10) - 1] || m;
      const t = timeStr ? ` ${timeStr.slice(0, 5)}` : '';
      return `${parseInt(d, 10)} ${mName} ${y}${t}`;
    }
  } catch (e) {}
  return dateStr;
}

function cleanDescriptionPattern(desc) {
  if (!desc) return '';
  return desc
    .toLowerCase()
    .replace(/\b\d{10,}\b/g, '')
    .replace(/\b(080|081|090|070)\d{8}\b/g, '')
    .replace(/\b20\d{2}[-/]\d{2}[-/]\d{2}\b/g, '')
    .replace(/[^a-z0-9\s]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

window.setStatementTab = function(tabName) {
  statementActiveTab = tabName;
  renderStatementReviewTable();
};

window.unpairTransferGroup = function(groupId) {
  if (!groupId) return;
  stagingImportRows.forEach(r => {
    if (r.transfer_group_id === groupId) {
      r.transfer_paired = false;
      r.suggested_kind = r.direction === 'credit' ? 'income' : 'expense';
      r.kind = r.suggested_kind;
      r.type_label = r.suggested_kind;
      r.review_reason = 'Manually unpaired by user';
    }
  });
  renderStatementReviewTable();
};

window.applyRuleToSimilar = function(pattern, newCat) {
  let count = 0;
  stagingImportRows.forEach(r => {
    if (cleanDescriptionPattern(r.description) === pattern) {
      r.category = newCat;
      r.suggested_category = newCat;
      count++;
    }
  });
  const toast = $('ruleMemoryToast');
  if (toast) toast.style.display = 'none';
  renderStatementReviewTable();
};

window.handleCategoryChange = function(origIdx, newCat) {
  if (!stagingImportRows || !stagingImportRows[origIdx]) return;
  stagingImportRows[origIdx].category = newCat;
  stagingImportRows[origIdx].suggested_category = newCat;
  const desc = stagingImportRows[origIdx].description || '';
  const pat = cleanDescriptionPattern(desc);
  if (pat && pat.length >= 3 && newCat !== 'Needs review') {
    const matching = stagingImportRows.filter((r, idx) => idx !== origIdx && cleanDescriptionPattern(r.description) === pat && (r.category || r.suggested_category) !== newCat);
    if (matching.length > 0) {
      const toast = $('ruleMemoryToast');
      if (toast) {
        toast.style.display = 'flex';
        toast.innerHTML = `
          <span>💡 <b>Pattern Rule:</b> Found <b>${matching.length}</b> other transaction(s) matching "${safe(pat)}". Apply category <b>${safe(newCat)}</b> to all?</span>
          <div style="display:flex;gap:6px;">
            <button type="button" class="tiny-btn" style="background:#3730a3;color:#fff;border-radius:4px;padding:3px 8px;cursor:pointer;" onclick="applyRuleToSimilar('${safe(pat)}', '${safe(newCat)}')">Apply to All (${matching.length})</button>
            <button type="button" class="tiny-btn" style="background:#f1f5f9;border-radius:4px;padding:3px 8px;cursor:pointer;" onclick="$('ruleMemoryToast').style.display='none'">Dismiss</button>
          </div>
        `;
      }
    }
  }
};

window.toggleOwnAccountTransfer = function(idx) {
  if (!stagingImportRows || !stagingImportRows[idx]) return;
  const row = stagingImportRows[idx];
  if (row.suggested_kind === 'transfer' || row.kind === 'transfer') {
    row.kind = row.direction === 'expense' ? 'expense' : 'income';
    row.suggested_kind = row.kind;
    row.type_label = row.kind;
  } else {
    row.kind = 'transfer';
    row.suggested_kind = 'transfer';
    row.type_label = 'internal transfer';
    row.suggested_category = 'Savings & Vault Transfers';
    row.category = 'Savings & Vault Transfers';
  }
  row.possibly_own_account = false;
  row.status = 'approved';
  renderStatementReviewTable();
};

window.resolveDuplicateRow = function(idx, action) {
  if (!stagingImportRows || !stagingImportRows[idx]) return;
  stagingImportRows[idx].duplicate_action = action;
  if (action === 'skip') {
    stagingImportRows[idx].status = 'excluded';
  } else {
    stagingImportRows[idx].status = action === 'keep_both' ? 'approved' : 'replace';
  }
  renderStatementReviewTable();
};

function renderStatementReviewTable() {
  const tbody = $('statementReviewTbody');
  if (!tbody) return;

  if (!stagingImportRows || stagingImportRows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty" style="padding:40px 10px;text-align:center;color:var(--muted);">No transactions currently staged for review. Please upload a bank statement.</td></tr>`;
    $('reviewCount').textContent = '0';
    if ($('reviewSummaryPill')) $('reviewSummaryPill').textContent = 'Selected: 0 rows';
    return;
  }

  $('reviewCount').textContent = stagingImportRows.length;

  // Render Reconciliation Banner metrics if available
  if (activeStatementMeta) {
    const instEl = $('detectedInstitutionBadge');
    if (instEl) instEl.textContent = activeStatementMeta.institution_detected || 'Auto-Detected Bank';
    const currEl = $('detectedCurrencyBadge');
    if (currEl) currEl.textContent = activeStatementMeta.currency_detected || 'NGN';

    const recon = activeStatementMeta.reconciliation || {};
    const statusEl = $('reconciliationStatusBadge');
    if (statusEl) {
      if (recon.status === 'reconciled') {
        statusEl.textContent = '✔ Fully Reconciled';
        statusEl.style.background = '#dcfce7';
        statusEl.style.color = '#166534';
      } else if (recon.status === 'reconciled_with_explained_differences') {
        statusEl.textContent = '⚡ Balanced with Tolerances';
        statusEl.style.background = '#fef3c7';
        statusEl.style.color = '#92400e';
      } else if (recon.status === 'unreconciled') {
        statusEl.textContent = '⚠️ Balance Discrepancy';
        statusEl.style.background = '#fee2e2';
        statusEl.style.color = '#991b1b';
      } else {
        statusEl.textContent = 'ℹ️ Reconciled by Inflows/Outflows';
        statusEl.style.background = '#f1f5f9';
        statusEl.style.color = '#334155';
      }
    }

    if ($('reconOpeningVal')) $('reconOpeningVal').textContent = cash(recon.opening_balance || 0);
    if ($('reconCreditsVal')) $('reconCreditsVal').textContent = cash(recon.total_credits || 0);
    if ($('reconDebitsVal')) $('reconDebitsVal').textContent = cash(recon.total_debits || 0);
    if ($('reconClosingVal')) $('reconClosingVal').textContent = cash(recon.calculated_closing_balance || 0);

    const discWrap = $('reconDiscrepancyValWrapper');
    if (discWrap) {
      if (recon.discrepancy && Math.abs(recon.discrepancy) > 0.05) {
        discWrap.style.display = 'inline';
        if ($('reconDiscrepancyVal')) $('reconDiscrepancyVal').textContent = cash(recon.discrepancy);
      } else {
        discWrap.style.display = 'none';
      }
    }

    // Phase F4 & F7: Per-Account Mapping & Reconciliation Sections
    const mapContainer = $('perAccountMappingContainer');
    const alertEl = $('reconDiscrepancyBlockAlert');
    const approveBtn = $('approveImportBtn');

    if (activeStatementMeta.detected_accounts && activeStatementMeta.detected_accounts.length > 0) {
      if (mapContainer) {
        mapContainer.style.display = 'flex';
        mapContainer.innerHTML = activeStatementMeta.detected_accounts.map(acc => {
          const isRec = acc.reconciled;
          const statusBadge = isRec
            ? `<span class="health-kpi-pill" style="background:#dcfce7;color:#166534;font-weight:700;">✔ Reconciled (Diff: ₦0.00)</span>`
            : `<span class="health-kpi-pill" style="background:#fee2e2;color:#991b1b;font-weight:700;">⚠️ Discrepancy (${cash(acc.discrepancy)})</span>`;

          const accOptions = (accounts || []).map(a => `<option value="${safe(a.id)}">${safe(a.name)} (${cash(a.balance || 0)})</option>`).join('');

          return `
            <div class="account-reconcile-card" style="padding:10px 14px;background:#ffffff;border:1px solid #cbd5e1;border-radius:8px;font-size:12px;">
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:6px;">
                <div style="display:flex;align-items:center;gap:6px;">
                  <span style="font-weight:700;color:#0f172a;font-size:13px;">${safe(acc.name)}</span>
                  ${statusBadge}
                  <span style="color:#64748b;font-size:11px;">(${acc.row_count} rows: ${acc.debit_count} debits, ${acc.credit_count} credits)</span>
                </div>
                <div style="display:flex;align-items:center;gap:6px;">
                  <label style="font-weight:600;font-size:11px;color:#334155;">Map to Account:</label>
                  <select class="stg-account-map" data-section="${safe(acc.section)}" style="font-size:12px;padding:3px 8px;border-radius:6px;border:1px solid #cbd5e1;">
                    <option value="create_new">+ Create New Account ("${safe(acc.name)}")</option>
                    ${accOptions}
                  </select>
                </div>
              </div>
              <div style="display:flex;gap:14px;flex-wrap:wrap;color:#475569;font-size:11px;background:#f8fafc;padding:6px 10px;border-radius:6px;">
                <span>Opening: <b>${cash(acc.opening_balance)}</b></span>
                <span>Debits (${acc.debit_count}): <b style="color:var(--danger);">${cash(acc.total_debits)}</b></span>
                <span>Credits (${acc.credit_count}): <b style="color:var(--success);">${cash(acc.total_credits)}</b></span>
                <span>Calculated Closing: <b>${cash(acc.calculated_closing_balance)}</b></span>
                ${acc.stated_closing_balance !== null && acc.stated_closing_balance !== undefined ? `<span>Stated Closing: <b>${cash(acc.stated_closing_balance)}</b></span>` : ''}
                ${Math.abs(acc.discrepancy) > 0.02 ? `<span style="color:#b91c1c;font-weight:700;">Diff: ${cash(acc.discrepancy)}</span>` : ''}
              </div>
              ${acc.errors && acc.errors.length > 0 ? `<div style="margin-top:6px;color:#b91c1c;font-size:10px;">${acc.errors.map(e => `<div>⚠️ ${safe(e)}</div>`).join('')}</div>` : ''}
            </div>
          `;
        }).join('');
      }

      // Phase F7: Render Account Tabs
      const tabsContainer = $('statementAccountTabs');
      if (tabsContainer && activeStatementMeta.detected_accounts.length > 1) {
        tabsContainer.style.display = 'flex';
        let tabHtml = `<button type="button" class="tab-btn small ${statementActiveTab === 'all' ? 'active' : ''}" style="padding:4px 10px;font-size:11px;cursor:pointer;" onclick="setStatementTab('all')">All Accounts (${stagingImportRows.length})</button>`;
        activeStatementMeta.detected_accounts.forEach(acc => {
          const accRowsCount = stagingImportRows.filter(r => (r.account_section || '').toLowerCase() === acc.section.toLowerCase()).length;
          const isAct = statementActiveTab.toLowerCase() === acc.section.toLowerCase();
          tabHtml += `<button type="button" class="tab-btn small ${isAct ? 'active' : ''}" style="padding:4px 10px;font-size:11px;cursor:pointer;" onclick="setStatementTab('${safe(acc.section)}')">${safe(acc.name)} (${accRowsCount})</button>`;
        });
        tabsContainer.innerHTML = tabHtml;
      } else if (tabsContainer) {
        tabsContainer.style.display = 'none';
      }

      const allReconciled = activeStatementMeta.reconciliation ? activeStatementMeta.reconciliation.all_reconciled : true;
      if (!allReconciled) {
        if (alertEl) alertEl.style.display = 'block';
        const ackBox = $('acknowledgeDiscrepancyCheckbox');
        if (ackBox && approveBtn) {
          approveBtn.disabled = !ackBox.checked;
          ackBox.onchange = () => {
            approveBtn.disabled = !ackBox.checked;
          };
        }
      } else {
        if (alertEl) alertEl.style.display = 'none';
        if (approveBtn) approveBtn.disabled = false;
      }
    } else {
      if (mapContainer) mapContainer.style.display = 'none';
      if (alertEl) alertEl.style.display = 'none';
      if (approveBtn) approveBtn.disabled = false;
    }
  }

  // Populate Bulk Category Select if empty
  const bulkCatSelect = $('bulkCategorySelect');
  if (bulkCatSelect && bulkCatSelect.children.length <= 1) {
    (categoriesList || DEFAULT_CATEGORIES).forEach(c => {
      const name = typeof c === 'string' ? c : c.name;
      const opt = document.createElement('option');
      opt.value = name;
      opt.textContent = name;
      bulkCatSelect.appendChild(opt);
    });
  }

  // Phase F7: Filter visible rows by account tab, search query, and status
  let visibleRows = stagingImportRows.map((r, idx) => ({ ...r, origIdx: idx }));
  if (statementActiveTab !== 'all') {
    visibleRows = visibleRows.filter(r => (r.account_section || '').toLowerCase() === statementActiveTab.toLowerCase());
  }
  if (statementSearchQuery) {
    const q = statementSearchQuery.toLowerCase();
    visibleRows = visibleRows.filter(r =>
      (r.description || '').toLowerCase().includes(q) ||
      (r.source_reference || '').toLowerCase().includes(q) ||
      (r.counterparty || '').toLowerCase().includes(q)
    );
  }
  if (statementStatusFilterVal === 'needs_review') {
    visibleRows = visibleRows.filter(r => r.classification_confidence === 'low' || r.type_label === 'needs_review' || r.status === 'needs_review');
  } else if (statementStatusFilterVal === 'flagged') {
    visibleRows = visibleRows.filter(r => r.balance_verified === false || r.is_duplicate || r.transfer_paired === false);
  } else if (statementStatusFilterVal === 'transfers') {
    visibleRows = visibleRows.filter(r => r.transfer_paired || r.suggested_kind === 'transfer' || r.kind === 'transfer');
  } else if (statementStatusFilterVal === 'income') {
    visibleRows = visibleRows.filter(r => r.direction === 'credit' && !r.transfer_paired);
  } else if (statementStatusFilterVal === 'expense') {
    visibleRows = visibleRows.filter(r => r.direction === 'debit' && !r.transfer_paired);
  }

  if (visibleRows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty" style="padding:30px 10px;text-align:center;color:var(--muted);">No transactions match your current search or status filter.</td></tr>`;
    updateReviewSummary();
    return;
  }

  tbody.innerHTML = visibleRows.map(r => {
    const idx = r.origIdx;
    const conf = r.classification_confidence || 'medium';
    let confBadge = `<span class="health-kpi-pill" style="font-size:10px;padding:2px 6px;background:#e0f2fe;color:#0369a1;" title="${safe(r.classification_reason || 'Medium confidence')}">Med</span>`;
    if (conf === 'high') {
      confBadge = `<span class="health-kpi-pill" style="font-size:10px;padding:2px 6px;background:#dcfce7;color:#166534;" title="${safe(r.classification_reason || 'High confidence')}">High</span>`;
    } else if (conf === 'low') {
      confBadge = `<span class="health-kpi-pill" style="font-size:10px;padding:2px 6px;background:#fee2e2;color:#991b1b;font-weight:700;" title="${safe(r.classification_reason || 'Low confidence: review suggested')}">Low ❓</span>`;
    }

    const isChecked = r.duplicate_action === 'keep_both' || r.duplicate_action === 'replace'
      ? true
      : (r.is_duplicate || r.balance_verified === false || r.status === 'needs_review' || r.possibly_own_account || r.transfer_paired === false ? false : true);

    const formattedDate = formatLagosDate(r.transaction_date, r.transaction_time);

    return `
    <tr class="${r.is_duplicate ? 'duplicate-row' : ''}" data-idx="${idx}">
      <td><input type="checkbox" class="stg-row-check" data-idx="${idx}" ${isChecked ? 'checked' : ''} /></td>
      <td>
        <input type="date" class="stg-date" data-idx="${idx}" value="${safe(r.transaction_date)}" style="display:none;" />
        <span style="font-size:11px;font-weight:600;color:#1e293b;">${safe(formattedDate)}</span>
        ${r.account_section ? `<br><small style="color:#64748b;font-size:9px;">${safe(r.account_section)}</small>` : ''}
      </td>
      <td>
        <input type="text" class="stg-desc" data-idx="${idx}" value="${safe(r.description)}" style="width:100%;font-size:12px;padding:3px 6px;border:1px solid #cbd5e1;border-radius:4px;" />
        <div style="margin-top:2px;display:flex;gap:6px;flex-wrap:wrap;color:var(--muted);font-size:10px;">
          ${r.source_reference ? `<span>Ref: ${safe(r.source_reference)}</span>` : ''}
          ${r.counterparty ? `<span>· 👤 ${safe(r.counterparty)}</span>` : ''}
        </div>
      </td>
      <td>
        <select class="stg-kind" data-idx="${idx}" style="font-size:11px;padding:2px 4px;border-radius:4px;">
          <option value="expense" ${(r.suggested_kind === 'expense' || r.kind === 'expense') ? 'selected' : ''}>Expense</option>
          <option value="income" ${(r.suggested_kind === 'income' || r.kind === 'income') ? 'selected' : ''}>Income</option>
          <option value="transfer" ${(r.suggested_kind === 'transfer' || r.kind === 'transfer') ? 'selected' : ''}>Transfer</option>
          <option value="refund" ${(r.suggested_kind === 'refund' || r.kind === 'refund') ? 'selected' : ''}>Refund</option>
        </select>
        ${r.type_label ? `<br><small style="color:#4338ca;font-weight:600;font-size:10px;text-transform:capitalize;">🏷️ ${safe(r.type_label)}</small>` : ''}
      </td>
      <td>
        <select class="stg-cat" data-idx="${idx}" onchange="handleCategoryChange(${idx}, this.value)" style="font-size:11px;padding:2px 4px;border-radius:4px;max-width:140px;">
          ${(categoriesList || DEFAULT_CATEGORIES).map(c => {
            const name = typeof c === 'string' ? c : c.name;
            const curCat = r.category || r.suggested_category || '';
            const sel = (curCat.toLowerCase() === name.toLowerCase()) ? 'selected' : '';
            return `<option value="${safe(name)}" ${sel}>${safe(name)}</option>`;
          }).join('')}
        </select>
      </td>
      <td>
        <input type="number" step="any" min="0.01" class="stg-amt" data-idx="${idx}" value="${Number(r.amount || 0)}" style="width:85px;font-size:11px;padding:2px 4px;border-radius:4px;" />
        ${r.balance !== null && r.balance !== undefined ? `<br><small style="color:var(--muted);font-size:10px;">Bal: ${cash(r.balance)}</small>` : ''}
      </td>
      <td style="text-align:center;">
        ${confBadge}
      </td>
      <td>
        ${r.transfer_paired ? `
          <div style="margin-bottom:3px;">
            <span class="health-kpi-pill" style="font-size:10px;padding:2px 6px;background:#e0e7ff;color:#3730a3;font-weight:700;display:inline-block;" title="Paired Internal Transfer: ${safe(r.transfer_group_id || '')}">🔁 Paired Transfer</span>
            <button type="button" class="tiny-btn" style="font-size:9px;padding:1px 4px;margin-left:3px;cursor:pointer;" onclick="unpairTransferGroup('${safe(r.transfer_group_id)}')" title="Unpair this internal transfer">Unpair</button>
          </div>
        ` : ''}
        ${r.possibly_own_account ? `<span class="health-kpi-pill" style="font-size:10px;padding:2px 6px;background:#fef3c7;color:#92400e;font-weight:700;display:inline-block;margin-bottom:3px;" title="Counterparty matches account holder name. Is this an internal transfer?">👤 Possibly Own Account</span><br>` : ''}
        ${r.transfer_paired === false ? `<span class="health-kpi-pill" style="font-size:10px;padding:2px 6px;background:#fff1f2;color:#be123c;font-weight:700;display:inline-block;margin-bottom:3px;" title="${safe(r.review_reason || 'Unpaired internal transfer')}">⚠️ Unpaired Transfer</span><br>` : ''}
        ${r.balance_verified === false ? `<span class="badge-danger" style="background:#fee2e2;color:#991b1b;border:1px solid #f87171;margin-bottom:3px;display:inline-block;" title="${safe(r.verification_error || 'Balance mismatch')}">⚠️ Balance Break</span><br>` : ''}
        ${r.is_duplicate ? `<span class="badge-danger" title="${safe(r.duplicate_reason || 'Duplicate record')}">⚠️ Duplicate Flag</span>` : (r.balance_verified === false || r.possibly_own_account || r.transfer_paired === false ? '' : '<span class="badge-normal">Ready</span>')}
        ${r.verification_error ? `<small style="color:#b91c1c;font-size:10px;line-height:1.2;display:block;">${safe(r.verification_error)}</small>` : ''}
        ${r.duplicate_reason ? `<small style="color:var(--danger);font-size:10px;line-height:1.2;display:block;">${safe(r.duplicate_reason)}</small>` : ''}
        ${r.review_reason ? `<small style="color:#92400e;font-size:10px;line-height:1.2;display:block;">${safe(r.review_reason)}</small>` : ''}
        ${r.duplicate_batch_name ? `<small style="color:var(--muted);font-size:9px;display:block;">Existing batch: ${safe(r.duplicate_batch_name)}</small>` : ''}
        ${r.possibly_own_account ? `
          <div style="margin-top:4px;">
            <button type="button" class="tiny-btn" style="font-size:9px;padding:2px 6px;background:#e0e7ff;color:#3730a3;border:1px solid #c7d2fe;border-radius:4px;cursor:pointer;" onclick="toggleOwnAccountTransfer(${idx})" title="Set as internal transfer to own account">Set as Transfer</button>
          </div>
        ` : ''}
        ${r.is_duplicate ? `
          <div style="margin-top:6px;display:flex;gap:4px;flex-wrap:wrap;">
            <button type="button" class="tiny-btn" style="font-size:9px;padding:2px 6px;background:${r.duplicate_action === 'keep_both' ? '#3730a3' : '#e0e7ff'};color:${r.duplicate_action === 'keep_both' ? '#fff' : '#3730a3'};border:1px solid #c7d2fe;border-radius:4px;cursor:pointer;" onclick="resolveDuplicateRow(${idx}, 'keep_both')" title="Keep both transactions">Keep Both</button>
            <button type="button" class="tiny-btn" style="font-size:9px;padding:2px 6px;background:${r.duplicate_action === 'skip' ? '#64748b' : '#f1f5f9'};color:${r.duplicate_action === 'skip' ? '#fff' : '#334155'};border:1px solid #cbd5e1;border-radius:4px;cursor:pointer;" onclick="resolveDuplicateRow(${idx}, 'skip')" title="Skip importing this row">Skip</button>
            <button type="button" class="tiny-btn" style="font-size:9px;padding:2px 6px;background:${r.duplicate_action === 'replace' ? '#b45309' : '#fef3c7'};color:${r.duplicate_action === 'replace' ? '#fff' : '#92400e'};border:1px solid #fde68a;border-radius:4px;cursor:pointer;" onclick="resolveDuplicateRow(${idx}, 'replace')" title="Replace existing transaction with this row">Replace</button>
          </div>
        ` : ''}
      </td>
    </tr>
  `;
  }).join('');

  updateReviewSummary();
  document.querySelectorAll('.stg-row-check').forEach(chk => {
    chk.onchange = updateReviewSummary;
  });
}

function updateReviewSummary() {
  const checked = document.querySelectorAll('.stg-row-check:checked').length;
  if ($('reviewSummaryPill')) $('reviewSummaryPill').textContent = `Selected: ${checked} of ${stagingImportRows.length} rows`;
}

if ($('selectAllRowsBtn')) {
  $('selectAllRowsBtn').onclick = () => {
    document.querySelectorAll('.stg-row-check').forEach(c => c.checked = true);
    updateReviewSummary();
  };
}

if ($('deselectDuplicatesBtn')) {
  $('deselectDuplicatesBtn').onclick = () => {
    stagingImportRows.forEach((r, idx) => {
      const c = document.querySelector(`.stg-row-check[data-idx="${idx}"]`);
      if (c) c.checked = !r.is_duplicate;
    });
    updateReviewSummary();
  };
}

if ($('masterRowCheck')) {
  $('masterRowCheck').onchange = e => {
    document.querySelectorAll('.stg-row-check').forEach(c => c.checked = e.target.checked);
    updateReviewSummary();
  };
}

if ($('statementSearchInput')) {
  $('statementSearchInput').oninput = e => {
    statementSearchQuery = e.target.value.trim();
    renderStatementReviewTable();
  };
}

if ($('statementStatusFilter')) {
  $('statementStatusFilter').onchange = e => {
    statementStatusFilterVal = e.target.value;
    renderStatementReviewTable();
  };
}

if ($('applyBulkCategoryBtn')) {
  $('applyBulkCategoryBtn').onclick = () => {
    const selCat = $('bulkCategorySelect')?.value;
    if (!selCat) {
      alert('Please select a category to apply in bulk.');
      return;
    }
    let affected = 0;
    document.querySelectorAll('.stg-row-check:checked').forEach(c => {
      const idx = Number(c.dataset.idx);
      if (stagingImportRows[idx]) {
        stagingImportRows[idx].category = selCat;
        stagingImportRows[idx].suggested_category = selCat;
        affected++;
      }
    });
    if (affected > 0) {
      renderStatementReviewTable();
    } else {
      alert('No rows selected. Check the boxes next to transactions first.');
    }
  };
}

// Phase F7: Import History Dashboard
async function openStatementHistoryModal() {
  const tbody = $('statementHistoryTbody');
  if (!tbody) return;
  tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:20px;">Loading import history…</td></tr>`;
  $('statementHistoryDialog').showModal();
  try {
    const res = await call('/statements/batches/');
    const batches = (res && res.batches) || [];
    if (!batches.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:30px;color:var(--muted);">No previous statement batches found.</td></tr>`;
      return;
    }
    tbody.innerHTML = batches.map(b => {
      const isRolledBack = b.status === 'rolled_back' || b.status === 'cancelled';
      return `
        <tr>
          <td>${safe(b.created_at ? b.created_at.slice(0, 16).replace('T', ' ') : '—')}</td>
          <td><b>${safe(b.filename || 'Statement')}</b></td>
          <td><span class="health-kpi-pill" style="font-size:10px;text-transform:capitalize;background:${b.status === 'completed' ? '#dcfce7' : '#f1f5f9'};color:${b.status === 'completed' ? '#166534' : '#475569'};">${safe(b.status || 'draft')}</span></td>
          <td>${b.total_rows || 0}</td>
          <td><b style="color:var(--success);">${b.imported_rows || 0}</b></td>
          <td>${b.duplicate_rows || 0}</td>
          <td>
            ${!isRolledBack ? `<button type="button" class="tiny-btn" style="color:var(--danger);border-color:#fca5a5;cursor:pointer;" onclick="rollbackStatementBatch('${safe(b.id)}')">Rollback</button>` : '<span style="color:var(--muted);font-size:11px;">Reversed</span>'}
          </td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color:var(--danger);text-align:center;padding:20px;">${safe(err.message || 'Failed to load import history.')}</td></tr>`;
  }
}

window.rollbackStatementBatch = async function(batchId) {
  if (!confirm('Are you sure you want to rollback this statement batch? This will remove all transactions imported by this batch and restore prior account balances.')) {
    return;
  }
  try {
    await call(`/statements/batches/${batchId}/rollback/`, { method: 'POST' });
    [tx, accounts] = await Promise.all([call('/transactions/'), call('/accounts/')]);
    render();
    openStatementHistoryModal();
  } catch (err) {
    alert(err.message || 'Failed to rollback statement batch.');
  }
};

if ($('openStatementHistoryBtn')) $('openStatementHistoryBtn').onclick = openStatementHistoryModal;
if ($('openStatementHistoryBtn2')) $('openStatementHistoryBtn2').onclick = openStatementHistoryModal;
if ($('openHistoryModalBtn')) $('openHistoryModalBtn').onclick = openStatementHistoryModal;
if ($('statementHistoryClose')) $('statementHistoryClose').onclick = () => $('statementHistoryDialog').close();

// Phase F8: Supported Formats Matrix
async function openSupportedFormatsModal() {
  const tbody = $('supportedFormatsTbody');
  if (!tbody) return;
  tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:20px;">Loading supported formats…</td></tr>`;
  if ($('supportedFormatsDialog')) $('supportedFormatsDialog').showModal();
  try {
    const data = await call('/statements/supported-formats/');
    const list = data.supported_formats || [];
    if (!list.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:20px;">No formats registered.</td></tr>`;
      return;
    }
    tbody.innerHTML = list.map(item => {
      let statusBadge = '<span class="status-badge" style="background:#e0f2fe;color:#0369a1;padding:3px 8px;border-radius:6px;font-size:11px;">Unverified</span>';
      if (item.status === 'Supported') {
        statusBadge = '<span class="status-badge" style="background:#dcfce7;color:#15803d;font-weight:700;padding:3px 8px;border-radius:6px;font-size:11px;">✓ Supported</span>';
      } else if (item.status === 'Unsupported') {
        statusBadge = '<span class="status-badge" style="background:#fee2e2;color:#b91c1c;font-weight:700;padding:3px 8px;border-radius:6px;font-size:11px;">✕ Refused</span>';
      }
      const recBadge = item.status === 'Supported'
        ? '<span style="color:#15803d;font-weight:700;">✓ ₦0.00</span>'
        : (item.status === 'Unsupported' ? '<span style="color:#b91c1c;">Refused</span>' : '<span style="color:#64748b;">Pending</span>');
      return `
        <tr>
          <td><b>${escapeHtml(item.institution)}</b></td>
          <td>${escapeHtml(item.format)}</td>
          <td><code style="font-size:11px;">${escapeHtml(item.extension)}</code></td>
          <td>${statusBadge}</td>
          <td>${recBadge}</td>
          <td><small>${escapeHtml(item.last_verified)}</small></td>
          <td><small style="color:#475569;">${escapeHtml(item.notes || '')}</small></td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;padding:20px;color:#ef4444;">Failed to load supported formats matrix: ${escapeHtml(err.message)}</td></tr>`;
  }
}

if ($('viewSupportedFormatsBtn')) $('viewSupportedFormatsBtn').onclick = openSupportedFormatsModal;
if ($('supportedFormatsClose')) $('supportedFormatsClose').onclick = () => $('supportedFormatsDialog').close();

if ($('statementUploadForm')) {
  $('statementUploadForm').onsubmit = async e => {
    e.preventDefault();
    const fileInput = $('statementFileInput');
    const accId = $('statementAccountSelect').value;
    const msgEl = $('statementUploadMessage');
    if (msgEl) {
      msgEl.textContent = '';
      msgEl.className = 'auth-message';
    }

    if (!fileInput.files || !fileInput.files.length) {
      if (msgEl) {
        msgEl.textContent = 'Please select a CSV or digital text PDF statement file.';
        msgEl.className = 'auth-message error';
      }
      return;
    }

    const file = fileInput.files[0];
    lastUploadedStatementFile = file;
    const btn = $('statementUploadBtn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = 'Extracting transactions…';
    }

    try {
      const formData = new FormData();
      formData.append('file', file);
      if (accId) formData.append('account_id', accId);

      const authHeader = (session && session.access_token)
        ? { Authorization: 'Bearer ' + session.access_token }
        : headers(false);

      const r = await fetch(API + '/statements/upload/', {
        method: 'POST',
        headers: authHeader,
        body: formData
      });

      const res = await r.json();
      if (!r.ok) {
        if (res.requires_column_mapping && res.headers) {
          openStatementMappingModal(res.headers);
          return;
        }
        let msg = res.error || 'Failed to parse statement.';
        if (res.scanned_pdf) {
          msg = `⚠️ ${msg}\n\n💡 Tip: Export as digital CSV or e-statement PDF directly from your bank's mobile app or internet banking rather than a photo or printout scan.`;
        }
        throw new Error(msg);
      }

      activeBatchId = (res.batch && res.batch.id) ? res.batch.id : 'batch-' + Date.now();
      stagingImportRows = res.rows || [];
      activeStatementMeta = res;

      if (!stagingImportRows.length) {
        throw new Error('No valid transaction records found in the uploaded file.');
      }

      openStatementReviewModal();
    } catch (err) {
      if (msgEl) {
        msgEl.innerText = err.message || 'Statement extraction failed.';
        msgEl.className = 'auth-message error';
      }
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = 'Upload & Extract Transactions →';
      }
    }
  };
}

if ($('statementMappingForm')) {
  $('statementMappingForm').onsubmit = async e => {
    e.preventDefault();
    if (!lastUploadedStatementFile) {
      alert('Please select a statement file first.');
      return;
    }
    const accId = $('statementAccountSelect').value;
    const colMap = {
      date: $('mapColDate') ? $('mapColDate').value : '',
      desc: $('mapColDesc') ? $('mapColDesc').value : '',
      amount: $('mapColAmount') ? $('mapColAmount').value : '',
      debit: $('mapColDebit') ? $('mapColDebit').value : '',
      credit: $('mapColCredit') ? $('mapColCredit').value : '',
      balance: $('mapColBalance') ? $('mapColBalance').value : ''
    };

    if (!colMap.date || !colMap.desc) {
      alert('Please map at least Date and Description columns.');
      return;
    }
    if (!colMap.amount && !colMap.debit && !colMap.credit) {
      alert('Please map either Amount, Debit, or Credit column.');
      return;
    }

    const mapBtn = $('applyMappingBtn');
    if (mapBtn) {
      mapBtn.disabled = true;
      mapBtn.textContent = 'Extracting…';
    }

    try {
      const formData = new FormData();
      formData.append('file', lastUploadedStatementFile);
      if (accId) formData.append('account_id', accId);
      formData.append('column_map', JSON.stringify(colMap));

      const authHeader = (session && session.access_token)
        ? { Authorization: 'Bearer ' + session.access_token }
        : headers(false);

      const r = await fetch(API + '/statements/upload/', {
        method: 'POST',
        headers: authHeader,
        body: formData
      });

      const res = await r.json();
      if (!r.ok) {
        throw new Error(res.error || 'Failed to extract transactions with custom column mapping.');
      }

      activeBatchId = (res.batch && res.batch.id) ? res.batch.id : 'batch-' + Date.now();
      stagingImportRows = res.rows || [];
      activeStatementMeta = res;

      if (!stagingImportRows.length) {
        throw new Error('No valid transaction records found using the provided column mapping.');
      }

      openStatementReviewModal();
    } catch (err) {
      const msg = $('statementMappingMessage');
      if (msg) {
        msg.textContent = err.message || 'Mapping extraction failed.';
        msg.className = 'auth-message error';
      }
    } finally {
      if (mapBtn) {
        mapBtn.disabled = false;
        mapBtn.textContent = 'Apply & Extract →';
      }
    }
  };
}

if ($('approveImportBtn')) {
  $('approveImportBtn').onclick = async () => {
    const approvedRows = [];
    document.querySelectorAll('#statementReviewTbody tr').forEach(tr => {
      const chk = tr.querySelector('.stg-row-check');
      if (chk && chk.checked) {
        const idx = Number(chk.dataset.idx);
        const orig = stagingImportRows[idx] || {};
        const dateInput = tr.querySelector('.stg-date');
        const descInput = tr.querySelector('.stg-desc');
        const kindSelect = tr.querySelector('.stg-kind');
        const catSelect = tr.querySelector('.stg-cat');
        const amtInput = tr.querySelector('.stg-amt');

        const kindVal = kindSelect ? kindSelect.value : (orig.suggested_kind || orig.kind || 'expense');
        const catVal = catSelect ? catSelect.value : (orig.suggested_category || orig.category || 'Other expenses');
        const amtVal = amtInput ? Number(amtInput.value) : Number(orig.amount || 0);

        approvedRows.push({
          ...orig,
          transaction_date: dateInput ? dateInput.value : orig.transaction_date,
          description: descInput ? descInput.value.trim() : orig.description,
          suggested_kind: kindVal,
          kind: kindVal,
          suggested_category: catVal,
          category: catVal,
          amount: amtVal
        });
      }
    });

    if (!approvedRows.length) {
      alert('Please select at least one row to import.');
      return;
    }

    const approveBtn = $('approveImportBtn');
    if (approveBtn) {
      approveBtn.disabled = true;
      approveBtn.textContent = 'Importing…';
    }

    try {
      const accId = $('statementAccountSelect').value || (accounts[0] ? accounts[0].id : null);
      const accountMappings = {};
      document.querySelectorAll('.stg-account-map').forEach(sel => {
        accountMappings[sel.dataset.section] = sel.value;
      });
      const ackCheckbox = $('acknowledgeDiscrepancyCheckbox');
      const ackDiscrepancy = ackCheckbox ? ackCheckbox.checked : false;

      await call(`/statements/batches/${activeBatchId}/approve/`, {
        method: 'POST',
        body: JSON.stringify({
          rows: approvedRows,
          account_mappings: accountMappings,
          acknowledge_reconciliation_discrepancy: ackDiscrepancy
        })
      });
      [tx, accounts] = await Promise.all([call('/transactions/'), call('/accounts/')]);
      stagingImportRows = [];

      $('statementImportDialog').close();
      render();
    } catch (err) {
      alert(err.message || 'Failed to approve statement import.');
    } finally {
      if (approveBtn) {
        approveBtn.disabled = false;
        approveBtn.textContent = 'Import Approved Rows →';
      }
    }
  };
}

/* ========================================================
   GEMINI AI BANK STATEMENT FINANCIAL ADVISOR (2.5 PRO)
   ======================================================== */
async function runGeminiStatementAdvisor(customRows = null, customAccName = null) {
  const dialog = $('aiStatementAdvisorDialog');
  if (!dialog) return;

  const contentEl = $('aiAdvisorReportContent');
  const scoreEl = $('aiAdvisorScore');
  const savingsRateEl = $('aiAdvisorSavingsRate');
  const netCashflowEl = $('aiAdvisorNetCashflow');
  const bankFeesEl = $('aiAdvisorBankFees');
  const modelBadgeEl = $('aiAdvisorModelBadge');
  const disclaimerEl = $('aiAdvisorDisclaimer');
  const keyInputEl = $('geminiApiKeyInput');
  const keyStatusEl = $('geminiKeyStatusBadge');

  const storedKey = (localStorage.getItem('gemini_api_key') || '').trim();
  if (keyInputEl && !keyInputEl.value && storedKey) {
    keyInputEl.value = storedKey;
  }
  const currentKey = (keyInputEl?.value || storedKey).trim();

  contentEl.innerHTML = `
    <div class="loading-state">
      <div class="spinner"></div>
      <p style="font-weight:700;color:#0F172A;font-size:15px;">Gemini 2.5 Pro is analyzing your bank statement…</p>
      <span style="font-size:12px;color:#64748B;">Auditing leakages, bank fees, cash flow, and Nigerian investment avenues (MMFs, T-Bills)…</span>
    </div>
  `;
  if (scoreEl) scoreEl.textContent = '—';
  if (savingsRateEl) savingsRateEl.textContent = '—';
  if (netCashflowEl) netCashflowEl.textContent = '—';
  if (bankFeesEl) bankFeesEl.textContent = '—';

  dialog.showModal();

  try {
    const rowsToAnalyze = (customRows && customRows.length) ? customRows : (stagingImportRows.length ? stagingImportRows : (tx.length ? tx.slice(0, 40) : []));
    const accName = customAccName || ($('statementAccountSelect')?.selectedOptions?.[0]?.text) || 'Main Account';

    const res = await call('/statements/ai-advisor/', {
      method: 'POST',
      body: JSON.stringify({
        transactions: rowsToAnalyze,
        batch_id: activeBatchId,
        account_name: accName,
        gemini_api_key: currentKey
      })
    });

    if (modelBadgeEl) {
      if (res.live_ai_generated) {
        modelBadgeEl.textContent = `⚡ LIVE ${(res.model_used || 'GEMINI 2.5 PRO').toUpperCase()}`;
        modelBadgeEl.style.background = '#DCFCE7';
        modelBadgeEl.style.color = '#166534';
        if (keyStatusEl) {
          keyStatusEl.textContent = '🟢 Live AI Connected';
          keyStatusEl.style.color = '#166534';
        }
      } else {
        modelBadgeEl.textContent = '📋 RULE-BASED SUMMARY';
        modelBadgeEl.style.background = '#FEF3C7';
        modelBadgeEl.style.color = '#92400E';
        if (keyStatusEl) {
          keyStatusEl.textContent = '⚪ No API Key';
          keyStatusEl.style.color = '#92400E';
        }
      }
    }

    if (scoreEl) scoreEl.textContent = `${res.financial_health_score || 70}/100`;
    if (savingsRateEl) savingsRateEl.textContent = `${res.cashflow?.savings_rate_pct || 0}%`;
    if (netCashflowEl) netCashflowEl.textContent = cash(res.cashflow?.net_cashflow || 0);
    if (bankFeesEl) bankFeesEl.textContent = cash(res.cashflow?.fees_total || 0);

    if (res.disclaimer && disclaimerEl) {
      disclaimerEl.textContent = res.disclaimer;
    }

    // Convert markdown headings and lists to formatted HTML
    const md = res.advisory_markdown || '';
    const formattedHtml = md
      .replace(/### (.*?)\n/g, '<h3 style="margin-top:1.25rem;margin-bottom:0.5rem;font-size:15px;color:#0F172A;">$1</h3>')
      .replace(/## (.*?)\n/g, '<h2 style="margin-top:1.25rem;margin-bottom:0.5rem;font-size:16px;color:#0F172A;">$1</h2>')
      .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
      .replace(/^\- (.*?)$/gm, '<li style="margin-bottom:4px;">$1</li>')
      .replace(/^\d+\. (.*?)$/gm, '<li style="margin-bottom:4px;">$1</li>')
      .replace(/\n\n/g, '<br><br>');

    const noticeBanner = !res.live_ai_generated ? `
      <div style="background:#FFFBEB;border:1px solid #FCD34D;border-radius:8px;padding:12px;margin-bottom:14px;font-size:12px;line-height:1.5;color:#92400E;">
        <b>💡 Rule-based Summary Notice:</b> You are seeing the local rule-based analysis because a live Gemini API key is not yet set.
        <br>To get real-time conversational AI reasoning from Google Gemini 2.5 Pro, paste your API key in the box above and click <b>Connect Live AI</b> (or add <code>GEMINI_API_KEY=AIzaSy...</code> into <code>backend/.env</code>).
      </div>
    ` : '';

    contentEl.innerHTML = `${noticeBanner}<div>${formattedHtml}</div>`;

  } catch (err) {
    contentEl.innerHTML = `
      <div style="padding:1.5rem;text-align:center;color:#b91c1c;">
        <p style="font-weight:700;margin-bottom:0.5rem;">⚠️ Failed to generate AI Advisory</p>
        <p style="font-size:13px;color:#64748B;">${safe(err.message || 'Please upload a bank statement or record transactions first.')}</p>
      </div>
    `;
  }
}

if ($('saveGeminiApiKeyBtn')) {
  $('saveGeminiApiKeyBtn').onclick = () => {
    const key = $('geminiApiKeyInput') ? $('geminiApiKeyInput').value.trim() : '';
    if (key) {
      localStorage.setItem('gemini_api_key', key);
    } else {
      localStorage.removeItem('gemini_api_key');
    }
    runGeminiStatementAdvisor();
  };
}

if ($('openAiAdvisorBtn')) {
  $('openAiAdvisorBtn').onclick = () => runGeminiStatementAdvisor(stagingImportRows);
}

if ($('openAiAdvisorFromOverviewBtn')) {
  $('openAiAdvisorFromOverviewBtn').onclick = () => runGeminiStatementAdvisor(tx, 'Overall Portfolio');
}

if ($('aiAdvisorClose')) {
  $('aiAdvisorClose').onclick = () => $('aiStatementAdvisorDialog').close();
}

if ($('closeAiAdvisorBtn')) {
  $('closeAiAdvisorBtn').onclick = () => $('aiStatementAdvisorDialog').close();
}

/* ========================================================
   GUIDED FINANCIAL ONBOARDING (PHASE 2 / 3B)
   ======================================================== */
function openOnboardingModal() {
  $('onboardingDialog').showModal();
}

if ($('openOnboardingBtn')) $('openOnboardingBtn').onclick = openOnboardingModal;
if ($('onboardingClose')) $('onboardingClose').onclick = () => $('onboardingDialog').close();
if ($('skipOnboardingBtn')) $('skipOnboardingBtn').onclick = () => $('onboardingDialog').close();

if ($('onboardingForm')) {
  $('onboardingForm').onsubmit = async e => {
    e.preventDefault();
    const source = $('onbIncomeSource').value;
    const freq = $('onbIncomeFreq').value;
    const range = $('onbIncomeRange').value;
    const checkedAccs = Array.from(document.querySelectorAll('input[name="onbAccounts"]:checked')).map(c => c.value);

    const payload = {
      main_income_source: source,
      income_frequency: freq,
      income_range: range,
      created_account_names: checkedAccs,
      is_completed: true
    };

    onboardingData = await call('/onboarding/', { method: 'POST', body: JSON.stringify(payload) });
    accounts = await call('/accounts/');

    populateAccountDropdowns();
    $('onboardingDialog').close();
    render();
  };
}

/* ========================================================
   PHASE 3: TRANSACTIONS VIEW (SEARCH, FILTERS, CRUD)
   ======================================================== */
function renderTransactionsList() {
  let list = [...tx];

  // Scope filter (personal vs business)
  if (txScopeFilterVal !== 'all') {
    list = list.filter(t => (t.scope || 'personal') === txScopeFilterVal);
  }

  // Source filter
  if (txSourceFilterVal !== 'all') {
    list = list.filter(t => (t.source || 'manual') === txSourceFilterVal);
  }

  // Account filter
  if (txAccountFilterVal) {
    list = list.filter(t => t.account_id === txAccountFilterVal || t.destination_account_id === txAccountFilterVal);
  }

  // Income source filter (Phase 3)
  if (txIncomeSourceFilterVal) {
    list = list.filter(t => t.source_id === txIncomeSourceFilterVal);
  }

  // Kind filter
  if (txFilter === 'income') list = list.filter(t => t.kind === 'income');
  else if (txFilter === 'expense') list = list.filter(t => t.kind === 'expense');
  else if (txFilter === 'transfer') list = list.filter(t => t.kind === 'transfer');

  // Category filter
  if (txCatFilterVal) {
    list = list.filter(t => (t.category || '').toLowerCase() === txCatFilterVal.toLowerCase());
  }

  // Search filter
  if (txSearchQuery) {
    const q = txSearchQuery.toLowerCase();
    list = list.filter(t => (t.description || '').toLowerCase().includes(q) || (t.category || '').toLowerCase().includes(q));
  }

  // Date range filter
  const today = new Date();
  const ymNow = today.toISOString().slice(0, 7);
  const prevMonthDate = new Date(today.getFullYear(), today.getMonth() - 1, 1);
  const ymPrev = prevMonthDate.toISOString().slice(0, 7);

  if (txDateFilterVal === 'this_month') {
    list = list.filter(t => (t.transaction_date || '').startsWith(ymNow));
  } else if (txDateFilterVal === 'last_month') {
    list = list.filter(t => (t.transaction_date || '').startsWith(ymPrev));
  }

  // Sorting
  list.sort((a, b) => {
    if (txSortOrderVal === 'date_asc') return (a.transaction_date || '').localeCompare(b.transaction_date || '');
    if (txSortOrderVal === 'amt_desc') return Number(b.amount || 0) - Number(a.amount || 0);
    if (txSortOrderVal === 'amt_asc') return Number(a.amount || 0) - Number(b.amount || 0);
    return (b.transaction_date || '').localeCompare(a.transaction_date || '');
  });

  const incTotal = list.filter(t => t.kind === 'income').reduce((s, t) => s + Number(t.amount || 0), 0);
  const rawExpTotal = list.filter(t => t.kind === 'expense').reduce((s, t) => s + Number(t.amount || 0), 0);
  const refTotal = list.filter(t => t.kind === 'refund').reduce((s, t) => s + Number(t.amount || 0), 0);
  const expTotal = Math.max(0, rawExpTotal - refTotal);

  $('txIncomeTotal').textContent = cash(incTotal);
  $('txExpenseTotal').textContent = cash(expTotal);
  $('txNetTotal').textContent = cash(incTotal - expTotal);
  $('txCountDisplay').textContent = list.length;

  if (!list.length) {
    $('transactionsFullList').innerHTML = '<div class="empty">No matching transactions found. Try adjusting your filters.</div>';
    return;
  }

  $('transactionsFullList').innerHTML = list.map(t => {
    const isInc = t.kind === 'income';
    const isTransfer = t.kind === 'transfer';
    const isRefund = t.kind === 'refund';
    let badgeIcon = '↑';
    let badgeClass = 'expense';
    let sign = '−';

    if (isInc) {
      badgeIcon = '↓';
      badgeClass = 'income';
      sign = '+';
    } else if (isTransfer) {
      badgeIcon = '⇄';
      badgeClass = 'transfer';
      sign = '⇄';
    } else if (isRefund) {
      badgeIcon = '↩';
      badgeClass = 'refund';
      sign = '+';
    }

    const fromAcc = accounts.find(a => a.id === t.account_id);
    const toAcc = accounts.find(a => a.id === t.destination_account_id);
    let accLabel = fromAcc ? fromAcc.name.split(' ')[0] : 'Acct';
    if (isTransfer && toAcc) {
      accLabel = `${fromAcc ? fromAcc.name.split(' ')[0] : 'Src'} ➔ ${toAcc.name.split(' ')[0]}`;
    }

    const srcObj = t.source_id ? incomeSourcesList.find(s => s.id === t.source_id) : null;
    const srcTag = srcObj ? `<span class="income-source-tag">💼 ${safe(srcObj.name)}</span>` : '';

    return `
      <div class="tx-item" data-id="${safe(t.id)}">
        <div class="tx-left">
          <div class="tx-icon-badge ${badgeClass}">${badgeIcon}</div>
          <div class="tx-details">
            <b>${safe(t.description || t.category)}</b>
            <div class="tx-meta">
              <span class="tx-cat-tag">${safe(t.category)}</span>
              <span class="scope-tag ${t.scope || 'personal'}">${t.scope === 'business' ? 'Business' : 'Personal'}</span>
              ${srcTag}
              <span class="account-type-tag">${safe(accLabel)}</span>
              <span class="account-type-tag ${safe(t.source || 'manual')}">${safe(t.source || 'manual')}</span>
              <span class="tx-date">${safe(t.transaction_date || 'Today')}</span>
            </div>
          </div>
        </div>
        <div class="tx-right">
          <div class="tx-amount ${badgeClass}">
            ${sign}${cash(t.amount)}
          </div>
          <div class="tx-actions">
            ${t.receipt_file_id ? `<button type="button" class="action-btn view-receipt-btn" data-file-id="${safe(t.receipt_file_id)}" title="View Attached Receipt">📎</button>` : ''}
            <button type="button" class="action-btn attach-receipt-btn" data-id="${safe(t.id)}" title="Attach Receipt">🧾</button>
            <button type="button" class="action-btn edit-tx-btn" data-id="${safe(t.id)}" title="Edit transaction">✏️</button>
            <button type="button" class="action-btn delete delete-tx-btn" data-id="${safe(t.id)}" title="Delete transaction">🗑️</button>
          </div>
        </div>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.view-receipt-btn').forEach(b => {
    b.onclick = async () => {
      const fileId = b.dataset.fileId;
      if (fileId) {
        try {
          const res = await call(`/files/${fileId}/download/`);
          if (res?.download_url) window.open(res.download_url, '_blank');
        } catch (err) {
          alert(`Failed to load receipt: ${err.message}`);
        }
      }
    };
  });

  document.querySelectorAll('.attach-receipt-btn').forEach(b => {
    b.onclick = () => {
      if ($('attachReceiptTxId')) $('attachReceiptTxId').value = b.dataset.id;
      if ($('receiptFileInput')) $('receiptFileInput').value = '';
      if ($('attachReceiptMessage')) $('attachReceiptMessage').textContent = '';
      if ($('attachReceiptDialog')) $('attachReceiptDialog').showModal();
    };
  });

  document.querySelectorAll('.edit-tx-btn').forEach(b => {
    b.onclick = () => openEditTransaction(b.dataset.id);
  });
  document.querySelectorAll('.delete-tx-btn').forEach(b => {
    b.onclick = () => confirmDelete('transaction', b.dataset.id);
  });
}

if ($('attachReceiptClose')) {
  $('attachReceiptClose').onclick = () => $('attachReceiptDialog').close();
}

if ($('attachReceiptForm')) {
  $('attachReceiptForm').onsubmit = async (e) => {
    e.preventDefault();
    const txId = $('attachReceiptTxId').value;
    const fileInput = $('receiptFileInput');
    if (!fileInput || !fileInput.files || !fileInput.files[0]) {
      alert('Please choose a receipt file.');
      return;
    }
    const file = fileInput.files[0];
    const formData = new FormData();
    formData.append('file', file);
    formData.append('file_type', 'receipt');

    try {
      if ($('saveReceiptBtn')) $('saveReceiptBtn').disabled = true;
      if ($('receiptUploadProgress')) $('receiptUploadProgress').classList.remove('hidden');

      const authHeader = (session && session.access_token)
        ? { Authorization: 'Bearer ' + session.access_token }
        : headers(false);

      const uploadRes = await fetch(`${API}/files/upload/`, {
        method: 'POST',
        headers: authHeader,
        body: formData
      });
      const uploadData = await uploadRes.json();
      if (!uploadRes.ok) throw new Error(uploadData.error || 'Failed to upload receipt');

      const fileId = uploadData.file.id;
      await call(`/transactions/${txId}/attach-receipt/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_id: fileId })
      });

      const targetTx = tx.find(t => String(t.id) === String(txId));
      if (targetTx) {
        targetTx.receipt_file_id = fileId;
        targetTx.receipt_url = uploadData.file.storage_key;
      }
      renderTransactionsList();

      if ($('attachReceiptMessage')) {
        $('attachReceiptMessage').style.color = '#10B981';
        $('attachReceiptMessage').textContent = 'Receipt attached successfully!';
      }
      setTimeout(() => {
        if ($('attachReceiptDialog').open) $('attachReceiptDialog').close();
      }, 1000);
    } catch (err) {
      if ($('attachReceiptMessage')) {
        $('attachReceiptMessage').style.color = '#EF4444';
        $('attachReceiptMessage').textContent = `Error: ${err.message}`;
      }
    } finally {
      if ($('saveReceiptBtn')) $('saveReceiptBtn').disabled = false;
      if ($('receiptUploadProgress')) $('receiptUploadProgress').classList.add('hidden');
    }
  };
}

// Filter listeners
document.querySelectorAll('[data-tx-filter]').forEach(btn => {
  btn.addEventListener('click', () => {
    txFilter = btn.dataset.txFilter;
    document.querySelectorAll('[data-tx-filter]').forEach(b => b.classList.toggle('active', b === btn));
    renderTransactionsList();
  });
});

if ($('txScopeFilter')) {
  $('txScopeFilter').onchange = e => {
    txScopeFilterVal = e.target.value;
    renderTransactionsList();
  };
}

if ($('txSourceFilter')) {
  $('txSourceFilter').onchange = e => {
    txSourceFilterVal = e.target.value;
    renderTransactionsList();
  };
}

if ($('txAccountFilter')) {
  $('txAccountFilter').onchange = e => {
    txAccountFilterVal = e.target.value;
    renderTransactionsList();
  };
}

if ($('txSearch')) {
  $('txSearch').addEventListener('input', e => {
    txSearchQuery = e.target.value;
    renderTransactionsList();
  });
}
if ($('txCatFilter')) {
  $('txCatFilter').addEventListener('change', e => {
    txCatFilterVal = e.target.value;
    renderTransactionsList();
  });
}
if ($('txDateFilter')) {
  $('txDateFilter').addEventListener('change', e => {
    txDateFilterVal = e.target.value;
    renderTransactionsList();
  });
}
if ($('txSortOrder')) {
  $('txSortOrder').addEventListener('change', e => {
    txSortOrderVal = e.target.value;
    renderTransactionsList();
  });
}

if ($('txIncomeSourceFilter')) {
  $('txIncomeSourceFilter').onchange = e => {
    txIncomeSourceFilterVal = e.target.value;
    renderTransactionsList();
  };
}

/* ========================================================
   PHASE 3: INCOME SOURCES / STREAMS LOGIC
   ======================================================== */
function renderIncomeSourcesGrid() {
  const container = $('incomeSourcesList');
  if (!container) return;

  if (!incomeSourcesList || !incomeSourcesList.length) {
    container.innerHTML = '<div class="empty" style="grid-column: 1 / -1; font-size: 12px; padding: 12px;">No income streams registered yet. Click "+ Add Income Stream" to record your salary, freelance gigs, business revenue, or side hustles.</div>';
    return;
  }

  container.innerHTML = incomeSourcesList.map(s => {
    const freq = s.frequency || 'monthly';
    const amt = Number(s.estimated_amount || 0);
    return `
      <div class="income-source-card" data-id="${safe(s.id)}">
        <div class="income-source-top">
          <span class="income-source-name">${safe(s.name)}</span>
          <span class="frequency-tag ${safe(freq)}">${safe(freq)}</span>
        </div>
        <div class="income-source-amount">${cash(amt)} <small style="font-size: 11px; font-weight: normal; color: var(--muted);">${freq}</small></div>
        <div class="income-source-actions">
          <button type="button" class="link filter-src-tx-btn" data-id="${safe(s.id)}" data-name="${safe(s.name)}">Filter History ➔</button>
          <button type="button" class="action-btn delete delete-src-btn" data-id="${safe(s.id)}" title="Delete stream">🗑️</button>
        </div>
      </div>
    `;
  }).join('');

  container.querySelectorAll('.filter-src-tx-btn').forEach(btn => {
    btn.onclick = () => {
      txIncomeSourceFilterVal = btn.dataset.id;
      if ($('txIncomeSourceFilter')) $('txIncomeSourceFilter').value = btn.dataset.id;
      renderTransactionsList();
    };
  });

  container.querySelectorAll('.delete-src-btn').forEach(btn => {
    btn.onclick = () => confirmDelete('income_source', btn.dataset.id);
  });
}

function populateIncomeSourceDropdowns() {
  const select = $('txIncomeSourceFilter');
  if (select) {
    const cur = select.value;
    select.innerHTML = '<option value="">All Income Streams</option>' +
      incomeSourcesList.map(s => `<option value="${safe(s.id)}" ${s.id === cur ? 'selected' : ''}>${safe(s.name)} (${s.frequency})</option>`).join('');
  }
}

function openAddIncomeSource() {
  const dialog = $('incomeSourceDialog');
  if (!dialog) return;
  $('incomeSourceId').value = '';
  $('incSrcName').value = '';
  $('incSrcFrequency').value = 'monthly';
  $('incSrcAmount').value = '';
  const msgEl = $('incomeSourceMessage');
  if (msgEl) {
    msgEl.textContent = '';
    msgEl.className = 'auth-message';
  }
  const saveBtn = $('saveIncomeSourceBtn');
  if (saveBtn) {
    saveBtn.disabled = false;
    saveBtn.textContent = 'Save Income Stream →';
  }
  dialog.showModal();
}

if ($('openAddIncomeSourceBtn')) $('openAddIncomeSourceBtn').onclick = openAddIncomeSource;
if ($('incomeSourceClose')) $('incomeSourceClose').onclick = () => $('incomeSourceDialog').close();

if ($('incomeSourceForm')) {
  $('incomeSourceForm').onsubmit = async e => {
    e.preventDefault();
    const name = $('incSrcName').value.trim();
    const frequency = $('incSrcFrequency').value;
    const estimated_amount = Number($('incSrcAmount').value);
    const msgEl = $('incomeSourceMessage');

    if (!name) {
      if (msgEl) { msgEl.textContent = 'Please enter a name for this income stream.'; msgEl.className = 'auth-message error'; }
      return;
    }
    if (isNaN(estimated_amount) || estimated_amount < 0) {
      if (msgEl) { msgEl.textContent = 'Estimated amount cannot be negative.'; msgEl.className = 'auth-message error'; }
      return;
    }

    const saveBtn = $('saveIncomeSourceBtn');
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = 'Saving…';
    }

    try {
      const created = await call('/income-sources/', {
        method: 'POST',
        body: JSON.stringify({ name, frequency, estimated_amount })
      });
      incomeSourcesList.push(created);
      $('incomeSourceDialog').close();
      renderIncomeSourcesGrid();
      populateIncomeSourceDropdowns();
    } catch (err) {
      if (msgEl) {
        msgEl.textContent = err.message || 'Could not save income stream.';
        msgEl.className = 'auth-message error';
      }
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = 'Save Income Stream →';
      }
    }
  };
}

/* ========================================================
   PHASE 4: BUDGETS & RECURRING BILLS VIEW
   ======================================================== */
function renderBudgetsList() {
  const [year, month] = currentBudgetMonth.split('-').map(Number);
  const monthDate = new Date(year, month - 1, 1);
  const monthName = monthDate.toLocaleString('default', { month: 'long', year: 'numeric' });
  if ($('budgetMonthLabel')) $('budgetMonthLabel').textContent = monthName;

  const activeBudgets = bud.filter(b => (b.month || '').startsWith(currentBudgetMonth));
  const totalBudgetCap = activeBudgets.reduce((s, b) => s + Number(b.amount || 0), 0);

  const monthTx = tx.filter(t => (t.transaction_date || '').startsWith(currentBudgetMonth) && t.status !== 'pending_review' && t.status !== 'excluded');
  const spentByCat = {};
  monthTx.forEach(t => {
    const amt = Number(t.amount || 0);
    if (t.kind === 'expense') {
      spentByCat[t.category] = (spentByCat[t.category] || 0) + amt;
    } else if (t.kind === 'refund') {
      spentByCat[t.category] = (spentByCat[t.category] || 0) - amt;
    }
  });

  Object.keys(spentByCat).forEach(k => {
    if (spentByCat[k] < 0) spentByCat[k] = 0;
  });

  const totalSpentInBudgets = activeBudgets.reduce((s, b) => s + (spentByCat[b.category] || 0), 0);
  const remainingTotal = Math.max(0, totalBudgetCap - totalSpentInBudgets);

  if ($('budgetTotalCap')) $('budgetTotalCap').textContent = cash(totalBudgetCap);
  if ($('budgetTotalSpent')) $('budgetTotalSpent').textContent = cash(totalSpentInBudgets);
  if ($('budgetTotalRemaining')) $('budgetTotalRemaining').textContent = cash(remainingTotal);

  if (!$('budgetsFullList')) return;
  if (!activeBudgets.length) {
    $('budgetsFullList').innerHTML = `<div class="empty">No budgets planned for ${monthName}. Click "+ Create budget" to set category limits.</div>`;
    return;
  }

  $('budgetsFullList').innerHTML = activeBudgets.map(b => {
    const spent = spentByCat[b.category] || 0;
    const limit = Number(b.amount || 1);
    const pct = Math.round((spent / limit) * 100);
    const remaining = limit - spent;

    let badgeClass = 'badge-normal';
    let barClass = 'normal';
    let statusText = `${pct}% spent`;

    if (spent >= limit || pct >= 100) {
      badgeClass = 'badge-danger';
      barClass = 'danger';
      statusText = `Exceeded limit (${pct}%)`;
    } else if (pct >= 80) {
      badgeClass = 'badge-warning';
      barClass = 'warning';
      statusText = `Approaching limit (${pct}%)`;
    }

    return `
      <div class="budget-card">
        <div class="budget-card-header">
          <h4>${safe(b.category)}</h4>
          <span class="${badgeClass}">${statusText}</span>
        </div>
        <div class="budget-card-numbers">
          <span>Spent: <strong>${cash(spent)}</strong></span>
          <span>Limit: <strong>${cash(limit)}</strong></span>
        </div>
        <div class="budget-bar">
          <span class="${barClass}" style="width: ${Math.min(100, pct)}%"></span>
        </div>
        <div class="budget-card-footer">
          <span>${remaining >= 0 ? `${cash(remaining)} left` : `${cash(Math.abs(remaining))} over limit`}</span>
          <div class="tx-actions">
            <button type="button" class="action-btn edit-budget-btn" data-id="${safe(b.id)}" title="Edit budget">✏️</button>
            <button type="button" class="action-btn delete delete-budget-btn" data-id="${safe(b.id)}" title="Delete budget">🗑️</button>
          </div>
        </div>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.edit-budget-btn').forEach(b => {
    b.onclick = () => openEditBudget(b.dataset.id);
  });
  document.querySelectorAll('.delete-budget-btn').forEach(b => {
    b.onclick = () => confirmDelete('budget', b.dataset.id);
  });
}

if ($('prevMonthBtn')) {
  $('prevMonthBtn').onclick = () => {
    const [y, m] = currentBudgetMonth.split('-').map(Number);
    let ny = y;
    let nm = m - 1;
    if (nm < 1) { nm = 12; ny -= 1; }
    currentBudgetMonth = `${ny}-${String(nm).padStart(2, '0')}`;
    renderBudgetsList();
  };
}

if ($('nextMonthBtn')) {
  $('nextMonthBtn').onclick = () => {
    const [y, m] = currentBudgetMonth.split('-').map(Number);
    let ny = y;
    let nm = m + 1;
    if (nm > 12) { nm = 1; ny += 1; }
    currentBudgetMonth = `${ny}-${String(nm).padStart(2, '0')}`;
    renderBudgetsList();
  };
}

/* --- Smart Budget Suggestions (Phase 4) --- */
let budgetRecommendationsData = null;

async function loadBudgetRecommendations() {
  const container = $('budgetRecommendationsContainer');
  if (!container) return;

  try {
    const data = await call('/budgets/recommendations/');
    budgetRecommendationsData = data;
    renderBudgetRecommendations(data);
  } catch (err) {
    container.innerHTML = `<div class="empty">Unable to load budget suggestions right now.</div>`;
  }
}

function renderBudgetRecommendations(data) {
  const container = $('budgetRecommendationsContainer');
  if (!container) return;

  if (!data || !data.has_sufficient_data) {
    const recorded = data ? data.recorded_count : 0;
    const minNeeded = data ? data.min_threshold : 3;
    container.innerHTML = `
      <div class="empty" style="grid-column: 1 / -1; text-align: left; padding: 1.25rem;">
        <p style="font-weight: 600; margin-bottom: 0.25rem;">📊 Data threshold not yet reached</p>
        <p style="color: var(--text-muted); font-size: 0.875rem;">
          You currently have <b>${recorded}</b> of the <b>${minNeeded}</b> recorded expense transactions needed to generate reliable spending suggestions.
          Continue recording your expenses or importing your bank statements to unlock automated budget recommendations with a 10% safety cushion.
        </p>
      </div>
    `;
    return;
  }

  const recs = data.recommendations || [];
  if (!recs.length) {
    container.innerHTML = `<div class="empty" style="grid-column: 1 / -1;">No expense categories found with spending history.</div>`;
    return;
  }

  container.innerHTML = recs.map(r => `
    <div class="recommendation-card">
      <div class="rec-header">
        <strong>${safe(r.category)}</strong>
        <span class="${r.is_essential ? 'badge-normal' : 'badge-warning'}">
          ${r.is_essential ? 'Essential Living' : 'Discretionary'}
        </span>
      </div>
      <div class="rec-suggested-amount">
        ${cash(r.suggested_limit)} <small>/ month</small>
      </div>
      <div class="rec-basis">
        ${safe(r.basis)}
      </div>
      <div class="rec-meta">
        <span>Past Avg: <b>${cash(r.average_monthly_spend)}</b></span>
        <span>Based on <b>${r.transaction_count}</b> ${r.transaction_count === 1 ? 'record' : 'records'}</span>
      </div>
      <div class="rec-actions">
        <button type="button" class="action-btn rec-apply-btn" data-category="${safe(r.category)}" data-limit="${r.suggested_limit}">
          Apply Suggestion
        </button>
      </div>
      <div class="rec-disclaimer">
        <small style="color: var(--text-muted); font-size: 0.725rem;">${safe(r.disclaimer)}</small>
      </div>
    </div>
  `).join('');

  container.querySelectorAll('.rec-apply-btn').forEach(btn => {
    btn.onclick = () => {
      const cat = btn.dataset.category;
      const limit = btn.dataset.limit;
      openAddBudget(cat, limit);
    };
  });
}

if ($('refreshBudgetRecsBtn')) {
  $('refreshBudgetRecsBtn').onclick = () => loadBudgetRecommendations();
}

/* --- Recurring Bills & Subscriptions Tracker --- */
function renderBillsList() {
  if (!$('billsList')) return;

  let totalMonthly = 0;
  let essentialMonthly = 0;
  let upcomingCount = 0;
  const today = new Date();
  today.setHours(0, 0, 0, 0);

  bills.forEach(b => {
    const amt = Number(b.amount || 0);
    const freq = (b.frequency || 'monthly').toLowerCase();
    let monthlyAmt = amt;
    if (freq === 'weekly') monthlyAmt = amt * (52 / 12);
    else if (freq === 'quarterly') monthlyAmt = amt / 3;
    else if (freq === 'annually' || freq === 'yearly') monthlyAmt = amt / 12;

    totalMonthly += monthlyAmt;
    if (b.is_essential) essentialMonthly += monthlyAmt;

    const dueStr = (b.due_date || b.next_due_date || '').slice(0, 10);
    if (dueStr) {
      const parts = dueStr.split('-').map(Number);
      if (parts.length === 3) {
        const dueDate = new Date(parts[0], parts[1] - 1, parts[2]);
        const diffDays = Math.round((dueDate - today) / (1000 * 60 * 60 * 24));
        if (diffDays >= 0 && diffDays <= 7) {
          upcomingCount += 1;
        }
      }
    }
  });

  if ($('billsTotalMonthly')) $('billsTotalMonthly').textContent = cash(totalMonthly);
  if ($('billsEssentialMonthly')) $('billsEssentialMonthly').textContent = cash(essentialMonthly);
  if ($('billsUpcomingCount')) $('billsUpcomingCount').textContent = `${upcomingCount} ${upcomingCount === 1 ? 'Bill' : 'Bills'}`;

  if (!bills.length) {
    $('billsList').innerHTML = '<div class="empty">No recurring bills or subscriptions tracked yet. Click "+ Add Bill" to log commitments like internet, rent, or electricity.</div>';
    return;
  }

  $('billsList').innerHTML = bills.map(b => {
    const dueStr = (b.due_date || b.next_due_date || '').slice(0, 10);
    let alertBadgeHtml = '';
    let cardAlertClass = '';

    if (dueStr) {
      const parts = dueStr.split('-').map(Number);
      if (parts.length === 3) {
        const dueDate = new Date(parts[0], parts[1] - 1, parts[2]);
        const diffDays = Math.round((dueDate - today) / (1000 * 60 * 60 * 24));
        if (diffDays < 0) {
          cardAlertClass = 'upcoming-alert';
          alertBadgeHtml = `<span class="upcoming-alert-badge overdue">⚠️ Overdue by ${Math.abs(diffDays)}d</span>`;
        } else if (diffDays === 0) {
          cardAlertClass = 'upcoming-alert';
          alertBadgeHtml = `<span class="upcoming-alert-badge">⏰ Due today!</span>`;
        } else if (diffDays <= 7) {
          cardAlertClass = 'upcoming-alert';
          alertBadgeHtml = `<span class="upcoming-alert-badge">⏰ Due in ${diffDays}d</span>`;
        }
      }
    }

    return `
      <div class="bill-card ${b.is_essential ? 'essential' : 'discretionary'} ${cardAlertClass}">
        <div class="bill-card-top">
          <div>
            <h4>${safe(b.name)}</h4>
            <span class="bill-cat">${safe(b.category || 'General')}</span>
          </div>
          <div style="display:flex; gap:0.35rem; align-items:center;">
            ${alertBadgeHtml}
            <span class="${b.is_essential ? 'badge-normal' : 'badge-warning'}">
              ${b.is_essential ? 'Essential' : 'Discretionary'}
            </span>
          </div>
        </div>
        <div class="bill-amount">
          <strong>${cash(b.amount)}</strong> <small>/ ${safe(b.frequency || 'monthly')}</small>
        </div>
        <div class="bill-meta">
          <span>Next due: <b>${safe(dueStr || 'N/A')}</b></span>
          <div class="tx-actions">
            <button type="button" class="action-btn edit-bill-btn" data-id="${safe(b.id)}" title="Edit bill">✏️</button>
            <button type="button" class="action-btn delete delete-bill-btn" data-id="${safe(b.id)}" title="Delete bill">🗑️</button>
          </div>
        </div>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.edit-bill-btn').forEach(b => {
    b.onclick = () => openEditBill(b.dataset.id);
  });
  document.querySelectorAll('.delete-bill-btn').forEach(b => {
    b.onclick = () => confirmDelete('bill', b.dataset.id);
  });
}

function openAddBill() {
  const catOptions = (categoriesList.length ? categoriesList : DEFAULT_CATEGORIES)
    .filter(c => c.kind === 'expense')
    .map(c => `<option value="${safe(c.name)}">${safe(c.name)}</option>`).join('');

  entry(
    'Add recurring bill / subscription',
    `<label>Bill / Service Name<input id="name" required placeholder="e.g. MTN Fiber, DStv, House Rent"></label>
     <label>Amount (₦)<input id="amount" type="number" min="1" step="100" required placeholder="25000"></label>
     <label>Billing Cycle<select id="frequency">
       <option value="monthly">Monthly</option>
       <option value="weekly">Weekly</option>
       <option value="quarterly">Quarterly</option>
       <option value="annually">Annually</option>
     </select></label>
     <label>Category<select id="category">${catOptions}</select></label>
     <label>Next Due Date<input id="due_date" type="date" value="${new Date().toISOString().slice(0, 10)}"></label>
     <label><input type="checkbox" id="is_essential" checked /> This is an essential living cost</label>`,
    async () => {
      const data = {
        name: $('name').value.trim(),
        amount: Number($('amount').value),
        frequency: $('frequency').value,
        category: $('category').value,
        due_date: $('due_date').value,
        is_essential: $('is_essential').checked
      };

      const saved = await call('/bills/', { method: 'POST', body: JSON.stringify(data) });
      bills.push(saved);
      renderBillsList();
    }
  );
}

function openEditBill(billId) {
  const item = bills.find(b => String(b.id) === String(billId));
  if (!item) return;

  const catOptions = (categoriesList.length ? categoriesList : DEFAULT_CATEGORIES)
    .filter(c => c.kind === 'expense')
    .map(c => `<option value="${safe(c.name)}" ${c.name === item.category ? 'selected' : ''}>${safe(c.name)}</option>`).join('');

  entry(
    'Edit recurring bill / subscription',
    `<label>Bill / Service Name<input id="name" required value="${safe(item.name || '')}"></label>
     <label>Amount (₦)<input id="amount" type="number" min="1" step="100" required value="${item.amount}"></label>
     <label>Billing Cycle<select id="frequency">
       <option value="monthly" ${item.frequency === 'monthly' ? 'selected' : ''}>Monthly</option>
       <option value="weekly" ${item.frequency === 'weekly' ? 'selected' : ''}>Weekly</option>
       <option value="quarterly" ${item.frequency === 'quarterly' ? 'selected' : ''}>Quarterly</option>
       <option value="annually" ${item.frequency === 'annually' || item.frequency === 'yearly' ? 'selected' : ''}>Annually</option>
     </select></label>
     <label>Category<select id="category">${catOptions}</select></label>
     <label>Next Due Date<input id="due_date" type="date" value="${safe((item.due_date || '').slice(0, 10))}"></label>
     <label><input type="checkbox" id="is_essential" ${item.is_essential ? 'checked' : ''} /> This is an essential living cost</label>`,
    async () => {
      const data = {
        name: $('name').value.trim(),
        amount: Number($('amount').value),
        frequency: $('frequency').value,
        category: $('category').value,
        due_date: $('due_date').value,
        is_essential: $('is_essential').checked
      };

      const res = await call(`/bills/${billId}/`, { method: 'PUT', body: JSON.stringify(data) });
      const idx = bills.findIndex(b => String(b.id) === String(billId));
      if (idx >= 0) bills[idx] = res;
      renderBillsList();
    }
  );
}

if ($('addBillBtn')) $('addBillBtn').onclick = openAddBill;

/* ========================================================
   PHASE 5: SAVINGS GOALS, EMERGENCY FUND & AJO
   ======================================================== */
function renderEmergencyFund() {
  if (!$('emergencyMonths')) return;
  const plan = emergencyFundPlan || { monthly_essential_expense: 120000, target_months: 3, current_saved: 240000 };
  const months = Number(plan.target_months || 3);
  const cost = Number(plan.monthly_essential_expense || 0);
  const target = Number(plan.target_amount || (months * cost));
  const current = Number(plan.current_saved || plan.current_amount || 0);
  const pct = Math.min(100, Math.round((current / (target || 1)) * 100));
  const rem = Math.max(0, target - current);

  $('emergencyMonths').textContent = `${months} Months`;
  $('emergencyMonthlyCost').textContent = cash(cost);
  $('emergencyTarget').textContent = cash(target);
  $('emergencyCurrent').textContent = cash(current);
  if ($('emergencyBar')) $('emergencyBar').style.width = `${pct}%`;

  if ($('emergencyPace')) $('emergencyPace').textContent = `${cash(plan.monthly_savings_pace || 0)} / mo`;
  if ($('emergencyRemaining')) $('emergencyRemaining').textContent = cash(rem);
  if ($('emergencyEstDate')) {
    if (plan.is_funded || rem <= 0) {
      $('emergencyEstDate').textContent = 'Fully funded! 🎉';
    } else if (plan.estimated_completion_date) {
      $('emergencyEstDate').textContent = `Est. ${plan.estimated_completion_date}`;
    } else {
      $('emergencyEstDate').textContent = 'Pace estimate unavailable';
    }
  }
}

function openEditEmergencyFund() {
  const plan = emergencyFundPlan || { monthly_essential_expense: 120000, target_months: 3, current_saved: 240000 };
  entry(
    'Update Emergency Fund Cushion',
    `<label>Target Cushion Duration (1 to 6 Months)<input id="target_months" type="number" min="1" max="6" value="${plan.target_months || 3}" required></label>
     <label>Estimated Monthly Essential Expenses (₦)<input id="monthly_cost" type="number" min="1000" step="500" value="${plan.monthly_essential_expense || 120000}" required></label>
     <label>Current Emergency Savings Buffer (₦)<input id="current_saved" type="number" min="0" step="500" value="${plan.current_saved || 0}" required></label>`,
    async () => {
      const data = {
        target_months: Number($('target_months').value),
        monthly_essential_expense: Number($('monthly_cost').value),
        current_saved: Number($('current_saved').value)
      };

      emergencyFundPlan = await call('/emergency-fund/', { method: 'POST', body: JSON.stringify(data) });
      renderEmergencyFund();
    }
  );
}

if ($('editEmergencyFundBtn')) $('editEmergencyFundBtn').onclick = openEditEmergencyFund;

/* --- Ajo & Esusu Rotational Group Savings --- */
function renderAjoList() {
  if (!$('ajoGroupsList')) return;
  if (!ajoGroups.length) {
    $('ajoGroupsList').innerHTML = '<div class="empty">No Ajo or Esusu groups tracked yet. Track your group turn, monthly pool, and collection schedule here. (Record-keeping only).</div>';
    return;
  }

  $('ajoGroupsList').innerHTML = ajoGroups.map(g => {
    const contribution = Number(g.contribution_amount || g.monthly_contribution || 0);
    const members = Number(g.total_members || 1);
    const pool = Number(g.payout_amount || (contribution * members));
    const turn = g.my_position || g.payout_turn || 1;
    const freq = g.cycle_frequency || g.frequency || 'Monthly';
    const payoutDate = g.expected_payout_date || 'N/A';

    return `
      <div class="ajo-card">
        <div class="ajo-card-top">
          <div>
            <h4>${safe(g.name)}</h4>
            <span class="ajo-frequency">${safe(freq)} ${safe(g.group_type || 'rotational')} group</span>
          </div>
          <span class="badge ${g.status === 'active' || g.is_active ? 'badge-normal' : 'badge-warning'}">${safe(g.status || 'Active')}</span>
        </div>
        <div class="ajo-numbers">
          <div><small>CONTRIBUTION</small><strong>${cash(contribution)}</strong></div>
          <div><small>MEMBERS</small><strong>${members}</strong></div>
          <div><small>TOTAL POOL</small><strong>${cash(pool)}</strong></div>
          <div><small>MY PAYOUT TURN</small><strong>Turn #${turn}</strong></div>
        </div>
        <div class="ajo-footer">
          <small class="disclaimer">Expected Payout: <b>${safe(payoutDate)}</b> (Record-keeping only)</small>
          <div class="tx-actions">
            <button type="button" class="action-btn delete delete-ajo-btn" data-id="${safe(g.id)}" title="Delete group">🗑️</button>
          </div>
        </div>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.delete-ajo-btn').forEach(b => {
    b.onclick = () => confirmDelete('ajo', b.dataset.id);
  });
}

function openAddAjoGroup() {
  entry(
    'Add Ajo / Esusu Rotational Group',
    `<label>Group Name<input id="name" required placeholder="e.g. Techies Q1 Ajo, Market Club"></label>
     <label>Group Type<select id="group_type">
       <option value="ajo">Ajo (Rotational)</option>
       <option value="esusu">Esusu</option>
       <option value="cooperative">Cooperative Society</option>
       <option value="other">Other Group Savings</option>
     </select></label>
     <label>My Contribution per Cycle (₦)<input id="amount" type="number" min="100" step="100" required placeholder="50000"></label>
     <label>Cycle Frequency<select id="frequency">
       <option value="monthly">Monthly</option>
       <option value="weekly">Weekly</option>
       <option value="daily">Daily</option>
       <option value="bi-weekly">Bi-weekly</option>
     </select></label>
     <label>Total Number of Members<input id="total_members" type="number" min="2" max="100" value="10" required></label>
     <label>My Payout Slot / Turn #<input id="payout_turn" type="number" min="1" max="100" value="3" required></label>
     <label>Cycle Start Date<input id="start_date" type="date" value="${new Date().toISOString().slice(0, 10)}"></label>`,
    async () => {
      const data = {
        name: $('name').value.trim(),
        group_type: $('group_type').value,
        contribution_amount: Number($('amount').value),
        cycle_frequency: $('frequency').value,
        total_members: Number($('total_members').value),
        my_position: Number($('payout_turn').value),
        start_date: $('start_date').value,
        is_active: true
      };

      const saved = await call('/ajo/', { method: 'POST', body: JSON.stringify(data) });
      ajoGroups.push(saved);
      renderAjoList();
    }
  );
}

if ($('addAjoBtn')) $('addAjoBtn').onclick = openAddAjoGroup;

/* --- Financial Consistency Challenges (Phase 5) --- */
function renderChallengesList() {
  const container = $('challengesList');
  if (!container) return;

  if (!challengesList || !challengesList.length) {
    container.innerHTML = `
      <div class="empty" style="grid-column: 1 / -1; padding: 1.25rem;">
        No active consistency challenges yet. Click "+ Join Challenge" above to start a 7-day, 30-day, or 52-week streak!
      </div>
    `;
    return;
  }

  container.innerHTML = challengesList.map(c => {
    const streak = Number(c.current_streak || 0);
    const target = Number(c.target_days || 30);
    const pct = Math.min(100, Math.round((streak / target) * 100));
    const isCompleted = c.status === 'completed' || streak >= target;

    return `
      <div class="challenge-card">
        <div class="challenge-card-top">
          <div>
            <div class="challenge-title">${safe(c.title)}</div>
            <span class="challenge-type-badge">${safe(c.challenge_type || 'Savings Streak')}</span>
          </div>
          <span class="badge ${isCompleted ? 'badge-normal' : 'badge-warning'}">
            ${isCompleted ? '✓ Completed' : `${streak} / ${target} Days`}
          </span>
        </div>
        <div class="challenge-streak-box">
          <span class="streak-pill">🔥 ${streak} Day Streak</span>
          <span style="font-size: 11px; color: var(--muted);">${pct}% completed</span>
        </div>
        <div class="challenge-progress-bar">
          <div class="challenge-progress-fill" style="width: ${pct}%;"></div>
        </div>
        <div class="challenge-card-footer">
          <small style="color: var(--muted); font-size: 10px;">Builds daily habit · Does not move money</small>
          <button type="button" class="checkin-btn checkin-action-btn" data-id="${safe(c.id)}" ${isCompleted ? 'disabled' : ''}>
            ${isCompleted ? 'Completed 🏆' : '✓ Check-in Today'}
          </button>
        </div>
      </div>
    `;
  }).join('');

  container.querySelectorAll('.checkin-action-btn').forEach(btn => {
    btn.onclick = async () => {
      const chId = btn.dataset.id;
      try {
        btn.disabled = true;
        btn.textContent = 'Checking in...';
        const res = await call(`/challenges/${chId}/checkin/`, { method: 'POST', body: JSON.stringify({}) });
        const item = challengesList.find(x => String(x.id) === String(chId));
        if (item) {
          item.current_streak = res.current_streak;
          item.status = res.status;
        }
        renderChallengesList();
        alert(res.message || 'Check-in successful!');
      } catch (err) {
        alert(err.message || 'Could not record check-in.');
        renderChallengesList();
      }
    };
  });
}

if ($('openAddChallengeBtn')) {
  $('openAddChallengeBtn').onclick = () => {
    $('challengeCustomTitle').value = '';
    $('challengeMessage').textContent = '';
    $('challengeDialog').showModal();
  };
}

if ($('challengeClose')) $('challengeClose').onclick = () => $('challengeDialog').close();

if ($('challengeForm')) {
  $('challengeForm').onsubmit = async e => {
    e.preventDefault();
    const sel = $('challengeTypeSelect');
    const opt = sel.options[sel.selectedIndex];
    const ctype = sel.value;
    const days = Number(opt.dataset.days || 30);
    const title = ($('challengeCustomTitle').value || '').trim() || opt.dataset.title;

    try {
      $('challengeSubmitBtn').disabled = true;
      const res = await call('/challenges/', {
        method: 'POST',
        body: JSON.stringify({ challenge_type: ctype, title, target_days: days })
      });
      challengesList.push(res);
      $('challengeDialog').close();
      renderChallengesList();
    } catch (err) {
      $('challengeMessage').textContent = err.message || 'Error creating challenge.';
    } finally {
      $('challengeSubmitBtn').disabled = false;
    }
  };
}

/* --- Standard Savings Goals --- */
function renderGoalsList() {
  const activeList = goals.filter(g => !g.is_completed && Number(g.current_amount || 0) < Number(g.target_amount || 1));
  const completedList = goals.filter(g => g.is_completed || Number(g.current_amount || 0) >= Number(g.target_amount || 1));

  $('activeGoalsCount').textContent = activeList.length;
  $('completedGoalsCount').textContent = completedList.length;

  const displayList = currentGoalTab === 'active' ? activeList : completedList;
  const totalSaved = goals.reduce((s, g) => s + Number(g.current_amount || 0), 0);
  const totalTarget = goals.reduce((s, g) => s + Number(g.target_amount || 0), 0);

  $('goalsCount').textContent = goals.length;
  $('goalsTotalSaved').textContent = cash(totalSaved);
  $('goalsTotalTarget').textContent = cash(totalTarget);

  if (!displayList.length) {
    $('goalsFullList').innerHTML = `<div class="empty">No ${currentGoalTab} savings goals found.</div>`;
    return;
  }

  $('goalsFullList').innerHTML = displayList.map(g => {
    const cur = Number(g.current_amount || 0);
    const tgt = Number(g.target_amount || 1);
    const pct = Math.min(100, Math.round((cur / tgt) * 100));
    const rem = Math.max(0, tgt - cur);
    const isCompleted = g.is_completed || cur >= tgt;

    return `
      <div class="goal-card-full">
        <div class="goal-card-header">
          <h4>${safe(g.name)}</h4>
          <span class="${isCompleted ? 'badge-normal' : 'badge-warning'}">${isCompleted ? '✓ Completed' : `${pct}% reached`}</span>
        </div>
        <div class="goal-card-numbers">
          <span>Saved: <strong>${cash(cur)}</strong></span>
          <span>Target: <strong>${cash(tgt)}</strong></span>
        </div>
        <div class="goal-bar-full">
          <span style="width: ${pct}%"></span>
        </div>
        <div class="goal-card-footer">
          <span>${rem > 0 ? `${cash(rem)} remaining` : 'Goal achieved!'}</span>
          <span>Target: ${safe(g.target_date || 'Ongoing')}</span>
        </div>
        <div class="goal-card-actions">
          <button type="button" class="mini-action-btn primary-action add-contrib-btn" data-id="${safe(g.id)}">+ Record Contribution</button>
          <button type="button" class="mini-action-btn view-contrib-btn" data-id="${safe(g.id)}">History</button>
          <button type="button" class="action-btn edit-goal-btn" data-id="${safe(g.id)}" title="Edit goal">✏️</button>
          <button type="button" class="action-btn delete delete-goal-btn" data-id="${safe(g.id)}" title="Delete goal">🗑️</button>
        </div>
      </div>
    `;
  }).join('');

  document.querySelectorAll('.add-contrib-btn').forEach(b => {
    b.onclick = () => openAddContribution(b.dataset.id);
  });
  document.querySelectorAll('.view-contrib-btn').forEach(b => {
    b.onclick = () => openContributionHistory(b.dataset.id);
  });
  document.querySelectorAll('.edit-goal-btn').forEach(b => {
    b.onclick = () => openEditGoal(b.dataset.id);
  });
  document.querySelectorAll('.delete-goal-btn').forEach(b => {
    b.onclick = () => confirmDelete('goal', b.dataset.id);
  });
}

document.querySelectorAll('[data-goal-tab]').forEach(btn => {
  btn.onclick = () => {
    currentGoalTab = btn.dataset.goalTab;
    document.querySelectorAll('[data-goal-tab]').forEach(b => b.classList.toggle('active', b === btn));
    renderGoalsList();
  };
});

/* ========================================================
   PHASE 6: "CAN I AFFORD IT?" SIMULATOR & LOAN CALCULATOR
   ======================================================== */
function updateAffordabilityFormDefaults() {
  if (!$('affordPrice')) return;
  const ym = new Date().toISOString().slice(0, 7);
  const monthTx = tx.filter(t => (t.transaction_date || '').startsWith(ym));
  const monthInc = monthTx.filter(t => t.kind === 'income').reduce((s, t) => s + Number(t.amount || 0), 0);
  const monthExp = monthTx.filter(t => t.kind === 'expense').reduce((s, t) => s + Number(t.amount || 0), 0);

  const summary = calculateSharedSummary();
  const bal = summary.availableBalance;

  let upcomingBills = monthExp;
  if (Array.isArray(bills) && bills.length > 0) {
    const activeEssBills = bills.filter(b => b.is_active && b.is_essential !== false);
    if (activeEssBills.length > 0) {
      upcomingBills = activeEssBills.reduce((s, b) => s + Number(b.amount || 0), 0);
    }
  }

  const affordBalEl = $('affordBalance');
  if (affordBalEl && (!affordBalEl.value || affordBalEl.dataset?.touched !== 'true')) {
    affordBalEl.value = bal;
  }
  const affordIncEl = $('affordIncome');
  if (affordIncEl && (!affordIncEl.value || affordIncEl.dataset?.touched !== 'true')) {
    affordIncEl.value = monthInc;
  }
  const affordExpEl = $('affordExpenses');
  if (affordExpEl && (!affordExpEl.value || affordExpEl.dataset?.touched !== 'true')) {
    affordExpEl.value = upcomingBills;
  }
}

['affordPrice', 'affordBalance', 'affordIncome', 'affordExpenses'].forEach(id => {
  const el = $(id);
  if (el) el.addEventListener('input', () => { el.dataset.touched = 'true'; });
});

if ($('affordForm')) {
  $('affordForm').onsubmit = async e => {
    e.preventDefault();
    const price = Number($('affordPrice').value) || 0;
    const bal = Number($('affordBalance').value) || 0;
    const inc = Number($('affordIncome').value) || 0;
    const ess = Number($('affordExpenses').value) || 0;

    let res;
    try {
      res = await call('/affordability-check/', {
        method: 'POST',
        body: JSON.stringify({
          purchase_price: price,
          available_balance: bal,
          expected_income: inc,
          upcoming_essential_expenses: ess
        })
      });
    } catch (err) {
      console.warn('API affordability check error, falling back locally:', err);
    }

    if (!res) {
      const post_balance = bal - price;
      const total_projected = bal - price + inc;
      const safety_buffer = total_projected - ess;
      let verdict = 'comfortable';
      let title = 'Comfortable & Safe';
      let msg = 'You can comfortably afford this purchase without compromising your upcoming commitments or safety buffer.';

      if (safety_buffer < 0) {
        verdict = 'high_risk';
        title = 'High Risk of Overextension';
        msg = 'This purchase would compromise upcoming essential commitments (rent, bills, food). We suggest postponing or saving for it.';
      } else if (post_balance < 0) {
        verdict = 'moderate_risk';
        title = 'Moderate Risk (Income Dependent)';
        msg = 'You cannot afford this with cash on hand today; it relies entirely on your expected income arriving on schedule.';
      } else if (safety_buffer < (ess * 0.25)) {
        verdict = 'tight';
        title = 'Feasible but Very Tight';
        msg = 'You can cover this, but it leaves less than 25% safety buffer for unexpected Nigerian emergencies.';
      }

      res = {
        post_purchase_balance: post_balance,
        estimated_safety_buffer: safety_buffer,
        verdict,
        verdict_title: title,
        verdict_message: msg
      };
    }

    const box = $('affordVerdictBox');
    box.className = `afford-verdict-box ${res.verdict}`;
    $('affordVerdictTitle').textContent = res.verdict_title;
    $('affordVerdictMsg').textContent = res.verdict_message;
    $('affordPostCash').textContent = cash(res.post_purchase_balance);
    $('affordSafetyBuffer').textContent = cash(res.estimated_safety_buffer);
  };
}

/* --- Dual Loan Calculator --- */
function calculateLoanLocal() {
  if (!$('loanPrincipal')) return;
  const P = Number($('loanPrincipal').value) || 100000;
  const rate = Number($('loanRate').value) || 0;
  const durationMonths = Number($('loanDuration').value) || 12;
  const frequency = $('loanFrequency').value || 'monthly';
  const method = $('loanMethod').value || 'reducing';

  const n_periods = frequency === 'weekly' ? Math.max(1, Math.round(durationMonths * 52 / 12)) : durationMonths;
  const periods_per_year = frequency === 'weekly' ? 52 : 12;
  const r = (rate / 100) / periods_per_year;

  let periodicPayment = 0;
  let totalInterest = 0;
  let totalPayment = 0;
  const schedule = [];

  if (method === 'flat') {
    const years = durationMonths / 12;
    totalInterest = Math.round((P * (rate / 100) * years) * 100) / 100;
    totalPayment = P + totalInterest;
    periodicPayment = Math.round((totalPayment / n_periods) * 100) / 100;
    const periodicPrincipal = Math.round((P / n_periods) * 100) / 100;
    const periodicInterest = Math.round((totalInterest / n_periods) * 100) / 100;

    let balance = P;
    for (let i = 1; i <= n_periods; i++) {
      const startBal = balance;
      let prPaid = periodicPrincipal;
      let pmt = periodicPayment;
      let endBal = Math.max(0, startBal - prPaid);

      if (i === n_periods) {
        prPaid = startBal;
        endBal = 0;
        pmt = prPaid + periodicInterest;
      }
      balance = endBal;
      schedule.push({
        period: i,
        starting_balance: startBal,
        payment: pmt,
        principal: prPaid,
        interest: periodicInterest,
        ending_balance: endBal
      });
    }
  } else {
    if (r === 0) {
      periodicPayment = Math.round((P / n_periods) * 100) / 100;
    } else {
      const factor = Math.pow(1 + r, n_periods);
      periodicPayment = Math.round((P * (r * factor) / (factor - 1)) * 100) / 100;
    }

    let balance = P;
    let interestAcc = 0;
    for (let i = 1; i <= n_periods; i++) {
      const startBal = balance;
      const interestCharge = Math.round((startBal * r) * 100) / 100;
      let prPaid = periodicPayment - interestCharge;
      let pmt = periodicPayment;
      let endBal = Math.max(0, startBal - prPaid);

      if (i === n_periods || prPaid > startBal) {
        prPaid = startBal;
        endBal = 0;
        pmt = prPaid + interestCharge;
      }
      interestAcc += interestCharge;
      balance = endBal;
      schedule.push({
        period: i,
        starting_balance: startBal,
        payment: pmt,
        principal: prPaid,
        interest: interestCharge,
        ending_balance: endBal
      });
    }
    totalInterest = Math.round(interestAcc * 100) / 100;
    totalPayment = P + totalInterest;
  }

  $('loanPaymentLabel').textContent = `ESTIMATED ${frequency.toUpperCase()} REPAYMENT`;
  $('loanPeriodicPayment').textContent = cash(periodicPayment);
  $('loanTotalInterest').textContent = cash(totalInterest);
  $('loanTotalPayment').textContent = cash(totalPayment);

  $('loanScheduleBody').innerHTML = schedule.map(row => `
    <tr>
      <td>${row.period}</td>
      <td>${cash(row.starting_balance)}</td>
      <td><strong>${cash(row.payment)}</strong></td>
      <td>${cash(row.principal)}</td>
      <td>${cash(row.interest)}</td>
      <td>${cash(row.ending_balance)}</td>
    </tr>
  `).join('');
}

document.querySelectorAll('.preset-btn').forEach(btn => {
  btn.onclick = () => {
    $('loanDuration').value = btn.dataset.preset;
    document.querySelectorAll('.preset-btn').forEach(b => b.classList.toggle('active', b === btn));
    calculateLoanLocal();
  };
});

if ($('loanForm')) {
  $('loanForm').onsubmit = e => {
    e.preventDefault();
    calculateLoanLocal();
  };
}
['loanPrincipal', 'loanRate', 'loanDuration', 'loanFrequency', 'loanMethod'].forEach(id => {
  const el = $(id);
  if (el) {
    el.addEventListener('change', calculateLoanLocal);
    el.addEventListener('input', calculateLoanLocal);
  }
});

/* --- Saved Loan Scenarios (Phase 6) --- */
async function loadLoanScenarios() {
  try {
    const list = await call('/loan-calculator/scenarios/');
    if (Array.isArray(list)) {
      loanScenariosList = list;
      renderSavedLoanScenarios();
    }
  } catch (err) {
    console.warn('Could not load loan scenarios:', err);
  }
}

function renderSavedLoanScenarios() {
  const container = $('savedLoanScenariosList');
  if (!container) return;

  if (!loanScenariosList || loanScenariosList.length === 0) {
    container.innerHTML = '<div class="empty">No saved loan scenarios yet. Calculate a loan above and click "Save Scenario".</div>';
    return;
  }

  container.innerHTML = loanScenariosList.map(sc => `
    <div class="scenario-card" data-scenario-id="${escapeHtml(String(sc.id))}">
      <div class="scenario-card-header">
        <h5>${escapeHtml(sc.name || 'Loan Scenario')}</h5>
        <span class="scenario-card-badge">${escapeHtml(sc.method || 'reducing')}</span>
      </div>
      <div class="scenario-card-stats">
        <div>
          <small>Principal</small>
          <strong>${cash(sc.principal)}</strong>
        </div>
        <div>
          <small>Rate / Term</small>
          <strong>${sc.annual_rate}% (${sc.duration_months}m)</strong>
        </div>
        <div>
          <small>${(sc.frequency || 'monthly').toUpperCase()} PAYMENT</small>
          <strong class="text-indigo">${cash(sc.periodic_payment)}</strong>
        </div>
        <div>
          <small>Total Interest</small>
          <strong>${cash(sc.total_interest)}</strong>
        </div>
      </div>
      <div class="scenario-card-actions">
        <button type="button" class="secondary small load-scenario-btn" data-id="${escapeHtml(String(sc.id))}">Load into Form</button>
        <button type="button" class="danger-btn small delete-scenario-btn" data-id="${escapeHtml(String(sc.id))}">Delete</button>
      </div>
    </div>
  `).join('');

  container.querySelectorAll('.load-scenario-btn').forEach(btn => {
    btn.onclick = () => {
      const scen = loanScenariosList.find(s => String(s.id) === String(btn.dataset.id));
      if (scen) {
        if ($('loanPrincipal')) $('loanPrincipal').value = scen.principal;
        if ($('loanRate')) $('loanRate').value = scen.annual_rate;
        if ($('loanDuration')) $('loanDuration').value = scen.duration_months;
        if ($('loanFrequency')) $('loanFrequency').value = scen.frequency || 'monthly';
        if ($('loanMethod')) $('loanMethod').value = scen.method || 'reducing';
        document.querySelectorAll('.preset-btn').forEach(b => b.classList.toggle('active', b.dataset.preset == scen.duration_months));
        calculateLoanLocal();
        showToast('Loan scenario loaded into calculator.');
      }
    };
  });

  container.querySelectorAll('.delete-scenario-btn').forEach(btn => {
    btn.onclick = async () => {
      if (!confirm('Are you sure you want to delete this saved loan scenario?')) return;
      try {
        await call(`/loan-calculator/scenarios/${btn.dataset.id}/`, { method: 'DELETE' });
        loanScenariosList = loanScenariosList.filter(s => String(s.id) !== String(btn.dataset.id));
        renderSavedLoanScenarios();
        showToast('Saved scenario deleted.');
      } catch (err) {
        showToast('Failed to delete scenario: ' + (err.message || err), 'error');
      }
    };
  });
}

if ($('saveLoanScenarioBtn')) {
  $('saveLoanScenarioBtn').onclick = () => {
    if ($('saveScenarioDialog')) {
      const p = $('loanPrincipal') ? $('loanPrincipal').value : '';
      const r = $('loanRate') ? $('loanRate').value : '';
      const m = $('loanMethod') ? $('loanMethod').value : 'reducing';
      if ($('scenarioNameInput')) {
        $('scenarioNameInput').value = `${m === 'flat' ? 'Flat' : 'Reducing'} ₦${Number(p).toLocaleString()} @ ${r}%`;
      }
      $('saveScenarioDialog').showModal();
    }
  };
}

if ($('saveScenarioClose')) {
  $('saveScenarioClose').onclick = () => $('saveScenarioDialog').close();
}

if ($('saveScenarioForm')) {
  $('saveScenarioForm').onsubmit = async e => {
    e.preventDefault();
    const name = $('scenarioNameInput').value.trim() || 'My Loan Scenario';
    const principal = Number($('loanPrincipal').value) || 0;
    const rate = Number($('loanRate').value) || 0;
    const duration = Number($('loanDuration').value) || 12;
    const freq = $('loanFrequency').value || 'monthly';
    const method = $('loanMethod').value || 'reducing';

    try {
      const saved = await call('/loan-calculator/scenarios/', {
        method: 'POST',
        body: JSON.stringify({
          name,
          principal,
          annual_rate: rate,
          duration_months: duration,
          frequency: freq,
          method
        })
      });
      if (saved && saved.id) {
        loanScenariosList.unshift(saved);
        renderSavedLoanScenarios();
        showToast('Scenario saved successfully!');
        $('saveScenarioDialog').close();
      }
    } catch (err) {
      showToast('Failed to save scenario: ' + (err.message || err), 'error');
    }
  };
}

/* ========================================================
   PHASE 7: REPORTS, BUSINESS SCOPE & HEALTH SCORE
   ======================================================== */
let currentEduCategory = 'all';

function renderReports() {
  const ym = new Date().toISOString().slice(0, 7);
  const today = new Date();
  const ymPrev = new Date(today.getFullYear(), today.getMonth() - 1, 1).toISOString().slice(0, 7);
  const ninetyDaysAgo = new Date(Date.now() - 90 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  const thisYear = new Date().getFullYear().toString();

  let filtered = [...tx];
  if (reportRangeVal === 'this_month') {
    filtered = filtered.filter(t => (t.transaction_date || '').startsWith(ym));
  } else if (reportRangeVal === 'last_month') {
    filtered = filtered.filter(t => (t.transaction_date || '').startsWith(ymPrev));
  } else if (reportRangeVal === 'last_90_days') {
    filtered = filtered.filter(t => (t.transaction_date || '') >= ninetyDaysAgo);
  } else if (reportRangeVal === 'this_year') {
    filtered = filtered.filter(t => (t.transaction_date || '').startsWith(thisYear));
  }

  const inc = filtered.filter(t => t.kind === 'income').reduce((s, t) => s + Number(t.amount || 0), 0);
  const out = filtered.filter(t => t.kind === 'expense').reduce((s, t) => s + Number(t.amount || 0), 0);
  const net = inc - out;
  const savingsRate = inc > 0 ? Math.max(0, Math.round((net / inc) * 100)) : 0;

  $('repSavingsRate').textContent = `${savingsRate}%`;
  $('repNetCashflow').textContent = cash(net);

  const expList = filtered.filter(t => t.kind === 'expense');
  const catTotals = {};
  expList.forEach(t => {
    catTotals[t.category] = (catTotals[t.category] || 0) + Number(t.amount || 0);
  });

  const sortedCats = Object.entries(catTotals).sort((a, b) => b[1] - a[1]);
  const totalExp = Object.values(catTotals).reduce((a, b) => a + b, 0) || 1;

  if (sortedCats.length > 0) {
    $('repTopExpense').textContent = safe(sortedCats[0][0]);
    $('repTopExpenseAmount').textContent = `${cash(sortedCats[0][1])} (${Math.round((sortedCats[0][1] / totalExp) * 100)}%)`;
  } else {
    $('repTopExpense').textContent = 'None yet';
    $('repTopExpenseAmount').textContent = '₦0.00';
  }

  if (sortedCats.length === 0) {
    $('repCategoryBreakdown').innerHTML = '<div class="empty">No expenses recorded for this period.</div>';
  } else {
    $('repCategoryBreakdown').innerHTML = sortedCats.map(([cat, amt]) => {
      const share = Math.round((amt / totalExp) * 100);
      return `
        <div class="cat-breakdown-item">
          <div class="cat-header">
            <span>${safe(cat)}</span>
            <strong>${cash(amt)} (${share}%)</strong>
          </div>
          <div class="cat-bar">
            <span style="width: ${share}%"></span>
          </div>
        </div>
      `;
    }).join('');
  }

  // Business Scope Performance Breakdown
  const bizTx = tx.filter(t => t.scope === 'business');
  const bizRev = bizTx.filter(t => t.kind === 'income').reduce((s, t) => s + Number(t.amount || 0), 0);
  const bizExp = bizTx.filter(t => t.kind === 'expense').reduce((s, t) => s + Number(t.amount || 0), 0);
  const bizProfit = bizRev - bizExp;

  if ($('bizRevenueDisplay')) $('bizRevenueDisplay').textContent = cash(bizRev);
  if ($('bizExpensesDisplay')) $('bizExpensesDisplay').textContent = cash(bizExp);
  if ($('bizProfitDisplay')) {
    $('bizProfitDisplay').textContent = cash(bizProfit);
    $('bizProfitDisplay').className = bizProfit >= 0 ? 'text-green' : 'text-danger';
  }

  // Irregular Income Forecasting Card
  const incomeTx = tx.filter(t => t.kind === 'income' && t.status !== 'pending_review' && t.status !== 'excluded');
  const monthInflows = {};
  incomeTx.forEach(t => {
    const m = (t.transaction_date || '').slice(0, 7);
    if (m) monthInflows[m] = (monthInflows[m] || 0) + Number(t.amount || 0);
  });
  const distinctMonths = Object.keys(monthInflows).length;
  if ($('forecastConfidenceBadge')) {
    if (distinctMonths < 2) {
      $('forecastConfidenceBadge').textContent = 'Thin Data';
      $('forecastConfidenceBadge').className = 'badge-normal';
      if ($('forecastInflowDisplay')) $('forecastInflowDisplay').textContent = cash(Object.values(monthInflows).reduce((a, b) => a + b, 0));
      if ($('forecastBufferDisplay')) $('forecastBufferDisplay').textContent = '₦0.00';
      if ($('forecastVolatilityDisplay')) $('forecastVolatilityDisplay').textContent = 'Undetermined';
      if ($('forecastVolatilityDesc')) $('forecastVolatilityDesc').textContent = 'Need income across at least 2 distinct months';
      if ($('forecastBasisText')) $('forecastBasisText').textContent = 'Record income in 2 distinct months for trend projections';
    } else {
      const vals = Object.values(monthInflows);
      const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
      const sortedMonths = Object.keys(monthInflows).sort();
      const recent = monthInflows[sortedMonths[sortedMonths.length - 1]];
      const prev = monthInflows[sortedMonths[sortedMonths.length - 2]];
      const proj = (recent * 0.55) + (prev * 0.45);
      const spread = Math.max(...vals) - Math.min(...vals);
      const volRatio = avg > 0 ? (spread / avg) : 0;
      let volRating = 'Moderate';
      let volDesc = 'Income varies moderately across months (commissions / contracts)';
      let bufferMult = 1.5;
      if (volRatio > 0.7) {
        volRating = 'High';
        volDesc = 'Significant monthly income swings (freelance / trading)';
        bufferMult = 2.0;
      } else if (volRatio <= 0.3) {
        volRating = 'Low';
        volDesc = 'Relatively steady and predictable inflows (salary / retainer)';
        bufferMult = 1.0;
      }
      $('forecastConfidenceBadge').textContent = distinctMonths >= 4 ? 'Substantial Confidence' : 'Moderate Confidence';
      $('forecastConfidenceBadge').className = 'badge-normal';
      if ($('forecastInflowDisplay')) $('forecastInflowDisplay').textContent = cash(proj);
      if ($('forecastBufferDisplay')) $('forecastBufferDisplay').textContent = cash(avg * bufferMult);
      if ($('forecastVolatilityDisplay')) $('forecastVolatilityDisplay').textContent = volRating;
      if ($('forecastVolatilityDesc')) $('forecastVolatilityDesc').textContent = volDesc;
      if ($('forecastBasisText')) $('forecastBasisText').textContent = `Based on ${distinctMonths} recorded months weighted average`;
    }
  }

  // Monthly Comparison Bars
  if ($('repMonthlyTrendBars')) {
    const monthlyMap = {};
    tx.forEach(t => {
      const m = (t.transaction_date || '').slice(0, 7);
      if (!m || t.status === 'pending_review' || t.status === 'excluded' || t.kind === 'transfer' || t.kind === 'savings_contribution') return;
      if (!monthlyMap[m]) monthlyMap[m] = { income: 0, expense: 0 };
      if (t.kind === 'income') monthlyMap[m].income += Number(t.amount || 0);
      else if (t.kind === 'expense') monthlyMap[m].expense += Number(t.amount || 0);
      else if (t.kind === 'refund') monthlyMap[m].expense -= Number(t.amount || 0);
    });

    const months = Object.keys(monthlyMap).sort().slice(-6);
    if (months.length === 0) {
      $('repMonthlyTrendBars').innerHTML = '<div class="empty">No monthly comparison data yet.</div>';
    } else {
      let maxVal = 1;
      months.forEach(m => {
        maxVal = Math.max(maxVal, monthlyMap[m].income, monthlyMap[m].expense);
      });

      $('repMonthlyTrendBars').innerHTML = months.map(m => {
        const d = monthlyMap[m];
        const inPct = Math.min(100, Math.round((d.income / maxVal) * 100));
        const outPct = Math.min(100, Math.round((d.expense / maxVal) * 100));
        const netMonth = d.income - d.expense;
        return `
          <div class="monthly-trend-row">
            <div class="monthly-trend-header">
              <span><b>${m}</b></span>
              <span class="${netMonth >= 0 ? 'text-green' : 'text-danger'}">Net: ${cash(netMonth)}</span>
            </div>
            <div class="monthly-trend-bars-pair">
              <div class="trend-bar-wrap">
                <span class="trend-bar-label">Inflow</span>
                <div class="trend-bar-track"><div class="trend-bar-fill inflow" style="width:${inPct}%"></div></div>
                <span>${cash(d.income)}</span>
              </div>
              <div class="trend-bar-wrap">
                <span class="trend-bar-label">Outflow</span>
                <div class="trend-bar-track"><div class="trend-bar-fill outflow" style="width:${outPct}%"></div></div>
                <span>${cash(d.expense)}</span>
              </div>
            </div>
          </div>
        `;
      }).join('');
    }
  }

  // Rule-based Insights with Fact / Estimate / Suggestion tags
  const insightsList = [];
  insightsList.push({
    tag: 'Fact',
    icon: '📊',
    title: `Recorded Cashflow (${reportRangeVal.replace('_', ' ').toUpperCase()})`,
    text: `Income: ${cash(inc)} | Expenses: ${cash(out)} | Net Cash Flow: ${cash(net)}.`
  });

  insightsList.push({
    tag: 'Fact',
    icon: '💼',
    title: 'Business Scope Performance',
    text: `Business Revenue: ${cash(bizRev)} | Operating Costs: ${cash(bizExp)} | Net Profit: ${cash(bizProfit)} (transfers excluded).`
  });

  if (sortedCats.length > 0) {
    const topCatName = sortedCats[0][0];
    const topCatAmt = sortedCats[0][1];
    const topShare = Math.round((topCatAmt / totalExp) * 100);
    if (topShare >= 40) {
      insightsList.push({
        tag: 'Estimate',
        icon: '⚠️',
        title: `Spending Concentration: ${safe(topCatName)}`,
        text: `${safe(topCatName)} makes up ${topShare}% of your total expenses this period. High concentration in a single category can strain savings resilience.`
      });
    }
  }

  if (savingsRate >= 20) {
    insightsList.push({
      tag: 'Fact',
      icon: '🌟',
      title: 'Healthy Savings Rate',
      text: `You saved ${savingsRate}% of recorded income this period, meeting the recommended 20% personal finance benchmark.`
    });
  } else if (savingsRate > 0) {
    insightsList.push({
      tag: 'Suggestion',
      icon: '💡',
      title: 'Pacing towards 20% Savings',
      text: `Your current savings rate is ${savingsRate}%. Trimming discretionary expenses could help you reach the 20% benchmark.`
    });
  } else {
    insightsList.push({
      tag: 'Estimate',
      icon: '⚠️',
      title: 'Deficit Alert',
      text: 'Recorded expenses exceeded income this period. Consider establishing category budget caps to protect reserves.'
    });
  }

  insightsList.push({
    tag: 'Suggestion',
    icon: '🛡️',
    title: 'Emergency Cushion Recommendation',
    text: 'Maintain at least 3 months of essential expenses in a dedicated emergency fund before committing to speculative investments.'
  });

  if ($('repInsightsList')) {
    $('repInsightsList').innerHTML = insightsList.map(i => `
      <div class="insight-item">
        <div class="insight-icon">${i.icon}</div>
        <div class="insight-text">
          <span class="insight-tag ${i.tag.toLowerCase()}">${i.tag}</span>
          <b>${i.title}</b>
          <p>${i.text}</p>
        </div>
      </div>
    `).join('');
  }
}

if ($('reportRangeFilter')) {
  $('reportRangeFilter').onchange = e => {
    reportRangeVal = e.target.value;
    renderReports();
  };
}

/* --- Export Buttons (PDF & CSV) --- */
function getExportUrl(format) {
  let url = `${API}/reports/export/?format=${format}`;
  const ym = new Date().toISOString().slice(0, 7);
  const today = new Date();
  const ymPrev = new Date(today.getFullYear(), today.getMonth() - 1, 1).toISOString().slice(0, 7);
  if (reportRangeVal === 'this_month') {
    url += `&start_date=${ym}-01`;
  } else if (reportRangeVal === 'last_month') {
    url += `&start_date=${ymPrev}-01`;
  }
  return url;
}

if ($('exportPdfBtn')) {
  $('exportPdfBtn').onclick = () => {
    window.open(getExportUrl('pdf'), '_blank');
  };
}

if ($('exportCsvBtn')) {
  $('exportCsvBtn').onclick = () => {
    if (session) {
      window.open(getExportUrl('csv'), '_blank');
      return;
    }

    const escapeCell = val => {
      if (val === null || val === undefined) return '""';
      const s = String(val);
      const safeVal = (s.length > 0 && ['=', '+', '-', '@', '\t', '\r'].includes(s[0])) ? `'${s}` : s;
      return `"${safeVal.replace(/"/g, '""')}"`;
    };

    const headersRow = ['Transaction Date', 'Type', 'Scope', 'Source', 'Category', 'Description', 'Amount (NGN)', 'Created At'];
    const rows = tx.map(t => [
      escapeCell(t.transaction_date),
      escapeCell(t.kind),
      escapeCell(t.scope || 'personal'),
      escapeCell(t.source || 'manual'),
      escapeCell(t.category),
      escapeCell(t.description),
      escapeCell(Number(t.amount || 0).toFixed(2)),
      escapeCell(t.created_at || t.transaction_date)
    ]);

    const csvContent = [headersRow.join(','), ...rows.map(r => r.join(','))].join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `naijapocket_transactions_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  };
}

/* --- 100-Point Transparent Financial Health Guide --- */
function renderHealthScore() {
  if (!$('healthScoreDisplay')) return;

  const realTx = tx.filter(t => t.kind in { income: 1, expense: 1 });
  if (realTx.length < 3) {
    if ($('overviewHealthBadge')) $('overviewHealthBadge').textContent = 'Building Data';
    if ($('overviewHealthNote')) $('overviewHealthNote').textContent = 'Log at least 3 transactions to unlock your Financial Health Score.';
    $('healthScoreDisplay').textContent = '--';
    $('healthBandBadge').textContent = 'Building Data';
    $('healthBandBadge').className = 'badge-normal';
    $('healthCommentary').textContent = 'Record at least 3 transactions to see your habits reflected here without judgment.';
    $('healthPillarsContainer').innerHTML = '<div class="empty">Log regular transactions to unlock pillar breakdowns.</div>';
    return;
  }

  const allInc = realTx.filter(t => t.kind === 'income').reduce((s, t) => s + Number(t.amount || 0), 0);
  const allExp = realTx.filter(t => t.kind === 'expense').reduce((s, t) => s + Number(t.amount || 0), 0);

  let p1 = 8;
  if (allInc > 0) {
    const ratio = allExp / allInc;
    if (ratio <= 0.60) p1 = 20;
    else if (ratio <= 0.80) p1 = 16;
    else if (ratio <= 1.00) p1 = 12;
    else p1 = 6;
  }

  const p2 = bud.length > 0 ? 18 : 10;
  const net = allInc - allExp;
  const p3 = net > 0 ? 18 : (net === 0 ? 12 : 8);
  const hasEmergencyGoal = goals.some(g => (g.name || '').toLowerCase().includes('emergency'));
  const p4 = hasEmergencyGoal ? 18 : (goals.length > 0 ? 14 : 8);
  const p5 = bills.length > 0 ? 18 : 14;

  const total = p1 + p2 + p3 + p4 + p5;
  let band = 'Good Financial Resilience';
  let badgeClass = 'badge-normal';
  let commentary = 'Solid financial foundation. Keeping an eye on recurring commitments will push you even higher.';

  if (total >= 80) {
    band = 'Excellent Financial Flow';
    commentary = 'Superb financial habits! Your spending is well balanced and you have proactive savings plans.';
  } else if (total < 40) {
    band = 'Needs Attention';
    badgeClass = 'badge-danger';
    commentary = 'Expenses are currently exceeding recorded income. Setting a few simple budget caps will help regain control.';
  } else if (total < 60) {
    band = 'Developing Habits';
    badgeClass = 'badge-warning';
    commentary = 'You have recorded your numbers, which is the crucial first step. Focus on building a small emergency cushion.';
  }

  if ($('overviewHealthBadge')) $('overviewHealthBadge').textContent = `${total}/100 · ${band}`;
  if ($('overviewHealthNote')) $('overviewHealthNote').textContent = commentary;

  $('healthScoreDisplay').textContent = `${total} / 100`;
  $('healthBandBadge').textContent = band;
  $('healthBandBadge').className = badgeClass;
  $('healthCommentary').textContent = commentary;

  const pillars = [
    { label: 'Spending Discipline', score: p1, max: 20, desc: 'Balance between living expenses and income' },
    { label: 'Budget Performance', score: p2, max: 20, desc: 'Category control and spending limits' },
    { label: 'Savings Consistency', score: p3, max: 20, desc: 'Positive net cashflow and goal growth' },
    { label: 'Emergency Cushion', score: p4, max: 20, desc: 'Dedicated safety buffer for unexpected shocks' },
    { label: 'Bills & Obligations', score: p5, max: 20, desc: 'Regular management of essential living costs' }
  ];

  $('healthPillarsContainer').innerHTML = pillars.map(p => {
    const pct = Math.round((p.score / p.max) * 100);
    return `
      <div class="pillar-row">
        <div class="pillar-label">
          <span><b>${p.label}</b> — ${p.desc}</span>
          <strong>${p.score} / ${p.max}</strong>
        </div>
        <div class="budget-bar"><span style="width: ${pct}%"></span></div>
      </div>
    `;
  }).join('');
}

/* ========================================================
   EDUCATION CENTRE (PHASE 7 NIGERIAN-FIRST)
   ======================================================== */
function renderEducation() {
  if (!$('educationLessonsGrid')) return;
  const filtered = currentEduCategory === 'all'
    ? DEFAULT_LESSONS
    : DEFAULT_LESSONS.filter(l => (l.category || '').toLowerCase() === currentEduCategory.toLowerCase());

  if (filtered.length === 0) {
    $('educationLessonsGrid').innerHTML = '<div class="empty">No lessons found in this topic.</div>';
    return;
  }

  $('educationLessonsGrid').innerHTML = filtered.map(l => `
    <div class="education-card" data-lesson-id="${escapeHtml(l.id)}">
      <div class="edu-tag-bar">
        <span class="edu-tag">${escapeHtml(l.category)}</span>
        <span class="education-time">${escapeHtml(l.read_time)}</span>
      </div>
      <h4>${escapeHtml(l.title)}</h4>
      <p>${escapeHtml(l.summary)}</p>
      <div class="education-takeaway">
        <strong>Key takeaway:</strong>
        <p>${escapeHtml(l.takeaway)}</p>
      </div>
      <button type="button" class="secondary small read-lesson-btn" style="margin-top:auto;" data-id="${escapeHtml(l.id)}">Read Lesson 📖</button>
    </div>
  `).join('');

  document.querySelectorAll('.read-lesson-btn').forEach(btn => {
    btn.onclick = () => {
      const lesson = DEFAULT_LESSONS.find(l => l.id === btn.dataset.id);
      if (lesson && $('educationLessonDialog')) {
        if ($('eduLessonCategory')) $('eduLessonCategory').textContent = lesson.category.toUpperCase();
        if ($('eduLessonTitle')) $('eduLessonTitle').textContent = lesson.title;
        if ($('eduLessonMeta')) $('eduLessonMeta').textContent = `${lesson.read_time} · Educational Guide`;
        if ($('eduLessonContent')) {
          $('eduLessonContent').innerHTML = `
            <p><strong>Overview:</strong> ${escapeHtml(lesson.summary)}</p>
            <p style="margin-top:12px;">${escapeHtml(lesson.content || lesson.takeaway)}</p>
            <div style="background:#F0EFFF; border:1px solid #DDD9FE; border-radius:10px; padding:14px; margin-top:16px;">
              <strong style="color:var(--indigo);">Key Actionable Takeaway:</strong>
              <p style="margin:4px 0 0 0; color:#3730A3;">${escapeHtml(lesson.takeaway)}</p>
            </div>
          `;
        }
        $('educationLessonDialog').showModal();
      }
    };
  });
}

document.querySelectorAll('[data-edu-cat]').forEach(btn => {
  btn.onclick = () => {
    currentEduCategory = btn.dataset.eduCat;
    document.querySelectorAll('[data-edu-cat]').forEach(b => b.classList.toggle('active', b === btn));
    renderEducation();
  };
});

if ($('educationLessonClose')) {
  $('educationLessonClose').onclick = () => $('educationLessonDialog').close();
}
if ($('eduLessonDoneBtn')) {
  $('eduLessonDoneBtn').onclick = () => $('educationLessonDialog').close();
}

/* ========================================================
   POCKET COACH AI ASSISTANT (DATA TOOLS & SOURCE AWARE)
   ======================================================== */
function updateCoachConsentUI() {
  if (!$('coachConsentBanner')) return;
  $('coachConsentBanner').classList.toggle('hidden', coachConsent);
  if ($('manageCoachConsentBtn')) {
    $('manageCoachConsentBtn').textContent = coachConsent ? 'Revoke Consent' : 'Grant Consent';
  }
}

if ($('manageCoachConsentBtn')) {
  $('manageCoachConsentBtn').onclick = () => {
    coachConsent = !coachConsent;
    updateCoachConsentUI();
    const msg = coachConsent
      ? 'Consent granted. Pocket Coach is now permitted to analyze your recorded numbers.'
      : 'Consent revoked. Pocket Coach will no longer analyze your private transactions.';
    appendCoachMessage('system', msg);
  };
}

function appendCoachMessage(sender, text) {
  if (!$('coachChatLogs')) return;
  const div = document.createElement('div');
  div.className = `coach-msg ${sender}`;
  if (sender === 'user') {
    div.innerHTML = `<b>You:</b> ${safe(text)}`;
  } else {
    const formatted = safe(text)
      .replace(/\[Recorded Fact\]/g, '<span class="coach-tag fact">[Recorded Fact]</span>')
      .replace(/\[Estimate\]/g, '<span class="coach-tag estimate">[Estimate]</span>')
      .replace(/\[Suggestion\]/g, '<span class="coach-tag suggestion">[Suggestion]</span>');
    div.innerHTML = `<b>Pocket Coach:</b> ${formatted}`;
  }
  $('coachChatLogs').appendChild(div);
  $('coachChatLogs').scrollTop = $('coachChatLogs').scrollHeight;
}

if ($('coachChatForm')) {
  $('coachChatForm').onsubmit = async e => {
    e.preventDefault();
    const input = $('coachQuestionInput');
    const q = input.value.trim();
    if (!q) return;

    appendCoachMessage('user', q);
    input.value = '';

    if (!coachConsent) {
      appendCoachMessage('system', 'Consent required: Please grant consent above to enable Pocket Coach to analyze your recorded financial data.');
      return;
    }

    try {
      const res = await call('/pocket-coach/', { method: 'POST', body: JSON.stringify({ question: q }) });
      appendCoachMessage('coach', res.answer);
      return;
    } catch (err) {
      console.warn('Backend coach call failed, using local assistant:', err);
    }

    // Local simulated assistant with source awareness
    const qLower = q.toLowerCase();
    const summary = calculateSharedSummary();
    const ym = new Date().toISOString().slice(0, 7);
    const monthTx = tx.filter(t => (t.transaction_date || '').startsWith(ym));
    const monthInc = monthTx.filter(t => t.kind === 'income').reduce((s, t) => s + Number(t.amount || 0), 0);
    const monthExp = monthTx.filter(t => t.kind === 'expense').reduce((s, t) => s + Number(t.amount || 0), 0);

    const thinNotice = tx.length < 5
      ? ' [Estimate] Note: This answer is based strictly on what you recorded in NaijaPocket. If you have unrecorded cash purchases, your actual spending may differ.'
      : '';

    let reply = '';
    if (qLower.includes('inflation') || qLower.includes('price')) {
      reply = `[External Economic Context] According to official World Bank indicators, annual CPI inflation in Nigeria is approximately 32.7%. [Recorded Fact] Your own recorded expenses this month total ${cash(monthExp)}.${thinNotice} [Suggestion] Shift to bi-weekly grocery budgeting and inventory non-perishable essentials to shield purchasing power against market price shifts.`;
    } else if (qLower.includes('dollar') || qLower.includes('forex') || qLower.includes('fx') || qLower.includes('exchange')) {
      reply = `[External Market Context] Current official exchange rates via ExchangeRate-API stand at approximately ₦1,600 per USD. [Recorded Fact] Your liquid accounts hold ${cash(summary.availableBalance)} in recorded Naira.${thinNotice} [Suggestion] Review how foreign-denominated subscriptions or purchases impact your monthly discretionary spending.`;
    } else if (qLower.includes('crypto') || qLower.includes('bitcoin')) {
      reply = `[External Market Context] Digital assets remain highly volatile (Bitcoin ~$90,000+ reference via CoinGecko). [Educational Notice] NaijaPocket is an independent record-keeping platform and does not offer crypto trading or custody. [Suggestion] Never keep short-term living expenses in speculative digital assets; keep at least 3 to 6 months in liquid guaranteed emergency savings.`;
    } else if (qLower.includes('spend') || qLower.includes('expense') || qLower.includes('how much')) {
      reply = `[Recorded Fact] You have recorded a total of ${cash(monthExp)} in expenses this month (${ym}) across ${monthTx.filter(t => t.kind === 'expense').length} items. [Estimate] Your calculated available liquid balance across recorded accounts stands at ${cash(summary.availableBalance)}.${thinNotice} [Suggestion] Review discretionary bills or check category budget limits to prevent overspending.`;
    } else if (qLower.includes('afford') || qLower.includes('buy')) {
      reply = `[Recorded Fact] Your available liquid balance is ${cash(summary.availableBalance)}. [Estimate] Based on your recorded monthly obligations of ${cash(monthExp)}, an unplanned expense may affect your safety cushion.${thinNotice} [Suggestion] Use our "Can I Afford It?" Purchase Simulator under Loans to test the exact figure.`;
    } else if (qLower.includes('ajo') || qLower.includes('esusu')) {
      reply = `[Recorded Fact] You have ${ajoGroups.length} rotational Ajo group(s) tracked. [Estimate] Remember that NaijaPocket acts purely as an independent record-keeping tool.${thinNotice} [Suggestion] Always verify contribution receipts with your group coordinator.`;
    } else {
      reply = `[Recorded Fact] You have recorded ${tx.length} transactions (${summary.sourceCounts.manual || 0} manual, ${summary.sourceCounts.cash || 0} cash, ${summary.sourceCounts.statement_import || 0} imported). [Estimate] Your financial health score reflects active habit tracking.${thinNotice} [Suggestion] Continue logging irregular income promptly and maintain an emergency buffer of at least 3 months.`;
    }

    appendCoachMessage('coach', reply);
  };
}

/* ========================================================
   MODAL DIALOG ENTRY (ADD & EDIT ITEMS)
   ======================================================== */
async function entry(title, fields, onSubmitHandler) {
  $('entryTitle').textContent = title;
  $('fields').innerHTML = fields;
  $('entryMessage').textContent = '';
  const submitBtn = $('entrySubmitBtn') || $('entryForm').querySelector('button[type="submit"]');
  if (submitBtn) {
    submitBtn.disabled = false;
    submitBtn.textContent = 'Save';
  }
  $('entry').showModal();

  $('entryForm').onsubmit = async e => {
    e.preventDefault();
    if (submitBtn && submitBtn.disabled) return;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = 'Saving…';
    }
    try {
      await onSubmitHandler();
      $('entry').close();
      render();
    } catch (err) {
      $('entryMessage').textContent = err.message || 'An error occurred.';
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Save';
      }
    }
  };
}

if ($('close')) $('close').onclick = () => $('entry').close();

/* --- Add Transaction --- */
const openAddTx = () => {
  const catOptions = (categoriesList.length ? categoriesList : DEFAULT_CATEGORIES)
    .map(c => `<option value="${safe(c.name)}">${safe(c.name)} (${c.kind})</option>`).join('');

  const accOptions = accounts.map(a => `<option value="${safe(a.id)}">${safe(a.name)}</option>`).join('') || '<option value="">Default Account</option>';

  const incSrcOptions = '<option value="">None / General Income</option>' +
    incomeSourcesList.map(s => `<option value="${safe(s.id)}">${safe(s.name)} (${s.frequency})</option>`).join('');

  entry(
    'Add transaction',
    `<label>Account<select id="accSelect">${accOptions}</select></label>
     <label>Scope<select id="scope"><option value="personal">Personal</option><option value="business">Business</option></select></label>
     <label>Type<select id="kind"><option value="expense">Expense</option><option value="income">Income</option><option value="transfer">Internal Transfer (⇄)</option></select></label>
     <label id="destAccLabel" class="hidden">Transfer To (Destination Account)<select id="destAccSelect">${accOptions}</select></label>
     <label id="sourceIdLabel" class="hidden">Income Stream (Source)<select id="sourceIdSelect">${incSrcOptions}</select></label>
     <label>Amount (₦)<input id="amount" type="number" min="0.01" step="any" required placeholder="5000.00"></label>
     <label>Payment Method
       <select id="paymentMethod">
         <option value="bank_transfer" selected>Bank Transfer (Transfer/NIP)</option>
         <option value="debit_card">Debit Card</option>
         <option value="cash">Cash</option>
         <option value="ussd">USSD</option>
         <option value="pos">POS Terminal</option>
         <option value="mobile_money">Mobile Money (OPay / PalmPay)</option>
         <option value="cheque">Cheque</option>
         <option value="other">Other</option>
       </select>
     </label>
     <label>Category<select id="category">${catOptions}</select></label>
     <label>Description<input id="description" placeholder="e.g. Lunch, Client Invoice, Transfer to Savings" required></label>
     <label>Notes (Optional)<input id="notes" placeholder="Additional details or reference"></label>
     <label>Date<input id="date" type="date" value="${new Date().toISOString().slice(0, 10)}"></label>`,
    async () => {
      const amtVal = Number($('amount').value);
      if (!amtVal || amtVal <= 0) {
        throw new Error('Please enter a valid positive transaction amount.');
      }
      const data = {
        account_id: $('accSelect').value || null,
        destination_account_id: $('kind').value === 'transfer' ? ($('destAccSelect').value || null) : null,
        source_id: $('kind').value === 'income' ? ($('sourceIdSelect').value || null) : null,
        scope: $('scope').value,
        kind: $('kind').value,
        source: 'manual',
        amount: amtVal,
        category: $('category').value,
        description: $('description').value,
        payment_method: $('paymentMethod') ? $('paymentMethod').value : 'bank_transfer',
        notes: $('notes') ? $('notes').value : '',
        transaction_date: $('date').value || new Date().toISOString().slice(0, 10)
      };

      const created = await call('/transactions/', { method: 'POST', body: JSON.stringify(data) });
      tx.unshift(created);
    }
  );

  setTimeout(() => {
    const kSelect = $('kind');
    if (kSelect) {
      kSelect.onchange = () => {
        if ($('destAccLabel')) $('destAccLabel').classList.toggle('hidden', kSelect.value !== 'transfer');
        if ($('sourceIdLabel')) $('sourceIdLabel').classList.toggle('hidden', kSelect.value !== 'income');
      };
    }
  }, 50);
};

/* --- Edit Transaction --- */
function openEditTransaction(txId) {
  const item = tx.find(t => String(t.id) === String(txId));
  if (!item) return;

  const catOptions = (categoriesList.length ? categoriesList : DEFAULT_CATEGORIES)
    .map(c => `<option value="${safe(c.name)}" ${c.name === item.category ? 'selected' : ''}>${safe(c.name)} (${c.kind})</option>`).join('');

  const accOptions = accounts.map(a => `<option value="${safe(a.id)}" ${a.id === item.account_id ? 'selected' : ''}>${safe(a.name)}</option>`).join('');

  const incSrcOptions = '<option value="">None / General Income</option>' +
    incomeSourcesList.map(s => `<option value="${safe(s.id)}" ${s.id === item.source_id ? 'selected' : ''}>${safe(s.name)} (${s.frequency})</option>`).join('');

  const curPm = item.payment_method || 'bank_transfer';

  entry(
    'Edit transaction',
    `<label>Account<select id="accSelect">${accOptions}</select></label>
     <label>Scope<select id="scope">
       <option value="personal" ${(item.scope || 'personal') === 'personal' ? 'selected' : ''}>Personal</option>
       <option value="business" ${item.scope === 'business' ? 'selected' : ''}>Business</option>
     </select></label>
     <label>Type<select id="kind">
       <option value="expense" ${item.kind === 'expense' ? 'selected' : ''}>Expense</option>
       <option value="income" ${item.kind === 'income' ? 'selected' : ''}>Income</option>
       <option value="transfer" ${item.kind === 'transfer' ? 'selected' : ''}>Internal Transfer (⇄)</option>
     </select></label>
     <label id="sourceIdLabel" class="${item.kind === 'income' ? '' : 'hidden'}">Income Stream (Source)<select id="sourceIdSelect">${incSrcOptions}</select></label>
     <label>Amount (₦)<input id="amount" type="number" min="0.01" step="any" value="${item.amount}" required></label>
     <label>Payment Method
       <select id="paymentMethod">
         <option value="bank_transfer" ${curPm === 'bank_transfer' ? 'selected' : ''}>Bank Transfer (Transfer/NIP)</option>
         <option value="debit_card" ${curPm === 'debit_card' ? 'selected' : ''}>Debit Card</option>
         <option value="cash" ${curPm === 'cash' ? 'selected' : ''}>Cash</option>
         <option value="ussd" ${curPm === 'ussd' ? 'selected' : ''}>USSD</option>
         <option value="pos" ${curPm === 'pos' ? 'selected' : ''}>POS Terminal</option>
         <option value="mobile_money" ${curPm === 'mobile_money' ? 'selected' : ''}>Mobile Money (OPay / PalmPay)</option>
         <option value="cheque" ${curPm === 'cheque' ? 'selected' : ''}>Cheque</option>
         <option value="other" ${curPm === 'other' ? 'selected' : ''}>Other</option>
       </select>
     </label>
     <label>Category<select id="category">${catOptions}</select></label>
     <label>Description<input id="description" value="${safe(item.description || '')}" required></label>
     <label>Notes (Optional)<input id="notes" value="${safe(item.notes || '')}"></label>
     <label>Date<input id="date" type="date" value="${safe(item.transaction_date || '')}"></label>`,
    async () => {
      const amtVal = Number($('amount').value);
      if (!amtVal || amtVal <= 0) {
        throw new Error('Please enter a valid positive transaction amount.');
      }
      const updates = {
        account_id: $('accSelect').value || null,
        source_id: $('kind').value === 'income' ? ($('sourceIdSelect').value || null) : null,
        scope: $('scope').value,
        kind: $('kind').value,
        amount: amtVal,
        category: $('category').value,
        description: $('description').value,
        payment_method: $('paymentMethod') ? $('paymentMethod').value : 'bank_transfer',
        notes: $('notes') ? $('notes').value : '',
        transaction_date: $('date').value
      };

      const res = await call(`/transactions/${txId}/`, { method: 'PUT', body: JSON.stringify(updates) });
      Object.assign(item, res);
    }
  );

  setTimeout(() => {
    const kSelect = $('kind');
    if (kSelect) {
      kSelect.onchange = () => {
        if ($('sourceIdLabel')) $('sourceIdLabel').classList.toggle('hidden', kSelect.value !== 'income');
      };
    }
  }, 50);
}

/* --- Add Budget --- */
const openAddBudget = (prefillCat = '', prefillAmount = '') => {
  const catOptions = (categoriesList.length ? categoriesList : DEFAULT_CATEGORIES)
    .filter(c => c.kind === 'expense')
    .map(c => `<option value="${safe(c.name)}" ${c.name === prefillCat ? 'selected' : ''}>${safe(c.name)}</option>`).join('');

  entry(
    'Create budget',
    `<label>Category<select id="category">${catOptions}</select></label>
     <label>Monthly Limit (₦)<input id="amount" type="number" min="1" step="100" required placeholder="50000" value="${prefillAmount || ''}"></label>
     <label>Month<input id="month" type="date" value="${currentBudgetMonth}-01"></label>`,
    async () => {
      const data = {
        category: $('category').value,
        amount: Number($('amount').value),
        month: ($('month').value || currentBudgetMonth).slice(0, 7) + '-01'
      };

      const saved = await call('/budgets/', { method: 'POST', body: JSON.stringify(data) });
      const existingIdx = bud.findIndex(b => b.id === saved.id);
      if (existingIdx >= 0) bud[existingIdx] = saved;
      else bud.push(saved);
      renderBudgetsList();
    }
  );
};

/* --- Edit Budget --- */
function openEditBudget(budId) {
  const item = bud.find(b => String(b.id) === String(budId));
  if (!item) return;

  entry(
    'Edit budget limit',
    `<label>Category: <strong>${safe(item.category)}</strong></label>
     <label>Monthly Limit (₦)<input id="amount" type="number" min="1" step="100" value="${item.amount}" required></label>`,
    async () => {
      const updates = { amount: Number($('amount').value) };
      const res = await call(`/budgets/${budId}/`, { method: 'PUT', body: JSON.stringify(updates) });
      item.amount = res.amount;
      renderBudgetsList();
    }
  );
}

/* --- Add Savings Goal --- */
const openAddGoal = () => {
  entry(
    'Create savings goal',
    `<label>Goal Name<input id="name" required placeholder="Emergency Fund, Tech Upgrade..."></label>
     <label>Target Amount (₦)<input id="target" type="number" min="1" step="100" required placeholder="500000"></label>
     <label>Initial Saved Amount (₦)<input id="current" type="number" min="0" value="0"></label>
     <label>Target Date<input id="date" type="date"></label>`,
    async () => {
      const data = {
        name: $('name').value,
        target_amount: Number($('target').value),
        current_amount: Number($('current').value || 0),
        target_date: $('date').value || null,
        is_completed: Number($('current').value || 0) >= Number($('target').value)
      };

      const saved = await call('/savings-goals/', { method: 'POST', body: JSON.stringify(data) });
      goals.push(saved);
    }
  );
};

/* --- Edit Savings Goal --- */
function openEditGoal(goalId) {
  const item = goals.find(g => String(g.id) === String(goalId));
  if (!item) return;

  entry(
    'Edit savings goal',
    `<label>Goal Name<input id="name" value="${safe(item.name)}" required></label>
     <label>Target Amount (₦)<input id="target" type="number" min="1" step="100" value="${item.target_amount}" required></label>
     <label>Target Date<input id="date" type="date" value="${safe(item.target_date || '')}"></label>`,
    async () => {
      const updates = {
        name: $('name').value,
        target_amount: Number($('target').value),
        target_date: $('date').value || null
      };

      const res = await call(`/savings-goals/${goalId}/`, { method: 'PUT', body: JSON.stringify(updates) });
      Object.assign(item, res);
    }
  );
}

/* --- Record Contribution Modal (Phase 5) --- */
function openAddContribution(goalId) {
  const goal = goals.find(g => String(g.id) === String(goalId));
  if (!goal) return;

  $('contribGoalName').textContent = `Record Contribution for: ${goal.name}`;
  $('contribDate').value = new Date().toISOString().slice(0, 10);
  $('contribAmount').value = '';
  $('contribNote').value = '';
  $('contribMessage').textContent = '';
  $('contribDialog').showModal();

  $('contribForm').onsubmit = async e => {
    e.preventDefault();
    const amt = Number($('contribAmount').value);
    const dateVal = $('contribDate').value || new Date().toISOString().slice(0, 10);
    const noteVal = $('contribNote').value || '';

    try {
      const res = await call(`/savings-goals/${goalId}/contributions/`, {
        method: 'POST',
        body: JSON.stringify({ amount: amt, note: noteVal, contribution_date: dateVal })
      });
      goal.current_amount = res.new_current_amount;
      goal.is_completed = res.is_completed;

      $('contribDialog').close();
      render();
    } catch (err) {
      $('contribMessage').textContent = err.message;
    }
  };
}
if ($('contribClose')) $('contribClose').onclick = () => $('contribDialog').close();

/* --- View Contribution History Modal (Phase 5) --- */
async function openContributionHistory(goalId) {
  const goal = goals.find(g => String(g.id) === String(goalId));
  if (!goal) return;

  $('historyGoalTitle').textContent = `History: ${goal.name}`;
  $('historyGoalSubtitle').textContent = `Saved: ${cash(goal.current_amount)} of ${cash(goal.target_amount)}`;

  let list = [];
  try {
    list = await call(`/savings-goals/${goalId}/contributions/`);
  } catch (err) {
    list = [];
  }

  if (!list.length) {
    $('historyListContainer').innerHTML = '<div class="empty">No contributions recorded yet.</div>';
  } else {
    $('historyListContainer').innerHTML = list.map(c => `
      <div class="history-item">
        <div>
          <strong>+${cash(c.amount)}</strong>
          <span style="display:block; font-size:10px; color:#888;">${safe(c.note || 'Savings contribution')}</span>
        </div>
        <div class="history-item-actions">
          <span style="font-size:11px; color:#686B80;">${safe(c.contribution_date)}</span>
          <button type="button" class="action-btn delete delete-contrib-btn" data-goal-id="${safe(goalId)}" data-contrib-id="${safe(c.id)}" title="Delete contribution">🗑️</button>
        </div>
      </div>
    `).join('');

    $('historyListContainer').querySelectorAll('.delete-contrib-btn').forEach(b => {
      b.onclick = async () => {
        if (!confirm('Are you sure you want to remove this contribution record? Your goal progress will be updated.')) return;
        try {
          const res = await call(`/savings-goals/${b.dataset.goalId}/contributions/${b.dataset.contribId}/`, { method: 'DELETE' });
          goal.current_amount = res.new_current_amount;
          goal.is_completed = res.is_completed;
          render();
          openContributionHistory(goalId);
        } catch (err) {
          alert(err.message || 'Error deleting contribution.');
        }
      };
    });
  }

  $('historyDialog').showModal();
}
if ($('historyClose')) $('historyClose').onclick = () => $('historyDialog').close();

/* ========================================================
   DELETE CONFIRMATION DIALOG (ALL ENTITIES)
   ======================================================== */
function confirmDelete(entityType, entityId) {
  let title = 'Delete item';
  let msg = 'Are you sure you want to delete this record?';

  if (entityType === 'transaction') {
    title = 'Delete Transaction';
    msg = 'This will remove the transaction record and recalculate your balance.';
  } else if (entityType === 'budget') {
    title = 'Delete Monthly Budget';
    msg = 'This category spending limit will be removed for the selected month.';
  } else if (entityType === 'goal') {
    title = 'Delete Savings Goal';
    msg = 'This goal and its recorded contribution history will be permanently deleted.';
  } else if (entityType === 'bill') {
    title = 'Delete Recurring Bill';
    msg = 'This bill or subscription will be removed from your commitment schedule.';
  } else if (entityType === 'ajo') {
    title = 'Delete Ajo / Esusu Group';
    msg = 'This rotational group tracking record will be deleted.';
  } else if (entityType === 'income_source') {
    title = 'Delete Income Stream';
    msg = 'This will deactivate the income stream. Past transactions linked to this stream will remain intact.';
  }

  $('confirmTitle').textContent = title;
  $('confirmMessage').textContent = msg;

  pendingConfirmAction = async () => {
    if (entityType === 'transaction') {
      await call(`/transactions/${entityId}/`, { method: 'DELETE' });
      tx = tx.filter(t => String(t.id) !== String(entityId));
    } else if (entityType === 'income_source') {
      await call(`/income-sources/${entityId}/`, { method: 'DELETE' });
      incomeSourcesList = incomeSourcesList.filter(s => String(s.id) !== String(entityId));
      populateIncomeSourceDropdowns();
    } else if (entityType === 'budget') {
      await call(`/budgets/${entityId}/`, { method: 'DELETE' });
      bud = bud.filter(b => String(b.id) !== String(entityId));
    } else if (entityType === 'goal') {
      await call(`/savings-goals/${entityId}/`, { method: 'DELETE' });
      goals = goals.filter(g => String(g.id) !== String(entityId));
    } else if (entityType === 'bill') {
      await call(`/bills/${entityId}/`, { method: 'DELETE' });
      bills = bills.filter(b => String(b.id) !== String(entityId));
    } else if (entityType === 'ajo') {
      await call(`/ajo/${entityId}/`, { method: 'DELETE' });
      ajoGroups = ajoGroups.filter(a => String(a.id) !== String(entityId));
    }
  };

  $('confirmDialog').showModal();
}

if ($('confirmCancelBtn')) {
  $('confirmCancelBtn').onclick = () => {
    pendingConfirmAction = null;
    $('confirmDialog').close();
  };
}

if ($('confirmOkBtn')) {
  $('confirmOkBtn').onclick = async () => {
    if (pendingConfirmAction) {
      await pendingConfirmAction();
      pendingConfirmAction = null;
    }
    $('confirmDialog').close();
    render();
  };
}

/* Hook up Add buttons */
if ($('addTx')) $('addTx').onclick = openAddTx;
if ($('addTxFull')) $('addTxFull').onclick = openAddTx;
if ($('addBudget')) $('addBudget').onclick = openAddBudget;
if ($('addBudgetFull')) $('addBudgetFull').onclick = openAddBudget;
if ($('addGoal')) $('addGoal').onclick = openAddGoal;
if ($('addGoalFull')) $('addGoalFull').onclick = openAddGoal;

/* ========================================================
   PHASE 7B: PUBLIC BLOG & MARKET INTELLIGENCE
   ======================================================== */
let activeBlogCategory = '';
let activeBlogTab = 'all';
let currentBlogArticles = [];
let blogPage = 1;
let currentArticleForSharing = null;

async function loadPublicBlog(category = activeBlogCategory, search = '', tab = activeBlogTab, append = false) {
  activeBlogCategory = category;
  activeBlogTab = tab;
  const grid = $('publicBlogGrid');
  if (!grid) return;

  if (!append) {
    blogPage = 1;
    grid.innerHTML = '<div style="color:var(--muted);padding:20px;grid-column:1/-1;text-align:center;">Loading editorial articles...</div>';
  }

  try {
    const params = new URLSearchParams();
    params.append('page', blogPage);
    params.append('limit', 6);
    if (category) params.append('category', category);
    if (search) params.append('search', search);
    if (tab === 'featured') params.append('featured', 'true');

    const r = await fetch(`${API}/blog/articles/?${params.toString()}`);
    const d = await r.json();
    const fetched = d.articles || [];

    if (append) {
      currentBlogArticles = [...currentBlogArticles, ...fetched];
    } else {
      currentBlogArticles = fetched;
    }

    renderBlogArticles(currentBlogArticles, 'publicBlogGrid');

    // Manage Load More button visibility
    const loadMoreBtn = $('blogLoadMoreBtn');
    if (loadMoreBtn) {
      if (d.page < d.total_pages) {
        loadMoreBtn.classList.remove('hidden');
        loadMoreBtn.textContent = `Load More Articles (${d.total - currentBlogArticles.length} remaining) ↓`;
      } else {
        loadMoreBtn.classList.add('hidden');
      }
    }
  } catch (err) {
    if (!append) {
      grid.innerHTML = '<div class="panel" style="padding:24px;text-align:center;color:var(--muted);grid-column:1/-1;">NaijaPocket Editorial articles will be available shortly.</div>';
    }
  }
}

// Blog filter tabs event listeners
if ($('publicBlogFilterTabs')) {
  $('publicBlogFilterTabs').querySelectorAll('.blog-tab').forEach(btn => {
    btn.onclick = () => {
      $('publicBlogFilterTabs').querySelectorAll('.blog-tab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const searchVal = $('publicBlogSearch') ? $('publicBlogSearch').value.trim() : '';
      loadPublicBlog(activeBlogCategory, searchVal, btn.dataset.tab, false);
    };
  });
}

// Load more button listener
if ($('blogLoadMoreBtn')) {
  $('blogLoadMoreBtn').onclick = () => {
    blogPage += 1;
    const searchVal = $('publicBlogSearch') ? $('publicBlogSearch').value.trim() : '';
    loadPublicBlog(activeBlogCategory, searchVal, activeBlogTab, true);
  };
}

async function loadBlogCategories() {
  const container = $('publicBlogCategoryPills');
  if (!container) return;

  try {
    const r = await fetch(`${API}/blog/categories/`);
    const d = await r.json();
    const categories = d.categories || [];

    let html = `<button type="button" class="category-pill ${!activeBlogCategory ? 'active' : ''}" data-cat="">All Categories</button>`;
    categories.forEach(c => {
      html += `<button type="button" class="category-pill ${activeBlogCategory === c.slug ? 'active' : ''}" data-cat="${c.slug}">${escapeHtml(c.name)}</button>`;
    });
    container.innerHTML = html;

    // Attach click handlers
    container.querySelectorAll('.category-pill').forEach(btn => {
      btn.onclick = () => {
        container.querySelectorAll('.category-pill').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const searchVal = $('publicBlogSearch') ? $('publicBlogSearch').value.trim() : '';
        loadPublicBlog(btn.dataset.cat, searchVal, activeBlogTab, false);
      };
    });

    // Populate in-app select if available
    const inAppSelect = $('inAppBlogCategorySelect');
    if (inAppSelect) {
      let optHtml = '<option value="">All Categories</option>';
      categories.forEach(c => {
        optHtml += `<option value="${c.slug}">${escapeHtml(c.name)}</option>`;
      });
      inAppSelect.innerHTML = optHtml;
      inAppSelect.onchange = () => loadInAppBlog(inAppSelect.value);
    }
  } catch (err) {
    console.warn('Failed to load blog categories:', err);
  }
}

function renderBlogArticles(articles, containerId) {
  const container = $(containerId);
  if (!container) return;

  if (!articles.length) {
    container.innerHTML = '<div style="padding:30px;color:var(--muted);text-align:center;grid-column:1/-1;">No articles found matching your criteria.</div>';
    return;
  }

  container.innerHTML = articles.map(a => {
    const pubDate = a.published_at ? new Date(a.published_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : 'Editorial';
    const typeLabel = a.content_type === 'ai_explainer' ? 'AI Explainer (Reviewed)' : (a.content_type === 'external_news' ? 'Market News' : 'Original Guide');

    return `
      <article class="blog-card" onclick="openBlogArticle('${a.slug}')">
        <div>
          <div class="blog-card-badges">
            <span class="badge-cat">${escapeHtml((a.category_slug || 'Finance').replace(/-/g, ' '))}</span>
            <span class="badge-type">${typeLabel}</span>
          </div>
          <h3>${escapeHtml(a.title)}</h3>
          <p>${escapeHtml(a.summary)}</p>
        </div>
        <div>
          <div class="blog-card-meta">
            <span>By ${escapeHtml(a.author || 'NaijaPocket Editorial')}</span>
            <span>${pubDate} · ${a.reading_time_minutes || 3}m read</span>
          </div>
          <div style="margin-top:10px;text-align:right;">
            <span class="blog-read-link">Read article <span>→</span></span>
          </div>
        </div>
      </article>
    `;
  }).join('');
}

async function openBlogArticle(slug) {
  const modal = $('blogArticleModal');
  if (!modal) return;

  // If this is a live external news article, open the full original story directly
  const localMatch = currentBlogArticles.find(a => a.slug === slug);
  if (localMatch && localMatch.content_type === 'external_news' && localMatch.url && localMatch.url !== '#') {
    window.open(localMatch.url, '_blank');
    return;
  }

  try {
    const r = await fetch(`${API}/blog/articles/${slug}/`);
    const d = await r.json();
    const article = d.article || localMatch;

    if (!article) return;
    currentArticleForSharing = article;

    $('modalArticleCategory').textContent = (article.category_slug || 'Personal Finance').replace(/-/g, ' ').toUpperCase();
    $('modalArticleType').textContent = article.content_type === 'ai_explainer' ? 'AI Explainer' : 'Original Guide';
    $('modalArticleTitle').textContent = article.title;
    $('modalArticleAuthor').textContent = `By ${article.author || 'NaijaPocket Editorial'}`;
    $('modalArticleDate').textContent = article.published_at ? new Date(article.published_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) : '';
    $('modalArticleReadingTime').textContent = `${article.reading_time_minutes || 3} min read`;

    // Render markdown-like paragraphs and headers
    const formattedBody = article.body.split('\n\n').map(p => {
      const trimmed = p.trim();
      if (trimmed.startsWith('### ')) return `<h3>${escapeHtml(trimmed.slice(4))}</h3>`;
      if (trimmed.startsWith('*') && trimmed.endsWith('*')) return `<em>${escapeHtml(trimmed.slice(1, -1))}</em>`;
      return `<p>${escapeHtml(trimmed)}</p>`;
    }).join('');

    $('modalArticleBody').innerHTML = formattedBody;

    // Social share buttons setup
    const shareUrl = `${window.location.origin}#blog/${article.slug}`;
    const shareText = `${article.title} - NaijaPocket Financial Education`;

    if ($('shareCopyBtn')) {
      $('shareCopyBtn').onclick = async () => {
        try {
          await navigator.clipboard.writeText(shareUrl);
          if ($('shareToast')) {
            $('shareToast').classList.remove('hidden');
            setTimeout(() => $('shareToast').classList.add('hidden'), 2500);
          }
        } catch (e) {
          alert(`Copy link: ${shareUrl}`);
        }
      };
    }

    if ($('shareWhatsAppBtn')) {
      $('shareWhatsAppBtn').onclick = () => {
        window.open(`https://api.whatsapp.com/send?text=${encodeURIComponent(shareText + '\n' + shareUrl)}`, '_blank');
      };
    }

    if ($('shareTwitterBtn')) {
      $('shareTwitterBtn').onclick = () => {
        window.open(`https://twitter.com/intent/tweet?text=${encodeURIComponent(shareText)}&url=${encodeURIComponent(shareUrl)}`, '_blank');
      };
    }

    // Related articles
    const relatedBox = $('modalRelatedArticles');
    if (relatedBox) {
      const related = d.related_articles || [];
      if (related.length) {
        relatedBox.innerHTML = `<b>Related reading:</b> ` + related.map(rel => `<a href="javascript:void(0)" onclick="openBlogArticle('${rel.slug}')" style="margin-right:12px;color:var(--brand);">${escapeHtml(rel.title)}</a>`).join('');
      } else {
        relatedBox.innerHTML = '';
      }
    }

    modal.showModal();
  } catch (err) {
    alert('Unable to load article right now.');
  }
}

if ($('closeBlogModal')) $('closeBlogModal').onclick = () => $('blogArticleModal').close();
if ($('closeBlogModalBottom')) $('closeBlogModalBottom').onclick = () => $('blogArticleModal').close();

// Education showcase cards on public page
document.querySelectorAll('[data-edu-slug]').forEach(btn => {
  btn.onclick = (e) => {
    e.preventDefault();
    openBlogArticle(btn.dataset.eduSlug);
  };
});

if ($('publicBlogSearch')) {
  let debounceTimeout;
  $('publicBlogSearch').oninput = (e) => {
    clearTimeout(debounceTimeout);
    debounceTimeout = setTimeout(() => {
      loadPublicBlog(activeBlogCategory, e.target.value.trim(), activeBlogTab, false);
    }, 300);
  };
}

async function loadInAppBlog(category = '') {
  const grid = $('inAppBlogGrid');
  if (!grid) return;
  try {
    const params = new URLSearchParams();
    if (category) params.append('category', category);
    const r = await fetch(`${API}/blog/articles/?${params.toString()}`);
    const d = await r.json();
    renderBlogArticles(d.articles || [], 'inAppBlogGrid');
  } catch (err) {
    grid.innerHTML = '<div style="padding:20px;color:var(--muted);">Failed to load in-app articles.</div>';
  }
}

async function loadMarketIntelligence(forceRefresh = false) {
  // 1. Forex Rates (Live from ExchangeRate-API / Frankfurter)
  try {
    const url = `${API}/intelligence/forex/${forceRefresh ? '?refresh=true' : ''}`;
    const r = await fetch(url, { headers: headers() });
    const d = await r.json();
    const nRates = d.naira_rates || {};
    const rates = d.rates || {};

    const usdVal = nRates.USD
      ? `₦${Number(nRates.USD).toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : `₦${Number(rates.NGN || 1600).toLocaleString('en-NG', { minimumFractionDigits: 2 })}`;
    const gbpVal = nRates.GBP
      ? `₦${Number(nRates.GBP).toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : `₦${((rates.NGN || 1600) / (rates.GBP || 0.78)).toLocaleString('en-NG', { minimumFractionDigits: 2 })}`;
    const eurVal = nRates.EUR
      ? `₦${Number(nRates.EUR).toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : `₦${((rates.NGN || 1600) / (rates.EUR || 0.92)).toLocaleString('en-NG', { minimumFractionDigits: 2 })}`;
    const cadVal = nRates.CAD
      ? `₦${Number(nRates.CAD).toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : `₦${((rates.NGN || 1600) / (rates.CAD || 1.38)).toLocaleString('en-NG', { minimumFractionDigits: 2 })}`;

    if ($('rateUSD')) $('rateUSD').textContent = usdVal;
    if ($('rateGBP')) $('rateGBP').textContent = gbpVal;
    if ($('rateEUR')) $('rateEUR').textContent = eurVal;
    if ($('rateCAD')) $('rateCAD').textContent = cadVal;

    // Overview ticker in private dashboard
    if ($('tickerUSD')) $('tickerUSD').textContent = usdVal;
    if ($('tickerGBP')) $('tickerGBP').textContent = gbpVal;
    if ($('tickerEUR')) $('tickerEUR').textContent = eurVal;

    // Public landing page ticker
    if ($('pubTickerUSD')) $('pubTickerUSD').textContent = usdVal;
    if ($('pubTickerGBP')) $('pubTickerGBP').textContent = gbpVal;
    if ($('pubTickerEUR')) $('pubTickerEUR').textContent = eurVal;

    const prov = d.source_provider || 'ExchangeRate-API';
    ['sourceUSD', 'sourceGBP', 'sourceEUR', 'sourceCAD'].forEach(id => {
      if ($(id)) $(id).textContent = `via ${prov}`;
    });

    if ($('forexFreshnessBadge')) {
      $('forexFreshnessBadge').textContent = d.is_stale ? 'Delayed / Cached' : 'Live Official Rates';
      $('forexFreshnessBadge').className = d.is_stale ? 'badge-warning' : 'badge';
    }
  } catch (err) {
    console.warn('Failed to load forex intelligence:', err);
  }

  // 2. Macro Indicators (Live from World Bank / FRED)
  try {
    const url = `${API}/intelligence/macro/${forceRefresh ? '?refresh=true' : ''}`;
    const r = await fetch(url, { headers: headers() });
    const d = await r.json();

    const infRate = `${d.inflation_rate || 23.01}%`;
    if ($('macroInflationRate')) $('macroInflationRate').textContent = infRate;
    if ($('tickerInflation')) $('tickerInflation').textContent = infRate;
    if ($('pubTickerInflation')) $('pubTickerInflation').textContent = infRate;
    if ($('macroInflationSource')) $('macroInflationSource').textContent = `Source: ${d.source_provider || 'World Bank Open Data'} (${d.reporting_period || 'Official'})`;
  } catch (err) {
    console.warn('Failed to load macro intelligence:', err);
  }

  // 3. Cryptocurrency Snapshot (Live from Binance / CoinGecko)
  try {
    const cryptoUrl = `${API}/intelligence/crypto/${forceRefresh ? '?refresh=true' : ''}`;
    const cryptoR = await fetch(cryptoUrl, { headers: headers() });
    const cryptoData = await cryptoR.json();
    const cryptoGrid = $('cryptoBoardGrid');
    if (cryptoGrid) {
      cryptoGrid.innerHTML = (cryptoData.quotes || []).map(c => {
        const isPos = (c.change_24h || 0) >= 0;
        return `
          <div class="crypto-card">
            <div class="crypto-top">
              <div>
                <span class="crypto-symbol">${escapeHtml(c.symbol)}</span>
                <span class="crypto-name">${escapeHtml(c.name)}</span>
              </div>
              <span class="crypto-change ${isPos ? 'positive' : 'negative'}">${isPos ? '+' : ''}${c.change_24h || 0}%</span>
            </div>
            <div class="crypto-price-usd">$${Number(c.price_usd || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</div>
            <div class="crypto-price-ngn">≈ ₦${Number(c.price_ngn || 0).toLocaleString('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</div>
          </div>
        `;
      }).join('');
    }

    const btc = (cryptoData.quotes || []).find(q => q.symbol === 'BTC');
    if (btc && $('pubTickerBTC')) {
      $('pubTickerBTC').textContent = `$${Number(btc.price_usd || 0).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
    }

    if ($('cryptoFreshnessBadge')) {
      $('cryptoFreshnessBadge').textContent = cryptoData.is_stale ? 'Delayed / Cached' : 'Live Data';
      $('cryptoFreshnessBadge').className = cryptoData.is_stale ? 'badge-warning' : 'badge';
    }
  } catch (err) {
    console.warn('Failed to load crypto intelligence:', err);
  }

  // 4. News & Market Quotes
  try {
    const newsR = await fetch(`${API}/intelligence/news/`, { headers: headers() });
    const newsData = await newsR.json();
    const items = newsData.items || [];

    const newsList = $('intelNewsList');
    if (newsList) {
      newsList.innerHTML = items.slice(0, 5).map(it => `
        <div class="news-item">
          <a href="${escapeHtml(it.url || '#')}" target="_blank" rel="noopener">${escapeHtml(it.title)}</a>
          <small>${escapeHtml(it.source || it.source_provider)} · ${it.published_at ? new Date(it.published_at).toLocaleDateString() : 'Recent'}</small>
        </div>
      `).join('');
    }

    const publicWire = $('publicNewsWireItems');
    if (publicWire) {
      publicWire.innerHTML = items.slice(0, 4).map(it => `
        <div class="wire-item">
          <a href="${escapeHtml(it.url || '#')}" target="_blank" rel="noopener">${escapeHtml(it.title)}</a>
          <small>${escapeHtml(it.source || it.source_provider)} · ${it.published_at ? new Date(it.published_at).toLocaleDateString() : 'Live'}</small>
        </div>
      `).join('');
    }

    if ($('wireFreshnessBadge')) {
      $('wireFreshnessBadge').textContent = newsData.is_stale ? 'Delayed / Cached' : 'Live Real-Time Updates';
      $('wireFreshnessBadge').className = newsData.is_stale ? 'badge-warning' : 'badge';
    }

    const quotesR = await fetch(`${API}/intelligence/market/`, { headers: headers() });
    const quotesData = await quotesR.json();
    const quotesList = $('intelQuotesList');
    if (quotesList) {
      quotesList.innerHTML = (quotesData.quotes || []).map(q => `
        <div class="quote-item">
          <div><b>${escapeHtml(q.symbol)}</b> <small style="display:block;color:var(--muted);">${escapeHtml(q.name)}</small></div>
          <span style="font-weight:700;color:var(--brand);">$${(q.price || 0).toLocaleString()}</span>
        </div>
      `).join('');
    }
  } catch (err) {
    console.warn('Failed to load news & quotes intelligence:', err);
  }
}

if ($('refreshMarketIntelBtn')) {
  $('refreshMarketIntelBtn').onclick = () => loadMarketIntelligence(true);
}

/* ========================================================
   INITIAL LOAD & AUTOMATIC DATA REFRESH
   ======================================================== */
function handleAuthUrlParams() {
  try {
    const hash = window.location.hash.startsWith('#') ? window.location.hash.substring(1) : '';
    const search = window.location.search.startsWith('?') ? window.location.search.substring(1) : '';

    const hashParams = new URLSearchParams(hash);
    const searchParams = new URLSearchParams(search);

    const error = hashParams.get('error') || searchParams.get('error');
    const errorCode = hashParams.get('error_code') || searchParams.get('error_code');
    const errorDescription = hashParams.get('error_description') || searchParams.get('error_description');

    if (error || errorCode) {
      const rawMsg = errorDescription ? decodeURIComponent(errorDescription.replace(/\+/g, ' ')) : 'Authentication link failed.';

      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, '', window.location.pathname);
      }

      const authDialog = $('authDialog');
      if (authDialog && typeof authDialog.showModal === 'function' && !authDialog.open) {
        try { authDialog.showModal(); } catch (e) {}
      }
      setMode('login');

      if ($('authMessage')) {
        if (errorCode === 'otp_expired') {
          $('authMessage').innerHTML = `<span style="color:#ef4444;font-weight:700;">⚠️ Verification Link Expired / Consumed</span><br>
          Email security scanners often pre-check links, which marks single-use tokens as already consumed.
          <br><br>
          1. <b>Try logging in:</b> If your account was confirmed during the scan, enter your password and click <b>Log in</b>.
          <br>
          2. <b>Or resend:</b> Click <b>Resend confirmation email</b> below for a fresh link.`;
        } else {
          $('authMessage').innerHTML = `<span style="color:#ef4444;font-weight:700;">⚠️ Verification Error:</span> ${escapeHtml(rawMsg)}`;
        }
      }
      if ($('resendVerificationContainer')) {
        $('resendVerificationContainer').classList.remove('hidden');
      }
      return true;
    }
  } catch (err) {
    console.warn('Error handling auth url params:', err);
  }
  return false;
}

/* ========================================================
   PHASE 8: BREVO NOTIFICATIONS & USER PREFERENCES
   ======================================================== */
let userNotifications = [];

async function loadNotifications() {
  if (!session) return;
  try {
    const data = await call('/notifications/').catch(() => ({ notifications: [], unread_count: 0 }));
    userNotifications = data.notifications || [];
    const unread = data.unread_count || 0;

    const badge = $('notifBadge');
    if (badge) {
      badge.textContent = unread;
      badge.classList.toggle('hidden', unread === 0);
    }

    const list = $('notifList');
    if (list) {
      if (userNotifications.length === 0) {
        list.innerHTML = '<div class="empty">No notifications yet.</div>';
      } else {
        list.innerHTML = userNotifications.map(n => `
          <div class="notif-item ${n.is_read ? '' : 'unread'}" data-notif-id="${escapeHtml(n.id)}">
            <div class="notif-item-header">
              <span class="notif-item-title">${escapeHtml(n.title)}</span>
              <span class="notif-item-time">${escapeHtml((n.created_at || '').slice(0, 10))}</span>
            </div>
            <p class="notif-item-msg">${escapeHtml(n.message)}</p>
          </div>
        `).join('');

        list.querySelectorAll('.notif-item').forEach(el => {
          el.onclick = async () => {
            const notifId = el.dataset.notifId;
            if (notifId) {
              await call(`/notifications/${notifId}/read/`, { method: 'POST' }).catch(() => {});
              loadNotifications();
            }
          };
        });
      }
    }
  } catch (err) {
    console.warn('Error loading notifications:', err);
  }
}

if ($('notifBellBtn')) {
  $('notifBellBtn').onclick = (e) => {
    e.stopPropagation();
    if ($('notifDropdown')) {
      $('notifDropdown').classList.toggle('hidden');
    }
  };
}

document.addEventListener('click', (e) => {
  if ($('notifDropdown') && !$('notifDropdown').classList.contains('hidden')) {
    if (!$('notifDropdown').contains(e.target) && !$('notifBellBtn').contains(e.target)) {
      $('notifDropdown').classList.add('hidden');
    }
  }
});

if ($('notifMarkAllReadBtn')) {
  $('notifMarkAllReadBtn').onclick = async () => {
    await call('/notifications/mark-all-read/', { method: 'POST' }).catch(() => {});
    loadNotifications();
  };
}

if ($('openNotifPrefsBtn')) {
  $('openNotifPrefsBtn').onclick = async () => {
    if ($('notifDropdown')) $('notifDropdown').classList.add('hidden');
    try {
      const prefs = await call('/notifications/preferences/').catch(() => ({}));
      if ($('prefMasterEmail')) $('prefMasterEmail').checked = prefs.email_notifications !== false;
      if ($('prefBudgetAlerts')) $('prefBudgetAlerts').checked = prefs.budget_alerts !== false;
      if ($('prefSavingsMilestones')) $('prefSavingsMilestones').checked = prefs.savings_milestones !== false;
      if ($('prefMonthlySummary')) $('prefMonthlySummary').checked = prefs.monthly_summary !== false;
      if ($('prefBillReminders')) $('prefBillReminders').checked = prefs.bill_reminders !== false;
      if ($('prefAjoReminders')) $('prefAjoReminders').checked = prefs.ajo_reminders !== false;
      if ($('prefChallengeCheckins')) $('prefChallengeCheckins').checked = prefs.challenge_checkins !== false;
      if ($('prefsMessage')) $('prefsMessage').textContent = '';
      if ($('notificationPrefsDialog')) $('notificationPrefsDialog').showModal();
    } catch (err) {
      console.warn('Error loading notification preferences:', err);
    }
  };
}

if ($('notificationPrefsClose')) {
  $('notificationPrefsClose').onclick = () => $('notificationPrefsDialog').close();
}
if ($('cancelPrefsBtn')) {
  $('cancelPrefsBtn').onclick = () => $('notificationPrefsDialog').close();
}

if ($('notificationPrefsForm')) {
  $('notificationPrefsForm').onsubmit = async (e) => {
    e.preventDefault();
    const payload = {
      email_notifications: $('prefMasterEmail') ? $('prefMasterEmail').checked : true,
      budget_alerts: $('prefBudgetAlerts') ? $('prefBudgetAlerts').checked : true,
      savings_milestones: $('prefSavingsMilestones') ? $('prefSavingsMilestones').checked : true,
      monthly_summary: $('prefMonthlySummary') ? $('prefMonthlySummary').checked : true,
      bill_reminders: $('prefBillReminders') ? $('prefBillReminders').checked : true,
      ajo_reminders: $('prefAjoReminders') ? $('prefAjoReminders').checked : true,
      challenge_checkins: $('prefChallengeCheckins') ? $('prefChallengeCheckins').checked : true,
    };
    try {
      if ($('savePrefsBtn')) $('savePrefsBtn').disabled = true;
      await call('/notifications/preferences/', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if ($('prefsMessage')) {
        $('prefsMessage').style.color = '#10B981';
        $('prefsMessage').textContent = 'Preferences saved successfully!';
      }
      setTimeout(() => {
        if ($('notificationPrefsDialog').open) $('notificationPrefsDialog').close();
      }, 1000);
    } catch (err) {
      if ($('prefsMessage')) {
        $('prefsMessage').style.color = '#EF4444';
        $('prefsMessage').textContent = `Error: ${err.message}`;
      }
    } finally {
      if ($('savePrefsBtn')) $('savePrefsBtn').disabled = false;
    }
  };
}

(async () => {
  calculateLoanLocal();
  updateCoachConsentUI();
  renderEducation();
  loadBlogCategories();
  loadPublicBlog();
  loadMarketIntelligence();

  // Automatic periodic refresh for financial data (every 10 minutes)
  setInterval(() => {
    loadMarketIntelligence(false);
  }, 600000);

  const handledAuthError = handleAuthUrlParams();

  const storedToken = localStorage.getItem('naijapocket_token');
  if (storedToken) {
    let storedUser = null;
    try {
      storedUser = JSON.parse(localStorage.getItem('naijapocket_user') || 'null');
    } catch (e) {}
    session = { access_token: storedToken, user: storedUser };
    await load();
  } else if (sb) {
    const { data } = await sb.auth.getSession();
    session = data?.session;
    if (session) await load();
    else if (!handledAuthError) showPublic();
  } else {
    showPublic();
  }

  if (sb) {
    sb.auth.onAuthStateChange((_event, newSession) => {
      if (newSession) {
        session = newSession;
        load();
        initSupabaseRealtimeSubscriptions();
      }
    });
  }
})();

/* ========================================================
   SUPABASE REALTIME SUBSCRIPTIONS (SECTION 5.E & 10)
   ======================================================== */
let realtimeChannels = [];

function initSupabaseRealtimeSubscriptions() {
  if (!sb || !session) return;
  // Clean up any existing channels
  realtimeChannels.forEach(ch => {
    try { sb.removeChannel(ch); } catch (e) {}
  });
  realtimeChannels = [];

  try {
    // 1. Ajo Groups & Contributions Realtime Channel
    const ajoChannel = sb.channel('realtime:ajo_connected_groups')
      .on('postgres_changes', { event: '*', schema: 'public', table: 'ajo_groups' }, async () => {
        const groups = await call('/ajo/').catch(() => []);
        if (groups) {
          ajoGroups = groups;
          renderAjoGroups();
        }
      })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'ajo_contributions' }, async () => {
        const groups = await call('/ajo/').catch(() => []);
        if (groups) {
          ajoGroups = groups;
          renderAjoGroups();
        }
      })
      .on('postgres_changes', { event: '*', schema: 'public', table: 'ajo_announcements' }, async () => {
        if (currentView === 'goals') {
          const groups = await call('/ajo/').catch(() => []);
          if (groups) {
            ajoGroups = groups;
            renderAjoGroups();
          }
        }
      })
      .subscribe();

    realtimeChannels.push(ajoChannel);
  } catch (err) {
    console.warn('Realtime subscription error (falling back to on-demand refetch):', err);
  }
}
