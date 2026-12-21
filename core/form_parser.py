# JARVIS Core - 표준 서식 직독 파서
"""
관세청 표준 서식(납부고지서, 수입세금계산서)과 해도 양식(자금청구서·자금정산서)의
텍스트 레이어 직독 파서.

이 서류들은 UNI-PASS 전산 출력물이라 텍스트 레이어가 완전하다.
AI 이미지 인식은 상호/성명 라벨-값 짝짓기를 틀릴 수 있으므로
(대표자 성명이 로마자인 경우 성명을 상호로 오독한 사례),
구조 마커가 모두 일치하고 상호·BL 파싱까지 성공한 경우에만 확정 결과를 반환한다.
실패하면 None을 반환해 기존 AI OCR 경로로 폴백한다 (fail-open).
"""

import os
import re

from .utils import pdf_lock, cleanup_company_name

# 납부고지서
RE_NOTICE_BL = re.compile(r'B/L\s*[:：]\s*([A-Z0-9\-]+)', re.IGNORECASE)
RE_NOTICE_BIZ = re.compile(r'사업자번호\s*[:：]\s*(\d{3}-\d{2}-\d{5})')
RE_NOTICE_TOTAL = re.compile(r'수입징수관\s*\n\s*([\d,]+)\s*\n')
RE_DECL_NO = re.compile(r'[\d\-]+[A-Z]?')  # 신고번호 (예: 13133-26-001733M)

# 수입세금계산서
RE_TAXINV_BL = re.compile(r'B/L\s*NO\s*[:：]?\s*([A-Z0-9\-]+)', re.IGNORECASE)
RE_TAXINV_COMPANY = re.compile(r'상\s{0,6}호\s*\n(.+)')
RE_TAXINV_BIZ = re.compile(r'등록번호\s*\n\s*(\d{3}-\d{2}-\d{5})')
RE_DIGIT_BOX = re.compile(r'(?:\d ){5,}\d')  # 자릿수 박스 행 (예: "1 1 8 5 8 2 9 0")


def _first_page_text(fp):
    import fitz  # lazy import — 시작 시 로딩 방지
    with pdf_lock:
        doc = fitz.open(fp)
        try:
            return doc[0].get_text()
        finally:
            doc.close()


def _parse_notice(t):
    """납부고지서(납부서). 상호는 하단 납부자 블록에 있다
    (상단 '상 호' 라벨 옆은 비어 있고 '(대표자)성명'이 인접 — AI 오독 지점)."""
    if not ('수입징수관' in t and '납기내' in t and '관세청소관' in t):
        return None

    bl = RE_NOTICE_BL.search(t)
    if not bl:
        return None

    # 납부자 블록: '납 부 자' 라벨 뒤 신고번호/세관명 라인을 건너뛴 첫 유효 라인이 상호
    comp = ""
    m = re.search(r'납\s*부\s*자\s*\n(.{0,150})', t, re.DOTALL)
    if m:
        for line in m.group(1).split('\n'):
            line = line.strip()
            if not line:
                continue
            if RE_DECL_NO.fullmatch(line):  # 신고번호
                continue
            if line.endswith('세관'):
                continue
            comp = line
            break
    comp = cleanup_company_name(comp)
    if not comp:
        return None

    totals = RE_NOTICE_TOTAL.findall(t)
    total = int(totals[-1].replace(',', '')) if totals else 0
    biz = RE_NOTICE_BIZ.search(t)

    return {
        'doc_type': '납부고지서',
        'company_name': comp,
        'identifier': bl.group(1).upper(),
        'id_type': 'BL',
        'total_amount': total,
        'product_name': '',
        'supplier_name': '',
        'billing_items': [],
        'supplier_business_no': 'Unknown',
        'buyer_business_no': biz.group(1) if biz else 'Unknown',
        'parsed_by': 'form_parser',
    }


