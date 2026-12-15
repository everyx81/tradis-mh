# -*- coding: utf-8 -*-
"""업무 보고 메일 발송 진단 — 메일은 보내지 않는다.

로그인 방식 3가지(CRAM-MD5 / PLAIN / LOGIN)를 각각 새 연결로 시험해, 로그인 직후
서버 응답이 한 칸씩 밀리는지 본다. 본문을 보내기 전에 연결을 끊으므로 받는
사람에게는 아무것도 가지 않는다. 비밀번호·인증 문자열은 출력하지 않는다.
사용: python tools/mail_diag.py "<dist 폴더>\\data"
"""
import io
import json
import os
import smtplib
import sys

import keyring

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
data_dir = sys.argv[1]
cfg = json.load(open(os.path.join(data_dir, 'config.json'), encoding='utf-8'))
hanbiro = cfg.get('hanbiro_mail', {})
host = hanbiro.get('imap_server', 'raeon.hanbiro.net')
user = hanbiro.get('email', '')
password = keyring.get_password("TRADIS_MH", "email_password") or ''


def show(tag, reply):
    text = reply[1].decode(errors='replace').replace('\n', ' / ')[:120]
    print(f"  {tag:<10} -> {reply[0]} {text}")


def trial(mech):
    print(f"\n[{mech}]")
    s = smtplib.SMTP_SSL(host, 465, timeout=20)
    try:
        s.ehlo()
        s.user, s.password = user, password
        method = {'CRAM-MD5': s.auth_cram_md5, 'PLAIN': s.auth_plain, 'LOGIN': s.auth_login}[mech]
        try:
            show("로그인", s.auth(mech, method, initial_response_ok=(mech != 'LOGIN')))
        except Exception as e:
            print("  로그인 실패:", type(e).__name__, getattr(e, 'smtp_code', ''))
            return
        show("NOOP", s.docmd("NOOP"))          # 정상이면 250 ok
        show("MAIL", s.docmd("MAIL", f"FROM:<{user}>"))   # 정상이면 250 ok
        show("RCPT", s.docmd("RCPT", f"TO:<{user}>"))     # 정상이면 250 ok
        show("DATA", s.docmd("DATA"))          # 정상이면 354
    except Exception as e:
        print("  오류:", repr(e))
    finally:
        s.close()


for m in ('CRAM-MD5', 'CRAM-MD5', 'PLAIN', 'LOGIN'):
    trial(m)

# 앱이 실제로 쓰는 로그인 함수(core.utils.smtp_login) 검증
print("\n[앱 로그인 함수]")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.utils import smtp_login
s = smtplib.SMTP_SSL(host, 465, timeout=20)
try:
    show("로그인", smtp_login(s, user, password))
    show("MAIL", s.docmd("MAIL", f"FROM:<{user}>"))
    show("RCPT", s.docmd("RCPT", f"TO:<{user}>"))
    show("DATA", s.docmd("DATA"))          # 354 면 수정 성공
finally:
    s.close()
print("\n(본문을 보내지 않고 끊었습니다 — 메일은 발송되지 않았습니다)")
