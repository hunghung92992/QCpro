# -*- coding: utf-8 -*-
"""
app/features/iqc/iqc_schedule_page.py
(WIN11 FLUENT DESIGN - SMART CONVERTER UPGRADE)
- Quản lý lịch chạy mẫu nội kiểm với giao diện Fluent UI.
- Tích hợp Bộ lọc Tên Thông minh: Đảm bảo thiết lập lịch đồng bộ mã (GLU, ALB...) với toàn hệ thống.
"""

import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QHeaderView, QTableWidgetItem
)

# --- FLUENT UI IMPORTS ---
from qfluentwidgets import (
    TableWidget, PrimaryPushButton, PushButton, ComboBox,
    SearchLineEdit, FluentIcon as FIF, InfoBadge,
    StrongBodyLabel, CardWidget, InfoBar
)

# Imports Services
from app.services.department_service import DepartmentService
from app.services.iqc_schedule_service import IQCScheduleService
from app.ui.dialogs.iqc_schedule_dialog import IQCScheduleConfigDialog

# Allowed roles
ALLOWED_ROLES = {"SUPERADMIN", "QA", "TRUONG_KHOA"}


class IQCSchedulePage(QWidget):
    def __init__(self, parent=None, role: str = "VIEWER"):
        super().__init__(parent)

        self.current_role = (role or "").upper()
        self.can_edit = self.current_role in ALLOWED_ROLES

        self.dept_service = DepartmentService()
        self.sched_service = IQCScheduleService()

        self._build_ui()
        self._load_departments()
        self._load_data()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)

        # --- 1. TOOLBAR (CardWidget) ---
        top_card = CardWidget(self)
        top_layout = QHBoxLayout(top_card)
        top_layout.setContentsMargins(20, 10, 20, 10)
        top_layout.setSpacing(12)

        top_layout.addWidget(StrongBodyLabel("Phòng ban:", self))
        self.cb_dep = ComboBox()
        self.cb_dep.setMinimumWidth(200)
        self.cb_dep.addItem("— Tất cả —", None)
        top_layout.addWidget(self.cb_dep)

        self.txt_search = SearchLineEdit(self)
        self.txt_search.setPlaceholderText("Tìm kiếm mã xét nghiệm...")
        self.txt_search.setFixedWidth(280)
        self.txt_search.textChanged.connect(self._filter_table_client_side)
        top_layout.addWidget(self.txt_search)

        top_layout.addStretch(1)

        self.btn_refresh = PushButton(FIF.SYNC, "Làm mới", self)
        self.btn_refresh.clicked.connect(self._load_data)
        top_layout.addWidget(self.btn_refresh)

        if self.can_edit:
            self.btn_config = PrimaryPushButton(FIF.SETTING, "Cấu hình Lịch", self)
            self.btn_config.clicked.connect(self._open_config_dialog)
            top_layout.addWidget(self.btn_config)

        layout.addWidget(top_card)

        # --- 2. TABLE (Fluent TableWidget) ---
        self.table = TableWidget(self)
        self.table.setBorderVisible(True)
        self.table.setBorderRadius(8)
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)

        headers = [
            "Phòng ban", "Mã Xét nghiệm", "Level", "Lần chạy cuối",
            "Hạn kế tiếp", "Trạng thái", "Tần suất", "Khóa nhập"
        ]
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)

        layout.addWidget(self.table)

        if self.can_edit:
            self.table.doubleClicked.connect(self._open_config_dialog)

        self.cb_dep.currentIndexChanged.connect(self._load_data)

    def _load_departments(self):
        self.cb_dep.blockSignals(True)
        self.cb_dep.clear()
        self.cb_dep.addItem("— Tất cả —", None)
        try:
            deps = self.dept_service.list_departments(active_only=True)
            for d in deps:
                self.cb_dep.addItem(d.name, d.id)
        except:
            pass
        self.cb_dep.blockSignals(False)

    def _load_data(self):
        dep_id = self.cb_dep.currentData()
        self.table.setRowCount(0)

        if dep_id:
            target_deps = [d for d in self.dept_service.list_departments() if d.id == dep_id]
        else:
            target_deps = self.dept_service.list_departments(active_only=True)

        today = dt.date.today()
        row_idx = 0

        # --- 🌟 BỘ CHUYỂN ĐỔI THÔNG MINH 🌟 ---
        def get_display_name(code_str, name_str):
            combined = f"{code_str} {name_str}".upper()
            rescue_map = {
                "ALT": ["ALT", "GPT"], "AST": ["AST", "GOT"], "GGT": ["GGT", "GAMA GLUTAMYL"],
                "AU": ["ACID URIC", "URIC", "UA", "AU"], "ALB": ["ALBUMIN", "ALB"],
                "CHO": ["CHOLESTEROL TOÀN PHẦN", "CHOLESTEROL", "CHO"], "CRE": ["CREATININ", "CREA", "CRE"],
                "GLU": ["GLUCOSE", "GLU"], "HDL": ["HDL-C", "HDL"], "LDL": ["LDL-C", "LDL"],
                "PRO": ["PROTEIN", "PRO"], "TRI": ["TRIGLYCERID", "TRI"],
                "UREA": ["UREA", "URE", "URÊ", "URÊA"], "FE": ["SẮT", "FE", "IRON"], "CA": ["CALCI", "CANXI", "CA"]
            }
            for short_code, keywords in rescue_map.items():
                if any(kw in combined for kw in keywords): return short_code
            cands = [x.strip() for x in [code_str, name_str] if x and x.strip()]
            if not cands: return "UNKNOWN"
            return min(cands, key=len)

        for dep in target_deps:
            try:
                tests = self.dept_service.list_tests_by_department(dep.id)
            except:
                continue

            # 1. Gom nhóm tên xét nghiệm về chuẩn mã ngắn
            unique_tests = set()
            for test in tests:
                if isinstance(test, dict):
                    t_code = str(test.get('test_code', ''))
                    t_name = str(test.get('test_name', test.get('name', '')))
                else:
                    t_code = str(getattr(test, 'test_code', ''))
                    t_name = str(getattr(test, 'test_name', getattr(test, 'name', str(test))))

                disp_name = get_display_name(t_code, t_name)
                if disp_name != "UNKNOWN":
                    unique_tests.add(disp_name)

            # 2. Sinh lịch dựa trên mã chuẩn đã gom nhóm
            for disp_name in sorted(list(unique_tests)):
                for level in [1, 2, 3]:
                    status, next_due_str, is_locked = self.sched_service.compute_lock_status(
                        department_id=dep.id, device_id=None, test_code=disp_name, level=level, today=today
                    )

                    sched_row = self.sched_service.get_schedule(
                        department_id=dep.id, device_id=None, test_code=disp_name, level=level
                    )

                    self.table.insertRow(row_idx)

                    self.table.setItem(row_idx, 0, QTableWidgetItem(dep.name))

                    item_test = QTableWidgetItem(disp_name)
                    item_test.setData(Qt.ItemDataRole.UserRole, {
                        "dep_id": dep.id, "test_code": disp_name, "level": level,
                        "sched_data": {
                            "freq": sched_row.freq if sched_row else "daily",
                            "every_n": sched_row.every_n if sched_row else 1,
                            "grace_days": sched_row.grace_days if sched_row else 0,
                            "hard_lock": sched_row.hard_lock if sched_row else 0
                        }
                    })
                    self.table.setItem(row_idx, 1, item_test)
                    self.table.setItem(row_idx, 2, QTableWidgetItem(f"L{level}"))

                    last_run = sched_row.last_run if sched_row else "Chưa chạy"
                    self.table.setItem(row_idx, 3, QTableWidgetItem(str(last_run)))
                    self.table.setItem(row_idx, 4, QTableWidgetItem(str(next_due_str or "Hôm nay")))

                    status_widget = self._create_status_badge(status, is_locked)
                    self.table.setCellWidget(row_idx, 5, status_widget)

                    freq_vn = {"daily": "Hàng ngày", "weekly": "Hàng tuần", "monthly": "Hàng tháng",
                               "ndays": "Mỗi N ngày"}
                    f_val = sched_row.freq if sched_row else "daily"
                    self.table.setItem(row_idx, 6, QTableWidgetItem(freq_vn.get(f_val, f_val)))

                    is_effectively_locked = (is_locked or (sched_row and sched_row.hard_lock and status == 'overdue'))
                    if is_effectively_locked:
                        icon = FIF.CLOSE.icon()
                        text = " Đã khóa"
                    else:
                        icon = FIF.ACCEPT.icon()
                        text = " Mở"

                    item_lock = QTableWidgetItem(icon, text)
                    self.table.setItem(row_idx, 7, item_lock)

                    row_idx += 1

        self.table.resizeColumnsToContents()
        self._filter_table_client_side()

    def _create_status_badge(self, status, is_locked):
        container = QWidget()
        lay = QHBoxLayout(container)
        lay.setContentsMargins(5, 2, 5, 2)
        lay.setAlignment(Qt.AlignCenter)

        if status == 'ok':
            badge = InfoBadge.success("Còn hạn")
        elif status == 'due':
            badge = InfoBadge.warning("Đến hạn")
        elif status == 'overdue':
            txt = "Đã khóa" if is_locked else "Quá hạn"
            badge = InfoBadge.error(txt)
        else:
            badge = InfoBadge.info("N/A")

        lay.addWidget(badge)
        return container

    def _filter_table_client_side(self):
        term = self.txt_search.text().lower().strip()
        for r in range(self.table.rowCount()):
            item = self.table.item(r, 1)
            if item:
                txt = item.text().lower()
                self.table.setRowHidden(r, term not in txt)

    def _open_config_dialog(self):
        if not self.can_edit: return
        row = self.table.currentRow()
        if row < 0: return

        item = self.table.item(row, 1)
        if not item: return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data: return

        dlg = IQCScheduleConfigDialog(
            self,
            test_name=data["test_code"],
            level=data["level"],
            current_data=data["sched_data"]
        )

        if dlg.exec():
            cfg = dlg.get_values()
            levels_to_update = [1, 2, 3] if cfg["apply_all_levels"] else [data["level"]]

            try:
                for lvl in levels_to_update:
                    self.sched_service.upsert(
                        department_id=data["dep_id"],
                        device_id=None,
                        test_code=data["test_code"],  # Mã ngắn chuẩn (GLU, ALB...) được truyền vào DB
                        level=lvl,
                        freq=cfg["freq"],
                        every_n=cfg["every_n"],
                        grace_days=cfg["grace_days"],
                        hard_lock=cfg["hard_lock"],
                        note=f"FluentUpdate: {cfg['apply_all_levels']}"
                    )

                InfoBar.success("Thành công", "Đã cập nhật cấu hình lịch thành công.", parent=self)
                self._load_data()
            except Exception as e:
                InfoBar.error("Lỗi", str(e), parent=self)