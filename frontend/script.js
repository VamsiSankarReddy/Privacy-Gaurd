const byId = id => document.getElementById(id);
const status = byId('status');
const results = byId('results');
const entityList = byId('entities');
const selectAll = byId('select-all');
const dropZone = byId('drop-zone');
let uploadedFile = null;
let analyzed = null;
let currentKey = null;
let currentEncryptedPackage = null;
let recipientMaterial = null;
let dragSelection = null;
let suppressDragClick = false;
let scannedCount = 0;
const methodNames = { regex: 'Regex', rule: 'Rule-based', nlp: 'NLP' };
const protectionNames = { mask: 'Category masking', redact: 'Full redaction', partial: 'Partial masking', pseudonymize: 'Pseudonymization', encrypt: 'Selective encryption' };

async function readError(response, fallback) {
  try { const data = await response.json(); return data.detail || fallback; }
  catch { return fallback; }
}

async function jsonRequest(path, body) {
  const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!response.ok) throw new Error(await readError(response, 'The request could not be completed.'));
  return response.json();
}

function setStatus(message, error = false) {
  status.textContent = message;
  status.classList.toggle('error', error);
}

function selectedIndexes() {
  return [...entityList.querySelectorAll('input[type="checkbox"]:checked')].map(input => Number(input.value));
}

function syncSelectAll() {
  const checkboxes = [...entityList.querySelectorAll('input[type="checkbox"]')];
  const selectedCount = checkboxes.filter(input => input.checked).length;
  selectAll.checked = checkboxes.length > 0 && selectedCount === checkboxes.length;
  selectAll.indeterminate = selectedCount > 0 && selectedCount < checkboxes.length;
  byId('selected-count').textContent = `${selectedCount} selected`;
  byId('protect-button').disabled = !analyzed || selectedCount === 0;
  checkboxes.forEach(input => input.closest('.entity')?.classList.toggle('selected', input.checked));
}

function chooseFile(file) {
  if (!file) return;
  uploadedFile = file;
  byId('file-label').textContent = file.name;
  byId('scan-button').disabled = false;
  setStatus(`${file.name} is ready to scan.`);
}

byId('document-file').addEventListener('change', event => chooseFile(event.target.files[0]));
for (const type of ['dragenter', 'dragover']) dropZone.addEventListener(type, event => {
  event.preventDefault();
  dropZone.classList.add('drag-over');
});
for (const type of ['dragleave', 'drop']) dropZone.addEventListener(type, event => {
  event.preventDefault();
  dropZone.classList.remove('drag-over');
});
dropZone.addEventListener('drop', event => chooseFile(event.dataTransfer.files[0]));

selectAll.addEventListener('change', () => {
  entityList.querySelectorAll('input[type="checkbox"]').forEach(input => { input.checked = selectAll.checked; });
  syncSelectAll();
});
entityList.addEventListener('change', event => {
  if (event.target.matches('input[type="checkbox"]')) syncSelectAll();
});
entityList.addEventListener('pointerdown', event => {
  if (event.button !== 0 || event.pointerType === 'touch') return;
  const checkbox = event.target.closest('.entity.group')?.querySelector('input[type="checkbox"]');
  if (!checkbox) return;
  dragSelection = { origin: checkbox, checked: !checkbox.checked, moved: false };
  document.body.classList.add('selecting-entities');
});
entityList.addEventListener('pointerover', event => {
  if (!dragSelection) return;
  const checkbox = event.target.closest('.entity.group')?.querySelector('input[type="checkbox"]');
  if (!checkbox || checkbox === dragSelection.origin) return;
  dragSelection.moved = true;
  checkbox.checked = dragSelection.checked;
  syncSelectAll();
});
entityList.addEventListener('click', event => {
  if (!suppressDragClick) return;
  event.preventDefault();
  event.stopPropagation();
  suppressDragClick = false;
  syncSelectAll();
});
document.addEventListener('pointerup', () => {
  if (!dragSelection) return;
  const completed = dragSelection;
  dragSelection = null;
  document.body.classList.remove('selecting-entities');
  if (completed.moved) {
    completed.origin.checked = completed.checked;
    syncSelectAll();
    suppressDragClick = true;
    window.setTimeout(() => { suppressDragClick = false; }, 0);
  }
});
document.addEventListener('pointercancel', () => {
  dragSelection = null;
  document.body.classList.remove('selecting-entities');
});