def _parse_import_tax_invoice(t):
    """수입세금계산서/수입계산서(면세). 수입자 블록의 '상 호' 라벨 다음 줄이 상호."""
    tt = t.replace(' ', '').replace('\n', '')
    has_title = '수입세금계산서' in tt or '수입계산서' in tt
    if not (has_title and '보관용' in tt and '세관명' in tt and '과세표준' in tt):
        return None

    bl = RE_TAXINV_BL.search(t)
    if not bl:
        return None

    m = RE_TAXINV_COMPANY.search(t)
    comp = cleanup_company_name(m.group(1).strip()) if m else ""
    if not comp:
        return None

    # 등록번호는 [세관, 수입자] 순 — 수입자는 마지막
    bizs = RE_TAXINV_BIZ.findall(t)
    supplier_biz = bizs[0] if len(bizs) > 1 else 'Unknown'
    buyer_biz = bizs[-1] if bizs else 'Unknown'

    # 자릿수 박스 행: [과세표준, 세액] 2행이면 1/10 관계 검증 후 세액,
    # 그 외(일괄발급 등)는 0으로 보수적 처리.
    # 면세 수입계산서는 세액 칸이 없고 1행이 과세표준이라 금액은 0 (세액 없음) —
    # 과세표준을 금액으로 두면 금액 매칭 후보에 엉뚱한 큰 금액이 들어간다.
    rows = []
    for line in t.split('\n'):
        s = line.strip()
        if RE_DIGIT_BOX.fullmatch(s):
            rows.append(int(s.replace(' ', '')))
    total = 0
    if (not is_tax_free_import_invoice(t) and len(rows) == 2 and rows[1] > 0
            and 9 <= rows[0] / rows[1] <= 11):
        total = rows[1]

    return {
        'doc_type': '수입세금계산서',
        'company_name': comp,
        'identifier': bl.group(1).upper(),
        'id_type': 'BL',
        'total_amount': total,
        'product_name': '',
        'supplier_name': '',
        'billing_items': [],
        'supplier_business_no': supplier_biz,
        'buyer_business_no': buyer_biz,
        'parsed_by': 'form_parser',
        'form_ver': IMPORT_TAX_INVOICE_FORM_VER,
    }


# 수입세금계산서 직독 결과 버전 — 올리면 캐시의 직독 결과를 다음 조회 때 다시 직독한다
# (2: 면세 수입계산서 금액 0)
IMPORT_TAX_INVOICE_FORM_VER = 2

RE_TAXINV_NO = re.compile(r'NO\.(\d{6,})')


def is_tax_free_import_invoice(text):
    """제목 줄이 '수 입 계 산 서'(면세)인지 — 본문 고시 문구의 '수입세금계산서'와 구분해 제목 줄만 본다."""
    titles = {''.join(ln.split()) for ln in (text or '').splitlines()}
    return '수입계산서' in titles and '수입세금계산서' not in titles


def extract_import_tax_invoice_no(fp):
    """수입세금계산서·수입계산서 상단의 세관 발급번호(N O .44216709). 못 읽으면 None.

    같은 B/L 에 과세분·면세분 또는 분할 신고분이 따로 발급되면 번호가 다르고,
    재다운로드 복사본은 번호가 같다 — 병합 중복 판정의 근거."""
    try:
        text = _first_page_text(fp) or ''
    except Exception:
        return None
    if not _parse_import_tax_invoice(text):
        return None
    m = RE_TAXINV_NO.search(''.join(text.split())[:80])
    return m.group(1) if m else None


# ── 해도 양식 (자금청구서 / 자금정산서) 좌표 직독 (v1.1.87) ──
# 해도관세사무소가 발행하는 2023년 이후 신양식. 텍스트가 '라벨 묶음 → 값 묶음'
# 순서로 추출돼 문자열로는 짝을 지을 수 없으므로 단어 좌표(행 y, 열 x)로 읽는다.
# 확정 조건: 제목·해도 사업자번호·실화주·B/L 형식·비용 표 구조가 모두 맞고
#            표 항목 합계 == 비용합계 (검산). 하나라도 어긋나면 None → AI 경로.
# 실측: PC 내 신양식 약 3,500건 중 약 95% 확정, 기존 AI 결과 42건과 종류·상호·
#       B/L·공급받는자 번호 전부 일치. 구양식('통관 자금 청구서')은 대상 아님.
HAEDO_FORM_TITLES = ("자금정산서", "자금청구서")
RE_AMOUNT_TOKEN = re.compile(r'^-?[\d,]+$')
RE_BIZ_NO = re.compile(r'(\d{3}-\d{2}-\d{5})')
RE_HAEDO_BL = re.compile(r'[A-Za-z0-9\-]+')
# 법인 형태 표기 — 상호 본체가 아님 (영문(한글) 병기 판정 전에 먼저 제거)
RE_LEGAL_FORM = re.compile(r'[\(（]\s*(?:주|유|합|사|재)\s*[\)）]|유한회사|유한책임회사|합자회사|합명회사|사단법인|재단법인')
RE_KO_IN_PAREN = re.compile(r'^([^가-힣]*)[\(（]([가-힣]+)[\)）]$')


def _first_page_words(fp):
    import fitz  # lazy import
    with pdf_lock:
        doc = fitz.open(fp)
        try:
            if doc.page_count < 1:
                return []
            return [(w[0], w[1], w[4]) for w in doc[0].get_text("words")]
        finally:
            doc.close()


def _to_amount(tok):
    return int(tok.replace(',', ''))


def _haedo_company(raw):
    """실화주 칸 원문 → 상호 (법인 표기 제거, 영문(한글) 병기는 한글)."""
    name = RE_LEGAL_FORM.sub('', raw or '').strip()
    m = RE_KO_IN_PAREN.match(name.replace(' ', ''))
    if m:
        name = m.group(2)
    return cleanup_company_name(name)


