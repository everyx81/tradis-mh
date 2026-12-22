# JARVIS MK3 일정/메모 위젯
"""
MK3 일정 관리 시스템 위젯:
- MK3ScheduleOnlyWidget: 일정 관리 전용 위젯 (중앙 패널)
- MK3MemoOnlyWidget: 메모 관리 전용 위젯 (오른쪽 패널)
"""

from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                              QLineEdit, QComboBox, QListWidget, QListWidgetItem,
                              QTextEdit, QFrame, QMenu, QDialog, QCheckBox,
                              QTabWidget, QCalendarWidget, QDateEdit, QTimeEdit)
from PyQt6.QtCore import Qt, QTimer, QDate, QTime, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QTransform

from calendar_manager import LocalScheduleManager, WindowsNotifier
from core.holidays import is_holiday
from .claude_theme import C as CT
from .claude_icons import pixmap

class HUDStyleCalendar(QCalendarWidget):
    """JARVIS HUD 스타일 테마가 적용되고 일정이 있는 날짜에 뱃지를 그려주는 커스텀 달력"""
    CELL_WIDTH = 78  # 둥근 직사각형 가로 크기 (72와 83의 중간)
    CELL_HEIGHT = 62 # 둥근 직사각형 세로 크기 (57과 66의 중간)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.event_dates = set()  # 일정이 있는 QDate 집합
        self._cell_rects = {}
        
        # 1. 왼쪽의 주 번호(Week number) 열 제거
        self.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        
        # 2. 기본 네비게이션 바 숨기기 (커스텀 헤더로 대체)
        self.setNavigationBarVisible(False)
        
        # 3. 달력 전체 크기를 셀 크기 기준으로 고정 (네비 바 숨겼으므로 요일헤더+격자만)
        header_height = 25  # 요일 헤더 높이
        total_width = self.CELL_WIDTH * 7
        total_height = self.CELL_HEIGHT * 6 + header_height
        self.setFixedSize(total_width, total_height)
        
        self.init_style()
        
        # 4. 정사각형 셀 비율을 위한 초기 설정
        QTimer.singleShot(0, self._force_square_cells)
        # 5. 월 변경 시에도 정사각형 유지 + 이전 달 셀 위치 데이터 정리
        def _on_page_changed():
            self._cell_rects.clear()
            QTimer.singleShot(0, self._force_square_cells)
        self.currentPageChanged.connect(_on_page_changed)
        
    def init_style(self):
        # Claude Design warm dark 캘린더 테마 적용
        self.setStyleSheet(f"""
            /* 전체 달력 배경 및 테두리 제거 */
            QCalendarWidget QWidget {{
                alternate-background-color: transparent;
                background-color: transparent;
            }}

            /* 상단 네비게이션 바 (월/년도, 화살표) 영역 */
            QCalendarWidget QWidget#qt_calendar_navigationbar {{
                background-color: {CT['bg_1']};
                border: none;
                padding: 10px 5px;
            }}

            /* 이전/다음 달 이동 화살표 버튼 */
            QCalendarWidget QToolButton {{
                color: {CT['fg_2']};
                font-weight: bold;
                font-size: 14pt;
                background-color: transparent;
                border: none;
                padding: 4px;
            }}
            QCalendarWidget QToolButton:hover {{
                color: {CT['fg_0']};
            }}

            /* 월/년도 선택 구역 정렬 및 폰트 */
            QCalendarWidget QToolButton#qt_calendar_monthbutton {{
                color: {CT['fg_0']};
                background-color: transparent;
                font-size: 15pt;
                font-family: 'Segoe UI', sans-serif;
                font-weight: bold;
            }}
            QCalendarWidget QToolButton#qt_calendar_yearbutton {{
                color: {CT['fg_0']};
                background-color: transparent;
                font-size: 15pt;
                font-family: 'Segoe UI', sans-serif;
                font-weight: bold;
            }}

            /* 날짜 셀 뷰 영역 */
            QCalendarWidget QTableView {{
                background-color: {CT['bg_1']};
                selection-background-color: transparent;
                selection-color: transparent;
                outline: none;
                border: none;
                gridline-color: transparent;
            }}

            /* 포커스 아웃라인 제거 */
            QCalendarWidget QAbstractItemView:enabled {{
                color: {CT['fg_0']};
                outline: none;
                border: none;
            }}

            /* 요일 헤더 폰트 공통 설정 (색상은 setWeekdayTextFormat 사용) */
            QTableView QHeaderView::section {{
                background-color: transparent;
                border: none;
                font-family: 'Segoe UI', sans-serif;
                font-size: 9pt;
            }}

            /* 메뉴 박스 레이아웃 조정 (년/월 선택용 팝업) */
            QCalendarWidget QMenu {{
                background-color: {CT['bg_2']};
                color: {CT['fg_0']};
                border: 1px solid {CT['border']};
                border-radius: 8px;
            }}
            QCalendarWidget QMenu::item:selected {{
                background-color: {CT['accent_bg']};
                color: {CT['accent_hi']};
            }}
            QCalendarWidget QSpinBox {{
                background-color: {CT['bg_2']};
                color: {CT['fg_0']};
                border: 1px solid {CT['border_soft']};
                selection-background-color: {CT['accent_bg']};
                border-radius: 4px;
            }}
        """)

        from PyQt6.QtGui import QTextCharFormat
        from PyQt6.QtCore import Qt

        # iOS 캘린더: 요일 헤더는 전부 동일한 흐린 회색 (색은 날짜 숫자에만)
        fmt_weekday = QTextCharFormat()
        fmt_weekday.setForeground(QColor(CT['fg_3']))
        for day in (Qt.DayOfWeek.Monday, Qt.DayOfWeek.Tuesday, Qt.DayOfWeek.Wednesday,
                    Qt.DayOfWeek.Thursday, Qt.DayOfWeek.Friday,
                    Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
            self.setWeekdayTextFormat(day, fmt_weekday)
        
    def _force_square_cells(self):
        """모든 셀을 CELL_WIDTH x CELL_HEIGHT 직사각형으로 강제 (배치 처리)"""
        from PyQt6.QtWidgets import QTableView
        table = self.findChild(QTableView)
        if not table:
            return

        col_count = table.model().columnCount() if table.model() else 7
        row_count = table.model().rowCount() if table.model() else 6

        # 시그널 차단으로 레이아웃 재계산 1회로 축소
        table.horizontalHeader().blockSignals(True)
        table.verticalHeader().blockSignals(True)
        for c in range(col_count):
            table.setColumnWidth(c, self.CELL_WIDTH)
        for r in range(row_count):
            table.setRowHeight(r, self.CELL_HEIGHT)
        table.horizontalHeader().blockSignals(False)
        table.verticalHeader().blockSignals(False)
        table.viewport().update()
    
    def resizeEvent(self, event):
        """크기 변경 시 정사각형 셀 비율 유지"""
        super().resizeEvent(event)
        self._force_square_cells()
    
    def set_event_dates(self, dates_set):
        """일정이 존재하는 날짜들의 set(QDate)을 받아 갱신하고 다시 그림"""
        self.event_dates = dates_set
        self.updateCells()
        
    def paintCell(self, painter, rect, date):
        from PyQt6.QtCore import Qt, QRect, QDate
        from PyQt6.QtGui import QColor, QBrush, QFont
        
        painter.save()

        # 각 날짜별 렌더링된 사각형 영역을 저장(드래그앤드롭 계산용)
        self._cell_rects[date] = rect

        # ── iOS 캘린더 문법 ──
        # 셀 박스 없음(숫자만), 오늘 = 꽉 찬 액센트 원 + 흰 숫자,
        # 선택일 = 꽉 찬 흰 원 + 반전 숫자(다크모드 iOS 동일), 일정 = 숫자 아래 회색 점
        painter.fillRect(rect, Qt.GlobalColor.transparent)

        is_selected = (date == self.selectedDate())
        is_today = (date == QDate.currentDate())
        has_event = (date in self.event_dates)
        is_current_month = (date.month() == self.monthShown())

        painter.setRenderHint(painter.RenderHint.Antialiasing)

        bg_width = rect.width()
        bg_height = rect.height()
        bg_rect = QRect(rect)

        # 숫자 위치: 셀 상단 쪽 (아래는 일정 점 공간)
        text_rect = QRect(bg_rect.x(), bg_rect.y(), bg_rect.width(), int(bg_rect.height() * 0.75))

        # --- 1. 오늘/선택 하이라이트 (숫자를 감싸는 꽉 찬 원) ---
        circle_size = int(min(bg_width, bg_height) * 0.64)
        circle_rect = QRect(0, 0, circle_size, circle_size)
        circle_rect.moveCenter(text_rect.center())

        if is_today:
            painter.setBrush(QBrush(QColor(CT['accent'])))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(circle_rect)
        elif is_selected and is_current_month:
            painter.setBrush(QBrush(QColor(CT['fg_0'])))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(circle_rect)

        # --- 2. 날짜 텍스트 ---
        font = painter.font()
        font_size = max(9, int(min(bg_width, bg_height) * 0.32))
        font.setPixelSize(font_size)
        font.setFamily("Segoe UI")
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)

        if is_today:
            text_color = QColor("#ffffff")            # 액센트 원 위 흰 숫자
        elif is_selected and is_current_month:
            text_color = QColor(CT['bg_1'])           # 흰 원 위 반전 숫자
        elif not is_current_month:
            text_color = QColor(CT['fg_3'])
        elif date.dayOfWeek() == 7 or is_holiday(date):
            text_color = QColor(CT['red'])            # 일요일/공휴일 빨강 (한국 iOS 동일)
        elif date.dayOfWeek() == 6:
            text_color = QColor(CT['accent'])         # 토요일 파랑 (업무 관행 유지)
        else:
            text_color = QColor(CT['fg_0'])

        painter.setPen(text_color)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, str(date.day()))

        # --- 3. 일정 인디케이터 (숫자 아래 작은 점) ---
        if has_event:
            if is_today:
                dot_color = QColor(CT['accent_hi'])
            elif not is_current_month:
                dot_color = QColor(CT['fg_3'])
            else:
                dot_color = QColor(CT['fg_2'])
            painter.setBrush(QBrush(dot_color))
            painter.setPen(Qt.PenStyle.NoPen)

            dot_size = max(4, int(min(bg_width, bg_height) * 0.09))
            dot_x = int(bg_rect.center().x() - (dot_size / 2))
            dot_y = int(bg_rect.y() + bg_height * 0.78)

            painter.drawEllipse(dot_x, dot_y, dot_size, dot_size)

        painter.restore()

