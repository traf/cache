// Cache on Umbrel: approve Macs, see what's shared, recover files.
const element = id => document.getElementById(id);
const recoveryPage = location.pathname === '/recover' || location.hash === '#recover';
const parameters = new URLSearchParams(location.hash.slice(1));
const secret = parameters.get('secret') || '';
const deviceID = parameters.get('deviceID') || '';
const name = (parameters.get('name') || 'Mac').slice(0, 60);
const supported = parameters.get('handoff') === '3';
const managingFolders = parameters.get('mode') === 'folders';
// A reconnecting Mac's memory of this Umbrel's folder IDs, so a reinstalled Cache can resume them.
const previous = (() => {
  try { return JSON.parse(atob((parameters.get('previous') || '').replace(/-/g, '+').replace(/_/g, '/'))); } catch { return null; }
})();
const pending = /^[a-f0-9]{64}$/.test(secret) && /^[A-Z2-7]{7}(-[A-Z2-7]{7}){7}$/.test(deviceID);
// The handoff secret never goes to the server, referrer, or persistent storage.
history.replaceState(null, '', recoveryPage && !pending ? '/recover' : '/');
let csrf = '', busy = false, issued = false;
const expires = Math.min(Number(parameters.get('expires')) || 0, Date.now() + 300000);
const pages = ['loading', 'start', 'pair', 'handoff-panel', 'home', 'recovery'];
const expired = 'This request expired. Open Cache on your Mac and try again.';

function show(page) { for (const id of pages) element(id).hidden = id !== page; }
function title(text) { element('page-title').textContent = text; }
function failure(message = '') { element('error').textContent = message; element('error').hidden = !message; }
async function request(path, body) {
  const response = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Cache-CSRF': csrf}, body: JSON.stringify(body)} : {cache: 'no-store'});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Couldn’t reach Cache. Reload and try again.');
  return data;
}
function buttons() { element('pair-button').disabled = busy || issued || !supported || Date.now() >= expires; }
function row(text, ...extra) {
  const item = document.createElement('li');
  const label = document.createElement('span'); label.textContent = text; label.title = text;
  item.append(label, ...extra);
  return item;
}

async function handoff(offer) {
  if (issued) return;
  if (Date.now() >= expires) throw new Error(expired);
  // Return the Mac's one-time secret with the offer. Only this page received the
  // secret, so the Mac can tell this approval from a forged link. It works over
  // Umbrel's plain HTTP, where browsers withhold their crypto APIs.
  const json = new TextEncoder().encode(JSON.stringify(offer));
  const url = new URL('cache://pair');
  url.searchParams.set('secret', secret);
  url.searchParams.set('offer', btoa(String.fromCharCode(...json)));
  element('return').href = url.href;
  show('handoff-panel');
  issued = true;
  failure();
  // Browsers may ask before opening an installed app. Keep a link as a fallback.
  location.assign(url.href);
}

async function refresh() {
  const state = await request('/api/status'); csrf = state.csrf;
  failure(state.problem || '');
  if (state.macDownloadURL) {
    element('download-mac').href = state.macDownloadURL;
    element('download-mac').hidden = false;
  }
  if (state.problem && state.engine !== 'running') { show(null); return; }
  if (recoveryPage && !pending && state.engine === 'running') {
    show('recovery');
    title('Recover files');
    document.title = 'Recover files · Cache';
    element('page-back').hidden = false;
    element('page-icon').hidden = true;
    element('panel').classList.add('recovery-page');
    await loadRecovery();
    return;
  }
  if (pending) {
    if (!supported || Date.now() >= expires) { show(null); failure(!supported ? 'Update Cache on your Mac, then try again.' : expired); return; }
    show('pair');
    element('pair-name').textContent = name;
    element('pair-code').textContent = deviceID.slice(0, 7);
    // A Mac refreshing its folder list was already approved; no code to check.
    element('pair-code-row').hidden = element('pair-note').hidden = managingFolders;
    element('pair-verb').textContent = managingFolders ? 'Send your folder list to' : 'Allow';
    element('pair-suffix').textContent = managingFolders ? '?' : ' to sync your Home folders?';
    element('pair-button').textContent = managingFolders ? 'Send' : 'Allow';
    buttons();
    return;
  }
  if (!state.macs.length) { show('start'); return; }
  show('home');
  renderMacs(state.macs);
  await loadSharedFolders();
}

function renderMacs(macs) {
  element('mac-list').replaceChildren(...macs.map(mac => {
    const remove = document.createElement('button');
    remove.type = 'button'; remove.className = 'inline'; remove.textContent = 'Remove';
    remove.addEventListener('click', () => removeMac(mac, remove));
    return row(mac.name, remove);
  }));
}

async function removeMac(mac, button) {
  if (busy || !confirm(`Remove ${mac.name}? It stops syncing. Its files stay on the Mac.`)) return;
  busy = true; button.disabled = true; failure();
  try {
    await request('/api/revoke', {deviceID: mac.deviceID, consent: 'revoke'});
    await refresh();
  } catch (error) { failure(error.message); }
  finally { busy = false; button.disabled = false; }
}

async function loadSharedFolders() {
  try {
    const folders = await request('/api/recovery/folders');
    const rows = folders.sort((a, b) => a.name.localeCompare(b.name, undefined, {numeric: true})).map(folder => {
      if (!folder.paused) return row(folder.name);
      const state = document.createElement('small'); state.textContent = 'Paused';
      return row(folder.name, state);
    });
    element('folder-list').replaceChildren(...rows);
    element('folder-list').hidden = !rows.length;
    element('folders-message').textContent = rows.length ? '' : 'None yet.';
  } catch (error) {
    element('folders-message').textContent = error.message;
  }
}

element('pair-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy || issued || !pending || !supported) return;
  if (Date.now() >= expires) { buttons(); failure(expired); return; }
  busy = true; buttons(); failure();
  try {
    const {offer} = await request('/api/connect', {deviceID, name, consent: 'yes', ...(previous ? {previous} : {})});
    await handoff(offer);
  } catch (error) { failure(error.message); }
  finally { busy = false; buttons(); }
});
const connectURL = new URL('cache://connect'); connectURL.searchParams.set('host', location.hostname);
element('open-mac').href = connectURL.href;
// Wait for both deferred scripts before opening the recovery screen.
window.addEventListener('DOMContentLoaded', () => refresh().catch(error => failure(error.message)), {once: true});
