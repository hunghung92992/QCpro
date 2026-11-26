# -*- coding: utf-8 -*-
"""
app/features/eqa/eqa_master_data_dialog.py
Dialog quản lý Master Data cho EQA: Nhà cung cấp -> Chương trình -> Thông số xét nghiệm.
(CONVERTED TO FLUENT UI - 3 PANES LAYOUT)
"""
from __future__ import annotations
from typing import Optional, Dict, Any,List

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QMessageBox, QInputDialog, QHeaderView, QAbstractItemView,
    QTableWidgetItem, QListWidgetItem
)

# --- Fluent UI Imports ---
from qfluentwidgets import (
    MessageBoxBase, LineEdit, PushButton, PrimaryPushButton,
    ListWidget, TableWidget, FluentIcon as FIF,
    StrongBodyLabel, SubtitleLabel, CardWidget, InfoBar
)

# Import Service
from app.services.eqa_service import EQAService


# ============================================================================
# DIALOG: THÊM/SỬA CHƯƠNG TRÌNH
# ============================================================================
class EQAProgramDialog(MessageBoxBase):
    def __init__(self, parent: QWidget, provider_id: str, program_data: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.titleLabel = SubtitleLabel("Thêm/Sửa Chương trình EQA", self)
        self.provider_id = provider_id
        self._data = program_data or {}

        self.viewLayout.addWidget(self.titleLabel)

        self.txt_name = LineEdit()
        self.txt_name.setText(self._data.get("name", ""))
        self.txt_name.setPlaceholderText("Tên Chương trình")

        self.txt_code = LineEdit()
        self.txt_code.setText(self._data.get("code", ""))
        self.txt_code.setPlaceholderText("Mã CT (Ví dụ: VEQAS-CHEM)")

        form = QFormLayout()
        form.addRow("Tên Chương trình*", self.txt_name)
        form.addRow("Mã (Code)", self.txt_code)
        self.viewLayout.addLayout(form)

        self.yesButton.setText("Lưu")
        self.cancelButton.setText("Hủy")

        try:
            self.yesButton.clicked.disconnect()
        except:
            pass
        self.yesButton.clicked.connect(self._check_and_accept)

    def _check_and_accept(self):
        if not self.txt_name.text().strip():
            QMessageBox.warning(self, "Thiếu thông tin", "Tên chương trình là bắt buộc.")
            return
        self.accept()

    def get_values(self) -> Dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "name": self.txt_name.text().strip(),
            "code": self.txt_code.text().strip() or None,
            "id": self._data.get("id")
        }


# ============================================================================
# DIALOG: THÊM/SỬA THÔNG SỐ (PARAMETERS)
# ============================================================================
class EQAParamDialog(MessageBoxBase):
    def __init__(self, parent: QWidget, param_data: Optional[Dict[str, Any]] = None):
        super().__init__(parent)
        self.titleLabel = SubtitleLabel("Thêm/Sửa Thông số Xét nghiệm", self)
        self._data = param_data or {}

        self.viewLayout.addWidget(self.titleLabel)

        self.txt_analyte = LineEdit()
        self.txt_analyte.setText(self._data.get("analyte", ""))
        self.txt_analyte.setPlaceholderText("Ví dụ: GLU, CHO, AST...")

        self.txt_unit = LineEdit()
        self.txt_unit.setText(self._data.get("unit", ""))
        self.txt_unit.setPlaceholderText("Ví dụ: mmol/L, U/L...")

        form = QFormLayout()
        form.addRow("Thông số (Analyte)*", self.txt_analyte)
        form.addRow("Đơn vị (Unit)", self.txt_unit)
        self.viewLayout.addLayout(form)

        self.yesButton.setText("Lưu")
        self.cancelButton.setText("Hủy")

        try:
            self.yesButton.clicked.disconnect()
        except:
            pass
        self.yesButton.clicked.connect(self._check_and_accept)

    def _check_and_accept(self):
        if not self.txt_analyte.text().strip():
            QMessageBox.warning(self, "Thiếu thông tin", "Tên thông số là bắt buộc.")
            return
        self.accept()

    def get_values(self) -> Dict[str, str]:
        return {
            "analyte": self.txt_analyte.text().strip(),
            "unit": self.txt_unit.text().strip()
        }


