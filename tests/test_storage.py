"""일정·메모·보고 저장 보호, 메모가 옛 내용으로 돌아가지 않는지."""
import glob
import json
import os
import unittest
from unittest import mock

import sandbox as sb


def lock_reads(path):
    """path 를 읽는 것만 '사용 중' 오류로 만든다 (쓰기는 된다 — 그래서 덮어써질 수 있었다)."""
    real = open

    def fake(file, *a, **k):
        mode = a[0] if a else k.get('mode', 'r')
        if 'r' in mode and isinstance(file, str) and os.path.abspath(file) == os.path.abspath(path):
            raise PermissionError(13, '사용 중', file)
        return real(file, *a, **k)
    return mock.patch('builtins.open', fake)


class ScheduleStorage(unittest.TestCase):
    def setUp(self):
        import calendar_manager
        self.dir = sb.tmpdir(self)
        self.path = os.path.join(self.dir, 'schedules.json')
        self.new = lambda: calendar_manager.LocalScheduleManager(self.dir)
        m = self.new()
        m.add_memo('하나', '내용 1')
        m.add_memo('둘', '내용 2')

    def test_broken_file_is_restored_and_kept(self):
        good = sb.read(self.path)
        sb.write(self.path, good[:len(good) // 2])      # 쓰다가 꺼진 파일
        m = self.new()
        m.add_memo('셋', '내용 3')
        contents = {x['content'] for x in json.loads(sb.read(self.path))['memos']}
        self.assertIn('내용 1', contents)
        self.assertIn('내용 3', contents)
        self.assertTrue(glob.glob(self.path + '.corrupt-*'), '손상본을 보관해야 한다')
        self.assertTrue(m.load_notice)

    def test_locked_file_is_not_overwritten(self):
        before = sb.read(self.path)
        with lock_reads(self.path):
            m = self.new()
            m.add_memo('빈 메모', '')
        self.assertEqual(before, sb.read(self.path))
        self.assertEqual(2, len(m.list_memos()), '풀리면 원래 내용이 다시 보여야 한다')

    def test_failed_write_keeps_old_file(self):
        before = sb.read(self.path)
        m = self.new()
        with mock.patch('os.fsync', side_effect=OSError(28, '디스크 부족')):
            m.add_memo('셋', '내용 3')
        self.assertEqual(before, sb.read(self.path))


class MemoSync(unittest.TestCase):
    def setUp(self):
        sb.qt_app()
        import calendar_manager
        from gui.mk3_widgets import MK3MemoOnlyWidget
        from gui.memo_tray import TrayMemoWidget
        self.m = calendar_manager.LocalScheduleManager(sb.tmpdir(self))
        self.ids = [self.m.add_memo(t, c)['id'] for t, c in (('하나', '옛 1'), ('둘', '옛 2'))]
        self.main = MK3MemoOnlyWidget(schedule_manager=self.m)
        self.tray = TrayMemoWidget(schedule_manager=self.m)

    def content(self, i):
        return next(x['content'] for x in self.m.list_memos() if x['id'] == self.ids[i])

    def editor(self, w, i):
        return next(w.tab_widget.widget(k) for k in range(w.tab_widget.count())
                    if w.tab_widget.widget(k).property('memo_id') == self.ids[i])

    def test_closing_tray_does_not_revert(self):
        self.editor(self.main, 0).setPlainText('새 1')
        self.main.save_all_memos()
        self.tray.save_all_memos()                       # 트레이 닫기
        self.assertEqual('새 1', self.content(0))
        self.assertEqual('새 1', self.editor(self.tray, 0).toPlainText(), '트레이에도 반영')

    def test_unsaved_edit_survives_other_side_saving(self):
        self.editor(self.tray, 1).setPlainText('트레이에서 고침')
        self.editor(self.main, 0).setPlainText('본창에서 고침')
        self.main.save_all_memos()
        self.tray.save_all_memos()
        self.assertEqual(['본창에서 고침', '트레이에서 고침'], [self.content(0), self.content(1)])

    def test_edit_saved_when_switching_tab(self):
        tabs = self.main.tab_widget
        first = tabs.currentWidget()
        first.setPlainText('떠나기 전에 고침')
        tabs.setCurrentIndex((tabs.currentIndex() + 1) % tabs.count())
        saved = next(x['content'] for x in self.m.list_memos() if x['id'] == first.property('memo_id'))
        self.assertEqual('떠나기 전에 고침', saved)

    def test_failed_save_is_retried(self):
        self.editor(self.main, 0).setPlainText('새 1')
        with mock.patch.object(self.m, '_save_data', return_value=False):
            self.main.save_all_memos()
        self.main.save_all_memos()
        self.assertIn('새 1', [x['content'] for x in json.loads(sb.read(self.m.data_file))['memos']])


class ReportStorage(unittest.TestCase):
    PATH = os.path.join(sb.ROOT, 'data', 'report_data.json')

    def setUp(self):
        sb.qt_app()
        for p in glob.glob(self.PATH + '*'):
            os.remove(p)

    def panel(self):
        from gui.report_panel import ReportPanel
        return ReportPanel()

    def test_broken_report_restored(self):
        p = self.panel()
        p.spin_daily_count.setValue(7)
        p._save_data()
        p._save_data()
        good = sb.read(self.PATH)
        sb.write(self.PATH, good[:-20])
        p2 = self.panel()
        self.assertEqual(7, p2.spin_daily_count.value())

    def test_partly_read_report_keeps_original(self):
        # 형식이 어긋난 값에서 읽기가 멈춘 경우: 저장하기 전에 원래 파일을 남긴다
        sb.write(self.PATH, json.dumps({'daily_count': '숫자아님', 'issues': '중요한 내용'}, ensure_ascii=False))
        p = self.panel()
        p._save_data()
        kept = glob.glob(self.PATH + '.unread-*')
        self.assertTrue(kept)
        self.assertIn('중요한 내용', sb.read(kept[0]))


if __name__ == '__main__':
    sb.main()
