# TRADIS Core - 덮어쓰지 않는 파일 이동·병합
"""같은 이름이 있어도 기존 파일을 지우지 않는 이동·병합 함수.

shutil.move / copy2 는 대상에 같은 이름의 파일이 있으면 말없이 덮어쓴다.
여기서는 내용이 같으면 하나만 두고, 다르면 '이름(1).pdf' 처럼 번호를 붙여 둘 다 남긴다.
"""

import filecmp
import os
import shutil


class SourceLeftError(OSError):
    """복사는 모두 끝났으나 원본을 지우지 못함 (자료 유실은 없음)."""


def free_path(path):
    """비어 있는 경로. 이미 있으면 이름 끝에 (1), (2) … 를 붙인다."""
    if not os.path.lexists(path):
        return path
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.lexists(f"{base}({n}){ext}"):
        n += 1
    return f"{base}({n}){ext}"


def same_content(a, b):
    try:
        return filecmp.cmp(a, b, shallow=False)
    except OSError:
        return False


def move_keep(src, dst_dir):
    """파일을 dst_dir 로 옮긴다. 같은 이름이 있으면 번호를 붙인다. 최종 파일명 반환."""
    dst = free_path(os.path.join(dst_dir, os.path.basename(src)))
    try:
        shutil.move(src, dst)
    except OSError:
        # 열려 있는 파일은 '복사는 되고 원본 삭제만 실패' 해 양쪽에 남는다 → 복사본을 거둔다
        if os.path.exists(src) and os.path.exists(dst):
            try:
                os.remove(dst)
            except OSError:
                pass
        raise
    return os.path.basename(dst)


def merge_folder(src, dst):
    """src 폴더 내용을 기존 dst 폴더에 합치고 src 를 지운다.

    모든 파일을 복사해 확인한 뒤에만 원본을 지운다. 중간에 실패하면 예외를 던지고
    원본은 그대로 남는다 (다시 실행하면 이미 복사된 파일은 건너뛴다).

    Returns:
        (copied, renamed) — 새로 복사한 파일 수, [(원래 상대경로, 저장된 이름)]
    Raises:
        SourceLeftError: 복사는 끝났지만 원본 일부를 지우지 못함
    """
    copied, renamed, done, dirs = 0, [], [], []

    def _walk_error(e):
        raise e   # 못 읽은 하위 폴더를 건너뛰면 그 안의 파일이 빠진다

    for cur, _subdirs, files in os.walk(src, onerror=_walk_error):
        rel = os.path.relpath(cur, src)
        out = dst if rel == '.' else os.path.join(dst, rel)
        dirs.append(cur)
        if os.path.isfile(out):
            out = free_path(out)
        os.makedirs(out, exist_ok=True)
        for name in files:
            s, d = os.path.join(cur, name), os.path.join(out, name)
            if os.path.lexists(d):
                if os.path.isfile(d) and same_content(s, d):
                    done.append(s)
                    continue
                d = free_path(d)
                renamed.append((os.path.relpath(s, src), os.path.basename(d)))
            shutil.copy2(s, d)
            if not same_content(s, d):
                raise OSError(f"복사 확인 실패: {name}")
            copied += 1
            done.append(s)

    left = 0
    for s in done:
        try:
            os.remove(s)
        except OSError:
            left += 1
    for cur in reversed(dirs):
        try:
            os.rmdir(cur)
        except OSError:
            pass
    if left or os.path.isdir(src):
        err = SourceLeftError("서버 복사는 끝났지만 원본 폴더를 지우지 못했습니다 (파일이 열려 있을 수 있음)")
        err.copied, err.renamed = copied, renamed
        raise err
    return copied, renamed
