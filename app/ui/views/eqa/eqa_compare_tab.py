# -*- coding: utf-8 -*-
"""
app/features/eqa/eqa_compare_tab.py
Giao diện Phân tích & So sánh EQA.
(FINAL ULTIMATE VERSION - SMART CAPA IMPORT & AUTO-RESIZE BUG FIXES)
"""

import datetime as dt
import math
import json
from typing import List, Optional, Dict, Any
from collections import defaultdict

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFileDialog, QMessageBox,
    QTableWidgetItem, QHeaderView, QSplitter, QTabWidget, QLabel,
    QAbstractItemView, QMenu
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

# --- Fluent UI Imports ---
from qfluentwidgets import (
    CardWidget, PrimaryPushButton, PushButton, ComboBox,
    SpinBox, TableWidget, FluentIcon as FIF,
    StrongBodyLabel, BodyLabel, InfoBar
)

# Import Service & Database ORM
from app.services.eqa_service import EQAService
from app.core.database_orm import SessionLocal
from sqlalchemy import text

# =========================================================================
# 🌟 RADAR DÒ TÌM MODULE CAPA THÔNG MINH 🌟
# =========================================================================
HAS_CAPA = False
CAPA_IMPORT_ERR = ""

try:
    # 1. Thử tìm theo cấu trúc chuẩn
    from app.ui.views.capa.capa_page import CapaDetailDialog

    HAS_CAPA = True
except ImportError as e1:
    try:
        # 2. Thử tìm theo cấu trúc thư mục của máy em (ui/views)
        from app.ui.views.capa.capa_page import CapaDetailDialog

        HAS_CAPA = True
    except ImportError as e2:
        HAS_CAPA = False
        CAPA_IMPORT_ERR = f"Lỗi sai đường dẫn thư mục: {e2}"
except Exception as e3:
    # 3. Bắt lỗi nếu file capa_page.py bị lỗi code bên trong
    HAS_CAPA = False
    CAPA_IMPORT_ERR = f"Lỗi code bên trong file capa_page: {e3}"
# =========================================================================

# Thử import pandas cho Export Excel
try:
    import pandas as pd
except ImportError:
    pd = None

# Thử import matplotlib cho Biểu đồ
try:
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    import matplotlib.pyplot as plt
    import numpy as np

    HAS_MPL = True
except ImportError:
    HAS_MPL = False
    FigureCanvas = QWidget
    Figure = lambda *args, **kwargs: None
    np = None