def _parse_haedo_form(words):
    from .constants import HAEDO_BUSINESS_NO
    if not words:
        return None

    title = next((w[:5] for x, y, w in words
                  if y < 100 and w.startswith(HAEDO_FORM_TITLES)), None)
    if not title:
        return None
    if not any(HAEDO_BUSINESS_NO in w for _, _, w in words):
        return None   # 해도 발행 양식만

    def row_text(label_pred, x_from, x_to, ytol=6):
        """조건에 맞는 라벨이 정확히 1개일 때, 같은 행 x 범위의 단어들."""
        labels = [(x, y) for x, y, w in words if label_pred(x, y, w)]
        if len(labels) != 1:
            return None
        ly = labels[0][1]
        vals = sorted((x, w) for x, y, w in words
                      if abs(y - ly) <= ytol and x_from <= x < x_to)
        return [w for _, w in vals]

    # 실화주: '실 화 주' 라벨의 '주' 글자 (좌측 받는자 블록) 와 같은 행
    v = row_text(lambda x, y, w: w == "주" and 85 <= x <= 100 and 140 <= y <= 170, 100, 280)
    company = _haedo_company(" ".join(v)) if v else ""
    if not company:
        return None

    # B/L (I/V) No: 'B/L' 라벨 행, '신고금액' 열 앞까지
    v = row_text(lambda x, y, w: w == "B/L" and 175 <= x <= 195, 230, 390)
    ident = "".join(v) if v else ""
    if not ident or not RE_HAEDO_BL.fullmatch(ident):
        return None

    # 받는자 사업자번호 (좌측 상단 블록, '등록번호204-81-…' 처럼 붙어 나오기도 함)
    buyer = 'Unknown'
    for x, y, w in words:
        if x < 280 and 110 <= y <= 135:
            m = RE_BIZ_NO.search(w)
            if m:
                buyer = m.group(1)

    # 비용 표: '공급가' 헤더 ~ '비용합계' 라벨
    hdr = [y for x, y, w in words if w == "공급가"]
    tot = [y for x, y, w in words if x < 60 and w.startswith("비용합계")]
    if len(hdr) != 1 or len(tot) != 1:
        return None
    y_top, y_tot = hdr[0], tot[0]
    # 비용명 열(x<130) 라벨 행 — 같은 행(±2) 단어는 이어 붙인다 ('미 수 금(b)' 등)
    label_rows = []
    for x, y, w in sorted(((x, y, w) for x, y, w in words
                           if x < 130 and y_top + 8 < y < y_tot - 2),
                          key=lambda t: (t[1], t[0])):
        if label_rows and y - label_rows[-1][0] <= 2:
            label_rows[-1][1].append((x, w))
        else:
            label_rows.append([y, [(x, w)]])
    label_rows = [(y, "".join(w for _, w in sorted(ws))) for y, ws in label_rows]
    # 합계 열(x 280~360) 금액을 가장 가까운 라벨 행(거리 ≤10)에 1:1 배정
    anchors = label_rows + [(y_tot, None)]
    assigned, total = {}, None
    for x, y, w in words:
        if not (280 <= x < 360 and y_top + 8 < y < y_tot + 12 and RE_AMOUNT_TOKEN.match(w)):
            continue
        ay, name = min(anchors, key=lambda a: abs(a[0] - y))
        if abs(ay - y) > 10:
            return None   # 어느 행 금액인지 모름
        if name is None:
            if total is not None:
                return None
            total = _to_amount(w)
        else:
            if name in assigned:
                return None
            assigned[name] = _to_amount(w)
    if total is None or any(name not in assigned for _, name in label_rows):
        return None
    if sum(assigned.values()) != total:
        return None   # 검산 불일치 — 확정하지 않는다
    items = [{"name": n, "amount": a} for n, a in assigned.items() if a > 0]

    def amount_right_of(label, x_from=250, x_to=360):
        ys = [y for x, y, w in words if w.startswith(label) and x < 60]
        if len(ys) != 1:
            return None
        vals = [w for x, y, w in words
                if abs(y - ys[0]) <= 6 and x_from <= x < x_to and RE_AMOUNT_TOKEN.match(w)]
        return _to_amount(vals[0]) if len(vals) == 1 else None

    result = {
        'doc_type': title,
        'company_name': company,
        'identifier': ident.upper(),
        'id_type': 'BL',
        'total_amount': total,           # 비용합계 (정산서·청구서 공통 정의)
        'product_name': '',
        'supplier_name': '해도관세사',
        'supplier_business_no': HAEDO_BUSINESS_NO,
        'buyer_business_no': buyer,
        'approval_no': 'Unknown',
        'haedo_issued': True,
        'parsed_by': 'form_parser',
    }
    if title == "자금청구서":
        claim = amount_right_of("청구금액")
        if claim is None:
            return None
        result['total_amount'] = claim
        result['billing_items'] = items
    else:
        result['merge_info'] = {'expense_items': items}
        result['billing_items'] = []
        deposit = amount_right_of("입금금액")
        if deposit is not None:
            result['deposit_amount'] = deposit
    return result


