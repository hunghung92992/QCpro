# -*- coding: utf-8 -*-
import datetime as dt
import traceback

from PySide6.QtCore import Qt, QRectF, QPointF, QDate, QSize
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QHeaderView,
    QTableWidgetItem, QAbstractItemView, QFileDialog, QScrollArea
)
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QBrush

from qfluentwidgets import (
    PrimaryPushButton, PushButton, CalendarPicker, ComboBox,
    FluentIcon as FIF, CardWidget, TableWidget,
    StrongBodyLabel, TitleLabel, BodyLabel, CaptionLabel,
    InfoBar, SimpleCardWidget
)

from app.core.database_orm import SessionLocal
from sqlalchemy import text

try:
    from app.services.report_service import ReportService
except ImportError:
    ReportService = None


class NativeBarChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 250)
        self.data_x = []
        self.data_y = []
        self.bar_color = QColor("#005fb8")

    def set_data(self, x, y):
        self.data_x = x
        self.data_y = y
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()

        if not self.data_y:
            painter.setPen(Qt.GlobalColor.black)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Không có dữ liệu hiển thị")
            return

        w, h = rect.width() - 60, rect.height() - 60
        max_val = max(self.data_y) if max(self.data_y) > 0 else 1
        count = len(self.data_x)
        if count == 0: return

        step_x = w / count
        bar_w = min(step_x * 0.6, 40)

        painter.setPen(QPen(Qt.GlobalColor.gray, 1))
        painter.drawLine(40, int(rect.height() - 30), int(rect.width() - 20), int(rect.height() - 30))

        painter.setBrush(QBrush(self.bar_color))
        painter.setPen(Qt.PenStyle.NoPen)

        for i, val in enumerate(self.data_y):
            bar_h = (val / max_val) * h
            x_pos = 40 + i * step_x + (step_x - bar_w) / 2
            y_pos = rect.height() - 30 - bar_h
            painter.drawRect(QRectF(x_pos, y_pos, bar_w, bar_h))

            painter.setPen(Qt.GlobalColor.black)
            lbl = str(self.data_x[i])
            if len(lbl) > 5: lbl = lbl[-5:]
            painter.drawText(QRectF(40 + i * step_x, rect.height() - 25, step_x, 20), Qt.AlignmentFlag.AlignCenter, lbl)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(self.bar_color))


class NativeDonutChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(250, 250)
        self.data = {}
        self.colors = [QColor("#0078d4"), QColor("#107c10"), QColor("#d13438"), QColor("#ffaa00")]
        self.total = 0

    def set_data(self, d):
        self.data = d
        self.total = sum(d.values())
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()

        if not self.data or self.total == 0:
            painter.setPen(Qt.GlobalColor.black)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "Chưa có dữ liệu")
            return

        size = min(rect.width(), rect.height() - 60)
        cx, cy = rect.width() / 2, (rect.height() - 60) / 2 + 10
        angle = 90 * 16

        for i, (k, v) in enumerate(self.data.items()):
            if v == 0: continue
            span = -(v / self.total) * 360 * 16
            painter.setBrush(QBrush(self.colors[i % 4]))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPie(int(cx - size * 0.4), int(cy - size * 0.4), int(size * 0.8), int(size * 0.8), int(angle),
                            int(span))
            angle += span

        painter.setBrush(QBrush(Qt.GlobalColor.white))
        painter.drawEllipse(QPointF(cx, cy), size * 0.25, size * 0.25)

        ly = cy + size * 0.4 + 20
        lx = 20
        painter.setFont(QFont("Segoe UI", 9))
        for i, (k, v) in enumerate(self.data.items()):
            painter.setBrush(QBrush(self.colors[i % 4]))
            painter.drawRect(int(lx), int(ly), 10, 10)
            painter.setPen(Qt.GlobalColor.black)
            painter.drawText(int(lx + 15), int(ly + 9), f"{k} ({v})")
            lx += 80


class KPICard(CardWidget):
    def __init__(self, icon, title, value, color, parent=None):
        super().__init__(parent)
        self.setFixedHeight(80)
        h = QHBoxLayout(self)
        h.setContentsMargins(15, 10, 15, 10)

        btn = PushButton(icon, "", self)
        btn.setFixedSize(40, 40)
        btn.setIconSize(QSize(20, 20))
        btn.setStyleSheet(f"background-color: {color}; border: none; border-radius: 20px; color: white;")

        v = QVBoxLayout()
        v.setSpacing(0)
        self.val = TitleLabel(str(value), self)
        self.val.setStyleSheet(f"color: {color}; font-size: 18px;")
        v.addWidget(self.val)
        v.addWidget(CaptionLabel(title, self))

        h.addWidget(btn)
        h.addSpacing(10)
        h.addLayout(v)
        h.addStretch(1)

    def update_value(self, v):
        self.val.setText(str(v))


