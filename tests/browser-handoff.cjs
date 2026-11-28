// Exercise the shipped browser flow with disposable identities and no browser/server.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('src/umbrel/web/app.js', 'utf8');
const html = fs.readFileSync('src/umbrel/web/index.html', 'utf8');
const secret = 'a'.repeat(64);
const deviceID = Array(8).fill('AAAAAAA').join('-');
const tick = () => new Promise(resolve => setImmediate(resolve));

async function fixture({paired = false, supported = true, expired = false, failApproval = false, expireApproval = false, requesting = true, recovery = false, recoveryLink = false, confirmRevoke = true, failRevocation = false, problem = null, engine = 'running'} = {}) {
  const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(([, id]) => [id, {
    hidden: false, textContent: '', listeners: {}, classList: {add() {}},
    addEventListener(event, handler) { this.listeners[event] = handler; },
    replaceChildren() {},
  }]));
  const state = {csrf: 'fixture', macs: paired ? [{deviceID, name: 'Mac'}, {deviceID: Array(8).fill('CCCCCCC').join('-'), name: 'Laptop'}] : [], problem, engine};
  // Each Mac row gets its own Remove button; collect them to click like a user.
  const removeButtons = [];
  const node = tag => {
    const value = {tag, textContent: '', listeners: {}, append() {}, addEventListener(event, handler) { this.listeners[event] = handler; }};
    if (tag === 'button') removeButtons.push(value);
    return value;
  };
  elements['mac-list'].replaceChildren = () => {};
  const calls = [], opened = [];
  const offer = {format: 'cache-pairing', version: 1, macDeviceID: deviceID, deviceID: Array(8).fill('BBBBBBB').join('-'), deviceName: 'Umbrel', folders: []};
  const fragment = new URLSearchParams({secret, deviceID, name: 'Mac', handoff: supported ? '3' : '2', expires: String(Date.now() + (expired ? -1 : 300000))});
  let now = Date.now(), recoveryLoads = 0;
  // No crypto: Umbrel's default plain-HTTP page has no access to browser crypto APIs.
  const context = {URL, URLSearchParams, TextEncoder, Uint8Array, Date: {now: () => now},
    confirm: () => confirmRevoke,
    btoa: value => Buffer.from(value, 'binary').toString('base64'),
    loadRecovery: async () => { recoveryLoads++; },
    document: {getElementById: id => { assert.ok(elements[id], id); return elements[id]; }, querySelectorAll: () => [],
               createElement: tag => node(tag)},
    window: {addEventListener(event, handler) { assert.equal(event, 'DOMContentLoaded'); queueMicrotask(handler); }},
    location: {origin: 'http://umbrel.local:3453', hash: requesting ? '#' + fragment : recoveryLink ? '#recover' : '', hostname: 'umbrel.local', pathname: recovery ? '/recover' : '/', href: 'http://umbrel.local:3453/', assign: value => opened.push(value)},
    history: {replaceState() {}},
    fetch: async (path, options) => {
      calls.push(path);
      let result;
      if (path === '/api/status') result = state;
      else if (path === '/api/revoke') {
        assert.deepEqual(JSON.parse(options.body), {deviceID, consent: 'revoke'});
        if (failRevocation) return {ok: false, json: async () => ({error: 'Revocation could not finish'})};
        state.macs = state.macs.filter(mac => mac.deviceID !== deviceID); result = {revoked: true};
      }
      else if (path === '/api/recovery/folders') result = [];
      else if (path === '/api/connect') {
        assert.equal(JSON.parse(options.body).consent, 'yes');
        if (failApproval) return {ok: false, json: async () => ({error: 'Approval failed'})};
        if (expireApproval) now += 300001;
        state.macs = [{deviceID, name: 'Mac'}]; result = {offer};
      } else assert.fail(path);
      return {ok: true, json: async () => result};
    },
  };
  const runtime = vm.createContext(context);
  vm.runInContext(source, runtime);
  await tick();
  return {elements, calls, opened, offer, recoveryLoads, removeButtons, revoke: () => removeButtons[0].listeners.click(), submit: () => elements['pair-form'].listeners.submit({preventDefault() {}})};
}

