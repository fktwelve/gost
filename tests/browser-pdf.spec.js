import { test, expect } from '@playwright/test';
import { PDFDocument } from 'pdf-lib';
import { execFileSync } from 'node:child_process';
import { readFile } from 'node:fs/promises';

test('PDF with text and scan imports locally and offers both downloads', async ({ page }, info) => {
  test.setTimeout(60_000);
  const input = await PDFDocument.create();
  input.addPage([595, 842]).drawText('Engineering test report', { x: 70, y: 680, size: 14 });
  const image = await input.embedPng('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGOQMIwDAAEMAKhu9ptVAAAAAElFTkSuQmCC');
  input.addPage([595, 842]).drawImage(image, { x: 70, y: 300, width: 250, height: 250 });
  const requests = [];
  page.on('request', request => requests.push([request.method(), request.url()]));
  await page.goto('/gost/');
  await page.getByLabel('Документ Word').setInputFiles({
    name: 'synthetic.pdf', mimeType: 'application/pdf', buffer: Buffer.from(await input.save()),
  });
  const format = page.getByRole('button', { name: 'Оформить документ' });
  await expect(format).toBeEnabled({ timeout: 25000 });
  await expect(page.getByText('1 из 2 страниц', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Предпросмотр исходного PDF' }).click();
  await expect(page.getByLabel('Страница PDF 1')).toBeVisible();
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  await expect(page.getByLabel('Страница PDF 2')).toBeVisible();
  await format.click();
  const word = page.getByRole('link', { name: 'Скачать DOCX' });
  await expect(word).toBeVisible({ timeout: 25000 });
  const wordDownload = page.waitForEvent('download');
  await word.click();
  const path = info.outputPath('formatted.docx');
  await (await wordDownload).saveAs(path);
  const inventory = JSON.parse(execFileSync('python3', ['-m', 'engine_py.fkgost.cli', 'analyze', path]));
  expect(inventory.inventory.drawings).toBe(1);
  expect(inventory.blocks.some(block => block.preview.includes('Engineering test report'))).toBe(true);
  await page.getByRole('button', { name: 'Предпросмотр и PDF' }).click();
  await page.getByRole('button', { name: 'Подготовить PDF' }).click({ timeout: 18000 });
  const pdf = page.getByRole('link', { name: 'Скачать PDF' });
  await expect(pdf).toBeVisible({ timeout: 15000 });
  const pdfDownload = page.waitForEvent('download');
  await pdf.click();
  const target = info.outputPath('formatted.pdf');
  await (await pdfDownload).saveAs(target);
  const generated = await PDFDocument.load(await readFile(target));
  expect(generated.getPageCount()).toBe(2);
  expect(requests.every(([method, url]) => method === 'GET' && url.startsWith('http://127.0.0.1:4173/gost/'))).toBe(true);
});
