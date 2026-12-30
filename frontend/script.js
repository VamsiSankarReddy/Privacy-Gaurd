const form = document.querySelector('#upload-form');
const status = document.querySelector('#status');
const results = document.querySelector('#results');
const entityList = document.querySelector('#entities');
const selectAll = document.querySelector('#select-all');
let analyzed = null;
let dragSelection = null;
let suppressDragClick = false;

const methodNames = { regex: 'Regex', rule: 'Rule-based', nlp: 'NLP' };

async function readError(response, fallback) {
  try {
    const data = await response.json();
    return data.detail || fallback;
  } catch {
    return fallback;
  }
}

function syncSelectAll() {
  const checkboxes = [...entityList.querySelectorAll('input[type="checkbox"]')];
  const selectedCount = checkboxes.filter(input => input.checked).length;
  selectAll.checked = checkboxes.length > 0 && selectedCount === checkboxes.length;
  selectAll.indeterminate = selectedCount > 0 && selectedCount < checkboxes.length;
}

selectAll.addEventListener('change', () => {
  entityList.querySelectorAll('input[type="checkbox"]').forEach(input => {
    input.checked = selectAll.checked;
  });
  syncSelectAll();
});

entityList.addEventListener('change', event => {
  if (event.target.matches('input[type="checkbox"]')) syncSelectAll();
});

entityList.addEventListener('pointerdown', event => {
  if (event.button !== 0 || event.pointerType === 'touch') return;
  const row = event.target.closest('.entity.group');
  const checkbox = row?.querySelector('input[type="checkbox"]');
  if (!checkbox) return;
  dragSelection = { origin: checkbox, checked: !checkbox.checked, moved: false };
  document.body.classList.add('selecting-entities');
});

entityList.addEventListener('pointerover', event => {
  if (!dragSelection) return;
  const row = event.target.closest('.entity.group');
  const checkbox = row?.querySelector('input[type="checkbox"]');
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
  const completedSelection = dragSelection;
  const didDrag = completedSelection.moved;
  if (didDrag) completedSelection.origin.checked = completedSelection.checked;
  dragSelection = null;
  document.body.classList.remove('selecting-entities');
  if (didDrag) {
    syncSelectAll();
    suppressDragClick = true;
    window.setTimeout(() => { suppressDragClick = false; }, 0);
  }
});

document.addEventListener('pointercancel', () => {
  dragSelection = null;
  document.body.classList.remove('selecting-entities');
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  const file = document.querySelector('#document').files[0];
  if (!file) return;
  status.textContent = 'Scanning…';
  try {
    const body = new FormData();
    body.append('file', file);
    const response = await fetch('/api/analyze', { method: 'POST', body });
    if (!response.ok) throw new Error(await readError(response, 'Could not scan file.'));
    analyzed = await response.json();
    document.querySelector('#preview').textContent = analyzed.text;

    entityList.replaceChildren();
    selectAll.checked = false;
    selectAll.indeterminate = false;
    analyzed.groups.forEach((group, index) => {
      const row = document.createElement('label');
      row.className = 'entity group';
      const check = document.createElement('input');
      check.type = 'checkbox';
      check.value = index;
      check.checked = false;
      row.append(check);

      const title = document.createElement('div');
      title.className = 'group-title';
      title.textContent = `${group.entity_type} — ${group.entity_text}`;
      row.append(title);

      const count = document.createElement('div');
      count.className = 'group-count';
      count.textContent = `Occurrence: ${group.occurrence_count}`;
      row.append(count);

      const methods = document.createElement('div');
      methods.className = 'method-badges';
      for (const method of group.methods) {
        const badge = document.createElement('span');
        badge.className = `method-badge method-${method}`;
        badge.textContent = methodNames[method] || method;
        methods.append(badge);
      }
      row.append(methods);
      entityList.append(row);
    });
    results.classList.remove('hidden');
    status.textContent = `Found ${analyzed.groups.length} grouped candidate(s) across ${analyzed.entities.length} distinct occurrence(s). Review before protection.`;
  } catch (error) {
    status.textContent = error.message;
  }
});

document.querySelector('#mask-button').addEventListener('click', async event => {
  if (!analyzed) return;
  const button = event.currentTarget;
  const selected = [...document.querySelectorAll('#entities input:checked')]
    .map(input => Number(input.value));
  const outputFormat = document.querySelector('input[name="output-format"]:checked').value;
  const protectionMethod = document.querySelector('input[name="protection-method"]:checked').value;
  const methodLabels = {
    mask: 'category masking',
    redact: 'full redaction',
    partial: 'partial masking',
    pseudonymize: 'pseudonymization',
  };
  button.disabled = true;
  status.textContent = `Applying ${methodLabels[protectionMethod]} and generating the protected document…`;
  try {
    const protectionResponse = await fetch('/api/protect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text: analyzed.text,
        groups: analyzed.groups,
        selected,
        protection_method: protectionMethod,
      }),
    });
    if (!protectionResponse.ok) throw new Error(await readError(protectionResponse, 'Protection failed.'));
    const protectedDocument = await protectionResponse.json();

    const downloadResponse = await fetch('/api/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text: protectedDocument.text,
        output_format: outputFormat,
        protection_method: protectionMethod,
      }),
    });
    if (!downloadResponse.ok) {
      throw new Error(await readError(downloadResponse, 'Could not generate the protected document.'));
    }

    const blob = await downloadResponse.blob();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    const filenameSuffix = {
      mask: 'masked',
      redact: 'redacted',
      partial: 'partially-masked',
      pseudonymize: 'pseudonymized',
    }[protectionMethod];
    link.download = `privacyguard-${filenameSuffix}.${outputFormat}`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 0);
    status.textContent = `${methodLabels[protectionMethod]} ${outputFormat.toUpperCase()} downloaded.`;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
