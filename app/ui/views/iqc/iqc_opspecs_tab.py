# -*- coding: utf-8 -*-
"""
//iqc/iqc_opspecs_tab.py
(EXPERT VERSION - TEa FALLBACK)
Tích hợp: Tự động bơm TEa = 10% nếu DB thiếu, lấy Lịch sử trước Target.
"""

from typing import Optional
import numpy as np

# --- PYSIDE6 IMPORTS ---
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QComboBox,
    QPushButton, QDateEdit, QMessageBox, QLabel, QFrame,
    QGridLayout, QSplitter, QTableWidget, QTableWidgetItem, QHeaderView
)

from app.utils.qt_compat import fill_combo_from_list
from app.services.department_service import DepartmentService
from app.services.catalog_service import CatalogService
from app.services.iqc_service import IQCService

# Matplotlib
try:
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure

    HAS_MPL = True
except ImportError:
    HAS_MPL = False
    FigureCanvas = QWidget
    Figure = lambda *args, **kwargs: None

# --- FLUENT DESIGN STYLESHEET ---
FLUENT_QSS = """
    QWidget { font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif; font-size: 14px; color: #1A1A1A; background-color: #F3F3F3; }
    QFrame.Card { background-color: #FFFFFF; border: 1px solid #E5E5E5; border-radius: 8px; }
    QLabel.SectionTitle { font-size: 16px; font-weight: 600; color: #0067C0; }
    QComboBox, QDateEdit { background-color: #FFFFFF; border: 1px solid #D1D1D1; border-radius: 4px; padding: 5px 8px; min-height: 24px; }
    QComboBox:focus, QDateEdit:focus { border: 2px solid #0067C0; border-bottom: 2px solid #0067C0; }
    QPushButton { background-color: #FFFFFF; border: 1px solid #D1D1D1; border-radius: 4px; padding: 6px 16px; font-weight: 500; }
    QPushButton:hover { background-color: #F6F6F6; }
    QPushButton[class="primary"] { background-color: #0067C0; color: #FFFFFF; border: 1px solid #005FB8; }
    QPushButton[class="primary"]:hover { background-color: #1874D0; }
    QTableWidget { background-color: #FFFFFF; border: 1px solid #E5E5E5; border-radius: 6px; gridline-color: #F0F0F0; }
    QHeaderView::section { background-color: #FAFAFA; border: none; border-bottom: 1px solid #E0E0E0; padding: 6px; font-weight: 600; color: #444444; }
"""


