# -*- coding: utf-8 -*-
"""
app/features/iqc/iqc_monitoring_chart_tab.py
(FINAL STABLE - EXPERT UPGRADE)
- Tích hợp Bộ lọc Tên thông minh (Smart Converter).
- Quét dữ liệu bằng Alias (Từ khóa) để không bao giờ lọt dữ liệu.
"""
from __future__ import annotations
from typing import Optional, List, Dict, Tuple
import datetime as dt

# --- PYSIDE6 IMPORTS ---
from PySide6.QtCore import Qt, QDate
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QComboBox,
    QPushButton, QMessageBox, QLabel, QFrame, QGridLayout,
    QTabWidget, QDateEdit, QTextEdit, QGroupBox, QSplitter
)

from app.utils.qt_compat import fill_combo_from_list, get_combo_id, add_combo_item
from app.services.department_service import DepartmentService
from app.services.catalog_service import CatalogService
from app.services.iqc_service import IQCService

from app.utils.charts import basic_stats
from app.utils import analytics
from app.utils.validators import to_float_safe as _to_float

try:
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    import numpy as np
    import matplotlib.dates as mdates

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
    QComboBox, QDateEdit { background-color: #FFFFFF; border: 1px solid #D1D1D1; border-radius: 4px; padding: 4px 8px; min-height: 24px; }
    QPushButton { background-color: #FFFFFF; border: 1px solid #D1D1D1; border-radius: 4px; padding: 5px 16px; font-weight: 500; }
    QPushButton:hover { background-color: #F6F6F6; }
    QPushButton[class="primary"] { background-color: #0067C0; color: #FFFFFF; border: 1px solid #005FB8; }
    QPushButton[class="primary"]:hover { background-color: #1874D0; }
    QTabWidget::pane { border: 1px solid #E5E5E5; border-radius: 6px; background: white; }
    QTabBar::tab { background: #F3F3F3; padding: 6px 12px; border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 2px; }
    QTabBar::tab:selected { background: #FFFFFF; border-bottom: 2px solid #0067C0; color: #0067C0; font-weight: bold; }
    QGroupBox { font-weight: bold; border: 1px solid #D1D1D1; border-radius: 6px; margin-top: 10px; background: #FFF; }
    QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #0067C0; }
    QTextEdit { border: none; font-family: 'Consolas', monospace; font-size: 13px; line-height: 1.4; }
"""


class IQCMonitoringChartTab(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setStyleSheet(FLUENT_QSS)

        self.dept_service = DepartmentService()
        self.catalog_service = CatalogService()
        self.iqc_service = IQCService()
        self._lots_cache: Dict[str, List[Dict[str, str]]] = {'L1': [], 'L2': [], 'L3': []}

        self._build_ui()
        self._load_deps()
        self._on_dep_changed()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        filter_card = QFrame()
        filter_card.setProperty("class", "Card")
        lay_filter = QVBoxLayout(filter_card)
        lay_filter.setContentsMargins(12, 12, 12, 12)

        header_layout = QHBoxLayout()
        lbl_filter = QLabel("Bộ lọc & Phân tích")
        lbl_filter.setProperty("class", "SectionTitle")
        header_layout.addWidget(lbl_filter)

        self.b_analyze = QPushButton("Phân tích ngay")
        self.b_analyze.setProperty("class", "primary")
        self.b_analyze.setCursor(Qt.CursorShape.PointingHandCursor)
        header_layout.addStretch()
        header_layout.addWidget(self.b_analyze)
        lay_filter.addLayout(header_layout)

        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setHorizontalSpacing(12)

        self.cb_dep = QComboBox()
        self.cb_test = QComboBox()
        self.dt_from = QDateEdit(QDate.currentDate().addYears(-1))
        self.dt_from.setCalendarPopup(True)
        self.dt_from.setDisplayFormat("yyyy-MM-dd")
        self.dt_to = QDateEdit(QDate.currentDate())
        self.dt_to.setCalendarPopup(True)
        self.dt_to.setDisplayFormat("yyyy-MM-dd")

        grid.addWidget(QLabel("Phòng ban:"), 0, 0)
        grid.addWidget(self.cb_dep, 0, 1)
        grid.addWidget(QLabel("Xét nghiệm:"), 0, 2)
        grid.addWidget(self.cb_test, 0, 3)
        grid.addWidget(QLabel("Từ ngày:"), 0, 4)
        grid.addWidget(self.dt_from, 0, 5)
        grid.addWidget(QLabel("Đến ngày:"), 0, 6)
        grid.addWidget(self.dt_to, 0, 7)

        self.cb_lot_l1 = QComboBox()
        self.cb_lot_l2 = QComboBox()
        self.cb_lot_l3 = QComboBox()

        grid.addWidget(QLabel("Lô L1:"), 1, 0)
        grid.addWidget(self.cb_lot_l1, 1, 1)
        grid.addWidget(QLabel("Lô L2:"), 1, 2)
        grid.addWidget(self.cb_lot_l2, 1, 3)
        grid.addWidget(QLabel("Lô L3:"), 1, 4)
        grid.addWidget(self.cb_lot_l3, 1, 5, 1, 3)

        lay_filter.addLayout(grid)
        root.addWidget(filter_card)

        splitter = QSplitter(Qt.Orientation.Vertical)

        chart_card = QFrame()
        chart_card.setProperty("class", "Card")
        lay_chart = QVBoxLayout(chart_card)
        lay_chart.setContentsMargins(8, 8, 8, 8)

        self.tabs = QTabWidget()
        t1 = QWidget()
        l1 = QVBoxLayout(t1)
        if HAS_MPL:
            self.fig_cv = Figure(figsize=(6, 4), tight_layout=True, facecolor='white')
            self.canvas_cv = FigureCanvas(self.fig_cv)
            self.fig_bias = Figure(figsize=(6, 4), tight_layout=True, facecolor='white')
            self.canvas_bias = FigureCanvas(self.fig_bias)
            h_lay = QHBoxLayout()
            h_lay.addWidget(self.canvas_cv, 1)
            h_lay.addWidget(self.canvas_bias, 1)
            l1.addLayout(h_lay)
        else:
            l1.addWidget(QLabel("Thiếu thư viện matplotlib"))
        self.tabs.addTab(t1, "Biểu đồ CV% và Bias%")

        t2 = QWidget()
        l2 = QVBoxLayout(t2)
        if HAS_MPL:
            self.fig_sigma = Figure(figsize=(6, 4), tight_layout=True, facecolor='white')
            self.canvas_sigma = FigureCanvas(self.fig_sigma)
            l2.addWidget(self.canvas_sigma)
        self.tabs.addTab(t2, "Xu hướng Sigma (Trend)")

        t3 = QWidget()
        l3 = QVBoxLayout(t3)
        if HAS_MPL:
            self.fig_cum = Figure(figsize=(6, 4), tight_layout=True, facecolor='white')
            self.canvas_cum = FigureCanvas(self.fig_cum)
            l3.addWidget(self.canvas_cum)
        self.tabs.addTab(t3, "Trung bình Tích lũy (Drift Check)")

        lay_chart.addWidget(self.tabs)
        splitter.addWidget(chart_card)

        advice_group = QGroupBox("💡 GÓC CHUYÊN GIA: Đánh giá & Gợi ý biện pháp khắc phục")
        advice_layout = QVBoxLayout(advice_group)
        self.txt_advice = QTextEdit()
        self.txt_advice.setReadOnly(True)
        self.txt_advice.setPlaceholderText("Vui lòng chọn Lô và bấm 'Phân tích ngay' để nhận đánh giá chi tiết...")
        advice_layout.addWidget(self.txt_advice)

        splitter.addWidget(advice_group)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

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
        dep = self.cb_dep.currentText()

        # 1. LOAD LOT (Để lấy ID quét Catalog)
        for cb in [self.cb_lot_l1, self.cb_lot_l2, self.cb_lot_l3]: cb.clear()
        try:
            self._lots_cache = self.catalog_service.list_active_lots_by_level(dep, only_valid_expiry=False)
            for k, cb in zip(['L1', 'L2', 'L3'], [self.cb_lot_l1, self.cb_lot_l2, self.cb_lot_l3]):
                add_combo_item(cb, f"— Chọn Lô {k} —", None)
                for l in self._lots_cache.get(k, []): add_combo_item(cb, l["lot_no"], l["lot_no"])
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

    # 🌟 HÀM LẤY DỮ LIỆU ĐÃ NÂNG CẤP ĐỂ DÙNG ALIAS 🌟
    def _get_data_and_stats(self, dep, aliases, lot, level) -> Tuple[Dict, List, float, float]:
        if not aliases: return {}, [], 0.0, 0.0

        target_data = None
        for alias in aliases:
            target_data = self.catalog_service.get_target_by_lot(alias, level, lot)
            if target_data: break

        t_mean = _to_float(target_data.get("mean")) if target_data else None
        t_tea = _to_float(target_data.get("tea")) if target_data else None

        frm = self.dt_from.date().toString("yyyy-MM-dd")
        to = self.dt_to.date().toString("yyyy-MM-dd")

        history = []
        seen_ids = set()
        for alias in aliases:
            res = self.iqc_service.get_history(dep, frm, to, alias, lot, level, limit=5000, active_only=False)
            for r in res:
                if r['id'] not in seen_ids:
                    seen_ids.add(r['id'])
                    history.append(r)

        data_m = {}
        raw_pts = []

        for r in history:
            val, d_str = r.get('value_num'), r.get('run_date')
            if isinstance(val, str):
                try:
                    val = float(val.replace(',', '.'))
                except:
                    continue
            if val is None or not d_str: continue

            try:
                d_obj = dt.datetime.strptime(d_str, "%Y-%m-%d").date()
                raw_pts.append((d_obj, val))
            except:
                pass

            mk = d_str[:7]
            if mk not in data_m: data_m[mk] = []
            data_m[mk].append(val)

        stats_m = {}
        for m, vals in data_m.items():
            if len(vals) < 2: continue
            s = basic_stats(vals)
            mean, sd = s.get('mean'), s.get('sd')

            cv = analytics.safe_cv_percent(mean, sd)
            bias = analytics.calculate_bias_percent(mean, t_mean) if t_mean else 0
            sigma = (t_tea - abs(bias)) / cv if (t_tea and cv > 0) else 0

            stats_m[m] = {"cv": cv, "bias": bias, "sigma": sigma}

        return stats_m, raw_pts, t_mean, t_tea

    def _generate_advice(self, level, stats_m, t_tea):
        if not stats_m: return ""

        avg_cv = sum(s['cv'] for s in stats_m.values()) / len(stats_m)
        avg_bias = sum(s['bias'] for s in stats_m.values()) / len(stats_m)
        avg_sigma = sum(s['sigma'] for s in stats_m.values()) / len(stats_m)

        advice = f"► {level}: Sigma TB={avg_sigma:.1f}σ | CV={avg_cv:.1f}% | Bias={avg_bias:.1f}%\n"

        if avg_sigma < 3.0:
            advice += "   ⛔ [NGUY HIỂM] Sigma < 3. Hệ thống không đạt yêu cầu.\n" \
                      "      👉 HÀNH ĐỘNG: Dừng máy, kiểm tra lại Hóa chất, Calibrator, QC.\n"
        elif avg_sigma < 4.0:
            advice += "   ⚠️ [CẢNH BÁO] Sigma thấp (3-4). Hiệu năng kém.\n" \
                      "      👉 HÀNH ĐỘNG: Tăng tần suất QC (N=4), theo dõi chặt chẽ.\n"
        elif avg_sigma >= 6.0:
            advice += "   ✅ [XUẤT SẮC] Sigma > 6. Hệ thống hoạt động rất ổn định.\n"

        if t_tea:
            if avg_cv > (0.33 * t_tea):
                advice += "   🔧 [Lỗi Ngẫu nhiên] CV% cao bất thường.\n" \
                          "      👉 GỢI Ý: Bảo dưỡng kim hút, kiểm tra bọt khí, hệ thống rửa cuvet, điện áp.\n"
            if abs(avg_bias) > (0.5 * t_tea):
                advice += "   🎯 [Lỗi Hệ thống] Bias% (Độ lệch) cao.\n" \
                          "      👉 GỢI Ý: Thực hiện Hiệu chuẩn (Calibrate) lại, kiểm tra hạn sử dụng thuốc thử.\n"

        advice += "-" * 50 + "\n"
        return advice

    def _on_analyze(self):
        if not HAS_MPL: return
        dep = self.cb_dep.currentText()
        aliases = self.cb_test.currentData()
        test_disp = self.cb_test.currentText()
        l1, l2, l3 = get_combo_id(self.cb_lot_l1), get_combo_id(self.cb_lot_l2), get_combo_id(self.cb_lot_l3)

        if not (aliases and (l1 or l2 or l3)):
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng chọn Test và ít nhất 1 Lô QC.")
            return

        self.fig_cv.clear();
        self.fig_bias.clear();
        self.fig_sigma.clear();
        self.fig_cum.clear()
        ax_cv, ax_bias = self.fig_cv.add_subplot(111), self.fig_bias.add_subplot(111)
        ax_sig, ax_cum = self.fig_sigma.add_subplot(111), self.fig_cum.add_subplot(111)

        has_data = False
        advice_text = ""

        def plot_level(lot, lvl, mk, sty, col):
            if not lot: return
            stats, raw, tm, tea = self._get_data_and_stats(dep, aliases, lot, lvl)

            if stats:
                nonlocal has_data, advice_text
                has_data = True

                ms = sorted(stats.keys())
                cvs, biases, sigs = [stats[m]['cv'] for m in ms], [stats[m]['bias'] for m in ms], [stats[m]['sigma'] for
                                                                                                   m in ms]

                ax_cv.plot(ms, cvs, marker=mk, linestyle=sty, label=lvl, color=col)
                ax_bias.plot(ms, biases, marker=mk, linestyle=sty, label=lvl, color=col)
                ax_sig.plot(ms, sigs, marker=mk, linestyle=sty, label=lvl, color=col, linewidth=2)
                advice_text += self._generate_advice(lvl, stats, tea)

            if raw:
                raw.sort(key=lambda x: x[0])
                dates, vals = [x[0] for x in raw], [x[1] for x in raw]
                cum = [sum(vals[:i + 1]) / (i + 1) for i in range(len(vals))]
                ax_cum.plot(dates, cum, linestyle=sty, label=f"{lvl} Mean", color=col)
                if tm: ax_cum.axhline(tm, linestyle=':', color=col, alpha=0.5)

        plot_level(l1, "L1", 'o', '-', 'blue')
        plot_level(l2, "L2", 's', '--', 'green')
        plot_level(l3, "L3", '^', '-.', 'purple')

        if not has_data:
            self.txt_advice.setText("Không tìm thấy dữ liệu hoặc cần chạy QC ≥ 2 ngày/tháng để tính CV/Bias.")
            QMessageBox.information(self, "Thông báo", "Không tìm thấy dữ liệu phù hợp để thống kê theo tháng.")
            return

        self.txt_advice.setText(advice_text)

        for ax, tit, yl in [(ax_cv, "CV%", "CV (%)"), (ax_bias, "Bias%", "Bias (%)"), (ax_sig, "Sigma", "Sigma")]:
            ax.set_title(f"Theo dõi {tit} - {test_disp}", fontweight='bold')
            ax.set_ylabel(yl);
            ax.grid(True, linestyle=':', alpha=0.6);
            ax.legend();
            ax.tick_params(axis='x', rotation=30)

        ax_sig.axhspan(6, 12, color='green', alpha=0.1);
        ax_sig.axhspan(3, 6, color='orange', alpha=0.1);
        ax_sig.axhspan(0, 3, color='red', alpha=0.1)
        ax_sig.set_ylim(0, 10)

        ax_cum.set_title(f"Trung bình Tích lũy - {test_disp}", fontweight='bold');
        ax_cum.set_ylabel("Giá trị")
        ax_cum.xaxis.set_major_formatter(mdates.DateFormatter('%d/%m'))
        ax_cum.grid(True);
        ax_cum.legend();
        ax_cum.tick_params(axis='x', rotation=30)

        self.canvas_cv.draw();
        self.canvas_bias.draw();
        self.canvas_sigma.draw();
        self.canvas_cum.draw()