// Browse Syncthing's archive. Restore requests keep the existing confirmation and API.
let archive = [], recoveryFolders = [], archiveRequest = 0, archiveLoading = false, restoring = false;
const recoveryMessage = message => { element('recovery-message').textContent = message; };
const versionDate = value => {
  const date = new Date(value.versionTime);
  return Number.isFinite(date.getTime()) ? date.toLocaleString([], {dateStyle: 'medium', timeStyle: 'short'}) : 'Date unavailable';
};
const versionSize = value => {
  if (!Number.isFinite(value.size) || value.size < 0) return 'Size unavailable';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const unit = Math.min(4, Math.floor(Math.log10(Math.max(1, value.size)) / 3));
  return `${new Intl.NumberFormat(undefined, {maximumFractionDigits: 1}).format(value.size / 1000 ** unit)} ${units[unit]}`;
};
const fileKey = file => `${file.folder}/${file.path}`;
const fileName = file => file.path.split('/').pop();
const parentPath = file => [file.folderName, ...file.path.split('/').slice(0, -1)].join(' / ');
const isSystemFile = file => file.path.split('/').some(name => ['.DS_Store', 'Thumbs.db', 'desktop.ini'].includes(name) || name.startsWith('._'));

async function loadRecovery() {
  try {
    recoveryFolders = await request('/api/recovery/folders');
    recoveryFolders.sort((a, b) => a.name.localeCompare(b.name, undefined, {numeric: true}));
    element('recovery-folder').replaceChildren(new Option('All folders', ''), ...recoveryFolders.map(folder => new Option(folder.name, folder.id)));
    element('recovery-controls').inert = !recoveryFolders.length;
    if (!recoveryFolders.length) { renderArchive(); recoveryMessage('No shared folders yet.'); return; }
    await loadArchive();
  } catch (error) {
    element('recovery-controls').inert = true;
    element('recovery-files').setAttribute('aria-busy', 'false');
    element('recovery-count').textContent = 'Unavailable';
    recoveryMessage(error.message);
  }
}

async function loadArchive() {
  const generation = ++archiveRequest;
  archiveLoading = true; renderArchive(); recoveryMessage('');
  const selected = element('recovery-folder').value;
  try {
    const files = [], notes = [];
    for (const folder of recoveryFolders.filter(folder => !selected || folder.id === selected)) {
      if (folder.paused) { notes.push(`${folder.name} is paused.`); continue; }
      if (!folder.versioning) { if (selected) notes.push('Version history is off for this folder.'); continue; }
      try {
        const result = await request('/api/recovery/versions?' + new URLSearchParams({folder: folder.id}));
        if (generation !== archiveRequest) return;
        for (const [path, versions] of Object.entries(result.files)) {
          if (!Array.isArray(versions) || !versions.length) continue;
          files.push({folder: folder.id, folderName: folder.name, path,
            versions: [...versions].sort((a, b) => new Date(b.versionTime) - new Date(a.versionTime))});
        }
      } catch (error) {
        if (generation !== archiveRequest) return;
        if (selected) throw error;
        notes.push(`Couldn’t load ${folder.name}.`);
      }
    }
    if (generation !== archiveRequest) return;
    archive = files; archiveLoading = false;
    recoveryMessage(notes.join(' '));
    renderArchive();
  } catch (error) {
    if (generation === archiveRequest) {
      archiveLoading = false;
      element('recovery-files').setAttribute('aria-busy', 'false');
      element('recovery-count').textContent = 'Couldn’t refresh';
      recoveryMessage(error.message);
    }
  }
}

