export const settings = [
  ['tables', 'Таблицы'], ['drawings', 'Рисунки и графики'],
  ['references', 'Нумерация объектов и ссылки'], ['bibliography', 'Список литературы'],
  ['toc', 'Автоматическое содержание'],
] as const;

export const sources = {
  book: 'Книга, учебник', article: 'Статья', conference: 'Материалы конференции',
  thesis: 'Диссертация', standard: 'Стандарт', act: 'Нормативный акт',
  report: 'Отчёт, проект', web: 'Интернет-ресурс', foreign: 'Иностранный источник',
};

export const bibliographyFields: Record<string, string[]> = {
  book: ['title', 'authors', 'place', 'publisher', 'year', 'edition', 'extent'],
  article: ['title', 'authors', 'journal', 'year', 'volume', 'issue', 'pages', 'doi'],
  conference: ['title', 'authors', 'journal', 'year', 'pages', 'place', 'publisher'],
  thesis: ['title', 'authors', 'place', 'year', 'extent'],
  standard: ['title', 'designation', 'year', 'place', 'publisher'],
  act: ['title', 'designation', 'date'],
  report: ['title', 'authors', 'year', 'place', 'extent'],
  web: ['title', 'authors', 'url', 'accessed_at', 'year'],
  foreign: ['title', 'authors', 'place', 'publisher', 'year', 'edition', 'extent'],
};

export const bibliographicLabels: Record<string, string> = {
  title: 'Название', authors: 'Авторы', place: 'Город', publisher: 'Издатель', year: 'Год',
  edition: 'Издание', extent: 'Объём', journal: 'Издание или сборник', volume: 'Том',
  issue: 'Номер', pages: 'Страницы', doi: 'DOI', designation: 'Обозначение',
  date: 'Дата принятия', url: 'URL', accessed_at: 'Дата обращения (ДД.ММ.ГГГГ)',
};