class IQCOpspecsTab(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(FLUENT_QSS)

        self.dept_service = DepartmentService()
        self.catalog_service = CatalogService()
        self.iqc_service = IQCService()
        self._lots_cache = {'L1': [], 'L2': [], 'L3': []}

        self._build_ui()
        self._load_deps()
        self._on_dep_changed()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)

        filter_card = QFrame()
        filter_card.setProperty("class", "Card")
        lay_filter = QVBoxLayout(filter_card)

        lbl_title = QLabel("Bộ lọc OPSpecs")
        lbl_title.setProperty("class", "SectionTitle")
        lay_filter.addWidget(lbl_title)

        grid = QGridLayout()
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(16)

        self.cb_dep = QComboBox()
        self.cb_test = QComboBox()
        self.cb_lot = QComboBox()

        grid.addWidget(QLabel("Phòng ban:"), 0, 0)
        grid.addWidget(self.cb_dep, 0, 1)
        grid.addWidget(QLabel("Test Code:"), 0, 2)
        grid.addWidget(self.cb_test, 0, 3)
        grid.addWidget(QLabel("Lot QC:"), 0, 4)
        grid.addWidget(self.cb_lot, 0, 5)

        self.dt_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.dt_from.setCalendarPopup(True)
        self.dt_from.setDisplayFormat("yyyy-MM-dd")

        self.dt_to = QDateEdit(QDate.currentDate())
        self.dt_to.setCalendarPopup(True)
        self.dt_to.setDisplayFormat("yyyy-MM-dd")

        grid.addWidget(QLabel("Từ ngày:"), 1, 0)
        grid.addWidget(self.dt_from, 1, 1)
        grid.addWidget(QLabel("Đến ngày:"), 1, 2)
        grid.addWidget(self.dt_to, 1, 3)

        self.btn_draw = QPushButton("📊 Phân tích OPSpecs & Advisor")
        self.btn_draw.setProperty("class", "primary")
        self.btn_draw.setMinimumHeight(32)
        grid.addWidget(self.btn_draw, 1, 4, 1, 2)

        lay_filter.addLayout(grid)
        root.addWidget(filter_card)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        chart_card = QFrame()
        chart_card.setProperty("class", "Card")
        lay_chart = QVBoxLayout(chart_card)

        lbl_chart_title = QLabel("Biểu đồ Phân vùng Sigma")
        lbl_chart_title.setProperty("class", "SectionTitle")
        lay_chart.addWidget(lbl_chart_title)

        if HAS_MPL:
            self.fig = Figure(figsize=(6, 6), tight_layout=True, facecolor='white')
            self.canvas = FigureCanvas(self.fig)
            lay_chart.addWidget(self.canvas)
        else:
            self.canvas = None
            lay_chart.addWidget(QLabel("Thiếu thư viện 'matplotlib'."))

        splitter.addWidget(chart_card)

        advisor_card = QFrame()
        advisor_card.setProperty("class", "Card")
        lay_advisor = QVBoxLayout(advisor_card)

        lbl_adv_title = QLabel("Westgard Advisor (Gợi ý QC)")
        lbl_adv_title.setProperty("class", "SectionTitle")
        lay_advisor.addWidget(lbl_adv_title)

        self.tbl_advisor = QTableWidget(0, 5)
        self.tbl_advisor.setHorizontalHeaderLabels(["Test", "Level", "Sigma", "Xếp hạng", "Gợi ý QC"])
        self.tbl_advisor.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tbl_advisor.horizontalHeader().setStretchLastSection(True)
        self.tbl_advisor.verticalHeader().setVisible(False)
        self.tbl_advisor.setAlternatingRowColors(True)

        lay_advisor.addWidget(self.tbl_advisor)
        splitter.addWidget(advisor_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        self.cb_dep.currentIndexChanged.connect(self._on_dep_changed)
        self.btn_draw.clicked.connect(self._draw_chart)

    def _load_deps(self):
        self.cb_dep.clear()
        try:
            deps = self.dept_service.list_departments(active_only=True)
            fill_combo_from_list(self.cb_dep, [{"id": d.name, "name": d.name} for d in deps], text_key="name",
                                 id_key="id", add_empty=None)
        except:
            pass

    def _on_dep_changed(self):
        dep_name = self.cb_dep.currentText()

        self.cb_lot.blockSignals(True)
        self.cb_lot.clear()
        self.cb_lot.addItem("— Tất cả Lot —", None)
        try:
            self._lots_cache = self.catalog_service.list_active_lots_by_level(dep_name)
            all_lots = set()
            for lvl in ['L1', 'L2', 'L3']:
                for l in self._lots_cache.get(lvl, []): all_lots.add(l['lot_no'])
            self.cb_lot.addItems(sorted(list(all_lots)))
        except:
            pass
        self.cb_lot.blockSignals(False)

        def get_display_name(code_str, name_str):
            combined = f"{code_str} {name_str}".upper()
            rescue_map = {
                "ALT": ["ALT", "GPT"], "AST": ["AST", "GOT"], "GGT": ["GGT", "GAMA GLUTAMYL"],
                "AU": ["ACID URIC", "URIC", "UA", "AU"], "ALB": ["ALBUMIN", "ALB"],
                "CHO": ["CHOLESTEROL", "CHO"], "CRE": ["CREATININ", "CREA", "CRE"],
                "GLU": ["GLUCOSE", "GLU"], "HDL": ["HDL-C", "HDL"], "LDL": ["LDL-C", "LDL"],
                "PRO": ["PROTEIN", "PRO"], "TRI": ["TRIGLYCERID", "TRI"],
                "UREA": ["UREA", "URE", "URÊ", "URÊA"], "FE": ["SẮT", "FE", "IRON"], "CA": ["CALCI", "CANXI", "CA"]
            }
            for short_code, keywords in rescue_map.items():
                if any(kw in combined for kw in keywords): return short_code
            cands = [x.strip() for x in [code_str, name_str] if x and x.strip()]
            if not cands: return "UNKNOWN"
            return min(cands, key=len)

        self.cb_test.blockSignals(True)
        self.cb_test.clear()
        found_tests = {}
        lot_ids = [l.get('id') for lvl in ['L1', 'L2', 'L3'] for l in self._lots_cache.get(lvl, [])]

        for lid in lot_ids:
            if not lid: continue
            for d in self.catalog_service.get_details_by_lot(lid):
                t_code, t_name = str(d.get('test_code') or "").strip(), str(d.get('test_name') or "").strip()
                if not t_code and not t_name: continue
                disp = get_display_name(t_code, t_name)
                if disp not in found_tests: found_tests[disp] = set()
                found_tests[disp].update([x.lower() for x in [t_code, t_name] if x])

        lot_texts = [self.cb_lot.itemText(i) for i in range(1, self.cb_lot.count())]
        for lot in lot_texts:
            try:
                for r in self.iqc_service.get_history(lot_no=lot, limit=300):
                    tc = str(r.get('test_code') or "").strip()
                    if tc:
                        disp = get_display_name(tc, "")
                        if disp not in found_tests: found_tests[disp] = set()
                        found_tests[disp].add(tc.lower())
            except:
                pass

        self.cb_test.addItem("— Tất cả Test —", None)
        for disp in sorted(list(found_tests.keys())):
            self.cb_test.addItem(disp, userData=list(found_tests[disp]))
        self.cb_test.blockSignals(False)

    def _get_westgard_advice(self, sigma: float) -> tuple[str, str, str]:
        if sigma >= 6.0:
            return ("World Class", "#C8E6C9", "1_3s (N=2). Kiểm tra tối thiểu.")
        elif sigma >= 5.0:
            return ("Excellent", "#DCEDC8", "1_3s/2_2s/R_4s (N=2).")
        elif sigma >= 4.0:
            return ("Good", "#FFF9C4", "1_3s/2_2s/R_4s/4_1s (N=2 hoặc N=4).")
        elif sigma >= 3.0:
            return ("Marginal", "#FFE0B2", "Cần N=4 hoặc N=6. Full Westgard.")
        else:
            return ("Poor", "#FFCDD2", "Cần cải tiến PP. Tăng tần suất QC.")

    def _draw_chart(self):
        if not HAS_MPL: return
        dep_name = self.cb_dep.currentText()
        f_d, t_d = self.dt_from.date().toString("yyyy-MM-dd"), self.dt_to.date().toString("yyyy-MM-dd")
        selected_test_idx, selected_test_text = self.cb_test.currentIndex(), self.cb_test.currentText()
        selected_lot = self.cb_lot.currentText()
        if "Tất cả" in selected_lot or not selected_lot: selected_lot = None

        tests_to_run = [(selected_test_text, self.cb_test.currentData())] if selected_test_idx > 0 else [
            (self.cb_test.itemText(i), self.cb_test.itemData(i)) for i in range(1, self.cb_test.count())]
        if not tests_to_run:
            QMessageBox.warning(self, "Trống", "Không có xét nghiệm nào.")
            return

        points = []
        self.tbl_advisor.setRowCount(0)

        for display_name, aliases in tests_to_run:
            if not aliases: continue
            for level in ['L1', 'L2', 'L3']:
                lot_list = self._lots_cache.get(level, [])
                if not lot_list and selected_lot: lot_list = [{'lot_no': selected_lot}]

                for lot_info in lot_list:
                    lot_no = lot_info['lot_no']
                    if selected_lot and lot_no != selected_lot: continue

                    # 1. 🌟 LẤY LỊCH SỬ THỰC TẾ
                    history = []
                    seen_ids = set()
                    for alias in aliases:
                        for r in self.iqc_service.get_history(department=dep_name, run_date_from=f_d, run_date_to=t_d,
                                                              test_code=alias, level=level, lot_no=lot_no, limit=500,
                                                              active_only=True):
                            if r['id'] not in seen_ids:
                                seen_ids.add(r['id'])
                                history.append(r)

                    vals = [float(r['value_num']) for r in history if r.get('value_num') is not None]

                    # NẾU TRỐNG TRƠN THÌ BỎ QUA
                    if not vals: continue

                    # 2. 🌟 TÌM TARGET TỪ DANH MỤC
                    target = None
                    for alias in aliases:
                        target = self.catalog_service.get_target_by_lot(alias, level, lot_no)
                        if target: break

                    # 3. 🌟 TOÁN HỌC & LÁCH LUẬT
                    lab_mean = float(np.mean(vals))
                    if lab_mean == 0: continue

                    if len(vals) >= 2:
                        # Nếu có từ 2 điểm trở lên -> Tính SD chuẩn
                        lab_sd = float(np.std(vals, ddof=1))
                    else:
                        # 🌟 LÁCH LUẬT: Nếu N=1, mượn SD từ Danh mục em đã nhập để vẽ tạm!
                        lab_sd = float(target.get('sd')) if target and target.get('sd') else 1.0

                    # Ưu tiên lấy TEa và Mean từ Danh Mục, nếu thiếu thì tự gán mặc định
                    t_mean = float(target.get('mean')) if target and target.get('mean') else lab_mean
                    t_tea_perc = float(target.get('tea')) if target and target.get('tea') else 10.0

                    # Tính CV, Bias và Sigma
                    cv = abs(lab_sd / lab_mean * 100.0)
                    bias = abs((lab_mean - t_mean) / t_mean * 100.0) if t_mean else 0

                    norm_cv = (cv / t_tea_perc) * 100.0
                    norm_bias = (bias / t_tea_perc) * 100.0
                    sigma = (t_tea_perc - bias) / cv if cv > 0 else 0

                    # Đóng gói điểm lên biểu đồ
                    points.append({"label": f"{display_name} {level}", "x": norm_cv, "y": norm_bias, "sigma": sigma})

                    # Cập nhật Bảng tư vấn
                    rating, bg_color, advice = self._get_westgard_advice(sigma)
                    r = self.tbl_advisor.rowCount()
                    self.tbl_advisor.insertRow(r)
                    self.tbl_advisor.setItem(r, 0, QTableWidgetItem(display_name))
                    self.tbl_advisor.setItem(r, 1, QTableWidgetItem(level))

                    item_sigma = QTableWidgetItem(f"{sigma:.2f}σ")
                    item_sigma.setTextAlignment(Qt.AlignCenter)
                    item_sigma.setBackground(QColor(bg_color))
                    item_sigma.setForeground(Qt.black)
                    self.tbl_advisor.setItem(r, 2, item_sigma)
                    self.tbl_advisor.setItem(r, 3, QTableWidgetItem(rating))
                    self.tbl_advisor.setItem(r, 4, QTableWidgetItem(advice))

        if not points:
            QMessageBox.information(self, "Thông báo", "Chưa có bất kỳ dữ liệu chạy máy nào để vẽ biểu đồ.")
            return

        # VẼ KHUNG BIỂU ĐỒ
        self.fig.clear()
        ax = self.fig.add_subplot(111)

        x_range = np.linspace(0, 100, 400)
        y_6s, y_5s, y_4s, y_3s, y_2s = 100 - 6 * x_range, 100 - 5 * x_range, 100 - 4 * x_range, 100 - 3 * x_range, 100 - 2 * x_range

        ax.fill_between(x_range, 0, y_6s, where=(y_6s >= 0), color='#C8E6C9', alpha=0.6, label='World Class (>6σ)')
        ax.fill_between(x_range, y_6s, y_5s, where=(y_5s >= 0) & (y_5s > y_6s), color='#DCEDC8', alpha=0.6,
                        label='Excellent (5-6σ)')
        ax.fill_between(x_range, y_5s, y_4s, where=(y_4s >= 0) & (y_4s > y_5s), color='#FFF9C4', alpha=0.6,
                        label='Good (4-5σ)')
        ax.fill_between(x_range, y_4s, y_3s, where=(y_3s >= 0) & (y_3s > y_4s), color='#FFE0B2', alpha=0.6,
                        label='Marginal (3-4σ)')
        ax.fill_between(x_range, y_3s, y_2s, where=(y_2s >= 0) & (y_2s > y_3s), color='#FFCDD2', alpha=0.6,
                        label='Poor (<3σ)')

        for y_line in [y_6s, y_5s, y_4s, y_3s]:
            ax.plot(x_range, y_line, color='gray', linewidth=0.8, linestyle='--', alpha=0.5)

        for p in points:
            c = 'red' if p['sigma'] < 3 else ('#E65100' if p['sigma'] < 4 else 'black')
            ax.plot(p['x'], p['y'], marker='o', color=c, markeredgecolor='white', markersize=8)
            # Chỉ hiện tên nếu điểm nằm ở vùng nguy hiểm hoặc ít test
            if len(points) < 15 or p['sigma'] < 4:
                ax.text(p['x'] + 1, p['y'], p['label'], fontsize=8, fontweight='bold', alpha=0.9)

        ax.set_xlim(0, 60);
        ax.set_ylim(0, 120)
        ax.set_xlabel("Normalized Imprecision (CV / TEa) %")
        ax.set_ylabel("Normalized Inaccuracy (Bias / TEa) %")
        ax.set_title("Method Decision Chart (OPSpecs)", fontsize=10, fontweight='bold')
        ax.legend(fontsize='small', loc='upper right')
        ax.grid(True, linestyle=':', alpha=0.3)

        self.canvas.draw()