# JARVIS Core - 유틸리티 함수
"""
공통 유틸리티 함수 및 정규식 패턴
"""

import os
import re
import socket
import threading
from typing import Optional, Tuple

from .constants import (PORT, STANDARD_DOC_TYPES, DOC_TYPE_ALIAS,
                        GENERIC_RECEIPT_DOC_TYPE, is_generic_receipt_title)


def normalize_doc_type(raw):
    """OCR/파일명에서 추출된 doc_type을 표준 서류 이름으로 정규화.

    처리 순서:
      1. 빈/Unknown은 그대로 반환
      2. 공백 정리
      3. 표준 목록에 있으면 그대로
      4. ALIAS 매핑 적용
      5. 끝 괄호 부가설명 제거 후 표준/ALIAS 재시도
      6. 모두 실패하면 원본 반환
    """
    if not raw or raw == "Unknown":
        return raw

    cleaned = str(raw).strip()

    # 1차: 그대로 매칭
    if cleaned in STANDARD_DOC_TYPES:
        return cleaned
    if cleaned in DOC_TYPE_ALIAS:
        return DOC_TYPE_ALIAS[cleaned]

    # 2차: 끝 괄호/대괄호 부가설명 제거 ("자금정산서 (수입)" → "자금정산서",
    #      "납부영수증서[납부자용]" → "납부영수증서")
    no_paren = re.sub(r'\s*[\(\[][^)\]]*[\)\]]\s*$', '', cleaned).strip()
    if no_paren != cleaned:
        if no_paren in STANDARD_DOC_TYPES:
            return no_paren
        if no_paren in DOC_TYPE_ALIAS:
            return DOC_TYPE_ALIAS[no_paren]

    # 3차: 공백 제거 후 매칭 시도
    no_space = cleaned.replace(" ", "")
    if no_space in STANDARD_DOC_TYPES:
        return no_space
    if no_space in DOC_TYPE_ALIAS:
        return DOC_TYPE_ALIAS[no_space]

    # 3-2차: 서식 제목이 그대로 종류로 들어온 경우 → 고정 이름
    #        ("전기용품 및 생활용품 세관장확인물품 확인 신청서" → 전기생활용품확인서)
    from .constants import TITLE_DOC_TYPE_KEYS
    for key, std in TITLE_DOC_TYPE_KEYS.items():
        if key in no_space:
            return std

    # 4차: 범용 영수증 제목('Official Receipt', '영수증' 등) → 선박운임계산서
    if is_generic_receipt_title(cleaned):
        return GENERIC_RECEIPT_DOC_TYPE

    # 표준에도 ALIAS에도 없으면 원본 유지
    return cleaned

# --- Thread Locks ---
pdf_lock = threading.Lock()
cache_lock = threading.Lock()  # 캐시 파일 쓰기 락

# --- Regex Patterns (Compiled for Performance) ---
RE_COMPANY_CLEAN_1 = re.compile(r'\(\s*주\s*\)')
RE_COMPANY_CLEAN_2 = re.compile(r'주\s*식\s*회\s*사')
RE_COMPANY_CLEAN_3 = re.compile(r'[\(（]\s*주\s*[\)）]')
RE_COMPANY_KOREAN = re.compile(r'[가-힣]')
RE_COMPANY_SPLIT = re.compile(r'([가-힣\s]+?)([\s\(]*[a-zA-Z])')

# File pattern for renamed files: Company(ID)DocType.pdf
RE_FILE_PATTERN = re.compile(r'^.+?\(.+?\).+?\.pdf$')
RE_INVALID_CHARS = re.compile(r'[\\/*?:"<>|]')
RE_ID_PAREN = re.compile(r'\(([^()]+)\)')
# 분할 신고 표기 — 수입신고필증 B/L 칸의 "PSSE26120452(분할:A)".
# 파일명에는 ':' 을 쓸 수 없어 "회사(PSSE26120452(분할A))종류.pdf" 처럼 괄호가 겹친다.
# 분할 건은 B/L 본체가 같아도 신고가 따로이므로 카드도 따로다 — 표기까지가 ID.
RE_SPLIT_MARK = re.compile(r'\(분할:?\s*([A-Za-z0-9]{0,3})\)\s*$')
RE_SPLIT_ID_PAREN = re.compile(r'\(([A-Za-z0-9_\-]+\(분할[A-Za-z0-9]{0,3}\))\)')


