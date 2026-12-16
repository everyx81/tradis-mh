# JARVIS Core - 상수 정의
"""
애플리케이션 전역 상수
"""

# --- Network Constants ---
PORT = 65433

# --- Document Types Constants ---
DOC_TYPE_IMPORT_DECLARATION = "수입신고필증"
DOC_TYPE_PAYMENT_NOTICE = "납부고지서"
DOC_TYPE_IMPORT_TAX_INVOICE = "수입세금계산서"
DOC_TYPE_EXPORT_DECLARATION = "수출신고필증"
DOC_TYPE_RETURN_DECLARATION = "반송신고필증"

# 시스템이 인식하는 표준 서류 목록 (정규화 기준)
STANDARD_DOC_TYPES = {
    "수입신고필증", "수입신고서",
    "수출신고필증", "수출신고서", "반송신고필증",
    "자금정산서", "자금청구서",
    "납부고지서", "수입세금계산서",
    "선박운임계산서", "보세운송료계산서", "운송료계산서",
    "창고료계산서", "통관수수료계산서", "항공운임계산서",
    "적합성평가확인서",      # 전파 — 방송통신기자재등의 적합성평가확인 신청서
    "전기생활용품확인서",    # 전기·생활용품 — 세관장확인물품 확인 신청서
    "이체증",
}

# 서식 제목 → 서류 종류 (공백 제거 후 포함 여부로 판정)
# 제목이 그대로 인쇄되는 서식은 AI 판정과 무관하게 이 이름으로 고정한다.
# 전기·생활용품 건은 서식이 하나라 이름도 하나로 쓴다.
TITLE_DOC_TYPE_KEYS = {
    "전기용품및생활용품세관장확인물품": "전기생활용품확인서",
}

# BL과 무관한 독립 문서 유형 (별도 카드로 관리)
INDEPENDENT_DOC_TYPES = {"이체증"}

# 카드 우클릭 "서류 종류 변경" 메뉴에 표시되는 교정 후보 (표시 순서 유지)
# AI 오분류를 사용자가 수동으로 바로잡을 때 사용
DOC_TYPE_CORRECTION_CHOICES = [
    "수입신고필증", "수출신고필증", "반송신고필증",
    # 수리 전 단계(임시용 견본 포함) — AI 가 필증으로 잘못 읽었을 때 되돌릴 수단
    "수입신고서", "수출신고서",
    "자금정산서", "자금청구서",
    "납부고지서", "수입세금계산서",
    "통관수수료계산서", "선박운임계산서", "항공운임계산서",
    "운송료계산서", "보세운송료계산서", "창고료계산서",
    "정밀검사실험비용계산서", "적합성평가확인서", "전기생활용품확인서",
]


# 정산과 무관하지만 BL 번호가 기재되어 병합 후보에 잘못 걸리는 운송 부속 서류
# (수입화물 운송의뢰 및 화물인도 확인서 등)
MERGE_EXCLUDE_KEYWORDS = [
    "운송의뢰",
    "화물인도",
    "인도확인",
    "인도지시",  # D/O (Delivery Order)
]


def is_merge_excluded_file(filename: str) -> bool:
    """정산명세서 병합에 절대 포함하면 안 되는 서류인지 파일명으로 판별.

    - 이체증: 지불 증빙일 뿐 정산 구성 서류가 아님
    - 신고서(수입/수출/반송 — '신고필증' 아님): 수리 전 견본 단계 문서
    - 청구서(자금청구서 등 — '계산서' 아님): 정산서와 별개의 청구 문서
    - 운송의뢰서·화물인도확인서 등: BL이 적혀 있어도 정산 구성 서류가 아님
    자동 매칭 후보와 매핑 드롭다운 양쪽에서 이 함수로 걸러낸다.
    """
    if not filename:
        return False
    name = filename.replace(" ", "")
    if "이체증" in name:
        return True
    if "신고서" in name and "신고필증" not in name:
        return True
    if "청구서" in name and "계산서" not in name:
        return True
    if any(kw in name for kw in MERGE_EXCLUDE_KEYWORDS):
        return True
    return False

