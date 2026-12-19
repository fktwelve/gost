"""Approval of layout-only moves requires unique anchored objects and intact prose."""
from io import BytesIO
from unittest import TestCase
from docx import Document
from docx.shared import Inches
from PIL import Image
from engine_py.fkgost.acceptance import Package, caption_relocations, compare
from tests.test_r4_hardening import make
from scripts.stress_matrix import p, table


def styled_caption(s,figure=False):
    style='FKFigureCaption' if figure else 'FKTableCaption'
    return p(s,f'<w:pStyle w:val="{style}"/>')


def doc_picture_fixture(captions):
    d=Document()
    for title in ('FKFigureCaption',):
        from docx.enum.style import WD_STYLE_TYPE
        d.styles.add_style(title,WD_STYLE_TYPE.PARAGRAPH)
    for key in captions:
        if isinstance(key,tuple):
            buf=BytesIO();Image.new('RGB',(16,16),key).save(buf,'PNG');buf.seek(0)
            d.add_picture(buf,width=Inches(.5))
        elif key.startswith('Рисунок'):
            d.add_paragraph(key,style='FKFigureCaption')
        else:d.add_paragraph(key)
    out=BytesIO();d.save(out);return out.getvalue()


class CaptionEvidence(TestCase):
    def setUp(self):
        self.body=p('Описание измерительной серии.')+p('Вводный абзац.')
        self.prose=p('Подробные замеры приведены ниже.')
        self.caption='Таблица 3 – Результаты замеров'
        self.grid=table([['Номер','Замер'],['1','17,050'],['2','14,100']])
        self.source=make(self.body+p(self.caption)+self.prose+self.grid+p('После таблицы.'))

    def test_exact_caption_can_attach_to_identical_unique_table(self):
        target=make(self.body+self.prose+styled_caption(self.caption)+self.grid+p('После таблицы.'))
        self.assertEqual(len(caption_relocations(Package(self.source),Package(target))),1)
        self.assertEqual(compare(self.source,target)['status'],'PASS')

    def test_independent_prose_move_or_caption_edit_remains_review(self):
        moved=make(p('Вводный абзац.')+p('Описание измерительной серии.')+self.prose+
                   styled_caption(self.caption)+self.grid+p('После таблицы.'))
        edited=make(self.body+self.prose+styled_caption('Таблица 3 – Подменённые замеры')+self.grid+p('После таблицы.'))
        for target in (moved,edited):
            self.assertEqual(compare(self.source,target)['status'],'REVIEW')

    def test_nonunique_tables_do_not_prove_association(self):
        src=make(self.body+p(self.caption)+self.prose+self.grid+p('После таблицы.')+self.grid)
        out=make(self.body+self.prose+styled_caption(self.caption)+self.grid+p('После таблицы.')+self.grid)
        self.assertFalse(caption_relocations(Package(src),Package(out)))
        self.assertEqual(compare(src,out)['status'],'REVIEW')

    def test_move_across_two_source_paragraphs_is_not_proven(self):
        middle=p('Дополнительное пояснение.')
        src=make(self.body+p(self.caption)+self.prose+middle+self.grid)
        out=make(self.body+self.prose+middle+styled_caption(self.caption)+self.grid)
        self.assertFalse(caption_relocations(Package(src),Package(out)))

    def test_figure_bound_to_its_own_image_not_a_nearby_other_one(self):
        red=(180,20,20);blue=(20,20,180)
        note='Порядок измерений описан отдельно.'
        caption='Рисунок 1 – Схема установки'
        src=doc_picture_fixture(['Вводное описание.',red,note,caption,'Отдельное пояснение.',blue,'Конец.'])
        valid=doc_picture_fixture(['Вводное описание.',red,caption,note,'Отдельное пояснение.',blue,'Конец.'])
        wrong=doc_picture_fixture(['Вводное описание.',red,note,'Отдельное пояснение.',blue,caption,'Конец.'])
        self.assertEqual(compare(src,valid)['status'],'PASS')
        self.assertEqual(compare(src,wrong)['status'],'REVIEW')
