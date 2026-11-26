# -*- coding: utf-8 -*-
"""
/iqc/iqc_chart_page.py
Tích hợp: Alias Scanning (Quét cả tên dài và mã ngắn), Color Bands, Auto-SDI.
[CẬP NHẬT]:
- Thêm logic tự động "Bốc thuốc" (Gợi ý hành động) dựa trên Sigma và Bias.
- Tích hợp bảo mật tước quyền Xuất Excel đối với tài khoản VIEWER.
"""

from __future__ import annotations
import datetime as dt
import numpy as np
import pandas as pd

from PySide6.QtCore import Qt, QDate, QThread, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidgetItem, QSplitter, QFileDialog, QApplication
)

from qfluentwidgets import (
    CardWidget, PrimaryPushButton, PushButton, ComboBox,
    TableWidget, CalendarPicker, FluentIcon as FIF, BodyLabel,
    SubtitleLabel, InfoBar, IndeterminateProgressBar
)

import matplotlib

matplotlib.use('QtAgg')
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure

from app.services.department_service import DepartmentService
from app.services.catalog_service import CatalogService
from app.services.iqc_service import IQCService
from app.services.iqc_rule_service import IQCRuleService
from app.utils.validators import to_float_safe as _to_float


def _map_semi_text_to_y(text: str) -> float:
    t = str(text).lower().strip()
    mapping = {
        'neg': 0.0, 'negative': 0.0, 'âm tính': 0.0, '-': 0.0, 'norm': 0.0, '0': 0.0,
        'trace': 1.0, 'tr': 1.0, 'vết': 1.0, '+-': 1.0, '±': 1.0, '0.15': 1.0,
        '1+': 2.0, '+1': 2.0, 'pos': 2.0, 'dương': 2.0,
        '2+': 3.0, '+2': 3.0,
        '3+': 4.0, '+4': 4.0,
        '4+': 5.0, '+5': 5.0,
        '5+': 6.0, '+5': 6.0
    }
    for k, v in mapping.items():
        if t == k: return v
    try:
        return float(t)
    except:
        return 0.0


SEMI_DISPLAY_MAP = {0.0: "Neg", 1.0: "Trace", 2.0: "1+", 3.0: "2+", 4.0: "3+", 5.0: "4+", 6.0: "5+"}


