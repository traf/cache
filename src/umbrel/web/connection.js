let connectedMac = null;

function showConnection(state) {
  connectedMac = state.pairedDevice;
  for (const id of ['start', 'pair', 'paired', 'recovery']) element(id).hidden = true;
  element('connection').hidden = false;
  element('page-title').textContent = 'Connection';
  element('page-back').hidden = false;
  element('page-icon').hidden = true;
  element('connection-state').textContent = connectedMac ? `Paired with ${connectedMac.name}` : 'No Mac has access.';
  element('revoke-mac').hidden = !connectedMac;
  element('revoke-mac').disabled = busy;
  element('connect-mac').hidden = !!connectedMac;
  element('connect-mac').href = connectURL.href;
}

element('revoke-mac').addEventListener('click', async () => {
  if (busy || !connectedMac) return;
  const peer = connectedMac;
  if (!confirm(`Revoke access for ${peer.name}? Files remain on both devices. This cannot erase copies on a lost Mac.`)) return;
  busy = true;
  element('revoke-mac').disabled = true;
  failure();
  try {
    await request('/api/revoke', {deviceID: peer.deviceID, consent: 'revoke'});
    await refresh();
  } catch (error) { failure(error.message); }
  finally { busy = false; element('revoke-mac').disabled = false; }
});