def parse_standard_form(fp):
    """1페이지 텍스트 레이어로 표준 서식 확정 파싱. 실패/비대상이면 None."""
    try:
        text = _first_page_text(fp)
    except Exception:
        return None
    if not text or len(text.strip()) < 50:
        return None  # 스캔본 등 텍스트 없음 → AI 경로
    try:
        parsed = _parse_notice(text) or _parse_import_tax_invoice(text)
        if parsed:
            return parsed
        if any(t in text for t in HAEDO_FORM_TITLES):
            return _parse_haedo_form(_first_page_words(fp))
        return None
    except Exception:
        return None


# ── 신고서 / 신고필증 오분류 보완 ──
# 판별 주체는 AI 다. 이 모듈은 AI 가 '신고필증'으로 읽은 결과가 **명백히** 틀린
# 경우에만 뒤집는 보완 레이어이며, 확신이 서지 않으면 아무것도 하지 않는다.
#
# 실측 근거 (E:\수입신고·E:\수출신고 아카이브 4,450건 개봉):
#   신고필증  : "* 본 신고필증은 전자문서(PDF파일)로 발급된 신고필증입니다" +
#               "시점확인필" + 하단 "발 행 번 호" (셋 중 최소 하나는 반드시 존재)
#   신고서    : 위 마커가 하나도 없고 제목이 "수 입 신 고 서"
#   임시용견본: 제목이 "견   본 (수입)", 상·하단 "이 문서는 임시용 견본입니다"

# 신고 서식이 아닌 문서(계산서 본문의 단어 언급 등)에 규칙이 닿지 않게 하는 관문
_DECL_GATE_KWS = ('화물관리번호', '송품장부호', '적재의무기한')
_DECL_EXPORT_KWS = ('송품장부호', '수출대행자', '적재의무기한')
_DECL_SAMPLE_KWS = ('이문서는임시용견본입니다', '견본(수입)', '견본(수출)')
# 신고필증에만 인쇄되는 마커 (수리 후 발급본의 증거)
_DECL_RECEIPT_MARKS = ('발급된신고필증입니다', '시점확인필', '발행번호')
_CERT_TYPES = ('수입신고필증', '수출신고필증', '반송신고필증')

# 화물관리번호 서식 (예: 26ZIMU0112I-7057, 26TW008222I-0005-0001)
# ④B/L(AWB)번호 바로 오른쪽 칸이라 AI 가 한 칸 밀려 집어오는 일이 잦다.
RE_CARGO_MGMT_NO = re.compile(r'^\d{2}[A-Z0-9]{4,10}[IE]-\d{4}(?:-\d{4})?$')


def declaration_evidence(text):
    """신고 서식에서 종류 판별 증거만 수집. 신고 서식이 아니면 None."""
    if not text:
        return None
    t = ''.join(text.split())  # 모든 공백 제거 ("수 입 신 고 서" → "수입신고서")
    if not any(k in t for k in _DECL_GATE_KWS):
        return None

    is_export = any(k in t for k in _DECL_EXPORT_KWS)

    sample_type = None
    if any(k in t for k in _DECL_SAMPLE_KWS):
        if '견본(수입)' in t:
            sample_type = '수입신고서'
        elif '견본(수출)' in t or is_export:
            sample_type = '수출신고서'
        else:
            sample_type = '수입신고서'

    return {
        'is_export': is_export,
        'sample_type': sample_type,
        'title_decl': ('수출신고서' if '수출신고서' in t
                       else ('수입신고서' if '수입신고서' in t else None)),
        'title_cert': next((n for n in _CERT_TYPES if n in t), None),
        'receipt_marks': sum(1 for m in _DECL_RECEIPT_MARKS if m in t),
    }