# ============================================================================
# WORKER THREAD: QUÉT TẤT CẢ TÊN GỌI CỦA XÉT NGHIỆM (ALIAS SCANNING)
# ============================================================================
class ChartDataWorker(QThread):
    data_ready = Signal(dict, list)
    error_occurred = Signal(str)

    def __init__(self, service_pack: dict, params: dict):
        super().__init__()
        self.iqc = service_pack['iqc']
        self.catalog = service_pack['catalog']
        self.rule = service_pack['rule']
        self.params = params

    def run(self):
        try:
            dep = self.params['dep']
            aliases = self.params['aliases']
            f_d = self.params['f_d']
            t_d = self.params['t_d']
            lots = self.params['lots']

            # Dọn dẹp mảng aliases: Cắt khoảng trắng và viết hoa để so sánh tuyệt đối an toàn
            clean_aliases = [str(a).strip().upper() for a in aliases if a]

            sample = []
            for alias in clean_aliases:
                sample = self.iqc.get_history(department=dep, test_code=alias, limit=1)
                if sample: break

            run_type = (sample[0].get("run_type", "quant") or "quant").lower() if sample else "quant"
            is_quant = (run_type == "quant")

            levels_data = {}
            all_dates = set()

            for level_str, lot, color in lots:
                if self.isInterruptionRequested(): return
                if not lot: continue

                # 🌟 CHIẾN THUẬT MỚI: Lấy toàn bộ dữ liệu của LOT này trong ngày đó
                # Không bắt SQL lọc test_code nữa để tránh lỗi dấu cách tàng hình
                raw_history = self.iqc.get_history(
                    department=dep, run_date_from=f_d, run_date_to=t_d,
                    level=level_str, lot_no=lot,
                    limit=5000, sort_order="ASC", active_only=True
                )

                history = []
                seen_ids = set()

                # 🌟 BỘ LỌC PYTHON BỌC THÉP 🌟
                for r in raw_history:
                    # Cắt sạch khoảng trắng thừa và viết hoa dữ liệu từ máy trả về
                    db_tc = str(r.get('test_code') or "").strip().upper()

                    if db_tc in clean_aliases and r['id'] not in seen_ids:
                        seen_ids.add(r['id'])
                        history.append(r)

                history.sort(key=lambda x: (x.get('run_date', ''), x.get('run_time', '')))

                valid_rows = []
                raw_values = []
                temp_records = []

                for r in history:
                    if self.isInterruptionRequested(): return
                    val = _to_float(r.get('value_num'))
                    if val is not None:
                        temp_records.append((r, val))
                        raw_values.append(val)

                if not temp_records: continue

                # Tìm Target
                tgt = {}
                for alias in aliases:
                    tgt_temp = self.catalog.get_target_by_lot(alias, level_str, lot)
                    if tgt_temp:
                        tgt = tgt_temp
                        break

                t_mean = _to_float(tgt.get('mean'))
                t_sd = _to_float(tgt.get('sd'))
                t_tea = _to_float(tgt.get('tea'))

                # Tự động tính Mean và SD nếu Catalog bị trống
                if is_quant and (t_mean is None or not t_sd):
                    if len(raw_values) >= 2:
                        t_mean = float(np.mean(raw_values))
                        t_sd = float(np.std(raw_values, ddof=1))
                    elif len(raw_values) == 1:
                        t_mean = raw_values[0]
                        t_sd = 1.0  # Tránh chia cho 0

                # Xử lý và vẽ đồ thị
                for r, val in temp_records:
                    z_val = _to_float(r.get('sdi', r.get('z_score')))
                    violation = r.get('violation_rule')

                    # Tự nội suy Z-score
                    if z_val is None and is_quant and t_mean is not None and t_sd:
                        z_val = (val - t_mean) / t_sd

                    try:
                        d_str = r['run_time'].split(" ")[0]
                        r['_date_str'] = d_str
                        r['_plot_z'] = z_val
                        r['_violation'] = violation
                        r['_plot_val'] = val
                        valid_rows.append(r)
                        all_dates.add(d_str)
                    except:
                        pass

                if not is_quant:
                    t_txt = tgt.get('reference_range') or ""
                    t_mean = _map_semi_text_to_y(t_txt) if run_type == 'semi' else (
                        1.0 if 'POS' in t_txt.upper() else 0.0)

                stats = {
                    "N": len(raw_values),
                    "Mean": np.mean(raw_values) if raw_values else 0,
                    "SD": np.std(raw_values, ddof=1) if len(raw_values) > 1 else 0,
                    "Target": t_mean,
                    "TargetSD": t_sd,
                    "TEa": t_tea
                }
                stats["CV"] = (stats["SD"] / stats["Mean"]) * 100 if stats["Mean"] else 0

                stats["Sigma"] = 0
                if t_tea and stats["CV"] > 0 and t_mean:
                    bias = abs(stats["Mean"] - t_mean)
                    stats["Sigma"] = (t_tea - (bias / t_mean) * 100) / stats["CV"]

                levels_data[level_str] = {
                    "rows": valid_rows,
                    "target": {"mean": t_mean, "sd": t_sd},
                    "lot": lot,
                    "color": color,
                    "stats": stats,
                    "run_type": run_type
                }

            if not self.isInterruptionRequested():
                self.data_ready.emit(levels_data, sorted(list(all_dates)))

        except Exception as e:
            if not self.isInterruptionRequested():
                self.error_occurred.emit(str(e))


