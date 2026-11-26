# -*- coding: utf-8 -*-
"""
app/features/iqc/iqc_predictive_tab.py
(FLUENT DESIGN VERSION - AI TREND PREDICTION - SMART FIX)
Tích hợp: Bộ lọc Tên Thông Minh, Alias Scanning, và Tối ưu hóa Dữ liệu Huấn luyện AI.
"""
from __future__ import annotations
from typing import Optional, List, Dict
import datetime as dt

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox,
    QPushButton, QMessageBox, QLabel, QSpinBox, QFrame, QGridLayout, QScrollArea, QCheckBox
)

from app.services.department_service import DepartmentService
from app.services.catalog_service import CatalogService
from app.services.iqc_service import IQCService

from app.utils.qt_compat import fill_combo_from_list
from app.utils.validators import to_float_safe as _to_float

try:
    from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    import numpy as np
    from scipy import stats

    HAS_MPL = True
except ImportError:
    HAS_MPL = False
    FigureCanvas = QWidget
    Figure = lambda *args, **kwargs: None
    np = None

# --- FLUENT DESIGN STYLESHEET (Mini) ---
FLUENT_QSS = """
    QWidget { font-family: 'Segoe UI Variable', 'Segoe UI', sans-serif; font-size: 14px; color: #1A1A1A; background-color: #F3F3F3; }
    QFrame.Card { background-color: #FFFFFF; border: 1px solid #E5E5E5; border-radius: 8px; }
    QLabel.SectionTitle { font-size: 16px; font-weight: 600; color: #0067C0; }
    QComboBox, QSpinBox, QDoubleSpinBox { background-color: #FFFFFF; border: 1px solid #D1D1D1; border-radius: 4px; padding: 5px 8px; min-height: 24px; }
    QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border: 2px solid #0067C0; border-bottom: 2px solid #0067C0; }
    QPushButton { background-color: #FFFFFF; border: 1px solid #D1D1D1; border-radius: 4px; padding: 6px 16px; font-weight: 500; }
    QPushButton:hover { background-color: #F6F6F6; }
    QPushButton[class="primary"] { background-color: #0067C0; color: #FFFFFF; border: 1px solid #005FB8; }
    QPushButton[class="primary"]:hover { background-color: #1874D0; }
    QCheckBox { spacing: 8px; }
    QCheckBox::indicator { width: 18px; height: 18px; }
"""


