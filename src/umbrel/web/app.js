const element = id => document.getElementById(id);
const recoveryPage = location.pathname === '/recover' || location.hash === '#recover';
const connectionPage = location.pathname === '/connection';
const parameters = new URLSearchParams(location.hash.slice(1));
const secret = parameters.get('secret') || '';
const deviceID = parameters.get('deviceID') || '';
const name = (parameters.get('name') || 'My Mac').slice(0, 60);
const supported = parameters.get('handoff') === '2';
const managingFolders = parameters.get('mode') === 'folders';
const pending = /^[a-f0-9]{64}$/.test(secret) && /^[A-Z2-7]{7}(-[A-Z2-7]{7}){7}$/.test(deviceID);
// The handoff secret never goes to the server, referrer, or persistent storage.
history.replaceState(null, '', recoveryPage && !pending ? '/recover' : location.pathname);
let csrf = '', busy = false, issued = false;
const expires = Math.min(Number(parameters.get('expires')) || 0, Date.now() + 300000);
function failure(message = '') { element('error').textContent = message; element('error').hidden = !message; }
async function request(path, body) {
  const response = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Cache-CSRF': csrf}, body: JSON.stringify(body)} : {cache: 'no-store'});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Could not connect. Reload Cache and try again.');
  return data;
}
function buttons() { element('pair-button').disabled = busy || issued || !supported || Date.now() >= expires; }
async function handoff(offer) {
  if (issued) return;
  if (Date.now() >= expires) throw new Error('This request expired. Reopen Umbrel from Cache on your Mac.');
  const bytes = new TextEncoder();
  const digest = async value => new Uint8Array(await crypto.subtle.digest('SHA-256', bytes.encode(value)));
  const requestID = Array.from(await digest(secret), b => b.toString(16).padStart(2, '0')).join('');
  const key = await crypto.subtle.importKey('raw', await digest(secret + ':cache-handoff-v2'), 'AES-GCM', false, ['encrypt']);
  const nonce = crypto.getRandomValues(new Uint8Array(12));
  const encrypted = new Uint8Array(await crypto.subtle.encrypt({name: 'AES-GCM', iv: nonce}, key, bytes.encode(JSON.stringify(offer))));
  const packet = new Uint8Array(nonce.length + encrypted.length); packet.set(nonce); packet.set(encrypted, nonce.length);
  const url = new URL('cache://pair');
  url.searchParams.set('request', requestID);
  url.searchParams.set('packet', btoa(String.fromCharCode(...packet)));
  element('return').href = url.href;
  element('page-title').textContent = managingFolders ? 'Folders ready' : 'Mac approved';
  element('handoff-panel').hidden = false;
  element('pair').hidden = true; element('paired').hidden = true;
  issued = true;
  failure();
  // Browsers may ask before opening an installed app. Keep a link as a fallback.
  location.assign(url.href);
}
async function refresh() {
  const state = await request('/api/status'); csrf = state.csrf;
  element('loading').hidden = true;
  if (state.pairedDevice) element('page-title').textContent = 'Cache';
  failure(state.problem || '');
  if (state.problem && state.engine !== 'running') return;
  if (connectionPage) { showConnection(state); return; }
  if (state.macDownloadURL) {
    element('download-mac').href = state.macDownloadURL;
    element('download-mac').hidden = false;
  }
  if (recoveryPage && !pending && state.engine === 'running') {
    for (const id of ['start', 'pair', 'paired']) element(id).hidden = true;
    element('recovery').hidden = false;
    element('page-title').textContent = 'Recover files';
    document.title = 'Recover files · Cache';
    element('page-back').hidden = false;
    element('page-icon').hidden = true;
    element('panel').classList.add('recovery-page');
    await loadRecovery();
    return;
  }
  element('start').hidden = pending || !!state.pairedDevice;
  if (pending && (!supported || Date.now() >= expires)) {
    element('pair').hidden = true;
    failure(!supported ? 'Update Cache on your Mac, then reopen Umbrel.' : 'This request expired. Reopen Umbrel from Cache on your Mac.');
    return;
  }
  const ownPeer = state.pairedDevice?.deviceID === deviceID;
  element('pair').hidden = !pending || (!!state.pairedDevice && !ownPeer);
  element('pair-button').textContent = managingFolders ? 'Refresh folders' : 'Allow this Mac';
  element('pair-description').textContent = managingFolders ? 'Update the Home folder list on your Mac.' : `Connect ${name} to your Home folders.`;
  // Only the user's own Mac shows this code; a forwarded link shows another one.
  element('pair-note').textContent = managingFolders ? 'Choose what to sync in Cache on your Mac. No files download yet.'
    : `Allow only if Cache on your Mac shows code ${deviceID.slice(0, 7)}. No files download yet.`;
  element('paired').hidden = !state.pairedDevice || recoveryPage || (pending && ownPeer);
  element('recovery').hidden = !state.pairedDevice || pending || !recoveryPage;
  element('page-title').textContent = managingFolders ? 'Refresh folders' : 'Connect your Mac';
  if (state.pairedDevice) {
    element('paired-name').textContent = `Paired with ${state.pairedDevice.name}`;
    if (!pending || !ownPeer) element('page-title').textContent = 'Cache';
    if (pending && !ownPeer) failure('This Umbrel is already connected to another Mac.');
    if (!pending) await loadSharedFolders();
  }
  buttons();
}
async function loadSharedFolders() {
  try {
    const folders = await request('/api/recovery/folders');
    const rows = folders.sort((a, b) => a.name.localeCompare(b.name, undefined, {numeric: true})).map(folder => {
      const row = document.createElement('li');
      const name = document.createElement('span'); name.textContent = folder.name; name.title = folder.name;
      row.append(name);
      if (folder.paused) {
        const state = document.createElement('small'); state.textContent = 'Paused on Umbrel'; row.append(state);
      }
      return row;
    });
    element('shared-folders').replaceChildren(...rows);
    element('shared-folders').hidden = !rows.length;
    element('folders-message').textContent = rows.length ? '' : 'No shared folders yet.';
  } catch (error) {
    element('folders-message').textContent = error.message;
  }
}

element('pair-form').addEventListener('submit', async event => {
  event.preventDefault(); if (busy || issued || !pending || !supported) return;
  if (Date.now() >= expires) { buttons(); failure('This request expired. Reopen Umbrel from Cache on your Mac.'); return; }
  busy = true; buttons(); failure();
  try {
    const {offer} = await request('/api/connect', {deviceID, name, consent: 'yes'});
    await handoff(offer);
  } catch (error) { failure(error.message); }
  finally { busy = false; buttons(); }
});
const connectURL = new URL('cache://connect'); connectURL.searchParams.set('host', location.hostname);
element('open-mac').href = connectURL.href;
element('manage-mac').href = connectURL.href;
// Navigate to Umbrel's own UI; never expose or proxy its backup API.
const dashboardURL = new URL(location.origin);
dashboardURL.port = '';
// Umbrel's .local dashboard defaults to HTTP; this pairing page stays on HTTPS.
if (dashboardURL.hostname.toLowerCase().endsWith('.local')) dashboardURL.protocol = 'http:';
element('backup-settings').href = new URL('/settings/backups/configure', dashboardURL).href;
// Wait for both deferred scripts before opening the recovery screen.
window.addEventListener('DOMContentLoaded', () => refresh().catch(error => failure(error.message)), {once: true});