function renderArchive() {
  const list = element('recovery-files');
  const expanded = new Map([...list.querySelectorAll('details[open]')].map(row => [row.dataset.file, row.querySelector('select')?.value]));
  const scrollTop = list.scrollTop;
  const query = element('recovery-search').value.trim().toLocaleLowerCase();
  const selected = element('recovery-folder').value;
  const showSystem = element('recovery-system').checked;
  const matches = archive.filter(file => (!selected || file.folder === selected) && `${file.folderName}/${file.path}`.toLocaleLowerCase().includes(query));
  const files = matches.filter(file => showSystem || !isSystemFile(file));
  const hidden = matches.length - files.length;
  files.sort((a, b) => parentPath(a).localeCompare(parentPath(b), undefined, {numeric: true}) || fileName(a).localeCompare(fileName(b), undefined, {numeric: true}));
  element('recovery-count').textContent = archiveLoading ? 'Loading…' : `${files.length} ${files.length === 1 ? 'file' : 'files'}`;
  list.setAttribute('aria-busy', String(archiveLoading));
  const groups = new Map();
  files.forEach(file => {
    const key = `${file.folder}/${file.path.split('/').slice(0, -1).join('/')}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(file);
  });
  const sections = [...groups.values()].map(group => {
    const section = document.createElement('section'); section.className = 'file-group';
    const heading = document.createElement('h3'); heading.textContent = parentPath(group[0]); heading.title = heading.textContent;
    const rows = document.createElement('div'); rows.className = 'file-rows';
    rows.append(...group.map((file, index) => fileRow(file, expanded, `${sectionsID++}-${index}`)));
    section.append(heading, rows);
    return section;
  });
  if (!sections.length) {
    const empty = document.createElement('p'); empty.className = 'empty-state';
    empty.textContent = archiveLoading ? 'Loading saved files…' : hidden ? 'Only system files match. Turn on “Show system files” to see them.' : query ? 'No matching saved files.' : 'No saved versions in this folder yet.';
    sections.push(empty);
  }
  list.replaceChildren(...sections);
  list.scrollTop = scrollTop;
}
let sectionsID = 0;

function fileRow(file, expanded, id) {
  const {path, versions, folderName} = file;
  const row = document.createElement('details'); row.name = 'saved-files'; row.dataset.file = fileKey(file);
  row.open = expanded.has(fileKey(file));
  const summary = document.createElement('summary'); summary.title = `${folderName}/${path}`;
  const label = document.createElement('span'); label.className = 'file-label';
  const title = document.createElement('strong'); title.textContent = fileName(file);
  const date = document.createElement('small'); date.textContent = versionDate(versions[0]);
  label.append(title, date);
  const count = document.createElement('span'); count.className = 'version-count'; count.textContent = `${versions.length} ${versions.length === 1 ? 'version' : 'versions'}`;
  summary.append(label, count);
  const panel = document.createElement('div'); panel.className = 'version-panel';
  const versionLabel = document.createElement('label'); versionLabel.className = 'field-label'; versionLabel.textContent = 'Saved version'; versionLabel.htmlFor = `version-${id}`;
  const choices = document.createElement('select'); choices.id = versionLabel.htmlFor;
  choices.replaceChildren(...versions.map(version => new Option(`${versionDate(version)} · ${versionSize(version)}`, version.versionTime)));
  const previous = expanded.get(fileKey(file));
  if (versions.some(version => version.versionTime === previous)) choices.value = previous;
  const button = document.createElement('button'); button.textContent = 'Restore this version';
  button.addEventListener('click', () => restoreVersion(file, choices.value));
  if (versions.length > 1) panel.append(versionLabel, choices);
  else {
    const saved = document.createElement('p'); saved.textContent = `${versionDate(versions[0])} · ${versionSize(versions[0])}`; panel.append(saved);
  }
  panel.append(button); row.append(summary, panel);
  return row;
}

async function restoreVersion({folder, folderName, path}, version) {
  if (restoring || !confirm(`Restore “${folderName}/${path}”?\n\nThis replaces the current file, if one exists. The restored file syncs to your Mac when connected and this folder is selected.`)) return;
  restoring = true; element('recovery-controls').disabled = true; failure(); recoveryMessage('Restoring…');
  try {
    const result = await request('/api/recovery/restore', {folder, path, version});
    if (result.restored !== true) throw new Error('Restore could not be confirmed. Check the file before trying again.');
    await loadArchive();
    recoveryMessage(['Restored on Umbrel.', element('recovery-message').textContent].filter(Boolean).join(' '));
  } catch (error) {
    recoveryMessage('Check the file before retrying.'); failure(error.message);
  } finally {
    restoring = false; element('recovery-controls').disabled = false;
  }
}

element('recovery-folder').addEventListener('change', () => { failure(); loadArchive(); });
element('recovery-search').addEventListener('input', renderArchive);
element('recovery-system').addEventListener('change', renderArchive);

// Undo a mass deletion in one step: every file deleted from the chosen folder in the last day.
element('recovery-folder').addEventListener('change', () => {
  element('restore-deleted').disabled = !element('recovery-folder').value;
});
element('restore-deleted').addEventListener('click', async () => {
  const folder = recoveryFolders.find(item => item.id === element('recovery-folder').value);
  if (!folder || restoring || !confirm(`Restore every file deleted from “${folder.name}” in the last day?\n\nFiles that still exist aren’t replaced. Restored files sync to every Mac with this folder.`)) return;
  restoring = true; element('restore-deleted').disabled = true; recoveryMessage('Restoring…');
  try {
    const result = await request('/api/recovery/restore-deleted', {folder: folder.id});
    recoveryMessage(result.restored ? `Restored ${result.restored} file${result.restored === 1 ? '' : 's'}${result.failed ? `; ${result.failed} couldn’t be restored` : ''}.` : 'Nothing deleted in the last day.');
    await loadArchive();
  } catch (error) { recoveryMessage(error.message); }
  finally { restoring = false; element('restore-deleted').disabled = !element('recovery-folder').value; }
});