function renderGroups() {
  entityList.replaceChildren();
  for (const [index, group] of analyzed.groups.entries()) {
    const row = document.createElement('label');
    row.className = 'entity group';
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.value = String(index);
    checkbox.checked = false;
    checkbox.setAttribute('aria-label', `Select ${group.entity_type} group ${group.entity_text}`);
    const title = document.createElement('div');
    title.className = 'group-title';
    const category = document.createElement('span');
    category.className = 'entity-category';
    category.textContent = group.entity_type;
    const value = document.createElement('span');
    value.className = 'entity-value';
    value.textContent = ` — ${group.entity_text}`;
    title.append(category, value);
    const count = document.createElement('div');
    count.className = 'group-count';
    count.textContent = `Occurrence: ${group.occurrence_count}`;
    const methods = document.createElement('div');
    methods.className = 'method-badges';
    for (const method of group.methods || []) {
      const badge = document.createElement('span');
      badge.className = `method-badge method-${method}`;
      badge.textContent = methodNames[method] || method;
      methods.append(badge);
    }
    row.append(checkbox, title, count, methods);
    entityList.append(row);
  }
  selectAll.checked = false;
  selectAll.indeterminate = false;
  syncSelectAll();
}

byId('scan-button').addEventListener('click', async event => {
  if (!uploadedFile) return;
  const button = event.currentTarget;
  button.disabled = true;
  setStatus('Extracting text and checking for sensitive information…');
  try {
    const body = new FormData();
    body.append('file', uploadedFile);
    const response = await fetch('/api/analyze', { method: 'POST', body });
    if (!response.ok) throw new Error(await readError(response, 'Could not scan this document.'));
    analyzed = await response.json();
    currentEncryptedPackage = null;
    byId('preview').textContent = analyzed.text;
    byId('stat-groups').textContent = analyzed.groups.length;
    byId('stat-occurrences').textContent = analyzed.entities.length;
    byId('stat-documents').textContent = String(++scannedCount);
    byId('results-summary').textContent = `${analyzed.groups.length} grouped candidates across ${analyzed.entities.length} distinct occurrences. Review before protection.`;
    renderGroups();
    results.classList.remove('hidden');
    byId('encrypted-status').textContent = 'Scan and encrypt selected groups to create an encrypted package.';
    byId('encrypted-status').classList.remove('ready');
    byId('share-password-button').disabled = true;
    byId('share-recipient-button').disabled = true;
    setStatus('Scan complete. Detection results are candidates and may need manual review.');
    results.scrollIntoView({ behavior: 'smooth', block: 'start' });
  } catch (error) {
    setStatus(error.message, true);
  } finally { button.disabled = !uploadedFile; }
});

document.querySelectorAll('input[name="protection-method"]').forEach(input => input.addEventListener('change', () => {
  byId('format-controls').classList.toggle('hidden', input.value === 'encrypt' && input.checked);
}));

function triggerDownload(blob, filename) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 0);
}
function downloadJson(value, filename) {
  triggerDownload(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }), filename);
}
async function readJsonFile(fileInput) {
  const file = fileInput.files[0];
  if (!file) throw new Error('Choose the required package file first.');
  if (file.size > 25 * 1024 * 1024) throw new Error('Package file exceeds the 25 MiB browser limit.');
  try { return JSON.parse(await file.text()); }
  catch { throw new Error('The selected file is not a valid PrivacyGuard JSON package.'); }
}