# 앵커 문서 — BL/Invoice 번호가 문서에 공식 기재되는 통관 절차 문서.
# 이 문서들의 괄호 ID만 그룹(카드) 생성 근거로 신뢰한다.
# 비용 계산서류의 ID는 검사기관 접수번호·주문번호 등이 들어올 수 있으므로
# 앵커 그룹과 일치할 때만 편입하고, 불일치 시 회사명+금액 매칭으로 재배정한다.
ANCHOR_DOC_TYPES = {
    "수입신고필증", "수출신고필증", "반송신고필증",
    "수입신고서", "수출신고서",
    "자금정산서", "정산서", "자금청구서",
    "납부고지서", "수입세금계산서",
}

# 변형 표기 → 표준 이름 매핑 (새 변형 발견 시 여기에 추가)
DOC_TYPE_ALIAS = {
    "수입계산서": "수입세금계산서",
    "반송수출신고필증": "반송신고필증",
    "견본 (수입)": "수입신고서",
    "견본(수입)": "수입신고서",
    "견본 (수출)": "수출신고서",
    "견본(수출)": "수출신고서",
    "자금정산내역서": "자금정산서",
    # 관세 납부서 양식에는 "납부고지서" 대신 "납부영수증서[납부자용]"이 인쇄되어 있어
    # AI가 실행마다 두 이름을 오가며 반환함 → 납부고지서로 고정
    "납부영수증서": "납부고지서",
    "납부영수증": "납부고지서",
}

# 범용 영수증 제목 → 선박운임계산서 (공백 제거·영문 소문자 정확 일치)
# 선사 OFFICIAL RECEIPT·영수증은 운임 계산서를 대체하는 서류인데, AI 가 실행마다
# '선박운임계산서' / 제목 그대로('Official Receipt', '영수증') / '청구서' 를 오가며 반환해
# 같은 양식이 서로 다른 이름이 되거나 원본 이름으로 남았다 → 선박운임계산서로 고정.
# 항공 건은 freight_mode 가 같은 B/L 의 증거로 항공운임계산서로 보정한다.
# '보세화물화재보험료영수증'처럼 내용이 붙은 제목은 대상 아님 (정확 일치만).
GENERIC_RECEIPT_TITLES = {"영수증", "officialreceipt", "receipt"}
GENERIC_RECEIPT_DOC_TYPE = "선박운임계산서"


def is_generic_receipt_title(title: str) -> bool:
    """제목·종류 문자열이 범용 영수증 제목인지 (끝 괄호 부가설명은 무시)."""
    if not title:
        return False
    import re as _re
    t = _re.sub(r'\s*[\(\[（][^)\]）]*[\)\]）]\s*$', '', str(title).strip())
    return ''.join(t.split()).lower() in GENERIC_RECEIPT_TITLES

# 통관수수료계산서에 포함되는 수수료/비용 항목 목록
# 이 항목들은 모두 "통관수수료계산서" 1장에 포함됨
FEE_INVOICE_ITEMS = {
    "HANDLING CHARGE", "HANDLINGCHARGE",
    "통관수수료",
    "식품검역수수료",
    "동물검역수수료",
    "동물검역제외수수료",
    "식물검역수수료",
    "폐기 수수료", "폐기수수료",
    "요건수수료",  # 요건수수료(생활), (전파), (전기), (목재) 등 포함
    "요건면제수수료",
    "선사선적 핸들링", "선사선적핸들링",
    "검사비지원수수료",
    "CITES 발행", "CITES발행",
    "원산지증명서발행",
    "사후FTA수수료",
    "통관고유부호 수수료", "통관고유부호수수료",
    "CO발행수수료",
    "식품검역",  # 식품검역(컨설팅) 등 포함
    "BL분할수수료",
    "취하수수료",
    "검사수수료",
    "요건대행수수료",
    "배차핸들링 비용", "배차핸들링비용",
    "개청비",
    "구매확인서 수수료", "구매확인서수수료",
    "환급수수료",
    "분증수수료",
    "기납증수수료",
    "갈음수수료",
    "반입수수료",
    "반출수수료",
    "확정가격신고 수수", "확정가격신고수수",
    "신고전물품확인수수료",
}