def correct_misread_declaration(ai_doc_type, text):
    """AI 가 신고필증으로 읽은 결과가 명백히 틀렸을 때만 교정값을 반환.

    뒤집는 경우는 아래 둘뿐이다.
      (1) 임시용 견본 표기가 있는데 신고필증이라 한 경우
      (2) 제목이 신고서이고 문서 어디에도 '신고필증' 제목이 없는데 신고필증이라 한 경우
    그 밖에는 None 을 반환해 AI 판정을 그대로 쓴다. 반대 방향(AI 가 신고서라
    한 것을 신고필증으로 올리는 것)은 다루지 않는다.

    [주의] 상단 안내문("본 신고필증은 전자문서…")과 "시점확인필" 문구는 신고서
    출력물에도 그대로 인쇄되는 서식 보일러플레이트다 (실측 신고서 573건 중 246건).
    판정 근거로 쓰면 안 되며, receipt_marks 는 진단·로그용으로만 남긴다.
    """
    if ai_doc_type not in _CERT_TYPES:
        return None
    ev = declaration_evidence(text)
    if not ev:
        return None
    if ev['sample_type']:
        return ev['sample_type'] if ev['sample_type'] != ai_doc_type else None
    if ev['title_decl'] and not ev['title_cert']:
        return ev['title_decl']
    return None


# ── 서식 제목 직독 서류 종류 확정 ──
# 1페이지에 서식 제목이 그대로 인쇄되는 문서는 그 제목을 서류 종류로 쓴다.
# AI 가 실행마다 비슷한 다른 종류(적합성평가확인서 등)로 스냅하는 오분류 차단.
# 근거: 텍스트 레이어가 있으면 그 원문, 스캔본(글자 정보 없음)이면 AI 가 옮긴 인쇄
# 제목(doc_title) — 수입세금계산서 판정 검증과 같은 규칙. 스캔본에서는 근거가 없어
# 전기 서식이 전파 서류 이름(적합성평가확인서)으로 붙던 문제를 막는다.
def title_doc_type(s):
    """문자열에 등록된 서식 제목이 있으면 그 서류 종류, 없으면 None."""
    from .constants import TITLE_DOC_TYPE_KEYS
    t = ''.join((s or '').split())
    for key, std in TITLE_DOC_TYPE_KEYS.items():
        if key in t:
            return std
    return None


def correct_doc_type_by_title(ai_doc_type, text, doc_title=None):
    """등록된 서식 제목이 있으면 그 서류 종류를 반환.
    제목이 없거나 AI 분류가 이미 일치하면 None (AI 판정 유지)."""
    t = ''.join((text or '').split())
    std = title_doc_type(t) if len(t) >= 50 else title_doc_type(doc_title)
    if std and std != (ai_doc_type or ''):
        return std
    return None


# ── 계산서 vs 청구서 판별 · 해도 발행 판별 (v1.1.80) ──
# 제3자(포워더·창고 등) 문서는 전자세금계산서 승인번호 유무로 계산서/청구서를 나눈다.
# 폴더 실측: 정상 계산서는 전부 국세청 승인번호(작성일 8자리+8자리+영숫자 8자리)가
# 있고, 운임 청구내역서(BILLING STATEMENT)는 공급가액·세액 칸이 있어도 승인번호가 없다.
# 수기 세금계산서는 제목으로 예외 인정한다.

# 전자세금계산서 승인번호: 2026071341000061gf6nhcdi / 202607284100000151955819
RE_TAX_INVOICE_APPROVAL = re.compile(r'20\d{14}[0-9a-zA-Z]{8}')

# 청구서 계열 제목 (공백 제거·소문자 비교)
BILL_TITLE_KEYWORDS = [
    "청구서", "청구내역서", "운임내역서", "거래명세서", "거래명세표",
    "billingstatement", "freightinvoice", "invoice", "debitnote", "arrivalnotice",
]

# 영수증 급 제목 (공백 제거·소문자 비교) — 계산서 대체 서류. 영수증에는 참조란에
# "INVOICE NO." 같은 글자가 흔히 인쇄되므로, 이 제목이 있으면 청구서로 뒤집지 않는다.
RECEIPT_TITLE_KEYWORDS = [
    "영수증", "입금표", "입금증",
    "officialreceipt", "receivedwiththanks", "receipt",
]

# 청구서로 뒤집지 않는 종류 (세관·해도 양식, 계산서 대체 서류)
_BILL_FIX_EXEMPT = {
    "수입세금계산서", "납부고지서", "자금청구서", "자금정산서",
    "입금표", "영수증", "이체증",
}


def has_tax_invoice_approval(text):
    """1페이지 텍스트에 전자세금계산서 승인번호가 있는지."""
    if not text:
        return False
    t = ''.join(text.split())
    return bool(RE_TAX_INVOICE_APPROVAL.search(t))


def is_tax_invoice_text(text):
    """계산서(세금계산서) 문서인지 — 승인번호가 있거나, 제목 영역에 '세금계산서'가 인쇄됨."""
    if not text:
        return False
    if has_tax_invoice_approval(text):
        return True
    head = ''.join(text.split())[:200]
    return "세금계산서" in head


def has_bill_title(text):
    """청구서 계열 제목(청구서·청구내역서·BILLING STATEMENT·INVOICE·A/N 등)이 있는지."""
    if not text:
        return False
    t = ''.join(text.split()).lower()
    return any(k in t for k in BILL_TITLE_KEYWORDS)