export const warningLabels: Record<string, string> = {
  "blank_title_template_added": "Добавлен титульный лист. Заполните поля в Word.",
  "source_cover_ambiguous": "Начало похоже на титульный лист. Второй титульный лист не добавлен.",

  "independent_acceptance_review": "Независимое сравнение обнаружило изменения. Проверьте диагностику.",
  "independent_acceptance_fail": "Независимая проверка выявила изменение защищённых данных. Не используйте результат без проверки.",
  "page_numbers_estimated": "Номера страниц рассчитаны приближённо. В Word обновите содержание.",
  "table_continuation_needs_word_check": "Проверьте фактический перенос длинной таблицы и подпись продолжения.",
  "floating_object_to_inline": "Плавающие изображения и диаграммы переведены в поток документа.",
  "managed_toc_numbering_repaired": "Восстановлена нумерация разделов и оглавления.",
  "legacy_title_city_recovered": "Город и год перенесены из колонтитула в нижнюю часть титульника.",
  "manual_toc_matched_to_headings": "Ручное содержание заменено автоматическим.",
  "vertical_merge_height_approximate": "Высота объединённых строк рассчитана приблизительно.",
  "math_height_approximate": "Высота формул рассчитана приблизительно.",
  "floating_objects_not_measured": "Есть плавающие объекты, размеры которых требуют проверки.",
  "caption_moved_above_table": "Подпись таблицы перенесена над таблицей.",
  "linked_workbook_preserved": "Диаграмма связана с внешней книгой Excel. Связь и кэш сохранены, автообновление отключено.",
  "external_hyperlinks_changed": "Внешняя гиперссылка удалена или изменена. Выдача результата остановлена.",
  "note_references_changed": "Ссылки на сноски изменились. Выдача результата остановлена.",
  "note_content_changed": "Содержимое или ссылки внутри сносок изменились. Выдача результата остановлена.",
  "scientific_indices_changed": "Изменились верхние или нижние индексы. Выдача результата остановлена.",
  "equation_label_changed": "Изменился номер одной или нескольких формул. Проверьте нумерацию и ссылки.",
  "heading_numbering_preserved_review": "Исходные номера разделов сохранены там, где автоматическая нумерация дала бы другие номера.",
  "heading_numbering_renumbered_review": "После добавления распознанной главы последующие разделы перенумерованы по порядку.",
  "compound_caption_preserved": "Составные номера таблиц и рисунков сохранены. Проверьте ссылки на них в Word.",
  "caption_identifier_changed": "Изменился составной номер таблицы или рисунка. Выдача результата остановлена.",
  "heading_identifier_changed": "Не удалось подтвердить, что номера разделов сохранились. Проверьте разделы и ссылки на них.",
  "external_hyperlinks_added": "Появились дополнительные внешние гиперссылки. Проверьте документ.",
  "external_hyperlinks": "Внешние гиперссылки сохранены. Обращения к ним при обработке не выполнялись.",
  "existing_cover_preserved": "Исходный титульный лист сохранён.",
  "first_footer_requires_review": "Проверьте номер на первом листе. В исходнике был отдельный колонтитул.",
  "table_title_unconfirmed": "Для отмеченных таблиц добавьте названия в Word.",
  "table_caption_generated_review_title": "Движок добавил недостающую подпись по контексту. Проверьте её смысл.",
  "table_caption_missing": "Есть таблицы без номера и названия. Добавьте подписи в Word.",
  "table_continuation_review": "Длинная таблица может перейти на следующий лист. Проверьте подпись «Продолжение таблицы».",
  "complex_table_preserved": "Таблица со сложной структурой сохранена без изменения ширины.",
  "unsupported_drawing_preserved": "Один или несколько объектов требуют ручной настройки размеров.",
  "ambiguous_references_preserved": "Неоднозначные номера и ссылки сохранены. Проверьте их в Word.",
  "toc_no_headings": "В документе не найдены заголовки для содержания. Назначьте уровни или проверьте структуру в Word.",
  "manual_toc_unmatched_preserved": "Содержание сохранено: не все заголовки найдены в редактируемом тексте. Проверьте номера страниц вручную.",
  "manual_contents_unverified": "Ручное содержание сохранено. Нельзя подтвердить номера страниц и кликабельность без доступных заголовков.",
  "duplicate_contents": "Обнаружено дублирование содержания. Документ требует исправления.",
  "invalid_contents_target": "Обнаружена некорректная ссылка содержания.",
  "manual_toc_preserved": "Найдено ручное содержание. Оно сохранено для проверки в Word.",
  "bibliography_complex_entry_preserved": "Запись со сложным форматированием оставлена без изменений.",
  "bibliography_missing_data": "Для некоторых источников не хватает реквизитов. Исходный текст сохранён.",
  "source_tokens_missing_or_rewritten": "При сравнении обнаружены отсутствующие или изменённые слова либо числа исходного документа.",
  "output_tokens_added_or_rewritten": "В результате появились новые или изменённые слова либо числа.",
  "paragraph_boundary_joined": "Обнаружено возможное объединение отдельных исходных абзацев.",
  "paragraph_order_changed": "Изменился порядок абзацев.",
  "paragraph_text_or_order_changed": "Изменился текст или расположение абзацев.",
  "table_cells_or_order_changed": "Изменилась структура, последовательность или содержимое ячеек таблицы.",
  "omml_changed": "Изменились редактируемые формулы Word.",
  "drawing_identity_or_order_changed": "Изменились изображения, их связи или порядок.",
  "chart_data_changed": "Изменились данные диаграммы.",
  "embedded_payload_changed": "Изменилось вложение или исходный файл изображения.",
  "multi_column_section": "В документе есть многоколоночный раздел. Проверьте его разбивку на страницы.",
  "missing_table_grid": "Не удалось определить сетку одной или нескольких таблиц.",
  "nested_table_not_measured": "Вложенные таблицы не учтены в приблизительном расчёте страниц.",
  "oversize_image_group": "Рисунок вместе с подписью может не помещаться на страницу.",
  "oversize_or_merged_table_rows": "Крупные или объединённые строки таблицы требуют проверки переноса.",
  "bibliography_complex_number_preserved": "Сложная нумерация записи списка литературы сохранена.",
  "detached_chart_caption_review": "Проверьте соответствие отделённой подписи диаграмме.",
  "chart_caption_generated_review_title": "Добавлена предполагаемая подпись диаграммы. Проверьте её смысл.",
  "complex_toc_preserved": "Сложное содержание сохранено без перестройки.",
  "title_ministry_missing": "На титульном листе не найдено название министерства.",
  "title_student_group_missing": "На титульном листе не найдена группа студента.",
  "title_reviewer_name_boundary_uncertain": "Не удалось однозначно разделить данные проверяющего.",
  "title_reviewer_credentials_missing": "Не найдена должность или учёная степень проверяющего.",
  "title_faculty_missing": "На титульном листе не найден факультет.",
  "title_department_missing": "На титульном листе не найдена кафедра.",
  "title_course_missing": "На титульном листе не найдена дисциплина.",
  "protected_cover_requires_layout_review": "Титульный лист требует проверки фактической вёрстки.",
  "inline_assignment_heading_split": "Заголовок задания отделён от основного текста.",
  "narrow_landscape_to_portrait": "Лист с узкой таблицей приведён к книжной ориентации.",
  "ministry_two_lines": "Шапка министерства оформлена двумя строками.",
  "complex_bibliography_heading_preserved": "Сложный заголовок списка литературы сохранён, проверьте его вручную.",
  "bibliography_heading_canonicalized": "Заголовок приведён к форме «Список литературы».",
  "bibliography_heading_prefix_removed": "Удалена лишняя нумерация заголовка списка литературы.",
  "complex_caption_preserved": "Сложная подпись сохранена без изменения текста и индексов.",
  "caption_canonicalized": "Унифицировано оформление подписи объекта.",
  "equation_label_canonicalized": "Унифицировано оформление номера формулы.",
  "heading_case_normalized": "Исправлен регистр заголовка.",
  "heading_canonicalized": "Унифицировано оформление заголовка.",
  "redundant_page_break_removed": "Убран избыточный разрыв страницы.",
  "object_break_removed": "Убран лишний разрыв между объектом и подписью."
};

// Translate only at the UI boundary. Raw codes remain in technical reports.
export function warningText(code: string): string {
  const key = code.replace(/^Контроль:\s*/, '');
  if (Object.prototype.hasOwnProperty.call(warningLabels, key)) return warningLabels[key];
  const pending = /^table_title_unconfirmed:([^+]+)(\+?)$/.exec(key);
  const number = /^(?:[А-ЯЁA-Z]\.)?[0-9]{1,5}(?:[.-][0-9]{1,5})*[А-ЯЁA-Z]?$/i;
  if (pending && pending[1].split(',').every(id => number.test(id))) {
    const nums = pending[1].split(',').join(', ') + (pending[2] ? ' и далее' : '');
    return 'Таблицы № ' + nums + ': добавьте названия в Word.';
  }
  if (key.startsWith('unsupported_body_block:')) return 'Есть нестандартный блок документа; его размеры требуют проверки.';
  if (/^Неоднозначные блоки \(ID\): [\d, ]+$/.test(key)) return key.replace(' (ID)', ' (номера)');
  console.warn('fkgost: untranslated warning', code);
  return 'Есть дополнительное замечание обработчика. Требуется проверка документа.';
}
