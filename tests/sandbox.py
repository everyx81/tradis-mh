"""테스트용 격리 환경.

프로그램은 자기 소스 폴더 옆의 data/ 에 설정·일정·백업을 쓴다. 실제 자료를 건드리지 않도록
소스를 임시 폴더로 복사해 그쪽을 불러온다. (TRADIS_SRC 로 다른 버전의 소스를 지정할 수 있음)
실행: python tests/run_all.py  (파일 하나만: python tests/test_mail.py)
"""
import atexit
import os
import shutil
import sys
import tempfile

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

SRC = os.environ.get('TRADIS_SRC') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = tempfile.mkdtemp(prefix='tradis_test_')
atexit.register(shutil.rmtree, ROOT, ignore_errors=True)

_skip = shutil.ignore_patterns('__pycache__')
for _d in ('core', 'gui'):
    shutil.copytree(os.path.join(SRC, _d), os.path.join(ROOT, _d), ignore=_skip)
for _f in os.listdir(SRC):
    if _f.endswith('.py'):
        shutil.copy2(os.path.join(SRC, _f), ROOT)
os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
with open(os.path.join(ROOT, 'data', 'config.json'), 'w', encoding='utf-8') as _fh:
    _fh.write('{}')
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True

_app = None


def main():
    """unittest.main 대신 사용. 창 객체가 남은 채 파이썬이 종료되면 Qt 가 종료 과정에서
    죽을 수 있어(시험 환경에서만), 결과를 출력한 뒤 바로 끝낸다."""
    import unittest
    ok = unittest.main(module='__main__', exit=False).result.wasSuccessful()
    sys.stdout.flush()
    sys.stderr.flush()
    shutil.rmtree(ROOT, ignore_errors=True)
    os._exit(0 if ok else 1)


def qt_app():
    global _app
    from PyQt6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    return _app


def tmpdir(case):
    d = tempfile.mkdtemp(prefix='case_', dir=ROOT)
    case.addCleanup(shutil.rmtree, d, ignore_errors=True)
    return d


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    return path


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def make_pdf(path, text):
    import fitz
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), text)
    doc.save(path)
    doc.close()
    return path


def pdf_text(path):
    import fitz
    doc = fitz.open(path)
    try:
        return ''.join(p.get_text() for p in doc).strip()
    finally:
        doc.close()