class IQCPredictiveTab(QWidget):
    def __init__(self, parent: Optional[QWidget] = None, **kwargs):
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
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(16)

        config_card = QFrame()
        config_card.setProperty("class", "Card")
        lay_config = QVBoxLayout(config_card)

        lbl_config = QLabel("Cấu hình Mô hình Dự đoán & Phân tích Xu hướng")
        lbl_config.setProperty("class", "SectionTitle")
        lay_config.addWidget(lbl_config)

        grid = QGridLayout()
        grid.setVerticalSpacing(12)
        grid.setHorizontalSpacing(16)

        self.cb_dep = QComboBox()
        self.cb_test = QComboBox()
        self.cb_level = QComboBox()
        self.cb_level.addItems(["L1", "L2", "L3"])
        self.cb_lot = QComboBox()

        grid.addWidget(QLabel("Phòng ban:"), 0, 0)
        grid.addWidget(self.cb_dep, 0, 1)
        grid.addWidget(QLabel("Test Code:"), 0, 2)
        grid.addWidget(self.cb_test, 0, 3)
        grid.addWidget(QLabel("Level:"), 0, 4)
        grid.addWidget(self.cb_level, 0, 5)

        grid.addWidget(QLabel("Lot:"), 1, 0)
        grid.addWidget(self.cb_lot, 1, 1)

        self.sp_predict_steps = QSpinBox()
        self.sp_predict_steps.setRange(1, 30)
        self.sp_predict_steps.setValue(7)
        self.sp_predict_steps.setSuffix(" ngày")

        self.chk_remove_outliers = QCheckBox("Loại bỏ nhiễu (Outliers > 3SD)")
        self.chk_remove_outliers.setChecked(True)

        grid.addWidget(QLabel("Dự báo trước:"), 1, 2)
        grid.addWidget(self.sp_predict_steps, 1, 3)
        grid.addWidget(self.chk_remove_outliers, 1, 4, 1, 2)

        lay_config.addLayout(grid)

        self.btn_run = QPushButton("⚡ Chạy Phân tích & Dự báo Trend")
        self.btn_run.setProperty("class", "primary")
        self.btn_run.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run.setMinimumHeight(36)
        lay_config.addWidget(self.btn_run)

        root.addWidget(config_card)

        h_split = QHBoxLayout()
        h_split.setSpacing(16)

        res_card = QFrame()
        res_card.setProperty("class", "Card")
        lay_res = QVBoxLayout(res_card)

        lbl_res = QLabel("Kết quả Dự báo")
        lbl_res.setProperty("class", "SectionTitle")
        lay_res.addWidget(lbl_res)

        form_res = QFormLayout()
        form_res.setSpacing(10)

        self.lbl_slope = QLabel("---")
        self.lbl_slope.setStyleSheet("font-weight: bold;")
        self.lbl_next_z = QLabel("---")
        self.lbl_next_z.setStyleSheet("font-weight: bold; color: #0067C0;")
        self.lbl_time_to_fail = QLabel("---")
        self.lbl_time_to_fail.setStyleSheet("font-weight: bold; color: #D32F2F;")
        self.lbl_status = QLabel("---")

        form_res.addRow("Độ dốc (Slope):", self.lbl_slope)
        form_res.addRow("Dự báo Z-Score (Cuối kỳ):", self.lbl_next_z)
        form_res.addRow("Dự báo 'Ngày sụp đổ' (2SD):", self.lbl_time_to_fail)
        form_res.addRow("Trạng thái:", self.lbl_status)
        lay_res.addLayout(form_res)
        lay_res.addStretch(1)

        h_split.addWidget(res_card, 1)

        act_card = QFrame()
        act_card.setProperty("class", "Card")
        lay_act = QVBoxLayout(act_card)

        lbl_act = QLabel("Phân tích & Đề xuất Hành động")
        lbl_act.setProperty("class", "SectionTitle")
        lay_act.addWidget(lbl_act)

        self.lbl_recommendation = QLabel("Vui lòng chạy phân tích để nhận báo cáo chi tiết.")
        self.lbl_recommendation.setWordWrap(True)
        self.lbl_recommendation.setStyleSheet("""
            padding: 10px; background-color: #F8F9FA; 
            border: 1px solid #E9ECEF; border-radius: 4px; color: #495057; font-size: 13px;
        """)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll_content = QWidget()
        scroll_content.setStyleSheet("background: transparent;")
        l_scroll = QVBoxLayout(scroll_content)
        l_scroll.setContentsMargins(0, 0, 0, 0)
        l_scroll.addWidget(self.lbl_recommendation)
        l_scroll.addStretch(1)
        scroll.setWidget(scroll_content)

        lay_act.addWidget(scroll)
        h_split.addWidget(act_card, 2)

        root.addLayout(h_split, 1)

        if HAS_MPL:
            chart_card = QFrame()
            chart_card.setProperty("class", "Card")
            lay_chart = QVBoxLayout(chart_card)
            self.fig = Figure(figsize=(6, 4), tight_layout=True, facecolor='white')
            self.canvas = FigureCanvas(self.fig)
            lay_chart.addWidget(self.canvas)
            root.addWidget(chart_card, 2)
        else:
            self.canvas = None
            lbl_err = QLabel("Thiếu 'matplotlib' hoặc 'scipy' để vẽ biểu đồ và phân tích.")
            lbl_err.setAlignment(Qt.AlignmentFlag.AlignCenter)
            root.addWidget(lbl_err)

        self.cb_dep.currentIndexChanged.connect(self._on_dep_changed)
        self.cb_level.currentIndexChanged.connect(self._reload_lot_list)
        self.btn_run.clicked.connect(self._on_run_predictive_model)

    def _load_deps(self):
        try:
            deps_list = self.dept_service.list_departments(active_only=True)
            fill_combo_from_list(self.cb_dep, [{"id": d.name, "name": d.name} for d in deps_list], text_key="name",
                                 id_key="id")
        except:
            pass

    def _reload_lot_list(self):
        dep_name = self.cb_dep.currentText()
        level_selected = self.cb_level.currentText()
        try:
            self._lots_cache = self.catalog_service.list_active_lots_by_level(dep_name, only_valid_expiry=False)
            lot_names = [info['lot_no'] for info in self._lots_cache.get(level_selected, [])]
            lot_names.sort()
            current_lot = self.cb_lot.currentText()
            self.cb_lot.blockSignals(True)
            self.cb_lot.clear()
            self.cb_lot.addItem("", None)
            self.cb_lot.addItems(lot_names)
            self.cb_lot.setCurrentText(current_lot)
            self.cb_lot.blockSignals(False)

            self._load_tests(dep_name, lot_names)
        except Exception as e:
            self.cb_lot.clear()

    def _load_tests(self, dep_name, lot_names):
        # 🌟 BỘ CHUYỂN ĐỔI THÔNG MINH CHO XÉT NGHIỆM 🌟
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

        lot_ids = []
        for l in self._lots_cache.get(self.cb_level.currentText(), []):
            lot_ids.append(l.get('id'))

        for lid in lot_ids:
            if not lid: continue
            for d in self.catalog_service.get_details_by_lot(lid):
                t_code, t_name = str(d.get('test_code') or "").strip(), str(d.get('test_name') or "").strip()
                if not t_code and not t_name: continue
                disp = get_display_name(t_code, t_name)
                if disp not in found_tests: found_tests[disp] = set()
                found_tests[disp].update([x.lower() for x in [t_code, t_name] if x])

        for lot in lot_names:
            try:
                for r in self.iqc_service.get_history(lot_no=lot, limit=300):
                    tc = str(r.get('test_code') or "").strip()
                    if tc:
                        disp = get_display_name(tc, "")
                        if disp not in found_tests: found_tests[disp] = set()
                        found_tests[disp].add(tc.lower())
            except:
                pass

        self.cb_test.addItem("", None)
        for disp in sorted(list(found_tests.keys())):
            self.cb_test.addItem(disp, userData=list(found_tests[disp]))
        self.cb_test.blockSignals(False)

    def _on_dep_changed(self):
        self._reload_lot_list()

    def _calculate_time_to_failure(self, slope: float, intercept: float, current_x: int) -> str:
        if slope == 0: return "Không xác định (Xu hướng phẳng)"
        target_z = 2.0 if slope > 0 else -2.0
        days_needed = (target_z - intercept) / slope
        days_remaining = days_needed - current_x

        if days_remaining <= 0:
            return "Đã vượt ngưỡng!"
        elif days_remaining > 100:
            return "> 3 tháng (An toàn)"
        else:
            return f"~ {int(days_remaining)} ngày nữa"

    def _on_run_predictive_model(self):
        dep = self.cb_dep.currentText()
        aliases = self.cb_test.currentData()
        test_disp = self.cb_test.currentText()
        level = self.cb_level.currentText()
        lot = self.cb_lot.currentText()

        if not (dep and aliases and level and lot):
            QMessageBox.warning(self, "Thiếu thông tin", "Vui lòng chọn đầy đủ Phòng ban, Test, Level và Lot.")
            return

        if not HAS_MPL:
            QMessageBox.critical(self, "Lỗi Thư viện", "Thiếu thư viện ML/Matplotlib.")
            return

        try:
            # 🌟 TỐI ƯU HÓA: Chỉ lấy dữ liệu huấn luyện của 60 ngày gần nhất để tránh treo máy và mô hình chính xác hơn
            t_to = dt.date.today().strftime("%Y-%m-%d")
            t_from = (dt.date.today() - dt.timedelta(days=60)).strftime("%Y-%m-%d")

            # 🌟 LẤY DỮ LIỆU BẰNG ALIAS
            history = []
            seen_ids = set()
            for alias in aliases:
                res = self.iqc_service.get_history(dep, t_from, t_to, alias, lot, level, limit=200, active_only=True)
                for r in res:
                    if r['id'] not in seen_ids:
                        seen_ids.add(r['id'])
                        history.append(r)

            if not history:
                QMessageBox.information(self, "Thông báo",
                                        "Không có dữ liệu chạy máy trong 60 ngày qua để AI huấn luyện.")
                return

            # Sắp xếp lại theo thời gian
            history.sort(key=lambda x: (x.get('run_date', ''), x.get('run_time', '')))

            target = None
            for alias in aliases:
                target = self.catalog_service.get_target_by_lot(alias, level, lot)
                if target: break

            if not target or not target.get('mean') or not target.get('sd'):
                QMessageBox.warning(self, "Lỗi Target", "Chưa thiết lập Mean/SD trong Danh mục cho Lot này.")
                return

            mean, sd = _to_float(target.get('mean')), _to_float(target.get('sd'))

            z_scores = []
            for r in history:
                val = r.get('value_num')
                if val is not None:
                    if isinstance(val, str): val = float(val.replace(',', '.'))
                    z_scores.append((val - mean) / sd)

            if self.chk_remove_outliers.isChecked():
                z_scores = [z for z in z_scores if abs(z) <= 3.0]

            if len(z_scores) < 5:
                QMessageBox.warning(self, "Dữ liệu ít",
                                    "AI cần tối thiểu 5 điểm dữ liệu hợp lệ để dự báo xu hướng. Hiện tại mới có " + str(
                                        len(z_scores)) + " điểm.")
                return

            X = np.arange(len(z_scores))
            Y = np.array(z_scores)
            slope, intercept, r_value, p_value, std_err = stats.linregress(X, Y)

            future_steps = self.sp_predict_steps.value()
            next_x = len(X) + future_steps
            next_z = slope * next_x + intercept
            ttf_str = self._calculate_time_to_failure(slope, intercept, len(X))

            self.lbl_slope.setText(f"{slope:.4f}")
            self.lbl_next_z.setText(f"{next_z:.2f}")
            self.lbl_time_to_fail.setText(ttf_str)

            status_text, color, recommendation = "Ổn định", "green", ""

            if abs(slope) > 0.05:
                status_text, color = "CẢNH BÁO: Xu hướng trôi dạt (Drift)", "orange"
                recommendation += "⚠️ AI phát hiện xu hướng trôi dạt (Drift) đang hình thành.\n👉 Gợi ý: Kiểm tra lại kim hút mẫu, hệ thống rửa cuvet, hoặc thuốc thử sắp hết hạn.\n"

            if abs(next_z) > 2.0:
                status_text, color = "NGUY HIỂM: Sắp vượt ngưỡng 2SD", "red"
                recommendation += f"🚨 AI dự báo QC sẽ chạm ngưỡng {abs(next_z):.2f}SD trong {future_steps} ngày tới.\n👉 Hành động ngay: Yêu cầu thực hiện Hiệu chuẩn (Calibrate) lại máy lập tức.\n"

            if not recommendation: recommendation = "✅ Mô hình AI đánh giá hệ thống đang hoạt động rất ổn định. Không phát hiện rủi ro trôi dạt."

            self.lbl_status.setText(status_text)
            self.lbl_status.setStyleSheet(f"font-weight: bold; color: {color}; font-size: 14px;")
            self.lbl_recommendation.setText(recommendation)

            self._plot_trend_forecast(X, Y, slope, intercept, future_steps, test_disp)

        except Exception as e:
            QMessageBox.critical(self, "Lỗi tính toán", f"Lỗi khi chạy mô hình AI: {str(e)}")

    def _plot_trend_forecast(self, X, Y, slope, intercept, future_steps, test_name):
        if not self.canvas: return
        self.fig.clear()
        ax = self.fig.add_subplot(111)

        ax.plot(X, Y, 'o', label='Lịch sử (60 ngày)', color='#1976D2', alpha=0.6)
        ax.plot(X, slope * X + intercept, 'b-', label='Xu hướng hiện tại', alpha=0.5)

        X_future = np.arange(X[-1], X[-1] + future_steps + 1)
        Y_future = slope * X_future + intercept

        residuals = Y - (slope * X + intercept)
        std_resid = np.std(residuals) if len(residuals) > 0 else 0
        ci = 1.96 * std_resid * np.sqrt(1 + 1 / len(X) + (X_future - np.mean(X)) ** 2 / np.sum((X - np.mean(X)) ** 2))

        ax.plot(X_future, Y_future, 'r--', label='Dự báo tương lai', linewidth=2)
        ax.fill_between(X_future, Y_future - ci, Y_future + ci, color='red', alpha=0.1, label='Vùng tin cậy 95%')

        ax.axhline(0, color='gray', linestyle='-', linewidth=0.5)
        ax.axhline(2, color='orange', linestyle='--', label='+2SD')
        ax.axhline(-2, color='orange', linestyle='--')
        ax.axhline(3, color='red', linestyle=':', label='+3SD')
        ax.axhline(-3, color='red', linestyle=':')

        ax.set_title(f"Dự báo Xu hướng AI (Predictive Trend) - {test_name}", fontsize=10, fontweight='bold')
        ax.set_xlabel("Lần chạy QC (Run Index)")
        ax.set_ylabel("Chỉ số Z-Score (SDI)")
        ax.legend(loc='lower left', fontsize='small')
        ax.grid(True, linestyle=':', alpha=0.5)

        y_max = max(3.5, np.max(np.abs(Y)) + 0.5)
        ax.set_ylim(-y_max, y_max)
        self.canvas.draw()