# 비용 항목 동의어 사전
# 정산서의 비용 항목명과 실제 파일명이 다를 때 매칭에 사용
EXPENSE_SYNONYMS = {
    # ── 운송 ──
    "항공운임": ["항공운임계산서", "항공료", "AIR FREIGHT", "A/F"],
    "선박운임": ["선박운임계산서", "해상운임", "해운임", "OCEAN FREIGHT", "O/F", "SEA FREIGHT", "DRAYAGE"],
    "보세운송료": ["보세운송료계산서", "보세운송", "보세운송비", "BONDED TRUCKING"],
    "운송료": ["운송료계산서", "내륙운송", "내륙운임", "셔틀비", "배차료", "컨테이너운송", "TRUCKING"],

    # ── 창고/항만 ──
    "창고료": ["창고료계산서", "보관료", "STORAGE", "CFS"],
    "보험료": ["보험료계산서", "보험료", "보험", "적하보험", "INSURANCE"],
    "창고보수작업료": ["보수작업료", "보수작업"],
    "CY 작업료": ["CY작업료", "CY작업", "CY CHARGE", "CONTAINER YARD"],
    "DEMURRAGE": ["체선료", "DEMURRAGE"],
    "Overstorage": ["OVERSTORAGE", "초과보관료", "초과보관"],

    # ── 부가 서비스 ──
    "라벨제작비용": ["라벨비", "라벨제작", "라벨비용"],
    "X-RAY검사비": ["X-RAY", "X-RAY검사", "검색비", "엑스레이"],
    "폐기 비용": ["폐기비용", "폐기비", "폐기"],
    "정밀검사실험비용": ["정밀검사", "실험비용", "실험비", "검사수수료", "분석수수료", "정밀검사실험비용계산서", "시험성적서", "시험수수료"],
}

# 요건 증빙서류 ↔ 수수료 항목 매칭 키워드
# 미분류 파일의 doc_type/파일명에 키워드가 포함되면 요건 증빙서류로 인식
REQUIREMENT_DOC_KEYWORDS = [
    "식물검역",
    "식품검역",
    "동물검역",
    "적합성평가",
    "CITES",
    "전기용품",
    "전기생활용품",
    "전기인증",
    "전파인증",
    "적합등록",
    "안전확인",
    "KC인증",
    "수입신고확인증",
    "검역증",
]

# ── 요건 체크 등급형 매핑 (v1.1.38) ──
# 등급1: 정산서 수수료가 종류를 특정하는 경우 → 종류별 체크 항목 생성
#   {수수료 키워드: {'label': 체크 항목명, 'kws': [서류 파일명/doc_type 매칭 키워드]}}
REQUIREMENT_FEE_SPECIFIC = {
    "식물검역": {"label": "식물검역증명서", "kws": ["식물검역"]},
    "식품검역": {"label": "식품검역서류", "kws": ["식품검역", "수입신고확인증"]},
    "동물검역": {"label": "동물검역증명서", "kws": ["동물검역"]},
    "CITES": {"label": "CITES 허가서", "kws": ["CITES"]},
    "전파": {"label": "전파인증 서류", "kws": ["전파인증", "적합성평가", "적합등록"]},
    # 전기 요건 증빙 = 세관장확인 신청서("전기용품..." 제목). 적합성평가확인서는
    # 전파인증 서류로, 무료 처리 건에서 전기 슬롯을 잘못 차지하지 않게 제외.
    "전기": {"label": "전기인증 서류", "kws": ["전기용품", "전기생활용품", "전기인증", "안전확인"]},
    "생활": {"label": "생활용품 요건서류", "kws": ["생활용품", "안전확인"]},
    "목재": {"label": "목재 요건서류", "kws": ["목재"]},
    "적합성평가": {"label": "적합성평가확인서", "kws": ["적합성평가", "적합등록"]},
}

# 등급2: 종류 미상 묶음 수수료 → "요건서류 1건 이상" 통합 체크
# (요건면제수수료는 서류가 없는 게 정상이므로 제외)
REQUIREMENT_FEE_GENERIC = [
    "요건수수료",
    "요건대행",
    "검역수수료",
]

# 고정 슬롯 문서 키 (정산서 병합 시 순서 고정되는 문서 유형)
FIXED_SLOT_KEYS = [
    "자금정산서", "정산서",
    "수입신고필증", "수출신고필증", "반송신고필증",
    "납부고지서",
    "수입세금계산서",
]