byId('protect-button').addEventListener('click', async event => {
  if (!analyzed) return;
  const selected = selectedIndexes();
  if (!selected.length) return;
  const button = event.currentTarget;
  const protectionMethod = document.querySelector('input[name="protection-method"]:checked').value;
  button.disabled = true;
  setStatus(`${protectionNames[protectionMethod]} is being applied…`);
  try {
    if (protectionMethod === 'encrypt') {
      if (!currentKey) currentKey = (await jsonRequest('/api/security/keys/generate', {})).key_b64;
      updateKeyState();
      const result = await jsonRequest('/api/security/encrypt', {
        text: analyzed.text, groups: analyzed.groups, selected, key_b64: currentKey,
      });
      currentEncryptedPackage = result.package;
      byId('encrypted-status').textContent = `Encrypted document ${result.package.document_id.slice(0, 12)}… is ready for offline sharing.`;
      byId('encrypted-status').classList.add('ready');
      byId('share-password-button').disabled = false;
      byId('share-recipient-button').disabled = false;
      downloadJson(result.package, 'privacyguard-encrypted.pgenc');
      setStatus('Encrypted .pgenc package downloaded. Keep the AES key or protected key backup separate.');
      byId('secure-tools').scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    const protectedResult = await jsonRequest('/api/protect', {
      text: analyzed.text, groups: analyzed.groups, selected, protection_method: protectionMethod,
    });
    const outputFormat = document.querySelector('input[name="output-format"]:checked').value;
    const response = await fetch('/api/download', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: protectedResult.text, output_format: outputFormat, protection_method: protectionMethod }),
    });
    if (!response.ok) throw new Error(await readError(response, 'Could not generate the protected document.'));
    const suffix = { mask: 'masked', redact: 'redacted', partial: 'partially-masked', pseudonymize: 'pseudonymized' }[protectionMethod];
    triggerDownload(await response.blob(), `privacyguard-${suffix}.${outputFormat}`);
    setStatus(`${protectionNames[protectionMethod]} ${outputFormat.toUpperCase()} downloaded.`);
  } catch (error) { setStatus(error.message, true); }
  finally { syncSelectAll(); }
});

function updateKeyState() {
  byId('key-indicator').classList.toggle('ready', Boolean(currentKey));
  byId('key-status').textContent = currentKey ? 'AES-256 key loaded in browser memory' : 'No key loaded';
  byId('export-key').disabled = !currentKey;
  byId('forget-key').disabled = !currentKey;
  byId('share-password-button').disabled = !currentEncryptedPackage || !currentKey;
  byId('share-recipient-button').disabled = !currentEncryptedPackage || !currentKey;
  byId('decrypt-button').disabled = !byId('package-file').files.length;
}

byId('generate-key').addEventListener('click', async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    currentKey = (await jsonRequest('/api/security/keys/generate', {})).key_b64;
    updateKeyState();
    byId('decrypt-status').textContent = '';
  } catch (error) { setStatus(error.message, true); }
  finally { button.disabled = false; }
});
byId('forget-key').addEventListener('click', () => {
  currentKey = null;
  updateKeyState();
  byId('key-status').textContent = 'Key reference cleared from this page';
});

byId('export-key').addEventListener('click', async () => {
  const passphrase = byId('key-passphrase').value;
  try {
    const result = await jsonRequest('/api/security/keys/export', { key_b64: currentKey, passphrase });
    downloadJson(result.package, 'privacyguard-protected.pgkey');
    byId('key-passphrase').value = '';
    byId('key-status').textContent = 'Password-protected key backup downloaded';
  } catch (error) { byId('decrypt-status').textContent = error.message; }
});