def has_receipt_title(text):
    """영수증 급 제목(영수증·입금표·RECEIPT·OFFICIAL RECEIPT 등)이 있는지."""
    if not text:
        return False
    t = ''.join(text.split()).lower()
    return any(k in t for k in RECEIPT_TITLE_KEYWORDS)


def correct_bill_vs_invoice(ai_doc_type, text):
    """AI 가 청구서를 비용 계산서(항공운임계산서 등)로 분류했을 때 '청구서'로 되돌린다.

    조건: AI 종류가 '…계산서' 이고, 텍스트에 승인번호·세금계산서 제목이 없고,
    영수증 급 제목도 없으며, 청구서 계열 제목이 있을 때만.
    텍스트 레이어가 없는 스캔본은 None (AI 판정 유지).
    """
    dt = (ai_doc_type or '').replace(' ', '')
    if not text or not dt or not dt.endswith("계산서"):
        return None
    if dt in _BILL_FIX_EXEMPT:
        return None
    if is_tax_invoice_text(text):
        return None
    if has_receipt_title(text):
        return None   # 영수증(계산서 대체 서류) — "INVOICE NO." 참조란 때문에 청구서로 오판하지 않음
    if has_bill_title(text):
        return "청구서"
    return None


def correct_generic_receipt(ai_doc_type, text):
    """문서 제목(텍스트 레이어 첫 줄)이 범용 영수증이면 선박운임계산서로 확정한다.

    correct_bill_vs_invoice 의 반대 방향: 선사 OFFICIAL RECEIPT 를 AI 가 '청구서'로
    반환하면 제3자 청구서 → 원본 이름 유지로 멈췄다 (같은 양식인데 한 장만 이름 변경).
    - AI 가 이미 '…계산서' 카테고리를 붙였으면 그 판정을 따른다 (창고 영수증 → 창고료계산서 등)
    - 승인번호·세금계산서 제목이 있으면 손대지 않는다
    - 텍스트 레이어가 없는 스캔본은 None (AI 판정 유지)
    """
    from .constants import GENERIC_RECEIPT_DOC_TYPE, is_generic_receipt_title
    if not text:
        return None
    dt = (ai_doc_type or '').replace(' ', '')
    if dt.endswith("계산서") or (dt in _BILL_FIX_EXEMPT and dt != "영수증"):
        return None
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines or not is_generic_receipt_title(lines[0]):
        return None
    if is_tax_invoice_text(text):
        return None
    return GENERIC_RECEIPT_DOC_TYPE


def detect_haedo_issuer(result, text):
    """문서 발행처가 해도관세사무소인지.

    AI 가 공급자 사업자번호를 읽었으면 그 값만 신뢰하고, 못 읽었을 때만
    텍스트 레이어에서 해도 사업자번호·상호를 찾는다 (자금청구서·자금정산서는
    본문에 168-76-00091 과 '해도관세' 가 인쇄됨).
    """
    from .constants import HAEDO_BUSINESS_NO
    haedo = re.sub(r'\D', '', HAEDO_BUSINESS_NO)
    sup = str((result or {}).get('supplier_business_no') or '')
    sup_digits = re.sub(r'\D', '', sup)
    if len(sup_digits) == 10:
        return sup_digits == haedo
    if not text:
        return False
    t = ''.join(text.split())
    return HAEDO_BUSINESS_NO in t or haedo in t or "해도관세" in t


# ── 수입세금계산서 판정 근거 검증 ──
# 수입세금계산서·수입계산서는 제목에 그 글자가 인쇄된다. 운영 PDF 4,600여 개 중 이 문구는
# 수입세금계산서에만 있었다 (2026-11 전수 확인). AI 가 해도 발행 '전자세금계산서'
# (통관수수료계산서)를 수입세금계산서로 판정하던 오판은 문구가 없는데도 나왔다.
# 근거: 텍스트 레이어가 있으면 그 원문, 스캔본이면 AI 가 옮긴 인쇄 제목(doc_title).
# 보조 근거: 세관 등 국가기관 사업자등록번호는 가운데 두 자리가 83 — 공급자가 비세관이면 모순.
IMPORT_TAX_DOC_TYPES = ('수입세금계산서', '수입계산서')


def has_import_tax_title(s):
    """'수입세금계산서'·'수입계산서' 문구 유무 (자간 공백 무시)."""
    t = ''.join((s or '').split())
    return '수입세금계산서' in t or '수입계산서' in t


def _valid_business_no(digits):
    """사업자등록번호 검증번호(마지막 자리) 일치 여부 — 오독된 번호로 판정을 뒤집지 않게."""
    if len(digits) != 10 or not digits.isdigit():
        return False
    w = (1, 3, 7, 1, 3, 7, 1, 3, 5)
    s = sum(int(digits[i]) * w[i] for i in range(9)) + (int(digits[8]) * 5) // 10
    return (10 - s % 10) % 10 == int(digits[9])