# ============================================================================
# CHART WIDGET
# ============================================================================
class LJChartWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)

        self.fig = Figure(figsize=(8, 6), tight_layout=True)
        self.canvas = FigureCanvas(self.fig)
        self.toolbar = NavigationToolbar(self.canvas, self)
        self.toolbar.hide()

        self.layout.addWidget(self.canvas)
        self.canvas.mpl_connect('button_press_event', self._on_plot_clicked)
        self._click_callback = None
        self._current_data_map = {}

        matplotlib.rcParams['font.family'] = 'Segoe UI'
        matplotlib.rcParams['font.size'] = 9

    def set_callback(self, func):
        self._click_callback = func

    def _on_plot_clicked(self, event):
        if event.button == 3 and self._click_callback and event.xdata is not None:
            idx = int(round(event.xdata))
            found_rec = None
            for key, rec in self._current_data_map.items():
                if key[0] == idx:
                    found_rec = rec
                    break
            if found_rec: self._click_callback(found_rec)

    def plot(self, levels_data: dict, master_dates: list):
        self.fig.clear()
        self._current_data_map = {}
        ax = self.fig.add_subplot(111)

        if not levels_data or not master_dates:
            ax.text(0.5, 0.5, "Chưa có dữ liệu QC trong khoảng thời gian này",
                    horizontalalignment='center', verticalalignment='center',
                    transform=ax.transAxes, color='#888888', fontsize=12)
            ax.set_xticks([])
            ax.set_yticks([])
            self.canvas.draw()
            return

        x_indices = range(len(master_dates))
        first_lvl = next(iter(levels_data.values()))
        run_type = first_lvl.get('run_type', 'quant')

        if run_type == "quant":
            ax.axhspan(-1, 1, color='green', alpha=0.08, zorder=0)
            ax.axhspan(1, 2, color='#FFD700', alpha=0.08, zorder=0)
            ax.axhspan(-2, -1, color='#FFD700', alpha=0.08, zorder=0)
            ax.axhspan(2, 4.5, color='#FFCDD2', alpha=0.08, zorder=0)
            ax.axhspan(-4.5, -2, color='#FFCDD2', alpha=0.08, zorder=0)

            ax.axhline(0, color='green', linestyle='-', linewidth=1.5, zorder=1, label='Mean')

            colors = {1: '#FFD700', 2: 'orange', 3: 'red'}
            for i in [1, 2, 3]:
                c = colors[i]
                ls = '--' if i < 3 else '-'
                ax.axhline(i, color=c, linestyle=ls, linewidth=1, alpha=0.6, zorder=1)
                ax.axhline(-i, color=c, linestyle=ls, linewidth=1, alpha=0.6, zorder=1)

                ax.text(1.01, i, f"+{i}SD", transform=ax.get_yaxis_transform(), color=c, fontsize=8,
                        verticalalignment='center', fontweight='bold')
                ax.text(1.01, -i, f"-{i}SD", transform=ax.get_yaxis_transform(), color=c, fontsize=8,
                        verticalalignment='center', fontweight='bold')

            ax.set_ylabel("Chỉ số SDI (Z-Score)", fontweight='bold')
            ax.set_ylim(-4.5, 4.5)
        elif run_type == "semi":
            ax.set_yticks(list(SEMI_DISPLAY_MAP.keys()))
            ax.set_yticklabels(list(SEMI_DISPLAY_MAP.values()), fontsize=8)
            ax.grid(True, axis='y', linestyle='--', alpha=0.3)
            ax.set_ylabel("Mức độ (Semi-Quant)", fontweight='bold')
        else:
            ax.set_yticks([0, 1])
            ax.set_yticklabels(["Âm (0)", "Dương (1)"])
            ax.set_ylabel("Kết quả Định tính", fontweight='bold')

        for lvl_key, data in levels_data.items():
            rows = data['rows']
            color = data['color']
            lot_no = data['lot']

            date_rec_map = {r['_date_str']: r for r in rows}
            plot_vals = []

            for i, d_str in enumerate(master_dates):
                rec = date_rec_map.get(d_str)
                if rec:
                    self._current_data_map[(i, lvl_key)] = rec
                    val = rec.get('_plot_z') if run_type == "quant" else rec.get('_plot_val')
                    plot_vals.append(val)

                    vio = rec.get('_violation')
                    if vio and vio != "OK" and run_type == "quant":
                        ax.annotate(
                            vio.replace('_', '-'), (i, val),
                            textcoords="offset points", xytext=(0, 12),
                            ha='center', fontsize=8, fontweight='bold', color='#C50F1F',
                            bbox=dict(boxstyle='round,pad=0.2', fc='white', alpha=0.8, ec=color)
                        )
                else:
                    plot_vals.append(None)

            ax.plot(x_indices, plot_vals, marker='o', markersize=5, linestyle='-',
                    color=color, label=f"{lvl_key} (Lot: {lot_no})", alpha=0.8, linewidth=1.5, zorder=2)

            if run_type == "quant":
                for idx, v in enumerate(plot_vals):
                    if v is not None and abs(v) > 3:
                        ax.plot(idx, v, marker='o', color='#C50F1F', markersize=7, markeredgecolor='white', zorder=3)

        ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.15), ncol=3, frameon=False, fontsize=9)
        ax.grid(True, axis='x', linestyle=':', alpha=0.4, zorder=0)

        if master_dates:
            step = max(1, len(master_dates) // 12)
            ax.set_xticks(x_indices[::step])
            display_labels = []
            for d in master_dates[::step]:
                try:
                    display_labels.append(dt.datetime.strptime(d, "%Y-%m-%d").strftime("%d/%m"))
                except:
                    display_labels.append(d)
            ax.set_xticklabels(display_labels, rotation=30, fontsize=8)

        self.fig.tight_layout()
        self.canvas.draw()


# ============================================================================
# MAIN PAGE: IQCChartPage
# ============================================================================
class IQCChartPage(QWidget):
    def __init__(self, *args, **kwargs):
        # 🌟 BẢO MẬT VIEWER: TÌM KIẾM QUYỀN TRUY CẬP 🌟
        parent = args[0] if args and isinstance(args[0], QWidget) else kwargs.get('parent')
        super().__init__(parent)

        self.role = "USER"
        all_vals = [str(a).upper() for a in args] + [str(v).upper() for v in kwargs.values()]
        for val in all_vals:
            if val in ["VIEWER", "ADMIN", "SUPERADMIN", "QA", "TRUONG_KHOA"]:
                self.role = val
                break

        if parent and hasattr(parent, 'role') and parent.role:
            self.role = str(parent.role).upper()

        self.is_viewer = (self.role == "VIEWER")
        # ===============================================

        self.iqc_service = IQCService()
        self.catalog_service = CatalogService()
        self.dept_service = DepartmentService()
        self.rule_service = IQCRuleService()

        self.worker = None
        self._current_stats_data = []
        self._loading = False

        self._init_ui()
        self._load_departments()

        app_instance = QApplication.instance()
        if app_instance:
            app_instance.aboutToQuit.connect(self._safe_shutdown_worker)

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        filter_card = CardWidget(self)
        fl = QHBoxLayout(filter_card)
        fl.setContentsMargins(15, 15, 15, 15)
        fl.setSpacing(15)

        self.cb_dep = ComboBox()
        self.cb_test = ComboBox()

        self.ed_from = CalendarPicker()
        self.ed_from.setDateFormat(Qt.ISODate)
        self.ed_from.setDate(QDate.currentDate().addMonths(-1))

        self.ed_to = CalendarPicker()
        self.ed_to.setDateFormat(Qt.ISODate)
        self.ed_to.setDate(QDate.currentDate())

        self.btn_draw = PrimaryPushButton(FIF.CHEVRON_RIGHT, "Vẽ Biểu Đồ")
        self.btn_draw.clicked.connect(self._start_drawing)

        self.btn_export = PushButton(FIF.SAVE, "Xuất Excel")
        self.btn_export.clicked.connect(self._export_excel)

        # 🌟 KHÓA NÚT XUẤT EXCEL NẾU LÀ VIEWER 🌟
        if self.is_viewer:
            self.btn_export.setVisible(False)

        def add_field(label, widget):
            v = QVBoxLayout()
            v.setSpacing(5)
            v.addWidget(BodyLabel(label))
            v.addWidget(widget)
            fl.addLayout(v)

        add_field("1. Khoa:", self.cb_dep)

        v_lots = QVBoxLayout()
        v_lots.setSpacing(5)
        v_lots.addWidget(BodyLabel("2. Chọn LOT:"))
        h_lots = QHBoxLayout()
        self.cb_l1 = ComboBox()
        self.cb_l2 = ComboBox()
        self.cb_l3 = ComboBox()

        self.cb_l1.currentIndexChanged.connect(self._on_lot_changed)
        self.cb_l2.currentIndexChanged.connect(self._on_lot_changed)
        self.cb_l3.currentIndexChanged.connect(self._on_lot_changed)

        h_lots.addWidget(self.cb_l1)
        h_lots.addWidget(self.cb_l2)
        h_lots.addWidget(self.cb_l3)
        v_lots.addLayout(h_lots)
        fl.addLayout(v_lots)

        add_field("3. Xét nghiệm:", self.cb_test)
        add_field("Từ ngày:", self.ed_from)
        add_field("Đến ngày:", self.ed_to)

        fl.addStretch(1)
        v_btns = QVBoxLayout()
        v_btns.addStretch(1)
        v_btns.addWidget(self.btn_draw)
        v_btns.addWidget(self.btn_export)
        fl.addLayout(v_btns)

        layout.addWidget(filter_card)

        self.progress = IndeterminateProgressBar(self)
        self.progress.hide()
        layout.addWidget(self.progress)

        splitter = QSplitter(Qt.Vertical)
        self.chart_view = LJChartWidget()
        self.chart_view.set_callback(self._on_point_clicked)
        chart_container = CardWidget()
        cl = QVBoxLayout(chart_container)
        cl.addWidget(self.chart_view)
        splitter.addWidget(chart_container)

        self.tbl_stats = TableWidget()
        self.tbl_stats.setColumnCount(10)
        self.tbl_stats.setHorizontalHeaderLabels(
            ["Level", "Lot", "N", "Mean", "SD", "CV%", "Target", "Sigma", "Đánh giá", "Hành động"])
        self.tbl_stats.verticalHeader().hide()
        self.tbl_stats.setBorderVisible(True)

        stats_container = CardWidget()
        sl = QVBoxLayout(stats_container)
        sl.addWidget(SubtitleLabel("Bảng Thống kê", self))
        sl.addWidget(self.tbl_stats)
        splitter.addWidget(stats_container)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter)

        self.cb_dep.currentIndexChanged.connect(self._on_dep_changed)

    def _load_departments(self):
        self._loading = True
        self.cb_dep.clear()
        deps = self.dept_service.list_departments(active_only=True)
        for d in deps:
            self.cb_dep.addItem(d.name, userData=d.id)
        self._loading = False
        self._on_dep_changed()

    def _on_dep_changed(self):
        if self._loading: return
        dep = self.cb_dep.currentText()
        if not dep: return

        self._loading = True
        self.cb_test.clear()
        for cb in [self.cb_l1, self.cb_l2, self.cb_l3]: cb.clear()

        lots_data = self.catalog_service.list_active_lots_by_level(dep)

        for k, cb in zip(['L1', 'L2', 'L3'], [self.cb_l1, self.cb_l2, self.cb_l3]):
            cb.addItem("", None)
            for l in lots_data.get(k, []):
                cb.addItem(l['lot_no'], userData=l.get('id'))
            if cb.count() > 1: cb.setCurrentIndex(1)

        self._loading = False
        self._on_lot_changed()

    def _on_lot_changed(self):
        if self._loading: return

        lot_texts = [cb.currentText() for cb in [self.cb_l1, self.cb_l2, self.cb_l3] if cb.currentText()]
        lot_ids = [cb.currentData() for cb in [self.cb_l1, self.cb_l2, self.cb_l3] if cb.currentData()]

        if not lot_texts:
            self.cb_test.clear()
            return

        self._loading = True
        current_test = self.cb_test.currentText()
        self.cb_test.clear()

        found_tests = {}

        # --- 🌟 BỘ CHUYỂN ĐỔI THÔNG MINH 🌟 ---
        def get_display_name(code_str, name_str):
            combined = f"{code_str} {name_str}".upper()

            # Từ điển cứu hộ các tên dài quen thuộc
            rescue_map = {
                "ALT": ["ALT", "GPT"],
                "AST": ["AST", "GOT"],
                "GGT": ["GGT", "GAMA GLUTAMYL"],
                "AU": ["ACID URIC", "URIC", "UA", "AU"],
                "ALB": ["ALBUMIN", "ALB"],
                "CHO": ["CHOLESTEROL TOÀN PHẦN", "CHOLESTEROL", "CHO"],
                "CRE": ["CREATININ", "CREA", "CRE"],
                "GLU": ["GLUCOSE", "GLU"],
                "HDL": ["HDL-C", "HDL"],
                "LDL": ["LDL-C", "LDL"],
                "PRO": ["PROTEIN", "PRO"],
                "TRI": ["TRIGLYCERID", "TRI"],
                "UREA": ["UREA", "URE", "URÊ", "URÊA"],
                "FE": ["SẮT", "FE", "IRON"],
                "CA": ["CALCI", "CANXI", "CA"]
            }

            for short_code, keywords in rescue_map.items():
                if any(kw in combined for kw in keywords):
                    return short_code

            cands = [x.strip() for x in [code_str, name_str] if x and x.strip()]
            if not cands: return "UNKNOWN"
            return min(cands, key=len)
            # ----------------------------------------------------------------------

        # 1. Quét từ Danh mục (Catalog)
        for lid in lot_ids:
            details = self.catalog_service.get_details_by_lot(lid)
            for d in details:
                t_code = str(d.get('test_code') or "").strip()
                t_name = str(d.get('test_name') or "").strip()

                if not t_code and not t_name: continue

                disp = get_display_name(t_code, t_name)
                aliases = [x.lower() for x in [t_code, t_name] if x]

                if disp not in found_tests:
                    found_tests[disp] = set()
                found_tests[disp].update(aliases)

        # 2. Vét máng toàn bộ từ Lịch sử
        for lot in lot_texts:
            try:
                hist = self.iqc_service.get_history(lot_no=lot, limit=500)
                for r in hist:
                    tc = str(r.get('test_code') or "").strip()
                    if tc:
                        disp = get_display_name(tc, "")
                        tc_lower = tc.lower()

                        if disp not in found_tests:
                            found_tests[disp] = set()
                        found_tests[disp].add(tc_lower)
            except Exception:
                pass

        # 🌟 ĐỔ DỮ LIỆU LÊN GIAO DIỆN
        sorted_disp = sorted(list(found_tests.keys()))
        for disp in sorted_disp:
            self.cb_test.addItem(disp, userData=list(found_tests[disp]))

        idx = self.cb_test.findText(current_test)
        if idx >= 0:
            self.cb_test.setCurrentIndex(idx)
        elif self.cb_test.count() > 0:
            self.cb_test.setCurrentIndex(0)

        self._loading = False

    def _start_drawing(self):
        if self.cb_test.count() == 0:
            InfoBar.warning("Thiếu thông tin", "Vui lòng chọn Xét nghiệm.", parent=self)
            return

        aliases = self.cb_test.currentData()
        if not aliases: return

        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            self.worker.wait(500)

        self.progress.show()
        self.progress.start()
        self.btn_draw.setEnabled(False)
        self.tbl_stats.setRowCount(0)
        self.chart_view.plot({}, [])

        def get_date_str(picker):
            if hasattr(picker, 'getDate'):
                return picker.getDate().toString("yyyy-MM-dd")
            elif hasattr(picker, 'date'):
                qdate = picker.date() if callable(picker.date) else picker.date
                return qdate.toString("yyyy-MM-dd")
            return QDate.currentDate().toString("yyyy-MM-dd")

        params = {
            "dep": self.cb_dep.currentText(),
            "aliases": aliases,
            "f_d": get_date_str(self.ed_from),
            "t_d": get_date_str(self.ed_to),
            "lots": [
                ("L1", self.cb_l1.currentText(), "#0078D4"),
                ("L2", self.cb_l2.currentText(), "#E67E22"),
                ("L3", self.cb_l3.currentText(), "#27AE60")
            ]
        }

        service_pack = {
            "iqc": self.iqc_service,
            "catalog": self.catalog_service,
            "rule": self.rule_service
        }

        self.worker = ChartDataWorker(service_pack, params)
        self.worker.data_ready.connect(self._on_data_ready)
        self.worker.error_occurred.connect(self._on_error)
        self.worker.finished.connect(self._on_worker_finished)
        self.worker.start()

    def _on_data_ready(self, levels_data, master_dates):
        self.chart_view.plot(levels_data, master_dates)
        self.tbl_stats.setRowCount(0)
        self._current_stats_data = []

        for lvl, data in levels_data.items():
            stats = data['stats']
            row = self.tbl_stats.rowCount()
            self.tbl_stats.insertRow(row)

            def item(val, fmt="{:.2f}"):
                if val is None or val == 0: return QTableWidgetItem("—")
                return QTableWidgetItem(fmt.format(val))

            self.tbl_stats.setItem(row, 0, QTableWidgetItem(lvl))
            self.tbl_stats.setItem(row, 1, QTableWidgetItem(data['lot']))
            self.tbl_stats.setItem(row, 2, QTableWidgetItem(str(stats['N'])))
            self.tbl_stats.setItem(row, 3, item(stats['Mean']))
            self.tbl_stats.setItem(row, 4, item(stats['SD']))
            self.tbl_stats.setItem(row, 5, item(stats['CV'], "{:.2f}%"))
            self.tbl_stats.setItem(row, 6, item(stats['Target']))

            # 🌟 LOGIC BỐC THUỐC TỰ ĐỘNG & TÍNH SIGMA 🌟
            sigma_val = stats.get('Sigma', 0)
            real_mean = stats.get('Mean', 0)
            target = stats.get('Target', 0)
            tea = stats.get('TEa', 0)

            sigma_item = item(sigma_val)
            if sigma_val >= 6:
                sigma_item.setBackground(QColor("#C8E6C9"))  # Xanh nhạt
            elif 0 < sigma_val < 3:
                sigma_item.setBackground(QColor("#FFCDD2"))  # Đỏ nhạt
            self.tbl_stats.setItem(row, 7, sigma_item)

            eval_txt = "Tốt" if sigma_val >= 6 else ("Kém" if 0 < sigma_val < 3 else "Đạt")
            if stats['N'] == 0: eval_txt = ""
            self.tbl_stats.setItem(row, 8, QTableWidgetItem(eval_txt))

            # 🌟 CHẨN ĐOÁN HÀNH ĐỘNG DỰA VÀO ĐỘ LỆCH BIAS 🌟
            action_suggestion = ""
            if sigma_val > 0:
                if sigma_val >= 6:
                    action_suggestion = "Tuyệt hảo. Giảm tần suất QC (1 lần/ngày)."
                elif sigma_val >= 5:
                    action_suggestion = "Rất tốt. Theo dõi định kỳ."
                elif sigma_val >= 4:
                    action_suggestion = "Tốt. Kiểm tra hóa chất/bảo trì nếu có xu hướng lệch."
                elif sigma_val >= 3:
                    action_suggestion = "Chấp nhận. Cần Calib (Hiệu chuẩn) lại."
                else:  # Dưới 3 (Kém)
                    bias = abs(real_mean - target) / target * 100 if target else 0
                    if tea and bias > (tea / 2):
                        action_suggestion = "Dừng máy! Lệch hệ thống nặng (Cần Calib ngay)."
                    else:
                        action_suggestion = "Dừng máy! Độ phân tán lớn (Kiểm tra kim hút, cuvette)."

            if stats['N'] == 0: action_suggestion = ""

            item_action = QTableWidgetItem(action_suggestion)
            if "Dừng máy" in action_suggestion:
                item_action.setForeground(QColor("#d13438"))  # Chữ đỏ báo động

                # 🌟 FIXED: Dùng QFont chuẩn của PySide6 🌟
                font = QFont()
                font.setBold(True)
                item_action.setFont(font)

            self.tbl_stats.setItem(row, 9, item_action)

            stats['Level'] = lvl
            stats['Lot'] = data['lot']
            self._current_stats_data.append(stats)

    def _on_worker_finished(self):
        self.progress.stop()
        self.progress.hide()
        self.btn_draw.setEnabled(True)

    def _on_error(self, msg):
        InfoBar.error("Lỗi", msg, parent=self)

    def _on_point_clicked(self, record):
        InfoBar.info("Chi tiết",
                     f"Kết quả: {record.get('value_num')}\nNgày: {record.get('run_time')}\nLỗi: {record.get('violation_rule', 'Đạt')}",
                     parent=self)

    def _export_excel(self):
        if not self._current_stats_data:
            InfoBar.warning("Lỗi", "Chưa có dữ liệu để xuất.", parent=self)
            return
        path, _ = QFileDialog.getSaveFileName(self, "Lưu Excel", "IQC_Stats.xlsx", "Excel Files (*.xlsx)")
        if path:
            try:
                df = pd.DataFrame(self._current_stats_data)
                df.to_excel(path, index=False)
                InfoBar.success("Thành công", f"Đã lưu tại {path}", parent=self)
            except Exception as e:
                InfoBar.error("Lỗi lưu file", str(e), parent=self)

    def _safe_shutdown_worker(self):
        try:
            if hasattr(self, "worker") and self.worker and self.worker.isRunning():
                self.worker.requestInterruption()
                self.worker.quit()
                self.worker.wait(1000)
        except Exception:
            pass

    def closeEvent(self, event):
        self._safe_shutdown_worker()
        super().closeEvent(event)