# -*- coding: utf-8 -*-
"""
app/features/iqc/iqc_youden_plot_tab.py
(FLUENT DESIGN - EXPERT UPGRADE - FIX ALIAS & MATH)
Tích hợp: Bộ lọc tên thông minh + Tính toán chuẩn Toán học Youden (Dùng Lab Mean/SD).
"""
from __future__ import annotations
from typing import Optional, List, Dict

# --- PYSIDE6 IMPORTS ---
from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QComboBox,
    QDateEdit, QPushButton, QLabel, QFrame, QGridLayout, QMessageBox
)

from app.utils.qt_compat import fill_combo_from_list, get_combo_id, add_combo_item

# Services
from app.services.department_service import DepartmentService
from app.services.catalog_service import CatalogService
from app.services.iqc_service import IQCService

# Matplotlib
try:
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    import numpy as np
    import matplotlib.patches as patches

    HAS_MPL = True
except ImportError:
    HAS_MPL = False
    FigureCanvas = QWidget
    Figure = lambda *args, **kwargs: None
    np = None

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
"""


class IQCYoudenPlotTab(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(FLUENT_QSS)

        self.dept_service = DepartmentService()
        self.catalog_service = CatalogService()
        self.iqc_service = IQCService()

        self._lots_cache: Dict[str, List[Dict[str, str]]] = {'L1': [], 'L2': [], 'L3': []}

        if HAS_MPL:
            self.fig_12 = Figure(figsize=(4, 4), tight_layout=True, facecolor='white')
            self.fig_13 = Figure(figsize=(4, 4), tight_layout=True, facecolor='white')
            self.fig_23 = Figure(figsize=(4, 4), tight_layout=True, facecolor='white')
        else:
            self.fig_12 = self.fig_13 = self.fig_23 = None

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

        lbl_title = QLabel("Bộ lọc dữ liệu & Phân tích")
        lbl_title.setProperty("class", "SectionTitle")
        lay_filter.addWidget(lbl_title)

        grid = QGridLayout()
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(16)

        self.cb_dep = QComboBox()
        self.dt_from = QDateEdit()
        self.dt_from.setCalendarPopup(True)
        self.dt_from.setDisplayFormat("yyyy-MM-dd")
        self.dt_from.setDate(QDate.currentDate().addMonths(-3))
        self.dt_to = QDateEdit()
        self.dt_to.setCalendarPopup(True)
        self.dt_to.setDisplayFormat("yyyy-MM-dd")
        self.dt_to.setDate(QDate.currentDate())

        grid.addWidget(QLabel("Phòng ban:"), 0, 0)
        grid.addWidget(self.cb_dep, 0, 1)
        grid.addWidget(QLabel("Từ ngày:"), 0, 2)
        grid.addWidget(self.dt_from, 0, 3)
        grid.addWidget(QLabel("Đến ngày:"), 0, 4)
        grid.addWidget(self.dt_to, 0, 5)

        self.cb_test = QComboBox()
        self.cb_lot_l1 = QComboBox()
        self.cb_lot_l2 = QComboBox()
        self.cb_lot_l3 = QComboBox()

        grid.addWidget(QLabel("Mã xét nghiệm:"), 1, 0)
        grid.addWidget(self.cb_test, 1, 1)
        grid.addWidget(QLabel("Lô QC L1:"), 1, 2)
        grid.addWidget(self.cb_lot_l1, 1, 3)
        grid.addWidget(QLabel("Lô QC L2:"), 1, 4)
        grid.addWidget(self.cb_lot_l2, 1, 5)

        grid.addWidget(QLabel("Lô QC L3:"), 2, 2)
        grid.addWidget(self.cb_lot_l3, 2, 3)

        self.b_analyze = QPushButton("Vẽ Biểu đồ Youden (Chuyên sâu)")
        self.b_analyze.setProperty("class", "primary")
        self.b_analyze.setCursor(Qt.CursorShape.PointingHandCursor)
        self.b_analyze.setMinimumHeight(32)
        grid.addWidget(self.b_analyze, 2, 4, 1, 2)

        lay_filter.addLayout(grid)
        root.addWidget(filter_card)

        plot_card = QFrame()
        plot_card.setProperty("class", "Card")
        plot_layout_main = QVBoxLayout(plot_card)

        lbl_plot_title = QLabel("Kết quả Phân tích Tương quan & Phân loại Lỗi")
        lbl_plot_title.setProperty("class", "SectionTitle")
        plot_layout_main.addWidget(lbl_plot_title)

        h_plots = QHBoxLayout()
        if HAS_MPL:
            self.canvas_12 = FigureCanvas(self.fig_12)
            self.canvas_13 = FigureCanvas(self.fig_13)
            self.canvas_23 = FigureCanvas(self.fig_23)
            h_plots.addWidget(self.canvas_12, 1)
            h_plots.addWidget(self.canvas_13, 1)
            h_plots.addWidget(self.canvas_23, 1)
        else:
            lbl_err = QLabel("Thiếu thư viện 'matplotlib'.")
            lbl_err.setAlignment(Qt.AlignmentFlag.AlignCenter)
            h_plots.addWidget(lbl_err)

        plot_layout_main.addLayout(h_plots)
        root.addWidget(plot_card, 1)

        self.cb_dep.currentIndexChanged.connect(self._on_dep_changed)
        self.b_analyze.clicked.connect(self._on_analyze)

    def _load_deps(self):
        try:
            deps = self.dept_service.list_departments(active_only=True)
            fill_combo_from_list(self.cb_dep, [{"id": d.name, "name": d.name} for d in deps], text_key="name",
                                 id_key="id")
        except:
            pass

    def _on_dep_changed(self):
        dep_name = self.cb_dep.currentText()

        # 1. LOAD LOT
        for cb in [self.cb_lot_l1, self.cb_lot_l2, self.cb_lot_l3]: cb.clear()
        try:
            self._lots_cache = self.catalog_service.list_active_lots_by_level(dep_name)
            for cb, lvl in zip([self.cb_lot_l1, self.cb_lot_l2, self.cb_lot_l3], ['L1', 'L2', 'L3']):
                add_combo_item(cb, f"— Chọn Lô {lvl} —", None)
                for l in self._lots_cache.get(lvl, []):
                    add_combo_item(cb, l["lot_no"], l["lot_no"])
        except:
            pass

        # 2. 🌟 BỘ CHUYỂN ĐỔI THÔNG MINH CHO XÉT NGHIỆM 🌟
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

        # Vét máng lịch sử
        lot_texts = []
        for cb in [self.cb_lot_l1, self.cb_lot_l2, self.cb_lot_l3]:
            for i in range(1, cb.count()): lot_texts.append(cb.itemText(i))

        for lot in set(lot_texts):
            try:
                for r in self.iqc_service.get_history(lot_no=lot, limit=300):
                    tc = str(r.get('test_code') or "").strip()
                    if tc:
                        disp = get_display_name(tc, "")
                        if disp not in found_tests: found_tests[disp] = set()
                        found_tests[disp].add(tc.lower())
            except:
                pass

        for disp in sorted(list(found_tests.keys())):
            self.cb_test.addItem(disp, userData=list(found_tests[disp]))
        self.cb_test.blockSignals(False)

    # 🌟 HÀM LẤY DỮ LIỆU ĐÃ ĐƯỢC NÂNG CẤP ĐỂ TÌM THEO ALIAS 🌟
    def _get_data_by_alias(self, dep, aliases, lot, level, frm, to) -> Dict[str, float]:
        data_by_date = {}
        if not aliases: return data_by_date

        history = []
        seen_ids = set()
        for alias in aliases:
            res = self.iqc_service.get_history(department=dep, run_date_from=frm, run_date_to=to, test_code=alias,
                                               level=level, lot_no=lot, limit=5000, active_only=True)
            for r in res:
                if r['id'] not in seen_ids:
                    seen_ids.add(r['id'])
                    history.append(r)

        for r in history:
            val, date = r.get('value_num'), r.get('run_date')
            if val is not None and date:
                data_by_date[date] = float(val)
        return data_by_date

    # --- ADVANCED PLOTTING LOGIC (ĐÃ FIX TOÁN HỌC) ---
    def _plot_youden(self, fig, canvas, x_vals, y_vals, title):
        fig.clear()
        ax = fig.add_subplot(111)

        N = len(x_vals)
        if N < 2:
            ax.text(0.5, 0.5, "Cần ít nhất 2 ngày chung\nđể tính SD", ha='center', va='center')
            canvas.draw()
            return

        # 🌟 FIX TOÁN HỌC: Dùng Lab Mean & Lab SD thực tế để tính SDI (Z-Score)
        mx, sx = np.mean(x_vals), np.std(x_vals, ddof=1)
        my, sy = np.mean(y_vals), np.std(y_vals, ddof=1)

        if sx == 0 or sy == 0:
            ax.text(0.5, 0.5, "SD = 0 (Không thể vẽ)", ha='center', va='center')
            canvas.draw()
            return

        z_x = np.array([(v - mx) / sx for v in x_vals])
        z_y = np.array([(v - my) / sy for v in y_vals])

        dist_center = np.sqrt(z_x ** 2 + z_y ** 2)
        dist_diag = np.abs(z_x - z_y) / np.sqrt(2)

        THRESHOLD_SYS = 0.8
        is_systematic = dist_diag <= THRESHOLD_SYS
        is_random = ~is_systematic

        perc_sys = (np.sum(is_systematic) / N) * 100
        perc_rnd = 100 - perc_sys
        avg_dist = np.mean(dist_center)

        circle_2sd = patches.Circle((0, 0), 2, fill=False, edgecolor='#2E7D32', linestyle='--', linewidth=1.5,
                                    label='2SD')
        ax.add_patch(circle_2sd)
        circle_3sd = patches.Circle((0, 0), 3, fill=False, edgecolor='#C62828', linestyle='-', linewidth=1.5,
                                    label='3SD')
        ax.add_patch(circle_3sd)

        diag_range = np.linspace(-5, 5, 100)
        offset = THRESHOLD_SYS * 1.414
        ax.fill_between(diag_range, diag_range - offset, diag_range + offset, color='#FFF3E0', alpha=0.5,
                        label='Lỗi Hệ thống')
        ax.plot(diag_range, diag_range, color='gray', linestyle=':', alpha=0.5)

        colors = []
        for i in range(N):
            d = dist_center[i]
            if d > 3.0:
                colors.append('#D32F2F')
            elif d > 2.0:
                if is_systematic[i]:
                    colors.append('#EF6C00')
                else:
                    colors.append('#9C27B0')
            else:
                colors.append('#388E3C')

        ax.scatter(z_x, z_y, c=colors, s=45, alpha=0.8, edgecolors='white', zorder=5)

        stats_msg = f"N = {N}\nSys Error: {perc_sys:.1f}%\nRnd Error: {perc_rnd:.1f}%\nAvg Dist: {avg_dist:.2f}σ"
        props = dict(boxstyle='round', facecolor='white', alpha=0.9, edgecolor='#BDBDBD')
        ax.text(0.05, 0.95, stats_msg, transform=ax.transAxes, fontsize=8, verticalalignment='top', bbox=props,
                zorder=6)

        ax.axhline(0, color='gray', linestyle='-', linewidth=0.8, alpha=0.3)
        ax.axvline(0, color='gray', linestyle='-', linewidth=0.8, alpha=0.3)

        limit = 4.5
        ax.set_xlim(-limit, limit)
        ax.set_ylim(-limit, limit)
        ax.set_aspect('equal', adjustable='box')

        ax.set_xlabel("Mức X (Z-Score)", fontsize=9)
        ax.set_ylabel("Mức Y (Z-Score)", fontsize=9)
        ax.set_title(title, fontsize=10, fontweight='bold')
        ax.legend(loc='lower right', fontsize=7, framealpha=0.8)

        canvas.draw()

    def _on_analyze(self):
        if not HAS_MPL:
            QMessageBox.warning(self, "Lỗi", "Thiếu thư viện matplotlib.")
            return

        dep = self.cb_dep.currentText()
        frm, to = self.dt_from.date().toString("yyyy-MM-dd"), self.dt_to.date().toString("yyyy-MM-dd")

        aliases = self.cb_test.currentData()
        l1, l2, l3 = get_combo_id(self.cb_lot_l1), get_combo_id(self.cb_lot_l2), get_combo_id(self.cb_lot_l3)

        if not (aliases and l1 and (l2 or l3)):
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng chọn Xét nghiệm, Lô L1 và ít nhất Lô L2 hoặc L3.")
            return

        if HAS_MPL:
            for fig, cv in zip([self.fig_12, self.fig_13, self.fig_23],
                               [self.canvas_12, self.canvas_13, self.canvas_23]):
                fig.clear()
                cv.draw()

        d1 = self._get_data_by_alias(dep, aliases, l1, "L1", frm, to)

        def process_pair(la, lb, da, db, fig, cv, title):
            common_dates = sorted(list(set(da.keys()) & set(db.keys())))
            if len(common_dates) >= 2:
                xa, yb = [da[d] for d in common_dates], [db[d] for d in common_dates]
                self._plot_youden(fig, cv, xa, yb, title)
            else:
                self._draw_empty_msg(fig, cv, "Không đủ dữ liệu chung\n(Cần ≥ 2 ngày)")

        if l2:
            d2 = self._get_data_by_alias(dep, aliases, l2, "L2", frm, to)
            process_pair(l1, l2, d1, d2, self.fig_12, self.canvas_12, "L1 vs L2")

        if l3:
            d3 = self._get_data_by_alias(dep, aliases, l3, "L3", frm, to)
            process_pair(l1, l3, d1, d3, self.fig_13, self.canvas_13, "L1 vs L3")

        if l2 and l3:
            process_pair(l2, l3, d2, d3, self.fig_23, self.canvas_23, "L2 vs L3")

    def _draw_empty_msg(self, fig, canvas, msg):
        fig.clear()
        ax = fig.add_subplot(111)
        ax.text(0.5, 0.5, msg, ha='center', va='center', fontsize=9, color='gray')
        ax.set_axis_off()
        canvas.draw()