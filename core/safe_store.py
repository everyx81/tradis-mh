# TRADIS Core - JSON 저장소 공용 함수
"""자료를 잃지 않는 JSON 읽기·쓰기.

읽기 실패를 '빈 데이터'로 보고 그 위에 저장하면 전체가 사라진다. 그래서
- 저장: 임시 파일에 다 쓴 뒤 통째로 교체하고, 직전본을 .bak 으로 남긴다.
- 읽기: 깨진 파일은 .corrupt-시각 으로 보관하고 .bak 에서 되살린다.
  잠겨서 못 읽은 경우는 'locked' 로 구분한다 (호출자는 그 위에 저장하면 안 된다).
"""

import json
import os
import shutil
import threading
import time
from datetime import datetime
from typing import NamedTuple, Optional

_LOCK = threading.RLock()
_RETRY = 5


class LoadResult(NamedTuple):
    data: Optional[dict]
    status: str   # 'ok' | 'missing' | 'restored' | 'corrupt' | 'locked'


def _read(path):
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("JSON 최상위가 객체가 아님")
    return data


def _replace(src, dst):
    """os.replace — 백신·색인 프로그램이 잠깐 잡고 있는 경우를 위해 짧게 재시도."""
    for i in range(_RETRY):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == _RETRY - 1:
                raise
            time.sleep(0.05 * (i + 1))


def keep_copy(path, tag):
    """파일을 '이름.tag-시각' 으로 복사해 둔다. 성공하면 복사본 경로, 실패하면 ''."""
    dst = f"{path}.{tag}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    try:
        shutil.copy2(path, dst)
        return dst
    except OSError:
        return ''


def save_json(path, data, backup=True):
    """원자적 저장. 실패하면 예외를 던지고 기존 파일은 그대로 남는다."""
    text = json.dumps(data, ensure_ascii=False, indent=2)   # 변환 오류는 파일을 건드리기 전에
    with _LOCK:
        tmp = path + '.tmp'
        try:
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            if backup and os.path.exists(path):
                try:
                    shutil.copy2(path, path + '.bak.tmp')
                    _replace(path + '.bak.tmp', path + '.bak')
                except OSError:
                    pass   # 직전본을 못 남겨도 본 저장은 원자적이라 안전하다
            _replace(tmp, path)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise


def load_json(path):
    """읽기. 깨졌으면 보관 후 직전본에서 되살린다. LoadResult 반환."""
    with _LOCK:
        missing = False
        for i in range(_RETRY):
            try:
                return LoadResult(_read(path), 'ok')
            except FileNotFoundError:
                missing = True
                break
            except ValueError:        # JSON 손상·인코딩 손상
                break
            except OSError:           # 다른 프로그램이 잡고 있음
                if i == _RETRY - 1:
                    return LoadResult(None, 'locked')
                time.sleep(0.05 * (i + 1))

        if not missing:
            kept = f"{path}.corrupt-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            try:
                _replace(path, kept)
            except OSError:
                return LoadResult(None, 'locked')   # 보관하지 못했으면 덮어쓰게 두지 않는다

        try:
            data = _read(path + '.bak')
        except (OSError, ValueError):
            return LoadResult(None, 'missing' if missing else 'corrupt')
        try:
            save_json(path, data, backup=False)
        except OSError:
            return LoadResult(None, 'locked')
        return LoadResult(data, 'restored')