# ── 징수형태별 해당없음 서류 (v1.1.88 단일 판정원) ──
# 관세법 제40조·시행령 제37조: 징수금액 1만원 미만은 징수하지 않음 → 납부고지서 미발행
MIN_LEVY_AMOUNT = 10_000


def levy_not_applicable(levy_type, total_tax) -> set:
    """수입신고필증의 징수형태·총세액으로 '해당없음' 서류 이름 집합을 반환.

    - 11 자진신고납부: 세액 1만원 미만이면 납부고지서 불필요
    - 14 수시부과: 수입세금계산서 불필요, 세액 1만원 미만이면 납부고지서도 불필요
    - 43 사후납부: 수입세금계산서·납부고지서 모두 불필요
    - 그 외/미상: 모두 필요 (보수적)
    total_tax 가 None 이면 세액 미상 → 고지 있는 것으로 본다.
    """
    lt = str(levy_type or "").strip()
    taxed = total_tax is None or total_tax >= MIN_LEVY_AMOUNT
    na = set()
    if lt in ("14", "43"):
        na.add(DOC_TYPE_IMPORT_TAX_INVOICE)
    if lt == "43" or (lt in ("11", "14") and not taxed):
        na.add(DOC_TYPE_PAYMENT_NOTICE)
    return na


# 월납업체 매출 수수료 키워드 — 월납업체 카드에서 이 비용 항목들은 해당없음
MONTHLY_FEE_KEYWORDS = [
    "통관수수료", "검역수수료", "식품검역", "식물검역", "동물검역",
    "요건대행수수료", "요건수수료", "요건면제수수료",
    "폐기수수료", "폐기 수수료",
    "취하수수료", "검사수수료", "갈음수수료",
    "원산지증명서", "CITES", "통관고유부호",
    "환급수수료", "분증수수료", "기납증수수료",
    "반입수수료", "반출수수료", "신고전물품확인수수료",
    "선사선적 핸들링", "선사선적핸들링",
    "BL분할수수료", "개청비",
    "구매확인서 수수료", "구매확인서수수료",
    "검사비지원수수료",
    "배차핸들링", "배차 핸들링",
    "HANDLING",
]


def is_monthly_fee_item(name: str) -> bool:
    """비용 항목명이 월납업체 매출 수수료인지 (공백 무시 양방향 포함)."""
    if not name:
        return False
    n = name.replace(" ", "")
    for kw in MONTHLY_FEE_KEYWORDS:
        k = kw.replace(" ", "")
        if k in n or n in k:
            return True
    return False


# 자동 이름 변경 제외 키워드
# 파일명에 이 키워드 중 하나라도 포함되면 AI 이름 변경을 건너뜀.
# 사용자가 수동으로 이름을 지정한 파일을 보호하는 용도.
# 나중에 필요한 키워드를 이 리스트에 추가하면 된다.
RENAME_SKIP_KEYWORDS = [
    "월별납부",
]

# ── 자동 이름 변경 대상 서류 (v1.1.74 → v1.1.81 원칙 재정립) ──
# is_rename_target() 을 통과하는 서류만 정식 이름(회사(BL)종류.pdf) 또는
# 미분류_ 대기 이름을 부여한다. 그 밖의 모든 서류(인보이스·패킹리스트·선하증권·
# 원산지증명서·위임장·계약서·견적서 등)와 종류를 판독 못 한 서류(Unknown)는
# 원본 파일명을 그대로 둔다.
#
# 판정 원칙 — "정산서를 구성하는 서류의 급(級)" 만 닫힌 집합으로 정한다.
#  1) 표준 서류 / 교정 후보 목록: 정확히 일치
#  2) 서류 급: 제목의 **마지막 단어**(끝맺음)가 아래 급에 속할 때만
#     계산서 / 영수증·입금표(계산서 대체) / 이체증 / 신고필증·신고서 / 고지서 /
#     정산서·청구서(해도 발행 게이트는 file_processor 에서 별도 적용)
#  3) 요건 서류: 정산서 수수료 항목과 짝이 되는 범주 키워드(REQUIREMENT_DOC_KEYWORDS)
#  4) 운송 부속 서류: 화물인도확인서·운송의뢰서(MERGE_EXCLUDE_KEYWORDS)
# "증명서·확인서·신청서·명세서" 같은 포괄어 '포함' 판정은 쓰지 않는다 — 세상의 모든
# 증명서/신청서가 대상이 되어 사례마다 예외를 코딩해야 하는 구조였음(v1.1.74~80).
# 새 급을 정산에 포함시키기로 결정했을 때만 아래 목록을 늘린다.
RENAME_CLASS_SUFFIXES = (
    "계산서",
    "영수증", "입금표", "입금증", "receipt",
    "이체증",
    "신고필증", "신고서",
    "고지서",
    "정산서", "청구서",
)

