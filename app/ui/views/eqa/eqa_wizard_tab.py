# -*- coding: utf-8 -*-
"""
app/features/eqa/eqa_wizard_tab.py
Giao diện Nhập kết quả EQA.
(CONVERTED TO FLUENT UI - 100% CLONE WORD TEMPLATE)
CẬP NHẬT:
1. Vẽ bảng Header, Footer, và Khung nhận xét y hệt 100% bản mẫu Word.
2. Căn lề, Font chữ Times New Roman 12, đánh số trang tự động chuẩn ISO.
3. [SECURITY] Khóa bảng, ẩn nút Lưu, Sửa, Tải thông số đối với tài khoản VIEWER.
"""
import datetime as dt
import json
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QMessageBox,
    QTableWidgetItem, QHeaderView, QGridLayout, QAbstractItemView, QFileDialog
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

# --- Fluent UI Imports ---
# noinspection PyPep8Naming
from qfluentwidgets import (
    CardWidget, PrimaryPushButton, PushButton, ComboBox,
     SpinBox, TableWidget, FluentIcon as FIF,
     BodyLabel, InfoBar
)

from app.services.eqa_service import EQAService
from app.core.database_orm import SessionLocal
from sqlalchemy import text


def _to_float(value):
    try:
        return float(str(value).replace(',', '.'))
    except (ValueError, TypeError):
        return None


COLOR_FAIL_BG = QColor("#F8C4C4")
COLOR_WARN_BG = QColor("#FFF2B2")
COLOR_PASS_BG = QColor("#D6F5D6")