class EqaCompareTab(QWidget):
    def __init__(self,
                 parent: Optional[QWidget] = None,
                 db_path: Optional[str] = None,
                 username: Optional[str] = None,
                 role: Optional[str] = None,
                 **kwargs):
        super().__init__(parent)

        self.username = username or "user"
        self.dao = EQAService()

        self._provider_map = {}
        self._program_map = {}
        self._plot_data = {}

        self._build_ui()
        self._load_providers()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # --- 1. Thanh Lọc (Filter Bar) ---
        filter_card = CardWidget(self)
        self.filter_layout = QHBoxLayout(filter_card)
        self.filter_layout.setContentsMargins(16, 16, 16, 16)
        self.filter_layout.setSpacing(12)

        self.cb_provider = ComboBox()
        self.cb_provider.setPlaceholderText("Chọn nhà CC")

        self.cb_program = ComboBox()
        self.cb_program.setPlaceholderText("— Chọn chương trình —")

        nowy = dt.datetime.now().year
        self.sp_from = SpinBox()
        self.sp_from.setRange(2000, 2100)
        self.sp_from.setValue(nowy - 2)

        self.sp_to = SpinBox()
        self.sp_to.setRange(2000, 2100)
        self.sp_to.setValue(nowy)

        self.cb_device = ComboBox()
        self.cb_device.setPlaceholderText("— Tất cả thiết bị —")

        self.cb_analyte = ComboBox()
        self.cb_analyte.setPlaceholderText("— Tất cả XN —")

        def add_field(label, widget, stretch=0):
            v = QVBoxLayout()
            v.setSpacing(4)
            v.addWidget(BodyLabel(label, self))
            v.addWidget(widget)
            self.filter_layout.addLayout(v, stretch)

        add_field("Nhà cung cấp:", self.cb_provider, 2)
        add_field("Chương trình:", self.cb_program, 2)
        add_field("Năm từ:", self.sp_from)
        add_field("Đến:", self.sp_to)
        add_field("Thiết bị:", self.cb_device, 1)
        add_field("Xét nghiệm:", self.cb_analyte, 1)

        self.filter_layout.addStretch(1)

        v_btns = QVBoxLayout()
        v_btns.addStretch(1)

        action_layout = QHBoxLayout()
        self.btn_load = PrimaryPushButton(FIF.SYNC, "Phân tích Dữ liệu", self)
        self.btn_export = PushButton(FIF.DOWNLOAD, "Xuất Excel", self)

        action_layout.addWidget(self.btn_load)
        action_layout.addWidget(self.btn_export)

        v_btns.addLayout(action_layout)
        self.filter_layout.addLayout(v_btns)

        root.addWidget(filter_card)

        # --- 2. Bố cục Splitter (Bảng phía trên, Biểu đồ phía dưới) ---
        self.splitter = QSplitter(Qt.Vertical)

        # Bảng dữ liệu (Nửa trên)
        self.tbl = TableWidget(self)
        self.tbl.verticalHeader().setVisible(False)

        # Cấu hình chiều cao cột theo chuẩn PySide6
        self.tbl.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.tbl.verticalHeader().setDefaultSectionSize(85)
        self.tbl.setWordWrap(True)

        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setStretchLastSection(True)

        self.tbl.setBorderVisible(True)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

        # Menu chuột phải
        self.tbl.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tbl.customContextMenuRequested.connect(self._show_context_menu)

        # Khu vực Biểu đồ nhúng (Nửa dưới)
        self.tabs_plot = QTabWidget(self)

        # Tab Biểu đồ tương quan (Youden)
        self.tab_youden = QWidget()
        youden_layout = QHBoxLayout(self.tab_youden)

        if HAS_MPL:
            self.fig_youden = Figure(figsize=(6, 4), tight_layout=True)
            self.canvas_youden = FigureCanvas(self.fig_youden)

            self.fig_trend = Figure(figsize=(8, 4), tight_layout=True)
            self.canvas_trend = FigureCanvas(self.fig_trend)
        else:
            lbl = QLabel("Vui lòng cài đặt thư viện matplotlib và numpy\n(pip install matplotlib numpy)")
            lbl.setAlignment(Qt.AlignCenter)
            self.canvas_youden = lbl
            self.canvas_trend = QLabel("Vui lòng cài đặt thư viện matplotlib và numpy")
            self.canvas_trend.setAlignment(Qt.AlignCenter)

        self.tbl_stats = TableWidget(self)
        self.tbl_stats.setColumnCount(6)
        self.tbl_stats.setHorizontalHeaderLabels(["Độ dốc (Slope)", "Giao điểm", "R²", "N", "Bias TB", "Đánh giá"])
        self.tbl_stats.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_stats.verticalHeader().hide()
        self.tbl_stats.setMaximumWidth(450)

        youden_layout.addWidget(self.canvas_youden, 3)

        v_stats = QVBoxLayout()
        v_stats.addWidget(StrongBodyLabel("Thống kê Hồi quy (Regression)", self))
        v_stats.addWidget(self.tbl_stats)
        youden_layout.addLayout(v_stats, 1)

        # Tab Biểu đồ xu hướng (Trend)
        self.tab_trend = QWidget()
        trend_layout = QVBoxLayout(self.tab_trend)
        trend_layout.addWidget(self.canvas_trend)

        self.tabs_plot.addTab(self.tab_youden, "Biểu đồ Tương quan (Lab vs Target)")
        self.tabs_plot.addTab(self.tab_trend, "Biểu đồ Xu hướng Z-Score (Levey-Jennings)")

        self.splitter.addWidget(self.tbl)
        self.splitter.addWidget(self.tabs_plot)

        self.splitter.setSizes([300, 300])
        root.addWidget(self.splitter, 1)

        # --- Events ---
        self.cb_provider.currentIndexChanged.connect(self._reload_programs)
        self.cb_program.currentIndexChanged.connect(self._reload_filters)
        self.btn_load.clicked.connect(self._refresh)
        self.btn_export.clicked.connect(self._export_to_excel)
        self.tbl.itemSelectionChanged.connect(self._on_row_selected)

    # =========================================================================
    # 🌟 CƠ CHẾ MỞ FORM CAPA TỪ NÚT BẤM HOẶC CHUỘT PHẢI 🌟
    # =========================================================================
    def _show_context_menu(self, pos):
        if not HAS_CAPA: return
        row = self.tbl.rowAt(pos.y())
        if row < 0: return

        menu = QMenu(self)
        action_create_capa = menu.addAction(FIF.DOCUMENT.icon(), "Lập Hồ sơ CAPA (Xử lý lỗi)")
        action = menu.exec(self.tbl.viewport().mapToGlobal(pos))

        if action == action_create_capa:
            self._open_capa_dialog(row)

    def _open_capa_dialog(self, row: int):
        # 🌟 BÁO CÁO LỖI NẾU KHÔNG TÌM THẤY MODULE CAPA 🌟
        if not HAS_CAPA:
            InfoBar.error(
                title="Lỗi Import Hệ thống",
                content=f"Không thể mở Form CAPA do lỗi đường dẫn hoặc lỗi bên trong file capa_page.py.\nChi tiết: {CAPA_IMPORT_ERR}",
                parent=self,
                duration=-1  # Hiện vĩnh viễn để em kịp đọc
            )
            return

        analyte = self.tbl.item(row, 0).text() if self.tbl.item(row, 0) else "N/A"
        provider = self.cb_provider.currentText()
        program = self.cb_program.currentText()

        data = self._plot_data.get(analyte)
        error_desc = "Thông tin chi tiết lỗi:"

        if data:
            rounds = data.get("rounds", [])
            zs = data.get("zs", [])
            labs = data.get("labs", [])

            history = []
            for r, l, z in zip(rounds, labs, zs):
                z_str = f"Z={z:.2f}" if z is not None else "Z=N/A"
                l_str = f"Lab={l}" if l is not None else "Lab=N/A"
                history.append(f"- {r}: {l_str} | {z_str}")

            error_desc = f"Lỗi phát hiện trên Xét nghiệm {analyte} thuộc chương trình {provider} - {program}.\nLịch sử gần đây:\n" + "\n".join(
                history)

            # Cột Biện pháp khắc phục là cột áp chót (kế cuối)
            action_col = self.tbl.columnCount() - 2
            suggested_action = self.tbl.item(row, action_col).text() if self.tbl.item(row, action_col) else ""

        else:
            suggested_action = ""

        capa_payload = {
            "title": f"Lỗi Ngoại kiểm (EQA) - {analyte}",
            "source": "EQA Failure",
            "risk_level": "High",
            "description": error_desc,
            "root_cause": "Đang tiến hành điều tra (Chưa rõ)",
            "correction": suggested_action,
            "owner": self.username,
            "due_date": (dt.date.today() + dt.timedelta(days=7)).strftime("%Y-%m-%d"),
        }

        dlg = CapaDetailDialog(self, data=capa_payload)
        dlg.exec()

    # =========================================================================

    def _load_providers(self):
        self.cb_provider.blockSignals(True)
        self.cb_provider.clear()
        self.cb_provider.addItem("— Chọn nhà CC —", None)
        self._provider_map.clear()

        for r in self.dao.list_providers():
            self.cb_provider.addItem(r["name"], r["id"])
            self._provider_map[r["name"]] = r["id"]

        self.cb_provider.blockSignals(False)
        self._reload_programs()

    def _reload_programs(self):
        prov_name = self.cb_provider.currentText()
        pid = self._provider_map.get(prov_name)

        self.cb_program.blockSignals(True)
        self.cb_program.clear()
        self.cb_program.addItem("— Chọn chương trình —", None)
        self._program_map.clear()

        if pid:
            for r in self.dao.list_programs(pid):
                disp = f"{r['name']} ({r['code']})" if r['code'] else r['name']
                self.cb_program.addItem(disp, r["id"])
                self._program_map[disp] = r["id"]

        self.cb_program.blockSignals(False)
        self._reload_filters()

    def _reload_filters(self):
        self.cb_device.blockSignals(True)
        self.cb_analyte.blockSignals(True)

        self.cb_device.clear()
        self.cb_analyte.clear()

        self.cb_device.addItem("— Tất cả thiết bị —", None)
        self.cb_analyte.addItem("— Tất cả XN —", None)

        prog_name = self.cb_program.currentText()
        prog_id = self._program_map.get(prog_name)

        if prog_id:
            params = self.dao.get_param_templates(prog_id)
            for p in params:
                if p.get("analyte"):
                    self.cb_analyte.addItem(p["analyte"], p["analyte"])

            session = SessionLocal()
            try:
                sql = text(
                    "SELECT DISTINCT device_name FROM eqa_round WHERE program_id = :pid AND device_name IS NOT NULL AND device_name != '' ORDER BY device_name")
                devs = session.execute(sql, {"pid": prog_id}).fetchall()
                for d in devs:
                    self.cb_device.addItem(d[0], d[0])
            except Exception as e:
                pass
            finally:
                session.close()

        self.cb_device.blockSignals(False)
        self.cb_analyte.blockSignals(False)

    def _query_rows(self) -> List[Dict[str, Any]]:
        prog_name = self.cb_program.currentText()
        prog = self._program_map.get(prog_name)

        if not prog: return []

        y1 = int(self.sp_from.value())
        y2 = int(self.sp_to.value())

        dev = self.cb_device.currentText() if self.cb_device.currentIndex() > 0 else None
        ana = self.cb_analyte.currentText() if self.cb_analyte.currentIndex() > 0 else None

        session = SessionLocal()
        try:
            sql = text("""
                SELECT r.year, r.round_no, 
                       res.analyte as provider_analyte, 
                       res.result_site as result_value, 
                       res.result_center as target_value,
                       res.note, res.unit
                FROM eqa_result res
                JOIN eqa_round r ON r.id = res.round_id
                WHERE r.program_id = :prog AND r.year BETWEEN :y1 AND :y2
                      AND (:dev IS NULL OR COALESCE(r.device_name,'') = :dev)
                      AND (:ana IS NULL OR res.analyte = :ana)
                ORDER BY res.analyte, r.year, r.round_no
            """)

            rows = session.execute(sql, {"prog": prog, "y1": y1, "y2": y2, "dev": dev, "ana": ana}).fetchall()
            return [dict(r._mapping) for r in rows]
        except Exception as e:
            QMessageBox.warning(self, "Lỗi truy vấn", f"Không thể lấy dữ liệu: {e}")
            return []
        finally:
            session.close()

    def _refresh(self):
        rows = self._query_rows()
        self._plot_data.clear()

        if not rows:
            self.tbl.setRowCount(0)
            self.tbl.setColumnCount(0)
            if HAS_MPL:
                self.fig_youden.clear();
                self.canvas_youden.draw()
                self.fig_trend.clear();
                self.canvas_trend.draw()
            InfoBar.warning("Thông báo", "Không có dữ liệu EQA phù hợp với bộ lọc.", parent=self)
            return

        periods = sorted(list(set((r['year'], r['round_no']) for r in rows)))
        period_labels = [f"Đợt {rn}/{y}" for (y, rn) in periods]

        grp = defaultdict(dict)
        for r in rows:
            k = (r['provider_analyte'], r.get('unit'))
            p = (r['year'], r['round_no'])

            lab_val = r['result_value']
            target_val = r['target_value']
            z_score = None
            note_str = r.get('note') or ""
            try:
                if note_str.startswith("{"):
                    meta = json.loads(note_str)
                    z_score = meta.get("z_score")
            except:
                pass
            grp[k][p] = {"lab": lab_val, "target": target_val, "z": z_score}

        # 🌟 BỔ SUNG THÊM CỘT "Hành động" VÀO SAU CÙNG 🌟
        headers = ["Xét nghiệm", "Đơn vị"] + period_labels + ["Đánh giá Chung", "Phân tích Xu hướng",
                                                              "Biện pháp Khắc phục", "Hành động"]
        self.tbl.setColumnCount(len(headers))
        self.tbl.setHorizontalHeaderLabels(headers)
        self.tbl.setRowCount(0)

        for (analyte, unit), mapping in sorted(grp.items()):
            row = self.tbl.rowCount()
            self.tbl.insertRow(row)
            self.tbl.setItem(row, 0, QTableWidgetItem(str(analyte or '')))
            self.tbl.setItem(row, 1, QTableWidgetItem(str(unit or '')))

            plot_rounds, plot_labs, plot_targets, plot_zs = [], [], [], []
            latest_z = None

            for i, p in enumerate(periods):
                data = mapping.get(p, {})
                lab, tgt, z = data.get("lab"), data.get("target"), data.get("z")

                round_name = f"{p[1]}/{p[0]}"
                plot_rounds.append(round_name)

                lab_float = self.dao._to_float(lab) if lab is not None else None
                tgt_float = self.dao._to_float(tgt) if tgt is not None else None
                z_float = self.dao._to_float(z) if z is not None else None

                plot_labs.append(lab_float)
                plot_targets.append(tgt_float)
                plot_zs.append(z_float)

                if z_float is not None: latest_z = z_float

                cell_txt = []
                if lab: cell_txt.append(f"Lab: {lab}")
                if tgt: cell_txt.append(f"TT: {tgt}")
                if z is not None: cell_txt.append(f"Z: {z}")

                display_txt = "\n".join(cell_txt) if cell_txt else "-"
                cell_item = QTableWidgetItem(display_txt)
                cell_item.setTextAlignment(Qt.AlignCenter)

                if z is not None:
                    if abs(z_float) >= 3.0:
                        cell_item.setBackground(QColor("#F8C4C4"))
                    elif abs(z_float) > 2.0:
                        cell_item.setBackground(QColor("#FFF2B2"))
                    else:
                        cell_item.setBackground(QColor("#D6F5D6"))

                self.tbl.setItem(row, 2 + i, cell_item)

            eval_txt, eval_color = "---", "#FFFFFF"
            if latest_z is not None:
                if abs(latest_z) <= 2.0:
                    eval_txt, eval_color = "ĐẠT", "#D6F5D6"
                elif 2.0 < abs(latest_z) < 3.0:
                    eval_txt, eval_color = "CẢNH BÁO", "#FFF2B2"
                else:
                    eval_txt, eval_color = "KHÔNG ĐẠT", "#F8C4C4"

            item_eval = QTableWidgetItem(eval_txt)
            item_eval.setBackground(QColor(eval_color))
            item_eval.setTextAlignment(Qt.AlignCenter)
            self.tbl.setItem(row, 2 + len(periods), item_eval)

            trend_analysis = self.dao.evaluate_trend(plot_zs, plot_rounds)

            trend_item = QTableWidgetItem(trend_analysis.get("message", "OK"))
            if trend_analysis.get("is_error"):
                trend_item.setBackground(QColor("#F8C4C4"))
                trend_item.setForeground(QColor("black"))
            elif trend_analysis.get("trend_warning"):
                trend_item.setBackground(QColor("#FFF2B2"))
                trend_item.setForeground(QColor("red"))
            self.tbl.setItem(row, 2 + len(periods) + 1, trend_item)

            action_item = QTableWidgetItem(trend_analysis.get("actions", "Tiếp tục duy trì"))
            action_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            if trend_analysis.get("is_error"):
                action_item.setBackground(QColor("#FFF0F0"))
            elif trend_analysis.get("trend_warning"):
                action_item.setBackground(QColor("#FFFCE5"))
            else:
                action_item.setBackground(QColor("#F4FCF4"))

            self.tbl.setItem(row, 2 + len(periods) + 2, action_item)

            # 🌟 TẠO NÚT BẤM CHO CỘT "HÀNH ĐỘNG" 🌟
            action_widget = QWidget()
            action_layout = QHBoxLayout(action_widget)
            action_layout.setContentsMargins(4, 4, 4, 4)
            action_layout.setAlignment(Qt.AlignCenter)

            if trend_analysis.get("is_error") or trend_analysis.get("trend_warning"):
                btn_capa = PushButton(FIF.DOCUMENT, "Lập CAPA", self)
                if trend_analysis.get("is_error"):
                    btn_capa.setStyleSheet(
                        "PushButton { background-color: #d32f2f; color: white; border: none; font-weight: bold; } PushButton:hover { background-color: #b71c1c; }")
                else:
                    btn_capa.setStyleSheet(
                        "PushButton { background-color: #f57c00; color: white; border: none; font-weight: bold; } PushButton:hover { background-color: #ef6c00; }")

                btn_capa.clicked.connect(lambda checked=False, r=row: self._open_capa_dialog(r))
                action_layout.addWidget(btn_capa)
            else:
                lbl_ok = BodyLabel("Bỏ qua", self)
                lbl_ok.setStyleSheet("color: #9e9e9e;")
                action_layout.addWidget(lbl_ok)

            self.tbl.setCellWidget(row, len(headers) - 1, action_widget)

            self._plot_data[analyte] = {
                "unit": unit, "rounds": plot_rounds, "labs": plot_labs,
                "targets": plot_targets, "zs": plot_zs
            }

        self.tbl.resizeColumnsToContents()

        if self.tbl.rowCount() > 0:
            self.tbl.selectRow(0)

        InfoBar.success("Thành công", "Đã phân tích toàn bộ dữ liệu.", parent=self)

    def _on_row_selected(self):
        if not HAS_MPL: return
        r = self.tbl.currentRow()
        if r < 0: return

        analyte = self.tbl.item(r, 0).text()
        data = self._plot_data.get(analyte)
        if not data: return

        unit = data['unit']
        self._plot_youden(analyte, unit, data['targets'], data['labs'], data['rounds'])
        self._plot_trend(analyte, unit, data['zs'], data['rounds'])

    def _plot_youden(self, analyte, unit, x_targets, y_labs, rounds):
        self.fig_youden.clear()

        valid_indices = [i for i in range(len(x_targets)) if x_targets[i] is not None and y_labs[i] is not None]
        x = np.array([x_targets[i] for i in valid_indices])
        y = np.array([y_labs[i] for i in valid_indices])
        valid_rounds = [rounds[i] for i in valid_indices]

        if len(x) < 2:
            ax = self.fig_youden.add_subplot(111)
            ax.text(0.5, 0.5, 'Cần ít nhất 2 đợt có đủ KQ Lab & KQ TT để vẽ', ha='center', va='center', color='gray')
            self.canvas_youden.draw()
            self.tbl_stats.setRowCount(0)
            return

        ax = self.fig_youden.add_subplot(111)
        ax.scatter(x, y, color='#005FB8', zorder=3, s=60, label='Dữ liệu', edgecolors='black')

        min_val = min(x.min(), y.min()) * 0.90
        max_val = max(x.max(), y.max()) * 1.10
        ax.plot([min_val, max_val], [min_val, max_val], color='gray', linestyle='--', alpha=0.7, label='Lý tưởng (y=x)')

        A = np.vstack([x, np.ones(len(x))]).T
        m, c = np.linalg.lstsq(A, y, rcond=None)[0]
        ax.plot(x, m * x + c, color='#D32F2F', linewidth=2, alpha=0.8, label=f'Hồi quy (y = {m:.2f}x + {c:.2f})')

        for i, txt in enumerate(valid_rounds):
            ax.annotate(txt, (x[i], y[i]), xytext=(5, 5), textcoords='offset points', fontsize=8)

        ax.set_title(f"HỒI QUY EQA - {analyte}", fontsize=11, fontweight='bold')
        ax.set_xlabel("Giá trị Trung tâm", fontsize=9)
        ax.set_ylabel("Kết quả Lab", fontsize=9)
        ax.legend(loc='best', fontsize=8)
        ax.grid(True, linestyle=':', alpha=0.6)

        correlation_matrix = np.corrcoef(x, y)
        r_squared = correlation_matrix[0, 1] ** 2 if len(correlation_matrix) > 1 else 0
        avg_bias = np.mean(y - x)

        self.tbl_stats.setRowCount(1)
        self.tbl_stats.setItem(0, 0, QTableWidgetItem(f"{m:.3f}"))
        self.tbl_stats.setItem(0, 1, QTableWidgetItem(f"{c:.3f}"))
        self.tbl_stats.setItem(0, 2, QTableWidgetItem(f"{r_squared:.4f}"))
        self.tbl_stats.setItem(0, 3, QTableWidgetItem(str(len(x))))
        self.tbl_stats.setItem(0, 4, QTableWidgetItem(f"{avg_bias:.3f}"))

        if r_squared > 0.95:
            eval_str, color = "Tốt", "#D6F5D6"
        elif r_squared > 0.90:
            eval_str, color = "Khá", "#FFF2B2"
        else:
            eval_str, color = "Kém", "#F8C4C4"

        item_eval = QTableWidgetItem(eval_str)
        item_eval.setBackground(QColor(color))
        self.tbl_stats.setItem(0, 5, item_eval)

        self.fig_youden.tight_layout()
        self.canvas_youden.draw()

    def _plot_trend(self, analyte, unit, zs, rounds):
        self.fig_trend.clear()

        valid_indices = [i for i, v in enumerate(zs) if v is not None]
        if not valid_indices:
            ax = self.fig_trend.add_subplot(111)
            ax.text(0.5, 0.5, 'Không có dữ liệu Z-Score để vẽ', ha='center', va='center', color='gray')
            self.canvas_trend.draw()
            return

        plot_labels = [rounds[i] for i in valid_indices]
        plot_vals = [zs[i] for i in valid_indices]

        ax = self.fig_trend.add_subplot(111)
        ax.axhspan(-2, 2, facecolor='#D6F5D6', alpha=0.4, label='Đạt (|Z| ≤ 2)')
        ax.axhspan(2, 3, facecolor='#FFF2B2', alpha=0.4, label='Cảnh báo (2 < |Z| < 3)')
        ax.axhspan(-3, -2, facecolor='#FFF2B2', alpha=0.4)
        ax.axhspan(3, 5, facecolor='#F8C4C4', alpha=0.4, label='Không đạt (|Z| ≥ 3)')
        ax.axhspan(-5, -3, facecolor='#F8C4C4', alpha=0.4)

        ax.plot(plot_labels, plot_vals, marker="o", markersize=8, color="#005FB8", linewidth=2, linestyle="-")

        max_abs_z = max([abs(v) for v in plot_vals])
        y_limit = max(4, math.ceil(max_abs_z) + 1)
        ax.set_ylim(-y_limit, y_limit)
        ax.axhline(0, color='black', linewidth=1, linestyle='--')

        ax.set_title(f"XU HƯỚNG Z-SCORE - {analyte}", fontsize=11, fontweight='bold')
        ax.set_ylabel("Z-Score", fontsize=9)
        ax.legend(loc="upper left", fontsize=8)
        ax.grid(True, linestyle=":", alpha=0.6)

        self.fig_trend.tight_layout()
        self.canvas_trend.draw()

    def _export_to_excel(self):
        if not pd:
            QMessageBox.warning(self, "Thiếu thư viện", "Vui lòng cài đặt 'pandas' và 'openpyxl'.")
            return
        if self.tbl.rowCount() == 0:
            InfoBar.warning("Trống", "Bảng dữ liệu đang trống.", parent=self)
            return

        headers = [self.tbl.horizontalHeaderItem(i).text() for i in range(self.tbl.columnCount() - 1)]
        rows_data = []
        for r in range(self.tbl.rowCount()):
            row = {}
            for c, h in enumerate(headers):
                cell_text = self.tbl.item(r, c).text() if self.tbl.item(r, c) else ""
                row[h] = cell_text.replace("\n", " | ")
            rows_data.append(row)

        df = pd.DataFrame(rows_data, columns=headers)
        fname, _ = QFileDialog.getSaveFileName(self, "Lưu Excel", "Phan_Tich_So_Sanh_EQA.xlsx", "Excel (*.xlsx)")
        if not fname: return

        try:
            df.to_excel(fname, index=False, engine='openpyxl')
            InfoBar.success("Thành công", f"Đã xuất dữ liệu ra Excel:\n{fname}", parent=self)
        except Exception as e:
            QMessageBox.warning(self, "Lỗi lưu file", str(e))