def correct_non_customs_import_tax(result, text=None):
    """수입세금계산서 판정이 근거와 모순되면 바른 종류를 반환, 모순이 없으면 None.

    모순: (1) 텍스트 레이어에 문구가 없음 — 스캔본이면 AI 가 옮긴 인쇄 제목에 문구가 없음
          (2) 공급자 번호가 검증번호까지 맞는 비세관 번호
    근거가 없으면(스캔본 + 제목 미판독, 공급자 번호 미판독·오독) 그 항목은 판단하지 않는다.
    반환 종류: 공급자가 해도관세사무소 → '통관수수료계산서' (관세사무소 발행 계산서),
              그 밖 → 'Unknown' (코드가 정할 근거가 없다 — 호출측이 모델에게 다시 묻는다).
    """
    r = result or {}
    if r.get('doc_type') not in IMPORT_TAX_DOC_TYPES:
        return None
    t = ''.join((text or '').split())
    if len(t) >= 50:
        no_title = not has_import_tax_title(t)
    else:
        title = str(r.get('doc_title') or '').strip()
        no_title = bool(title) and title != 'Unknown' and not has_import_tax_title(title)
    sup = re.sub(r'\D', '', str(r.get('supplier_business_no') or ''))
    non_customs = _valid_business_no(sup) and sup[3:5] != '83'
    if not (no_title or non_customs):
        return None
    from .constants import HAEDO_BUSINESS_NO
    if sup == re.sub(r'\D', '', HAEDO_BUSINESS_NO):
        return '통관수수료계산서'
    return 'Unknown'


# ── 수입신고필증 징수형태·세액 직독 ──
# AI 가 감면 필증에서 '세액' 칸(감면 후 납부세액) 대신 '감면액' 칸을 부가세로
# 읽는 오독이 있어 (감면율 100% → 실제 세액 0 인데 감면액 19,392,130 을 vat 로 반환),
# 텍스트 레이어가 있는 전자발급 필증은 세액 필드를 직독으로 확정한다.
# 찾지 못한 필드는 None 으로 두어 AI 값을 유지한다 (fail-open).

# '63 총세액합계' 라벨 뒤 첫 숫자 (값은 보통 다음 줄 첫 토큰)
RE_TOTAL_TAX = re.compile(r'총\s*세\s*액\s*합\s*계[\s\S]{0,12}?([\d,]+)')


def _leading_amount(line):
    """줄 맨 앞의 금액 토큰만 추출 (예: '0 67 담당자' → 0). 없으면 None."""
    m = re.match(r'([\d,]+)', line.strip())
    return int(m.group(1).replace(',', '')) if m else None


def extract_import_cert_tax(text):
    """수입신고필증 텍스트 레이어에서 징수형태·세액을 직독.

    반환: {'levy_type', 'total_tax', 'customs_duty', 'vat'} (미확인 필드는 None).
    수입신고필증 텍스트가 아니거나 아무 필드도 못 읽으면 None.
    """
    if not text:
        return None
    t_flat = ''.join(text.split())
    if '수입신고필증' not in t_flat or '징수형태' not in t_flat:
        return None

    lines = [ln.strip() for ln in text.split('\n')]
    info = {'levy_type': None, 'total_tax': None, 'customs_duty': None, 'vat': None}

    # 징수형태: 라벨 줄 이후 8줄 안의 단독 2자리 숫자
    # (사이에 B/L·화물관리번호·날짜 값이 끼지만 어느 것도 단독 2자리가 아님)
    for i, ln in enumerate(lines):
        if ''.join(ln.split()) in ('징수형태', '9징수형태'):
            for nxt in lines[i + 1:i + 9]:
                if re.fullmatch(r'\d{2}', nxt):
                    info['levy_type'] = nxt
                    break
            break

    # 62 세액 블록: '관   세' / '부가가치세' 단독 라벨 줄 다음 줄 첫 숫자
    # ('관세법…', '부가가치세과표' 등 다른 등장은 단독 라벨이 아니라 걸리지 않음)
    for i, ln in enumerate(lines[:-1]):
        key = ''.join(ln.split())
        if key == '관세' and info['customs_duty'] is None:
            info['customs_duty'] = _leading_amount(lines[i + 1])
        elif key == '부가가치세' and info['vat'] is None:
            info['vat'] = _leading_amount(lines[i + 1])

    m = RE_TOTAL_TAX.search(text)
    if m:
        info['total_tax'] = int(m.group(1).replace(',', ''))

    if all(v is None for v in info.values()):
        return None
    return info