# ============================================================================
# DIALOG CHÍNH (MASTER DATA) - 3 PANES
# ============================================================================
class EQAMasterDataDialog(QDialog):
    def __init__(self, parent=None, eqa_service: Optional[EQAService] = None):
        super().__init__(parent)
        self.setWindowTitle("Quản lý Danh mục EQA (Provider - Program - Parameters)")
        self.resize(1200, 700)  # Mở rộng bề ngang để chứa 3 cột thoải mái

        self.eqa_service = eqa_service or EQAService()
        self.current_provider_id: Optional[str] = None
        self.current_program_id: Optional[str] = None

        self._build_ui()
        self._wire_events()
        self.reload_providers()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # ========== CỘT 1: PROVIDERS ==========
        left_card = CardWidget(self)
        left_layout = QVBoxLayout(left_card)
        left_layout.addWidget(StrongBodyLabel("Nhà cung cấp (Provider)", self))

        self.list_providers = ListWidget(self)
        self.list_providers.setSelectionMode(QAbstractItemView.SingleSelection)
        left_layout.addWidget(self.list_providers)

        btn_bar_left = QHBoxLayout()
        self.btn_prov_add = PrimaryPushButton(FIF.ADD, "Thêm", self)
        self.btn_prov_edit = PushButton(FIF.EDIT, "Sửa", self)
        self.btn_prov_del = PushButton(FIF.DELETE, "Xoá", self)
        btn_bar_left.addWidget(self.btn_prov_add);
        btn_bar_left.addWidget(self.btn_prov_edit);
        btn_bar_left.addWidget(self.btn_prov_del)
        left_layout.addLayout(btn_bar_left)

        # ========== CỘT 2: PROGRAMS ==========
        center_card = CardWidget(self)
        center_layout = QVBoxLayout(center_card)
        center_layout.addWidget(StrongBodyLabel("Chương trình EQA", self))

        self.table_programs = TableWidget(self)
        self.table_programs.setColumnCount(3)
        self.table_programs.setHorizontalHeaderLabels(["ID", "Tên Chương trình", "Mã Code"])
        self.table_programs.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_programs.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table_programs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table_programs.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table_programs.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table_programs.verticalHeader().hide()
        self.table_programs.setColumnHidden(0, True)  # Ẩn cột ID cho đẹp
        self.table_programs.setBorderVisible(True)
        center_layout.addWidget(self.table_programs)

        btn_bar_center = QHBoxLayout()
        self.btn_prog_add = PrimaryPushButton(FIF.ADD, "Thêm CT", self)
        self.btn_prog_edit = PushButton(FIF.EDIT, "Sửa CT", self)
        self.btn_prog_del = PushButton(FIF.DELETE, "Xoá CT", self)
        btn_bar_center.addWidget(self.btn_prog_add);
        btn_bar_center.addWidget(self.btn_prog_edit);
        btn_bar_center.addWidget(self.btn_prog_del)
        center_layout.addLayout(btn_bar_center)

        # ========== CỘT 3: PARAMETERS ==========
        right_card = CardWidget(self)
        right_layout = QVBoxLayout(right_card)
        right_layout.addWidget(StrongBodyLabel("Thông số Xét nghiệm & Đơn vị", self))

        self.table_params = TableWidget(self)
        self.table_params.setColumnCount(2)
        self.table_params.setHorizontalHeaderLabels(["Thông số", "Đơn vị"])
        self.table_params.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table_params.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table_params.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table_params.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table_params.verticalHeader().hide()
        self.table_params.setBorderVisible(True)
        right_layout.addWidget(self.table_params)

        btn_bar_right = QHBoxLayout()
        self.btn_param_add = PrimaryPushButton(FIF.ADD, "Thêm TS", self)
        self.btn_param_edit = PushButton(FIF.EDIT, "Sửa TS", self)
        self.btn_param_del = PushButton(FIF.DELETE, "Xóa TS", self)
        btn_bar_right.addWidget(self.btn_param_add);
        btn_bar_right.addWidget(self.btn_param_edit);
        btn_bar_right.addWidget(self.btn_param_del)
        right_layout.addLayout(btn_bar_right)

        # --- Ghép Layout ---
        root.addWidget(left_card, 2)
        root.addWidget(center_card, 3)
        root.addWidget(right_card, 3)

    def _wire_events(self):
        self.list_providers.itemSelectionChanged.connect(self._on_provider_selected)
        self.btn_prov_add.clicked.connect(self._add_provider)
        self.btn_prov_edit.clicked.connect(self._edit_provider)
        self.btn_prov_del.clicked.connect(self._delete_provider)

        self.table_programs.itemSelectionChanged.connect(self._on_program_selected)
        self.btn_prog_add.clicked.connect(self._add_program)
        self.btn_prog_edit.clicked.connect(self._edit_program)
        self.table_programs.doubleClicked.connect(lambda: self._edit_program())
        self.btn_prog_del.clicked.connect(self._delete_program)

        self.btn_param_add.clicked.connect(self._add_param)
        self.btn_param_edit.clicked.connect(self._edit_param)
        self.table_params.doubleClicked.connect(lambda: self._edit_param())
        self.btn_param_del.clicked.connect(self._delete_param)

    # ============================================================================
    # PROVIDER LOGIC (Cột 1)
    # ============================================================================
    def reload_providers(self):
        self.list_providers.clear()
        providers = self.eqa_service.list_providers()
        for p in providers:
            item = QListWidgetItem(p["name"])
            item.setData(Qt.UserRole, p["id"])
            self.list_providers.addItem(item)

        self.current_provider_id = None
        self._reload_programs()

    def _on_provider_selected(self):
        selected = self.list_providers.selectedItems()
        self.current_provider_id = selected[0].data(Qt.UserRole) if selected else None
        self._reload_programs()

    def _add_provider(self):
        name, ok = QInputDialog.getText(self, "Thêm", "Tên Nhà cung cấp:")
        if not ok or not name.strip(): return
        if self.eqa_service.upsert_provider(name.strip()):
            InfoBar.success("Thành công", f"Đã thêm: {name.strip()}", parent=self)
            self.reload_providers()
        else:
            InfoBar.error("Lỗi", "Tên có thể đã tồn tại.", parent=self)

    def _edit_provider(self):
        if not self.current_provider_id: return
        current_name = self.list_providers.selectedItems()[0].text()
        name, ok = QInputDialog.getText(self, "Sửa", "Tên Nhà cung cấp:", text=current_name)
        if not ok or not name.strip(): return
        if self.eqa_service.upsert_provider(name.strip(), self.current_provider_id):
            InfoBar.success("Thành công", "Đã cập nhật.", parent=self)
            self.reload_providers()

    def _delete_provider(self):
        if not self.current_provider_id: return
        if QMessageBox.question(self, "Xóa", "Xóa Provider này và toàn bộ Chương trình?",
                                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes: return
        if self.eqa_service.delete_provider(self.current_provider_id):
            InfoBar.success("Thành công", "Đã xóa.", parent=self)
            self.reload_providers()

    # ============================================================================
    # PROGRAM LOGIC (Cột 2)
    # ============================================================================
    def _reload_programs(self):
        self.table_programs.setRowCount(0)
        self.current_program_id = None
        self._reload_params()  # Xóa luôn bảng thông số

        if not self.current_provider_id: return
        programs = self.eqa_service.list_programs(self.current_provider_id)
        self.table_programs.setRowCount(len(programs))
        for r, p in enumerate(programs):
            self.table_programs.setItem(r, 0, QTableWidgetItem(str(p["id"])))
            self.table_programs.setItem(r, 1, QTableWidgetItem(p["name"]))
            self.table_programs.setItem(r, 2, QTableWidgetItem(p["code"] or ""))
            self.table_programs.item(r, 0).setData(Qt.UserRole, p["id"])

    def _on_program_selected(self):
        row = self.table_programs.currentRow()
        if row >= 0:
            self.current_program_id = self.table_programs.item(row, 0).data(Qt.UserRole)
        else:
            self.current_program_id = None
        self._reload_params()

    def _add_program(self):
        if not self.current_provider_id: return InfoBar.warning("Chú ý", "Chọn Provider trước.", parent=self)
        dlg = EQAProgramDialog(self, self.current_provider_id)
        if dlg.exec() != 1: return
        data = dlg.get_values()
        if self.eqa_service.upsert_program(data["provider_id"], data["name"], data["code"]):
            self._reload_programs()

    def _edit_program(self):
        row = self.table_programs.currentRow()
        if not self.current_provider_id or row < 0: return
        prog_id = self.table_programs.item(row, 0).data(Qt.UserRole)
        program_data = {"id": prog_id, "name": self.table_programs.item(row, 1).text(),
                        "code": self.table_programs.item(row, 2).text()}
        dlg = EQAProgramDialog(self, self.current_provider_id, program_data)
        if dlg.exec() != 1: return
        data = dlg.get_values()
        if self.eqa_service.upsert_program(data["provider_id"], data["name"], data["code"], data["id"]):
            self._reload_programs()

    def _delete_program(self):
        row = self.table_programs.currentRow()
        if row < 0: return
        prog_id = self.table_programs.item(row, 0).data(Qt.UserRole)
        if QMessageBox.question(self, "Xóa", "Xóa Chương trình này?",
                                QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            if self.eqa_service.delete_program(prog_id): self._reload_programs()

    # ============================================================================
    # PARAMETER LOGIC (Cột 3)
    # ============================================================================
    def _reload_params(self):
        self.table_params.setRowCount(0)
        if not self.current_program_id: return

        params = self.eqa_service.get_param_templates(self.current_program_id)
        self.table_params.setRowCount(len(params))
        for r, p in enumerate(params):
            self.table_params.setItem(r, 0, QTableWidgetItem(p["analyte"]))
            self.table_params.setItem(r, 1, QTableWidgetItem(p["unit"]))

    def _get_current_params_from_ui(self) -> List[Dict]:
        """Lấy toàn bộ dữ liệu đang có trên bảng Thông số để chuẩn bị ghi đè"""
        params = []
        for r in range(self.table_params.rowCount()):
            analyte = self.table_params.item(r, 0).text()
            unit = self.table_params.item(r, 1).text()
            params.append({"analyte": analyte, "unit": unit})
        return params

    def _add_param(self):
        if not self.current_program_id:
            return InfoBar.warning("Chú ý", "Vui lòng chọn Chương trình trước.", parent=self)

        dlg = EQAParamDialog(self)
        if dlg.exec() == 1:
            new_param = dlg.get_values()
            current_params = self._get_current_params_from_ui()

            # Kiểm tra trùng lặp
            if any(p["analyte"].lower() == new_param["analyte"].lower() for p in current_params):
                return InfoBar.error("Trùng lặp", f"Thông số {new_param['analyte']} đã tồn tại!", parent=self)

            current_params.append(new_param)
            try:
                self.eqa_service.save_param_templates_overwrite(self.current_program_id, current_params)
                self._reload_params()
                InfoBar.success("Thành công", "Đã thêm thông số.", parent=self)
            except Exception as e:
                QMessageBox.critical(self, "Lỗi", str(e))

    def _edit_param(self):
        row = self.table_params.currentRow()
        if row < 0: return

        current_params = self._get_current_params_from_ui()
        old_data = current_params[row]

        dlg = EQAParamDialog(self, old_data)
        if dlg.exec() == 1:
            new_param = dlg.get_values()

            # Check trùng nếu đổi tên
            if new_param["analyte"].lower() != old_data["analyte"].lower():
                if any(p["analyte"].lower() == new_param["analyte"].lower() for p in current_params):
                    return InfoBar.error("Trùng lặp", f"Thông số {new_param['analyte']} đã tồn tại!", parent=self)

            current_params[row] = new_param
            try:
                self.eqa_service.save_param_templates_overwrite(self.current_program_id, current_params)
                self._reload_params()
                InfoBar.success("Thành công", "Đã sửa thông số.", parent=self)
            except Exception as e:
                QMessageBox.critical(self, "Lỗi", str(e))

    def _delete_param(self):
        row = self.table_params.currentRow()
        if row < 0: return

        analyte = self.table_params.item(row, 0).text()
        if QMessageBox.question(self, "Xóa", f"Xóa thông số {analyte}?",
                                QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            current_params = self._get_current_params_from_ui()
            current_params.pop(row)
            try:
                self.eqa_service.save_param_templates_overwrite(self.current_program_id, current_params)
                self._reload_params()
                InfoBar.success("Thành công", "Đã xóa thông số.", parent=self)
            except Exception as e:
                QMessageBox.critical(self, "Lỗi", str(e))