def split_mark(identifier) -> str:
    """분할 표기의 기호('A' 등). 분할 건이 아니면 None, 기호 없는 '(분할)' 은 ''."""
    m = RE_SPLIT_MARK.search(str(identifier or '').replace(' ', ''))
    return m.group(1).upper() if m else None


def is_split_id(identifier) -> bool:
    return split_mark(identifier) is not None


def split_base_id(identifier) -> str:
    """분할 표기를 뗀 B/L 본체. 메일·선적서류 폴더처럼 tradis 바깥을 찾을 때 쓴다
    (바깥 서류에는 분할 표기가 없다)."""
    s_ = str(identifier or '').strip()
    return RE_SPLIT_MARK.sub('', s_).strip() if s_ else s_


def find_id_paren(filename):
    """파일명에서 괄호 ID 를 찾는다 (match 객체, group(1) = ID). 분할 표기로 겹친 괄호를
    한 덩어리로 읽는다 — RE_ID_PAREN.search 를 직접 쓰면 안쪽 '(분할A)' 만 집힌다."""
    return RE_SPLIT_ID_PAREN.search(filename or '') or RE_ID_PAREN.search(filename or '')

# --- 한글 자모 분해 (OCR 회사명 유사도 비교용) ---
_CHOSUNG = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
_JUNGSUNG = 'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'
_JONGSUNG = ('', 'ㄱ','ㄲ','ㄳ','ㄴ','ㄵ','ㄶ','ㄷ','ㄹ','ㄺ','ㄻ','ㄼ','ㄽ','ㄾ','ㄿ','ㅀ',
             'ㅁ','ㅂ','ㅄ','ㅅ','ㅆ','ㅇ','ㅈ','ㅊ','ㅋ','ㅌ','ㅍ','ㅎ')


