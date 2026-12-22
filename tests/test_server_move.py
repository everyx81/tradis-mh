"""서버 이동이 기존 파일을 덮어쓰지 않는지, 실패를 알리는지, 삭제가 휴지통으로 가는지."""
import os
import time
import unittest
from unittest import mock

import sandbox as sb


class ServerMove(unittest.TestCase):
    def setUp(self):
        self.app = sb.qt_app()
        from gui import panels
        self.panels = panels
        self.work, self.server = sb.tmpdir(self), sb.tmpdir(self)
        self.src = os.path.join(self.work, '가나상사_BL123')
        self.dst = os.path.join(self.server, '가나상사', 'BL123')
        sb.write(os.path.join(self.src, '필증.pdf'), '새 필증')
        sb.write(os.path.join(self.src, '같음.pdf'), '같은 내용')
        sb.write(os.path.join(self.src, '하위', '표.xlsx'), '새 표')
        sb.write(os.path.join(self.dst, '필증.pdf'), '서버 필증')
        sb.write(os.path.join(self.dst, '같음.pdf'), '같은 내용')
        sb.write(os.path.join(self.dst, '하위', '표.xlsx'), '서버 표')

    def run_move(self, choice='merge', clicks=1):
        """실제 _quick_export_to 를 최소한의 화면 대역으로 실행하고 완료 창 문구를 돌려준다."""
        P = self.panels
        cls = next(c for c in vars(P).values() if isinstance(c, type) and hasattr(c, '_quick_export_to'))
        shown = []

        class Box:
            Information, Warning, Question = 'info', 'warning', 'question'
            result_value = None

            def __init__(self, _p, title, msg, icon=None):
                shown.append((title, msg, icon))

            def add_button(self, *a): pass
            def exec(self): pass

        panel = cls.__new__(cls)
        done = []
        item = mock.Mock()
        item.data.return_value = '가나상사_BL123'
        fake = mock.MagicMock()
        fake.archiver.import_root = self.server
        fake.path_callback.return_value = self.work
        fake.list_target.selectedItems.return_value = [item]
        fake._quick_moving = False
        fake._find_id_in_company_dir.return_value = (os.path.join('가나상사', 'BL123'), False)
        fake._show_duplicate_merge_dialog.return_value = choice
        fake.quick_export_complete_signal.emit.side_effect = lambda *a: done.append(a)
        if hasattr(cls, '_set_quick_moving'):
            fake._set_quick_moving.side_effect = lambda v: cls._set_quick_moving(fake, v)
        for _ in range(clicks):
            cls._quick_export_to(fake, 'import')
        end = time.time() + 5
        while len(done) < 1 and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.1)
        with mock.patch.object(P, 'JarvisMessageBox', Box):
            cls._on_quick_export_complete(fake, *done[0])
        self.moves = len(done)
        del panel
        return shown[-1]

    def test_existing_server_files_are_kept(self):
        _title, msg, _ = self.run_move()
        self.assertEqual('서버 필증', sb.read(os.path.join(self.dst, '필증.pdf')))
        self.assertEqual('새 필증', sb.read(os.path.join(self.dst, '필증(1).pdf')))
        self.assertEqual('서버 표', sb.read(os.path.join(self.dst, '하위', '표.xlsx')))
        self.assertEqual('새 표', sb.read(os.path.join(self.dst, '하위', '표(1).xlsx')))
        self.assertFalse(os.path.exists(os.path.join(self.dst, '같음(1).pdf')), '같은 내용은 하나만')
        self.assertFalse(os.path.exists(self.src))
        self.assertIn('필증(1).pdf', msg)

    def test_copy_failure_is_reported_and_source_kept(self):
        import shutil
        with mock.patch.object(shutil, 'copy2', side_effect=OSError('네트워크 끊김')):
            title, msg, icon = self.run_move()
        self.assertIn('네트워크 끊김', msg)
        self.assertEqual('warning', icon)
        self.assertEqual('새 필증', sb.read(os.path.join(self.src, '필증.pdf')))

    def test_open_source_file_is_reported(self):
        with open(os.path.join(self.src, '필증.pdf'), 'rb'):
            _t, msg, _ = self.run_move()
        self.assertIn('원본', msg)
        self.assertEqual('새 필증', sb.read(os.path.join(self.dst, '필증(1).pdf')))
        self.assertTrue(os.path.exists(os.path.join(self.src, '필증.pdf')))

    def test_double_click_moves_once(self):
        self.run_move(clicks=2)
        self.assertEqual(1, self.moves)


class RecycleBin(unittest.TestCase):
    """휴지통 함수는 대역으로 바꿔, 영구 삭제를 부르지 않는지만 본다."""

    def setUp(self):
        sb.qt_app()
        self.dir = sb.tmpdir(self)
        self.trashed = []

        def fake(paths):
            fake.aborted = False
            for p in paths:
                self.trashed.append(os.path.basename(p))
                os.rename(p, p + '.trashed')
            return True
        fake.aborted = False
        from gui import file_browser
        p = mock.patch.object(file_browser, 'move_to_recycle_bin', fake)
        p.start()
        self.addCleanup(p.stop)

    def test_card_files(self):
        from gui import dialogs
        for n in ('a.pdf', 'b.pdf'):
            sb.write(os.path.join(self.dir, n), n)
        card = mock.MagicMock()
        card.data = {'docs': {'x': 'a.pdf', 'y': 'b.pdf'}}
        card.directory, card.text_id = self.dir, 'BL1'
        with mock.patch.object(dialogs.JarvisMessageBox, 'question', return_value=True) as q:
            dialogs.GroupCard._delete_card_all_files(card)
            dialogs.GroupCard._fl_delete_by_path(card, sb.write(os.path.join(self.dir, 'c.pdf'), 'c'), 'c.pdf')
        self.assertEqual({'a.pdf', 'b.pdf', 'c.pdf'}, set(self.trashed))
        self.assertNotIn('되돌릴 수 없', q.call_args_list[0].args[2])

    def test_target_folder(self):
        from gui import panels
        cls = next(c for c in vars(panels).values() if isinstance(c, type) and hasattr(c, '_delete_target_folder'))
        sb.write(os.path.join(self.dir, '가_BL1', 'a.pdf'), 'a')
        fake = mock.MagicMock()
        fake.path_callback.return_value = self.dir
        with mock.patch.object(panels.JarvisMessageBox, 'question', return_value=True), \
                mock.patch.object(panels.JarvisMessageBox, 'information'):
            cls._delete_target_folder(fake, '가_BL1')
        self.assertEqual(['가_BL1'], self.trashed)


if __name__ == '__main__':
    sb.main()
