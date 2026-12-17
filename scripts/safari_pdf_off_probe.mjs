// Test-only, served on an ephemeral Safari QA origin, never in dist.
const fixture = document.querySelector('#fixture'), status = document.querySelector('#result');
const open = document.querySelector('#open-fixture');
open.onclick = () => fixture.click();
const expectedOff = 'В этой версии поддерживается только DOCX.';
const require = (ok, message) => { if (!ok) throw Error(message); };
const page = async () => {
  const iframe = document.createElement('iframe');
  iframe.title = 'Pinned DOCX-only app';
  const loaded = new Promise(resolve => iframe.addEventListener('load', resolve, {once:true}));
  iframe.src = '/gost/#pdf-demo';
  document.body.append(iframe);
  await loaded;
  const win = iframe.contentWindow, doc = win.document;
  const deadline = Date.now() + 8000;
  let input;
  while (!(input = doc.querySelector('#word-file')) && Date.now() < deadline)
    await new Promise(resolve => setTimeout(resolve, 50));
  require(input?.accept.split(',').sort().join(',') ===
    '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'PDF advertised by product file picker');
  require(win.location.hash === '#pdf-demo' &&
    !doc.querySelector('[href="#pdf-demo"], .demo-label, [role=tab], #pdf-limits') &&
    doc.querySelector('.dropzone'), 'Direct PDF fragment entered demo mode');
  return {iframe, win, doc, input};
};
const clean = doc => !doc.querySelector('a[download], .file-summary, .status .progress');
async function negative(kind, pdf) {
  const {iframe, win, doc, input} = await page();
  try {
    require(clean(doc) && !doc.querySelector('.error'), 'Stale product state');
    const dataTransfer = new win.DataTransfer();
    dataTransfer.items.add(pdf);
    require(dataTransfer.files.length === 1 && dataTransfer.files[0].name === pdf.name &&
      dataTransfer.files[0].size === pdf.size, 'Safari did not transfer chosen PDF');
    if (kind === 'change') {
      // Only dispatch in the test. Do not change the app input filter or product bundle.
      input.files = dataTransfer.files;
      require(input.accept === '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'Unexpected app input configuration');
      input.dispatchEvent(new win.Event('change', {bubbles:true}));
    } else {
      const canceled = !doc.querySelector('.dropzone').dispatchEvent(
        new win.DragEvent('drop', {bubbles:true, cancelable:true, dataTransfer}));
      require(canceled, 'Product Safari drop handler did not run');
    }
    const deadline = Date.now() + 12000;
    let rejected = false;
    do {
      require(clean(doc), 'Product exposed an output or began formatting the PDF');
      if (doc.querySelector('[role=status] .error')?.innerText.trim() === expectedOff) rejected = true;
      if (!rejected) await new Promise(resolve => setTimeout(resolve, 50));
    } while (!rejected && Date.now() < deadline);
    require(rejected, 'Expected explicit app refusal: ' + kind);
    // Ensure no stale state surfaces after the refusal has rendered.
    await new Promise(resolve => setTimeout(resolve, 250));
    require(clean(doc), 'Unexpected output after the PDF refusal');
  } finally { iframe.remove(); }
}
fixture.addEventListener('change', async event => {
  try {
    const pdf = fixture.files[0];
    require(event.isTrusted && fixture.files.length === 1 && pdf?.name === fixture.dataset.filename,
      'PDF must come through a trusted native selection');
    const bytes = await pdf.arrayBuffer();
    const hex = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
      n => n.toString(16).padStart(2, '0')).join('');
    require(hex === fixture.dataset.sha, 'Native Safari PDF bytes do not match synthetic control');
    await negative('change', pdf);
    await negative('drop', pdf);
    status.textContent = 'FKGOST PDF OFF VERIFIED';
  } catch (error) {
    status.textContent = 'FKGOST PDF OFF HOLD: ' + String(error.message || error);
  }
}, {once:true});
page().then(({iframe}) => {
  iframe.remove();
  // Only enable the permissive test input after verifying the actual product input filter.
  fixture.disabled = false;
  open.disabled = false;
  status.textContent = 'FKGOST PDF OFF READY';
}, error => { status.textContent = 'FKGOST PDF OFF HOLD: ' + String(error.message || error); });
