# -*- coding: utf-8 -*-
"""
날짜 입력칸(QDateEdit)의 팝업 달력 — Claude Design warm dark 테마.

팝업 달력은 별도 최상위 창이라 입력칸·부모 화면의 스타일을 온전히 물려받지 못한다.
(배경만 어두워지고 글자는 Qt 기본 검정으로 남아 평일 숫자가 묻힌다.)
그래서 달력 위젯 자체에 테마를 직접 입힌다. 일정 탭의 큰 달력(HUDStyleCalendar)과는 무관.
"""

import os
import tempfile

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QColor, QIcon, QTextCharFormat, QTransform
from PyQt6.QtWidgets import QCalendarWidget, QDateEdit, QToolButton

from .claude_theme import C as CT
from .claude_icons import pixmap


def icon_file(name: str, color: str, size: int = 24) -> str:
    """아이콘을 PNG 파일로 내보내고 스타일시트 url() 에 쓸 경로를 돌려준다.

    Qt 스타일시트는 화살표를 그림 파일로만 받는다. (테두리로 삼각형을 흉내 내면
    Qt 에서는 네모로 그려진다.) 크게 그려 두고 스타일시트에서 줄여 쓰면 선명하다.
    """
    folder = os.path.join(tempfile.gettempdir(), "tradis_mh_icons")
    path = os.path.join(folder, f"{name}_{color.lstrip('#')}_{size}.png")
    if not os.path.exists(path):
        try:
            os.makedirs(folder, exist_ok=True)
            pm = pixmap(name, size=size, color=color, stroke_width=2.2)
            pm.setDevicePixelRatio(1.0)
            pm.save(path, "PNG")
        except Exception:
            return ""
    return path.replace("\\", "/")


def apply_popup_calendar_style(date_edit: QDateEdit) -> None:
    """date_edit 의 팝업 달력에 어두운 테마를 입힌다. (setCalendarPopup(True) 이후 호출)"""
    cal = date_edit.calendarWidget()
    if cal is None:
        return

    cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
    cal.setGridVisible(False)
    cal.setMinimumSize(300, 262)

    cal.setStyleSheet(f"""
        QCalendarWidget {{
            background-color: {CT['bg_1']};
            border: 1px solid {CT['border']};
        }}
        QCalendarWidget QWidget {{
            background-color: {CT['bg_1']};
            alternate-background-color: {CT['bg_1']};
            color: {CT['fg_0']};
        }}

        /* 상단 이동 줄 (이전 달 · 월 · 연도 · 다음 달) */
        QCalendarWidget QWidget#qt_calendar_navigationbar {{
            background-color: {CT['bg_2']};
            border-bottom: 1px solid {CT['border_soft']};
            min-height: 38px;
        }}
        QCalendarWidget QToolButton {{
            background-color: transparent;
            color: {CT['fg_0']};
            border: none;
            border-radius: 6px;
            padding: 4px 8px;
            margin: 4px 2px;
            font-size: 10.5pt;
            font-weight: 600;
        }}
        QCalendarWidget QToolButton:hover {{
            background-color: {CT['bg_4']};
        }}
        QCalendarWidget QToolButton::menu-indicator {{
            image: none;
            width: 0px;
        }}

        /* 날짜 칸 */
        QCalendarWidget QAbstractItemView {{
            background-color: {CT['bg_1']};
            alternate-background-color: {CT['bg_1']};
            color: {CT['fg_0']};
            selection-background-color: {CT['accent']};
            selection-color: #ffffff;
            outline: none;
            border: none;
            font-size: 10pt;
        }}
        QCalendarWidget QAbstractItemView:disabled {{
            color: {CT['fg_3']};
        }}

        /* 월 선택 목록 · 연도 입력 */
        QCalendarWidget QMenu {{
            background-color: {CT['bg_2']};
            color: {CT['fg_0']};
            border: 1px solid {CT['border']};
        }}
        QCalendarWidget QMenu::item {{
            padding: 5px 18px;
        }}
        QCalendarWidget QMenu::item:selected {{
            background-color: {CT['accent_bg']};
            color: {CT['accent_hi']};
        }}
        QCalendarWidget QSpinBox {{
            background-color: {CT['bg_3']};
            color: {CT['fg_0']};
            border: 1px solid {CT['border']};
            border-radius: 4px;
            padding: 2px 4px;
            font-size: 10.5pt;
            selection-background-color: {CT['accent']};
            selection-color: #ffffff;
        }}
    """)

    # 이전/다음 달 화살표 — Qt 기본 그림은 어두운 배경에서 거의 안 보인다
    right = pixmap("Chevron", size=16, color=CT['fg_1'], stroke_width=2.0)
    left = right.transformed(QTransform().scale(-1, 1))
    left.setDevicePixelRatio(right.devicePixelRatio())
    for obj_name, pm in (("qt_calendar_prevmonth", left), ("qt_calendar_nextmonth", right)):
        btn = cal.findChild(QToolButton, obj_name)
        if btn is not None:
            btn.setIcon(QIcon(pm))
            btn.setIconSize(QSize(16, 16))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

    # 요일 줄: 흐린 회색, 날짜 숫자: 평일 밝게 · 토 파랑 · 일 빨강
    fmt_head = QTextCharFormat()
    fmt_head.setForeground(QColor(CT['fg_2']))
    fmt_head.setBackground(QColor(CT['bg_1']))
    cal.setHeaderTextFormat(fmt_head)

    fmt_day = QTextCharFormat()
    fmt_day.setForeground(QColor(CT['fg_0']))
    for day in (Qt.DayOfWeek.Monday, Qt.DayOfWeek.Tuesday, Qt.DayOfWeek.Wednesday,
                Qt.DayOfWeek.Thursday, Qt.DayOfWeek.Friday):
        cal.setWeekdayTextFormat(day, fmt_day)

    fmt_sat = QTextCharFormat()
    fmt_sat.setForeground(QColor(CT['accent']))
    cal.setWeekdayTextFormat(Qt.DayOfWeek.Saturday, fmt_sat)

    fmt_sun = QTextCharFormat()
    fmt_sun.setForeground(QColor(CT['red']))
    cal.setWeekdayTextFormat(Qt.DayOfWeek.Sunday, fmt_sun)