byId('key-file').addEventListener('change', async event => {
  const file = event.target.files[0];
  byId('key-file-name').textContent = file?.name || 'Protected key file';
  if (!file) return;
  try {
    const package = await readJsonFile(event.target);
    const result = await jsonRequest('/api/security/keys/import', { package, passphrase: byId('key-passphrase').value });
    currentKey = result.key_b64;
    updateKeyState();
    byId('key-passphrase').value = '';
    byId('decrypt-status').textContent = 'Protected key imported into browser memory.';
  } catch (error) { byId('decrypt-status').textContent = error.message; }
});

byId('generate-recipient').addEventListener('click', async event => {
  const button = event.currentTarget;
  const passphrase = byId('recipient-passphrase').value;
  button.disabled = true;
  try {
    recipientMaterial = await jsonRequest('/api/security/recipients/generate', { passphrase });
    byId('public-key-output').value = recipientMaterial.public_key_pem;
    byId('recipient-fingerprint').textContent = recipientMaterial.fingerprint;
    byId('recipient-output').classList.remove('hidden');
    byId('recipient-passphrase').value = '';
  } catch (error) { byId('decrypt-status').textContent = error.message; }
  finally { button.disabled = false; }
});
byId('download-public-key').addEventListener('click', () => {
  if (recipientMaterial) triggerDownload(new Blob([recipientMaterial.public_key_pem], { type: 'application/x-pem-file' }), 'privacyguard-recipient-public.pem');
});
byId('download-private-key').addEventListener('click', () => {
  if (recipientMaterial) downloadJson(recipientMaterial.private_key_package, 'privacyguard-recipient-private.pgpriv');
});

byId('share-password-button').addEventListener('click', async event => {
  if (!currentEncryptedPackage || !currentKey) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const result = await jsonRequest('/api/security/share/password', {
      package: currentEncryptedPackage, key_b64: currentKey, password: byId('share-password').value,
    });
    downloadJson(result.package, 'privacyguard-password-share.pgshare');
    byId('share-password').value = '';
    byId('encrypted-status').textContent = 'Password share package downloaded. Send the passphrase through a separate channel.';
  } catch (error) { byId('encrypted-status').textContent = error.message; }
  finally { button.disabled = false; }
});
byId('share-recipient-button').addEventListener('click', async event => {
  if (!currentEncryptedPackage || !currentKey) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const result = await jsonRequest('/api/security/share/recipient', {
      package: currentEncryptedPackage, key_b64: currentKey,
      recipient_public_key_pem: byId('recipient-public-key').value,
    });
    downloadJson(result.package, 'privacyguard-recipient-share.pgshare');
    byId('encrypted-status').textContent = `Recipient share package downloaded for fingerprint ${result.package.recipient_fingerprint.slice(0, 16)}…`;
  } catch (error) { byId('encrypted-status').textContent = error.message; }
  finally { button.disabled = false; }
});

byId('package-file').addEventListener('change', updateKeyState);
byId('decrypt-mode').addEventListener('change', () => {
  const mode = byId('decrypt-mode').value;
  byId('decrypt-key-fields').classList.toggle('hidden', mode !== 'key');
  byId('decrypt-password-fields').classList.toggle('hidden', mode !== 'password');
  byId('decrypt-recipient-fields').classList.toggle('hidden', mode !== 'recipient');
});
byId('decrypt-button').addEventListener('click', async event => {
  const button = event.currentTarget;
  button.disabled = true;
  byId('decrypt-status').textContent = 'Checking package authentication…';
  byId('decrypted-preview').classList.add('hidden');
  try {
    const package = await readJsonFile(byId('package-file'));
    const mode = byId('decrypt-mode').value;
    let result;
    if (mode === 'key') {
      if (!currentKey) throw new Error('Generate or import the matching AES key first.');
      const route = package.format === 'privacyguard-password-share' || package.format === 'privacyguard-recipient-share'
        ? null : '/api/security/decrypt/key';
      if (!route) throw new Error('Choose the matching password or recipient opening method for this share package.');
      result = await jsonRequest(route, { package, key_b64: currentKey });
    } else if (mode === 'password') {
      result = await jsonRequest('/api/security/decrypt/password', { package, password: byId('open-password').value });
    } else {
      const privatePackage = await readJsonFile(byId('private-key-file'));
      result = await jsonRequest('/api/security/decrypt/recipient', {
        package, private_key_package: privatePackage,
        private_key_passphrase: byId('private-key-passphrase').value,
      });
    }
    byId('decrypted-preview').textContent = result.text;
    byId('decrypted-preview').classList.remove('hidden');
    if (mode === 'password') byId('open-password').value = '';
    if (mode === 'recipient') byId('private-key-passphrase').value = '';
    byId('decrypt-status').textContent = 'Package authenticated and opened. The recovered text is shown only in this page.';
  } catch (error) { byId('decrypt-status').textContent = error.message; }
  finally { button.disabled = !byId('package-file').files.length; }
});

