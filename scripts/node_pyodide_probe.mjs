// Test-only Node adapter for the browser-distributed Pyodide bundle.
// No change to distribution assets or the browser runtime.
import {createRequire} from 'node:module';
import {resolve} from 'node:path';
import {loadPyodide} from '../dist/runtime-0.27.0/pyodide.mjs';

export function loadLocalPyodide() {
  const root=resolve('dist/runtime-0.27.0');
  globalThis.require ??= createRequire(root+'/package.json');
  globalThis.__dirname ??= root;
  return loadPyodide({indexURL:root+'/'});
}
