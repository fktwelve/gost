import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { loadPyodide } from 'pyodide';

const temp = mkdtempSync(join(tmpdir(), 'fkgost-wasm-'));
try {
  const inputPath = join(temp, 'input.docx');
  const outputPath = join(temp, 'output.docx');
  const large = process.argv.includes('--large') ? ['--large'] : [];
  execFileSync('python3', ['tests/synthetic.py', ...large, inputPath]);
  const pyodide = await loadPyodide();
  pyodide.runPython(readFileSync(new URL('../engine_py/spike.py', import.meta.url), 'utf8'));
  const roundtrip = pyodide.globals.get('roundtrip');
  const input = pyodide.toPy(new Uint8Array(readFileSync(inputPath)));
  const start = performance.now();
  const result = roundtrip(input);
  const elapsed = Math.round(performance.now() - start);
  try {
    writeFileSync(outputPath, result instanceof Uint8Array ? result : result.toJs());
    execFileSync('python3', ['tests/synthetic.py', inputPath, outputPath]);
    const wasmMiB = pyodide._module.HEAPU8.buffer.byteLength / (1024 * 1024);
    console.log(`Pyodide roundtrip: CRC and all parts match; ${elapsed} ms; ${wasmMiB} MiB WASM heap`);
  } finally {
    result.destroy?.();
    input.destroy?.();
    roundtrip.destroy();
  }
} finally {
  rmSync(temp, { recursive: true, force: true });
}