function metric(value) { return Number(value || 0).toFixed(3); }
async function loadEvaluation() {
  const output = byId('evaluation-status');
  const content = byId('evaluation-content');
  output.textContent = 'Calculating exact-span metrics…';
  content.classList.add('hidden');
  try {
    const response = await fetch('/api/evaluation');
    if (!response.ok) throw new Error(await readError(response, 'Synthetic evaluation is unavailable.'));
    const data = await response.json();
    byId('evaluation-summary').replaceChildren();
    const metrics = [
      [`Documents`, `${data.document_count} synthetic`],
      [`Ground-truth entities`, data.ground_truth_entity_count],
      ['Overall precision', metric(data.precision)],
      ['Overall recall', metric(data.recall)],
      ['Overall F1', metric(data.f1)],
    ];
    for (const [label, value] of metrics) {
      const chip = document.createElement('div'); chip.className = 'metric-chip';
      const name = document.createElement('span'); name.textContent = label;
      const number = document.createElement('b'); number.textContent = value;
      chip.append(name, number); byId('evaluation-summary').append(chip);
    }
    const body = byId('evaluation-rows'); body.replaceChildren();
    for (const [category, result] of Object.entries(data.per_category || {})) {
      const row = document.createElement('tr');
      for (const value of [category, result.true_positives, result.false_positives, result.false_negatives,
        metric(result.precision), metric(result.recall), metric(result.f1)]) {
        const cell = document.createElement('td'); cell.textContent = String(value); row.append(cell);
      }
      body.append(row);
    }
    const heldout = data.per_split?.heldout;
    const nlp = data.nlp_available ? 'spaCy enabled' : 'spaCy unavailable';
    byId('evaluation-note').textContent = `${data.limitation} Corpus split: ${Object.entries(data.per_split || {}).map(([split, result]) => `${split} ${result.true_positives}/${result.true_positives + result.false_positives + result.false_negatives} exact matches, P ${metric(result.precision)}, R ${metric(result.recall)}, F1 ${metric(result.f1)}`).join('; ')}. ${nlp}. ${heldout ? 'Heldout scores are reported as a smoke-check only and do not estimate general performance.' : ''}`;
    output.textContent = `Exact-span evaluation calculated · ${data.matching}`;
    content.classList.remove('hidden');
  } catch (error) { output.textContent = error.message; }
}
byId('refresh-evaluation').addEventListener('click', loadEvaluation);

async function init() {
  try {
    const response = await fetch('/api/health');
    if (!response.ok) throw new Error('unavailable');
    const health = await response.json();
    byId('stat-nlp').textContent = health.nlp === 'enabled' ? 'Enabled' : 'Optional';
    byId('stat-nlp').title = health.nlp === 'enabled' ? 'spaCy model loaded' : 'spaCy unavailable; Regex and rule-based detection remain available';
  } catch { byId('stat-nlp').textContent = 'Offline'; }
  await loadEvaluation();
}
init();
