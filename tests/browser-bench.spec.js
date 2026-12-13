import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync, statSync } from 'node:fs';
import { dirname } from 'node:path';

test('desktop memory and time for nominal 1, 5, 10 and 20 MiB', async ({ browserName, page }, info) => {
  test.skip(browserName !== 'chromium', 'Benchmark targets the desktop Chromium project');
  test.setTimeout(300_000);
  await page.goto('/gost/');
  for (const size of [1, 5, 10, 20]) {
    const input = info.outputPath(`input-${size}.docx`);
    const output = info.outputPath(`output-${size}.docx`);
    mkdirSync(dirname(input), { recursive: true });
    execFileSync('python3', ['-c', [
      'from pathlib import Path', 'import sys', 'from tests.synthetic import sample',
      'Path(sys.argv[1]).write_bytes(sample(int(sys.argv[2]) * 1024 * 1024 - 64 * 1024))',
    ].join('\n'), input, String(size)]);
    const operationStart = Date.now();
    await page.getByLabel('Исходный документ').setInputFiles(input);
    const action = page.getByRole('button', { name: 'Оформить документ' });
    await expect(action).toBeEnabled({ timeout: 90_000 });
    await action.click();
    const link = page.getByRole('link', { name: 'Скачать DOCX' });
    await expect(link).toBeVisible({ timeout: 90_000 });
    const panel = page.locator('.output');
    const download = page.waitForEvent('download');
    await link.click();
    await (await download).saveAs(output);
    console.log(JSON.stringify({
      inputMiB: Number((statSync(input).size / 1_048_576).toFixed(2)),
      wallMs: Date.now() - operationStart,
      formattingMs: Number(await panel.getAttribute('data-processing-ms')),
      wasmMiB: Number((Number(await panel.getAttribute('data-wasm-bytes')) / 1_048_576).toFixed(2)),
    }));
    execFileSync('python3', ['-m', 'engine_py.fkgost.cli', 'validate', input, output], { stdio: 'inherit' });
    await page.getByRole('button', { name: 'Убрать' }).click();
  }
});
