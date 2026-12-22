"""메일이 한 번만, 고친 본문 그대로, 맞는 주소로 나가는지. (가짜 서버 — 실제 발송 없음)"""
import email
import os
import smtplib
import unittest
from unittest import mock

import sandbox as sb


class FakeSMTP:
    sent, refused, on_quit, on_send = [], {}, None, None

    def __init__(self, *a, **k): pass
    def __enter__(self): return self

    def __exit__(self, *a):
        self.quit()

    def data(self, _m):
        return 250, b'ok'

    def sendmail(self, frm, to, msg):
        if FakeSMTP.on_send:
            FakeSMTP.on_send(self)
        self.data(msg)
        FakeSMTP.sent.append((to, email.message_from_string(msg)))
        return FakeSMTP.refused

    def quit(self):
        if FakeSMTP.on_quit:
            raise FakeSMTP.on_quit

    def close(self): pass


class Mail(unittest.TestCase):
    def setUp(self):
        self.app = sb.qt_app()
        from gui import dialogs
        self.d = dialogs
        FakeSMTP.sent, FakeSMTP.refused, FakeSMTP.on_quit, FakeSMTP.on_send = [], {}, None, None
        self.warn = mock.Mock()
        for p in (mock.patch('smtplib.SMTP_SSL', FakeSMTP),
                  mock.patch('imaplib.IMAP4_SSL', side_effect=OSError('없음')),
                  mock.patch('core.utils.smtp_login'),
                  mock.patch.object(dialogs.JarvisMessageBox, 'warning', self.warn),
                  mock.patch.object(dialogs.SendMailDialog, '_load_mail_settings', self.settings)):
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def settings(dlg):
        dlg.smtp_server, dlg.smtp_port = 'invalid.test', 465
        dlg.smtp_user, dlg.smtp_password = 'tester@example.com', 'x'

    def dlg(self, **k):
        k = {'subject': '제목', 'body': '원래 본문', 'to': 'a@example.com', **k}
        return self.d.SendMailDialog(**k)

    def parts(self, i=0):
        out = {}
        for p in FakeSMTP.sent[i][1].walk():
            if p.get_content_maintype() == 'text':
                out[p.get_content_subtype()] = p.get_payload(decode=True).decode('utf-8')
        return out

    def test_repeated_clicks_send_once(self):
        d = self.dlg()
        FakeSMTP.on_send = lambda _s: d._send_mail()     # 발송 중 다시 누름
        d._send_mail()
        FakeSMTP.on_send = None
        d._send_mail()                                   # 끝난 뒤 다시 누름
        self.assertEqual(1, len(FakeSMTP.sent))

    def test_escape_after_sending_counts_as_sent(self):
        d = self.dlg()
        d._send_mail()
        d.reject()
        self.assertEqual(1, d.result())

    def test_quit_error_is_not_a_failure(self):
        FakeSMTP.on_quit = smtplib.SMTPResponseException(451, b'bye')
        d = self.dlg()
        d._send_mail()
        self.assertIn('발송 완료', d.lbl_status.text())

    def test_edited_report_body_is_sent(self):
        d = self.dlg(html_body='<html><body><table>서식</table></body></html>')
        d.text_body.setPlainText('고친 본문 <확인>')
        d._send_mail()
        self.assertIn('고친 본문 &lt;확인&gt;', self.parts()['html'])
        self.assertIn('고친 본문', d._manual_html(), '수동 발송도 같은 본문')

    def test_untouched_report_keeps_layout(self):
        self.dlg(html_body='<html><body><table>서식</table></body></html>')._send_mail()
        self.assertIn('<table>서식</table>', self.parts()['html'])

    def test_addresses(self):
        self.dlg(to='"홍길동, 팀장" <a@example.com>; b@example.com, ', cc='B@example.com')._send_mail()
        self.assertEqual(['a@example.com', 'b@example.com'],
                         [a.lower() for a in FakeSMTP.sent[0][0]][:2])
        self.assertIn('<a@example.com>', FakeSMTP.sent[0][1]['To'])

    def test_bad_address_stops(self):
        d = self.dlg(to='a@example.com, 홍길동')
        d._send_mail()
        self.assertEqual([], FakeSMTP.sent)
        self.assertIn('홍길동', d.lbl_status.text())
        self.assertTrue(d.btn_send.isEnabled())

    def test_refused_recipient_is_shown(self):
        FakeSMTP.refused = {'b@example.com': (550, b'no')}
        self.dlg(to='a@example.com, b@example.com')._send_mail()
        self.assertIn('b@example.com', self.warn.call_args.args[2])

    def test_disconnect_after_data_is_uncertain(self):
        d = self.dlg()
        with mock.patch.object(FakeSMTP, 'data', side_effect=smtplib.SMTPServerDisconnected('끊김')):
            d._send_mail()
        self.assertIn('알 수 없습니다', d.lbl_status.text())


if __name__ == '__main__':
    sb.main()
