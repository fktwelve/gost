import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

function fixture(info) {
  const input = info.outputPath('synthetic.docx');
  mkdirSync(dirname(input), { recursive: true });
  execFileSync('python3', ['-c', [
    'from pathlib import Path', 'import sys', 'from tests.test_references import report',
    'Path(sys.argv[1]).write_bytes(report())',
  ].join('\n'), input]);
  return input;
}

test('format and download locally with CPython parity', async ({ page }, info) => {
  const input = fixture(info);
  const output = info.outputPath('download.docx');
  const expected = info.outputPath('cpython.docx');
  const unexpected = [];
  const pageErrors = [];
  page.on('request', request => {
    if (!request.url().startsWith('http://127.0.0.1:4173/gost/') ||
        request.method() !== 'GET' || request.postData() || request.url().includes('synthetic')) {
      unexpected.push(request.url());
    }
  });
  page.on('pageerror', error => pageErrors.push(error.message));
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action = page.getByRole('button', { name: 'Оформить документ' });
  await expect(action).toBeEnabled({ timeout: 20_000 });
  await action.click();
  const link = page.getByRole('link', { name: 'Скачать DOCX' });
  await expect(link).toBeVisible({ timeout: 20_000 });
  const resultPromise = page.waitForEvent('download');
  await link.click();
  const result = await resultPromise;
  expect(result.suggestedFilename()).toBe('synthetic_fkgost-full16-next.docx');
  await result.saveAs(output);
  execFileSync('python3', ['-m', 'scripts.process', input, expected, '--backend', 'estimate']);
  execFileSync('python3', ['-m', 'tests.synthetic', '--semantic', output, expected]);
  execFileSync('python3', ['-m', 'engine_py.fkgost.cli', 'validate', input, output], { stdio: 'inherit' });
  expect(unexpected).toEqual([]);
  expect(pageErrors).toEqual([]);
});

test('reject invalid DOCX, cancel a job and retry successfully', async ({ page }, info) => {
  const input = fixture(info);
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles({
    name: 'damaged.docx', mimeType: 'application/octet-stream', buffer: Buffer.from('not a zip'),
  });
  await expect(page.getByRole('status')).toContainText('Не удалось прочитать ZIP-пакет DOCX', { timeout: 20_000 });
  await page.getByRole('button', { name: 'Убрать' }).click();
  const runtime = '**/runtime-0.27.0/pyodide.mjs';
  let intercepted;
  const waitForColdRuntime = new Promise(resolve => { intercepted = resolve; });
  const holdRuntime = route => { intercepted(route); };
  await page.route(runtime, holdRuntime, { times: 1 });
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const pending = await waitForColdRuntime;
  const cancel = page.getByRole('button', { name: 'Отменить' });
  await expect(cancel).toBeVisible();
  await cancel.click();
  await page.unroute(runtime, holdRuntime);
  await pending.abort().catch(() => undefined);
  await page.getByRole('button', { name: 'Повторить анализ' }).click();
  await expect(page.getByRole('button', { name: 'Оформить документ' })).toBeEnabled({ timeout: 20_000 });
});

test('responsive layout and keyboard access', async ({ page, browserName }) => {
  await page.goto('/gost/');
  for (const [width, height] of [[360, 800], [390, 844], [768, 1024], [1440, 900]]) {
    await page.setViewportSize({ width, height });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
  const picker = page.getByRole('button', { name: 'Выбрать файл' });
  const nextControl = browserName === 'webkit' && process.platform === 'darwin' ? 'Alt+Tab' : 'Tab';
  for (let step = 0; step < 4 && !await picker.evaluate(node => node === document.activeElement); step++) {
    await page.keyboard.press(nextControl);
  }
  await expect(picker).toBeFocused();
  const chooser = page.waitForEvent('filechooser');
  await page.keyboard.press('Enter');
  await (await chooser).setFiles([]);
  await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
  await expect(page.getByRole('heading', { name: 'Оформление отчётов Word' })).toBeVisible();
});

// The approved design is deliberately light even if the operating system is dark.
test('approved light palette and clean header survive OS theme and viewport changes', async ({ page }) => {
  await page.goto('/gost/');
  const header = page.locator('.topbar');
  await expect(header).toBeVisible();
  await expect(header).not.toContainText('Обработка на устройстве');
  await expect(header).not.toContainText(/full-\d+/);
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    await page.setViewportSize({ width, height });
    const palette = () => page.evaluate(() => {
      const selectors = ['html', 'body', '#root', '.topbar', '.intro', '.card.document', '.card.preferences', '.dropzone'];
      return selectors.map(selector => {
        const node = document.querySelector(selector);
        if (!node) throw new Error('Missing layout node: ' + selector);
        const style = getComputedStyle(node);
        return [style.backgroundColor, style.backgroundImage, style.color];
      });
    });
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' });
    const light = await palette();
    for (const index of [0, 1, 2]) expect(light[index][0]).toBe('rgb(245, 247, 251)');
    for (const index of [3, 5, 6]) expect(light[index][0]).toBe('rgb(255, 255, 255)');
    expect(light[7][0]).toBe('rgb(244, 248, 255)');
    await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
    expect(await palette()).toEqual(light);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
});