(async () => {
  for (const confirmRevoke of [false, true]) {
    const app = await fixture({paired: true, requesting: false, confirmRevoke});
    assert.equal(app.elements.home.hidden, false);
    assert.equal(app.removeButtons.length, 2, 'every approved Mac can be removed on its own');
    await Promise.all([app.revoke(), app.revoke()]);
    assert.equal(app.calls.filter(path => path === '/api/revoke').length, Number(confirmRevoke));
  }
  const failedRevoke = await fixture({paired: true, requesting: false, failRevocation: true});
  await failedRevoke.revoke();
  assert.equal(failedRevoke.removeButtons[0].disabled, false);
  assert.match(failedRevoke.elements.error.textContent, /could not finish/);
  const fresh = await fixture({requesting: false});
  assert.equal(fresh.elements.start.hidden, false, 'with no Macs, the page says how to connect one');
  const disconnectedRecovery = await fixture({paired: false, requesting: false, recovery: true});
  assert.equal(disconnectedRecovery.recoveryLoads, 1);
  for (const paired of [false, true]) {
    const app = await fixture({paired});
    assert.equal(app.opened.length, 0);
    assert.deepEqual(app.calls, ['/api/status'], 'opening the page must not approve a Mac');
    assert.equal(app.elements['pair-button'].textContent, 'Allow');
    assert.equal(app.elements['pair-code'].textContent, deviceID.slice(0, 7), 'the code to compare with the Mac');
    await Promise.all([app.submit(), app.submit()]);
    assert.equal(app.calls.filter(p => p === '/api/connect').length, 1);
    assert.deepEqual(app.calls, ['/api/status', '/api/connect']);
    assert.equal(app.opened.length, 1);
    const url = new URL(app.opened[0]);
    assert.equal(url.protocol, 'cache:', 'the secret only travels to the local Mac app');
    assert.deepEqual([...url.searchParams.keys()], ['secret', 'offer']);
    assert.equal(url.searchParams.get('secret'), secret);
    assert.deepEqual(JSON.parse(Buffer.from(url.searchParams.get('offer'), 'base64')), app.offer);
    assert.equal(app.elements.return.href, url.href, 'blocked browser launches retain a manual fallback');
    await app.submit();
    assert.equal(app.opened.length, 1);
  }
  for (const options of [{supported: false}, {expired: true}]) {
    const app = await fixture(options);
    await app.submit();
    assert.equal(app.calls.includes('/api/connect'), false);
    assert.equal(app.opened.length, 0);
  }
  for (const options of [{failApproval: true}, {expireApproval: true}]) {
    const app = await fixture(options);
    await app.submit();
    assert.equal(app.opened.length, 0);
    assert.equal(app.elements.error.hidden, false);
  }
  const home = await fixture({paired: true, requesting: false});
  assert.equal(home.elements.home.hidden, false);
  assert.equal(home.elements.recovery.hidden, true);
  assert.equal(home.recoveryLoads, 0, 'home must not load the archive');
  const warning = await fixture({paired: true, requesting: false, problem: 'A new folder needs write access.'});
  assert.equal(warning.elements.home.hidden, false);
  assert.equal(warning.elements.error.hidden, false);
  assert.ok(warning.calls.includes('/api/recovery/folders'), 'a catalog warning must not hide the running companion');
  const stopped = await fixture({paired: true, requesting: false, engine: 'stopped', problem: 'A saved folder cannot be verified.'});
  assert.equal(stopped.elements.error.hidden, false);
  assert.deepEqual(stopped.calls, ['/api/status'], 'a stopped engine must not be queried as healthy');
  for (const options of [{recovery: true}, {recoveryLink: true}]) {
    const page = await fixture({paired: true, requesting: false, ...options});
    assert.equal(page.elements.home.hidden, true);
    assert.equal(page.elements.recovery.hidden, false);
    assert.equal(page.elements['page-title'].textContent, 'Recover files');
    assert.equal(page.elements['page-back'].hidden, false);
    assert.equal(page.recoveryLoads, 1);
  }
  console.log('Browser approval over plain HTTP, one-time secret return, duplicate prevention and expiry checks passed.');
})().catch(error => { console.error(error); process.exitCode = 1; });
