# -*- coding: utf-8 -*-
"""
app/features/eqa/eqa_schedule_tab.py
Giao diện Lịch phân công EQA.
(CONVERTED TO FLUENT UI - FIXED DUPLICATE BUG)
CẬP NHẬT:
1. Truyền chính xác ID (self._current_task_id) xuống CSDL khi nhấn Sửa & Lưu.
2. Khắc phục triệt để tình trạng Lưu sinh ra dòng mới.
3. [SECURITY] Khóa hoàn toàn nút "Chi tiết" và click đúp đối với tài khoản VIEWER.
"""
import datetime as dt
from typing import Optional, List

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidgetItem, QMessageBox, QHeaderView, QDialog,
    QAbstractItemView, QGridLayout
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor

# --- Fluent UI Imports ---
from qfluentwidgets import (
    CardWidget, PrimaryPushButton, PushButton, ComboBox,
    LineEdit, SpinBox, TableWidget, CalendarPicker,
    FluentIcon as FIF, BodyLabel, InfoBar
)

# Import Service & DB
from app.services.eqa_service import EQAService
from app.services.auth_service import AuthService
from app.services.audit_service import AuditService
from app.ui.dialogs.eqa_task_detail_dialog import EQATaskDetailDialog
from app.core.database_orm import SessionLocal
from sqlalchemy import text

ALLOWED_EDIT_ROLES = {"SUPERADMIN", "QA", "TRUONG_KHOA"}

VN_STATUS = [
    ("NEW", "Mới tạo"),
    ("RUN", "Đang thực hiện"),
    ("DONE", "Đã nộp"),
    ("LATE", "Quá hạn"),
]


