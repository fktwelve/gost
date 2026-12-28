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

test('format and download locally with CPython parity', async ({ page, baseURL }, info) => {
  const input = fixture(info);
  const output = info.outputPath('download.docx');
  const expected = info.outputPath('cpython.docx');
  const allowedBase = new URL('/gost/', baseURL).href;
  const unexpected = [];
  const pageErrors = [];
  page.on('request', request => {
    if (!request.url().startsWith(allowedBase) ||
        request.method() !== 'GET' || request.postData() || request.url().includes('synthetic')) {
      unexpected.push(request.url());
    }
  });
  page.on('pageerror', error => pageErrors.push(error.message));
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);

  const link = page.getByRole('link', { name: 'Скачать DOCX' });
  // Firefox in the 2-core CI can initialize Pyodide under parallel load
  // slower than 20 s; keep this below the product's 90 s watchdog.
  await expect(link).toBeVisible({ timeout: 60_000 });
  const resultPromise = page.waitForEvent('download');
  await link.click();
  const result = await resultPromise;
  expect(result.suggestedFilename()).toBe('synthetic_fkgost-full16-next.docx');
  await result.saveAs(output);
  execFileSync('python3', ['-m', 'scripts.process', input, expected, '--backend', 'estimate', '--blank-title']);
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
  // Pause the first valid worker job at the page/worker boundary. Network
  // routing of an import inside a worker is not reliable across browsers.
  // The replacement job still uses a real worker and Pyodide end to end.
  await page.evaluate(() => {
    const NativeWorker = globalThis.Worker;
    const probe = globalThis.__fkgostWorkerProbe = { posted: 0, terminated: 0, forwarded: 0 };
    let created = 0;
    globalThis.Worker = class extends NativeWorker {
      constructor(...args) {
        super(...args);
        this.hold = ++created === 1;
      }
      postMessage(...args) {
        probe.posted++;
        if (!this.hold) {
          probe.forwarded++;
          return super.postMessage(...args);
        }
      }
      terminate() {
        probe.terminated++;
        return super.terminate();
      }
    };
  });
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const probe = () => page.evaluate(() => globalThis.__fkgostWorkerProbe);
  await expect.poll(probe, { timeout: 20_000 }).toEqual({ posted: 1, terminated: 0, forwarded: 0 });
  const cancel = page.getByRole('button', { name: 'Отменить' });
  await expect(cancel).toBeVisible();
  await cancel.click();
  await expect.poll(probe).toEqual({ posted: 1, terminated: 1, forwarded: 0 });
  await page.getByRole('button', { name: 'Повторить обработку' }).click();
  await expect(page.getByRole('link', { name: 'Скачать DOCX' })).toBeVisible({ timeout: 40_000 });
  await expect.poll(probe).toEqual({ posted: 2, terminated: 1, forwarded: 1 });
});

test('release a failed worker and retry the selected DOCX after an export failure', async ({ page }, info) => {
  await page.goto('/gost/');
  await page.evaluate(() => {
    const create = URL.createObjectURL;
    URL.createObjectURL = function(blob) {
      if (blob.type.includes('wordprocessingml')) {
        URL.createObjectURL = create;
        throw new Error('simulated download preparation failure');
      }
      return create.call(URL, blob);
    };
  });
  await page.getByLabel('Исходный документ').setInputFiles(fixture(info));
  await expect(page.locator('.error')).toContainText('для скачивания', { timeout: 60_000 });
  await expect(page.locator('a[download]')).toHaveCount(0);
  await page.getByRole('button', { name: 'Повторить обработку' }).click();
  await expect(page.locator('a[download]')).toBeVisible({ timeout: 60_000 });
  await expect(page.locator('.error')).toHaveCount(0);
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
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser', { timeout: 10_000 }),
    picker.press('Enter'),
  ]);
  await chooser.setFiles([]);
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
  await expect(page.locator('.card.preferences')).toHaveCount(0);
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    await page.setViewportSize({ width, height });
    const palette = () => page.evaluate(() => {
      const selectors = ['html', 'body', '#root', '.topbar', '.intro', '.card.document', '.dropzone'];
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
    for (const index of [3, 5]) expect(light[index][0]).toBe('rgb(255, 255, 255)');
    expect(light[6][0]).toBe('rgb(244, 248, 255)');
    await page.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' });
    expect(await palette()).toEqual(light);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
  }
});
