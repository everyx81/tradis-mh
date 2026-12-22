"""카드에 추가한 파일이 재스캔 뒤에도 남는지, 금액 검증 오류가 '완료'로 보이지 않는지."""
import os
import time
import unittest
from unittest import mock

import sandbox as sb

BL = 'ABCD1234567'


class Card(unittest.TestCase):
    def setUp(self):
        self.app = sb.qt_app()
        from PyQt6.QtCore import pyqtSignal
        from PyQt6.QtWidgets import QWidget

        class Main(QWidget):
            log_signal = pyqtSignal(str)
            rename_trigger_signal = pyqtSignal()
            merge_complete_signal = pyqtSignal()
            merge_verify_signal = pyqtSignal(dict)
            move_failed_signal = pyqtSignal(list)

            def __init__(self):
                super().__init__()
                self.marked_data, self.logs = {}, []
                self.archiver = mock.Mock(export_docs_root='')

            def emit_log(self, m):
                self.logs.append(m)

        self.main = Main()
        self.dir, self.other = sb.tmpdir(self), sb.tmpdir(self)
        self.doc = f'가나상사({BL})수입신고필증.pdf'
        sb.make_pdf(os.path.join(self.dir, self.doc), 'decl')
        self.extra = sb.write(os.path.join(self.other, '추가', '인보이스.pdf'), 'x')
        self.renamer = mock.Mock(last_failed_attached=[])

    def card(self):
        from gui.dialogs import GroupCard
        data = {'docs': {'수입신고필증': self.doc}, 'company': '가나상사'}
        return GroupCard(self.main, self.renamer, self.dir, BL, data, [])

    def spin(self, until, sec=5):
        end = time.time() + sec
        while not until() and time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)

    def names(self, card):
        return [m['name'] for m in card.marked_files]

    def test_added_files_survive_rescan(self):
        c = self.card()
        c._process_added_paths([os.path.dirname(self.extra)])
        c.cleanup()
        c2 = self.card()
        self.assertEqual(['인보이스.pdf'], self.names(c2))
        self.assertEqual([os.path.dirname(self.extra)], c2.marked_folders_to_cleanup)
        c2._remove_marking_file(0)
        self.assertEqual([], self.names(self.card()), '뺀 파일은 되살아나지 않는다')

    def run_cleanup(self, success):
        c = self.card()
        c._process_added_paths([self.extra])
        done = []
        self.main.merge_complete_signal.connect(lambda: done.append(1))
        self.renamer.execute_merge_task.return_value = success
        with mock.patch('gui.dialogs._after_cleanup'):
            c._archive_export_only()
            self.spin(lambda: done)
        self.assertTrue(done)
        return self.names(self.card())

    def test_kept_when_cleanup_fails(self):
        self.assertEqual(['인보이스.pdf'], self.run_cleanup(False))

    def test_cleared_when_cleanup_succeeds(self):
        self.assertEqual([], self.run_cleanup(True))

    def validate(self, **kw):
        c = self.card()
        c.mapping = [{'label': '비용: 운송료', 'filename': self.doc, 'item_amount': 100}]
        with mock.patch('core.validator.validate_mapping_amounts', **kw):
            c._run_amount_validation()
            self.spin(lambda: c._validation_status is not None)
        return c

    def test_validation_error_is_not_green(self):
        c = self.validate(side_effect=TypeError('깨진 자료'))
        self.assertEqual('yellow', c._validation_status)
        self.assertIn('실패', c.lbl_amount_check.text())

    def test_validation_ok_is_green(self):
        ok = {'item_all_matched': True, 'sum_matched': True, 'item_details': [], 'sum_items': 1, 'sum_files': 1}
        self.assertEqual('green', self.validate(return_value=ok)._validation_status)


if __name__ == '__main__':
    sb.main()
