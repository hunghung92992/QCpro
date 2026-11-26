# -*- coding: utf-8 -*-
"""
app/features/eqa/eqa_youden_plot_tab.py
Giao diện Vẽ biểu đồ tương quan EQA (Lab vs Target).
(CONVERTED TO FLUENT UI - DICTIONARY MAPPING FIX)
CẬP NHẬT: Tích hợp cơ chế Từ điển chống lỗi ComboBox, vẽ biểu đồ Hồi quy tuyến tính chuẩn xác.
"""
from __future__ import annotations
from typing import Optional, List, Dict, Any, Tuple
import datetime as dt
from PySide6.QtGui import QColor  # <--- Bổ sung dòng này vào đây nhé
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QMessageBox,
    QTableWidgetItem, QHeaderView, QLabel
)
from PySide6.QtCore import Qt

# --- Fluent UI Imports ---
from qfluentwidgets import (
    CardWidget, PrimaryPushButton, ComboBox, SpinBox,
    TableWidget, StrongBodyLabel, BodyLabel, FluentIcon as FIF, InfoBar
)

# Services
from app.services.eqa_service import EQAService

# Matplotlib
try:
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    import matplotlib.pyplot as plt
    import numpy as np  # Needed for regression line

    HAS_MPL = True
except ImportError:
    HAS_MPL = False
    FigureCanvas = QWidget
    Figure = lambda *args, **kwargs: None
    np = None


