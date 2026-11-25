// Exercise the shipped browser flow with disposable identities and no browser/server.
const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('src/umbrel/web/app.js', 'utf8');
const connectionSource = fs.readFileSync('src/umbrel/web/connection.js', 'utf8');
const html = fs.readFileSync('src/umbrel/web/index.html', 'utf8');
const secret = 'a'.repeat(64);
const deviceID = Array(8).fill('AAAAAAA').join('-');
const tick = () => new Promise(resolve => setImmediate(resolve));

async function fixture({paired = false, supported = true, expired = false, failApproval = false, expireApproval = false, requesting = true, recovery = false, recoveryLink = false, connection = false, confirmRevoke = true, failRevocation = false, problem = null, engine = 'running'} = {}) {
  const elements = Object.fromEntries([...html.matchAll(/id="([^"]+)"/g)].map(([, id]) => [id, {
    hidden: false, textContent: '', listeners: {}, classList: {add() {}},
    addEventListener(event, handler) { this.listeners[event] = handler; },
    replaceChildren() {},
  }]));
  const state = {csrf: 'fixture', pairedDevice: paired ? {deviceID, name: 'Mac'} : null, problem, engine};
  const calls = [], opened = [];
  const offer = {format: 'cache-pairing', version: 1, macDeviceID: deviceID, deviceID: Array(8).fill('BBBBBBB').join('-'), deviceName: 'Umbrel', folders: []};
  const fragment = new URLSearchParams({secret, deviceID, name: 'Mac', handoff: supported ? '2' : '1', expires: String(Date.now() + (expired ? -1 : 300000))});
  let now = Date.now(), recoveryLoads = 0;
  const context = {URL, URLSearchParams, TextEncoder, Uint8Array, Date: {now: () => now}, crypto: webcrypto,
    confirm: () => confirmRevoke,
    btoa: value => Buffer.from(value, 'binary').toString('base64'),
    loadRecovery: async () => { recoveryLoads++; },
    document: {getElementById: id => { assert.ok(elements[id], id); return elements[id]; }, querySelectorAll: () => []},
    window: {addEventListener(event, handler) { assert.equal(event, 'DOMContentLoaded'); queueMicrotask(handler); }},
    location: {origin: 'https://umbrel.local:3453', hash: requesting ? '#' + fragment : recoveryLink ? '#recover' : '', hostname: 'umbrel.local', pathname: connection ? '/connection' : recovery ? '/recover' : '/', href: 'https://umbrel.local:3453/', assign: value => opened.push(value)},
    history: {replaceState() {}},
    fetch: async (path, options) => {
      calls.push(path);
      let result;
      if (path === '/api/status') result = state;
      else if (path === '/api/revoke') {
        assert.deepEqual(JSON.parse(options.body), {deviceID, consent: 'revoke'});
        if (failRevocation) return {ok: false, json: async () => ({error: 'Revocation could not finish'})};
        state.pairedDevice = null; result = {revoked: true};
      }
      else if (path === '/api/recovery/folders') result = [];
      else if (path === '/api/connect') {
        assert.equal(JSON.parse(options.body).consent, 'yes');
        if (failApproval) return {ok: false, json: async () => ({error: 'Approval failed'})};
        if (expireApproval) now += 300001;
        state.pairedDevice = {deviceID, name: 'Mac'}; result = {offer};
      } else assert.fail(path);
      return {ok: true, json: async () => result};
    },
  };
  const runtime = vm.createContext(context);
  vm.runInContext(source, runtime);
  vm.runInContext(connectionSource, runtime);
  await tick();
  return {elements, calls, opened, offer, recoveryLoads, revoke: () => elements['revoke-mac'].listeners.click(), submit: () => elements['pair-form'].listeners.submit({preventDefault() {}})};
}

(async () => {
  for (const confirmRevoke of [false, true]) {
    const app = await fixture({paired: true, requesting: false, connection: true, confirmRevoke});
    assert.equal(app.elements.connection.hidden, false);
    await Promise.all([app.revoke(), app.revoke()]);
    assert.equal(app.calls.filter(path => path === '/api/revoke').length, Number(confirmRevoke));
    assert.equal(app.elements['revoke-mac'].hidden, confirmRevoke);
  }
  const failedRevoke = await fixture({paired: true, requesting: false, connection: true, failRevocation: true});
  await failedRevoke.revoke();
  assert.equal(failedRevoke.elements['revoke-mac'].hidden, false);
  assert.equal(failedRevoke.elements['revoke-mac'].disabled, false);
  assert.match(failedRevoke.elements.error.textContent, /could not finish/);
  const disconnectedRecovery = await fixture({paired: false, requesting: false, recovery: true});
  assert.equal(disconnectedRecovery.recoveryLoads, 1);
  for (const paired of [false, true]) {
    const app = await fixture({paired});
    assert.equal(app.opened.length, 0);
    assert.deepEqual(app.calls, ['/api/status'], 'opening the page must not approve a Mac');
    assert.equal(app.elements['pair-button'].textContent, 'Allow this Mac');
    await Promise.all([app.submit(), app.submit()]);
    assert.equal(app.calls.filter(p => p === '/api/connect').length, 1);
    assert.deepEqual(app.calls, ['/api/status', '/api/connect']);
    assert.equal(app.opened.length, 1);
    const url = new URL(app.opened[0]);
    const bytes = new TextEncoder();
    const digest = async value => Buffer.from(await webcrypto.subtle.digest('SHA-256', bytes.encode(value)));
    assert.equal(url.searchParams.get('request'), (await digest(secret)).toString('hex'));
    assert.equal(url.href.includes(secret), false);
    const packet = Buffer.from(url.searchParams.get('packet'), 'base64');
    const key = await webcrypto.subtle.importKey('raw', await digest(secret + ':cache-handoff-v2'), 'AES-GCM', false, ['decrypt']);
    const data = await webcrypto.subtle.decrypt({name: 'AES-GCM', iv: packet.subarray(0, 12)}, key, packet.subarray(12));
    assert.deepEqual(JSON.parse(Buffer.from(data)), app.offer);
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
  assert.equal(home.elements.paired.hidden, false);
  assert.equal(home.elements.recovery.hidden, true);
  assert.equal(home.recoveryLoads, 0, 'home must not load the archive');
  const warning = await fixture({paired: true, requesting: false, problem: 'A new folder needs write access.'});
  assert.equal(warning.elements['page-title'].textContent, 'Cache');
  assert.equal(warning.elements.paired.hidden, false);
  assert.equal(warning.elements.error.hidden, false);
  assert.ok(warning.calls.includes('/api/recovery/folders'), 'a catalog warning must not hide the running companion');
  const stopped = await fixture({paired: true, requesting: false, engine: 'stopped', problem: 'A saved folder cannot be verified.'});
  assert.equal(stopped.elements['page-title'].textContent, 'Cache');
  assert.equal(stopped.elements.error.hidden, false);
  assert.deepEqual(stopped.calls, ['/api/status'], 'a stopped engine must not be queried as healthy');
  for (const options of [{recovery: true}, {recoveryLink: true}]) {
    const page = await fixture({paired: true, requesting: false, ...options});
    assert.equal(page.elements.paired.hidden, true);
    assert.equal(page.elements.recovery.hidden, false);
    assert.equal(page.elements['page-title'].textContent, 'Recover files');
    assert.equal(page.elements['page-back'].hidden, false);
    assert.equal(page.recoveryLoads, 1);
  }
  console.log('Browser approval, encrypted automatic return, duplicate prevention and expiry checks passed.');
})().catch(error => { console.error(error); process.exitCode = 1; });
