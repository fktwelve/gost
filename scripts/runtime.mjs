import { cp, mkdir } from 'node:fs/promises';

const runtime = new URL('../public/runtime-0.27.0/', import.meta.url);
await mkdir(runtime, { recursive: true });
for (const name of [
  'pyodide.mjs', 'pyodide.asm.js', 'pyodide.asm.wasm',
  'pyodide-lock.json', 'python_stdlib.zip',
]) {
  await cp(new URL('../node_modules/pyodide/' + name, import.meta.url), new URL(name, runtime));
}

const licenses = new URL('../public/licenses/', import.meta.url);
await mkdir(licenses, { recursive: true });
for (const name of ['PYODIDE-MPL-2.0.txt', 'CPYTHON-LICENSE.txt', 'NOTICE.txt']) {
  await cp(new URL('./licenses/' + name, import.meta.url), new URL(name, licenses));
}
await cp(new URL('../node_modules/react/LICENSE', import.meta.url), new URL('REACT-LICENSE.txt', licenses));
await cp(new URL('../node_modules/react-dom/LICENSE', import.meta.url), new URL('REACT-DOM-LICENSE.txt', licenses));
for (const [module, sourceName, targetName] of [
  ['pdfjs-dist', 'LICENSE', 'PDFJS-LICENSE.txt'],
  ['docx-preview', 'LICENSE', 'DOCX-PREVIEW-LICENSE.txt'],
  ['pdf-lib', 'LICENSE.md', 'PDF-LIB-LICENSE.txt'],
  ['html-to-image', 'LICENSE', 'HTML-TO-IMAGE-LICENSE.txt'],
  ['jszip', 'LICENSE.markdown', 'JSZIP-LICENSE.txt'],
]) {
  const source = new URL('../node_modules/' + module + '/' + sourceName, import.meta.url);
  await cp(source, new URL(targetName, licenses));
}