def decompose_hangul(text: str) -> str:
    """한글을 초성/중성/종성으로 분해. 영문/숫자는 그대로 유지."""
    result = []
    for ch in text:
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172:
            result.append(_CHOSUNG[code // 588])
            result.append(_JUNGSUNG[(code % 588) // 28])
            jong = code % 28
            if jong > 0:
                result.append(_JONGSUNG[jong])
        else:
            result.append(ch)
    return ''.join(result)


def company_name_similarity(a: str, b: str) -> float:
    """자모 분해 기반 회사명 유사도 (0.0 ~ 1.0)"""
    from difflib import SequenceMatcher
    a = a.replace("★", "").replace(" ", "").strip()
    b = b.replace("★", "").replace(" ", "").strip()
    if not a or not b:
        return 0.0
    # 길이 차이 30% 이상이면 빠른 제외
    if abs(len(a) - len(b)) / max(len(a), len(b)) > 0.3:
        return 0.0
    da = decompose_hangul(a.upper())
    db = decompose_hangul(b.upper())
    return SequenceMatcher(None, da, db).ratio()


def normalize_id(identifier: str) -> str:
    """ID 비교용 정규화 (OCR 혼동 문자 통일: O→0, I→1)"""
    return identifier.replace(" ", "").upper().replace("O", "0").replace("I", "1")


def is_prefix_match_id(id1: str, id2: str) -> bool:
    """한쪽이 다른쪽의 prefix인지 판단 (suffix 1글자 차이만 허용)

    예: COHEAR597YN074 vs COHEAR597YN074A → True  (숫자 뒤 영문 1글자 차이)
        COHEAR597YN074A vs COHEAR597YN074AB → False (영문 뒤 영문 → 합산BL, 별건)
        COHEAR597YN074 vs COHEAR597YN999 → False (다른 번호)
    """
    # 분할 표기가 다르면 다른 신고건 (본체 ↔ 분할A, 분할A ↔ 분할B)
    if split_mark(id1) != split_mark(id2):
        return False
    id1, id2 = split_base_id(id1), split_base_id(id2)
    n1, n2 = normalize_id(id1), normalize_id(id2)
    if n1 == n2:
        return True
    # 짧은 쪽이 긴 쪽의 prefix이고, 차이가 영문 1글자(연번 suffix)인 경우만 허용
    short, long = (n1, n2) if len(n1) <= len(n2) else (n2, n1)
    if long.startswith(short) and len(long) - len(short) == 1 and long[-1].isalpha():
        # 짧은 쪽이 숫자로 끝나야 함 (074 → 074A ✓, 074A → 074AB ✗)
        if short and short[-1].isdigit():
            return True
    return False


def is_similar_id(id1: str, id2: str, threshold: float = 0.75) -> bool:
    """두 ID가 유사한지 판단 (OCR 오인식 대응)

    영문 접두어는 유사도 매칭, 숫자 접미어는 완전 일치 필수.
    예: SNLGSKKLN90606 vs SNLGSKKLIN90606 → 같은 건 (숫자 동일, 접두어 유사)
        HDMU12340001 vs HDMU12340002 → 다른 건 (숫자 다름)
        2324117007 vs OOLU2324117007 → 같은 건 (숫자 부분 동일, 선사코드 누락)
    """
    from difflib import SequenceMatcher
    # 분할 표기가 다르면 다른 신고건 — 같으면 표기를 떼고 본체끼리 비교
    if split_mark(id1) != split_mark(id2):
        return False
    id1, id2 = split_base_id(id1), split_base_id(id2)
    # normalize 전 원본으로 선사코드 누락 체크 (O→0 치환 전)
    u1, u2 = id1.replace(" ", "").upper(), id2.replace(" ", "").upper()
    if u1 == u2:
        return True

    # 하이픈 구분 ID (예: B260424-1, INVOICE-001 등) — 각 세그먼트 정확 일치 필수
    # prefix 유사도 매칭에 현혹되어 다른 날짜 BL 이 같은 그룹에 묶이는 문제 방지
    # (예: B260420-1 vs B260424-1 은 prefix 87.5% 유사하지만 다른 건)
    if '-' in u1 or '-' in u2:
        n1_hy = normalize_id(id1)
        n2_hy = normalize_id(id2)
        parts1 = n1_hy.split('-')
        parts2 = n2_hy.split('-')
        if len(parts1) != len(parts2):
            return False
        return all(p1 == p2 for p1, p2 in zip(parts1, parts2))

    # 한쪽이 순수 숫자이고, 다른 쪽이 영문+숫자이며 숫자 부분이 일치하면 같은 BL
    if u1.isdigit() or u2.isdigit():
        num_only, full = (u1, u2) if u1.isdigit() else (u2, u1)
        # full에서 숫자 부분 추출
        import re
        full_digits = re.sub(r'[^0-9]', '', full)
        if full_digits == num_only and len(num_only) >= 6:
            return True

    n1, n2 = normalize_id(id1), normalize_id(id2)
    if n1 == n2:
        return True
    
    # 영문 접두어와 숫자/영문 접미어 분리
    def split_id(s):
        # 끝에서부터 연속된 숫자를 접미어로 분리
        i = len(s)
        while i > 0 and s[i-1].isdigit():
            i -= 1
        # 숫자 접미어가 없고 끝 1글자가 영문이면 연번(A/B/C)으로 간주
        # 단, 바로 앞 글자가 숫자일 때만 (074C → suffix C, 074ABC → suffix 아님)
        if i == len(s) and len(s) >= 2 and s[-1].isalpha() and s[-2].isdigit():
            return s[:-1], s[-1]
        return s[:i], s[i:]
    
    prefix1, suffix1 = split_id(n1)
    prefix2, suffix2 = split_id(n2)

    # 숫자 접미어가 다르면 다른 ID (연번 B/L 보호)
    if suffix1 != suffix2:
        return False

    # 접두어가 없으면 (순수 숫자 ID) 완전 일치만 허용
    if not prefix1 or not prefix2:
        return n1 == n2

    # 숫자열 완전 일치 필수 — 유사도 허용은 영문 오인식(I/L 누락 등)만.
    # 연번 문자로 끝나는 ID 는 숫자 전체가 접두어로 분리되므로 이 검사가 없으면
    # GSPC26024E852A vs GSPC26025E853A (다른 필증) 가 유사도 84%로 같은 건 처리됨.
    # 정규화(O→0, I→1)가 영문 오인식을 숫자로 바꿀 수 있으므로
    # 원본/정규화 중 한쪽이라도 숫자열이 일치하면 통과.
    import re as _re
    _digits = lambda s: _re.sub(r'[^0-9]', '', s)
    if _digits(u1) != _digits(u2) and _digits(n1) != _digits(n2):
        return False

    # 영문열 비교 — 숫자가 같아도 선사코드가 명백히 다르면 다른 건
    # (MAEU267065552A vs HDMU267065552A). 한쪽이 영문 없는 경우(선사코드 누락)는 허용.
    letters1 = _re.sub(r'[^A-Z]', '', prefix1)
    letters2 = _re.sub(r'[^A-Z]', '', prefix2)
    if letters1 and letters2 and letters1 != letters2:
        if SequenceMatcher(None, letters1, letters2).ratio() < threshold:
            return False

    # 접두어 유사도 비교
    if abs(len(prefix1) - len(prefix2)) > 3:
        return False
    return SequenceMatcher(None, prefix1, prefix2).ratio() >= threshold


def sanitize_filename(name: str) -> str:
    """파일명에서 유효하지 않은 문자 제거"""
    return RE_INVALID_CHARS.sub("", name).strip()


def get_unique_filename(filename: str) -> str:
    """Generate a unique filename by appending (1), (2), etc. if it exists."""
    if not os.path.exists(filename):
        return filename
    base, e = os.path.splitext(filename)
    counter = 1
    new_filename = f"{base}({counter}){e}"
    while os.path.exists(new_filename):
        counter += 1
        new_filename = f"{base}({counter}){e}"
    return new_filename


def check_single_instance() -> Optional[socket.socket]:
    """Prevent multiple instances using a socket bind."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(('127.0.0.1', PORT))
        return sock
    except socket.error:
        print("\n" + "="*60)
        print(" [오류] 프로그램이 이미 실행 중입니다!")
        print(" TRADIS MH는 한 번에 하나만 실행할 수 있습니다.")
        print("="*60 + "\n")
        return None


def cleanup_company_name(name: str) -> str:
    """회사명 정리 (주식회사, (주) 등 제거)"""
    name = RE_COMPANY_CLEAN_1.sub('', name)
    name = RE_COMPANY_CLEAN_2.sub('', name)
    name = RE_COMPANY_CLEAN_3.sub('', name)
    name = name.strip()
    if RE_COMPANY_KOREAN.search(name):
        match = RE_COMPANY_SPLIT.search(name)
        if match:
            name = match.group(1).strip()
            name = name.rstrip('(').strip()
    cutoff_keywords = ["정산담당", "담당자", " T ", " F ", "TEL", "FAX"]
    for kw in cutoff_keywords:
        if kw in name:
            name = name.split(kw)[0].strip()
    return name.replace(" ", "").replace("_", "").replace("★", "")


def _parse_by_custom_pattern(filename: str, pattern: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """커스텀 패턴으로 파일명 파싱. 패턴의 {company},{bl},{doctype}을 정규식 그룹으로 변환."""
    import re as _re
    if not filename.lower().endswith('.pdf'):
        return None, None, None, None
    name = filename[:-4]  # .pdf 제거
    pat_body = pattern
    if pat_body.lower().endswith('.pdf'):
        pat_body = pat_body[:-4]
    # 패턴을 정규식으로 변환: {company} → (?P<company>.+?), {bl} → (?P<bl>[A-Za-z0-9_\-]+)
    regex_pat = _re.escape(pat_body)
    regex_pat = regex_pat.replace(r'\{company\}', '(?P<company>.+?)')
    regex_pat = regex_pat.replace(r'\{bl\}', r'(?P<bl>[A-Za-z0-9_\-]+(?:\(분할[A-Za-z0-9]{0,3}\))?)')
    regex_pat = regex_pat.replace(r'\{doctype\}', '(?P<doctype>.+?)')
    regex_pat = regex_pat.replace(r'\{amount\}', '(?P<amount>.*?)')
    regex_pat = '^' + regex_pat + '$'
    m = _re.match(regex_pat, name)
    if m:
        dt = m.group('doctype')
        if dt:
            dt = normalize_doc_type(dt)
        return m.group('company'), m.group('bl'), dt, None
    return None, None, None, None


def parse_renamed_filename(filename: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """
    이름 변경된 파일명 파싱 (기본 패턴 + 커스텀 패턴 지원)
    Returns: (company, identifier, doc_type, suffix)
    """
    if not filename.lower().endswith('.pdf'):
        return None, None, None, None

    # 업체별 필증 이름 규칙으로 붙인 이름 — 회사명·종류가 이름에 없으므로 이름표 기록 우선
    from .decl_naming import lookup as _decl_lookup
    _tagged = _decl_lookup(filename)
    if _tagged:
        return _tagged

    # 커스텀 패턴 파싱 시도 (괄호 없는 패턴 대응)
    try:
        from core.config import get_custom_naming, DEFAULT_FILE_PATTERN
        custom = get_custom_naming()
        pat = custom.get("file_pattern", DEFAULT_FILE_PATTERN)
        if pat != DEFAULT_FILE_PATTERN:
            parsed = _parse_by_custom_pattern(filename, pat)
            if parsed and parsed[1]:  # identifier가 있으면 성공
                return parsed
    except Exception:
        pass

    company, identifier, doc_type, suffix = _parse_default_pattern(filename)
    # doc_type 표준 정규화 (기존 파일명에 "자금정산서 (수입)" 같은 변형이 있어도 통일)
    doc_type = normalize_doc_type(doc_type) if doc_type else doc_type
    return company, identifier, doc_type, suffix


def filename_doc_token(filename: str) -> Optional[str]:
    """기본 패턴 이름(회사(번호)종류.pdf)에 적힌 종류 글자 그대로 (정규화 전). 없으면 None.

    파일명의 표기('Official Receipt')가 표준 이름('선박운임계산서')과 다를 때
    이름을 맞추는 데 쓴다 (parse_renamed_filename 은 정규화된 값만 돌려준다)."""
    if not filename or not filename.lower().endswith('.pdf'):
        return None
    return _parse_default_pattern(filename)[2] or None


def _parse_default_pattern(filename: str) -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]:
    """기본 패턴 파싱 — 종류는 파일명 표기 그대로 반환."""
    if not RE_FILE_PATTERN.match(filename):
        return None, None, None, None
    all_parens = list(RE_ID_PAREN.finditer(filename))
    if not all_parens:
        return None, None, None, None
    # 분할 표기로 괄호가 겹친 ID 는 한 덩어리로 읽는다
    best_match = RE_SPLIT_ID_PAREN.search(filename)
    for m in ([] if best_match else reversed(all_parens)):
        content = m.group(1).strip()
        if re.match(r'^[A-Za-z0-9_\-]+$', content):
            if re.match(r'^\d+$', content):
                remaining_after = filename[m.end():]
                if remaining_after == ".pdf" or remaining_after == "":
                    continue
            best_match = m
            break
    if not best_match:
        best_match = all_parens[-1]
    start_idx, end_idx = best_match.span()
    identifier = best_match.group(1).strip()
    company = filename[:start_idx].strip()
    remaining = filename[end_idx:-4].strip()
    suffix = None
    suffix_match = re.search(r'\(\d+\)$', filename[:-4])
    if suffix_match and suffix_match.start() >= end_idx:
        suffix = suffix_match.group(0)
        doc_type = filename[end_idx : suffix_match.start()].strip()
    else:
        doc_type = remaining
    return company, identifier, doc_type, suffix


def smtp_login(server, user: str, password: str):
    """SMTP 로그인 — PLAIN 먼저, 안 되면 LOGIN. CRAM-MD5 는 쓰지 않는다.

    smtplib 의 login() 은 서버가 광고한 방식 중 CRAM-MD5 를 가장 먼저 시도한다.
    한비로 서버의 CRAM-MD5 가 깨진 응답을 돌려준 날(2026-12-15), 그 실패 뒤에 남은
    응답 때문에 이후 대화가 한 칸씩 밀려 본문 전송 단계에서 (250, b'flushed') 로
    발송이 실패했다. 연결은 SSL(465)이라 PLAIN/LOGIN 도 암호화되어 전달된다.
    """
    import smtplib
    server.ehlo_or_helo_if_needed()
    server.user, server.password = user, password
    try:
        return server.auth('PLAIN', server.auth_plain)
    except smtplib.SMTPAuthenticationError as e:
        # 비밀번호가 틀린 경우(535)는 방식을 바꿔도 같으므로 그대로 올린다
        if e.smtp_code == 535:
            raise
        return server.auth('LOGIN', server.auth_login)
