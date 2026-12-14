import { test, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

test('manual contents with no headings is centered immediately, source rows stay editable', async ({page},info) => {
  const input=info.outputPath('manual.docx');
  fs.mkdirSync(path.dirname(input),{recursive:true});
  execFileSync('python3',['-c',
    'from pathlib import Path;import sys;from scripts.stress_matrix import fixture;Path(sys.argv[1]).write_bytes(fixture(6)[0])',input]);
  await page.goto('/gost/');
  await page.getByLabel('Исходный документ').setInputFiles(input);
  const action=page.getByRole('button',{name:'Оформить документ'});
  await expect(action).toBeEnabled({timeout:60_000});
  await action.click();
  const link=page.getByRole('link',{name:'Скачать DOCX'});
  await expect(link).toBeVisible({timeout:60_000});
  const ready=page.waitForEvent('download');
  await link.click();
  const output=info.outputPath('result.docx');
  await (await ready).saveAs(output);
  execFileSync('python3',['-c',[
    'from docx import Document',
    'from docx.enum.text import WD_ALIGN_PARAGRAPH as Align',
    'import sys',
    'd=Document(sys.argv[1]); paragraphs=d.paragraphs; texts=[p.text.strip() for p in paragraphs]',
    'i=texts.index("Содержание"); h=paragraphs[i]',
    'assert "Москва, [год]" in texts[:i], texts',
    'assert h.alignment==Align.CENTER, h.alignment',
    'assert h.paragraph_format.first_line_indent in (None,0), h.paragraph_format.first_line_indent',
    'assert any(p.endswith("4") for p in texts[i+1:]) and any(p.endswith("9") for p in texts[i+1:]), texts',
    'assert not h._element.xpath(".//w:hyperlink")',
  ].join('\n'), output]);
});