# (하위 호환) 과거 키워드 목록 이름을 참조하는 코드가 있어도 깨지지 않게 유지
RENAME_TARGET_KEYWORDS = list(RENAME_CLASS_SUFFIXES)


def is_rename_target(doc_type: str) -> bool:
    """AI 가 판독한 서류 종류가 자동 이름 변경 대상인지 판정 (닫힌 집합).

    - Unknown / 빈 값: 대상 아님 (원본 이름 유지)
    - 표준 서류 / 교정 후보 목록: 대상
    - 제목 끝맺음이 RENAME_CLASS_SUFFIXES 의 급이면 대상 (공백·괄호 제거, 영문 대소문자 무시)
    - 요건 서류 범주 키워드(식물검역·적합성평가 등), 운송 부속 서류 키워드(화물인도 등): 대상
    - 그 외 전부: 대상 아님
    """
    if not doc_type or doc_type == "Unknown":
        return False
    if doc_type in STANDARD_DOC_TYPES or doc_type in DOC_TYPE_CORRECTION_CHOICES:
        return True
    import re as _re
    # 공백·괄호 제거 후 비교 ("물품폐기승인(신청)서" → "물품폐기승인신청서")
    name = _re.sub(r'[\s()（）\[\]]', '', str(doc_type))
    if name in STANDARD_DOC_TYPES or name in DOC_TYPE_CORRECTION_CHOICES:
        return True
    low = name.lower()
    if low.endswith(tuple(s.lower() for s in RENAME_CLASS_SUFFIXES)):
        return True
    if any(k in name for k in REQUIREMENT_DOC_KEYWORDS):
        return True
    if any(k in name for k in MERGE_EXCLUDE_KEYWORDS):
        return True
    return False


# ── 발행처 검사 (v1.1.80) ──
# 청구서·내역서·명세서·정산서 계열은 해도관세사무소가 발행한 것만 이름을 바꾼다.
# 포워더·창고 등 제3자가 보낸 청구서/BILLING STATEMENT/INVOICE/ARRIVAL NOTICE 는
# 계산서(전자세금계산서)가 아니므로 원본 파일명을 유지한다.
# 세금계산서·계산서(비용 계산서류)·입금표·영수증(계산서 대체 서류)·화물인도확인서
# (운송 서류)는 이 검사 대상이 아니다.
HAEDO_BUSINESS_NO = "168-76-00091"

# 발행처 검사가 필요한 서류 종류 키워드 (공백 제거·영문 소문자 비교)
ISSUER_GATED_KEYWORDS = [
    "청구서", "청구내역서", "내역서", "명세서", "명세표", "정산서",
    "invoice", "billing", "debit note", "debitnote", "arrival notice", "arrivalnotice",
]

# 해도 양식이라 발행처 검사 없이 통과시키는 종류
HAEDO_FORM_DOC_TYPES = {"자금청구서", "자금정산서"}


def needs_haedo_issuer(doc_type: str) -> bool:
    """서류 종류가 '해도 발행일 때만 이름 변경' 검사 대상인지 판정.

    - 자금청구서·자금정산서: 해도 양식 → 검사 불필요 (False)
    - '계산서'가 들어간 종류(수입세금계산서·선박운임계산서 등): 검사 불필요 (False)
    - 청구서/내역서/명세서/정산서/INVOICE/BILLING/DEBIT NOTE/ARRIVAL NOTICE 계열: True
    """
    if not doc_type or doc_type == "Unknown":
        return False
    import re as _re
    name = _re.sub(r'[\s()（）\[\]]', '', str(doc_type))
    if name in HAEDO_FORM_DOC_TYPES:
        return False
    if "계산서" in name:
        return False
    low = name.lower()
    return any(k.replace(" ", "") in low for k in ISSUER_GATED_KEYWORDS)
