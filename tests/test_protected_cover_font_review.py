"""Audit protected form labels; do not resize the form or alter its contents."""
from io import BytesIO
import unittest

from docx import Document
from docx.shared import Pt
from engine_py.fkgost.acceptance import compare
from engine_py.fkgost.web_export import format_site_docx
from tests.test_title_institution_boundaries import SHORT, LONG, FORM, sample, labels, PROFILE

CODE='protected_cover_requires_layout_review'
ASSESSMENT='Оценка: ___ Рейтинг: ___'


def fixture(field=None, size=10, *, header=SHORT, mode='protected', blank=None):
    doc=Document(BytesIO(sample(header,mode)))
    for p in doc.paragraphs[:len(header)+len(FORM)+2]:
        for run in p.runs:
            if p.text==field:
                run.font.size=Pt(size) if size else None
            elif p.text not in header and p.text!=FORM[1]:
                run.font.size=Pt(14)
        if p.text==ASSESSMENT and blank is not None:
            line=p.insert_paragraph_before()
            line.add_run(blank).font.size=Pt(14 if blank.strip() else 9)
            # A narrow inline line has no text to certify or change.
            p.add_run('___').font.size=Pt(9)
    b=BytesIO();doc.save(b)
    return b.getvalue()


class ProtectedCoverFontReview(unittest.TestCase):
    def test_unverified_label_never_receives_pass(self):
        for field,size,header in ((FORM[0],10,SHORT),(FORM[2],16,LONG),
                                  (ASSESSMENT,10,SHORT),(FORM[0],None,LONG)):
            with self.subTest(field=field,size=size):
                src=fixture(field,size,header=header)
                result=format_site_docx(src,PROFILE)
                check=result['independent_acceptance']
                self.assertEqual(check['status'],'REVIEW',check)
                self.assertEqual([x['code'] for x in check['issues']],[CODE])
                self.assertIn('Контроль: '+CODE,result['warnings'])
                # Detection only: do not squeeze, resize or reconstruct any form field.
                self.assertEqual(dict(labels(src))[field],dict(labels(result['bytes']))[field])
                self.assertEqual(compare(result['bytes'],result['bytes'])['status'],'REVIEW')

    def test_blank_signature_and_correct_labels_do_not_add_reviews(self):
        for blank in ('', '   ', '_'*26):
            with self.subTest(blank=blank):
                src=fixture(blank=blank)
                check=format_site_docx(src,PROFILE)['independent_acceptance']
                self.assertEqual(check['status'],'PASS',check)

    def test_tab_adjacent_signature_requires_the_same_size_evidence(self):
        for line,size,status in (('\t'+'_'*54, None, 'REVIEW'),
                                 ('_'*12+'\t', 11, 'REVIEW'),
                                 ('\t'+'_'*12+'\t', 14, 'PASS'),
                                 ('\t'+'_'*11, 11, 'PASS')):
            with self.subTest(line=line,size=size):
                d=Document(BytesIO(fixture()))
                p=next(p for p in d.paragraphs if p.text==ASSESSMENT)
                r=p.insert_paragraph_before().add_run(line)
                if size is not None:r.font.size=Pt(size)
                b=BytesIO();d.save(b);src=b.getvalue()
                result=format_site_docx(src,PROFILE)
                check=result['independent_acceptance']
                self.assertEqual(check['status'],status,check)
                self.assertEqual([x['code'] for x in check['issues']],
                                 [CODE] if status=='REVIEW' else [])
                self.assertEqual(dict(labels(src))[line],dict(labels(result['bytes']))[line])
                self.assertEqual(compare(result['bytes'],result['bytes'])['status'],status)

    def test_ordinary_cover_and_later_body_labels_are_out_of_scope(self):
        src=fixture(FORM[0],10,mode='city')
        result=format_site_docx(src,PROFILE)
        self.assertNotIn(CODE,[i['code'] for i in result['independent_acceptance']['issues']])
        self.assertEqual(dict(labels(result['bytes']))[FORM[0]],[('28','28')])
        doc=Document(BytesIO(fixture()))
        doc.add_paragraph().add_run('Кафедра испытаний').font.size=Pt(9)
        b=BytesIO();doc.save(b)
        check=compare(b.getvalue(),b.getvalue())
        self.assertEqual(check['status'],'PASS',check)