class WheelDateEdit(QDateEdit):
    """세그먼트 선택 없이 마우스 휠만으로 ±1일 조정되는 날짜 입력"""
    def wheelEvent(self, event):
        delta = 1 if event.angleDelta().y() > 0 else -1
        self.setDate(self.date().addDays(delta))
        event.accept()


class WheelTimeEdit(QTimeEdit):
    """세그먼트 선택 없이 마우스 휠만으로 ±30분 조정되는 시간 입력"""
    def wheelEvent(self, event):
        delta = 30 if event.angleDelta().y() > 0 else -30
        self.setTime(self.time().addSecs(delta * 60))
        event.accept()


class ScheduleEditDialog(QDialog):
    """일정 상세 편집 다이얼로그 (갤럭시 리마인더 스타일 팝업)"""
    def __init__(self, schedule: dict, parent=None, is_new=False):
        super().__init__(parent)
        self.schedule = schedule
        self.is_new = is_new
        self.result_data = None
        self.init_ui()

    def init_ui(self):
        from PyQt6.QtWidgets import QCheckBox, QGroupBox, QGridLayout
        from datetime import datetime

        self.setWindowTitle("새 리마인더" if self.is_new else "리마인더 상세 편집")
        self.setFixedSize(380, 620)
        self.setStyleSheet(f"""
            QDialog {{ background-color: {CT['bg_1']}; border: 1px solid {CT['border']}; border-radius: 12px; }}
            QLabel {{ color: {CT['fg_1']}; font-size: 10pt; }}
            QGroupBox {{ border: 1px solid {CT['border_soft']}; border-radius: 8px; margin-top: 10px; padding-top: 15px; color: {CT['fg_2']}; }}
            QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top center; padding: 0 5px; }}
            QLineEdit, QDateEdit, QTimeEdit, QComboBox {{
                background-color: {CT['bg_2']}; border: 1px solid {CT['border_soft']}; color: {CT['fg_0']};
                padding: 6px; border-radius: 8px;
            }}
            QLineEdit:focus, QDateEdit:focus, QTimeEdit:focus, QComboBox:focus {{
                border: 1px solid {CT['accent_border']};
            }}
            QComboBox QAbstractItemView {{
                background-color: {CT['bg_2']}; color: {CT['fg_0']};
                border: 1px solid {CT['border']};
                selection-background-color: {CT['accent_bg']};
                selection-color: {CT['accent_hi']};
            }}
            QPushButton {{
                background-color: {CT['accent']}; color: #ffffff; border: 1px solid {CT['accent_hi']};
                padding: 8px 12px; border-radius: 8px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: {CT['accent_hi']}; }}
            QPushButton#btnCancel {{
                background-color: {CT['bg_2']}; color: {CT['fg_1']}; border: 1px solid {CT['border_soft']};
                font-weight: normal;
            }}
            QPushButton#btnCancel:hover {{ background-color: {CT['bg_3']}; color: {CT['fg_0']}; }}
            QPushButton#btnDelete {{
                background-color: transparent; color: {CT['red']}; border: none;
                font-weight: normal;
            }}
            QPushButton#btnDelete:hover {{ background-color: rgba(250, 104, 99, 30); }}
            QCheckBox {{ color: {CT['fg_1']}; }}
        """)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        
        # 1. 제목
        self.title_edit = QLineEdit(self.schedule.get("title", ""))
        self.title_edit.setPlaceholderText("리마인더 제목")
        self.title_edit.setStyleSheet("font-size: 12pt; font-weight: bold; padding: 10px;")
        layout.addWidget(self.title_edit)
        
        dt_str = self.schedule.get("datetime")
        dt_obj = datetime.fromisoformat(dt_str) if dt_str else datetime.now()
        
        # 2. 날짜/시간 설정 그룹
        time_group = QGroupBox("기한 (목표일시)")
        time_layout = QGridLayout(time_group)

        # 자연어 빠른 지정 — 타이핑으로 기한 즉시 설정 ("내일 14시" 등)
        self.nl_input = QLineEdit()
        self.nl_input.setPlaceholderText("빠른 지정: 내일 14시 · 8/12 9시 반 · 금요일 오후 2시")
        self.nl_input.textChanged.connect(self._on_nl_changed)
        time_layout.addWidget(self.nl_input, 0, 0, 1, 2)

        self.nl_preview = QLabel("")
        self.nl_preview.setStyleSheet(f"color: {CT['fg_3']}; font-size: 8.5pt; background: transparent;")
        self.nl_preview.hide()
        time_layout.addWidget(self.nl_preview, 1, 0, 1, 2)

        self.date_edit = WheelDateEdit(QDate(dt_obj.year, dt_obj.month, dt_obj.day))
        self.date_edit.setCalendarPopup(True)
        from .calendar_popup import apply_popup_calendar_style
        apply_popup_calendar_style(self.date_edit)
        self.date_edit.setToolTip("마우스 휠: 1일 단위 조정")
        time_layout.addWidget(QLabel("날짜:"), 2, 0)
        time_layout.addWidget(self.date_edit, 2, 1)

        self.time_edit = WheelTimeEdit(QTime(dt_obj.hour, dt_obj.minute))
        self.time_edit.setToolTip("마우스 휠: 30분 단위 조정")
        time_layout.addWidget(QLabel("시간:"), 3, 0)
        time_layout.addWidget(self.time_edit, 3, 1)

        # 시간 프리셋 원클릭 버튼 (자주 쓰는 시각)
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        _preset_css = f"""
            QPushButton {{
                background-color: {CT['bg_2']}; color: {CT['fg_1']};
                border: 1px solid {CT['border_soft']}; border-radius: 6px;
                padding: 3px 0px; font-size: 8.5pt; font-weight: normal;
            }}
            QPushButton:hover {{
                background-color: {CT['bg_3']}; color: {CT['fg_0']};
                border: 1px solid {CT['accent_border']};
            }}
        """
        for label, h in (("오전 9시", 9), ("정오", 12), ("오후 2시", 14), ("오후 6시", 18)):
            btn = QPushButton(label)
            btn.setStyleSheet(_preset_css)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFixedHeight(24)
            btn.clicked.connect(lambda _, hh=h: self.time_edit.setTime(QTime(hh, 0)))
            preset_row.addWidget(btn)
        time_layout.addLayout(preset_row, 4, 1)

        self.repeat_combo = QComboBox()
        self.repeat_combo.addItems(["반복 없음", "매 30분", "매 1시간", "매 3시간", "매일", "매주", "매월"])
        repeat_map_rev = {
            "None": 0, "Every30Min": 1, "Hourly": 2, "Every3Hours": 3,
            "Daily": 4, "Weekly": 5, "Monthly": 6
        }
        self.repeat_combo.setCurrentIndex(repeat_map_rev.get(self.schedule.get("repeat", "None"), 0))
        time_layout.addWidget(QLabel("반복:"), 5, 0)
        time_layout.addWidget(self.repeat_combo, 5, 1)

        layout.addWidget(time_group)
        
        # 3. 사전 알림(Alerts) 다중 선택 그룹
        alert_group = QGroupBox("사전 알림 (다중 선택 가능)")
        alert_layout = QVBoxLayout(alert_group)
        
        alerts = self.schedule.get("alerts", [0])
        
        self.chk_0 = QCheckBox("정각 (기한 정시)")
        self.chk_15 = QCheckBox("15분 전")
        self.chk_60 = QCheckBox("1시간 전")
        self.chk_1440 = QCheckBox("1일 전")
        self.chk_2880 = QCheckBox("2일 전")
        
        self.chk_0.setChecked(0 in alerts)
        self.chk_15.setChecked(15 in alerts)
        self.chk_60.setChecked(60 in alerts)
        self.chk_1440.setChecked(1440 in alerts)
        self.chk_2880.setChecked(2880 in alerts)
        
        alert_layout.addWidget(self.chk_0)
        alert_layout.addWidget(self.chk_15)
        alert_layout.addWidget(self.chk_60)
        alert_layout.addWidget(self.chk_1440)
        alert_layout.addWidget(self.chk_2880)
        
        layout.addWidget(alert_group)
        
        # 4. 메모
        self.note_edit = QLineEdit(self.schedule.get("note", ""))
        self.note_edit.setPlaceholderText("메모 추가...")
        layout.addWidget(self.note_edit)
        
        layout.addStretch()
        
        # 5. 버튼
        btn_layout = QHBoxLayout()
        self.btn_del = QPushButton("삭제")
        self.btn_del.setObjectName("btnDelete")
        self.btn_del.clicked.connect(self.on_delete)
        if self.is_new:
            self.btn_del.hide()  # 새 일정 추가 팝업에는 삭제 버튼 불필요

        self.btn_save = QPushButton("저장")
        self.btn_save.clicked.connect(self.on_save)

        self.btn_cancel = QPushButton("취소")
        self.btn_cancel.setObjectName("btnCancel")
        self.btn_cancel.clicked.connect(self.reject)

        btn_layout.addWidget(self.btn_del)
        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_save)

        layout.addLayout(btn_layout)

        # 열리자마자 제목부터 입력 가능하도록
        self.title_edit.setFocus()
        
    def _on_nl_changed(self, text):
        """자연어 기한 입력 → 날짜/시간 위젯에 즉시 반영 + 미리보기"""
        from core.schedule_parser import parse_quick_schedule
        from datetime import date as _date
        if not text.strip():
            self.nl_preview.hide()
            return

        base_qd = self.date_edit.date()
        parsed = parse_quick_schedule(
            text,
            base_date=_date(base_qd.year(), base_qd.month(), base_qd.day()),
            allow_empty_title=True,
        )
        if parsed and (parsed['date_explicit'] or parsed['time_explicit']):
            dt = parsed['datetime']
            if parsed['date_explicit']:
                self.date_edit.setDate(QDate(dt.year, dt.month, dt.day))
            if parsed['time_explicit']:
                self.time_edit.setTime(QTime(dt.hour, dt.minute))
            weekdays = ["월", "화", "수", "목", "금", "토", "일"]
            qd = self.date_edit.date()
            qt = self.time_edit.time()
            wd = weekdays[qd.dayOfWeek() - 1]
            self.nl_preview.setText(f"→  {qd.month()}월 {qd.day()}일 ({wd}) {qt.toString('HH:mm')}")
            self.nl_preview.setStyleSheet(f"color: {CT['accent_hi']}; font-size: 8.5pt; background: transparent;")
        else:
            self.nl_preview.setText("해석할 수 없는 표현입니다 (예: 내일 14시)")
            self.nl_preview.setStyleSheet(f"color: {CT['fg_3']}; font-size: 8.5pt; background: transparent;")
        self.nl_preview.show()

    def get_alerts(self):
        res = []
        if self.chk_0.isChecked(): res.append(0)
        if self.chk_15.isChecked(): res.append(15)
        if self.chk_60.isChecked(): res.append(60)
        if self.chk_1440.isChecked(): res.append(1440)
        if self.chk_2880.isChecked(): res.append(2880)
        if not res: res.append(0) # 최소 1개는 있도록 보정
        return res
        
    def on_save(self):
        from datetime import datetime
        qdate = self.date_edit.date()
        qtime = self.time_edit.time()
        new_dt = datetime(qdate.year(), qdate.month(), qdate.day(), qtime.hour(), qtime.minute())
        
        repeat_map = {
            "반복 없음": "None", "매 30분": "Every30Min", "매 1시간": "Hourly",
            "매 3시간": "Every3Hours", "매일": "Daily", "매주": "Weekly", "매월": "Monthly"
        }
        
        self.result_data = {
            "action": "save",
            "title": self.title_edit.text() if self.title_edit.text() else "제목 없음",
            "datetime": new_dt,
            "repeat": repeat_map.get(self.repeat_combo.currentText(), "None"),
            "alerts": self.get_alerts(),
            "note": self.note_edit.text()
        }
        self.accept()
        
    def on_delete(self):
        self.result_data = {"action": "delete"}
        self.accept()