# ── 신고번호 직독 추출 ──
# 신고번호 서식: 신고인부호(5) - 연도(2) - 일련번호(6) + 검증문자(1)
# 예: 13133-26-002604X, 13133-26-001733M
RE_DECLARATION_NO = re.compile(r'\b(\d{5}-\d{2}-\d{6}[0-9A-Z])\b')

_DECL_NO_MEMO = {}  # {(경로, mtime): 신고번호} — 스캔 주기마다 PDF 재개봉 방지


def extract_declaration_no(fp):
    """신고필증/신고서 1페이지 텍스트 레이어에서 신고번호 추출.

    통관수수료계산서 등 비용 계산서가 BL 대신 신고번호를 괄호 ID 로 달고
    오는 경우가 있어, 카드(그룹)의 보조 ID 로 등록해 편입 근거로 쓴다.
    텍스트 레이어가 없거나(스캔본) 서식이 다르면 "" 반환 (fail-open).
    """
    try:
        key = (fp, os.path.getmtime(fp))
    except OSError:
        return ""
    if key in _DECL_NO_MEMO:
        return _DECL_NO_MEMO[key]
    val = ""
    try:
        text = _first_page_text(fp)
        if text:
            m = RE_DECLARATION_NO.search(text)
            if m:
                val = m.group(1).upper()
    except Exception:
        val = ""
    _DECL_NO_MEMO[key] = val
    return val


_DOC_EVIDENCE_MEMO = {}  # {(경로, mtime): (신고번호 집합, 중량 집합)}
RE_WEIGHT_KG = re.compile(r'([\d,]+(?:\.\d+)?)[ \t]*KGS?\b', re.IGNORECASE)


def extract_doc_evidence(fp):
    """서류 1페이지 글자층에 찍힌 (신고번호 집합, 중량(KG) 목록). 못 읽으면 (set(), []).

    분할 신고 건은 B/L 본체가 같아 B/L 로는 어느 신고분 서류인지 가를 수 없다.
    납부고지서·정산서·수입세금계산서·통관수수료계산서에는 신고번호가 찍혀 있고,
    포워더 서류에는 중량이 찍혀 있다 — 카드 배분의 근거. 중량 목록은 등장 순서
    (신고필증은 첫 값이 총중량)."""
    try:
        key = (fp, os.path.getmtime(fp))
    except OSError:
        return set(), []
    if key in _DOC_EVIDENCE_MEMO:
        return _DOC_EVIDENCE_MEMO[key]
    nos, weights = set(), []
    try:
        text = _first_page_text(fp) or ''
        nos = {m.upper() for m in RE_DECLARATION_NO.findall(text)}
        for m in RE_WEIGHT_KG.findall(text):
            try:
                w = float(m.replace(',', ''))
            except ValueError:
                continue
            if w > 0:
                weights.append(w)
    except Exception:
        nos, weights = set(), []
    _DOC_EVIDENCE_MEMO[key] = (nos, weights)
    return nos, weights


def is_cargo_mgmt_no(value, text):
    """AI 가 B/L 로 집어온 값이 실제로는 ⑤화물관리번호인지 판단.

    서식(연도2자리+선사코드+I/E-숫자)과 문서 원문 등장 여부를 **둘 다** 만족할
    때만 True. 정상 B/L 을 잘못 거부하지 않도록 보수적으로 판단한다.
    """
    if not value or not text:
        return False
    v = value.replace(' ', '').upper()
    if not RE_CARGO_MGMT_NO.match(v):
        return False
    return v in ''.join(text.split()).upper()


# 수출신고필증 ② 수출대행자 상호 (라벨 다음 줄). 실측: 아카이브 표본 400건 중 350건 직독
RE_EXPORT_AGENT = re.compile(r'수\s*출\s*대\s*행\s*자\s*\n?(.*?)\n')
RE_HANGUL = re.compile(r'[가-힣]')


def correct_export_company(ai_company, text):
    """수출·반송필증에서 AI 가 원문에 없는 한글 상호를 지어낸 경우 원문 영문 상호로 교정.

    교정 조건 (셋 다 만족할 때만, 그 외에는 None → AI 값 유지):
    - AI 상호에 한글이 있고, 그 표기가 원문 어디에도 없다
    - 원문 수출대행자 상호를 읽었고, 그 상호에 한글이 전혀 없다 (영문 전용 수출자)
    원문에 한글 상호가 있는 서류(약칭·오타 등)는 건드리지 않는다.
    """
    if not ai_company or not text or not RE_HANGUL.search(ai_company):
        return None
    flat = ''.join(text.split())
    if ''.join(ai_company.split()) in flat:
        return None
    m = RE_EXPORT_AGENT.search(text)
    if not m:
        return None
    agent = m.group(1).strip()
    if not agent or RE_HANGUL.search(agent) or not re.search(r'[A-Za-z]', agent):
        return None
    return cleanup_company_name(agent) or None
