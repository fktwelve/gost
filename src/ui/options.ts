export const settings = [
  ['tables', 'Таблицы'], ['drawings', 'Рисунки и графики'],
  ['references', 'Нумерация объектов и ссылки'], ['bibliography', 'Список литературы'],
  ['toc', 'Автоматическое содержание'],
] as const;

export const titleFields = [
  ['faculty', 'Факультет'], ['department', 'Кафедра'], ['course', 'Дисциплина'],
  ['work', 'Вид работы и номер'], ['topic', 'Тема'], ['detail', 'Уточнение (необязательно)'],
  ['group', 'Группа'], ['student', 'ФИО студента'], ['reviewer', 'Должность и ФИО проверяющего'],
  ['year', 'Год'],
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
  page_numbers_estimated: 'Номера страниц рассчитаны приближённо. В Word обновите содержание.',
  table_continuation_needs_word_check: 'Проверьте фактический перенос длинной таблицы и подпись продолжения.',
  floating_object_to_inline: 'Плавающие изображения и диаграммы переведены в поток документа.',
  manual_toc_matched_to_headings: 'Ручное содержание заменено автоматическим.',
  vertical_merge_height_approximate: 'Высота объединённых строк рассчитана приблизительно.',
  math_height_approximate: 'Высота формул рассчитана приблизительно.',
  floating_objects_not_measured: 'Есть плавающие объекты, размеры которых требуют проверки.',
  caption_moved_above_table: 'Подпись таблицы перенесена над таблицей.',
  linked_workbook_preserved: 'Диаграмма связана с внешней книгой Excel. Связь и кэш сохранены, автообновление отключено.',
  external_hyperlinks: 'Внешние гиперссылки сохранены. Обращения к ним при обработке не выполнялись.',
  existing_cover_preserved: 'Исходный титульный лист сохранён.',
  first_footer_requires_review: 'Проверьте номер на первом листе. В исходнике был отдельный колонтитул.',
  table_caption_generated_review_title: 'Движок добавил недостающую подпись по контексту. Проверьте её смысл.',
  table_caption_missing: 'Есть таблицы без номера и названия. Добавьте подписи в Word.',
  table_continuation_review: 'Длинная таблица может перейти на следующий лист. Проверьте подпись «Продолжение таблицы».',
  complex_table_preserved: 'Таблица со сложной структурой сохранена без изменения ширины.',
  unsupported_drawing_preserved: 'Один или несколько объектов требуют ручной настройки размеров.',
  ambiguous_references_preserved: 'Неоднозначные номера и ссылки сохранены. Проверьте их в Word.',
  toc_no_headings: 'В документе не найдены заголовки для содержания. Назначьте уровни или проверьте структуру в Word.',
  manual_toc_preserved: 'Найдено ручное содержание. Оно сохранено для проверки в Word.',
  bibliography_complex_entry_preserved: 'Запись со сложным форматированием оставлена без изменений.',
  bibliography_missing_data: 'Для некоторых источников не хватает реквизитов. Исходный текст сохранён.',
};
