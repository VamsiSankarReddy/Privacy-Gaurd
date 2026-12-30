const form = document.querySelector('#upload-form');
const status = document.querySelector('#status');
const results = document.querySelector('#results');
let analyzed = null;

const methodNames = { regex: 'Regex', rule: 'Rule-based', nlp: 'NLP' };

async function readError(response, fallback) {
  try {
    const data = await response.json();
    return data.detail || fallback;
  } catch {
    return fallback;
  }
}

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

    const list = document.querySelector('#entities');
    list.replaceChildren();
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
      list.append(row);
    });
    results.classList.remove('hidden');
    status.textContent = `Found ${analyzed.groups.length} grouped candidate(s) across ${analyzed.entities.length} distinct occurrence(s). Review before masking.`;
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
  button.disabled = true;
  status.textContent = 'Masking and generating the protected document…';
  try {
    const maskResponse = await fetch('/api/mask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: analyzed.text, groups: analyzed.groups, selected }),
    });
    if (!maskResponse.ok) throw new Error(await readError(maskResponse, 'Masking failed.'));
    const protectedDocument = await maskResponse.json();

    const downloadResponse = await fetch('/api/download', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: protectedDocument.text, output_format: outputFormat }),
    });
    if (!downloadResponse.ok) {
      throw new Error(await readError(downloadResponse, 'Could not generate the protected document.'));
    }

    const blob = await downloadResponse.blob();
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `privacyguard-masked.${outputFormat}`;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 0);
    status.textContent = `Protected ${outputFormat.toUpperCase()} file downloaded.`;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