class ScheduleCardWidget(QFrame):
    """개별 일정 카드 위젯 (애플 리마인더 라인 스타일로 리뉴얼)"""
    def __init__(self, schedule: dict, main_widget, parent=None):
        super().__init__(parent)
        self.schedule = schedule
        self.main_widget = main_widget # MK3ScheduleOnlyWidget 참조
        self.init_ui()
        
    def init_ui(self):
        from datetime import datetime
        
        # 완전 투명 바탕 테마 (부모 리스트의 밑줄로 구분됨)
        is_completed = self.schedule.get("completed", False)
        self.setStyleSheet("""
            QFrame { background-color: transparent; border: none; }
        """)
        
        self.setMinimumHeight(45)  # 한 줄 높이 슬림화
        
        layout = QHBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(15)
        
        # 1. 항목 식별 색상 지정 (애플 캘린더 파스텔톤 적용)
        colors = ["#6CC3F9", "#C695F4", "#80D478", "#FBA35A", "#FC7588", "#70D7CC"]
        title_hash = sum(ord(c) for c in self.schedule.get("title", ""))
        dot_color = colors[title_hash % len(colors)]
        
        # 완료 상태 (플랫한 원형 파스텔 점 느낌)
        self.chk_complete = QCheckBox()
        # 미완료: 꽉 찬 파스텔톤 색상
        chk_style = f"QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 7px; background-color: {dot_color}; border: none; }}"
        if is_completed:
            # 완료: 안쪽 투명(또는 매우 옅음) + 외곽선
            chk_style += f"QCheckBox::indicator:checked {{ background-color: transparent; border: 2px solid {dot_color}; image: url(none); opacity: 0.5; }}"
        self.chk_complete.setStyleSheet(chk_style)
        self.chk_complete.setChecked(is_completed)
        self.chk_complete.clicked.connect(self.toggle_complete)
        layout.addWidget(self.chk_complete)
        
        # 2. 텍스트 컨테이너
        text_layout = QVBoxLayout()
        text_layout.setSpacing(0)
        
        # 제목
        title_text = self.schedule.get("title", "")
        self.lbl_title = QLabel(title_text)
        # 글자 크기 조금 더 키움 (11pt -> 13pt)
        font_str = f"font-size: 13pt; font-weight: 500; font-family: 'Segoe UI', sans-serif; color: {CT['fg_0']};"
        if is_completed:
            # 너무 어둡지 않게 색상 상향 조정
            font_str += f" text-decoration: line-through; color: {CT['fg_3']};"
        self.lbl_title.setStyleSheet(font_str)
        text_layout.addWidget(self.lbl_title)
        
        # 시간, 설정 요약
        dt_str = self.schedule.get("datetime")
        if dt_str:
            try:
                dt_obj = datetime.fromisoformat(dt_str)
                weekdays = ["월", "화", "수", "목", "금", "토", "일"]
                wd = weekdays[dt_obj.weekday()]
                # "3월 3일 (화) · 11:00 AM" 형식 만들기
                time_str = f"{dt_obj.month}월 {dt_obj.day}일 ({wd}) · {dt_obj.strftime('%I:%M %p')}"
            except ValueError: time_str = dt_str
        else:
            time_str = "하루 종일"
            
        alerts = self.schedule.get("alerts", [])
        alert_str = f"알림 {len(alerts)}개" if (alerts and alerts != [0]) else ""
        repeat = self.schedule.get("repeat", "None")
        repeat_str = "" if repeat == "None" else "반복됨"

        # 스누즈 상태 표시
        snooze_str = ""
        snooze_until = self.schedule.get("snooze_until")
        if snooze_until and not is_completed:
            try:
                snooze_dt = datetime.fromisoformat(snooze_until)
                snooze_str = f"스누즈 {snooze_dt.strftime('%H:%M')}"
            except ValueError:
                pass

        # 기한 경과 확인
        is_overdue = False
        if dt_str and not is_completed:
            try:
                if datetime.fromisoformat(dt_str) < datetime.now():
                    is_overdue = True
            except ValueError:
                pass

        # 디테일 라벨 조합
        parts = [p for p in [time_str, snooze_str, alert_str, repeat_str] if p]
        desc = " · ".join(parts)

        self.lbl_desc = QLabel(desc)
        if is_overdue:
            desc_color = CT['red']    # 기한 경과: 빨간색
        elif snooze_str:
            desc_color = CT['amber']  # 스누즈 중: 앰버
        elif is_completed:
            desc_color = CT['fg_3']
        else:
            desc_color = CT['fg_3']
        self.lbl_desc.setStyleSheet(f"font-size: 10pt; color: {desc_color}; font-family: 'Segoe UI', sans-serif;")
        text_layout.addWidget(self.lbl_desc)
        
        layout.addLayout(text_layout, stretch=1)
        
        # 3. 상세 관리 버튼 (MoreV 글리프 ghost 버튼)
        self.btn_edit = QPushButton("")
        self.btn_edit.setFixedSize(20, 20)
        self.btn_edit.setIcon(QIcon(pixmap("MoreV", size=14, color=CT['fg_2'])))
        self.btn_edit.setIconSize(QSize(14, 14))
        self.btn_edit.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent; border: none; border-radius: 6px;
            }}
            QPushButton:hover {{ background-color: {CT['bg_3']}; }}
        """)
        self.btn_edit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit.clicked.connect(self.open_menu)
        layout.addWidget(self.btn_edit)

    def open_menu(self):
        """⋮ 버튼 메뉴: 편집 / 스누즈 / 완료 / 삭제 (더블클릭=바로 편집은 그대로)"""
        from calendar_manager import SNOOZE_PRESETS, minutes_until
        from datetime import datetime as _dt

        menu_css = f"""
            QMenu {{
                background-color: {CT['bg_2']}; color: {CT['fg_0']};
                border: 1px solid {CT['border']}; border-radius: 8px; padding: 4px;
            }}
            QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
            QMenu::item:selected {{ background-color: {CT['accent_bg']}; color: {CT['accent_hi']}; }}
            QMenu::separator {{ height: 1px; background: {CT['border_soft']}; margin: 4px 8px; }}
        """
        menu = QMenu(self)
        menu.setStyleSheet(menu_css)

        menu.addAction("편집…", self.open_edit_dialog)

        is_completed = self.schedule.get("completed", False)
        if not is_completed:
            snooze_menu = menu.addMenu("스누즈")
            snooze_menu.setStyleSheet(menu_css)
            for label, mins in SNOOZE_PRESETS:
                snooze_menu.addAction(label, lambda m=mins: self._snooze(m))
            snooze_menu.addSeparator()
            if _dt.now().hour < 14:
                snooze_menu.addAction("오늘 오후 2시", lambda: self._snooze(minutes_until(14)))
            snooze_menu.addAction("내일 아침 9시", lambda: self._snooze(minutes_until(9, days_ahead=1)))
            snooze_menu.addSeparator()
            snooze_menu.addAction("직접 입력…", self._snooze_custom)

        menu.addSeparator()
        if is_completed:
            menu.addAction("완료 해제", lambda: self._set_completed(False))
        else:
            menu.addAction("완료 처리", lambda: self._set_completed(True))
        menu.addAction("삭제", self._delete_schedule)

        menu.exec(self.btn_edit.mapToGlobal(self.btn_edit.rect().bottomLeft()))

    def _snooze(self, minutes):
        self.main_widget.schedule_manager.snooze_schedule(self.schedule["id"], minutes)
        self.main_widget.refresh_schedules()

    def _snooze_custom(self):
        from PyQt6.QtWidgets import QInputDialog
        minutes, ok = QInputDialog.getInt(
            self.window(), "스누즈 직접 입력", "몇 분 뒤에 다시 알릴까요?", 30, 1, 1440, 5)
        if ok:
            self._snooze(minutes)

    def _set_completed(self, value):
        self.main_widget.schedule_manager.update_schedule(self.schedule["id"], completed=value)
        self.main_widget.refresh_schedules()

    def _delete_schedule(self):
        self.main_widget.schedule_manager.delete_schedule(self.schedule["id"])
        self.main_widget.refresh_schedules()

    def toggle_complete(self):
        new_status = self.chk_complete.isChecked()
        self.main_widget.schedule_manager.update_schedule(self.schedule["id"], completed=new_status)
        self.main_widget.refresh_schedules()
        
    def open_edit_dialog(self):
        dialog = ScheduleEditDialog(self.schedule, self.window())
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        data = dialog.result_data if accepted else None
        dialog.deleteLater()
        if accepted:
            if data["action"] == "delete":
                self.main_widget.schedule_manager.delete_schedule(self.schedule["id"])
            elif data["action"] == "save":
                self.main_widget.schedule_manager.update_schedule(
                    self.schedule["id"], 
                    title=data["title"],
                    datetime=data["datetime"],
                    repeat=data["repeat"],
                    alerts=data["alerts"],
                    note=data["note"]
                )
            self.main_widget.refresh_schedules()


class MK3ScheduleOnlyWidget(QWidget):
    """MK3 - 일정 관리 전용 위젯 (중앙 패널)"""
    
    def __init__(self, schedule_manager=None, notifier=None, parent=None, start_reminder=True):
        super().__init__(parent)
        self.schedule_manager = schedule_manager if schedule_manager else LocalScheduleManager()
        self.notifier = notifier if notifier else WindowsNotifier()
        self.init_ui()

        # 스누즈/완료/반복 등 데이터 변경 시 UI 자동 갱신 (스레드 안전)
        self.schedule_manager.register_ui_callback(
            lambda: QTimer.singleShot(0, self.refresh_schedules)
        )

        # 알림 루프는 관리자 전용 — standard에서는 시작하지 않고,
        # 관리자 잠금 해제 시 메인 윈도우가 start_reminder_loop()를 호출한다
        if start_reminder:
            self.schedule_manager.start_reminder_loop(1)
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(15)
        # (SCHEDULE MANAGER 및 하위 타이틀 등 불필요한 헤더는 모두 애플 캘린더 스타일을 위해 제거)
        split_layout = QHBoxLayout()
        split_layout.setSpacing(20)
        
        # --- 좌측 달력 영역 (네비게이션 + 달력) ---
        left_layout = QVBoxLayout()
        left_layout.setSpacing(8)
        
        # === 커스텀 네비게이션 헤더 (Apple Calendar 스타일) ===
        nav_layout = QHBoxLayout()
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(5)
        
        # < > 화살표 (Chevron 글리프 ghost 버튼)
        btn_style = f"""
            QPushButton {{
                background-color: transparent; border: none; border-radius: 6px;
                padding: 2px;
            }}
            QPushButton:hover {{ background-color: {CT['bg_3']}; }}
        """
        # 1. 왼쪽 그룹 (< > 화살표)
        left_group = QHBoxLayout()
        left_group.setSpacing(5)
        chevron_px = pixmap("Chevron", size=16, color=CT['fg_2'])
        self.btn_prev_month = QPushButton("")
        self.btn_prev_month.setIcon(QIcon(chevron_px.transformed(QTransform().rotate(180))))
        self.btn_prev_month.setIconSize(QSize(16, 16))
        self.btn_prev_month.setStyleSheet(btn_style)
        self.btn_prev_month.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev_month.setFixedSize(30, 30)
        left_group.addWidget(self.btn_prev_month)

        self.btn_next_month = QPushButton("")
        self.btn_next_month.setIcon(QIcon(chevron_px))
        self.btn_next_month.setIconSize(QSize(16, 16))
        self.btn_next_month.setStyleSheet(btn_style)
        self.btn_next_month.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next_month.setFixedSize(30, 30)
        left_group.addWidget(self.btn_next_month)
        
        # 2. 타이틀 ("2026년 3월") — 애플 캘린더 문법: 타이틀 왼쪽, 컨트롤 오른쪽
        self.lbl_cal_title = QLabel()
        self.lbl_cal_title.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_cal_title.setStyleSheet(f"""
            color: {CT['fg_0']}; font-size: 20pt; font-weight: bold;
            font-family: 'Segoe UI', sans-serif;
        """)

        nav_layout.addWidget(self.lbl_cal_title)
        nav_layout.addStretch()
        nav_layout.addLayout(left_group)

        # + 버튼 (Plus 글리프 ghost 버튼)
        self.btn_add_schedule = QPushButton("")
        self.btn_add_schedule.setIcon(QIcon(pixmap("Plus", size=16, color=CT['fg_2'])))
        self.btn_add_schedule.setIconSize(QSize(16, 16))
        self.btn_add_schedule.setStyleSheet(btn_style)
        self.btn_add_schedule.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_schedule.setFixedSize(30, 30)
        nav_layout.addWidget(self.btn_add_schedule)
        
        # 달력 + 헤더를 담을 컨테이너 (좌측 정렬 및 너비 고정용)
        cal_container = QVBoxLayout()
        cal_container.setSpacing(25)  # 네비게이션 헤더와 달력 사이의 여백 추가 (이미지 반영)
        
        # 네비게이션 헤더에 달력과 동일한 고정 너비 적용 (CELL_WIDTH * 7)
        nav_widget = QWidget()
        nav_widget.setLayout(nav_layout)
        nav_widget.setFixedWidth(HUDStyleCalendar.CELL_WIDTH * 7)
        cal_container.addWidget(nav_widget)
        
        self.calendar = HUDStyleCalendar()
        self.calendar.clicked.connect(self._on_calendar_clicked)
        self.calendar.activated.connect(self._on_calendar_activated) # 더블클릭/엔터
        cal_container.addWidget(self.calendar)
        
        # 좌측 레이아웃(달력)에 컨테이너 배치 (위쪽으로 밀착)
        left_layout.addLayout(cal_container, stretch=0)
        left_layout.addStretch(1)

        # 네비게이션 버튼 연결
        self.btn_prev_month.clicked.connect(self.calendar.showPreviousMonth)
        self.btn_next_month.clicked.connect(self.calendar.showNextMonth)
        self.btn_add_schedule.clicked.connect(self._on_add_button_clicked)
        self.calendar.currentPageChanged.connect(self._update_calendar_title)
        self._update_calendar_title()
        
        split_layout.addLayout(left_layout, stretch=1) # 달력 영역 (고정 크기이므로 스레치는 리스트에 양보)
        
        # --- 우측 일정 리스트 영역 ---
        right_layout = QVBoxLayout()
        right_layout.setContentsMargins(20, 0, 10, 0)
        
        list_header = QHBoxLayout()
        # 중앙 정렬을 양쪽 스페이서로 구현
        list_header.addStretch(1)
        self.lbl_list_header = QLabel("전체 일정")
        self.lbl_list_header.setStyleSheet(f"color: {CT['fg_0']}; font-size: 12pt; font-weight: bold; font-family: 'Segoe UI', sans-serif;")
        self.lbl_list_header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        list_header.addWidget(self.lbl_list_header, stretch=0)
        
        list_header.addStretch(1)
        
        self.btn_show_all = QPushButton("모두 보기")
        self.btn_show_all.setStyleSheet(f"background-color: transparent; color: {CT['accent']}; font-weight: bold; text-decoration: none; border: none;")
        self.btn_show_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_show_all.clicked.connect(self.show_all_schedules)
        self.btn_show_all.hide()  # 평소(전체보기일 때)는 숨김
        # btn_show_all 이 보여질 때를 위해 약간의 트릭
        list_header.addWidget(self.btn_show_all)
        
        right_layout.addLayout(list_header)

        # === 빠른 일정 추가 (자연어 한 줄 입력, Enter로 즉시 등록) ===
        self.quick_add_input = QLineEdit()
        self.quick_add_input.setPlaceholderText("＋ 예: 내일 14시 검역 서류 확인 · 금요일 9시 전화 — Enter로 추가")
        self.quick_add_input.setMinimumHeight(36)
        self.quick_add_input.setClearButtonEnabled(True)
        self.quick_add_input.setStyleSheet(f"""
            QLineEdit {{
                background-color: {CT['bg_2']};
                border: 1px solid {CT['border_soft']};
                border-radius: 10px;
                color: {CT['fg_0']};
                padding: 6px 12px;
                font-size: 10.5pt;
            }}
            QLineEdit:focus {{ border: 1px solid {CT['accent_border']}; }}
        """)
        self.quick_add_input.textChanged.connect(self._update_quick_preview)
        self.quick_add_input.returnPressed.connect(self._on_quick_add)
        right_layout.addWidget(self.quick_add_input)

        # 실시간 파싱 미리보기 ("→ 7월 10일 (목) 14:00 · 검역 서류 확인")
        self.quick_preview = QLabel("")
        self.quick_preview.setStyleSheet(
            f"color: {CT['fg_3']}; font-size: 9pt; background: transparent; padding-left: 6px;"
        )
        self.quick_preview.hide()
        right_layout.addWidget(self.quick_preview)

        # 리스트 위젯 껍데기 투명화 (애플 스타일의 줄바꿈 선만 유지)
        self.schedule_list = QListWidget()
        self.schedule_list.setStyleSheet(f"""
            QListWidget {{
                background-color: transparent;
                border: none;
                color: {CT['fg_0']};
                font-size: 10pt;
                outline: none;
            }}
            QListWidget::item {{
                padding: 6px 0px;
                border-bottom: 1px solid {CT['border_soft']};
            }}
            QListWidget::item:selected {{
                background-color: transparent;
            }}
            QListWidget::item:focus {{
                outline: none;
            }}
        """)
        self.schedule_list.itemDoubleClicked.connect(self._on_schedule_item_clicked)
        self.schedule_list.keyPressEvent = self._on_schedule_key_press
        right_layout.addWidget(self.schedule_list)
        
        split_layout.addLayout(right_layout, stretch=2) # 우측 일정 리스트 영역 비율
        
        layout.addLayout(split_layout, stretch=1)
        
        self.current_filter_date = None # 필터링 날짜 저장용 변수
        
        QTimer.singleShot(100, self.refresh_schedules)
        
        self.refresh_schedules()
    
    def refresh_schedules(self):
        from PyQt6.QtCore import QDate
        from datetime import datetime as dt

        schedules = self.schedule_manager.list_schedules(include_completed=True)
        
        active_schedules = []
        completed_schedules = []
        event_dates = set()
        
        for schedule in schedules:
            is_completed = schedule.get("completed", False)
            
            # 시간 파싱하여 달력 뱃지용 Set에 달아두기
            date_obj = None
            if "datetime" in schedule:
                try:
                    s_dt = dt.fromisoformat(schedule["datetime"])
                    date_obj = QDate(s_dt.year, s_dt.month, s_dt.day)
                    if not is_completed:
                        event_dates.add(date_obj)
                except (ValueError, KeyError): pass
                
            # 현재 필터링 상태면 해당 날짜만 리스트업
            if self.current_filter_date and date_obj != self.current_filter_date:
                continue
                
            if is_completed:
                completed_schedules.append(schedule)
            else:
                active_schedules.append(schedule)
                
        # 달력 위젯 갱신 (점 찍기)
        self.calendar.set_event_dates(event_dates)
        
        # 필터 라벨 갱신 (Apple Calendar 스타일: "3월 3일 월요일")
        if self.current_filter_date:
            weekday_names = ["", "월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]
            d = self.current_filter_date
            weekday = weekday_names[d.dayOfWeek()]
            self.lbl_list_header.setText(f"{d.month()}월 {d.day()}일 {weekday}")
            self.btn_show_all.show()
        else:
            self.lbl_list_header.setText("전체 일정")
            self.btn_show_all.hide()
            
        # 표시 내용이 직전 렌더와 동일하면 카드 재생성 생략
        # (같은 날짜 재클릭, 변경 없는 갱신 호출 등에서 전체 리빌드 방지)
        import json as _json
        render_sig = (
            self.current_filter_date.toString() if self.current_filter_date else None,
            _json.dumps(active_schedules + completed_schedules,
                        ensure_ascii=False, sort_keys=True, default=str),
        )
        if render_sig == getattr(self, '_render_sig', None):
            return
        self._render_sig = render_sig

        # 리스트 렌더링
        self.schedule_list.clear()
        for schedule in active_schedules + completed_schedules:
            try:
                item = QListWidgetItem(self.schedule_list)
                card = ScheduleCardWidget(schedule, self)
                item.setSizeHint(card.sizeHint())
                item.setData(Qt.ItemDataRole.UserRole, schedule["id"])

                self.schedule_list.addItem(item)
                self.schedule_list.setItemWidget(item, card)
            except Exception as e: pass
            
    def show_all_schedules(self):
        """달력 연동 필터링을 해제하고 전체를 보여줌"""
        self.current_filter_date = None
        self.refresh_schedules()
        
    def _on_calendar_clicked(self, date):
        """달력 특정 날짜 단일 클릭: 해당 일자 필터링"""
        self.current_filter_date = date
        self.refresh_schedules()
        
    def _on_calendar_activated(self, date):
        """달력 특정 날짜 더블클릭/엔터: 빈 해당 일자 일정 추가 팝업 띄우기"""
        from datetime import datetime as dt
        # 새 빈 스케줄 더미 생성 — 기본 시간: 오늘이면 다음 정시, 다른 날이면 09:00
        now = dt.now()
        if (date.year(), date.month(), date.day()) == (now.year, now.month, now.day):
            default_hour = min(now.hour + 1, 23)
        else:
            default_hour = 9
        dummy_dt = dt(date.year(), date.month(), date.day(), default_hour, 0)
        
        dummy_schedule = {
            "title": "",
            "datetime": dummy_dt.isoformat(),
            "repeat": "None",
            "alerts": [0]
        }

        dialog = ScheduleEditDialog(dummy_schedule, self, is_new=True)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        data = dialog.result_data if accepted else None
        dialog.deleteLater()
        if accepted:
            if data["action"] == "save":
                self.schedule_manager.add_schedule(
                    title=data["title"],
                    dt=data["datetime"],
                    repeat=data["repeat"],
                    alerts=data["alerts"],
                    note=data.get("note", "")
                )
            self.refresh_schedules()
        
    def _update_calendar_title(self, year=None, month=None):
        """커스텀 네비게이션 헤더의 년월 타이틀 갱신"""
        if year is None or month is None:
            year = self.calendar.yearShown()
            month = self.calendar.monthShown()
        self.lbl_cal_title.setText(f"{year}년 {month}월")
    
    def _on_add_button_clicked(self):
        """+ 버튼 클릭: 현재 선택된 날짜에 일정 추가"""
        date = self.calendar.selectedDate()
        self._on_calendar_activated(date)

    # ── 빠른 일정 추가 (자연어 한 줄 입력) ──
    def _quick_base_date(self):
        """빠른 입력의 기본 날짜 = 달력에서 필터 중인 날짜 (없으면 None=오늘)"""
        from datetime import date as _date
        if self.current_filter_date:
            d = self.current_filter_date
            return _date(d.year(), d.month(), d.day())
        return None

    def _update_quick_preview(self, text):
        """입력 중 실시간 파싱 결과 미리보기 — 모호한 입력도 결과를 보고 확인 가능"""
        from core.schedule_parser import parse_quick_schedule
        if not text.strip():
            self.quick_preview.hide()
            return
        parsed = parse_quick_schedule(text, base_date=self._quick_base_date())
        if parsed:
            dt = parsed['datetime']
            weekdays = ["월", "화", "수", "목", "금", "토", "일"]
            wd = weekdays[dt.weekday()]
            self.quick_preview.setText(
                f"→  {dt.month}월 {dt.day}일 ({wd}) {dt.strftime('%H:%M')}  ·  {parsed['title']}"
            )
            self.quick_preview.setStyleSheet(
                f"color: {CT['accent_hi']}; font-size: 9pt; background: transparent; padding-left: 6px;"
            )
        else:
            self.quick_preview.setText("제목을 입력하세요 (예: 내일 14시 검역 서류 확인)")
            self.quick_preview.setStyleSheet(
                f"color: {CT['fg_3']}; font-size: 9pt; background: transparent; padding-left: 6px;"
            )
        self.quick_preview.show()

    def _on_quick_add(self):
        """Enter로 빠른 일정 등록"""
        from core.schedule_parser import parse_quick_schedule
        text = self.quick_add_input.text()
        parsed = parse_quick_schedule(text, base_date=self._quick_base_date())
        if not parsed:
            return
        self.schedule_manager.add_schedule(
            title=parsed['title'],
            dt=parsed['datetime'],
            alerts=[0],
        )
        self.quick_add_input.clear()
        self.quick_preview.hide()
        self.refresh_schedules()
        
    def _on_schedule_item_clicked(self, item):
        """더미 핸들러: 카드 내에서 자체 처리하므로 리스트 더블클릭은 Edit을 바로 띄우도록 우회"""
        schedule_id = item.data(Qt.ItemDataRole.UserRole)
        if not schedule_id: return
        
        # 카드를 트리거
        widget = self.schedule_list.itemWidget(item)
        if hasattr(widget, "open_edit_dialog"):
            widget.open_edit_dialog()
            
    def _on_schedule_key_press(self, event):
        """Delete 키로 선택된 일정 삭제"""
        from PyQt6.QtWidgets import QListWidget
        
        if event.key() == Qt.Key.Key_Delete:
            current_item = self.schedule_list.currentItem()
            if current_item:
                schedule_id = current_item.data(Qt.ItemDataRole.UserRole)
                if schedule_id:
                    from .dialogs import JarvisMessageBox
                    if not JarvisMessageBox.question(self, "일정 삭제", "선택한 일정을 삭제할까요?"):
                        return
                    self.schedule_manager.delete_schedule(schedule_id)
                    self.refresh_schedules()
        else:
            QListWidget.keyPressEvent(self.schedule_list, event)
            
    def test_notification(self):
        self.notifier.show_toast("📅 TRADIS MH 알림 테스트", "일정관리 알림이 정상 작동합니다!", duration=5)


class MK3MemoOnlyWidget(QWidget):
    """MK3 - 메모 관리 전용 위젯 (오른쪽 패널) - Multi-Tab Support"""
    hotkey_settings_clicked = pyqtSignal()  # 단축키 설정 버튼 시그널
    
    def __init__(self, schedule_manager=None, parent=None):
        super().__init__(parent)
        self.schedule_manager = schedule_manager if schedule_manager else LocalScheduleManager()
        
        self.save_timer = QTimer()
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(1000)
        self.save_timer.timeout.connect(self._save_current_memo)
        
        self.memo_counter = 0  # 새 메모 번호 카운터
        
        self.init_ui()
        self._load_all_memos()
        self.schedule_manager.register_memo_callback(self._on_memo_saved)
    
    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # 헤더
        header_container = QWidget()
        header_container.setFixedHeight(40)
        header_layout = QHBoxLayout(header_container)
        header_layout.setContentsMargins(10, 5, 10, 5)
        
        header = QLabel("MK3 - 메모장")
        header.setStyleSheet(f"color: {CT['fg_2']}; font-size: 9pt; font-weight: 700; letter-spacing: 1.5px;")
        header_layout.addWidget(header)

        header_layout.addStretch()

        # 아이콘 전용 ghost 버튼 스타일
        ghost_btn_style = f"""
            QPushButton {{
                background-color: transparent; border: none; border-radius: 6px;
            }}
            QPushButton:hover {{ background-color: {CT['bg_3']}; }}
        """

        # AI 정리 버튼 (보조 버튼 스타일)
        btn_organize = QPushButton("정리")
        btn_organize.setIcon(QIcon(pixmap("Sparkles", size=14, color=CT['fg_2'])))
        btn_organize.setIconSize(QSize(14, 14))
        btn_organize.setStyleSheet(f"""
            QPushButton {{
                background-color: {CT['bg_2']}; border: 1px solid {CT['border_soft']};
                border-radius: 8px; padding: 6px 12px; color: {CT['fg_1']};
            }}
            QPushButton:hover {{ background-color: {CT['bg_3']}; color: {CT['fg_0']}; }}
        """)
        btn_organize.setFixedSize(85, 32)
        btn_organize.setToolTip("AI로 메모 내용 정리")
        btn_organize.clicked.connect(self._organize_memo_with_ai)
        header_layout.addWidget(btn_organize)

        # 새 메모 추가 버튼 (ghost)
        btn_add = QPushButton("")
        btn_add.setIcon(QIcon(pixmap("Plus", size=14, color=CT['fg_2'])))
        btn_add.setIconSize(QSize(14, 14))
        btn_add.setStyleSheet(ghost_btn_style)
        btn_add.setFixedSize(38, 32)
        btn_add.setToolTip("새 메모 추가")
        btn_add.clicked.connect(self._add_new_memo)
        header_layout.addWidget(btn_add)

        # 단축키 설정 버튼 (ghost)
        btn_settings = QPushButton("")
        btn_settings.setIcon(QIcon(pixmap("Settings", size=14, color=CT['fg_2'])))
        btn_settings.setIconSize(QSize(14, 14))
        btn_settings.setStyleSheet(ghost_btn_style)
        btn_settings.setFixedSize(38, 32)
        btn_settings.setToolTip("단축키 설정")
        btn_settings.clicked.connect(self.hotkey_settings_clicked.emit)
        header_layout.addWidget(btn_settings)
        
        layout.addWidget(header_container)
        
        # 탭 위젯
        self.tab_widget = QTabWidget()
        self.tab_widget.setTabsClosable(True)
        self.tab_widget.setMovable(True)
        self.tab_widget.setUsesScrollButtons(True)  # 스크롤 버튼 활성화
        self.tab_widget.tabCloseRequested.connect(self._close_tab)
        self.tab_widget.currentChanged.connect(self._on_tab_changed)
        self.tab_widget.tabBarDoubleClicked.connect(self._rename_tab)
        
        self.tab_widget.setStyleSheet(f"""
            QTabWidget::pane {{
                border: none;
                background-color: transparent;
            }}
            QTabBar {{
                background: transparent;
            }}
            QTabBar::tab {{
                background-color: {CT['bg_2']};
                color: {CT['fg_2']};
                padding: 6px 24px 6px 10px;
                margin-right: 3px;
                border: 1px solid {CT['border_soft']};
                border-bottom: none;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                min-width: 60px;
                max-width: 120px;
            }}
            QTabBar::tab:selected {{
                background-color: {CT['accent_bg']};
                color: {CT['accent_hi']};
                border: 1px solid {CT['accent_border']};
                border-bottom: 2px solid {CT['accent']};
            }}
            QTabBar::tab:hover:!selected {{
                background-color: {CT['bg_3']};
                color: {CT['fg_1']};
                border: 1px solid {CT['border']};
            }}
            QTabBar::close-button {{
                subcontrol-position: right;
                subcontrol-origin: padding;
                width: 16px;
                height: 16px;
                border-radius: 8px;
                background: transparent;
                margin-right: 2px;
            }}
            QTabBar::close-button:hover {{
                background-color: rgba(250, 104, 99, 60);
            }}
            QTabBar::scroller {{
                width: 24px;
            }}
            QTabBar QToolButton {{
                background-color: {CT['bg_2']};
                border: 1px solid {CT['border_soft']};
                border-radius: 4px;
                color: {CT['fg_2']};
            }}
            QTabBar QToolButton:hover {{
                background-color: {CT['bg_3']};
            }}
        """)
        
        # 탭 우클릭 메뉴 활성화
        self.tab_widget.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tab_widget.tabBar().customContextMenuRequested.connect(self._show_tab_context_menu)
        
        layout.addWidget(self.tab_widget)
    
    def focus_current_memo(self):
        """현재 활성 메모에 포커스 설정 (글로벌 단축키용)"""
        index = self.tab_widget.currentIndex()
        if index >= 0:
            editor = self.tab_widget.widget(index)
            if isinstance(editor, QTextEdit):
                editor.setFocus()

    def reload_memos(self):
        """저장소 기준으로 메모 탭 전체 재구성 (메모 트레이 ↔ 메인 동기화용)

        같은 schedule_manager를 공유하는 위젯이 둘일 때(일정 탭 + 메모 트레이),
        한쪽에서 수정한 내용을 다른 쪽이 낡은 편집기 내용으로 덮어쓰지 않도록
        표시 전환 시점에 호출한다.
        """
        self.save_all_memos()   # 고친 내용(아직 저장 전)만 먼저 저장
        self.save_timer.stop()
        self.tab_widget.blockSignals(True)
        while self.tab_widget.count():
            w = self.tab_widget.widget(0)
            self.tab_widget.removeTab(0)
            w.deleteLater()
        self.tab_widget.blockSignals(False)
        self.memo_counter = 0
        self._load_all_memos()


    def _create_memo_editor(self) -> QTextEdit:
        """메모 편집기 생성"""
        editor = QTextEdit()
        editor.setPlaceholderText("자유롭게 내용을 작성하세요... (자동 저장됨)")
        editor.setFrameShape(QFrame.Shape.NoFrame)
        editor.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        editor.setAcceptRichText(False)  # Plain text만 허용 (서식 붙여넣기 방지)
        
        editor.setStyleSheet(f"""
            QTextEdit {{
                background-color: transparent;
                color: {CT['fg_0']};
                font-size: 11pt;
                line-height: 1.6;
                selection-background-color: rgba(75, 163, 247, 90);
                selection-color: {CT['fg_0']};
                padding: 10px;
                border: none;
            }}
        """)
        
        editor.textChanged.connect(self._on_text_changed)
        return editor
    
    def _load_all_memos(self):
        """저장된 모든 메모 로드"""
        memos = self.schedule_manager.list_memos()
        
        if not memos and self.schedule_manager.load_failed:
            # 못 읽은 것이지 메모가 없는 것이 아니다 — 새 메모를 만들지 않는다
            editor = self._create_memo_editor()
            editor.blockSignals(True)
            editor.setPlainText(self.schedule_manager.load_notice)
            editor.blockSignals(False)
            editor.setReadOnly(True)
            self.tab_widget.addTab(editor, "읽기 실패")
            return

        if not memos:
            # 메모가 없으면 기본 메모 하나 생성
            self._add_new_memo()
            return
        
        for memo in memos:
            title = memo.get("title", "메모")
            # QUICK_MEMO_PAD는 "메모 1"로 표시
            if title == "QUICK_MEMO_PAD":
                title = "메모 1"
            
            content = memo.get("content", "")
            memo_id = memo.get("id")
            is_locked = memo.get("locked", False)
            
            editor = self._create_memo_editor()
            editor.blockSignals(True)
            editor.setPlainText(content)
            editor.blockSignals(False)
            editor.setProperty("memo_id", memo_id)
            editor.setProperty("locked", is_locked)
            
            # 잠금 상태 적용
            if is_locked:
                editor.setReadOnly(True)
                display_title = f"🔒 {title.replace('🔒 ', '')}"
            else:
                display_title = title.replace('🔒 ', '')
            
            self.tab_widget.addTab(editor, display_title)
            
            # 메모 번호 추적
            self.memo_counter = max(self.memo_counter, self._extract_memo_number(title))
    
    def _extract_memo_number(self, title: str) -> int:
        """메모 제목에서 번호 추출"""
        import re
        match = re.search(r'메모\s*(\d+)', title)
        if match:
            return int(match.group(1))
        return 0
    
    def _add_new_memo(self):
        """새 메모 탭 추가"""
        self.memo_counter += 1
        title = f"메모 {self.memo_counter}"
        
        new_memo = self.schedule_manager.add_memo(title=title, content="")
        
        editor = self._create_memo_editor()
        editor.setProperty("memo_id", new_memo["id"])
        
        idx = self.tab_widget.addTab(editor, title)
        self.tab_widget.setCurrentIndex(idx)
        editor.setFocus()
    
    def _close_tab(self, index: int):
        """메모 탭 닫기 (잠금 확인 + 삭제 확인)"""
        if self.tab_widget.count() <= 1:
            # 최소 1개 메모는 유지
            return
        
        editor = self.tab_widget.widget(index)
        memo_id = editor.property("memo_id")
        is_locked = editor.property("locked")
        
        # 잠금된 메모는 삭제 불가
        if is_locked:
            from .dialogs import JarvisMessageBox
            JarvisMessageBox.warning(self, "잠금 메모", "🔒 잠긴 메모는 삭제할 수 없습니다.\n먼저 잠금을 해제해 주세요.")
            return
        
        # 내용이 있는 메모는 확인 다이얼로그 표시
        content = editor.toPlainText().strip()
        if content:
            from .dialogs import JarvisMessageBox
            if not JarvisMessageBox.question(self, "메모 삭제", f"이 메모를 정말 삭제하시겠습니까?\n\n내용 미리보기:\n{content[:80]}{'...' if len(content) > 80 else ''}"):
                return
        
        if memo_id:
            self.schedule_manager.delete_memo(memo_id)
        
        self.tab_widget.removeTab(index)
    
    def _rename_tab(self, index: int):
        """탭 이름 변경 (더블클릭)"""
        from .dialogs import JarvisInputDialog

        if index < 0:   # 탭이 없는 빈 영역 더블클릭 → widget(-1) 이 None 이라 AttributeError 나던 결함
            return
        current_name = self.tab_widget.tabText(index)
        new_name, ok = JarvisInputDialog.get_text(
            self, "메모 이름 변경", "새 이름:", text=current_name
        )
        
        if ok and new_name.strip():
            new_name = new_name.strip()
            self.tab_widget.setTabText(index, new_name)
            
            editor = self.tab_widget.widget(index)
            memo_id = editor.property("memo_id")
            if memo_id:
                self.schedule_manager.update_memo(memo_id, title=new_name)
    
    def _on_tab_changed(self, index: int):
        """탭 변경 시 저장 (이 시점의 현재 탭은 이미 새 탭 — 떠난 메모까지 저장된다)"""
        self.save_all_memos()
    
    def _on_text_changed(self):
        """텍스트 변경 시 '고침' 표시 + 저장 타이머 시작"""
        editor = self.sender()
        if not isinstance(editor, QTextEdit):
            editor = self.tab_widget.currentWidget()
        if editor is not None:
            editor.setProperty("dirty", True)
        self.save_timer.start()
    
    def _save_current_memo(self):
        """저장 타이머 만료 시 호출"""
        self.save_all_memos()

    def save_all_memos(self) -> bool:
        """사용자가 고친 메모만 저장한다. 모두 저장되면 True.

        같은 저장소를 일정 탭과 메모 트레이가 함께 쓰므로, 고치지 않은 편집기의
        (낡았을 수 있는) 내용을 저장하면 다른 쪽에서 고친 내용이 되돌아간다.
        이름은 바꿀 때 바로 저장되므로 여기서 다루지 않는다.
        """
        all_saved = True
        for i in range(self.tab_widget.count()):
            editor = self.tab_widget.widget(i)
            if not isinstance(editor, QTextEdit) or editor.property("ai_busy"):
                continue
            memo_id = editor.property("memo_id")
            if not memo_id or not editor.property("dirty"):
                continue
            if self.schedule_manager.update_memo(memo_id, content=editor.toPlainText()):
                editor.setProperty("dirty", False)
            else:
                all_saved = False   # 다음 저장 때 다시 시도
        return all_saved

    def _on_memo_saved(self, memo_id, content):
        """다른 화면에서 저장된 메모를 반영 (이쪽에서 고치는 중인 편집기는 그대로 둔다)"""
        try:
            for i in range(self.tab_widget.count()):
                editor = self.tab_widget.widget(i)
                if (not isinstance(editor, QTextEdit) or editor.property("memo_id") != memo_id
                        or editor.property("dirty") or editor.property("ai_busy")):
                    continue
                if editor.toPlainText() != content:
                    editor.blockSignals(True)
                    editor.setPlainText(content)
                    editor.blockSignals(False)
        except RuntimeError:
            pass   # 위젯이 이미 정리된 뒤 도착
    
    def _show_tab_context_menu(self, position):
        """탭 우클릭 메뉴 (잠금/해제)"""
        from PyQt6.QtWidgets import QMenu
        
        tab_bar = self.tab_widget.tabBar()
        index = tab_bar.tabAt(position)
        if index < 0:
            return
        
        editor = self.tab_widget.widget(index)
        is_locked = editor.property("locked") or False
        
        menu = QMenu(self)
        menu.setStyleSheet(f"""
            QMenu {{
                background-color: {CT['bg_2']}; color: {CT['fg_0']};
                border: 1px solid {CT['border']}; border-radius: 8px;
            }}
            QMenu::item:selected {{
                background-color: {CT['accent_bg']}; color: {CT['accent_hi']};
            }}
        """)
        
        if is_locked:
            action_lock = menu.addAction("🔓 잠금 해제")
        else:
            action_lock = menu.addAction("🔒 잠금")
        
        action = menu.exec(tab_bar.mapToGlobal(position))
        if action == action_lock:
            self._toggle_lock(index)
    def _toggle_lock(self, index: int):
        """메모 잠금/해제 토글"""
        editor = self.tab_widget.widget(index)
        if not isinstance(editor, QTextEdit):
            return
        
        is_locked = editor.property("locked") or False
        new_locked = not is_locked
        
        editor.setProperty("locked", new_locked)
        editor.setReadOnly(new_locked)
        
        # 탭 제목 업데이트
        current_title = self.tab_widget.tabText(index).replace('🔒 ', '')
        if new_locked:
            self.tab_widget.setTabText(index, f"🔒 {current_title}")
        else:
            self.tab_widget.setTabText(index, current_title)
        
        # 데이터 저장
        memo_id = editor.property("memo_id")
        if memo_id:
            self.schedule_manager.update_memo(memo_id, locked=new_locked)
    
    def _organize_memo_with_ai(self):
        """AI로 현재 메모 내용 정리"""
        index = self.tab_widget.currentIndex()
        if index < 0:
            return
        
        editor = self.tab_widget.widget(index)
        if not isinstance(editor, QTextEdit):
            return
        
        content = editor.toPlainText().strip()
        if not content:
            return
        
        # UI 피드백 — 자리표시 문구가 textChanged → 자동 저장으로 실제 메모를 덮어쓰던 결함:
        # 신호를 막고 넣고, 저장 타이머를 멈추고, 완료 전까지 이 편집기는 저장 대상에서 제외
        original_text = editor.toPlainText()
        self.save_all_memos()   # 정리 전에 고친 내용을 먼저 저장
        self.save_timer.stop()
        editor.blockSignals(True)
        editor.setPlainText("AI가 정리 중...")
        editor.blockSignals(False)
        editor.setProperty("ai_busy", True)
        editor.setReadOnly(True)
        
        # 백그라운드 스레드에서 AI 호출
        from PyQt6.QtCore import QThread, pyqtSignal
        from .utils import keep_thread_alive

        class OrganizeWorker(QThread):
            # QThread.finished 를 가리지 않도록 별도 이름 (실행 중 소멸 → qFatal 방지)
            result_ready = pyqtSignal(str)
            failed = pyqtSignal(str)
            
            def __init__(self, text):
                super().__init__()
                self.text = text
            
            def run(self):
                try:
                    from core.config import get_client
                    client = get_client()
                    if client is None:
                        self.failed.emit("API 키가 설정되지 않았습니다.")
                        return
                    
                    prompt = f"""다음 메모를 깔끔하게 정리해주세요.

