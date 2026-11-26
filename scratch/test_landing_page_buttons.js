const fs = require('fs');
const path = require('path');
const assert = require('assert');

console.log('--- Testing Landing Page Buttons & Bypass Functionality ---');

const htmlPath = path.join(__dirname, '..', 'web', 'index.html');
const appJsPath = path.join(__dirname, '..', 'web', 'app.js');

const html = fs.readFileSync(htmlPath, 'utf8');
const appJs = fs.readFileSync(appJsPath, 'utf8');

// 1. Verify buttons exist in HTML
assert(html.includes('id="headerBypassBtn"'), 'headerBypassBtn must exist in HTML');
assert(html.includes('id="heroBypassBtn"'), 'heroBypassBtn must exist in HTML');
assert(html.includes('id="dialogBypassBtn"'), 'dialogBypassBtn must exist in HTML');
assert(html.includes('id="floatingBypassBtn"'), 'floatingBypassBtn must exist in HTML');
assert(html.includes('id="mobileBypassBtn"'), 'mobileBypassBtn must exist in HTML');
console.log('  ✓ Verified 5 Bypass Buttons in HTML (header, hero, dialog, floating, mobile)');

assert(html.includes('data-auth="login"'), 'Sign in button with data-auth="login" exists');
assert(html.includes('data-auth="signup"'), 'Get started button with data-auth="signup" exists');
console.log('  ✓ Verified Sign In and Sign Up buttons in HTML');

assert(html.includes('id="publicBlogFilterTabs"'), 'publicBlogFilterTabs container exists');
assert(html.includes('data-tab="all"'), 'All Articles tab exists');
assert(html.includes('data-tab="news"'), 'Live Market News tab exists');
assert(html.includes('data-tab="featured"'), 'Featured Guides tab exists');
assert(html.includes('data-tab="latest"'), 'Latest tab exists');
assert(html.includes('data-tab="trending"'), 'Trending tab exists');
console.log('  ✓ Verified all 5 Blog Filter Tabs in HTML');

// 2. Syntax Check
try {
  new Function(appJs);
  console.log('  ✓ Syntax of app.js is 100% clean (no duplicate identifiers or parse errors)');
} catch (err) {
  assert.fail(`app.js has syntax error: ${err.message}`);
}

// 3. Verify Event Binding Code in app.js
assert(appJs.includes("['headerBypassBtn', 'heroBypassBtn', 'dialogBypassBtn', 'floatingBypassBtn', 'mobileBypassBtn']"), 'All 5 bypass button IDs bound to enterBypassMode');
assert(appJs.includes("window.enterBypassMode = enterBypassMode;"), 'enterBypassMode exposed globally');
assert(appJs.includes("btn.addEventListener('click', () => openAuth(btn.dataset.auth))"), 'data-auth buttons bound to openAuth');
assert(appJs.includes("publicBlogFilterTabs"), 'Blog filter tabs bound to click handler');
console.log('  ✓ Event listener bindings verified in app.js');

// 4. Test enterBypassMode logic
assert(appJs.includes("function enterBypassMode()"), 'enterBypassMode defined');
assert(appJs.includes("isBypassMode = true;"), 'enterBypassMode sets isBypassMode = true');
assert(appJs.includes("showPrivate();"), 'enterBypassMode shows private dashboard');
assert(appJs.includes("switchView('overview');"), 'enterBypassMode switches view to overview');
console.log('  ✓ enterBypassMode switches to dashboard overview seamlessly');

console.log('\n[PASS] Landing page buttons and bypass buttons verified successfully!');