class EQAYoudenPlotTab(QWidget):
    def __init__(self, parent: Optional[QWidget] = None, **kwargs):
        super().__init__(parent)
        self.dao = EQAService()

        # 🌟 BỘ TỪ ĐIỂN ÁNH XẠ ID CHỐNG LỖI CỦA FLUENT UI 🌟
        self._provider_map = {}
        self._program_map = {}

        # Init Chart
        if HAS_MPL:
            self.fig = Figure(figsize=(8, 6), tight_layout=True)
            self.canvas = FigureCanvas(self.fig)
        else:
            self.fig = None
            self.canvas = QLabel(
                "Thiếu thư viện 'matplotlib' hoặc 'numpy'.\nVui lòng gõ lệnh: pip install matplotlib numpy")
            self.canvas.setAlignment(Qt.AlignCenter)
            self.canvas.setStyleSheet("font-size: 14px; color: #666;")

        self._build_ui()
        self._load_master_data()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # --- 1. Filter Card ---
        filter_card = CardWidget(self)
        h_layout = QHBoxLayout(filter_card)
        h_layout.setContentsMargins(12, 12, 12, 12)
        h_layout.setSpacing(12)

        self.cb_provider = ComboBox()
        self.cb_provider.setPlaceholderText("Chọn Provider")

        self.cb_program = ComboBox()
        self.cb_program.setPlaceholderText("Chọn Program")

        self.cb_analyte = ComboBox()
        self.cb_analyte.setPlaceholderText("Chọn Xét nghiệm")

        self.btn_plot = PrimaryPushButton(FIF.TILES, "Vẽ Biểu đồ", self)

        # Add widgets
        h_layout.addWidget(BodyLabel("Nhà cung cấp:", self))
        h_layout.addWidget(self.cb_provider, 1)
        h_layout.addWidget(BodyLabel("Chương trình:", self))
        h_layout.addWidget(self.cb_program, 1)
        h_layout.addWidget(BodyLabel("Thông số XN:", self))
        h_layout.addWidget(self.cb_analyte, 1)
        h_layout.addWidget(self.btn_plot)

        root.addWidget(filter_card)

        # --- 2. Chart Area ---
        chart_card = CardWidget(self)
        v_chart = QVBoxLayout(chart_card)
        v_chart.addWidget(self.canvas)
        root.addWidget(chart_card, 2)  # Stretch factor 2

        # --- 3. Stats Table ---
        stats_card = CardWidget(self)
        v_stats = QVBoxLayout(stats_card)
        v_stats.addWidget(StrongBodyLabel("Thống kê Hồi quy (Regression Stats)", self))

        self.tbl_stats = TableWidget(self)
        self.tbl_stats.setColumnCount(6)
        self.tbl_stats.setHorizontalHeaderLabels([
            "Slope (Độ dốc)", "Intercept (Giao điểm)", "R² (Hệ số Tương quan)",
            "N (Số đợt)", "Bias Trung bình", "Đánh giá"
        ])
        self.tbl_stats.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl_stats.verticalHeader().hide()
        self.tbl_stats.setBorderVisible(True)
        self.tbl_stats.setFixedHeight(80)

        v_stats.addWidget(self.tbl_stats)
        root.addWidget(stats_card)

        # --- Events ---
        self.cb_provider.currentIndexChanged.connect(self._on_provider_changed)
        self.cb_program.currentIndexChanged.connect(self._on_program_changed)
        self.btn_plot.clicked.connect(self._plot_chart)

    # --- Data Loading (Sử dụng Từ điển Ánh xạ) ---
    def _load_master_data(self):
        self.cb_provider.blockSignals(True)
        self.cb_provider.clear()
        self.cb_provider.addItem("— Chọn nhà CC —", None)
        self._provider_map.clear()

        for p in self.dao.list_providers():
            self.cb_provider.addItem(p['name'], p['id'])
            self._provider_map[p["name"]] = p["id"]

        self.cb_provider.blockSignals(False)

    def _on_provider_changed(self):
        prov_name = self.cb_provider.currentText()
        pid = self._provider_map.get(prov_name)

        self.cb_program.blockSignals(True)
        self.cb_program.clear()
        self.cb_program.addItem("— Chọn chương trình —", None)
        self._program_map.clear()

        if pid:
            for p in self.dao.list_programs(pid):
                disp = f"{p['name']} ({p['code']})" if p['code'] else p['name']
                self.cb_program.addItem(disp, p['id'])
                self._program_map[disp] = p["id"]

        self.cb_program.blockSignals(False)
        self._on_program_changed()

    def _on_program_changed(self):
        prog_name = self.cb_program.currentText()
        pid = self._program_map.get(prog_name)

        self.cb_analyte.blockSignals(True)
        self.cb_analyte.clear()
        self.cb_analyte.addItem("— Chọn xét nghiệm —", None)

        if pid:
            temps = self.dao.get_param_templates(pid)
            for t in temps:
                if t.get("analyte"):
                    self.cb_analyte.addItem(t['analyte'])

        self.cb_analyte.blockSignals(False)

    # --- Plotting Logic ---
    def _plot_chart(self):
        if not HAS_MPL:
            InfoBar.error("Lỗi hệ thống", "Vui lòng cài đặt thư viện 'matplotlib' và 'numpy'.", parent=self)
            return

        prog_name = self.cb_program.currentText()
        prog_id = self._program_map.get(prog_name)
        analyte = self.cb_analyte.currentText()

        if not prog_id or self.cb_analyte.currentIndex() <= 0:
            InfoBar.warning("Thiếu thông tin", "Vui lòng chọn đầy đủ Chương trình và Xét nghiệm.", parent=self)
            return

        # 1. Gọi Database lấy Data (Đã có sẵn trong EQAService Thầy code trước đó)
        data = self.dao.get_youden_data(prog_id, analyte)

        if not data or len(data) < 2:
            InfoBar.error("Thiếu dữ liệu", "Cần ít nhất 2 đợt ngoại kiểm có kết quả để vẽ đường hồi quy.", parent=self)
            self.fig.clear()
            self.canvas.draw()
            return

        x = np.array([d['x'] for d in data])  # Target Mean (Giá trị ấn định)
        y = np.array([d['y'] for d in data])  # Lab Result (Kết quả phòng xét nghiệm)
        rounds = [str(d['round']) for d in data]
        unit = data[0].get('unit', '')

        # 2. Draw Plot
        self.fig.clear()
        ax = self.fig.add_subplot(111)

        # Scatter points (Điểm dữ liệu thực tế)
        ax.scatter(x, y, color='#005FB8', zorder=3, s=60, label='Dữ liệu Phòng Lab', edgecolors='black', linewidths=0.5)

        # Ideal Line (Đường lý tưởng y=x)
        min_val = min(x.min(), y.min()) * 0.90
        max_val = max(x.max(), y.max()) * 1.10
        ax.plot([min_val, max_val], [min_val, max_val], color='gray', linestyle='--', alpha=0.7,
                label='Lý tưởng (Hoàn hảo y=x)')

        # Regression Line (Hồi quy tuyến tính bằng NumPy)
        A = np.vstack([x, np.ones(len(x))]).T
        m, c = np.linalg.lstsq(A, y, rcond=None)[0]

        reg_line = m * x + c
        ax.plot(x, reg_line, color='#D32F2F', linewidth=2, alpha=0.8, label=f'Hồi quy (y = {m:.3f}x + {c:.3f})')

        # Ghi tên đợt ngoại kiểm cạnh dấu chấm
        for i, txt in enumerate(rounds):
            ax.annotate(f"Đợt {txt}", (x[i], y[i]), xytext=(5, 5), textcoords='offset points', fontsize=9)

        # Labels & Style
        ax.set_title(f"TƯƠNG QUAN HỒI QUY EQA - {analyte.upper()} ({unit})", fontsize=12, fontweight='bold')
        ax.set_xlabel("Giá trị Đích từ Trung tâm (Target Mean)", fontsize=10)
        ax.set_ylabel("Kết quả Phòng Xét nghiệm (Lab Result)", fontsize=10)
        ax.legend(loc='best', fontsize=9)
        ax.grid(True, linestyle=':', alpha=0.6)

        # 3. Tính toán R-squared và Độ chệch
        correlation_matrix = np.corrcoef(x, y)
        correlation_xy = correlation_matrix[0, 1]
        r_squared = correlation_xy ** 2

        avg_bias = np.mean(y - x)

        # 4. Hiển thị lên Bảng Thống kê
        self.tbl_stats.setRowCount(1)
        self.tbl_stats.setItem(0, 0, QTableWidgetItem(f"{m:.3f}"))
        self.tbl_stats.setItem(0, 1, QTableWidgetItem(f"{c:.3f}"))
        self.tbl_stats.setItem(0, 2, QTableWidgetItem(f"{r_squared:.4f}"))
        self.tbl_stats.setItem(0, 3, QTableWidgetItem(str(len(x))))
        self.tbl_stats.setItem(0, 4, QTableWidgetItem(f"{avg_bias:.3f}"))

        # Đánh giá R2 theo tiêu chuẩn thống kê
        if r_squared > 0.95:
            eval_str, color = "Tốt (Tương quan cao)", "#D6F5D6"
        elif r_squared > 0.90:
            eval_str, color = "Khá (Chấp nhận được)", "#FFF2B2"
        else:
            eval_str, color = "Kém (Có lỗi hệ thống)", "#F8C4C4"

        item_eval = QTableWidgetItem(eval_str)
        item_eval.setBackground(QColor(color))
        self.tbl_stats.setItem(0, 5, item_eval)

        self.fig.tight_layout()
        self.canvas.draw()