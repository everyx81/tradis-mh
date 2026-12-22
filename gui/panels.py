# JARVIS GUI 패널 모듈
"""
패널 모듈:
- FileManagerWidget: 파일 관리 및 검색
"""
import os
import sys
import shutil
import threading
import subprocess
import json
from PyQt6.QtWidgets import *
from PyQt6.QtCore import *
from PyQt6.QtGui import *

from .widgets import (DropListWidget, DraggableSearchResultList,
                      DraggableTreeView, NeonButton, get_unique_filename, TargetListWidget)
from .styles import TARGET_LIST_STYLESHEET
from .claude_theme import C as CT
from core.config import get_config_path
from .dialogs import JarvisMessageBox
from .report_panel import ReportPanel

class FileManagerWidget(QWidget):
    # Signal for thread-safe UI refresh after export/import
    search_result_signal = pyqtSignal(list)  # Everything 검색 결과 전달용 시그널
    search_error_signal = pyqtSignal(str)    # 검색 오류 (스레드 → 메인, singleShot 람다는 실행 안 됨)
    quick_export_complete_signal = pyqtSignal(int, list, list, list, list, list)  # (count, duplicates, moved_folders, moved_dst_paths, failed, renamed)
    tab_changed_signal = pyqtSignal(int, str)  # (탭 인덱스, 탭 이름) - 메인 콘텐츠 전환용
    
    # ReadyKorea 자동화 버튼 시그널
    rk_auto_input_clicked = pyqtSignal()  # 자동 입력 버튼 클릭
    rk_test_clicked = pyqtSignal()  # 테스트 버튼 클릭
    send_mail_clicked = pyqtSignal()  # 메일 발송 버튼 클릭
    start_monitoring_clicked = pyqtSignal()  # 모니터링 시작 버튼 클릭
    stop_monitoring_clicked = pyqtSignal()  # 모니터링 중지 버튼 클릭
    item_deleted = pyqtSignal()  # 항목 삭제 시그널
    admin_unlocked = pyqtSignal()  # 관리자 잠금 해제 시그널
    settings_changed = pyqtSignal()  # 설정 변경 즉시 저장 요청
    decl_rules_changed = pyqtSignal()  # 업체별 필증 이름 규칙 변경 → 작업 폴더 즉시 적용
    startup_guide_requested = pyqtSignal()  # 시작 가이드 재표시 요청
    _mail_search_done = pyqtSignal(str, str, str, object, str)  # company, bl_id, file_path, threads, my_email

    def __init__(self, parent=None, path_callback=None, archiver=None, license_tier="standard"):
        super().__init__(parent)
        self.license_tier = license_tier
        self.path_callback = path_callback
        self.archiver = archiver
        self.target_subfolders = []
        self.move_list_t1 = []
        self.browser_home_path = ""  # 홈 폴더 경로
        # 디렉토리 인덱스 (백그라운드 사전 구축)
        self._dir_index = {}       # root -> company_map
        self._dir_index_ready = {}  # root -> bool
        self._dir_index_lock = threading.Lock()
        
        # Signal 연결: 백그라운드 쓰레드에서 emit되면 메인 쓰레드에서 슬롯 실행
        self.search_result_signal.connect(self._display_search_results)
        self.search_error_signal.connect(self._search_error)
        self.quick_export_complete_signal.connect(self._on_quick_export_complete)
        self._mail_search_done.connect(self._show_mail_thread_dialog)

        self.init_ui()
        QTimer.singleShot(0, self.refresh_targets)
        self.load_config()

    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        
        self.tabs = QTabWidget()
        
        # TAB 1: Internal (Claude Design warm dark section cards)
        tab1 = QWidget()
        tab1.setStyleSheet("background-color: transparent;")
        t1_layout = QHBoxLayout(tab1)
        t1_layout.setContentsMargins(0, 0, 0, 0)
        t1_layout.setSpacing(5)

        # === 좌측 영역: 섹션 카드 2개 + 하단 버튼 ===
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(14, 14, 14, 14)
        left_layout.setSpacing(14)

        _CARD_CSS = f"""
            QFrame#SectionCard {{
                background-color: {CT['bg_2']};
                border: 1px solid {CT['border_soft']};
                border-radius: 12px;
            }}
        """
        _NUM_CSS = f"""
            QLabel#SectionNum {{
                color: {CT['fg_1']};
                background-color: {CT['bg_3']};
                border-radius: 9px;
                font-family: 'JetBrains Mono','Consolas',monospace;
                font-size: 8.5pt;
                font-weight: 600;
            }}
        """
        _SECTION_TITLE_CSS = (
            f"color: {CT['fg_2']}; font-size: 9pt; font-weight: 700; "
            f"letter-spacing: 1.5px; background: transparent; border: none;"
        )
        _SECTION_COUNT_CSS = (
            f"color: {CT['fg_3']}; font-family: 'JetBrains Mono','Consolas',monospace; "
            f"font-size: 9pt; background: transparent; border: none;"
        )

        # ============================================================
        # 1) TARGET FOLDERS 섹션 카드
        # ============================================================
        card1 = QFrame()
        card1.setObjectName("SectionCard")
        card1.setStyleSheet(_CARD_CSS + _NUM_CSS)
        card1_layout = QVBoxLayout(card1)
        card1_layout.setContentsMargins(14, 12, 14, 12)
        card1_layout.setSpacing(10)

        c1_header = QHBoxLayout()
        c1_header.setSpacing(8)

        _num1 = QLabel("1")
        _num1.setObjectName("SectionNum")
        _num1.setFixedSize(18, 18)
        _num1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        c1_header.addWidget(_num1)

        self.lbl_target_title = QLabel("TARGET FOLDERS")
        self.lbl_target_title.setStyleSheet(_SECTION_TITLE_CSS)
        c1_header.addWidget(self.lbl_target_title)
        c1_header.addStretch()

        self.lbl_target_count = QLabel("0 개")
        self.lbl_target_count.setStyleSheet(_SECTION_COUNT_CSS)
        c1_header.addWidget(self.lbl_target_count)

        from .claude_icons import pixmap as _icpx
        from PyQt6.QtCore import QSize as _QSize
        from PyQt6.QtGui import QIcon as _QIcon
        self.btn_refresh_target = QPushButton()
        self.btn_refresh_target.setIcon(_QIcon(_icpx("Refresh", size=13, color=CT['fg_2'])))
        self.btn_refresh_target.setIconSize(_QSize(13, 13))
        self.btn_refresh_target.setFixedSize(26, 22)
        self.btn_refresh_target.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_target.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 6px;
            }}
            QPushButton:hover {{
                background-color: {CT['bg_3']};
            }}
        """)
        self.btn_refresh_target.clicked.connect(self.refresh_targets)
        c1_header.addWidget(self.btn_refresh_target)
        card1_layout.addLayout(c1_header)

        self.list_target = TargetListWidget()
        self.list_target.delete_requested.connect(self._delete_target_folder)
        self.list_target.rename_requested.connect(self._rename_target_folder)
        self.list_target.setMaximumHeight(150)
        self.list_target.setStyleSheet(TARGET_LIST_STYLESHEET)
        self.list_target.itemClicked.connect(self._on_target_folder_clicked)
        self.list_target.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_target.customContextMenuRequested.connect(self._show_target_folder_context_menu)
        card1_layout.addWidget(self.list_target)

        left_layout.addWidget(card1)

        # ============================================================
        # 2) ADD FOLDERS 섹션 카드 (드롭존)
        # ============================================================
        card2 = QFrame()
        card2.setObjectName("SectionCard")
        card2.setStyleSheet(_CARD_CSS + _NUM_CSS)
        card2_layout = QVBoxLayout(card2)
        card2_layout.setContentsMargins(14, 12, 14, 12)
        card2_layout.setSpacing(10)

        c2_header = QHBoxLayout()
        c2_header.setSpacing(8)

        _num2 = QLabel("2")
        _num2.setObjectName("SectionNum")
        _num2.setFixedSize(18, 18)
        _num2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        c2_header.addWidget(_num2)

        _lbl_add = QLabel("ADD FOLDERS")
        _lbl_add.setStyleSheet(_SECTION_TITLE_CSS)
        c2_header.addWidget(_lbl_add)
        c2_header.addStretch()

        _lbl_dnd = QLabel("drag & drop")
        _lbl_dnd.setStyleSheet(_SECTION_COUNT_CSS)
        c2_header.addWidget(_lbl_dnd)
        card2_layout.addLayout(c2_header)

        self.list_widget = DropListWidget()
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_widget._restore_style()
        self.list_widget.items_dropped.connect(self._on_items_dropped)
        self.list_widget.refresh_needed.connect(lambda: self._load_folder_contents(self.list_widget.current_folder) if self.list_widget.current_folder else None)
        self.list_widget.mail_send_requested.connect(self._on_mail_send_requested)
        self.list_widget.mail_preconnect_requested.connect(self._preconnect_imap)

        # 드롭존 빈 상태 오버레이 (warm dark)
        self.drop_overlay = QWidget(self.list_widget.viewport())
        self.drop_overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.drop_overlay.setStyleSheet("background: transparent;")
        ov_layout = QVBoxLayout(self.drop_overlay)
        ov_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_layout.setSpacing(10)

        # Claude Design empty-drop: bg_3 rounded square + ArrowDown icon + 힌트 텍스트
        from .claude_icons import pixmap as _icpx_drop
        _icon_wrap = QLabel()
        _icon_wrap.setFixedSize(40, 40)
        _icon_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        _icon_wrap.setStyleSheet(f"""
            background-color: {CT['bg_3']};
            border-radius: 10px;
            border: none;
        """)
        _icon_wrap.setPixmap(_icpx_drop("ArrowDown", size=20, color=CT['fg_2']))
        ov_layout.addWidget(_icon_wrap, alignment=Qt.AlignmentFlag.AlignCenter)

        _lbl_empty = QLabel("폴더를 여기로 드래그하세요")
        _lbl_empty.setStyleSheet(f"color: {CT['fg_3']}; font-size: 9.5pt; background: transparent; border: none;")
        _lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ov_layout.addWidget(_lbl_empty)

        orig_resize = self.list_widget.resizeEvent
        def _on_list_resize(ev):
            orig_resize(ev)
            vp = self.list_widget.viewport()
            self.drop_overlay.setGeometry(0, 0, vp.width(), vp.height())
        self.list_widget.resizeEvent = _on_list_resize

        _empty_style = f"""
            QListWidget {{
                background: transparent;
                color: {CT['fg_0']};
                border: 1.5px dashed {CT['border']};
                border-radius: 10px;
                padding: 8px;
                outline: 0;
                font-size: 10pt;
            }}
            QListWidget::item {{
                padding: 7px 10px;
                border-radius: 6px;
                color: {CT['fg_0']};
            }}
            QListWidget::item:hover {{
                background: {CT['bg_3']};
                color: {CT['fg_0']};
            }}
            QListWidget::item:selected {{
                background: {CT['accent_bg']};
                color: {CT['fg_0']};
                border: 1px solid {CT['accent_border']};
            }}
        """
        _filled_style = f"""
            QListWidget {{
                background: transparent;
                color: {CT['fg_0']};
                border: 1px solid {CT['border_soft']};
                border-radius: 10px;
                padding: 4px;
                outline: 0;
                font-size: 10pt;
            }}
            QListWidget::item {{
                padding: 7px 10px;
                border-radius: 6px;
                color: {CT['fg_0']};
            }}
            QListWidget::item:hover {{
                background: {CT['bg_3']};
                color: {CT['fg_0']};
            }}
            QListWidget::item:selected {{
                background: {CT['accent_bg']};
                color: {CT['fg_0']};
                border: 1px solid {CT['accent_border']};
            }}
        """

        def _update_overlay_visibility():
            try:
                is_empty = self.list_widget.count() == 0
            except RuntimeError:
                return  # 종료 중 모델 리셋 신호가 위젯 삭제 뒤에 도착 (v1.1.77)
            self.drop_overlay.setVisible(is_empty)
            self.list_widget.setStyleSheet(_empty_style if is_empty else _filled_style)
        self.list_widget.model().rowsInserted.connect(lambda *_: _update_overlay_visibility())
        self.list_widget.model().rowsRemoved.connect(lambda *_: _update_overlay_visibility())
        self.list_widget.model().modelReset.connect(_update_overlay_visibility)
        QTimer.singleShot(0, _update_overlay_visibility)

        card2_layout.addWidget(self.list_widget, stretch=1)
        left_layout.addWidget(card2, stretch=1)

        # ============================================================
        # 3) 하단 버튼 바 (수입 / 수출 / 검색) — min-btn 스타일
        # ============================================================
        btn_wrap = QFrame()
        btn_wrap.setStyleSheet(f"""
            QFrame {{
                background-color: transparent;
                border: none;
                border-top: 1px solid {CT['border_soft']};
            }}
        """)
        btn_layout = QHBoxLayout(btn_wrap)
        btn_layout.setContentsMargins(0, 8, 0, 0)
        btn_layout.setSpacing(2)

        _min_btn_css = f"""
            QPushButton {{
                background-color: transparent;
                color: {CT['fg_1']};
                border: none;
                border-radius: 7px;
                padding: 7px 12px;
                font-size: 10pt;
                font-weight: 500;
                text-align: center;
            }}
            QPushButton:hover {{
                background-color: {CT['bg_2']};
                color: {CT['accent_hi']};
            }}
            QPushButton:pressed {{
                background-color: {CT['bg_3']};
            }}
        """

        self.btn_to_import = QPushButton("  수입")
        self.btn_to_import.setIcon(_QIcon(_icpx("Download", size=14, color=CT['fg_2'])))
        self.btn_to_import.setIconSize(_QSize(14, 14))
        self.btn_to_import.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_to_import.setStyleSheet(_min_btn_css)
        self.btn_to_import.clicked.connect(lambda: self._quick_export_to('import'))
        btn_layout.addWidget(self.btn_to_import, stretch=1)

        _sep1 = QFrame()
        _sep1.setFixedWidth(1)
        _sep1.setStyleSheet(f"background-color: {CT['border']}; border: none;")
        btn_layout.addWidget(_sep1)

        self.btn_to_export = QPushButton("  수출")
        self.btn_to_export.setIcon(_QIcon(_icpx("Upload", size=14, color=CT['fg_2'])))
        self.btn_to_export.setIconSize(_QSize(14, 14))
        self.btn_to_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_to_export.setStyleSheet(_min_btn_css)
        self.btn_to_export.clicked.connect(lambda: self._quick_export_to('export'))
        btn_layout.addWidget(self.btn_to_export, stretch=1)

        _sep2 = QFrame()
        _sep2.setFixedWidth(1)
        _sep2.setStyleSheet(f"background-color: {CT['border']}; border: none;")
        btn_layout.addWidget(_sep2)

        self.btn_toggle_search = QPushButton("  검색")
        self.btn_toggle_search.setIcon(_QIcon(_icpx("Search", size=14, color=CT['fg_2'])))
        self.btn_toggle_search.setIconSize(_QSize(14, 14))
        self.btn_toggle_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_search.setStyleSheet(_min_btn_css)
        self.btn_toggle_search.clicked.connect(self._toggle_search_panel)
        btn_layout.addWidget(self.btn_toggle_search, stretch=1)

        left_layout.addWidget(btn_wrap)
        

        
        # === 오른쪽 영역: 검색 패널 (Claude Design warm dark) ===
        self.search_panel = QFrame()
        self.search_panel.setObjectName("SearchSidePanel")
        self.search_panel.setMinimumWidth(480)
        self.search_panel.setMaximumWidth(480)
        search_panel_layout = QVBoxLayout(self.search_panel)
        search_panel_layout.setContentsMargins(16, 16, 16, 16)
        search_panel_layout.setSpacing(12)

        _sp_title_css = (
            f"color: {CT['fg_2']}; font-size: 9pt; font-weight: 700; "
            f"letter-spacing: 1.5px; background: transparent; border: none;"
        )
        _sp_icon_btn_css = f"""
            QPushButton {{
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 6px;
            }}
            QPushButton:hover {{ background-color: {CT['bg_3']}; }}
        """
        from .claude_icons import pixmap as _sp_icpx
        
        # 1. 상단 그룹: 검색
        self.search_group = QWidget()
        self.search_group.setStyleSheet("background-color: transparent;")
        search_group_layout = QVBoxLayout(self.search_group)
        search_group_layout.setContentsMargins(0, 0, 0, 0)
        search_group_layout.setSpacing(3)
        
        self.search_header_layout = QHBoxLayout()
        self.search_header_layout.setSpacing(8)
        self.lbl_search_icon = QLabel()
        self.lbl_search_icon.setFixedSize(16, 16)
        self.lbl_search_icon.setPixmap(_sp_icpx("Search", size=14, color=CT['fg_2']))
        self.lbl_search_icon.setStyleSheet("background: transparent; border: none;")
        self.search_header_layout.addWidget(self.lbl_search_icon)
        self.lbl_search_text = QLabel("검색")
        self.lbl_search_text.setStyleSheet(_sp_title_css)
        self.search_header_layout.addWidget(self.lbl_search_text)
        self.search_header_layout.addStretch()
        btn_close_search = QPushButton()
        btn_close_search.setIcon(QIcon(_sp_icpx("X", size=13, color=CT['fg_2'])))
        btn_close_search.setIconSize(QSize(13, 13))
        btn_close_search.setFixedSize(26, 22)
        btn_close_search.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close_search.setStyleSheet(_sp_icon_btn_css)
        btn_close_search.clicked.connect(self._toggle_search_panel)
        self.search_header_layout.addWidget(btn_close_search)
        search_group_layout.addLayout(self.search_header_layout)
        
        self.search_input_module = QWidget()
        search_input_module_layout = QHBoxLayout(self.search_input_module)
        search_input_module_layout.setContentsMargins(0, 0, 0, 0)
        search_input_module_layout.setSpacing(6)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("검색어 입력 (업체명, BL번호)")
        self.search_input.returnPressed.connect(self._everything_search)
        self.search_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {CT['bg_2']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                color: {CT['fg_0']};
                padding: 6px 10px;
                font-size: 10pt;
            }}
            QLineEdit:focus {{ border: 1px solid {CT['accent_border']}; }}
        """)
        search_input_module_layout.addWidget(self.search_input, stretch=1)
        self.btn_search = QPushButton("검색")
        self.btn_search.setFixedSize(55, 32)
        self.btn_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_search.setStyleSheet(f"""
            QPushButton {{
                background-color: {CT['accent']};
                color: #ffffff;
                border: 1px solid {CT['accent_hi']};
                border-radius: 8px;
                font-size: 9.5pt;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {CT['accent_hi']}; }}
            QPushButton:pressed {{ background-color: {CT['accent_lo']}; }}
        """)
        self.btn_search.clicked.connect(self._everything_search)
        search_input_module_layout.addWidget(self.btn_search)
        search_group_layout.addWidget(self.search_input_module)
        
        self.search_result_list = DraggableSearchResultList()
        self.search_result_list.itemClicked.connect(self._on_search_result_clicked)
        self.search_result_list.setStyleSheet(f"""
            QListWidget {{
                background-color: transparent;
                border: 1px solid {CT['border_soft']};
                border-radius: 10px;
                color: {CT['fg_0']};
                font-size: 9pt;
                padding: 4px;
                outline: 0;
            }}
            QListWidget::item {{
                padding: 5px 8px;
                border-radius: 6px;
            }}
            QListWidget::item:hover {{ background: {CT['bg_3']}; }}
            QListWidget::item:selected {{
                background: {CT['accent_bg']};
                color: {CT['fg_0']};
                border: 1px solid {CT['accent_border']};
            }}
        """)
        search_group_layout.addWidget(self.search_result_list)

        self.search_status_label = QLabel("검색 결과 클릭 ↓ 하단 탐색기")
        self.search_status_label.setStyleSheet(f"color: {CT['fg_3']}; font-size: 8.5pt; background: transparent;")
        self.search_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        search_group_layout.addWidget(self.search_status_label)
        search_panel_layout.addWidget(self.search_group, stretch=1)
        
        # 2. 하단 그룹: 폴더 탐색기
        self.browser_group = QWidget()
        self.browser_group.setStyleSheet("background-color: transparent;")
        browser_group_layout = QVBoxLayout(self.browser_group)
        browser_group_layout.setContentsMargins(0, 0, 0, 0)
        browser_group_layout.setSpacing(3)
        
        self.browser_header_layout = QHBoxLayout()
        self.browser_header_layout.setSpacing(8)
        self.lbl_browser_icon = QLabel()
        self.lbl_browser_icon.setFixedSize(16, 16)
        self.lbl_browser_icon.setPixmap(_sp_icpx("Folder", size=14, color=CT['fg_2']))
        self.lbl_browser_icon.setStyleSheet("background: transparent; border: none;")
        self.browser_header_layout.addWidget(self.lbl_browser_icon)
        self.lbl_browser_text = QLabel("폴더 탐색")
        self.lbl_browser_text.setStyleSheet(_sp_title_css)
        self.browser_header_layout.addWidget(self.lbl_browser_text)
        self.browser_header_layout.addStretch()

        def _sp_tool_btn(icon_name, tooltip, slot):
            btn = QPushButton()
            btn.setIcon(QIcon(_sp_icpx(icon_name, size=14, color=CT['fg_2'])))
            btn.setIconSize(QSize(14, 14))
            btn.setFixedSize(28, 24)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tooltip)
            btn.setStyleSheet(_sp_icon_btn_css)
            btn.clicked.connect(slot)
            return btn

        self.btn_go_up = _sp_tool_btn("ArrowUp", "상위 폴더로", self._browser_go_up)
        self.browser_header_layout.addWidget(self.btn_go_up)
        self.btn_go_home = _sp_tool_btn("Home", "홈 폴더로", self._browser_go_home)
        self.browser_header_layout.addWidget(self.btn_go_home)
        self.btn_set_home = _sp_tool_btn("Settings", "홈 폴더 지정", self._set_browser_home)
        self.browser_header_layout.addWidget(self.btn_set_home)
        browser_group_layout.addLayout(self.browser_header_layout)

        self.current_path_label = QLabel("경로: (폴더를 선택하세요)")
        self.current_path_label.setStyleSheet(f"color: {CT['fg_3']}; font-size: 8.5pt; background: transparent;")
        self.current_path_label.setWordWrap(True)
        browser_group_layout.addWidget(self.current_path_label)

        self.file_browser = DraggableTreeView()
        self.file_browser.doubleClicked.connect(self._browser_on_double_click)
        self.file_browser.setStyleSheet(f"""
            QTreeView {{
                background-color: transparent;
                border: 1px solid {CT['border_soft']};
                border-radius: 10px;
                color: {CT['fg_0']};
                font-size: 9.5pt;
                padding: 4px;
                outline: 0;
            }}
            QTreeView::item {{
                padding: 4px;
                border-radius: 6px;
            }}
            QTreeView::item:hover {{ background: {CT['bg_3']}; }}
            QTreeView::item:selected {{
                background: {CT['accent_bg']};
                color: {CT['fg_0']};
            }}
            QTreeView::branch {{ background-color: transparent; }}
            QTreeView QLineEdit {{
                background-color: {CT['bg_3']};
                border: 1px solid {CT['accent_border']};
                border-radius: 4px;
                color: {CT['fg_0']};
                padding: 2px 5px;
            }}
        """)
        browser_group_layout.addWidget(self.file_browser)

        self.browser_hint = QLabel("드래그하여 리스트에 추가")
        self.browser_hint.setStyleSheet(f"color: {CT['fg_3']}; font-size: 8.5pt; background: transparent; padding: 2px;")
        self.browser_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        browser_group_layout.insertWidget(0, self.browser_hint)
        search_panel_layout.addWidget(self.browser_group, stretch=1)

        self.search_panel.setStyleSheet(f"""
            QFrame#SearchSidePanel {{
                background-color: {CT['bg_1']};
                border: 1px solid {CT['border']};
                border-radius: 12px;
            }}
        """)
        self.search_panel.hide()
        
        t1_layout.addWidget(left_widget, stretch=2)
        self.tabs.addTab(tab1, "정산")
        
        # TAB 2: 일정 (일정관리) - 메모 위젯용 placeholder
        mk3_tab = QWidget()
        mk3_tab.setStyleSheet("background-color: transparent;")
        self.mk3_memo_layout = QVBoxLayout(mk3_tab)
        self.mk3_memo_layout.setContentsMargins(0, 0, 0, 0)

        # 일정/통관/REPORT 탭은 항상 생성 (navbar에서 접근 제어)
        self.tabs.addTab(mk3_tab, "일정")

        tab_veronica = QWidget()
        tab_veronica.setStyleSheet("background-color: transparent;")
        veronica_layout = QVBoxLayout(tab_veronica)
        veronica_layout.setContentsMargins(15, 20, 15, 20)
        veronica_layout.setSpacing(15)
        
        # 타이틀
        title_label = QLabel("⚡ 1분컷! 수출")
        title_label.setStyleSheet("color: #00ffff; font-size: 16pt; font-weight: bold;")
        veronica_layout.addWidget(title_label)
        
        # 설명
        desc_label = QLabel("메일 도착 → 엑셀 파싱 → 레디코리아 입력 → 필증 발송 (1분 이내)")
        desc_label.setStyleSheet("color: #888; font-size: 9pt;")
        veronica_layout.addWidget(desc_label)
        
        # 구분선
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("background-color: #00aaaa;")
        veronica_layout.addWidget(line)
        
        # 상태 표시
        status_layout = QHBoxLayout()
        status_layout.addWidget(QLabel("모니터링 상태:"))
        self.veronica_status = QLabel("● 대기 중")
        self.veronica_status.setStyleSheet("color: #888; font-weight: bold;")
        status_layout.addWidget(self.veronica_status)
        status_layout.addStretch()
        veronica_layout.addLayout(status_layout)
        
        # 버튼 영역 (별도 행으로 분리하여 창 크기 영향 방지)
        monitor_btn_layout = QHBoxLayout()
        monitor_btn_layout.setSpacing(10)
        
        # START 버튼
        self.btn_monitor_start = NeonButton("START")
        self.btn_monitor_start.setFixedSize(80, 26)
        self.btn_monitor_start.clicked.connect(self.start_monitoring_clicked.emit)
        monitor_btn_layout.addWidget(self.btn_monitor_start)
        
        # STOP 버튼
        self.btn_monitor_stop = NeonButton("STOP", color="orange")
        self.btn_monitor_stop.setFixedSize(80, 26)
        self.btn_monitor_stop.setEnabled(False)
        self.btn_monitor_stop.clicked.connect(self.stop_monitoring_clicked.emit)
        monitor_btn_layout.addWidget(self.btn_monitor_stop)
        
        monitor_btn_layout.addStretch() # 왼쪽 정렬
        veronica_layout.addLayout(monitor_btn_layout)
        
        # 최근 감지된 메일 목록
        mail_header = QLabel("📧 최근 감지된 수출 요청")
        mail_header.setStyleSheet("color: #00cccc; font-weight: bold; margin-top: 10px;")
        veronica_layout.addWidget(mail_header)
        
        self.export_mail_list = QListWidget()
        self.export_mail_list.setMaximumHeight(150)
        self.export_mail_list.setStyleSheet("""
            QListWidget { 
                background-color: rgba(5, 15, 30, 200); 
                border: 1px solid #555; 
                border-radius: 8px; 
                color: #ffffff; 
                padding: 5px;
            }
            QListWidget::item { padding: 5px; }
            QListWidget::item:selected { background-color: rgba(0, 255, 255, 50); color: #00ffff; }
        """)
        
        # 우클릭 메뉴 설정 (삭제 기능)
        self.export_mail_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.export_mail_list.customContextMenuRequested.connect(self._show_mail_list_context_menu)
        
        veronica_layout.addWidget(self.export_mail_list)
        
        # 최근 파싱 결과
        parse_header = QLabel("📊 최근 파싱 결과")
        parse_header.setStyleSheet("color: #00cccc; font-weight: bold; margin-top: 10px;")
        veronica_layout.addWidget(parse_header)
        
        self.export_parse_result = QTextEdit()
        self.export_parse_result.setMaximumHeight(120)
        self.export_parse_result.setReadOnly(True)
        self.export_parse_result.setStyleSheet("""
            QTextEdit { 
                background-color: rgba(5, 15, 30, 200); 
                border: 1px solid #00aaaa; 
                border-radius: 8px; 
                color: #00ff88; 
                padding: 10px;
                font-family: 'Consolas', monospace;
            }
        """)
        self.export_parse_result.setPlaceholderText("아직 파싱된 데이터가 없습니다...")
        veronica_layout.addWidget(self.export_parse_result)
        
        # ReadyKorea 자동 입력 섹션
        rk_header = QLabel("🖥️ ReadyKorea 자동 입력")
        rk_header.setStyleSheet("color: #00cccc; font-weight: bold; margin-top: 15px;")
        veronica_layout.addWidget(rk_header)
        
        # 자동화 상태 표시
        rk_status_layout = QHBoxLayout()
        rk_status_layout.addWidget(QLabel("자동화 상태:"))
        self.rk_automation_status = QLabel("● 대기 중")
        self.rk_automation_status.setStyleSheet("color: #888; font-weight: bold;")
        rk_status_layout.addWidget(self.rk_automation_status)
        rk_status_layout.addStretch()
        veronica_layout.addLayout(rk_status_layout)
        
        # 버튼 영역
        rk_btn_layout = QHBoxLayout()
        rk_btn_layout.setSpacing(10)
        
        self.btn_rk_auto_input = NeonButton("▶ 자동 입력 실행", color="cyan")
        self.btn_rk_auto_input.setFixedHeight(35)
        # 커스텀 비활성화 스타일 적용 (실제 setEnabled(False) 대신)
        self._rk_button_enabled = False
        self.btn_rk_auto_input.setStyleSheet("""
            QPushButton {
                background-color: rgba(30, 30, 30, 150);
                border: 1px solid #333;
                border-radius: 10px;
                color: #444;
            }
        """)
        self.btn_rk_auto_input.clicked.connect(self.rk_auto_input_clicked.emit)
        rk_btn_layout.addWidget(self.btn_rk_auto_input)
        
        # 메일 발송 버튼 (비활성화 상태로 시작)
        self.btn_send_mail = NeonButton("📧 메일 발송", color="cyan")
        self.btn_send_mail.setFixedHeight(35)
        self._send_mail_enabled = False
        self.btn_send_mail.setStyleSheet("""
            QPushButton {
                background-color: rgba(30, 30, 30, 150);
                border: 1px solid #333;
                border-radius: 10px;
                color: #444;
            }
        """)
        self.btn_send_mail.clicked.connect(self.send_mail_clicked.emit)
        rk_btn_layout.addWidget(self.btn_send_mail)
        
        veronica_layout.addLayout(rk_btn_layout)
        
        # 자동화 로그
        self.rk_log = QTextEdit()
        self.rk_log.setMaximumHeight(100)
        self.rk_log.setReadOnly(True)
        # 장시간 자동화 세션에서 로그가 무한히 쌓이지 않도록 최근 200줄만 유지
        self.rk_log.document().setMaximumBlockCount(200)
        self.rk_log.setStyleSheet("""
            QTextEdit { 
                background-color: rgba(5, 15, 30, 200); 
                border: 1px solid #555; 
                border-radius: 8px; 
                color: #aaaaaa; 
                padding: 8px;
                font-family: 'Consolas', monospace;
                font-size: 9pt;
            }
        """)
        self.rk_log.setPlaceholderText("자동화 로그가 여기에 표시됩니다...")
        veronica_layout.addWidget(self.rk_log)
        
        veronica_layout.addStretch()
        self.tabs.addTab(tab_veronica, "통관")

        # TAB 4: REPORT (일일 보고서)
        self.report_panel = ReportPanel()
        self.report_panel.log_signal.connect(self.emit_log)
        self.tabs.addTab(self.report_panel, "REPORT")

        self._setup_settings_tab()
        layout.addWidget(self.tabs)
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _setup_settings_tab(self):
        """SETTINGS 탭 생성 (스크롤 가능)"""
        tab4 = QWidget()
        tab4.setStyleSheet("background-color: transparent;")
        tab4_outer_lay = QVBoxLayout(tab4)
        tab4_outer_lay.setContentsMargins(0, 0, 0, 0)
        tab4_outer_lay.setSpacing(0)

        # 콘텐츠가 많아 잘리는 문제 해결 — QScrollArea 로 감싸기
        _settings_scroll = QScrollArea()
        _settings_scroll.setWidgetResizable(True)
        _settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        # 가로 스크롤 금지 — 긴 항목이 생겨도 화면이 옆으로 밀려 오른쪽이 잘리지 않게
        _settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        _settings_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        _settings_inner = QWidget()
        _settings_inner.setStyleSheet("background-color: transparent;")
        t4_layout = QVBoxLayout(_settings_inner)
        t4_layout.setContentsMargins(10, 20, 10, 20)
        t4_layout.setSpacing(15)
        _settings_scroll.setWidget(_settings_inner)
        tab4_outer_lay.addWidget(_settings_scroll)

        t4_layout.addWidget(QLabel("폴더 정리 경로 설정"))
        
        self.btn_set_imp = NeonButton("수입 서버 경로 설정")
        self.btn_set_imp.clicked.connect(lambda: self.set_root('import'))
        self.lbl_imp_root = QLabel("Not Set")
        self.lbl_imp_root.setStyleSheet("color: #555; font-size: 8pt;")
        t4_layout.addWidget(self.btn_set_imp)
        t4_layout.addWidget(self.lbl_imp_root)
        
        self.btn_set_exp = NeonButton("수출 서버 경로 설정")
        self.btn_set_exp.clicked.connect(lambda: self.set_root('export'))
        self.lbl_exp_root = QLabel("Not Set")
        self.lbl_exp_root.setStyleSheet("color: #555; font-size: 8pt;")
        t4_layout.addWidget(self.btn_set_exp)
        t4_layout.addWidget(self.lbl_exp_root)
        
        self.btn_set_exp_docs = NeonButton("선적서류 경로 설정")
        self.btn_set_exp_docs.clicked.connect(lambda: self.set_root('export_docs'))
        self.lbl_exp_docs_root = QLabel("Not Set")
        self.lbl_exp_docs_root.setStyleSheet("color: #555; font-size: 8pt;")
        t4_layout.addWidget(self.btn_set_exp_docs)
        t4_layout.addWidget(self.lbl_exp_docs_root)
        
        # === 매뉴얼 섹션 ===
        t4_layout.addSpacing(10)
        manual_row = QHBoxLayout()
        self.btn_show_manual = NeonButton("정산 매뉴얼", color="cyan")
        self.btn_show_manual.setFixedHeight(40)
        self.btn_show_manual.clicked.connect(self._show_manual_dialog)
        manual_row.addWidget(self.btn_show_manual)
        self.btn_show_guide = NeonButton("📖 시작 가이드", color="cyan")
        self.btn_show_guide.setFixedHeight(40)
        self.btn_show_guide.clicked.connect(self._request_startup_guide)
        manual_row.addWidget(self.btn_show_guide)
        t4_layout.addLayout(manual_row)

        # === 커스텀 네이밍 설정 (다이얼로그 방식) ===
        t4_layout.addSpacing(10)
        btn_naming_settings = NeonButton("파일 이름 설정", color="cyan")
        btn_naming_settings.setFixedHeight(40)
        btn_naming_settings.clicked.connect(self._show_naming_dialog)
        t4_layout.addWidget(btn_naming_settings)

        # === 자동 이름 변경 제외 키워드 섹션 ===
        t4_layout.addSpacing(20)
        lbl_skip_header = QLabel("자동 이름 변경 제외 키워드")
        lbl_skip_header.setMinimumHeight(24)
        lbl_skip_header.setStyleSheet(
            f"color: {CT['fg_0']}; font-weight: 600; letter-spacing: 0.2px; "
            f"background: transparent; border: none;"
        )
        t4_layout.addWidget(lbl_skip_header)

        lbl_skip_desc = QLabel(
            "파일명에 이 키워드 중 하나라도 포함되면 AI 이름 변경을 건너뜁니다.\n"
            "(시스템 내장: 10., 미분류_, 이미 변경된 파일, 직접 바꾼 이름은 항상 제외.\n"
            " 인보이스·계약서 등 정산 무관 서류는 AI 판독 후 원본 이름을 유지합니다.)"
        )
        lbl_skip_desc.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 9pt; background: transparent; border: none;"
        )
        lbl_skip_desc.setWordWrap(True)
        lbl_skip_desc.setMinimumHeight(40)
        t4_layout.addWidget(lbl_skip_desc)

        # 입력 + 추가 버튼 (한 줄)
        skip_input_row = QHBoxLayout()
        skip_input_row.setSpacing(8)
        self.input_skip_keyword = QLineEdit()
        self.input_skip_keyword.setPlaceholderText("예: 월별납부")
        self.input_skip_keyword.setMinimumHeight(34)
        self.input_skip_keyword.setStyleSheet(f"""
            QLineEdit {{
                background-color: {CT['bg_2']};
                color: {CT['fg_0']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 10pt;
            }}
            QLineEdit:focus {{ border: 1px solid {CT['accent_border']}; }}
        """)
        self.input_skip_keyword.returnPressed.connect(self._on_add_skip_keyword)
        skip_input_row.addWidget(self.input_skip_keyword, stretch=1)

        self.btn_add_skip_keyword = QPushButton("추가")
        self.btn_add_skip_keyword.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_skip_keyword.setFixedHeight(34)
        self.btn_add_skip_keyword.setMinimumWidth(60)
        self.btn_add_skip_keyword.setStyleSheet(f"""
            QPushButton {{
                background-color: {CT['accent']};
                color: #ffffff;
                border: 1px solid {CT['accent_hi']};
                border-radius: 8px;
                padding: 4px 12px;
                font-size: 9.5pt;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {CT['accent_hi']}; }}
            QPushButton:pressed {{ background-color: {CT['accent_lo']}; }}
        """)
        self.btn_add_skip_keyword.clicked.connect(self._on_add_skip_keyword)
        skip_input_row.addWidget(self.btn_add_skip_keyword)
        t4_layout.addLayout(skip_input_row)

        # 키워드 리스트 (각 아이템 더블클릭/Delete 키 = 삭제)
        self.list_skip_keywords = QListWidget()
        self.list_skip_keywords.setStyleSheet(f"""
            QListWidget {{
                background-color: {CT['bg_2']};
                color: {CT['fg_1']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                padding: 4px;
                outline: 0;
                font-size: 10pt;
            }}
            QListWidget::item {{
                padding: 6px 10px;
                border-radius: 6px;
                margin: 1px 0;
            }}
            QListWidget::item:hover {{ background-color: {CT['bg_3']}; }}
            QListWidget::item:selected {{
                background-color: {CT['accent_bg']};
                color: {CT['fg_0']};
            }}
        """)
        self.list_skip_keywords.setMaximumHeight(140)
        self.list_skip_keywords.setMinimumHeight(80)
        self.list_skip_keywords.itemDoubleClicked.connect(self._on_remove_skip_keyword_item)
        # Delete 키로 삭제
        from PyQt6.QtGui import QShortcut as _QShortcut, QKeySequence as _QKeySequence
        _sc_del = _QShortcut(_QKeySequence(Qt.Key.Key_Delete), self.list_skip_keywords)
        _sc_del.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        _sc_del.activated.connect(self._on_remove_skip_keyword_selected)
        t4_layout.addWidget(self.list_skip_keywords)

        # 삭제 버튼
        self.btn_remove_skip_keyword = QPushButton("선택 키워드 삭제")
        self.btn_remove_skip_keyword.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_remove_skip_keyword.setFixedHeight(32)
        self.btn_remove_skip_keyword.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {CT['red']};
                border: 1px solid {CT['border_soft']};
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 9pt;
            }}
            QPushButton:hover {{
                background-color: rgba(250, 104, 99, 30);
                border: 1px solid #844142;
            }}
        """)
        self.btn_remove_skip_keyword.clicked.connect(self._on_remove_skip_keyword_selected)
        t4_layout.addWidget(self.btn_remove_skip_keyword)

        # 초기 리스트 채우기
        self._refresh_skip_keywords_list()

        # === 업체별 필증 이름 규칙 섹션 ===
        self._setup_decl_rule_section(t4_layout)

        # === 월납업체 설정 섹션 ===
        t4_layout.addSpacing(20)
        lbl_mb_header = QLabel("월납업체")
        lbl_mb_header.setMinimumHeight(24)
        lbl_mb_header.setStyleSheet(
            f"color: {CT['fg_0']}; font-weight: 600; letter-spacing: 0.2px; "
            f"background: transparent; border: none;"
        )
        t4_layout.addWidget(lbl_mb_header)

        lbl_mb_desc = QLabel(
            "월납 계약 업체로 등록하면 해당 업체의 카드에서는\n"
            "통관수수료 / 검역수수료 / 요건대행수수료 등 매출 수수료 항목이\n"
            "'해당없음' 으로 표시됩니다 (개별 계산서 미발행)."
        )
        lbl_mb_desc.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 9pt; background: transparent; border: none;"
        )
        lbl_mb_desc.setWordWrap(True)
        lbl_mb_desc.setMinimumHeight(48)
        t4_layout.addWidget(lbl_mb_desc)

        mb_input_row = QHBoxLayout()
        mb_input_row.setSpacing(8)
        self.input_monthly_company = QLineEdit()
        self.input_monthly_company.setPlaceholderText("예: 메가마트")
        self.input_monthly_company.setMinimumHeight(34)
        self.input_monthly_company.setStyleSheet(f"""
            QLineEdit {{
                background-color: {CT['bg_2']};
                color: {CT['fg_0']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 10pt;
            }}
            QLineEdit:focus {{ border: 1px solid {CT['accent_border']}; }}
        """)
        self.input_monthly_company.returnPressed.connect(self._on_add_monthly_company)
        mb_input_row.addWidget(self.input_monthly_company, stretch=1)

        self.btn_add_monthly = QPushButton("추가")
        self.btn_add_monthly.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_monthly.setFixedHeight(34)
        self.btn_add_monthly.setMinimumWidth(60)
        self.btn_add_monthly.setStyleSheet(f"""
            QPushButton {{
                background-color: {CT['accent']};
                color: #ffffff;
                border: 1px solid {CT['accent_hi']};
                border-radius: 8px;
                padding: 4px 12px;
                font-size: 9.5pt;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {CT['accent_hi']}; }}
            QPushButton:pressed {{ background-color: {CT['accent_lo']}; }}
        """)
        self.btn_add_monthly.clicked.connect(self._on_add_monthly_company)
        mb_input_row.addWidget(self.btn_add_monthly)
        t4_layout.addLayout(mb_input_row)

        self.list_monthly_companies = QListWidget()
        self.list_monthly_companies.setStyleSheet(f"""
            QListWidget {{
                background-color: {CT['bg_2']};
                color: {CT['fg_1']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                padding: 4px;
                outline: 0;
                font-size: 10pt;
            }}
            QListWidget::item {{
                padding: 6px 10px;
                border-radius: 6px;
                margin: 1px 0;
            }}
            QListWidget::item:hover {{ background-color: {CT['bg_3']}; }}
            QListWidget::item:selected {{
                background-color: {CT['accent_bg']};
                color: {CT['fg_0']};
            }}
        """)
        self.list_monthly_companies.setMaximumHeight(140)
        self.list_monthly_companies.setMinimumHeight(80)
        self.list_monthly_companies.itemDoubleClicked.connect(self._on_remove_monthly_item)
        _sc_del_m = _QShortcut(_QKeySequence(Qt.Key.Key_Delete), self.list_monthly_companies)
        _sc_del_m.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        _sc_del_m.activated.connect(self._on_remove_monthly_selected)
        t4_layout.addWidget(self.list_monthly_companies)

        self.btn_remove_monthly = QPushButton("선택 업체 삭제")
        self.btn_remove_monthly.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_remove_monthly.setFixedHeight(32)
        self.btn_remove_monthly.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {CT['red']};
                border: 1px solid {CT['border_soft']};
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 9pt;
            }}
            QPushButton:hover {{
                background-color: rgba(250, 104, 99, 30);
                border: 1px solid #844142;
            }}
        """)
        self.btn_remove_monthly.clicked.connect(self._on_remove_monthly_selected)
        t4_layout.addWidget(self.btn_remove_monthly)

        self._refresh_monthly_companies_list()

        # === 회사명 별칭 사전 섹션 ===
        t4_layout.addSpacing(20)
        lbl_alias_header = QLabel("회사명 별칭 사전")
        lbl_alias_header.setMinimumHeight(24)
        lbl_alias_header.setStyleSheet(
            f"color: {CT['fg_0']}; font-weight: 600; letter-spacing: 0.2px; "
            f"background: transparent; border: none;"
        )
        t4_layout.addWidget(lbl_alias_header)

        lbl_alias_desc = QLabel(
            "병합 확정 시 자동 학습되는 회사명 표기(영문 등) ↔ 한글 상호 매핑입니다.\n"
            "서류 자동 매칭에 사용됩니다. 잘못 학습된 항목은 여기서 삭제하세요."
        )
        lbl_alias_desc.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 9pt; background: transparent; border: none;"
        )
        lbl_alias_desc.setWordWrap(True)
        lbl_alias_desc.setMinimumHeight(40)
        t4_layout.addWidget(lbl_alias_desc)

        self.list_company_aliases = QListWidget()
        self.list_company_aliases.setStyleSheet(f"""
            QListWidget {{
                background-color: {CT['bg_2']};
                color: {CT['fg_1']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                padding: 4px;
                outline: 0;
                font-size: 10pt;
            }}
            QListWidget::item {{
                padding: 6px 10px;
                border-radius: 6px;
                margin: 1px 0;
            }}
            QListWidget::item:hover {{ background-color: {CT['bg_3']}; }}
            QListWidget::item:selected {{
                background-color: {CT['accent_bg']};
                color: {CT['fg_0']};
            }}
        """)
        self.list_company_aliases.setMaximumHeight(140)
        self.list_company_aliases.setMinimumHeight(80)
        self.list_company_aliases.itemDoubleClicked.connect(self._on_remove_alias_item)
        _sc_del_a = _QShortcut(_QKeySequence(Qt.Key.Key_Delete), self.list_company_aliases)
        _sc_del_a.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        _sc_del_a.activated.connect(self._on_remove_alias_selected)
        t4_layout.addWidget(self.list_company_aliases)

        self.btn_remove_alias = QPushButton("선택 별칭 삭제")
        self.btn_remove_alias.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_remove_alias.setFixedHeight(32)
        self.btn_remove_alias.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {CT['red']};
                border: 1px solid {CT['border_soft']};
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 9pt;
            }}
            QPushButton:hover {{
                background-color: rgba(250, 104, 99, 30);
                border: 1px solid #844142;
            }}
        """)
        self.btn_remove_alias.clicked.connect(self._on_remove_alias_selected)
        t4_layout.addWidget(self.btn_remove_alias)

        self._refresh_alias_list()

        # === 한비로 메일 설정 섹션 ===
        t4_layout.addSpacing(20)
        lbl_mail_header = QLabel("한비로 메일 설정")
        lbl_mail_header.setMinimumHeight(24)
        lbl_mail_header.setStyleSheet("color: #00ffff; font-weight: bold;")
        t4_layout.addWidget(lbl_mail_header)
        
        # ID 입력 (자동으로 @raeon.co.kr 추가)
        mail_row1 = QHBoxLayout()
        mail_row1.addWidget(QLabel("ID:"))
        self.input_hanbiro_email = QLineEdit()
        self.input_hanbiro_email.setPlaceholderText("userid")
        self.input_hanbiro_email.setMinimumHeight(32)
        self.input_hanbiro_email.setStyleSheet("""
            QLineEdit {
                background-color: rgba(5, 15, 30, 200);
                border: 1px solid #00aaaa;
                border-radius: 5px;
                color: #ffffff;
                padding: 6px 8px;
            }
        """)
        mail_row1.addWidget(self.input_hanbiro_email)
        lbl_domain = QLabel("@raeon.co.kr")
        lbl_domain.setStyleSheet("color: #00aaaa; font-weight: bold;")
        mail_row1.addWidget(lbl_domain)
        t4_layout.addLayout(mail_row1)
        
        # 비밀번호 입력
        mail_row2 = QHBoxLayout()
        mail_row2.addWidget(QLabel("Password:"))
        self.input_hanbiro_password = QLineEdit()
        self.input_hanbiro_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_hanbiro_password.setPlaceholderText("********")
        self.input_hanbiro_password.setMinimumHeight(32)
        self.input_hanbiro_password.setStyleSheet("""
            QLineEdit {
                background-color: rgba(5, 15, 30, 200);
                border: 1px solid #00aaaa;
                border-radius: 5px;
                color: #ffffff;
                padding: 6px 8px;
            }
        """)
        mail_row2.addWidget(self.input_hanbiro_password)
        t4_layout.addLayout(mail_row2)
        
        # 저장 및 테스트 버튼
        mail_btn_row = QHBoxLayout()
        self.btn_save_mail = NeonButton("저장", color="cyan")
        self.btn_save_mail.clicked.connect(self._save_hanbiro_settings)
        mail_btn_row.addWidget(self.btn_save_mail)
        
        self.btn_test_mail = NeonButton("연결 테스트", color="cyan")
        self.btn_test_mail.clicked.connect(self._test_hanbiro_connection)
        mail_btn_row.addWidget(self.btn_test_mail)
        t4_layout.addLayout(mail_btn_row)
        
        # 연결 상태 표시
        self.lbl_mail_status = QLabel("Status: Not configured")
        self.lbl_mail_status.setStyleSheet("color: #888; font-size: 8pt;")
        t4_layout.addWidget(self.lbl_mail_status)

        # === Google 시트 카드 동기화 (봇 화이트리스트) ===
        t4_layout.addSpacing(20)
        lbl_sheet_header = QLabel("Google 시트 카드 동기화")
        lbl_sheet_header.setMinimumHeight(24)
        lbl_sheet_header.setStyleSheet("color: #00ffff; font-weight: bold;")
        t4_layout.addWidget(lbl_sheet_header)
        from PyQt6.QtWidgets import QCheckBox as _QCheckBox
        from core.config import get_card_sheet_sync_enabled, get_card_sheet_title
        # 체크박스 문구는 줄바꿈이 안 돼 길면 설정 화면 전체 폭을 밀어낸다 —
        # 짧게 두고 자세한 내용은 줄바꿈되는 안내문으로 (v1.1.92)
        self.chk_card_sheet_sync = _QCheckBox("  시트에 정산 카드 올리기")
        self.chk_card_sheet_sync.setChecked(get_card_sheet_sync_enabled())
        self.chk_card_sheet_sync.setStyleSheet(
            "QCheckBox { color: #ffffff; background: transparent; spacing: 8px; }"
            "QCheckBox::indicator { width: 16px; height: 16px; }")
        self.chk_card_sheet_sync.setToolTip(
            "신고필증에서 사업자번호가 추출된 카드만 올라가고, 병합으로 카드가 사라지면 행도 삭제됩니다.\n"
            "끄면 시트 호출이 전혀 일어나지 않습니다.")
        self.chk_card_sheet_sync.toggled.connect(self._on_card_sheet_sync_toggled)
        t4_layout.addWidget(self.chk_card_sheet_sync)
        lbl_sheet_desc = QLabel(
            f"정산 카드의 BL·회사명·사업자번호를 시트 '{get_card_sheet_title()}' 탭에 올립니다.")
        lbl_sheet_desc.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 9pt; background: transparent; border: none;")
        lbl_sheet_desc.setWordWrap(True)
        t4_layout.addWidget(lbl_sheet_desc)

        # === 관리자 잠금 해제 섹션 ===
        t4_layout.addSpacing(20)
        lbl_admin_header = QLabel("관리자 잠금 해제")
        lbl_admin_header.setMinimumHeight(24)
        lbl_admin_header.setStyleSheet("color: #ff88ff; font-weight: bold;")
        t4_layout.addWidget(lbl_admin_header)

        admin_row = QHBoxLayout()
        self.input_admin_pw = QLineEdit()
        self.input_admin_pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_admin_pw.setPlaceholderText("관리자 비밀번호")
        self.input_admin_pw.setMinimumHeight(32)
        self.input_admin_pw.setStyleSheet("""
            QLineEdit {
                background-color: rgba(5, 15, 30, 200);
                border: 1px solid #ff88ff;
                border-radius: 5px;
                color: #ffffff;
                padding: 6px 8px;
            }
        """)
        admin_row.addWidget(self.input_admin_pw)

        self.btn_admin_unlock = NeonButton("해제", color="magenta")
        self.btn_admin_unlock.clicked.connect(self._on_admin_unlock)
        admin_row.addWidget(self.btn_admin_unlock)
        t4_layout.addLayout(admin_row)

        self.lbl_admin_status = QLabel("Status: Standard")
        self.lbl_admin_status.setStyleSheet("color: #888; font-size: 8pt;")
        t4_layout.addWidget(self.lbl_admin_status)

        # admin 상태면 UI 반영
        if self.license_tier == "admin":
            self.lbl_admin_status.setText("Status: Admin ✓")
            self.lbl_admin_status.setStyleSheet("color: #ff88ff; font-size: 8pt;")
            self.input_admin_pw.setEnabled(False)
            self.btn_admin_unlock.setEnabled(False)

        t4_layout.addStretch()
        self.tabs.addTab(tab4, "SETTINGS")
    
    def _on_tab_changed(self, index):
        tab_name = self.tabs.tabText(index)
        self.tab_changed_signal.emit(index, tab_name)

    def _calculate_target_geometry(self):
        """탐색창의 목표 형상 (Right Panel에 맞춤)"""
        parent = self.search_panel.parent()
        # 기본값
        x, y, w, h = 1000, 50, 480, 800
        if parent:
            w = 480
            h = parent.height() - 60
            x = parent.width() - 480
            y = 50
        
        try:
            if parent and hasattr(parent, 'right_panel'):
                rp = parent.right_panel
                # Right Panel의 전역 좌표 및 크기
                global_pos = rp.mapToGlobal(QPoint(0, 0))
                local_pos = parent.mapFromGlobal(global_pos)
                
                rp_x = local_pos.x()
                rp_y = local_pos.y()
                rp_h = rp.height()
                
                # 초기화 전(0) Fallback
                if rp_x < parent.width() * 0.5:
                    rp_x = int(parent.width() * 0.724)
                
                x = rp_x - 480
                y = rp_y
                h = rp_h
        except (AttributeError, TypeError): pass
             
        if x < 10: x = 10
        return QRect(x, y, 480, h)

    def reposition_search_panel(self):
        """외부(Main Window) 리사이즈 시 위치 갱신용"""
        if self.search_panel.isVisible():
            geo = self._calculate_target_geometry()
            self.search_panel.setGeometry(geo)

    def _animate_search_panel(self, show):
        # 구 JARVIS 인트로(타이핑·네온 글로우) 제거 — 단순 슬라이드 인/아웃
        if show:
            self.search_group.show()
            self.browser_group.show()
        
        self.anim_group = QParallelAnimationGroup()

        geo_anim = QPropertyAnimation(self.search_panel, b"geometry")
        geo_anim.setDuration(280)
        geo_anim.setEasingCurve(QEasingCurve.Type.OutCubic if show else QEasingCurve.Type.InCubic)
        
        target_geo = self._calculate_target_geometry()
        # 애니메이션 시작/끝 설정
        if show:
            geo_anim.setStartValue(QRect(target_geo.x(), target_geo.y(), 0, target_geo.height()))
            geo_anim.setEndValue(target_geo)
        else:
            current = self.search_panel.geometry()
            geo_anim.setStartValue(current)
            geo_anim.setEndValue(QRect(target_geo.x(), target_geo.y(), 0, target_geo.height()))
            
        self.anim_group.addAnimation(geo_anim)

        if not show:
            self.anim_group.finished.connect(self._on_search_panel_hidden)

        self.anim_group.start()

    def refresh_targets(self):
        try:
            if not self.isVisible() and self.parent() is None:
                return
            base_path = self.path_callback() if self.path_callback else ""
            # 불필요한 반복 로그 제거 (UI 리소스 낭비 방지)
            
            
            current_item = self.list_target.currentItem()
            current = current_item.data(Qt.ItemDataRole.UserRole) if current_item else ""
            
            if not base_path or not os.path.exists(base_path):
                self.target_subfolders = []
            else:
                try:
                    self.target_subfolders = sorted([d for d in os.listdir(base_path) if os.path.isdir(os.path.join(base_path, d))])
                except Exception as e:
                    self.emit_log(f"[오류] 폴더 목록 로드 실패: {e}")
                    self.target_subfolders = []
            
            self.list_target.clear()
            for folder in self.target_subfolders:
                item = QListWidgetItem(f"📁 {folder}")
                item.setData(Qt.ItemDataRole.UserRole, folder)
                self.list_target.addItem(item)
            
            # 이전 선택 폴더가 여전히 존재하는지 확인
            folder_still_exists = False
            if current:
                for i in range(self.list_target.count()):
                    item = self.list_target.item(i)
                    if item.data(Qt.ItemDataRole.UserRole) == current:
                        self.list_target.setCurrentItem(item)
                        folder_still_exists = True
                        break
            
            # 선택된 폴더가 삭제되었으면 FILES TO MOVE도 초기화
            if current and not folder_still_exists:
                self.list_widget.clear()
                self.current_target_folder = None
                self.emit_log(f"[상태] 폴더 '{current}'가 삭제되어 파일 목록 초기화")
                    
            if self.target_subfolders:
                if hasattr(self, 'lbl_target_count'):
                    self.lbl_target_count.setText(f"{len(self.target_subfolders)} 개")
            else:
                self.list_target.addItem(QListWidgetItem("No Folders"))
                if hasattr(self, 'lbl_target_count'):
                    self.lbl_target_count.setText("0 개")
                # 폴더가 없으면 FILES TO MOVE도 초기화
                self.list_widget.clear()
                self.current_target_folder = None

        except RuntimeError: return
        except Exception as e:
            print(f"Error in refresh_targets: {e}")
            if hasattr(self, 'target_subfolders') and hasattr(self, 'lbl_target_count'):
                self.lbl_target_count.setText(f"{len(self.target_subfolders)} 개")
            elif hasattr(self, 'lbl_target_count'):
                self.lbl_target_count.setText("0 개")

    def _on_target_folder_clicked(self, item):
        folder_name = item.data(Qt.ItemDataRole.UserRole)
        if not folder_name or folder_name == "(No Folders)": return
        base_path = self.path_callback() if self.path_callback else ""
        if not base_path: return
        folder_path = os.path.join(base_path, folder_name)
        if not os.path.exists(folder_path):
            self.emit_log(f"[오류] 폴더가 존재하지 않습니다: {folder_path}")
            return
        self.current_target_folder = folder_path
        self._load_folder_contents(folder_path)
        self.emit_log(f"[상태] 폴더 선택됨: {folder_name}")

    def _load_folder_contents(self, folder_path):
        self.list_widget.current_folder = folder_path
        self.list_widget.clear()
        try:
            items = os.listdir(folder_path)
            folders = sorted([f for f in items if os.path.isdir(os.path.join(folder_path, f))])
            files = sorted([f for f in items if os.path.isfile(os.path.join(folder_path, f))])
            for folder in folders:
                item = QListWidgetItem(f"📁 {folder}")
                item.setData(Qt.ItemDataRole.UserRole, os.path.join(folder_path, folder))
                self.list_widget.addItem(item)
            for file in files:
                item = QListWidgetItem(f"📄 {file}")
                item.setData(Qt.ItemDataRole.UserRole, os.path.join(folder_path, file))
                self.list_widget.addItem(item)
        except Exception as e:
             self.emit_log(f"[오류] 폴더 내용 로드 실패: {e}")



    def add_dropped_items(self, paths):
        if paths:
            new_paths = [p for p in paths if p not in self.move_list_t1]
            self.move_list_t1.extend(new_paths)
            self.refresh_list_display()

    def _on_items_dropped(self, paths):
        if not paths: return
        if not hasattr(self, 'current_target_folder') or not self.current_target_folder:
            current_item = self.list_target.currentItem()
            if not current_item:
                self.add_dropped_items(paths)
                self.emit_log(f"[드래그 앤 드롭] {len(paths)}개 항목 추가됨 (대상 폴더 선택 필요)")
                return
            folder_name = current_item.data(Qt.ItemDataRole.UserRole)
            if not folder_name or folder_name == "(No Folders)":
                self.add_dropped_items(paths)
                return
            base_path = self.path_callback() if self.path_callback else ""
            self.current_target_folder = os.path.join(base_path, folder_name)
        
        dst_path = self.current_target_folder
        if not os.path.exists(dst_path):
            self.emit_log(f"[오류] 대상 폴더가 존재하지 않습니다: {dst_path}")
            return

        # 폴더가 포함되어 있으면 파일만 꺼낼지 물어보기
        has_folder = any(os.path.isdir(p) for p in paths)
        extract_files = False
        if has_folder:
            dlg = JarvisMessageBox(self, "폴더 이동", "폴더 안의 파일만 꺼내서 이동할까요?", JarvisMessageBox.Question)
            dlg.add_button("폴더째로", "as_is", "gray")
            dlg.add_button("파일만 꺼내기", "extract", "cyan")
            dlg.exec()
            extract_files = (dlg.result_value == "extract")
            dlg.deleteLater()  # 닫힌 뒤 부모 자식으로 남지 않게 정리

        moved_count = 0
        empty_folders = []  # 파일 꺼낸 후 삭제할 빈 폴더
        _dst_norm = os.path.normcase(os.path.abspath(dst_path))
        for src in paths:
            try:
                _src_norm = os.path.normcase(os.path.abspath(src))
                # 같은 폴더에 드롭하면 "이미 있음"으로 오판해 이름(1)로 바꾸던 문제,
                # 대상 폴더 자체(또는 상위)를 드롭하면 자기 안으로 이동하려던 문제 차단
                if os.path.dirname(_src_norm) == _dst_norm and not (extract_files and os.path.isdir(src)):
                    continue
                if _dst_norm == _src_norm or _dst_norm.startswith(_src_norm + os.sep):
                    self.emit_log(f"[건너뜀] 대상 폴더가 자기 자신이거나 그 안에 있음: {os.path.basename(src)}")
                    continue
                if extract_files and os.path.isdir(src):
                    # 폴더 안의 파일만 이동
                    for item in os.listdir(src):
                        item_path = os.path.join(src, item)
                        dest = os.path.join(dst_path, item)
                        if os.path.exists(dest): dest = get_unique_filename(dest)
                        shutil.move(item_path, dest)
                        moved_count += 1
                    empty_folders.append(src)
                else:
                    dest = os.path.join(dst_path, os.path.basename(src))
                    if os.path.exists(dest): dest = get_unique_filename(dest)
                    shutil.move(src, dest)
                    moved_count += 1
            except Exception as e:
                self.emit_log(f"[오류] 이동 실패: {os.path.basename(src)} - {e}")

        # 비어진 폴더 삭제
        for folder in empty_folders:
            try:
                if os.path.exists(folder) and not os.listdir(folder):
                    os.rmdir(folder)
            except Exception:
                pass

        if moved_count > 0:
            self._load_folder_contents(dst_path)
            self.emit_log(f"[완료] {moved_count}개 항목이 {os.path.basename(dst_path)}로 이동됨")

    def _toggle_search_panel(self):
        if self.search_panel.isVisible():
            self._animate_search_panel(False)
        else:
            self.search_panel.setMaximumWidth(0)
            self.search_panel.show()
            self._animate_search_panel(True)
            self.btn_toggle_search.setText("  닫기")
            self.search_input.setFocus()

    def _on_search_panel_hidden(self):
        self.search_panel.hide()
        self.search_panel.setMaximumWidth(480)
        self.btn_toggle_search.setText("  검색")

    def _get_es_path(self):
        if getattr(sys, 'frozen', False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(os.path.abspath(__file__))
        local_es = os.path.join(base_dir, "es.exe")
        if os.path.exists(local_es): return local_es
        return "es.exe"

    def _everything_search(self):
        query = self.search_input.text().strip()
        if not query:
            self.search_status_label.setText("검색어를 입력하세요")
            return
        self.search_status_label.setText("검색 중...")
        self.search_result_list.clear()
        
        def run_search():
            try:
                es_path = self._get_es_path()
                self.emit_log(f"[DEBUG] es.exe 경로: {es_path}")
                result = subprocess.run([es_path, "-n", "100", query], capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
                try: output = result.stdout.decode('cp949')
                except UnicodeDecodeError: output = result.stdout.decode('utf-8', errors='replace')
                try: stderr = result.stderr.decode('cp949')
                except UnicodeDecodeError: stderr = result.stderr.decode('utf-8', errors='replace')
                
                if stderr:
                    self.search_error_signal.emit(f"Everything 오류: {stderr}")
                    return
                paths = [line.strip() for line in output.split('\n') if line.strip()]
                self.emit_log(f"[Everything] 검색어: {query}, 결과: {len(paths)}개")
                self.search_result_signal.emit(list(paths))
            except FileNotFoundError:
                self.search_error_signal.emit("es.exe를 찾을 수 없습니다.")
            except Exception as e:
                self.search_error_signal.emit(f"검색 오류: {e}")
        
        threading.Thread(target=run_search, daemon=True).start()

    def _display_search_results(self, paths):
        self.search_result_list.clear()
        if not paths:
            self.search_status_label.setText("검색 결과 없음")
            return
        for p in paths:
            icon = "📁" if os.path.isdir(p) else "📄"
            name = os.path.basename(p)
            item = QListWidgetItem(f"{icon} {name}")
            item.setData(Qt.ItemDataRole.UserRole, p)
            item.setToolTip(p)
            self.search_result_list.addItem(item)
        self.search_status_label.setText(f"검색 결과 {len(paths)}개 ↑ 드래그하여 추가")

    def _search_error(self, message):
        self.search_status_label.setText(message)
        self.emit_log(f"[Everything] {message}")

    def _on_search_result_clicked(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            if os.path.isdir(path):
                self.file_browser.navigate_to(path)
                self.current_path_label.setText(f"경로: {path}")
            else:
                parent_dir = os.path.dirname(path)
                self.file_browser.navigate_to(parent_dir)
                self.current_path_label.setText(f"경로: {parent_dir}")

    def _browser_go_up(self):
        self.file_browser.go_up()
        self.current_path_label.setText(f"경로: {self.file_browser.current_path}")

    def _browser_go_home(self):
        if self.browser_home_path and os.path.isdir(self.browser_home_path):
            self.file_browser.navigate_to(self.browser_home_path)
            self.current_path_label.setText(f"경로: {self.browser_home_path}")
            self.emit_log(f"[탐색기] 홈 폴더로 이동: {self.browser_home_path}")
        else:
            JarvisMessageBox.information(self, "홈 폴더", "홈 폴더가 설정되지 않았습니다.")

    def _set_browser_home(self):
        current_path = getattr(self.file_browser, 'current_path', None)
        if current_path and os.path.isdir(current_path):
            self.browser_home_path = current_path
            self.settings_changed.emit()
            self.emit_log(f"[탐색기] 홈 폴더 설정: {current_path}")
            JarvisMessageBox.information(self, "홈 폴더 설정", f"홈 폴더가 설정되었습니다:\n{current_path}")
        else:
            JarvisMessageBox.warning(self, "오류", "현재 폴더를 확인할 수 없습니다.")

    def load_config(self):
        try:
            cfg_path = get_config_path()
            if os.path.exists(cfg_path):
                with open(cfg_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                    self.browser_home_path = config.get('browser_home_path', "")
                    if self.browser_home_path and os.path.isdir(self.browser_home_path):
                         # UI 초기화 후 실행을 위해 지연 호출
                         QTimer.singleShot(500, lambda: self.file_browser.navigate_to(self.browser_home_path))
                         QTimer.singleShot(500, lambda: self.current_path_label.setText(f"경로: {self.browser_home_path}"))
                    
                    # 한비로 메일 설정 로드
                    hanbiro = config.get('hanbiro_mail', {})
                    if hasattr(self, 'input_hanbiro_email'):
                        email = hanbiro.get('email', '')
                        user_id = email.replace('@raeon.co.kr', '') if email else ''
                        self.input_hanbiro_email.setText(user_id)
                        # 비밀번호는 keyring에서 로드
                        import keyring
                        saved_pw = keyring.get_password("TRADIS_MH", "email_password") or ''
                        self.input_hanbiro_password.setText(saved_pw)
                        if email:
                            self.lbl_mail_status.setText(f"Status: Configured ({email})")
        except Exception as e:
            print(f"Config Load Error: {e}")

    def _browser_on_double_click(self, index):
        path = self.file_browser.file_model.filePath(index)
        if os.path.isdir(path):
            self.file_browser.navigate_to(path)
            self.current_path_label.setText(f"경로: {path}")

    def refresh_list_display(self):
        self.list_widget.clear()
        for p in self.move_list_t1:
            icon = "📁" if os.path.isdir(p) else "📄"
            name = os.path.basename(p)
            item = QListWidgetItem(f"{icon} {name}")
            item.setData(Qt.ItemDataRole.UserRole, p)
            self.list_widget.addItem(item)

    def _quick_export_to(self, mode):
        if getattr(self, '_quick_moving', False):
            return   # 이동이 끝나기 전에 다시 누르면 같은 폴더를 두 번 옮기게 된다
        root = self.archiver.import_root if mode == 'import' else self.archiver.export_root
        if not root:
             JarvisMessageBox.warning(self, "오류", f"{'가져오기' if mode == 'import' else '내보내기'} 경로가 설정되지 않았습니다!")
             return

        base_path = self.path_callback() if self.path_callback else ""
        if not base_path: return

        selected_items = self.list_target.selectedItems()
        if not selected_items:
            JarvisMessageBox.information(self, "내보내기", "MOVE TARGET에서 내보낼 폴더를 먼저 선택(클릭)해 주세요.")
            return

        selected_folders = [item.data(Qt.ItemDataRole.UserRole) for item in selected_items if item.data(Qt.ItemDataRole.UserRole) != "(No Folders)"]
        valid_folders = []
        for folder_name in selected_folders:
            path = os.path.join(base_path, folder_name)
            if os.path.isdir(path):
                 parts = folder_name.split('_')
                 if len(parts) >= 2: valid_folders.append((path, folder_name))

        if not valid_folders:
            JarvisMessageBox.warning(self, "오류", "Company_ID 형식의 폴더가 선택되지 않았습니다.")
            return

        # 인덱스에서 캐시 조회 (미준비 시 타겟 스캔 폴백)
        needed_companies = set()
        for _, folder_name in valid_folders:
            needed_companies.add(folder_name.split('_')[0].replace("★", "").strip().upper())
        dir_cache = self._get_dir_cache(root, needed_companies)

        # 유사 매칭을 위한 전체 폴더명 캐시 (1depth만, 빠름)
        full_cache = None
        def _get_full_cache():
            nonlocal full_cache
            if full_cache is None:
                full_cache = self._build_full_cache(root)
            return full_cache

        # 중복/유사 사전 검사
        new_folders = []
        dup_folders = []        # (src_path, folder_name, existing_full_path)
        similar_folders = []    # (src_path, folder_name, similar_company_path, similar_company_name)
        for src_path, folder_name in valid_folders:
            parts = folder_name.split('_')
            comp = parts[0]
            fid = "_".join(parts[1:])
            existing_rel, is_similar = self._find_id_in_company_dir(root, comp, fid, _cache=dir_cache)
            if existing_rel is None:
                # 정확/유사 매칭 모두 실패 → 전체 캐시에서 유사 검색
                existing_rel, is_similar = self._find_id_in_company_dir(root, comp, fid, _cache=_get_full_cache())
            if existing_rel is None:
                # 인덱스는 디스크 캐시 시점 상태라 다른 PC가 그 사이 만든 폴더를 모를 수 있음 →
                # 정확한 경로만 디스크에서 한 번 더 확인해 기존 '병합/새 폴더' 팝업으로 보낸다 (v1.1.77)
                for _c in dict.fromkeys([comp, comp.replace("★", "").strip()]):
                    if _c and os.path.isdir(os.path.join(root, _c, fid)):
                        existing_rel, is_similar = os.path.join(_c, fid), False
                        break
            if existing_rel:
                existing_full = os.path.join(root, existing_rel)
                if is_similar:
                    # 유사 회사 폴더에 같은 BL 존재 → 사용자 확인 필요
                    similar_company_name = os.path.basename(os.path.dirname(existing_full))
                    similar_folders.append((src_path, folder_name, existing_full, similar_company_name))
                else:
                    dup_folders.append((src_path, folder_name, existing_full))
            else:
                new_folders.append((src_path, folder_name))

        # 중복이 있으면 사용자에게 물어보기
        dup_action = None  # "merge" or "new"
        if dup_folders:
            dup_names = [fn for _, fn, _ in dup_folders]
            dup_action = self._show_duplicate_merge_dialog(dup_names)
            # result: "merge" = 병합, "new" = 새 폴더, None = 취소
            if dup_action is None:
                return

        # 유사 회사 폴더가 감지되면 사용자에게 확인 (같은 BL이 유사 폴더에 존재)
        similar_approved = []   # 승인된 유사 매칭 (기존 폴더로 병합)
        similar_new = []        # 거부된 유사 매칭 (새 폴더 생성)
        if similar_folders:
            already_decided = {}  # 같은 회사명 조합 중복 팝업 방지
            for src_path, folder_name, existing_full, similar_name in similar_folders:
                comp = folder_name.split('_')[0]
                decision_key = f"{comp}|{similar_name}"
                if decision_key in already_decided:
                    result = already_decided[decision_key]
                else:
                    result = self._show_similar_company_dialog(comp, similar_name)
                    already_decided[decision_key] = result
                if result == "existing":
                    similar_approved.append((src_path, folder_name, existing_full))
                elif result == "new":
                    similar_new.append((src_path, folder_name))
                # result == None (취소) → 이동하지 않음

        # new_folders의 회사 폴더 매칭 미리 결정 (메인 스레드에서 팝업 처리)
        new_folder_dst = {}  # folder_name → dst_parent
        new_folder_decided = {}  # 같은 회사명 중복 팝업 방지
        remaining_new = []
        for src_path, folder_name in new_folders:
            comp = folder_name.split('_')[0]
            fid = "_".join(folder_name.split('_')[1:])

            existing_company_folder, is_sim = self._find_company_folder(root, comp, _cache=dir_cache)
            if existing_company_folder is None:
                existing_company_folder, is_sim = self._find_company_folder(root, comp, _cache=_get_full_cache())

            if existing_company_folder and not is_sim:
                new_folder_dst[folder_name] = existing_company_folder
                remaining_new.append((src_path, folder_name))
            elif existing_company_folder and is_sim:
                similar_name = os.path.basename(existing_company_folder)
                decision_key = f"{comp}|{similar_name}"
                if decision_key in new_folder_decided:
                    result = new_folder_decided[decision_key]
                else:
                    result = self._show_similar_company_dialog(comp, similar_name)
                    new_folder_decided[decision_key] = result
                if result == "existing":
                    new_folder_dst[folder_name] = existing_company_folder
                    remaining_new.append((src_path, folder_name))
                elif result == "new":
                    remaining_new.append((src_path, folder_name))
                # result == None → 이동하지 않음
            else:
                remaining_new.append((src_path, folder_name))
        new_folders = remaining_new

        from core.safe_move import merge_folder, SourceLeftError
        duplicates = []
        moved_dst_paths = []
        failed = []     # [(폴더명, 사유)] — 완료 창에 표시
        renamed = []    # ["폴더/파일"] — 서버에 다른 내용의 같은 이름이 있어 번호를 붙인 파일

        def _merge_into(src_path, folder_name, existing_full, tag):
            """기존 서버 폴더에 병합 (기존 파일은 덮어쓰지 않는다). 옮겼으면 1, 아니면 0."""
            try:
                try:
                    merged, numbered = merge_folder(src_path, existing_full)
                except SourceLeftError as e:
                    merged, numbered = e.copied, e.renamed
                    failed.append((folder_name, str(e)))
                    self.emit_log(f" -> [{tag}] {folder_name}: {e}")
                for _old, new_name in numbered:
                    renamed.append(f"{folder_name} / {new_name}")
                    self.emit_log(f" -> [{tag}] 같은 이름의 다른 파일이 있어 번호를 붙임: {new_name}")
                moved_dst_paths.append(existing_full)
                self.emit_log(f" -> [{tag} 완료] {folder_name} -> "
                              f"{os.path.basename(os.path.dirname(existing_full))}/"
                              f"{os.path.basename(existing_full)} ({merged}개 파일)")
                return 1
            except Exception as e:
                failed.append((folder_name, str(e)))
                self.emit_log(f" -> [{tag} 실패] {folder_name}: {e}")
                return 0

        def run_move():
            count = 0
            self.emit_log(f"[{mode.upper()} 이동 시작] 대상: {len(valid_folders)}개 폴더")

            # 새 폴더 이동
            for src_path, folder_name in new_folders:
                parts = folder_name.split('_')
                comp = parts[0]
                fid = "_".join(parts[1:])

                # dst_parent는 이동 전 단계에서 미리 결정됨 (new_folders_with_dst)
                dst_parent = new_folder_dst.get(folder_name)
                if not dst_parent:
                    dst_parent = os.path.join(root, comp)

                dst = os.path.join(dst_parent, fid)
                try:
                    os.makedirs(dst_parent, exist_ok=True)
                    if os.path.isdir(dst):
                        # 사전 검사와 이동 사이의 짧은 순간에 폴더가 생긴 경우의 최후 방어 —
                        # 그 안으로 중첩(BL/BL)되지 않게 폴더 이름 전체에 (n) 을 붙인다
                        _n = 1
                        while os.path.exists(f"{dst}({_n})"):
                            _n += 1
                        dst = f"{dst}({_n})"
                        self.emit_log(f" -> [중복 폴더] 서버에 이미 있음 → {os.path.basename(dst)} 로 이동")
                    shutil.move(src_path, dst)
                    count += 1
                    moved_dst_paths.append(dst)
                    self._update_index_after_move(root, comp.replace("★", "").strip().upper(), os.path.basename(dst), dst_parent)
                    self.emit_log(f" -> [이동 성공] {folder_name} -> {os.path.basename(dst_parent)}/{fid}")
                except Exception as e:
                    failed.append((folder_name, str(e)))
                    self.emit_log(f" -> [이동 실패] {folder_name}: {e}")

            # 유사 회사 승인 폴더 이동 (기존 폴더에 병합)
            for src_path, folder_name, existing_full in similar_approved:
                count += _merge_into(src_path, folder_name, existing_full, "유사 병합")

            # 유사 회사 거부 폴더 이동 (새 폴더 생성)
            for src_path, folder_name in similar_new:
                parts = folder_name.split('_')
                comp = parts[0]
                fid = "_".join(parts[1:])
                dst_parent = os.path.join(root, comp)
                dst = os.path.join(dst_parent, fid)
                try:
                    os.makedirs(dst_parent, exist_ok=True)
                    if os.path.isdir(dst):
                        # 사전 검사와 이동 사이의 짧은 순간에 폴더가 생긴 경우의 최후 방어 —
                        # 그 안으로 중첩(BL/BL)되지 않게 폴더 이름 전체에 (n) 을 붙인다
                        _n = 1
                        while os.path.exists(f"{dst}({_n})"):
                            _n += 1
                        dst = f"{dst}({_n})"
                        self.emit_log(f" -> [중복 폴더] 서버에 이미 있음 → {os.path.basename(dst)} 로 이동")
                    shutil.move(src_path, dst)
                    count += 1
                    moved_dst_paths.append(dst)
                    self._update_index_after_move(root, comp.replace("★", "").strip().upper(), os.path.basename(dst), dst_parent)
                    self.emit_log(f" -> [새 폴더] {folder_name} -> {comp}/{fid}")
                except Exception as e:
                    failed.append((folder_name, str(e)))
                    self.emit_log(f" -> [이동 실패] {folder_name}: {e}")

            # 중복 폴더 처리
            for src_path, folder_name, existing_full in dup_folders:
                parts = folder_name.split('_')
                comp = parts[0]
                fid = "_".join(parts[1:])
                if dup_action == "merge":
                    count += _merge_into(src_path, folder_name, existing_full, "병합")
                else:
                    # 새 폴더로 생성: 폴더명(1), (2), ...
                    dst_parent = os.path.dirname(existing_full)
                    base_fid = fid
                    n = 1
                    while True:
                        new_fid = f"{base_fid}({n})"
                        new_dst = os.path.join(dst_parent, new_fid)
                        if not os.path.exists(new_dst):
                            break
                        n += 1
                    try:
                        shutil.move(src_path, new_dst)
                        count += 1
                        moved_dst_paths.append(new_dst)
                        self.emit_log(f" -> [새 폴더] {folder_name} -> {comp}/{new_fid}")
                    except Exception as e:
                        failed.append((folder_name, str(e)))
                        self.emit_log(f" -> [새 폴더 실패] {folder_name}: {e}")

            import time
            time.sleep(0.3)
            return count

        def run_and_report():
            count = 0
            try:
                count = run_move()
            except Exception as e:
                failed.append(("이동 작업", str(e)))
                self.emit_log(f"[이동 중단] {e}")
            finally:
                # 어떤 경우에도 완료 신호는 보낸다 (버튼 잠금 해제 + 결과 안내)
                self.quick_export_complete_signal.emit(
                    count, duplicates, valid_folders, moved_dst_paths, failed, renamed)

        self._set_quick_moving(True)
        threading.Thread(target=run_and_report, daemon=True).start()

    def _set_quick_moving(self, moving):
        """서버 이동 중에는 수입·수출 버튼을 잠근다."""
        self._quick_moving = moving
        for name in ('btn_to_import', 'btn_to_export'):
            btn = getattr(self, name, None)
            if btn is not None:
                btn.setEnabled(not moving)

    def _show_duplicate_merge_dialog(self, dup_names):
        """중복 폴더 발견 시 병합/새 폴더/취소 선택 다이얼로그

        Returns:
            "merge": 병합, "new": 새 폴더, None: 취소
        """
        names_text = "\n".join(f"  • {n}" for n in dup_names[:5])
        if len(dup_names) > 5:
            names_text += f"\n  ... 외 {len(dup_names) - 5}건"

        msg = f"이미 동일한 폴더가 {len(dup_names)}건 있습니다.\n\n{names_text}"

        dlg = JarvisMessageBox(self, "중복 폴더 발견", msg, JarvisMessageBox.Question)
        dlg.add_button("취소", "reject", "gray")
        dlg.add_button("새 폴더", "new", "gray")
        dlg.add_button("병합", "merge", "cyan")
        dlg.exec()
        result = dlg.result_value
        dlg.deleteLater()

        if result == "merge":
            return "merge"
        elif result == "new":
            return "new"
        else:
            return None

    def _show_similar_company_dialog(self, current_name, similar_name):
        """유사 회사 폴더 감지 시 사용자 확인 다이얼로그

        Returns:
            "existing": 기존 폴더에 이동, "new": 새 폴더 생성, None: 취소
        """
        msg = (f"'{current_name}'과 유사한 폴더가 있습니다.\n\n"
               f"  기존 폴더: {similar_name}\n\n"
               f"기존 폴더에 이동할까요?")

        dlg = JarvisMessageBox(self, "유사 폴더 감지", msg, JarvisMessageBox.Question)
        dlg.add_button("취소", "reject", "gray")
        dlg.add_button("새 폴더", "new", "gray")
        dlg.add_button("기존 폴더", "existing", "cyan")
        dlg.exec()
        result = dlg.result_value
        dlg.deleteLater()

        if result == "existing":
            return "existing"
        elif result == "new":
            return "new"
        else:
            return None

    def _on_quick_export_complete(self, count, duplicates, moved_folders, moved_dst_paths=None,
                                  failed=None, renamed=None):
        self._set_quick_moving(False)
        self.emit_log(f"[DEBUG] _on_quick_export_complete 호출됨: count={count}")
        for src_path, _ in moved_folders:
            if src_path in self.move_list_t1: self.move_list_t1.remove(src_path)
        self.refresh_list_display()
        self.refresh_targets()
        
        if count > 0: msg = f"{count}개의 폴더를 성공적으로 이동했습니다."
        else: msg = "이동된 폴더가 없습니다."
        if duplicates: msg += f"\n\n[중복 대량 제외] {len(duplicates)}건"
        if failed:
            msg += f"\n\n확인이 필요한 폴더 {len(failed)}건 (원본은 그대로 있습니다)\n"
            msg += "\n".join(f"  • {n}: {reason}" for n, reason in failed[:5])
            if len(failed) > 5: msg += f"\n  ... 외 {len(failed) - 5}건"
        if renamed:
            msg += (f"\n\n서버에 이름은 같고 내용이 다른 파일이 있어 {len(renamed)}개에 번호를 붙였습니다\n")
            msg += "\n".join(f"  • {n}" for n in renamed[:5])
            if len(renamed) > 5: msg += f"\n  ... 외 {len(renamed) - 5}개"
        
        # JarvisMessageBox 커스텀 사용: 폴더 열기 버튼 추가
        dlg = JarvisMessageBox(self, "일부 확인 필요" if failed else "작업 완료", msg,
                               JarvisMessageBox.Warning if failed else JarvisMessageBox.Information)
        dlg.add_button("확인", "accept", "cyan")
        if moved_dst_paths and count > 0:
            dlg.add_button("폴더 열기", "open_folder", "orange")
        dlg.exec()
        
        if dlg.result_value == "open_folder" and moved_dst_paths:
            path = os.path.normpath(moved_dst_paths[0])
            try:
                os.startfile(path)
            except Exception as e:
                self.emit_log(f"[오류] 폴더 열기 실패: {e}")



    # ── 디렉토리 인덱스 (Everything 방식: 사전 구축 + 디스크 캐시) ──

    def _get_index_path(self, root):
        """인덱스 저장 경로"""
        import hashlib
        key = hashlib.md5(root.encode('utf-8')).hexdigest()[:12]
        return os.path.join(os.path.dirname(get_config_path()), f"dir_index_{key}.json")

    def start_background_indexing(self, root):
        """백그라운드에서 디렉토리 인덱스 구축 (프로그램 시작 시 호출)"""
        if not root or not os.path.isdir(root):
            return
        # 1) 디스크 캐시가 있으면 즉시 로드
        idx_path = self._get_index_path(root)
        if os.path.exists(idx_path):
            try:
                with open(idx_path, 'r', encoding='utf-8') as f:
                    saved = json.load(f)
                # JSON은 set 미지원 → list로 저장/set으로 복원
                company_map = {k: (v[0], set(v[1])) for k, v in saved.items()}
                with self._dir_index_lock:
                    self._dir_index[root] = company_map
                    self._dir_index_ready[root] = True
            except Exception:
                pass
        # 2) 백그라운드에서 최신 인덱스 갱신
        threading.Thread(target=self._rebuild_index, args=(root,), daemon=True).start()

    def _rebuild_index(self, root):
        """전체 디렉토리 스캔 후 인덱스 저장"""
        company_map = {}
        try:
            root_items = []
            with os.scandir(root) as entries:
                for entry in entries:
                    if not entry.is_dir(follow_symlinks=False): continue
                    root_items.append((entry.name, entry.path))
                    clean = entry.name.replace("★", "").strip().upper()
                    try:
                        children = {e.name for e in os.scandir(entry.path)}
                    except (PermissionError, OSError):
                        children = set()
                    if clean not in company_map:
                        company_map[clean] = (entry.path, children)
            for folder, folder_path in root_items:
                try:
                    with os.scandir(folder_path) as sub_entries:
                        for sub_entry in sub_entries:
                            if not sub_entry.is_dir(follow_symlinks=False): continue
                            clean_sub = sub_entry.name.replace("★", "").strip().upper()
                            if clean_sub not in company_map:
                                try:
                                    sub_children = {e.name for e in os.scandir(sub_entry.path)}
                                except (PermissionError, OSError):
                                    sub_children = set()
                                company_map[clean_sub] = (sub_entry.path, sub_children)
                except (PermissionError, OSError):
                    continue
        except (OSError, AttributeError):
            pass
        # 메모리 인덱스 업데이트
        with self._dir_index_lock:
            self._dir_index[root] = company_map
            self._dir_index_ready[root] = True
        # 디스크에 저장 (다음 실행 시 즉시 로드)
        try:
            idx_path = self._get_index_path(root)
            os.makedirs(os.path.dirname(idx_path), exist_ok=True)
            serializable = {k: (v[0], list(v[1])) for k, v in company_map.items()}
            with open(idx_path, 'w', encoding='utf-8') as f:
                json.dump(serializable, f, ensure_ascii=False)
        except Exception:
            pass

    def _get_dir_cache(self, root, needed_companies=None):
        """인덱스에서 캐시 반환. 인덱스 미준비 시 타겟 스캔 폴백."""
        with self._dir_index_lock:
            if self._dir_index_ready.get(root):
                return self._dir_index[root]
        # 폴백: 필요한 회사만 타겟 스캔
        if needed_companies:
            return self._build_targeted_cache(root, needed_companies)
        return self._build_full_cache(root)

    def _build_targeted_cache(self, root, needed_companies):
        """필요한 회사만 타겟 스캔 (인덱스 미준비 시 폴백). needed_companies=None이면 전체 스캔."""
        company_map = {}
        scan_all = needed_companies is None
        remaining = set() if scan_all else set(needed_companies)
        try:
            root_items = []
            with os.scandir(root) as entries:
                for entry in entries:
                    if not entry.is_dir(follow_symlinks=False): continue
                    clean = entry.name.replace("★", "").strip().upper()
                    root_items.append((clean, entry.path))
                    if scan_all or clean in remaining:
                        try:
                            children = {e.name for e in os.scandir(entry.path)}
                        except (PermissionError, OSError):
                            children = set()
                        company_map[clean] = (entry.path, children)
                        remaining.discard(clean)
            if scan_all or remaining:
                for _, folder_path in root_items:
                    if not scan_all and not remaining: break
                    try:
                        with os.scandir(folder_path) as sub_entries:
                            for sub_entry in sub_entries:
                                if not scan_all and not remaining: break
                                if not sub_entry.is_dir(follow_symlinks=False): continue
                                clean_sub = sub_entry.name.replace("★", "").strip().upper()
                                if scan_all or clean_sub in remaining:
                                    try:
                                        sub_children = {e.name for e in os.scandir(sub_entry.path)}
                                    except (PermissionError, OSError):
                                        sub_children = set()
                                    company_map[clean_sub] = (sub_entry.path, sub_children)
                                    remaining.discard(clean_sub)
                    except (PermissionError, OSError):
                        continue
        except (OSError, AttributeError):
            pass
        return company_map

    def _build_full_cache(self, root):
        """전체 스캔 (폴백용) — 경량: 폴더명만 수집, children은 필요 시 지연 로드"""
        company_map = {}
        try:
            # 1depth: 회사 폴더
            with os.scandir(root) as entries:
                for entry in entries:
                    if not entry.is_dir(follow_symlinks=False): continue
                    clean = entry.name.replace("★", "").strip().upper()
                    company_map[clean] = (entry.path, None)  # children은 None (지연 로드)
            # 2depth: 하위 회사 폴더
            for clean_key, (folder_path, _) in list(company_map.items()):
                try:
                    with os.scandir(folder_path) as sub_entries:
                        for sub_entry in sub_entries:
                            if not sub_entry.is_dir(follow_symlinks=False): continue
                            clean_sub = sub_entry.name.replace("★", "").strip().upper()
                            if clean_sub not in company_map:
                                company_map[clean_sub] = (sub_entry.path, None)
                except (PermissionError, OSError):
                    continue
        except (OSError, AttributeError):
            pass
        return company_map

    def _update_index_after_move(self, root, company_clean, fid, dst_parent):
        """이동 후 인덱스 부분 업데이트 (전체 재스캔 불필요)"""
        with self._dir_index_lock:
            if root not in self._dir_index:
                return
            idx = self._dir_index[root]
            if company_clean in idx:
                folder_path, children = idx[company_clean]
                children.add(fid)
            else:
                idx[company_clean] = (dst_parent, {fid})

    # ─── 선적서류 자동 검색 ───

    @staticmethod
    def _bl_match_in_text(bl_upper, text):
        """텍스트에서 BL번호 매칭 (정확 매칭 + 괄호 내 유사 매칭)"""
        import re
        from core.utils import is_similar_id
        text_upper = text.upper()
        # 1차: 정확 포함 매칭
        if bl_upper in text_upper:
            return True
        # 1-2차: 기호(-, _, 공백 등)만 다른 경우 — NUS-E4250719 ↔ NUSE4250719
        # 날짜 모양 번호(2026.10.09)가 다른 파일의 날짜에 걸리지 않도록 영문자가 있는 6자 이상만
        bl_plain = re.sub(r'[^A-Z0-9]', '', bl_upper)
        if (len(bl_plain) >= 6 and re.search(r'[A-Z]', bl_plain)
                and bl_plain in re.sub(r'[^A-Z0-9]', '', text_upper)):
            return True
        # 2차: 괄호 안의 ID를 추출하여 유사 매칭
        paren_ids = re.findall(r'\(([A-Za-z0-9]+)\)', text)
        for pid in paren_ids:
            if is_similar_id(bl_upper, pid.upper()):
                return True
        return False

    def scan_shipping_docs_for_bl(self, bl_number):
        """선적서류폴더에서 BL번호가 포함된 폴더/파일 검색 (실시간 스캔)

        Returns: [(이동대상경로, 매칭유형'folder'|'file'|'rootfile')] 또는 빈 리스트
          folder/file — 이동 대상은 폴더 (그 폴더 전체가 옮겨진다)
          rootfile    — 선적서류 폴더 바로 아래 낱개 파일. 그 파일 하나만 옮긴다
                        (폴더 전체 = 선적서류 폴더 자체이므로 폴더는 절대 대상이 아니다)
        """
        shipping_root = getattr(self.archiver, 'export_docs_root', '')
        if not shipping_root or not os.path.exists(shipping_root):
            return []

        # 정규화된 shipping_root (자기 자신 매칭 방지용)
        shipping_root_norm = os.path.normpath(shipping_root)

        # 감시폴더(target directory)를 스캔에서 제외
        exclude_path = self.path_callback() if self.path_callback else ""
        if exclude_path:
            exclude_path = os.path.normpath(exclude_path)

        # 선적서류 폴더에는 분할 표기가 없다 — B/L 본체로 찾는다
        from core.utils import split_base_id
        bl_upper = split_base_id(bl_number).upper()
        results = []
        seen_folders = set()
        max_depth = 4  # depth 3까지 포함 (0-indexed)

        for root_dir, dirs, files in os.walk(shipping_root):
            root_norm = os.path.normpath(root_dir)

            # 감시폴더 및 하위 폴더 제외
            if exclude_path and root_norm.lower().startswith(exclude_path.lower()):
                dirs.clear()
                continue

            depth = root_dir.replace(shipping_root, '').count(os.sep)
            if depth >= max_depth:
                dirs.clear()
                continue

            # [안전장치] shipping_root 자체는 절대 이동 대상이 될 수 없음
            # 바로 아래 낱개 파일은 그 파일 하나만 후보로 올린다 (root 자체는 후보 아님)
            if root_norm.lower() == shipping_root_norm.lower():
                for f in files:
                    if self._is_junk_file(f):
                        continue
                    if self._bl_match_in_text(bl_upper, f):
                        results.append((os.path.join(root_dir, f), 'rootfile'))
                continue

            # 폴더명에 BL 포함 (정확 매칭 + 유사 매칭)
            folder_name = os.path.basename(root_dir)
            if root_dir not in seen_folders and self._bl_match_in_text(bl_upper, folder_name):
                results.append((root_dir, 'folder'))
                seen_folders.add(root_dir)
                # 이 폴더 전체가 옮겨지므로 안쪽은 따로 후보로 올리지 않는다
                # (바깥을 옮긴 뒤 안쪽을 또 옮기려다 "경로를 찾을 수 없습니다" 가 났다)
                dirs.clear()
                continue

            # 파일명에 BL 포함 → 부모 폴더를 이동 대상으로
            for f in files:
                if root_dir not in seen_folders and self._bl_match_in_text(bl_upper, f):
                    results.append((root_dir, 'file'))
                    seen_folders.add(root_dir)
                    dirs.clear()  # 폴더 전체가 옮겨진다 — 안쪽 중복 후보 방지
                    break

        results = [(p, t) for p, t in results if os.path.exists(p)]
        return results

    def _show_shipping_docs_dialog(self, bl_number, matches, target_folder):
        """선적서류 발견 팝업 (JarvisMessageBox Frosted Glass 스타일)

        Returns:
            (action, selected_matches) — action: "folder"|"extract"|None, selected: 선택된 매칭 리스트
        """
        from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QCheckBox,
                                     QLabel, QWidget, QGraphicsDropShadowEffect)
        from PyQt6.QtGui import QFont

        dlg = QDialog(self)
        dlg.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        dlg.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        dlg.setMinimumWidth(480)

        # Frosted Glass 컨테이너
        container = QWidget(dlg)
        container.setObjectName("shipping_dlg")
        container.setStyleSheet("""
            #shipping_dlg {
                background-color: rgba(45, 50, 60, 230);
                border: 1px solid #40464e;
                border-radius: 20px;
            }
        """)

        shadow = QGraphicsDropShadowEffect(dlg)
        shadow.setBlurRadius(30)
        shadow.setXOffset(0)
        shadow.setYOffset(5)
        shadow.setColor(Qt.GlobalColor.black)
        container.setGraphicsEffect(shadow)

        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 28, 24, 20)
        layout.setSpacing(12)

        # 타이틀
        title = QLabel("선적서류 발견")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        title.setStyleSheet("color: #ffffff; background: transparent;")
        layout.addWidget(title)

        subtitle = QLabel(f"{bl_number} 관련 ({len(matches)}건)")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setFont(QFont("Segoe UI", 10))
        subtitle.setStyleSheet("color: rgba(255, 255, 255, 0.7); background: transparent;")
        layout.addWidget(subtitle)

        layout.addSpacing(6)

        # 체크박스 목록
        checkboxes = []
        for path, match_type in matches:
            folder_name = os.path.basename(path)
            cb = QCheckBox(f"  {folder_name}")
            cb.setChecked(True)
            cb.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
            cb.setStyleSheet("QCheckBox { color: #ffffff; background: transparent; spacing: 8px; }"
                             "QCheckBox::indicator { width: 16px; height: 16px; }")
            layout.addWidget(cb)

            path_label = QLabel(f"     {path}")
            path_label.setFont(QFont("Segoe UI", 8))
            path_label.setStyleSheet("color: rgba(255, 255, 255, 0.4); background: transparent;")
            path_label.setWordWrap(True)
            layout.addWidget(path_label)

            checkboxes.append((cb, path, match_type))

        layout.addSpacing(10)

        # 버튼
        result = {"action": None}
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        def make_btn(text, value, is_primary=False):
            from PyQt6.QtWidgets import QPushButton
            btn = QPushButton(text)
            btn.setFixedHeight(42)
            btn.setMinimumWidth(100)
            btn.setFont(QFont("Segoe UI", 10, QFont.Weight.Medium))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if is_primary:
                btn.setStyleSheet("""
                    QPushButton {
                        background-color: rgba(30, 35, 45, 200);
                        border: 2px solid #00d4ff; border-radius: 12px;
                        color: #00d4ff; padding: 8px 20px;
                    }
                    QPushButton:hover { background-color: rgba(0, 212, 255, 40); border-color: #00ffff; color: #00ffff; }
                    QPushButton:pressed { background-color: rgba(0, 212, 255, 80); }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        background-color: rgba(100, 105, 115, 180);
                        border: 1px solid #585c64; border-radius: 12px;
                        color: #ffffff; padding: 8px 20px;
                    }
                    QPushButton:hover { background-color: rgba(120, 125, 135, 200); }
                    QPushButton:pressed { background-color: rgba(80, 85, 95, 200); }
                """)
            btn.clicked.connect(lambda: (result.update({"action": value}), dlg.accept()) if value else dlg.reject())
            return btn

        btn_row.addWidget(make_btn("취소", None))
        btn_row.addWidget(make_btn("파일만 꺼내기", "extract"))
        btn_row.addWidget(make_btn("폴더째로", "folder", is_primary=True))
        layout.addLayout(btn_row)

        dlg.exec()

        action = result["action"]
        selected = [(p, t) for cb, p, t in checkboxes if cb.isChecked()] if action else []
        dlg.deleteLater()
        if action:
            return action, selected
        return None, []

    def move_shipping_docs(self, matches, target_folder, mode="folder"):
        """선적서류를 감시폴더의 BL 폴더로 이동

        Returns: 실패한 항목 리스트 [(이름, 사유)]
        """
        # [안전장치] 선적서류 루트 자체는 이동 금지 (중요 루트 보호)
        shipping_root = getattr(self.archiver, 'export_docs_root', '')
        shipping_root_norm = os.path.normpath(shipping_root).lower() if shipping_root else ""
        target_norm = os.path.normpath(target_folder).lower()

        failed = []  # [(name, reason)]
        safe_matches = []
        for src_path, match_type in matches:
            src_norm = os.path.normpath(src_path).lower()
            if shipping_root_norm and src_norm == shipping_root_norm:
                self.emit_log(f" -> [선적서류 이동 차단] 루트 폴더 이동 시도 감지: {src_path}")
                failed.append((os.path.basename(src_path), "루트 폴더 이동 차단"))
                continue
            if src_norm == target_norm:
                self.emit_log(f" -> [선적서류 이동 차단] 대상 폴더와 동일: {src_path}")
                failed.append((os.path.basename(src_path), "대상 폴더와 동일"))
                continue
            # 대상 폴더의 상위로 이동 시도 방지
            if target_norm.startswith(src_norm + os.sep):
                self.emit_log(f" -> [선적서류 이동 차단] 대상의 상위 폴더 이동 시도: {src_path}")
                failed.append((os.path.basename(src_path), "대상 상위 폴더 이동 차단"))
                continue
            safe_matches.append((src_path, match_type))

        moved_count = 0
        for src_path, match_type in safe_matches:
            name = os.path.basename(src_path)
            try:
                if match_type == 'rootfile':
                    # 선적서류 폴더 바로 아래 낱개 파일 — 파일 하나만 옮긴다
                    if not os.path.isfile(src_path):
                        failed.append((name, "파일을 찾을 수 없음"))
                        continue
                    errs = self._move_one(src_path, target_folder)
                elif mode == "extract":
                    errs = self._move_items(src_path, target_folder)
                    self._remove_if_empty(src_path)
                else:
                    dest = os.path.join(target_folder, name)
                    if os.path.exists(dest):
                        dest = get_unique_filename(dest)
                    try:
                        # 폴더째로 한 번에 — 되거나 아예 안 되거나 (반쯤 복사된 상태 없음)
                        os.rename(src_path, dest)
                        errs = []
                    except OSError:
                        # 안에 열린 파일이 있으면 폴더째 이동이 막힌다 → 하나씩 옮기고
                        # 열린 파일만 남긴다
                        os.makedirs(dest, exist_ok=True)
                        errs = self._move_items(src_path, dest)
                        self._remove_if_empty(src_path)
                if errs:
                    failed.extend(errs)
                    self.emit_log(f" -> [선적서류] {name}: {len(errs)}개 파일은 옮기지 못함 "
                                  f"({', '.join(n for n, _ in errs[:5])})")
                else:
                    self.emit_log(f" -> [선적서류] 이동 완료: {name}")
                moved_count += 1
            except Exception as e:
                self.emit_log(f" -> [선적서류 이동 실패] {name}: {e}")
                failed.append((name, f"이동 실패: {e}"))

        self.last_shipping_moved = moved_count
        return failed

    @staticmethod
    def _is_junk_file(name):
        """옮기지 않을 파일 — 열린 오피스 문서의 잠금 파일(~$…), 탐색기 부산물"""
        low = name.lower()
        return name.startswith('~$') or low in ('thumbs.db', 'desktop.ini')

    def _move_one(self, src, dest_dir):
        """파일·폴더 하나를 dest_dir 로 옮긴다. 실패한 항목 [(이름, 사유)] 반환.

        다른 프로그램이 열고 있어 옮길 수 없는 파일은 복사해 두고 원본을 남긴다.
        """
        name = os.path.basename(src)
        dest = os.path.join(dest_dir, name)
        if os.path.exists(dest):
            dest = get_unique_filename(dest)
        is_dir = os.path.isdir(src)
        try:
            if is_dir:
                os.rename(src, dest)  # 폴더는 되거나 아예 안 되거나
            else:
                shutil.move(src, dest)
            return []
        except Exception:
            pass
        if is_dir:
            # 폴더 안 어딘가에 열린 파일 — 안으로 들어가 하나씩
            try:
                os.makedirs(dest, exist_ok=True)
            except OSError as e:
                return [(name, f"옮기지 못함: {e}")]
            errs = self._move_items(src, dest)
            self._remove_if_empty(src)
            return errs
        try:
            if not os.path.exists(dest):
                shutil.copy2(src, dest)
            return [(name, "다른 프로그램에서 열려 있어 복사만 했습니다. 원본은 닫은 뒤 직접 지워 주세요.")]
        except Exception as e:
            return [(name, f"열려 있어 옮기지 못했습니다: {e}")]

    def _move_items(self, src_dir, dest_dir):
        """src_dir 안의 모든 파일·하위 폴더를 dest_dir 로 하나씩 옮긴다 (잠금 파일 제외)"""
        errs = []
        try:
            items = os.listdir(src_dir)
        except OSError as e:
            return [(os.path.basename(src_dir), f"폴더를 열 수 없음: {e}")]
        for item in items:
            if self._is_junk_file(item):
                continue
            errs.extend(self._move_one(os.path.join(src_dir, item), dest_dir))
        return errs

    def _remove_if_empty(self, folder):
        """내용을 다 옮긴 폴더 정리 — 탐색기 부산물만 남았으면 지우고 빈 폴더 삭제.
        열린 파일(잠금 파일 포함)이 남아 있으면 폴더는 그대로 둔다."""
        try:
            for n in os.listdir(folder):
                if n.lower() in ('thumbs.db', 'desktop.ini'):
                    try:
                        os.remove(os.path.join(folder, n))
                    except OSError:
                        pass
            os.rmdir(folder)
        except OSError:
            pass

    def _find_similar_company_key(self, cache, clean_company, threshold=0.80):
        """캐시에서 유사 회사명 검색 (자모 분해 기반, OCR 오인식 대응)"""
        from core.utils import company_name_similarity
        best_key, best_ratio = None, 0.0
        for key in cache:
            ratio = company_name_similarity(clean_company, key)
            if ratio > best_ratio:
                best_ratio = ratio
                best_key = key
        if best_ratio >= threshold:
            return best_key
        return None

    def _lazy_load_children(self, cache, key):
        """캐시 항목의 children이 None이면 지연 로드"""
        entry = cache.get(key)
        if entry:
            folder_path, children = entry
            if children is None:
                try:
                    children = {e.name for e in os.scandir(folder_path)}
                except (PermissionError, OSError):
                    children = set()
                cache[key] = (folder_path, children)
            return folder_path, children
        return None, set()

    def _find_id_in_company_dir(self, root, company, target_id, _cache=None):
        """BL 중복 검사. 반환: (rel_path, is_similar) 또는 (None, False)"""
        cache = _cache or self._get_dir_cache(root)
        clean_company = company.replace("★", "").strip().upper()
        # 1차: 정확 매칭
        entry = cache.get(clean_company)
        if entry:
            folder_path, children = self._lazy_load_children(cache, clean_company)
            if target_id in children:
                return os.path.relpath(os.path.join(folder_path, target_id), root), False
        # 2차: 유사 회사명에서 같은 BL 검색
        similar_key = self._find_similar_company_key(cache, clean_company)
        if similar_key and similar_key != clean_company:
            folder_path, children = self._lazy_load_children(cache, similar_key)
            if target_id in children:
                return os.path.relpath(os.path.join(folder_path, target_id), root), True
        return None, False

    def _find_company_folder(self, root, company, _cache=None):
        """회사 폴더 검색. 반환: (folder_path, is_similar) 또는 (None, False)"""
        cache = _cache or self._get_dir_cache(root)
        clean_company = company.replace("★", "").strip().upper()
        # 1차: 정확 매칭
        entry = cache.get(clean_company)
        if entry:
            return entry[0], False
        # 2차: 유사 회사명 매칭
        similar_key = self._find_similar_company_key(cache, clean_company)
        if similar_key:
            entry = cache.get(similar_key)
            if entry:
                return entry[0], True
        return None, False

    def set_root(self, mode):
        d = QFileDialog.getExistingDirectory(self, f"Select {mode.upper()} Root")
        if d:
            if mode == 'import':
                self.archiver.import_root = d
                self.lbl_imp_root.setText(d)
                self.lbl_imp_root.setStyleSheet("color: #00aaaa; font-size: 8pt;")
                self.start_background_indexing(d)
            elif mode == 'export':
                self.archiver.export_root = d
                self.lbl_exp_root.setText(d)
                self.lbl_exp_root.setStyleSheet("color: #00aaaa; font-size: 8pt;")
                self.start_background_indexing(d)
            elif mode == 'export_docs':
                self.archiver.export_docs_root = d
                self.lbl_exp_docs_root.setText(d)
                self.lbl_exp_docs_root.setStyleSheet("color: #00aaaa; font-size: 8pt;")
            self.settings_changed.emit()

    def emit_log(self, msg):
        if self.archiver and hasattr(self.archiver, 'log_callback') and self.archiver.log_callback:
            self.archiver.log_callback(msg)
        else:
            print(f"[FileManager Log] {msg}")

    def _on_admin_unlock(self):
        """관리자 비밀번호 검증"""
        from version import verify_admin_password
        pw = self.input_admin_pw.text().strip()
        if not pw:
            JarvisMessageBox.warning(self, "오류", "비밀번호를 입력해주세요.")
            return

        if verify_admin_password(pw):
            self.license_tier = "admin"
            self.lbl_admin_status.setText("Status: Admin ✓")
            self.lbl_admin_status.setStyleSheet("color: #ff88ff; font-size: 8pt;")
            self.input_admin_pw.setEnabled(False)
            self.btn_admin_unlock.setEnabled(False)
            self.admin_unlocked.emit()
            JarvisMessageBox.information(self, "관리자 모드", "관리자 모드가 활성화되었습니다.")
        else:
            JarvisMessageBox.warning(self, "오류", "비밀번호가 올바르지 않습니다.")
            self.input_admin_pw.clear()

    def _on_card_sheet_sync_toggled(self, on: bool):
        """카드 → 시트 동기화 on/off 저장. 켜면 즉시 한 번 동기화를 예약한다."""
        try:
            from core.config import set_card_sheet_sync_enabled
            set_card_sheet_sync_enabled(on)
            self.emit_log(f"[시트] 카드 동기화 {'켜짐' if on else '꺼짐'}")
            mw = self.window()
            if on and hasattr(mw, '_schedule_card_sheet_sync'):
                mw._schedule_card_sheet_sync()
        except Exception as e:
            self.emit_log(f"[시트] 설정 저장 실패: {e}")

    def _save_hanbiro_settings(self):
        """한비로 메일 설정 저장"""
        user_id = self.input_hanbiro_email.text().strip()
        password = self.input_hanbiro_password.text()
        
        if not user_id or not password:
            JarvisMessageBox.warning(self, "오류", "ID와 비밀번호를 모두 입력해주세요.")
            return
        
        # ID에 도메인 자동 추가
        email = f"{user_id}@raeon.co.kr"
        
        try:
            config = {}
            cfg_path = get_config_path()
            if os.path.exists(cfg_path):
                with open(cfg_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)

            # 비밀번호는 keyring에 저장 (config.json에 저장하지 않음)
            import keyring
            keyring.set_password("TRADIS_MH", "email_password", password)

            # 원자적 저장 (잘라 쓰는 중 종료되면 config.json 전체가 깨지던 문제)
            from core.config import update_config
            update_config(hanbiro_mail={
                'imap_server': 'raeon.hanbiro.net',
                'imap_port': 993,
                'email': email
            })
            
            self.lbl_mail_status.setText(f"Status: Saved ({email})")
            self.lbl_mail_status.setStyleSheet("color: #00ff88; font-size: 8pt;")
            self.emit_log(f"[Mail] Hanbiro settings saved: {email}")
            JarvisMessageBox.information(self, "저장 완료", "한비로 메일 설정이 저장되었습니다.")
            
        except Exception as e:
            JarvisMessageBox.warning(self, "오류", f"저장 실패: {e}")
    
    def _test_hanbiro_connection(self):
        """한비로 IMAP 연결 테스트"""
        user_id = self.input_hanbiro_email.text().strip()
        password = self.input_hanbiro_password.text()
        
        if not user_id or not password:
            JarvisMessageBox.warning(self, "오류", "ID와 비밀번호를 먼저 입력해주세요.")
            return
        
        # ID에 도메인 자동 추가
        email = f"{user_id}@raeon.co.kr"
        
        self.lbl_mail_status.setText("Status: Testing connection...")
        self.lbl_mail_status.setStyleSheet("color: #ffaa00; font-size: 8pt;")
        QApplication.processEvents()
        
        # 동기 방식으로 테스트 (UI가 잠깐 멈출 수 있음)
        import imaplib
        import socket
        socket.setdefaulttimeout(10)  # 10초 타임아웃
        
        try:
            mail = imaplib.IMAP4_SSL('raeon.hanbiro.net', 993)
            mail.login(email, password)
            mail.logout()
            
            # 성공
            self.lbl_mail_status.setText(f"Status: Connected ({email})")
            self.lbl_mail_status.setStyleSheet("color: #00ff88; font-size: 8pt;")
            self.emit_log(f"[Mail] Connection test successful: {email}")
            JarvisMessageBox.information(self, "연결 성공", "한비로 메일 서버 연결에 성공했습니다!")
            
        except Exception as e:
            # 실패
            self.lbl_mail_status.setText(f"Status: Connection failed")
            self.lbl_mail_status.setStyleSheet("color: #ff4444; font-size: 8pt;")
            self.emit_log(f"[Mail] Connection test failed: {e}")
            JarvisMessageBox.warning(self, "연결 실패", f"연결 실패: {e}")
        
        finally:
            socket.setdefaulttimeout(None)
    
    def _on_test_complete(self, success, message, email):
        """연결 테스트 결과 처리"""
        if success:
            self.lbl_mail_status.setText(f"Status: Connected ({email})")
            self.lbl_mail_status.setStyleSheet("color: #00ff88; font-size: 8pt;")
            self.emit_log(f"[Mail] Connection test successful: {email}")
            JarvisMessageBox.information(self, "연결 성공", "한비로 메일 서버 연결에 성공했습니다!")
        else:
            self.lbl_mail_status.setText(f"Status: Connection failed")
            self.lbl_mail_status.setStyleSheet("color: #ff4444; font-size: 8pt;")
            self.emit_log(f"[Mail] Connection test failed: {message}")
            JarvisMessageBox.warning(self, "연결 실패", f"연결 실패: {message}")

    def _show_mail_list_context_menu(self, pos):
        """수출 요청 목록 우클릭 메뉴"""
        item = self.export_mail_list.itemAt(pos)
        if not item:
            return
        
        menu = QMenu(self)
        delete_action = QAction("❌ 목록에서 삭제", self)
        delete_action.triggered.connect(lambda: self._delete_mail_list_item(item))
        menu.addAction(delete_action)
        menu.exec(self.export_mail_list.mapToGlobal(pos))
        
    def _delete_mail_list_item(self, item):
        """목록에서 항목 삭제"""
        row = self.export_mail_list.row(item)
        self.export_mail_list.takeItem(row)
        # 삭제 후 시그널 발생 (연동 데이터 초기화용)
        self.item_deleted.emit()

    def _preconnect_imap(self):
        """정산서 우클릭 시 IMAP 사전 연결 (메뉴 표시 동안 백그라운드)"""
        def do_preconnect():
            try:
                import json
                config_path = get_config_path()
                with open(config_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                hanbiro = config.get('hanbiro_mail', {})
                email_addr = hanbiro.get('email', '')
                imap_server = hanbiro.get('imap_server', 'raeon.hanbiro.net')
                import keyring
                password = keyring.get_password("TRADIS_MH", "email_password") or ''
                if email_addr and password:
                    from export_mail_sender import ExportMailSender, EmailConfig
                    ec = EmailConfig(imap_server=imap_server, email=email_addr, password=password)
                    sender = ExportMailSender(ec)
                    sender.ensure_connections()
                    print("[메일] IMAP 사전 연결 완료")
            except Exception as e:
                print(f"[메일] 사전 연결 실패 (무시): {e}")

        threading.Thread(target=do_preconnect, daemon=True).start()

    def _on_mail_send_requested(self, file_path: str):
        """정산서 파일 우클릭 → 메일 보내기 처리"""
        print(f"[메일 보내기] _on_mail_send_requested 진입: {file_path}")
        try:
            self._do_mail_send(file_path)
        except Exception as e:
            print(f"[메일 보내기 오류] {e}")
            import traceback
            traceback.print_exc()
            JarvisMessageBox.critical(self, "오류", f"메일 보내기 처리 중 오류:\n{e}")

    def _do_mail_send(self, file_path: str):
        import re
        import datetime
        import threading
        import json
        from export_mail_sender import ExportMailSender, EmailConfig, FoundEmailThread
        from .dialogs import MailThreadSelectDialog, SendMailDialog

        filename = os.path.basename(file_path)
        print(f"[메일 보내기] _do_mail_send 진입: filename={filename}")

        # 파일명에서 B/L, 업체명 파싱: {company}({bl_id})정산서.pdf
        # (공용 해석 함수 사용 — 분할 건처럼 괄호가 겹친 ID 도 같은 방식으로 읽는다)
        from core.utils import parse_renamed_filename
        company, bl_id = parse_renamed_filename(filename)[:2]
        company, bl_id = (company or "").strip(), (bl_id or "").strip()
        if not company or not bl_id:
            JarvisMessageBox.warning(self, "오류", f"파일명에서 B/L 번호를 추출할 수 없습니다.\n{filename}")
            return

        # EmailConfig 구성
        config_path = get_config_path()
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
            hanbiro = config.get('hanbiro_mail', {})
            email_addr = hanbiro.get('email', '')
            imap_server = hanbiro.get('imap_server', 'raeon.hanbiro.net')
        except Exception:
            email_addr = ''
            imap_server = 'raeon.hanbiro.net'

        import keyring
        password = keyring.get_password("TRADIS_MH", "email_password") or ''

        if not email_addr or not password:
            JarvisMessageBox.warning(self, "메일 설정 필요", "SETTINGS 탭에서 메일 설정을 먼저 해주세요.")
            return

        email_config = EmailConfig(
            imap_server=imap_server,
            email=email_addr,
            password=password,
        )
        sender = ExportMailSender(email_config)

        # 로딩 표시 (Frosted Glass)
        from PyQt6.QtWidgets import QGraphicsDropShadowEffect
        from PyQt6.QtGui import QFont, QColor as QC

        self._mail_loading = QDialog(self)
        self._mail_loading.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self._mail_loading.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        loading_lbl = QLabel(f"  메일 검색 중...  ({bl_id})  ")
        loading_lbl.setFont(QFont("Segoe UI", 11))
        loading_lbl.setStyleSheet("""
            background-color: rgba(25, 32, 48, 235);
            border: 1px solid #136266;
            border-radius: 14px;
            color: #00ddee;
            padding: 18px 28px;
        """)
        loading_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(30)
        shadow.setXOffset(0)
        shadow.setYOffset(5)
        shadow.setColor(QC(0, 0, 0, 160))
        loading_lbl.setGraphicsEffect(shadow)

        ll = QVBoxLayout(self._mail_loading)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(loading_lbl)
        self._mail_loading.adjustSize()
        self._mail_loading.show()
        QApplication.processEvents()

        # IMAP 검색 (백그라운드) → 시그널로 메인 스레드에 전달
        def do_search():
            try:
                results = sender.search_threads_by_bl(bl_id)
            except Exception as e:
                print(f"[메일 검색 오류] {e}")
                results = []
            self._mail_search_done.emit(company, bl_id, file_path, results, email_addr)

        threading.Thread(target=do_search, daemon=True).start()

    def _show_mail_thread_dialog(self, company, bl_id, file_path, threads, my_email):
        """IMAP 검색 결과로 메일 선택 다이얼로그 → SendMailDialog"""
        # 로딩 다이얼로그 닫기
        if hasattr(self, '_mail_loading') and self._mail_loading:
            self._mail_loading.close()
            self._mail_loading = None
        try:
            self._do_show_mail_thread_dialog(company, bl_id, file_path, threads, my_email)
        except Exception as e:
            print(f"[메일 다이얼로그 오류] {e}")
            import traceback
            traceback.print_exc()
            JarvisMessageBox.critical(self, "오류", f"메일 다이얼로그 오류:\n{e}")

    def _do_show_mail_thread_dialog(self, company, bl_id, file_path, threads, my_email):
        import datetime
        from .dialogs import MailThreadSelectDialog, SendMailDialog
        print(f"[메일 다이얼로그] threads={len(threads)}건, company={company}, bl={bl_id}")

        dlg = MailThreadSelectDialog(self, threads=threads, bl_number=bl_id)
        accepted = dlg.exec() == QDialog.DialogCode.Accepted
        selected = dlg.selected_thread if accepted else None
        dlg.deleteLater()
        if not accepted:
            return

        # 시간대별 인사말 (랜덤 선택)
        import random
        hour = datetime.datetime.now().hour
        if 6 <= hour < 12:
            greeting_first = random.choice([
                "상쾌한 아침입니다.",
                "활기찬 아침이네요!",
                "기분 좋은 아침이네요!",
                "항상 맡겨주셔서 감사합니다.",
            ])
            greeting_last = random.choice([
                "기분 좋은 하루 되시길 바랍니다~",
                "오늘도 좋은 일만 가득하시길 바랍니다~",
                "즐거운 하루 되세요~",
                "오늘도 활기찬 하루 보내세요~",
            ])
        elif 12 <= hour < 18:
            greeting_first = random.choice([
                "항상 감사드립니다.",
                "늘 도움 주셔서 감사합니다.",
                "항상 맡겨주셔서 감사합니다.",
                "늘 잘 부탁드립니다.",
            ])
            greeting_last = random.choice([
                "항상 좋은 일만 가득하시길 바랍니다~",
                "남은 하루도 좋은 하루 되세요~",
                "남은 오후도 힘내세요~",
                "오늘도 좋은 일만 가득하시길 바랍니다~",
            ])
        else:
            greeting_first = random.choice([
                "항상 감사드립니다.",
                "늦은 시간에 보내드립니다.",
                "늘 신경 써주셔서 감사합니다.",
                "덕분에 잘 진행되고 있습니다.",
            ])
            greeting_last = random.choice([
                "편안한 저녁되세요~",
                "편안한 밤 보내세요~",
                "편안하고 여유로운 저녁 되세요~",
                "푹 쉬시고 내일도 힘내세요~",
            ])

        # 본문 템플릿
        body = (
            f"안녕하세요\n\n"
            f"해도관세사무소 최명헌입니다.\n"
            f"{greeting_first}\n\n"
            f"{company}({bl_id})건 정산서 보내드립니다.\n\n"
            f"{greeting_last}\n\n"
            f"감사합니다.\n"
            f"최명헌 드림"
        )

        if selected:
            # 답장: "내가 보낸 메일"이면 to 필드를 원본 수신자로
            my_id = my_email.split('@')[0].lower()
            sender_email = selected.sender.lower()
            if my_id in sender_email or my_email.lower() in sender_email:
                to = selected.to
            else:
                to = selected.sender
            cc = selected.cc or ""
            subject = f"Re: {selected.subject}" if not selected.subject.startswith("Re:") else selected.subject
            in_reply_to = selected.message_id
            references = selected.message_id
        else:
            # 새 메일
            to = ""
            cc = ""
            subject = f"[해도관세사무소] {company}({bl_id}) - 정산서"
            in_reply_to = ""
            references = ""

        mail_dlg = SendMailDialog(
            parent=self,
            subject=subject,
            body=body,
            attachments=[file_path],
            to=to,
            cc=cc,
            in_reply_to=in_reply_to,
            references=references,
        )
        mail_dlg.exec()
        mail_dlg.deleteLater()

    def _show_target_folder_context_menu(self, pos):
        """MOVE TARGET 폴더 우클릭 메뉴"""
        item = self.list_target.itemAt(pos)
        if not item:
            return
        
        folder_name = item.data(Qt.ItemDataRole.UserRole)
        if not folder_name or folder_name == "(No Folders)":
            return
        
        menu = QMenu(self)
        
        rename_action = QAction(f"✏️ '{folder_name}' 이름 변경 (F2)", self)
        rename_action.triggered.connect(lambda: self._rename_target_folder(folder_name))
        menu.addAction(rename_action)
        
        delete_action = QAction(f"🗑️ '{folder_name}' 폴더 삭제 (Delete)", self)
        delete_action.triggered.connect(lambda: self._delete_target_folder(folder_name))
        menu.addAction(delete_action)
        
        menu.exec(self.list_target.mapToGlobal(pos))
    
    def _rename_target_folder(self, folder_name: str):
        """MOVE TARGET 폴더 이름 변경"""
        base_path = self.path_callback() if self.path_callback else ""
        if not base_path:
            return
        
        old_path = os.path.join(base_path, folder_name)
        if not os.path.exists(old_path):
            return
            
        from .dialogs import JarvisInputDialog
        new_name, ok = JarvisInputDialog.get_text(self, "이름 변경", f"'{folder_name}'의 새 이름을 입력하세요:", text=folder_name)
        if ok and new_name and new_name != folder_name:
            new_path = os.path.join(base_path, new_name)
            try:
                if os.path.exists(new_path):
                    JarvisMessageBox.warning(self, "오류", "이미 존재하는 이름입니다.")
                    return
                
                os.rename(old_path, new_path)
                self.emit_log(f"[이름 변경] {folder_name} -> {new_name}")
                self.refresh_targets()
                
                # 변경된 폴더 자동 선택
                for i in range(self.list_target.count()):
                    item = self.list_target.item(i)
                    if item.data(Qt.ItemDataRole.UserRole) == new_name:
                        self.list_target.setCurrentItem(item)
                        self._on_target_folder_clicked(item)
                        break
            except Exception as e:
                self.emit_log(f"[오류] 이름 변경 실패: {e}")
                JarvisMessageBox.critical(self, "오류", f"이름 변경 실패: {e}")
    
    def _delete_target_folder(self, folder_name):
        """MOVE TARGET 폴더 삭제 (단일 또는 다중)
        folder_name: str (단일) 또는 list[str] (다중)
        """
        # 호환성: 문자열이면 리스트로 변환
        if isinstance(folder_name, str):
            folder_names = [folder_name]
        else:
            folder_names = list(folder_name) if folder_name else []

        if not folder_names:
            return

        base_path = self.path_callback() if self.path_callback else ""
        if not base_path:
            JarvisMessageBox.warning(self, "오류", "기본 경로가 설정되지 않았습니다.")
            return

        # 유효한 폴더만 선별
        valid = []
        for fn in folder_names:
            fp = os.path.join(base_path, fn)
            if os.path.exists(fp):
                valid.append((fn, fp))

        if not valid:
            JarvisMessageBox.warning(self, "오류", "삭제할 폴더가 없습니다.")
            return

        # 확인 다이얼로그
        if len(valid) == 1:
            fn, fp = valid[0]
            try:
                file_count = sum(len(files) for _, _, files in os.walk(fp))
                subfolder_count = sum(len(dirs) for _, dirs, _ in os.walk(fp))
            except OSError:
                file_count = 0
                subfolder_count = 0
            warning_msg = f"'{fn}' 폴더를 삭제하시겠습니까?"
            if file_count > 0 or subfolder_count > 0:
                warning_msg += f"\n\n⚠️ 이 폴더에는 {file_count}개 파일, {subfolder_count}개 하위폴더가 있습니다.\n모두 휴지통으로 옮깁니다."
        else:
            preview = "\n".join(f"  • {n}" for n, _ in valid[:5])
            if len(valid) > 5:
                preview += f"\n  ... 외 {len(valid) - 5}개"
            warning_msg = (f"다음 {len(valid)}개 폴더를 삭제하시겠습니까?\n\n"
                          f"{preview}\n\n휴지통으로 옮기며, 휴지통에서 되살릴 수 있습니다.")

        if not JarvisMessageBox.question(self, "폴더 삭제 확인", warning_msg):
            return

        # 삭제 실행
        from .file_browser import move_to_recycle_bin
        success_names = []
        failed = []  # [(name, error)]
        for fn, fp in valid:
            if move_to_recycle_bin([fp]):
                success_names.append(fn)
                self.emit_log(f"[삭제 완료] 폴더를 휴지통으로 옮김: {fn}")
            elif move_to_recycle_bin.aborted:
                self.emit_log(f"[삭제 취소] {fn}")
            else:
                failed.append((fn, "사용 중이거나 권한이 없습니다"))
                self.emit_log(f"[삭제 실패] {fn}")

        # 결과 알림
        if failed:
            msg = f"성공: {len(success_names)}개\n실패: {len(failed)}개\n\n"
            for fn, err in failed[:5]:
                msg += f"  • {fn}: {err}\n"
            JarvisMessageBox.warning(self, "일부 실패", msg)
        elif len(success_names) == 1:
            JarvisMessageBox.information(self, "완료", f"'{success_names[0]}' 폴더를 휴지통으로 옮겼습니다.")
        elif success_names:
            JarvisMessageBox.information(self, "완료", f"{len(success_names)}개 폴더를 휴지통으로 옮겼습니다.")

        # 목록 갱신
        try:
            self.refresh_targets()
        except Exception as e:
            self.emit_log(f"[오류] 목록 갱신 실패: {e}")

    def _request_startup_guide(self):
        """시작 가이드 재표시 요청"""
        self.startup_guide_requested.emit()

    # ─────────────────────────────────────────────
    # 자동 이름 변경 제외 키워드 관리
    # ─────────────────────────────────────────────
    def _refresh_skip_keywords_list(self):
        """config 에서 키워드 로드 후 리스트 위젯에 표시."""
        try:
            from core.config import get_rename_skip_keywords
            kws = get_rename_skip_keywords()
        except Exception:
            kws = []
        self.list_skip_keywords.clear()
        for k in kws:
            self.list_skip_keywords.addItem(k)

    def _on_add_skip_keyword(self):
        """입력된 키워드를 리스트에 추가."""
        text = self.input_skip_keyword.text().strip()
        if not text:
            return
        try:
            from core.config import add_rename_skip_keyword
            add_rename_skip_keyword(text)
        except Exception as e:
            self.emit_log(f"[오류] 키워드 추가 실패: {e}")
            return
        self.input_skip_keyword.clear()
        self._refresh_skip_keywords_list()
        self.emit_log(f"[설정] 제외 키워드 추가: '{text}'")

    def _on_remove_skip_keyword_item(self, item):
        """더블클릭으로 아이템 삭제."""
        if item is None:
            return
        kw = item.text()
        try:
            from core.config import remove_rename_skip_keyword
            remove_rename_skip_keyword(kw)
        except Exception as e:
            self.emit_log(f"[오류] 키워드 삭제 실패: {e}")
            return
        self._refresh_skip_keywords_list()
        self.emit_log(f"[설정] 제외 키워드 삭제: '{kw}'")

    def _on_remove_skip_keyword_selected(self):
        """선택된 아이템(들) 삭제 (Delete 키 / 버튼)."""
        items = self.list_skip_keywords.selectedItems()
        if not items:
            return
        try:
            from core.config import remove_rename_skip_keyword
            for item in items:
                kw = item.text()
                remove_rename_skip_keyword(kw)
                self.emit_log(f"[설정] 제외 키워드 삭제: '{kw}'")
        except Exception as e:
            self.emit_log(f"[오류] 키워드 삭제 실패: {e}")
        self._refresh_skip_keywords_list()

    # ─────────────────────────────────────────────
    # 업체별 필증 이름 규칙 (v1.1.91)
    # ─────────────────────────────────────────────
    def _setup_decl_rule_section(self, t4_layout):
        """설정한 업체의 신고필증만 지정 형식으로 이름을 바꾼다. 카드 표시는 그대로."""
        from PyQt6.QtGui import QShortcut as _QShortcut, QKeySequence as _QKeySequence
        from core.decl_naming import DEFAULT_RULE_PATTERN

        t4_layout.addSpacing(20)
        lbl_header = QLabel("업체별 필증 이름 규칙")
        lbl_header.setMinimumHeight(24)
        lbl_header.setStyleSheet(
            f"color: {CT['fg_0']}; font-weight: 600; letter-spacing: 0.2px; "
            f"background: transparent; border: none;"
        )
        t4_layout.addWidget(lbl_header)

        lbl_desc = QLabel(
            "등록한 업체의 신고필증만 아래 형식으로 이름을 바꿉니다. 카드 표시는 그대로입니다.\n"
            "추가·삭제 즉시 작업 폴더의 해당 필증에도 적용됩니다 (정리된 폴더는 그대로).\n"
            "신고번호를 읽지 못한 필증(스캔본 등)은 기본 이름으로 둡니다."
        )
        lbl_desc.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 9pt; background: transparent; border: none;"
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setMinimumHeight(48)
        t4_layout.addWidget(lbl_desc)

        _input_style = f"""
            QLineEdit {{
                background-color: {CT['bg_2']};
                color: {CT['fg_0']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                padding: 6px 10px;
                font-size: 10pt;
            }}
            QLineEdit:focus {{ border: 1px solid {CT['accent_border']}; }}
        """
        _chk_style = (f"QCheckBox {{ color: {CT['fg_1']}; background: transparent; spacing: 6px; font-size: 9.5pt; }}"
                      "QCheckBox::indicator { width: 16px; height: 16px; }")

        # 1행: 업체명 / 2행: 구분 (좁은 패널에서도 한 줄이 넘치지 않도록 나눔)
        self.input_decl_company = QLineEdit()
        self.input_decl_company.setPlaceholderText("업체명 (필증 상호, 예: 해도무역)")
        self.input_decl_company.setMinimumHeight(34)
        self.input_decl_company.setStyleSheet(_input_style)
        t4_layout.addWidget(self.input_decl_company)
        row1 = QHBoxLayout()
        row1.setSpacing(16)
        self.chk_decl_export = QCheckBox("수출(반송 포함)")
        self.chk_decl_export.setChecked(True)
        self.chk_decl_export.setStyleSheet(_chk_style)
        row1.addWidget(self.chk_decl_export)
        self.chk_decl_import = QCheckBox("수입")
        self.chk_decl_import.setStyleSheet(_chk_style)
        row1.addWidget(self.chk_decl_import)
        row1.addStretch()
        t4_layout.addLayout(row1)

        # 2행: 패턴 + 추가
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        self.input_decl_pattern = QLineEdit(DEFAULT_RULE_PATTERN)
        self.input_decl_pattern.setMinimumHeight(34)
        self.input_decl_pattern.setStyleSheet(_input_style)
        self.input_decl_pattern.returnPressed.connect(self._on_add_decl_rule)
        row2.addWidget(self.input_decl_pattern, stretch=1)

        btn_add = QPushButton("추가")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setFixedHeight(34)
        btn_add.setMinimumWidth(60)
        btn_add.setStyleSheet(f"""
            QPushButton {{
                background-color: {CT['accent']};
                color: #ffffff;
                border: 1px solid {CT['accent_hi']};
                border-radius: 8px;
                padding: 4px 12px;
                font-size: 9.5pt;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {CT['accent_hi']}; }}
            QPushButton:pressed {{ background-color: {CT['accent_lo']}; }}
        """)
        btn_add.clicked.connect(self._on_add_decl_rule)
        row2.addWidget(btn_add)
        t4_layout.addLayout(row2)

        # 미리보기 + 사용 가능 항목
        self.lbl_decl_preview = QLabel("")
        self.lbl_decl_preview.setWordWrap(True)
        t4_layout.addWidget(self.lbl_decl_preview)
        lbl_vars = QLabel("사용 가능: {신고번호}  {ID}  {회사명}  {서류종류}")
        lbl_vars.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 8pt; background: transparent; border: none;"
        )
        t4_layout.addWidget(lbl_vars)
        self.input_decl_pattern.textChanged.connect(self._update_decl_preview)
        self.input_decl_company.textChanged.connect(self._update_decl_preview)
        self._update_decl_preview()

        # 규칙 목록 (더블클릭/Delete = 삭제)
        self.list_decl_rules = QListWidget()
        self.list_decl_rules.setStyleSheet(f"""
            QListWidget {{
                background-color: {CT['bg_2']};
                color: {CT['fg_1']};
                border: 1px solid {CT['border_soft']};
                border-radius: 8px;
                padding: 4px;
                outline: 0;
                font-size: 10pt;
            }}
            QListWidget::item {{
                padding: 6px 10px;
                border-radius: 6px;
                margin: 1px 0;
            }}
            QListWidget::item:hover {{ background-color: {CT['bg_3']}; }}
            QListWidget::item:selected {{
                background-color: {CT['accent_bg']};
                color: {CT['fg_0']};
            }}
        """)
        self.list_decl_rules.setMaximumHeight(140)
        self.list_decl_rules.setMinimumHeight(80)
        self.list_decl_rules.itemDoubleClicked.connect(lambda _it: self._on_remove_decl_rules())
        _sc_del = _QShortcut(_QKeySequence(Qt.Key.Key_Delete), self.list_decl_rules)
        _sc_del.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        _sc_del.activated.connect(self._on_remove_decl_rules)
        t4_layout.addWidget(self.list_decl_rules)

        btn_remove = QPushButton("선택 규칙 삭제")
        btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_remove.setFixedHeight(32)
        btn_remove.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent;
                color: {CT['red']};
                border: 1px solid {CT['border_soft']};
                border-radius: 6px;
                padding: 4px 10px;
                font-size: 9pt;
            }}
            QPushButton:hover {{
                background-color: rgba(250, 104, 99, 30);
                border: 1px solid #844142;
            }}
        """)
        btn_remove.clicked.connect(self._on_remove_decl_rules)
        t4_layout.addWidget(btn_remove)

        self._refresh_decl_rules_list()

    def _update_decl_preview(self):
        from core.decl_naming import validate_pattern, render
        pat = self.input_decl_pattern.text().strip()
        err = validate_pattern(pat)
        if err:
            self.lbl_decl_preview.setText(f"미리보기: ({err})")
            self.lbl_decl_preview.setStyleSheet(
                f"color: {CT['red']}; font-size: 8.5pt; background: transparent; border: none;")
            return
        company = self.input_decl_company.text().strip() or "해도무역"
        name = render(pat, company, "ZABC-260930-4A", "수출신고필증", "13133-26-003099X")
        self.lbl_decl_preview.setText(f"미리보기: {name}")
        self.lbl_decl_preview.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 8.5pt; background: transparent; border: none;")

    def _refresh_decl_rules_list(self):
        try:
            from core.config import get_decl_name_rules
            rules = get_decl_name_rules()
        except Exception:
            rules = []
        self.list_decl_rules.clear()
        for r in rules:
            item = QListWidgetItem(f"{r['company']} · {'·'.join(r['kinds'])} · {r['pattern']}")
            item.setToolTip("수출 규칙은 반송신고필증에도 적용됩니다." if "수출" in r['kinds'] else "")
            item.setData(Qt.ItemDataRole.UserRole, r['company'])
            self.list_decl_rules.addItem(item)

    def _on_add_decl_rule(self):
        from core.config import get_decl_name_rules, set_decl_name_rules
        from core.decl_naming import validate_pattern
        company = self.input_decl_company.text().strip()
        pattern = self.input_decl_pattern.text().strip()
        kinds = [k for k, chk in (("수출", self.chk_decl_export), ("수입", self.chk_decl_import))
                 if chk.isChecked()]
        if not company:
            JarvisMessageBox.warning(self, "업체 이름 규칙", "업체명을 입력하세요.")
            return
        if not kinds:
            JarvisMessageBox.warning(self, "업체 이름 규칙", "수출 또는 수입 중 하나 이상을 선택하세요.")
            return
        err = validate_pattern(pattern)
        if err:
            JarvisMessageBox.warning(self, "업체 이름 규칙", f"잘못된 패턴: {err}")
            return
        # 같은 업체는 규칙 하나 — 다시 추가하면 교체
        rules = [r for r in get_decl_name_rules() if r['company'] != company]
        rules.append({"company": company, "kinds": kinds, "pattern": pattern})
        try:
            set_decl_name_rules(rules)
        except Exception as e:
            self.emit_log(f"[오류] 업체 이름 규칙 저장 실패: {e}")
            return
        self.input_decl_company.clear()
        self._refresh_decl_rules_list()
        self.emit_log(f"[설정] 업체 이름 규칙: {company} [{'·'.join(kinds)}] {pattern}")
        self.decl_rules_changed.emit()

    def _on_remove_decl_rules(self):
        from core.config import get_decl_name_rules, set_decl_name_rules
        names = {i.data(Qt.ItemDataRole.UserRole) for i in self.list_decl_rules.selectedItems()}
        names.discard(None)
        if not names:
            return
        if not JarvisMessageBox.question(
                self, "업체 이름 규칙 삭제",
                f"{', '.join(sorted(names))}\n\n규칙을 삭제하면 작업 폴더의 해당 필증은 기본 이름으로 돌아갑니다."):
            return
        try:
            set_decl_name_rules([r for r in get_decl_name_rules() if r['company'] not in names])
        except Exception as e:
            self.emit_log(f"[오류] 업체 이름 규칙 삭제 실패: {e}")
            return
        for n in sorted(names):
            self.emit_log(f"[설정] 업체 이름 규칙 삭제: '{n}'")
        self._refresh_decl_rules_list()
        self.decl_rules_changed.emit()

    # ─────────────────────────────────────────────
    # 월납업체 관리
    # ─────────────────────────────────────────────
    def _refresh_monthly_companies_list(self):
        try:
            from core.config import get_monthly_billing_companies
            cs = get_monthly_billing_companies()
        except Exception:
            cs = []
        self.list_monthly_companies.clear()
        for c in cs:
            self.list_monthly_companies.addItem(c)

    def _on_add_monthly_company(self):
        text = self.input_monthly_company.text().strip()
        if not text:
            return
        try:
            from core.config import add_monthly_billing_company
            add_monthly_billing_company(text)
        except Exception as e:
            self.emit_log(f"[오류] 월납업체 추가 실패: {e}")
            return
        self.input_monthly_company.clear()
        self._refresh_monthly_companies_list()
        self.emit_log(f"[설정] 월납업체 추가: '{text}'")

    def _on_remove_monthly_item(self, item):
        if item is None:
            return
        c = item.text()
        try:
            from core.config import remove_monthly_billing_company
            remove_monthly_billing_company(c)
        except Exception as e:
            self.emit_log(f"[오류] 월납업체 삭제 실패: {e}")
            return
        self._refresh_monthly_companies_list()
        self.emit_log(f"[설정] 월납업체 삭제: '{c}'")

    def _on_remove_monthly_selected(self):
        items = self.list_monthly_companies.selectedItems()
        if not items:
            return
        try:
            from core.config import remove_monthly_billing_company
            for item in items:
                c = item.text()
                remove_monthly_billing_company(c)
                self.emit_log(f"[설정] 월납업체 삭제: '{c}'")
        except Exception as e:
            self.emit_log(f"[오류] 월납업체 삭제 실패: {e}")
        self._refresh_monthly_companies_list()

    # ─────────────────────────────────────────────
    # 회사명 별칭 사전 관리 (병합 확정 시 자동 학습)
    # ─────────────────────────────────────────────
    def _refresh_alias_list(self):
        try:
            from core.match_memory import get_aliases
            aliases = get_aliases()
        except Exception:
            aliases = {}
        self.list_company_aliases.clear()
        for alias in sorted(aliases.keys()):
            entry = aliases[alias]
            if not isinstance(entry, dict):
                continue
            canonicals = ", ".join(sorted(entry.keys()))
            suffix = "  (⚠ 중복 — 매칭 미사용)" if len(entry) > 1 else ""
            item = QListWidgetItem(f"{alias}  →  {canonicals}{suffix}")
            item.setData(Qt.ItemDataRole.UserRole, alias)
            self.list_company_aliases.addItem(item)

    def _remove_alias_names(self, aliases):
        try:
            from core.match_memory import remove_alias
            for a in aliases:
                remove_alias(a)
                self.emit_log(f"[설정] 회사명 별칭 삭제: '{a}'")
        except Exception as e:
            self.emit_log(f"[오류] 별칭 삭제 실패: {e}")
        self._refresh_alias_list()

    def _on_remove_alias_item(self, item):
        if item is None:
            return
        alias = item.data(Qt.ItemDataRole.UserRole)
        if alias:
            self._remove_alias_names([alias])

    def _on_remove_alias_selected(self):
        items = self.list_company_aliases.selectedItems()
        aliases = [i.data(Qt.ItemDataRole.UserRole) for i in items]
        aliases = [a for a in aliases if a]
        if aliases:
            self._remove_alias_names(aliases)

    def _show_naming_dialog(self):
        """파일 네이밍 설정 다이얼로그 (Frosted Glass 스타일)"""
        from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLineEdit,
                                     QLabel, QWidget, QGraphicsDropShadowEffect, QListWidget)
        from PyQt6.QtGui import QFont
        from core.config import get_custom_naming, DEFAULT_FILE_PATTERN, DEFAULT_MERGE_PATTERN

        naming = get_custom_naming()

        dlg = QDialog(self)
        dlg.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        dlg.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        dlg.setMinimumWidth(520)

        container = QWidget(dlg)
        container.setObjectName("naming_dlg")
        container.setStyleSheet("""
            #naming_dlg {
                background-color: rgba(45, 50, 60, 230);
                border: 1px solid #40464e;
                border-radius: 20px;
            }
        """)
        shadow = QGraphicsDropShadowEffect(dlg)
        shadow.setBlurRadius(30)
        shadow.setXOffset(0)
        shadow.setYOffset(5)
        shadow.setColor(Qt.GlobalColor.black)
        container.setGraphicsEffect(shadow)

        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 28, 24, 20)
        layout.setSpacing(10)

        _input_style = "background: rgba(20,25,35,200); color: #fff; border: 1px solid #555; padding: 6px; border-radius: 6px; font-size: 10pt;"
        _label_style = "color: rgba(255,255,255,0.6); background: transparent; font-size: 8pt;"

        # 타이틀
        title = QLabel("파일 이름 설정")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        title.setStyleSheet("color: #ffffff; background: transparent;")
        layout.addWidget(title)

        # 파일 이름 패턴
        lbl1 = QLabel("파일 이름 패턴")
        lbl1.setStyleSheet("color: #00cccc; background: transparent; font-weight: bold;")
        layout.addWidget(lbl1)
        row1 = QHBoxLayout()
        input_file = QLineEdit(naming["file_pattern"])
        input_file.setStyleSheet(_input_style)
        row1.addWidget(input_file)
        btn_r1 = NeonButton("초기화", color="gray")
        btn_r1.setFixedSize(50, 30)
        btn_r1.clicked.connect(lambda: input_file.setText(DEFAULT_FILE_PATTERN))
        row1.addWidget(btn_r1)
        layout.addLayout(row1)

        # 병합 결과 이름
        lbl2 = QLabel("병합 결과 이름")
        lbl2.setStyleSheet("color: #00cccc; background: transparent; font-weight: bold;")
        layout.addWidget(lbl2)
        row2 = QHBoxLayout()
        input_merge = QLineEdit(naming["merge_pattern"])
        input_merge.setStyleSheet(_input_style)
        row2.addWidget(input_merge)
        btn_r2 = NeonButton("초기화", color="gray")
        btn_r2.setFixedSize(50, 30)
        btn_r2.clicked.connect(lambda: input_merge.setText(DEFAULT_MERGE_PATTERN))
        row2.addWidget(btn_r2)
        layout.addLayout(row2)

        # 미리보기
        lbl_preview = QLabel("")
        lbl_preview.setStyleSheet(_label_style)
        lbl_preview.setWordWrap(True)
        def update_preview():
            pat = input_file.text() or DEFAULT_FILE_PATTERN
            try:
                preview = pat.format(company="케이즈트레이드", bl="STZFE2603048", doctype="운송료계산서", amount="242000")
                lbl_preview.setText(f"미리보기: {preview}")
                lbl_preview.setStyleSheet(_label_style)
            except (KeyError, ValueError):
                lbl_preview.setText("미리보기: (잘못된 패턴)")
                lbl_preview.setStyleSheet("color: #ff6666; background: transparent; font-size: 8pt;")
        input_file.textChanged.connect(update_preview)
        update_preview()
        layout.addWidget(lbl_preview)

        lbl_vars = QLabel("사용 가능 변수: {company}  {bl}  {doctype}  {amount}")
        lbl_vars.setStyleSheet("color: rgba(255,255,255,0.35); background: transparent; font-size: 7pt;")
        layout.addWidget(lbl_vars)

        layout.addSpacing(5)

        # 병합 순서
        lbl3 = QLabel("병합 순서")
        lbl3.setStyleSheet("color: #00cccc; background: transparent; font-weight: bold;")
        layout.addWidget(lbl3)

        order_row = QHBoxLayout()
        list_order = QListWidget()
        list_order.setFixedHeight(130)
        list_order.setStyleSheet("background: rgba(20,25,35,200); color: #fff; border: 1px solid #555; border-radius: 6px; font-size: 10pt;")
        for name in naming["merge_order"]:
            list_order.addItem(name)
        order_row.addWidget(list_order)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(4)
        btn_up = NeonButton("▲", color="cyan")
        btn_up.setFixedSize(34, 30)
        def move_up():
            r = list_order.currentRow()
            if r > 0:
                item = list_order.takeItem(r)
                list_order.insertItem(r-1, item)
                list_order.setCurrentRow(r-1)
        btn_up.clicked.connect(move_up)
        btn_col.addWidget(btn_up)

        btn_down = NeonButton("▼", color="cyan")
        btn_down.setFixedSize(34, 30)
        def move_down():
            r = list_order.currentRow()
            if r < list_order.count()-1:
                item = list_order.takeItem(r)
                list_order.insertItem(r+1, item)
                list_order.setCurrentRow(r+1)
        btn_down.clicked.connect(move_down)
        btn_col.addWidget(btn_down)

        btn_reset = NeonButton("↺", color="gray")
        btn_reset.setFixedSize(34, 30)
        btn_reset.setToolTip("기본 순서로 초기화")
        def reset_order():
            list_order.clear()
            for n in ["정산서", "신고필증", "납부고지서", "세금계산서", "비용계산서"]:
                list_order.addItem(n)
        btn_reset.clicked.connect(reset_order)
        btn_col.addWidget(btn_reset)
        btn_col.addStretch()
        order_row.addLayout(btn_col)
        layout.addLayout(order_row)

        layout.addSpacing(10)

        # 버튼
        from PyQt6.QtWidgets import QPushButton
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        btn_cancel = QPushButton("취소")
        btn_cancel.setFixedHeight(42)
        btn_cancel.setMinimumWidth(100)
        btn_cancel.setFont(QFont("Segoe UI", 10, QFont.Weight.Medium))
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.setStyleSheet("""
            QPushButton { background-color: rgba(100,105,115,180); border: 1px solid #585c64;
                border-radius: 12px; color: #fff; padding: 8px 20px; }
            QPushButton:hover { background-color: rgba(120,125,135,200); }
        """)
        btn_cancel.clicked.connect(dlg.reject)
        btn_row.addWidget(btn_cancel)

        btn_save = QPushButton("저장")
        btn_save.setFixedHeight(42)
        btn_save.setMinimumWidth(100)
        btn_save.setFont(QFont("Segoe UI", 10, QFont.Weight.Medium))
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.setStyleSheet("""
            QPushButton { background-color: rgba(30,35,45,200); border: 2px solid #00d4ff;
                border-radius: 12px; color: #00d4ff; padding: 8px 20px; }
            QPushButton:hover { background-color: rgba(0,212,255,40); border-color: #00ffff; color: #00ffff; }
        """)

        def on_save():
            file_pat = input_file.text().strip() or DEFAULT_FILE_PATTERN
            merge_pat = input_merge.text().strip() or DEFAULT_MERGE_PATTERN
            order = [list_order.item(i).text() for i in range(list_order.count())]
            try:
                file_pat.format(company="t", bl="t", doctype="t", amount="0")
                merge_pat.format(company="t", bl="t")
            except (KeyError, ValueError) as e:
                JarvisMessageBox.warning(self, "패턴 오류", f"잘못된 패턴: {e}")
                return

            cfg_path = get_config_path()
            try:
                if os.path.exists(cfg_path):
                    with open(cfg_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                else:
                    data = {}
                data["custom_naming"] = {"file_pattern": file_pat, "merge_pattern": merge_pat, "merge_order": order}
                tmp = cfg_path + ".tmp"
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, indent=4)
                os.replace(tmp, cfg_path)
                dlg.accept()
                JarvisMessageBox.information(self, "저장 완료", "네이밍 설정이 저장되었습니다.")
                self.settings_changed.emit()
            except Exception as e:
                JarvisMessageBox.warning(self, "저장 실패", f"{e}")

        btn_save.clicked.connect(on_save)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        dlg.exec()
        dlg.deleteLater()

    def _show_manual_dialog(self):
        """사용자 매뉴얼 표시 다이얼로그"""
        from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTextBrowser
        
        dlg = QDialog(self)
        dlg.setWindowTitle("TRADIS 정산 매뉴얼")
        dlg.resize(700, 800)
        dlg.setStyleSheet(f"background-color: {CT['bg_1']}; color: {CT['fg_1']};")

        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(20, 20, 20, 20)

        # 타이틀
        title = QLabel("TRADIS 정산 매뉴얼")
        title.setStyleSheet(f"font-size: 15pt; font-weight: 600; color: {CT['fg_0']}; margin-bottom: 12px;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        # 뷰어
        browser = QTextBrowser()
        browser.setStyleSheet(f"""
            QTextBrowser {{
                background-color: {CT['bg_2']};
                border: 1px solid {CT['border']};
                border-radius: 8px;
                color: {CT['fg_1']};
                font-family: 'Malgun Gothic', sans-serif;
                font-size: 10.5pt;
                padding: 15px;
                line-height: 1.6;
            }}
        """)
        
        # 매뉴얼 내용 (코드 내장) — 정산 패널 전용: 파일이 들어와서 서버로
        # 나가기까지의 전체 흐름과 각 단계에서 쓰는 기능을 안내
        manual_content = """
# TRADIS 정산 매뉴얼

수입 통관 서류(PDF)가 **들어와서 → 분석되고 → 묶여서 → 서버로 나가기**까지,
정산 탭에서 일어나는 전체 흐름을 순서대로 설명합니다.

---

## 전체 흐름 한눈에 보기

**① 준비** → **② 파일 투입** → **③ AI 분석·이름변경** → **④ 그룹 카드 확인**
→ **⑤ 매핑 확인·수정** → **⑥ 합치기 / 폴더 정리** → **⑦ 선적서류 첨부** → **⑧ 서버로 이동**

---

## ① 시작 전 준비 (최초 1회)

| 항목 | 어디서 | 없으면 |
|------|--------|--------|
| **Gemini API 키** | 좌측 사이드바 톱니바퀴 | AI 분석 불가 — 파일이 처리되지 않음 |
| **감시 폴더** | 좌측 사이드바 TARGET DIRECTORY | 파일을 투입할 곳이 없음 |
| **수입/수출 서버 경로** | 설정 탭 | 마지막 단계(서버 이동) 불가 |
| **선적서류폴더** | 설정 탭 | 선적서류 자동 검색 불가 |

준비가 끝나면 좌측의 **T 로고(시작)** 를 눌러 감시를 켭니다.

---

## ② 파일 투입

감시 폴더에 통관 서류 PDF를 넣습니다 (드래그, 복사, 스캔 저장 모두 가능).
파일이 들어오는 즉시 다음 단계가 자동으로 시작됩니다.

---

## ③ AI 분석 → 자동 이름변경 (자동)

각 PDF를 AI가 읽고 **서류 종류 / 업체명 / B/L번호 / 금액**을 추출한 뒤,
파일명을 규칙에 맞게 자동으로 바꿉니다.

- 예: `스캔_0001.pdf` → `한의코퍼레이션(GOSUSHH32180942)자금정산서.pdf`
- 한 번 분석한 파일은 캐시에 저장되어 다시 넣어도 즉시 처리됩니다.
- 파일명 규칙은 설정 탭의 **커스텀 네이밍**에서 바꿀 수 있습니다.

---

## ④ 그룹 카드 확인

같은 **B/L 번호**의 서류끼리 자동으로 묶여 **그룹 카드**가 만들어집니다.
카드에는 자금정산서를 기준으로 필요한 서류 체크리스트가 표시됩니다.

| 카드 버튼 | 기능 |
|------|------|
| **AI 분석** | 이 그룹만 다시 분석 (잘못 읽었을 때) |
| **▲ ▼** | 병합 순서 변경 |
| **+ 행 추가** | 목록에 없는 파일을 수동으로 추가 |
| **파일 추가** | 선적서류 등 외부 파일 첨부 |
| **돋보기** | 해당 PDF를 기본 뷰어(어도비)로 바로 열기 |

---

## ⑤ 매핑 확인·수정

정산서의 **비용 항목**과 실제 **파일**이 자동으로 짝지어집니다(매핑).

**자동 매칭 규칙:**
- 병합 순서: 자금정산서 → 수입신고필증 → 납부고지서 → 세금계산서 순
- 비용 항목명 ↔ 파일명 키워드 매칭, 실패 시 금액으로 보정
- 통합 계산서는 내부 청구 항목까지 분석해서 배정
- 식물검역/식품검역/CITES 등 요건 서류도 자동 매칭

잘못 짝지어진 항목은 드롭다운으로 직접 바꿀 수 있고,
한 번 고친 짝은 기억되어 다음부터 자동 적용됩니다.

---

## ⑥ 합치기 실행 / 폴더 정리

| 버튼 | 하는 일 | 언제 사용 |
|------|---------|----------|
| **합치기 실행** | 정산서 순서대로 하나의 PDF로 병합 + 폴더 정리 | 일반적인 경우 |
| **폴더 정리** | 병합 없이 B/L 폴더만 만들어 파일 이동 | 병합이 필요 없는 건 |
| **되돌리기** | 합치기/정리 이전 상태로 복원 | 실수했을 때 (정리 기록에서) |

---

## ⑦ 선적서류 자동 검색·첨부

합치기가 끝나면 **선적서류폴더**에서 B/L·Invoice 번호로 맞는 서류를
자동 검색해 팝업으로 보여줍니다. 선택하면 B/L 폴더 안으로 이동됩니다.

- 자동으로 못 찾은 경우: 카드의 **파일 추가** 버튼으로 직접 첨부

---

## ⑧ 서버로 이동 (마무리)

우측 **파일 매니저**에서 완성된 B/L 폴더를 서버로 보냅니다.

| 기능 | 설명 |
|------|------|
| **MOVE TARGET** | 감시 폴더 안의 완성된 폴더 목록 |
| **→ 수입 / → 수출** | 선택한 폴더를 해당 서버 경로로 이동 |
| **TRADIS SEARCH** | 전체 드라이브에서 파일 검색 (Everything 기반) |
| **파일 탐색기** | 폴더 트리에서 직접 탐색·드래그 이동 |

여기까지 완료되면 한 건의 정산 처리가 끝납니다.

---

## 문제가 생겼을 때

| 증상 | 해결 |
|------|------|
| 파일이 처리되지 않음 | API 키 확인 → 감시가 켜져 있는지(T 로고) 확인 |
| 서류 정보를 잘못 읽음 | 카드의 **AI 분석**으로 재분석 |
| 매핑이 틀림 | 드롭다운으로 수정 (다음부터 기억됨) |
| 합치기를 잘못함 | 정리 기록에서 **되돌리기** |
"""
        
        browser.setMarkdown(manual_content)
        layout.addWidget(browser)
        
        # 닫기 버튼
        btn_close = NeonButton("닫기")
        btn_close.setFixedHeight(40)
        btn_close.clicked.connect(dlg.accept)
        layout.addWidget(btn_close)

        dlg.exec()
        dlg.deleteLater()

