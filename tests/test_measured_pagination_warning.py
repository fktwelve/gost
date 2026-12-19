"""A physically measured TOC must not be described as estimated."""
from unittest import TestCase
from engine_py.fkgost.autonomous import format_docx
from scripts.process import measured_layout_warnings
from scripts.stress_matrix import PROFILE, p
from tests.test_r4_hardening import make


class PaginationWarnings(TestCase):
    def test_only_stale_estimate_warning_is_removed_after_measurement(self):
        heading='<w:outlineLvl w:val="0"/>'
        src=make(p('Введение',heading)+p('Исходные данные.')+
                 p('1. Эксперимент',heading)+p('Второй абзац.'))
        result=format_docx(src,PROFILE)
        self.assertIn('page_numbers_estimated',result['warnings'])
        w=['page_numbers_estimated','table_continuation_needs_word_check','manual_contents_unverified']
        self.assertEqual(measured_layout_warnings(result['bytes'],w),w[1:])
        self.assertIn('page_numbers_estimated',result['warnings'])

    def test_no_live_cache_no_unsupported_claim(self):
        src=make(p('Документ без структуры.'))
        out=format_docx(src,PROFILE)['bytes']
        self.assertEqual(measured_layout_warnings(out,['page_numbers_estimated']),['page_numbers_estimated'])