class EqaWizardTab(QWidget):
    def __init__(self,
                 parent: Optional[QWidget] = None,
                 username: Optional[str] = None,
                 role: Optional[str] = None,
                 **kwargs):
        super().__init__(parent)

        self.username = username or "user"
        self.role = (role or "user").upper()

        # 🌟 1. NHẬN DIỆN TÀI KHOẢN VIEWER 🌟
        self.is_viewer = (self.role == "VIEWER")

        self.dao = EQAService()

        self._provider_id = None
        self._program_id = None
        self._round_id = None

        self._provider_map = {}
        self._program_map = {}

        self._build_ui()
        self._load_providers()
        self._load_devices_and_users()

        # 🌟 2. GỌI LƯỚI LỌC BẢO MẬT BỔ SUNG (Nếu có) 🌟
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

        input_card = CardWidget(self)
        grid = QGridLayout(input_card)
        grid.setContentsMargins(16, 16, 16, 16)
        grid.setSpacing(12)

        self.cb_provider = ComboBox()
        self.cb_provider.setPlaceholderText("Chọn Nhà CC")

        self.cb_program = ComboBox()
        self.cb_program.setPlaceholderText("— Chọn chương trình —")

        grid.addWidget(BodyLabel("Nhà cung cấp:", self), 0, 0)
        grid.addWidget(self.cb_provider, 0, 1)
        grid.addWidget(BodyLabel("Chương trình:", self), 0, 2)
        grid.addWidget(self.cb_program, 0, 3)

        self.sp_year = SpinBox()
        self.sp_year.setRange(2000, 2100)
        self.sp_year.setValue(dt.datetime.now().year)

        self.cb_round = ComboBox()
        self.cb_round.addItems([f"{i:02d}" for i in range(1, 13)])

        self.cb_device = ComboBox()
        self.cb_device.setPlaceholderText("Chọn máy/thiết bị")

        self.cb_assign = ComboBox()
        self.cb_assign.setPlaceholderText("Nhân viên nhập")

        grid.addWidget(BodyLabel("Năm:", self), 1, 0)
        grid.addWidget(self.sp_year, 1, 1)
        grid.addWidget(BodyLabel("Đợt:", self), 1, 2)
        grid.addWidget(self.cb_round, 1, 3)
        grid.addWidget(BodyLabel("Thiết bị:", self), 1, 4)
        grid.addWidget(self.cb_device, 1, 5)
        grid.addWidget(BodyLabel("NV Nhập:", self), 1, 6)
        grid.addWidget(self.cb_assign, 1, 7)

        root.addWidget(input_card)

        # --- Toolbar Buttons ---
        btn_layout = QHBoxLayout()

        self.btn_load = PushButton(FIF.SYNC, "Tải thông số", self)
        self.btn_edit = PushButton(FIF.EDIT, "Sửa kết quả", self)
        self.btn_save = PrimaryPushButton(FIF.SAVE, "Lưu kết quả", self)
        self.btn_export = PushButton(FIF.DOCUMENT, "Xuất file", self)

        btn_layout.addWidget(self.btn_load)
        btn_layout.addStretch(1)
        btn_layout.addWidget(self.btn_edit)
        btn_layout.addWidget(self.btn_save)
        btn_layout.addWidget(self.btn_export)

        # ========================================================
        # 🌟 3. TÀNG HÌNH NÚT THAO TÁC NẾU LÀ VIEWER 🌟
        if getattr(self, 'is_viewer', False):
            self.btn_load.setVisible(False)
            self.btn_edit.setVisible(False)
            self.btn_save.setVisible(False)
            # Giữ lại mỗi nút Xuất file (btn_export) cho VIEWER
        # ========================================================

        root.addLayout(btn_layout)

        # --- Bảng nhập ---
        self.COL_ANALYTE = 0
        self.COL_UNIT = 1
        self.COL_SITE = 2
        self.COL_CENTER = 3
        self.COL_SD = 4
        self.COL_ZSCORE = 5
        self.COL_EVAL = 6
        self.COL_NOTE = 7

        self.tbl = TableWidget(self)
        self.tbl.setColumnCount(8)
        self.tbl.setHorizontalHeaderLabels([
            "Thông số", "Đơn vị tính", "Kết quả của đơn vị", "Kết quả trung tâm",
            "Giá trị σp", "z-score", "Đánh giá", "Ghi chú (Lỗi nếu có)"
        ])

        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl.horizontalHeader().setSectionResizeMode(self.COL_ANALYTE, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(self.COL_EVAL, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.verticalHeader().hide()
        self.tbl.setBorderVisible(True)
        self.tbl.setAlternatingRowColors(True)

        # ========================================================
        # 🌟 4. ĐÓNG BĂNG BẢNG NẾU LÀ VIEWER 🌟
        if getattr(self, 'is_viewer', False):
            self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # ========================================================

        root.addWidget(self.tbl, 1)

        # --- Tín hiệu ---
        self.cb_provider.currentIndexChanged.connect(self._on_provider_changed)
        self.cb_program.currentIndexChanged.connect(self._on_program_changed)
        self.sp_year.valueChanged.connect(self._on_round_changed)
        self.cb_round.currentIndexChanged.connect(self._on_round_changed)
        self.cb_device.currentIndexChanged.connect(self._on_round_changed)

        self.btn_load.clicked.connect(self._load_params_to_table)
        self.btn_edit.clicked.connect(self._enable_edit_mode)
        self.btn_save.clicked.connect(self._save_results)
        self.btn_export.clicked.connect(self._export_report)

        self.tbl.cellChanged.connect(self._on_cell_changed)
        self._on_program_changed()

    # =========================================================================
    # 🌟 CỖ MÁY XUẤT FILE WORD GIỐNG BẢN GỐC 100%
    # =========================================================================
    def _export_report(self):
        if not self._round_id or self.tbl.rowCount() == 0:
            InfoBar.warning("Không có dữ liệu", "Vui lòng tải bảng kết quả trước khi xuất file.", parent=self)
            return

        try:
            from docx import Document
            from docx.shared import Pt, Inches, Cm
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.enum.table import WD_ALIGN_VERTICAL
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn
        except ImportError:
            QMessageBox.critical(self, "Thiếu thư viện",
                                 "Vui lòng cài đặt thư viện 'python-docx'.\nMở Terminal và gõ lệnh:\npip install python-docx")
            return

        file_name = f"Phieu_Xem_Xet_{self.cb_provider.currentText()}_{self.sp_year.value()}_{self.cb_round.currentText()}.docx"
        file_path, _ = QFileDialog.getSaveFileName(self, "Lưu Phiếu xem xét", file_name, "Word Documents (*.docx)")
        if not file_path: return

        try:
            doc = Document()

            # Setup Margins chuẩn
            sections = doc.sections
            for section in sections:
                section.top_margin = Cm(1.5)
                section.bottom_margin = Cm(1.5)
                section.left_margin = Cm(1.5)
                section.right_margin = Cm(1.5)

            # Đặt Font mặc định: Times New Roman 12
            style = doc.styles['Normal']
            font = style.font
            font.name = 'Times New Roman'
            font.size = Pt(12)
            style.paragraph_format.space_after = Pt(6)  # Căn dòng khít lại giống mẫu

            # --- 1. HEADER CÓ BẢNG VIỀN (Y hệt mẫu) ---
            header = doc.sections[0].header
            for p in header.paragraphs: p.text = ""  # Xóa đoạn văn trống

            htable = header.add_table(rows=1, cols=2, width=Inches(7.0))
            htable.style = 'Table Grid'  # Bật viền đen cho Header
            htable.cell(0, 0).text = "Phiếu xem xét kết quả ngoại kiểm"
            htable.cell(0, 1).text = "XN.QTQL.016-BM.01"
            htable.cell(0, 1).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT

            for row in htable.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        for r in p.runs:
                            r.font.name = 'Times New Roman'
                            r.font.size = Pt(11)

            doc.add_paragraph()  # Dòng trống giãn cách Header

            # --- 2. TIÊU ĐỀ ---
            p_title = doc.add_paragraph()
            p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run_title = p_title.add_run("PHIẾU XEM XÉT KẾT QUẢ NGOẠI KIỂM (EQAS)")
            run_title.bold = True
            run_title.font.size = Pt(14)

            # --- 3. THÔNG TIN CHUNG ---
            provider = self.cb_provider.currentText()
            program = self.cb_program.currentText()
            round_str = f"{self.cb_round.currentText()}/{self.sp_year.value()}"
            device = self.cb_device.currentText() if self.cb_device.currentIndex() > 0 else "………………………………"

            doc.add_paragraph(f"Chương trình: {provider} - {program}")
            doc.add_paragraph(f"Chu kỳ ngoại kiểm: {round_str}\t\t\tMáy xét nghiệm: {device}")
            doc.add_paragraph("Ngày nhận mẫu: …………… Ngày thực hiện XN: ………..…. Ngày nhận báo cáo: …………….")

            # --- 4. BẢNG DỮ LIỆU CHÍNH ---
            table = doc.add_table(rows=1, cols=5)
            table.style = 'Table Grid'

            headers = ["Chỉ tiêu", "Kết quả đơn vị", "Giá trị ấn định", "Z-score/SDI", "Đánh giá"]
            hdr_cells = table.rows[0].cells
            for i, header_txt in enumerate(headers):
                hdr_cells[i].text = header_txt
                hdr_cells[i].paragraphs[0].runs[0].bold = True
                hdr_cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                hdr_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER

            pass_count = 0
            fail_count = 0

            for r in range(self.tbl.rowCount()):
                analyte = self._get_text(r, self.COL_ANALYTE)
                site_res = self._get_text(r, self.COL_SITE)
                center_res = self._get_text(r, self.COL_CENTER)
                z_score = self._get_text(r, self.COL_ZSCORE)
                eval_text = self._get_text(r, self.COL_EVAL)

                if eval_text == "ĐẠT":
                    pass_count += 1
                elif eval_text in ["KHÔNG ĐẠT", "CẢNH BÁO"]:
                    fail_count += 1

                row_cells = table.add_row().cells
                row_cells[0].text = analyte
                row_cells[1].text = site_res
                row_cells[2].text = center_res
                row_cells[3].text = z_score
                row_cells[4].text = eval_text

                for i in range(1, 5):
                    row_cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
                    row_cells[i].vertical_alignment = WD_ALIGN_VERTICAL.CENTER

            doc.add_paragraph()  # Dòng trống giãn cách

            # --- 5. KHUNG NHẬN XÉT & CHỮ KÝ (BỌC TRONG 1 BẢNG LỚN) ---
            # Tạo 1 bảng 2 dòng 1 cột để tạo cái khung hình chữ nhật có gạch ngang ở giữa
            btable = doc.add_table(rows=2, cols=1)
            btable.style = 'Table Grid'

            # DÒNG 1: Kết quả phân tích & Nhận xét
            cell1 = btable.cell(0, 0)
            p_res = cell1.add_paragraph("Kết quả phân tích")
            p_res.runs[0].bold = True

            cell1.add_paragraph(
                f"        • Phù hợp ...{pass_count}... chỉ tiêu\t\t\t\t• Không phù hợp ...{fail_count}... chỉ tiêu")
            cell1.add_paragraph(
                "Nhận xét: ......................................................................................................................................................")
            cell1.add_paragraph(
                ".....................................................................................................................................................................")
            cell1.add_paragraph(
                ".....................................................................................................................................................................")
            cell1.add_paragraph(
                "Đề xuất: ........................................................................................................................................................")
            cell1.add_paragraph(
                ".....................................................................................................................................................................")
            cell1.add_paragraph(
                ".....................................................................................................................................................................")
            cell1.add_paragraph(
                "Kết quả (theo dõi khi có đề xuất): ............................................................................................................")
            cell1.add_paragraph(
                ".....................................................................................................................................................................")

            p_sig1 = cell1.add_paragraph(
                "Người xem xét: ___________________   Ký tên___________     Ngày________________")
            p_sig1.paragraph_format.space_before = Pt(12)

            # DÒNG 2: Ý kiến trưởng khoa
            cell2 = btable.cell(1, 0)
            cell2.add_paragraph("Ý kiến Trưởng/phó khoa:")
            cell2.add_paragraph(
                ".....................................................................................................................................................................")
            p_sig2 = cell2.add_paragraph(
                "Phê duyệt: ______________________   Ký tên___________     Ngày________________")
            p_sig2.paragraph_format.space_before = Pt(12)

            # Định dạng Font cho chữ trong Box Khung
            for row in btable.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        for r in p.runs:
                            r.font.name = 'Times New Roman'
                            r.font.size = Pt(12)
                        p.paragraph_format.space_after = Pt(4)

            # --- 6. FOOTER CÓ BẢNG VIỀN (Y hệt mẫu) ---
            footer = doc.sections[0].footer
            for p in footer.paragraphs: p.text = ""

            ftable = footer.add_table(rows=2, cols=2, width=Inches(7.0))
            ftable.style = 'Table Grid'  # Bật viền đen
            ftable.cell(0, 0).text = "Phiên bản : 1.0"

            # Khối lệnh chèn Số trang động
            p_page = ftable.cell(0, 1).paragraphs[0]
            p_page.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r_page = p_page.add_run("Trang ")

            # noinspection PyProtectedMember
            def add_page_number(run, field_type):
                f1 = OxmlElement('w:fldChar')
                f1.set(qn('w:fldCharType'), 'begin')
                t = OxmlElement('w:instrText')
                t.set(qn('xml:space'), 'preserve')
                t.text = field_type
                f2 = OxmlElement('w:fldChar')
                f2.set(qn('w:fldCharType'), 'separate')
                f3 = OxmlElement('w:fldChar')
                f3.set(qn('w:fldCharType'), 'end')
                run._r.append(f1)
                run._r.append(t)
                run._r.append(f2)
                run._r.append(f3)

            add_page_number(r_page, "PAGE")
            r_page.add_text("/")
            add_page_number(r_page, "NUMPAGES")

            ftable.cell(1, 0).merge(ftable.cell(1, 1))
            ftable.cell(1, 0).text = "Ngày hiệu lực : 14/10/2020"

            for row in ftable.rows:
                for cell in row.cells:
                    for p in cell.paragraphs:
                        for r in p.runs:
                            r.font.name = 'Times New Roman'
                            r.font.size = Pt(11)

            doc.save(file_path)
            InfoBar.success("Xuất file thành công", f"Báo cáo EQA đã được xuất ra Word tại:\n{file_path}", parent=self)

        except Exception as e:
            QMessageBox.critical(self, "Lỗi xuất file", f"Đã xảy ra lỗi khi tạo file Word:\n{str(e)}")

    def _enable_edit_mode(self):
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        self.btn_edit.setEnabled(False)
        self.btn_save.setEnabled(True)
        InfoBar.success("Chế độ Sửa", "Đã mở khóa bảng. Bạn có thể cập nhật kết quả từ Trung tâm kiểm chuẩn.",
                        parent=self)

    def _on_cell_changed(self, row: int, column: int):
        if column in [self.COL_SITE, self.COL_CENTER, self.COL_SD, self.COL_ZSCORE]:
            self._calculate_row(row)

    def _calculate_row(self, row: int):
        try:
            lab_val = _to_float(self._get_text(row, self.COL_SITE))
            mean_val = _to_float(self._get_text(row, self.COL_CENTER))
            sd_val = _to_float(self._get_text(row, self.COL_SD))
            user_z_text = self._get_text(row, self.COL_ZSCORE).strip()
            current_note = self._get_text(row, self.COL_NOTE).strip()

            z_score = None

            if user_z_text:
                z_score = _to_float(user_z_text)
            elif lab_val is not None and mean_val is not None and sd_val and sd_val != 0:
                z_score = (lab_val - mean_val) / sd_val
                self.tbl.blockSignals(True)
                item_z = QTableWidgetItem(f"{z_score:.2f}")
                item_z.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.tbl.setItem(row, self.COL_ZSCORE, item_z)
                self.tbl.blockSignals(False)

            eval_text = "---"
            bg_color = QColor(Qt.GlobalColor.white)
            pending_msg = "Chờ kết quả trả về để đánh giá"

            self.tbl.blockSignals(True)

            if z_score is None and not user_z_text:
                if not current_note:
                    self.tbl.setItem(row, self.COL_NOTE, QTableWidgetItem(pending_msg))
            elif z_score is not None:
                if abs(z_score) <= 2.0:
                    eval_text = "ĐẠT"
                    bg_color = COLOR_PASS_BG
                elif 2.0 < abs(z_score) < 3.0:
                    eval_text = "CẢNH BÁO"
                    bg_color = COLOR_WARN_BG
                else:
                    eval_text = "KHÔNG ĐẠT"
                    bg_color = COLOR_FAIL_BG

                if current_note == pending_msg:
                    self.tbl.setItem(row, self.COL_NOTE, QTableWidgetItem(""))

            item_eval = QTableWidgetItem(eval_text)
            item_eval.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item_eval.setBackground(bg_color)
            item_eval.setFlags(item_eval.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.tbl.setItem(row, self.COL_EVAL, item_eval)

            self.tbl.blockSignals(False)

        except Exception as e:
            print(f"Calc Error Row {row}: {e}")
            self.tbl.blockSignals(False)

    def _get_text(self, row, col):
        item = self.tbl.item(row, col)
        return item.text() if item else ""

    def _load_providers(self):
        self.cb_provider.blockSignals(True)
        self.cb_provider.clear()
        self.cb_provider.addItem("— Chọn nhà CC —", None)

        self._provider_map.clear()
        for r in self.dao.list_providers():
            self.cb_provider.addItem(r["name"], r["id"])
            self._provider_map[r["name"]] = r["id"]

        self.cb_provider.blockSignals(False)
        self._on_provider_changed()

    def _on_provider_changed(self):
        prov_name = self.cb_provider.currentText()
        self._provider_id = self._provider_map.get(prov_name)

        self.cb_program.blockSignals(True)
        self.cb_program.clear()
        self.cb_program.addItem("— Chọn chương trình —", None)

        self._program_map.clear()
        if self._provider_id:
            programs = self.dao.list_programs(self._provider_id)
            for r in programs:
                disp = f"{r['name']} ({r['code']})" if r['code'] else r['name']
                self.cb_program.addItem(disp, r["id"])
                self._program_map[disp] = r["id"]

        self.cb_program.blockSignals(False)
        self._on_program_changed()

    def _on_program_changed(self):
        prog_name = self.cb_program.currentText()
        self._program_id = self._program_map.get(prog_name)
        self._on_round_changed()

    def _load_devices_and_users(self):
        self.cb_device.blockSignals(True)
        self.cb_assign.blockSignals(True)
        self.cb_device.clear()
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

            user_idx = self.cb_assign.findData(self.username)
            if user_idx >= 0: self.cb_assign.setCurrentIndex(user_idx)
        except Exception as e:
            print(f"Lỗi load Combobox: {e}")
        finally:
            session.close()

        self.cb_device.blockSignals(False)
        self.cb_assign.blockSignals(False)

    # noinspection PyUnusedLocal
    def _on_round_changed(self, *args):
        if not self._program_id:
            self._round_id = None
            return

        year = self.sp_year.value()
        rnd = self.cb_round.currentText()
        dev = self.cb_device.currentText() if self.cb_device.currentIndex() > 0 else None

        # noinspection PyBroadException
        try:
            self._round_id = self.dao.get_or_create_round(self._program_id, year, rnd, dev)
            self._load_existing_results()
        except Exception:  # Xóa chữ 'as e' đi vì không dùng tới
            self._round_id = None
            self.tbl.setRowCount(0)

    @staticmethod
    def _create_readonly_item(cell_text):  # Thêm @staticmethod và đổi tên tham số
        item = QTableWidgetItem(cell_text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        return item

    def _load_params_to_table(self):
        if not self._program_id:
            InfoBar.warning("Chọn chương trình", "Vui lòng chọn chương trình trước.", parent=self)
            return

        params = self.dao.get_param_templates(self._program_id) or []
        self.tbl.setRowCount(0)

        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        self.btn_edit.setEnabled(False)
        self.btn_save.setEnabled(True)

        for p in params:
            i = self.tbl.rowCount()
            self.tbl.insertRow(i)
            self.tbl.setItem(i, self.COL_ANALYTE, self._create_readonly_item(p.get("analyte") or ""))
            self.tbl.setItem(i, self.COL_UNIT, self._create_readonly_item(p.get("unit") or ""))
            for c in [self.COL_SITE, self.COL_CENTER, self.COL_SD, self.COL_ZSCORE, self.COL_NOTE]:
                self.tbl.setItem(i, c, QTableWidgetItem(""))
            self.tbl.setItem(i, self.COL_EVAL, self._create_readonly_item("---"))

            self._calculate_row(i)

    def _load_existing_results(self):
        if not self._round_id:
            self.tbl.setRowCount(0)
            return

        rows = self.dao.get_results(self._round_id) or []
        self.tbl.setRowCount(0)

        if rows:
            self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

            # 🌟 [BẢO MẬT] VIEWER KHÔNG THỂ BẤM NÚT SỬA 🌟
            if getattr(self, 'is_viewer', False):
                self.btn_edit.setEnabled(False)
            else:
                self.btn_edit.setEnabled(True)

            self.btn_save.setEnabled(False)
        else:
            self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
            self.btn_edit.setEnabled(False)
            self.btn_save.setEnabled(True)

        for r in rows:
            i = self.tbl.rowCount()
            self.tbl.insertRow(i)

            note_raw = r.get("note") or ""
            note_display = note_raw
            target_sd_val = ""
            z_score_val = ""
            try:
                if note_raw.startswith("{"):
                    meta = json.loads(note_raw)
                    note_display = meta.get("text", "")
                    if meta.get("target_sd") is not None: target_sd_val = str(meta.get("target_sd"))
                    if meta.get("z_score") is not None: z_score_val = str(meta.get("z_score"))
            except:
                pass

            self.tbl.setItem(i, self.COL_ANALYTE, self._create_readonly_item(r.get("analyte") or ""))
            self.tbl.setItem(i, self.COL_UNIT, self._create_readonly_item(r.get("unit") or ""))
            self.tbl.setItem(i, self.COL_SITE, QTableWidgetItem(str(r.get("result_site") or "")))
            self.tbl.setItem(i, self.COL_CENTER, QTableWidgetItem(str(r.get("result_center") or "")))

            self.tbl.setItem(i, self.COL_SD, QTableWidgetItem(target_sd_val))
            self.tbl.setItem(i, self.COL_ZSCORE, QTableWidgetItem(z_score_val))
            self.tbl.setItem(i, self.COL_NOTE, QTableWidgetItem(note_display))

            self._calculate_row(i)

    def _save_results(self):
        if getattr(self, 'is_viewer', False):
            return

        if not self._round_id:
            InfoBar.warning("Lỗi", "Chưa có đợt. Vui lòng chọn đủ CT, Đợt và Máy.", parent=self)
            return

        items = []
        for i in range(self.tbl.rowCount()):
            analyte_item = self.tbl.item(i, self.COL_ANALYTE)
            analyte = analyte_item.text().strip() if analyte_item else ""
            if not analyte: continue

            unit = self._get_text(i, self.COL_UNIT)
            site = self._get_text(i, self.COL_SITE)
            center = self._get_text(i, self.COL_CENTER)
            note_text = self._get_text(i, self.COL_NOTE)

            sd_val = self._get_text(i, self.COL_SD)
            z_score = self._get_text(i, self.COL_ZSCORE)

            assignee = self.cb_assign.currentText() if self.cb_assign.currentIndex() > 0 else self.username
            clean_note = "" if note_text == "Chờ kết quả trả về để đánh giá" else note_text

            meta = {
                "text": f"{clean_note} [Nhập bởi: {assignee}]" if clean_note else f"[Nhập bởi: {assignee}]",
                "target_sd": _to_float(sd_val),
                "z_score": _to_float(z_score)
            }

            item_data = {
                "analyte": analyte,
                "unit": unit,
                "result_site": site,
                "result_center": center,
                "note": json.dumps(meta, ensure_ascii=False),
            }
            items.append(item_data)

        if not items:
            InfoBar.warning("Trống", "Không có dữ liệu để lưu.", parent=self)
            return

        try:
            assignee = self.cb_assign.currentText() if self.cb_assign.currentIndex() > 0 else self.username
            self.dao.save_results(self._round_id, items, actor=assignee)
            InfoBar.success("Đã lưu", f"Đã lưu {len(items)} kết quả vào CSDL.", parent=self)

            self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.btn_edit.setEnabled(True)
            self.btn_save.setEnabled(False)

        except Exception as e:
            QMessageBox.critical(self, "Lỗi lưu", str(e))