규칙:
- 아이콘/이모지 사용 금지
- 간결한 문장으로 정리
- 관련 항목은 그룹화
- 불릿 포인트(-, *) 사용
- 원본의 핵심 내용 유지
- 한국어로 작성

메모 내용:
{self.text}

정리된 결과:"""
                    
                    response = client.models.generate_content(
                        model="models/gemini-2.0-flash",
                        contents=prompt
                    )
                    
                    result = response.text.strip()
                    self.result_ready.emit(result)

                except Exception as e:
                    self.failed.emit(str(e))
        
        def _editor_alive():
            try:
                editor.isVisible()
                return True
            except RuntimeError:   # 진행 중 탭이 다시 만들어져 편집기가 삭제된 경우
                return False

        _memo_id = editor.property("memo_id")

        def on_finished(result):
            self.worker = None
            # 결과는 메모 id 로 직접 저장 — 진행 중 탭이 다시 만들어져 편집기가 바뀌어도 유실되지 않음
            if _memo_id:
                try:
                    self.schedule_manager.update_memo(_memo_id, content=result)
                except Exception as e:
                    print(f"메모 AI 정리 저장 실패: {e}")
            if not _editor_alive():
                # 편집기가 이미 교체됐으면 화면을 다시 읽어 저장본을 보여준다
                try: self.reload_memos()
                except Exception: pass
                return
            editor.setProperty("ai_busy", False)
            editor.setReadOnly(False)
            editor.blockSignals(True)
            editor.setPlainText(result)
            editor.blockSignals(False)

        def on_error(error_msg):
            self.worker = None
            if _editor_alive():
                editor.setProperty("ai_busy", False)
                editor.setReadOnly(False)
                editor.blockSignals(True)
                editor.setPlainText(original_text)   # 원문 복원 (저장 불필요)
                editor.blockSignals(False)
            from .dialogs import JarvisMessageBox
            JarvisMessageBox.warning(self, "AI 정리 실패", f"오류: {error_msg}")
        
        self.worker = OrganizeWorker(content)
        keep_thread_alive(self.worker)
        self.worker.result_ready.connect(on_finished)
        self.worker.failed.connect(on_error)
        self.worker.start()

