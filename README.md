# FKGOST · кандидат V13 · HOLD

Клиентское оформление отчётов в Word. По умолчанию открывается DOCX. Отдельная демосборка «Попробовать PDF» (`/gost/#pdf-demo`) сохраняет редактируемый DOCX из простых PDF с текстовым слоем. Если надёжное редактируемое преобразование недоступно, можно отдельно создать DOCX с изображениями всех страниц. Ссылки, вложения и данные о происхождении остаются в исходном PDF. Частичные документы не выдаются. Публичный выпуск не подтверждён.

## Локальная приёмка

Node 24 и Python 3.12. Установите зависимости в отдельной рабочей копии:

```sh
python3 -m pip install -r requirements-pdf.txt
npm ci
npm run typecheck
python3 scripts/preflight.py
node --experimental-strip-types scripts/test_pdf_grid.mjs
npx playwright install --with-deps chromium webkit firefox
```

Контрольную DOCX-сборку создаёт `npm run build` без флагов; экспериментальный режим `VITE_ENABLE_PDF_PREVIEW=1` доступен только на loopback. Финальный двухвкладочный кандидат собирается отдельно в `dist/`. Предпросмотр для локальной проверки:

```sh
VITE_ENABLE_PDF_PREVIEW=0 VITE_ENABLE_PDF_DEMO=1 npm run build
python3 -m scripts.pages_artifact record ../fkgost-pages.json
VITE_ENABLE_PDF_PREVIEW=0 VITE_ENABLE_PDF_DEMO=1 npx playwright test tests/browser.spec.js tests/browser-pdf.spec.js tests/browser-options.spec.js tests/browser-captions.spec.js tests/browser-demo.spec.js tests/browser-demo-guards.spec.js
python3 -m scripts.pages_artifact check ../fkgost-pages.json
npx vite preview --host 127.0.0.1 --port 4173 --strictPort
```

Открыть http://127.0.0.1:4173/gost/. На обычном HTTP вне loopback деморежим недоступен. Полный порядок в `.github/workflows/pages.yml`: контрольные режимы, три браузера, повторный замер в Chromium, проверка SHA-256 исходников и конечных файлов. Playwright WebKit не заменяет проверку в Safari.

## Условия публикации

- Проверять индекс до отправки: `git diff --cached --check` и `python3 scripts/audit_release.py --source`. В Git только публичные исходники и тесты. Персональные документы, результаты приватных прогонов, ZIP, секреты и сгенерированные файлы исключены.
- PR и push в main только проверяют код. Публикация возможна лишь при отдельном ручном запуске на main с `publish=true`, после успешной проверки кандидата и согласования выпуска. Артефакт Pages содержит только проверенный `dist/`.
- Обе записи в `gates/` должны относиться к тем же `core_sha256` и `pages_sha256`, что и манифест финальной сборки. Значения хешей идентифицируют кандидата и не подтверждают приёмку. При любом изменении пересобрать и перепроверить. Нельзя использовать результаты DOCX-only для демо, заменять нативный Word другим редактором или считать пропуски, REVIEW и NOT RUN успешными.
- Отчёты CI и манифест публикуются как диагностические артефакты, а не как содержимое сайта. При проблеме не перезаписывать историю: восстановить последний принятый снимок отдельным обратным коммитом через проверку, подтвердить сохранённые хеши его сборки и повторно пройти процедуру выпуска. После выпуска сверить файлы на Pages с ожидаемыми хешами, выполнить загрузку и скачивание синтетических документов и проверить отсутствие передачи данных.