class EqaScheduleTab(QWidget):
    def __init__(self,
                 parent: Optional[QWidget] = None,
                 db_path: Optional[str] = None,
                 username: Optional[str] = None,
                 role: Optional[str] = None,
                 **kwargs):
        super().__init__(parent)

        self.username = username or "user"
        self.role = (role or "user").upper()

        # 🌟 NHẬN DIỆN TÀI KHOẢN VIEWER 🌟
        self.is_viewer = (self.role == "VIEWER")
        self.can_edit = self.role in ALLOWED_EDIT_ROLES

        self.dao = EQAService()
        self.auth_service = AuthService()
        self.audit_service = AuditService()
        self.input_form_widgets: List[QWidget] = []

        self._is_refreshing = False
        self._current_task_id = None  # 🌟 BIẾN NHỚ ID TASK ĐỂ SỬA KHÔNG BỊ TẠO MỚI 🌟

        self._build_ui()
        self._load_providers()
        self._load_devices_and_users()
        self._apply_permissions()

        self._clear_and_unlock_form()
        self._refresh()

        # 🌟 GỌI LƯỚI LỌC BẢO MẬT (Nếu có) 🌟
        try:
            from app.utils.security_ui import SecurityUI
            if getattr(self, 'is_viewer', False):
                SecurityUI.enforce_viewer_mode(self)
        except ImportError:
            pass

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # --- Card Nhập liệu ---
        input_card = CardWidget(self)
        grid = QGridLayout(input_card)
        grid.setContentsMargins(16, 16, 16, 16)
        grid.setSpacing(12)

        # 1. Row 1
        self.sp_year = SpinBox()
        self.sp_year.setRange(2000, 2100)
        self.sp_year.setValue(dt.datetime.now().year)

        self.cb_round = ComboBox()
        self.cb_round.addItems([f"{i:02d}" for i in range(1, 13)])

        self.cb_provider = ComboBox()
        self.cb_program = ComboBox()

        grid.addWidget(BodyLabel("Năm:", self), 0, 0)
        grid.addWidget(self.sp_year, 0, 1)
        grid.addWidget(BodyLabel("Đợt:", self), 0, 2)
        grid.addWidget(self.cb_round, 0, 3)
        grid.addWidget(BodyLabel("Nhà CC:", self), 0, 4)
        grid.addWidget(self.cb_provider, 0, 5)
        grid.addWidget(BodyLabel("CT:", self), 0, 6)
        grid.addWidget(self.cb_program, 0, 7)

        # 2. Row 2
        self.ed_sample_name = LineEdit()
        self.ed_sample_name.setPlaceholderText("Tên mẫu")

        self.cb_device = ComboBox()
        self.cb_assign = ComboBox()

        self.dt_from = CalendarPicker()
        self.dt_from.setDateFormat(Qt.ISODate)
        self.dt_from.setDate(QDate.currentDate())

        self.dt_to = CalendarPicker()
        self.dt_to.setDateFormat(Qt.ISODate)
        self.dt_to.setDate(QDate.currentDate().addDays(7))

        grid.addWidget(BodyLabel("Mẫu:", self), 1, 0)
        grid.addWidget(self.ed_sample_name, 1, 1)
        grid.addWidget(BodyLabel("Máy:", self), 1, 2)
        grid.addWidget(self.cb_device, 1, 3)
        grid.addWidget(BodyLabel("NV:", self), 1, 4)
        grid.addWidget(self.cb_assign, 1, 5)
        grid.addWidget(BodyLabel("Từ:", self), 1, 6)
        grid.addWidget(self.dt_from, 1, 7)
        grid.addWidget(BodyLabel("Đến:", self), 1, 8)
        grid.addWidget(self.dt_to, 1, 9)

        # 3. Row 3
        self.due = CalendarPicker()
        self.due.setDateFormat(Qt.ISODate)
        self.due.setDate(QDate.currentDate().addDays(10))

        self.cb_status = ComboBox()
        for code, label in VN_STATUS:
            self.cb_status.addItem(label, code)

        self.ed_note = LineEdit()
        self.ed_note.setPlaceholderText("Ghi chú")

        grid.addWidget(BodyLabel("Hạn:", self), 2, 0)
        grid.addWidget(self.due, 2, 1)
        grid.addWidget(BodyLabel("Trạng thái:", self), 2, 2)
        grid.addWidget(self.cb_status, 2, 3)
        grid.addWidget(BodyLabel("Ghi chú:", self), 2, 4)
        grid.addWidget(self.ed_note, 2, 5, 1, 2)

        self.input_form_widgets.extend([
            self.sp_year, self.cb_round, self.cb_provider, self.cb_program,
            self.ed_sample_name, self.cb_device, self.cb_assign,
            self.dt_from, self.dt_to, self.due, self.cb_status, self.ed_note
        ])

        # 4. Buttons Row
        btn_bar = QHBoxLayout()
        self.btn_save = PrimaryPushButton(FIF.SAVE, "Lưu", self)
        self.btn_edit = PushButton(FIF.EDIT, "Sửa", self)
        self.btn_refresh = PushButton(FIF.ADD, "Làm mới / Thêm", self)
        self.btn_delete = PushButton(FIF.DELETE, "Xoá lịch", self)
        self.btn_detail = PushButton(FIF.INFO, "Chi tiết Task & Log", self)

        btn_bar.addWidget(self.btn_save)
        btn_bar.addWidget(self.btn_edit)
        btn_bar.addWidget(self.btn_refresh)
        btn_bar.addWidget(self.btn_delete)
        btn_bar.addWidget(self.btn_detail)
        btn_bar.addStretch(1)

        grid.addLayout(btn_bar, 2, 7, 1, 3)
        root.addWidget(input_card)

        # --- Table ---
        self.tbl = TableWidget(self)
        self.tbl.setColumnCount(12)
        self.tbl.setHorizontalHeaderLabels([
            "ID", "Năm", "Đợt", "Nhà cung cấp", "Chương trình", "Tên mẫu",
            "Máy", "Nhân viên", "Thời gian", "Hạn nộp", "Trạng thái", "Ghi chú"
        ])
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl.horizontalHeader().setStretchLastSection(True)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setBorderVisible(True)

        root.addWidget(self.tbl, 1)

        # --- Events ---
        self.btn_save.clicked.connect(self._save_task)
        self.btn_edit.clicked.connect(self._unlock_form_for_edit)
        self.btn_refresh.clicked.connect(self._on_btn_refresh_clicked)
        self.btn_delete.clicked.connect(self._delete_task)
        self.btn_detail.clicked.connect(self._open_task_detail)

        self.cb_provider.currentIndexChanged.connect(self._reload_programs)
        self.sp_year.valueChanged.connect(self._refresh)

        self.tbl.itemSelectionChanged.connect(self._on_row_selected)
        self.tbl.itemDoubleClicked.connect(self._open_task_detail)

    # =========================================================================
    # 🌟 CƠ CHẾ KHÓA/MỞ FORM 🌟
    # =========================================================================
    def _set_form_enabled(self, enabled: bool):
        for w in self.input_form_widgets:
            w.setEnabled(enabled)

        self.btn_save.setEnabled(enabled)
        self.btn_edit.setEnabled(not enabled if self.can_edit else False)

    def _unlock_form_for_edit(self):
        self._set_form_enabled(True)
        InfoBar.success("Chế độ Sửa", "Form đã mở khóa. Bạn có thể thay đổi dữ liệu.", parent=self)

    def _clear_and_unlock_form(self):
        self._current_task_id = None
        self.cb_round.setCurrentIndex(0)
        self.cb_provider.setCurrentIndex(0)
        self.cb_program.setCurrentIndex(0)
        self.ed_sample_name.clear()
        self.cb_device.setCurrentIndex(0)
        self.cb_assign.setCurrentIndex(0)
        self.dt_from.setDate(QDate.currentDate())
        self.dt_to.setDate(QDate.currentDate().addDays(7))
        self.due.setDate(QDate.currentDate().addDays(10))
        self.cb_status.setCurrentIndex(0)
        self.ed_note.clear()

        self.tbl.clearSelection()
        self._set_form_enabled(True)
        self.btn_edit.setEnabled(False)

    def _on_btn_refresh_clicked(self):
        self._clear_and_unlock_form()
        self._refresh()

    def _apply_permissions(self):
        if not self.can_edit:
            self._set_form_enabled(False)
            self.btn_delete.setVisible(False)
            self.btn_refresh.setVisible(False)

            # 🌟 1. ẨN LUÔN NÚT CHI TIẾT TASK & LOG CHO VIEWER 🌟
            if getattr(self, 'is_viewer', False):
                self.btn_detail.setVisible(False)

                # 🌟 2. CHẶN CLICK ĐÚP CHUỘT VÀO BẢNG 🌟
                try:
                    self.tbl.itemDoubleClicked.disconnect()
                except Exception:
                    pass

    def _load_providers(self):
        self.cb_provider.blockSignals(True)
        self.cb_provider.clear()
        self.cb_provider.addItem("— Tất cả —", None)
        for r in self.dao.list_providers():
            self.cb_provider.addItem(r["name"], r["id"])
        self.cb_provider.blockSignals(False)
        self._reload_programs()

    def _reload_programs(self):
        self.cb_program.blockSignals(True)
        self.cb_program.clear()
        self.cb_program.addItem("— Tất cả —", None)

        idx = self.cb_provider.currentIndex()
        pid = self.cb_provider.itemData(idx) if idx >= 0 else None

        progs = self.dao.list_programs(pid) if pid is not None else self.dao.list_programs()
        for r in progs:
            disp = f"{r['name']} ({r['code']})" if r['code'] else r['name']
            self.cb_program.addItem(disp, r["id"])
        self.cb_program.blockSignals(False)

    def _load_devices_and_users(self):
        self.cb_device.blockSignals(True);
        self.cb_assign.blockSignals(True)
        self.cb_device.clear();
        self.cb_assign.clear()

        self.cb_device.addItem("— Không chọn —", "")
        self.cb_assign.addItem("— Không chọn —", "")

        session = SessionLocal()
        try:
            devs = session.execute(text("SELECT name FROM catalog_devices WHERE active=1 ORDER BY name")).fetchall()
            for d in devs: self.cb_device.addItem(d[0], d[0])

            users = session.execute(
                text("SELECT fullname, username FROM users WHERE is_active=1 ORDER BY fullname")).fetchall()
            for u in users:
                display_name = u[0] if u[0] else u[1]
                self.cb_assign.addItem(display_name, display_name)
        except Exception as e:
            print(f"Lỗi load Combobox: {e}")
        finally:
            session.close()

        self.cb_device.blockSignals(False);
        self.cb_assign.blockSignals(False)

    def _refresh(self):
        self._is_refreshing = True
        year = self.sp_year.value()
        rows = self.dao.list_tasks(year) or []

        self.tbl.setRowCount(0)
        self.tbl.setRowCount(len(rows))
        today = dt.date.today()

        for i, r in enumerate(rows):
            time_range = f"{r.get('start_date') or ''} → {r.get('end_date') or ''}"

            status_label = r.get("status", "NEW")
            for code, label in VN_STATUS:
                if code == status_label:
                    status_label = label
                    break

            cells = [
                r.get("id"), r.get("year"), r.get("round_no"),
                r.get("provider_name"), r.get("program_name"), r.get("sample_plan"),
                r.get("device_name"), r.get("assigned_to"),
                time_range, r.get("due_date"), status_label, r.get("note"),
            ]

            for c, val in enumerate(cells):
                self.tbl.setItem(i, c, QTableWidgetItem("" if val is None else str(val)))

            self._decorate_due(i, r.get("due_date"), today)

        self.tbl.resizeColumnsToContents()
        self._is_refreshing = False

    def _decorate_due(self, row: int, due_date_str: Optional[str], today: dt.date):
        item = self.tbl.item(row, 9)
        if not item or not due_date_str: return
        try:
            d = dt.date.fromisoformat(due_date_str)
            days = (d - today).days
            if days < 0:
                item.setBackground(QColor("#F8C4C4"))
            elif days <= 3:
                item.setBackground(QColor("#FFF2B2"))
            else:
                item.setBackground(QColor("#D6F5D6"))
        except Exception:
            pass

    def _on_row_selected(self):
        if self._is_refreshing: return
        row = self.tbl.currentRow()
        if row < 0: return

        task_id = self.tbl.item(row, 0).text() if self.tbl.item(row, 0) else ""
        if not task_id: return

        self._current_task_id = task_id  # 🌟 NHỚ ID ĐỂ CHÚT NỮA LƯU KHÔNG BỊ TẠO MỚI 🌟

        task_data = next((t for t in self.dao.list_tasks(self.sp_year.value()) if str(t['id']) == task_id), None)
        if not task_data: return

        self.sp_year.blockSignals(True)
        self.sp_year.setValue(task_data.get("year") or self.sp_year.value())
        self.sp_year.blockSignals(False)

        self.cb_round.setCurrentText(str(task_data.get("round_no") or ""))

        idx_p = self.cb_provider.findText(task_data.get("provider_name") or "")
        if idx_p >= 0: self.cb_provider.setCurrentIndex(idx_p)

        idx_prg = self.cb_program.findText(task_data.get("program_name") or "")
        if idx_prg >= 0: self.cb_program.setCurrentIndex(idx_prg)

        self.ed_sample_name.setText(task_data.get("sample_plan") or "")

        idx_dev = self.cb_device.findText(task_data.get("device_name") or "")
        if idx_dev >= 0:
            self.cb_device.setCurrentIndex(idx_dev)
        else:
            self.cb_device.setCurrentIndex(0)

        idx_ass = self.cb_assign.findText(task_data.get("assigned_to") or "")
        if idx_ass >= 0:
            self.cb_assign.setCurrentIndex(idx_ass)
        else:
            self.cb_assign.setCurrentIndex(0)

        if task_data.get("start_date"): self.dt_from.setDate(
            QDate.fromString(task_data.get("start_date"), "yyyy-MM-dd"))
        if task_data.get("end_date"): self.dt_to.setDate(QDate.fromString(task_data.get("end_date"), "yyyy-MM-dd"))
        if task_data.get("due_date"): self.due.setDate(QDate.fromString(task_data.get("due_date"), "yyyy-MM-dd"))

        st_code = task_data.get("status") or "NEW"
        st_label = next((l for c, l in VN_STATUS if c == st_code), "Mới tạo")
        idx_st = self.cb_status.findText(st_label)
        if idx_st >= 0: self.cb_status.setCurrentIndex(idx_st)

        self.ed_note.setText(task_data.get("note") or "")
        self._set_form_enabled(False)

    def _save_task(self):
        if not self.can_edit:
            InfoBar.warning("Từ chối", "Bạn không có quyền thao tác.", parent=self)
            return

        prov_idx = self.cb_provider.currentIndex()
        prov_id = self.cb_provider.itemData(prov_idx) if prov_idx > 0 else None
        prov_name = self.cb_provider.currentText() if prov_idx > 0 else ""

        prog_idx = self.cb_program.currentIndex()
        prog_id = self.cb_program.itemData(prog_idx) if prog_idx > 0 else None
        prog_name = self.cb_program.currentText() if prog_idx > 0 else ""

        dev_name = self.cb_device.currentText() if self.cb_device.currentIndex() > 0 else ""
        assign_name = self.cb_assign.currentText() if self.cb_assign.currentIndex() > 0 else ""

        status_text = self.cb_status.currentText()
        status_code = next((code for code, label in VN_STATUS if label == status_text), "NEW")

        data = {
            "id": self._current_task_id,
            "year": self.sp_year.value(),
            "round_no": self.cb_round.currentText().strip(),
            "provider_id": prov_id,
            "provider_name": prov_name,
            "program_id": prog_id,
            "program_name": prog_name,
            "sample_plan": self.ed_sample_name.text().strip(),
            "device_name": dev_name,
            "assigned_to": assign_name,
            "start_date": self.dt_from.date.toString("yyyy-MM-dd"),
            "end_date": self.dt_to.date.toString("yyyy-MM-dd"),
            "due_date": self.due.date.toString("yyyy-MM-dd"),
            "status": status_code,
            "note": self.ed_note.text().strip(),
        }

        try:
            self.dao.upsert_task(data, actor=self.username)
            InfoBar.success("Thành công", "Đã lưu lịch Ngoại kiểm thành công.", parent=self)
            self._refresh()
            self._set_form_enabled(False)
        except Exception as e:
            QMessageBox.critical(self, "Lỗi lưu lịch", str(e))

    def _delete_task(self):
        row = self.tbl.currentRow()
        if row < 0: return InfoBar.warning("Chọn dòng", "Chọn một lịch trong bảng để xoá.", parent=self)
        if not self.can_edit: return InfoBar.warning("Từ chối", "Bạn không có quyền xoá.", parent=self)

        tid_item = self.tbl.item(row, 0)
        tid = tid_item.text() if tid_item else None
        if not tid: return

        if QMessageBox.question(self, "Xác nhận xoá", f"Xoá lịch ID {tid}?",
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return

        try:
            self.dao.delete_task(tid)
            InfoBar.success("Thành công", "Đã xoá lịch phân công.", parent=self)
            self._clear_and_unlock_form()
            self._refresh()
        except Exception as e:
            QMessageBox.critical(self, "Lỗi xoá", str(e))

    def _open_task_detail(self):
        row = self.tbl.currentRow()
        if row < 0: return InfoBar.warning("Chọn Task", "Chọn một lịch để xem chi tiết.", parent=self)
        task_id = self.tbl.item(row, 0).text() if self.tbl.item(row, 0) else None
        if not task_id: return

        dlg = EQATaskDetailDialog(
            self, eqa_service=self.dao, auth_service=self.auth_service,
            audit_service=self.audit_service, task_id=task_id, current_username=self.username
        )
        if dlg.exec() == QDialog.Accepted: self._refresh()