class ReportPage(QWidget):
    def __init__(self, parent=None, **kwargs):
        super().__init__(parent)
        self.setObjectName("ReportPage")

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("background: transparent;")

        self.content = QWidget()
        self.content.setStyleSheet("background: transparent;")
        self.scroll.setWidget(self.content)
        self.main_layout.addWidget(self.scroll)

        self.service = ReportService() if ReportService else None

        self._setup_content()

        try:
            self._load_departments()
            if self.service:
                self._load_data()
        except Exception as e:
            print(f"ERROR: {e}")

    def _setup_content(self):
        self.vbox = QVBoxLayout(self.content)
        self.vbox.setContentsMargins(30, 20, 30, 40)
        self.vbox.setSpacing(20)

        title = TitleLabel("Báo cáo Tổng hợp", self.content)
        sub = CaptionLabel("Phân tích dữ liệu hệ thống Lab", self.content)
        self.vbox.addWidget(title)
        self.vbox.addWidget(sub)

        f_card = CardWidget(self.content)
        fh = QHBoxLayout(f_card)

        self.cb_dept = ComboBox(self.content)
        self.cb_dept.addItem("Tất cả")
        self.cb_dept.setFixedWidth(150)

        self.d_start = CalendarPicker(self.content)
        self.d_start.setDate(QDate.currentDate().addDays(-30))

        self.d_end = CalendarPicker(self.content)
        self.d_end.setDate(QDate.currentDate())

        btn_run = PrimaryPushButton(FIF.SYNC, "Phân tích", self.content)
        btn_run.clicked.connect(self._load_data)

        btn_pdf = PushButton(FIF.PRINT, "Xuất PDF", self.content)
        btn_pdf.clicked.connect(self._export_pdf)

        btn_excel = PushButton(FIF.DOWNLOAD, "Xuất Excel (ISO)", self.content)
        btn_excel.clicked.connect(self._export_excel_iso)

        fh.addWidget(BodyLabel("Khoa:", self.content))
        fh.addWidget(self.cb_dept)
        fh.addWidget(BodyLabel("Từ:", self.content))
        fh.addWidget(self.d_start)
        fh.addWidget(BodyLabel("Đến:", self.content))
        fh.addWidget(self.d_end)
        fh.addWidget(btn_run)
        fh.addWidget(btn_pdf)
        fh.addWidget(btn_excel)
        self.vbox.addWidget(f_card)

        kpi_box = QHBoxLayout()
        self.kpi_iqc = KPICard(FIF.COMPLETED, "Tỷ lệ Đạt IQC", "0%", "#107c10", self.content)
        self.kpi_capa = KPICard(FIF.INFO, "Sự cố Mở", "0", "#d13438", self.content)
        self.kpi_eqa = KPICard(FIF.GLOBE, "EQA Đạt", "0%", "#0078d4", self.content)
        self.kpi_dev = KPICard(FIF.TILES, "Bảo trì", "0", "#605e5c", self.content)
        kpi_box.addWidget(self.kpi_iqc)
        kpi_box.addWidget(self.kpi_capa)
        kpi_box.addWidget(self.kpi_eqa)
        kpi_box.addWidget(self.kpi_dev)
        self.vbox.addLayout(kpi_box)

        chart_layout = QHBoxLayout()

        c1 = SimpleCardWidget(self.content)
        v1 = QVBoxLayout(c1)
        v1.addWidget(StrongBodyLabel("Xu hướng mẫu IQC", self.content))
        self.chart1 = NativeBarChart(self.content)
        v1.addWidget(self.chart1)

        c2 = SimpleCardWidget(self.content)
        v2 = QVBoxLayout(c2)
        v2.addWidget(StrongBodyLabel("Tình trạng CAPA", self.content))
        self.chart2 = NativeDonutChart(self.content)
        v2.addWidget(self.chart2)

        chart_layout.addWidget(c1, 2)
        chart_layout.addWidget(c2, 1)
        self.vbox.addLayout(chart_layout)

        self.vbox.addWidget(StrongBodyLabel("Thống kê Chỉ số Chất lượng", self.content))
        self.table = TableWidget(self.content)
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(["Xét nghiệm", "Level", "Số Mẫu (N)", "Mean", "SD", "CV (%)", "Số lỗi"])

        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        self.table.setMinimumHeight(300)
        self.vbox.addWidget(self.table)

    def _load_departments(self):
        if self.service and hasattr(self.service, 'get_departments'):
            depts = self.service.get_departments()
            for d in depts:
                self.cb_dept.addItem(d)

    def _load_data(self):
        if not self.service: return

        s = self.d_start.getDate().toString(Qt.DateFormat.ISODate)
        e = self.d_end.getDate().toString(Qt.DateFormat.ISODate)
        dept = self.cb_dept.currentText()

        try:
            iqc = self.service.get_iqc_summary(s, e, dept)
            equip = self.service.get_equipment_summary()

            self.kpi_iqc.update_value(f"{iqc.get('rate', 0)}%")
            self.kpi_dev.update_value(equip.get('maintenance', 0))

            trend = self.service.get_iqc_trend(s, e)
            if trend is not None and not trend.empty:
                self.chart1.set_data(trend['date'].tolist(), trend['count'].tolist())

            session = SessionLocal()
            try:
                sql_capa = text("""
                    SELECT status, COUNT(*) 
                    FROM audit_capas 
                    WHERE date(ts_utc) BETWEEN :s AND :e 
                    GROUP BY status
                """)
                capa_rows = session.execute(sql_capa, {"s": s, "e": e}).fetchall()

                capa_open = 0
                capa_closed = 0
                for r in capa_rows:
                    st = r[0]
                    cnt = r[1]
                    if st in ["Đã đóng", "Closed"]:
                        capa_closed += cnt
                    else:
                        capa_open += cnt

                self.kpi_capa.update_value(str(capa_open))
                self.chart2.set_data({"Đã đóng": capa_closed, "Đang xử lý": capa_open})

                sql_eqa = text("""
                    SELECT status, COUNT(*) 
                    FROM eqa_tasks 
                    WHERE date(created_at) BETWEEN :s AND :e 
                    GROUP BY status
                """)
                eqa_rows = session.execute(sql_eqa, {"s": s, "e": e}).fetchall()

                eqa_total = 0
                eqa_done = 0
                for r in eqa_rows:
                    st = r[0]
                    cnt = r[1]
                    eqa_total += cnt
                    if st in ["Đã nộp", "DONE"]:
                        eqa_done += cnt

                eqa_rate = round((eqa_done / eqa_total * 100), 1) if eqa_total > 0 else 0
                self.kpi_eqa.update_value(f"{eqa_rate}%")

            except Exception as db_ex:
                print(f"Lỗi truy vấn DB trực tiếp: {db_ex}")
            finally:
                session.close()

            stats = self.service.get_monthly_statistics(s, e, dept)

            self.table.setRowCount(0)
            for i, r in enumerate(stats):
                self.table.insertRow(i)

                self.table.setItem(i, 0, QTableWidgetItem(str(r['test_code'])))
                self.table.setItem(i, 1, QTableWidgetItem(str(r['level'])))
                self.table.setItem(i, 2, QTableWidgetItem(str(r['N'])))
                self.table.setItem(i, 3, QTableWidgetItem(str(r['mean'])))
                self.table.setItem(i, 4, QTableWidgetItem(str(r['sd'])))

                cv_item = QTableWidgetItem(str(r['cv']))
                if r['cv'] > 5.0:
                    cv_item.setForeground(QColor("#d13438"))
                    # 🌟 Đã sửa lỗi gạch vàng Enum PySide6 🌟
                    cv_item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                self.table.setItem(i, 5, cv_item)

                err_item = QTableWidgetItem(str(r['errors']))
                if r['errors'] > 0:
                    err_item.setForeground(QColor("#d13438"))
                    err_item.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                self.table.setItem(i, 6, err_item)

        except Exception as ex:
            print(f"Data Load Error: {ex}")
            traceback.print_exc()

    def _export_pdf(self):
        if not self.service: return
        path, _ = QFileDialog.getSaveFileName(self, "Lưu PDF", "Report.pdf", "PDF (*.pdf)")
        if path:
            s = self.d_start.getDate().toString(Qt.DateFormat.ISODate)
            e = self.d_end.getDate().toString(Qt.DateFormat.ISODate)
            data = self.service.get_iqc_details_raw(s, e, self.cb_dept.currentText())
            meta = {"date_from": s, "date_to": e, "department": self.cb_dept.currentText()}

            if self.service.export_pdf_report(path, data, meta):
                InfoBar.success("Thành công", f"Đã xuất file tại {path}", parent=self)
            else:
                InfoBar.error("Lỗi", "Không thể tạo PDF", parent=self)

    def _export_excel_iso(self):
        if not self.service: return

        default_name = f"IQC_ISO_{dt.datetime.now().strftime('%Y%m')}.xlsx"
        path, _ = QFileDialog.getSaveFileName(self, "Lưu báo cáo Excel", default_name, "Excel Files (*.xlsx)")

        if path:
            s = self.d_start.getDate().toString(Qt.DateFormat.ISODate)
            e = self.d_end.getDate().toString(Qt.DateFormat.ISODate)
            dept = self.cb_dept.currentText()

            success = self.service.export_monthly_iqc(dept, s, e, path)

            if success:
                InfoBar.success("Thành công", f"Đã xuất báo cáo ISO tại:\n{path}", parent=self)
                import os
                os.startfile(path)
            else:
                InfoBar.error("Lỗi", "Có lỗi xảy ra khi tạo file Excel.", parent=self)


ReportsPage = ReportPage