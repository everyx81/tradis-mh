"""합치기: 이동 실패 알림·덮어쓰기 방지·원복, 금액만 같은 타사 서류 배정 방지."""
import os
import unittest
from unittest import mock

import sandbox as sb

BL = 'ABCD1234567'
DECL = f'가나상사({BL})수입신고필증.pdf'
STMT = f'가나상사({BL})자금정산서.pdf'
COST = f'가나상사({BL})운송료계산서.pdf'


class Merge(unittest.TestCase):
    def setUp(self):
        from core import merge_history
        from core.file_processor import AutoRenamer
        self.h = merge_history
        self.dir = sb.tmpdir(self)
        self.arc = os.path.join(self.dir, f'가나상사_{BL}')
        for n in (DECL, STMT, COST):
            sb.make_pdf(os.path.join(self.dir, n), n.split(')')[1][:-4].encode('unicode_escape').decode())
        self.logs = []
        self.r = AutoRenamer(log_callback=self.logs.append)
        p = mock.patch.object(self.r, '_learn_company_aliases', return_value=[])
        p.start()
        self.addCleanup(p.stop)

    def run_merge(self, files=(STMT, COST, DECL), **k):
        return self.r.execute_merge_task(self.dir, STMT, list(files), **k)

    def here(self, d=None):
        return sorted(n for n in os.listdir(d or self.dir) if n.lower().endswith('.pdf'))

    def failed(self):
        return {n for n, _ in self.r.last_failed_attached}

    def test_normal_merge_and_undo(self):
        self.assertTrue(self.run_merge())
        self.assertEqual([], self.here())
        self.assertIn(DECL, self.here(self.arc))
        self.assertEqual(set(), self.failed())
        ok, _ = self.h.undo_entry(self.r.last_history_entry['id'])
        self.assertTrue(ok)
        self.assertEqual(sorted([DECL, STMT, COST]), self.here())

    def test_same_name_declaration_is_not_overwritten(self):
        os.makedirs(self.arc)
        sb.make_pdf(os.path.join(self.arc, DECL), 'OLD')
        self.assertTrue(self.run_merge())
        self.assertEqual('OLD', sb.pdf_text(os.path.join(self.arc, DECL)))
        self.assertIn(DECL.replace('.pdf', '(1).pdf'), self.here(self.arc))
        self.h.undo_entry(self.r.last_history_entry['id'])
        self.assertEqual(sorted([DECL, STMT, COST]), self.here(), '번호가 붙었어도 원래 이름으로 되돌린다')
        self.assertEqual('OLD', sb.pdf_text(os.path.join(self.arc, DECL)))

    def test_open_declaration_is_reported(self):
        with open(os.path.join(self.dir, DECL), 'rb'):
            self.assertTrue(self.run_merge())
            self.assertIn(DECL, self.here())
        self.assertIn(DECL, self.failed())
        self.assertNotIn(DECL, self.here(self.arc), '양쪽에 남지 않는다')
        self.assertEqual(1, len(self.r.last_failed_attached), '같은 파일을 두 번 알리지 않는다')

    def test_open_original_is_reported(self):
        with open(os.path.join(self.dir, COST), 'rb'):
            self.run_merge()
        self.assertIn(COST, self.failed())
        self.assertIn(COST, self.here())

    def test_error_midway_restores_everything(self):
        with mock.patch.object(self.r, '_collect_related_items', side_effect=RuntimeError('중간 오류')):
            self.assertFalse(self.run_merge())
        self.assertEqual(sorted([DECL, STMT, COST]), self.here())
        self.assertFalse(os.path.exists(self.arc))
        self.assertIn('합치기 중단', self.failed())

    def test_archive_only_same_name(self):
        os.makedirs(self.arc)
        sb.make_pdf(os.path.join(self.arc, DECL), 'OLD')
        self.assertTrue(self.run_merge([DECL], archive_only=True))
        self.assertNotIn(DECL, self.here())
        self.assertEqual(2, len([n for n in self.here(self.arc) if '수입신고필증' in n]))

    def test_archive_only_nothing_moved(self):
        with open(os.path.join(self.dir, DECL), 'rb'):
            self.assertFalse(self.run_merge([DECL], archive_only=True))
        self.assertIn(DECL, self.here())
        self.assertIn(DECL, self.failed())

    def test_added_file_with_same_name_is_kept(self):
        extra = sb.make_pdf(os.path.join(sb.tmpdir(self), DECL), 'EXTRA')
        with mock.patch('time.sleep'):
            self.run_merge(marked_files=[{'name': DECL, 'path': extra, 'icon': ''}])
        self.assertEqual(2, len([n for n in self.here(self.arc) if '수입신고필증' in n]))
        self.assertFalse(os.path.exists(extra))


class AmountOnly(unittest.TestCase):
    OTHER = '미분류_운송료계산서_다라물산_110000.pdf'

    def order(self, extra_docs=None):
        from core.file_processor import AutoRenamer
        d = sb.tmpdir(self)
        docs = {'자금정산서': STMT, '수입신고필증': DECL, **(extra_docs or {})}
        for n in {STMT, DECL, self.OTHER}:
            sb.make_pdf(os.path.join(d, n), 'x')
        an = {'company_name': '가나상사', 'items': [{'name': '운송료', 'amount': 110000}],
              'expense_items': [{'name': '운송료', 'amount': 110000}],
              'billing_items': [{'name': '운송료', 'amount': 110000}]}
        m = AutoRenamer(log_callback=lambda _m: None)._determine_merge_order(d, STMT, docs, '수입', an, BL)
        self.assertTrue(any('운송료' in x['label'] for x in m), m)
        return [x['filename'] for x in m]

    def test_other_company_not_assigned_by_amount(self):
        self.assertNotIn(self.OTHER, self.order())

    def test_approved_file_is_assigned(self):
        self.assertIn(self.OTHER, self.order({'운송료계산서': self.OTHER}))


if __name__ == '__main__':
    sb.main()
