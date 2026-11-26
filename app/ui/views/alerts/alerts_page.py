# -*- coding: utf-8 -*-
"""
//alerts_page.py
TRANG CẢNH BÁO & GIÁM SÁT TRUNG TÂM
(Giao diện Dashboard kết hợp Cảnh báo + CAPA)
FIXED & UPGRADED:
- Tích hợp Tự động làm mới (Auto-Refresh) 5 phút/lần.
- Tích hợp Thanh Tìm kiếm Thông minh (Smart Search).
- Tích hợp Xuất Báo cáo Giao ban Sáng (Native PDF).
- Sửa lỗi không hiển thị hồ sơ CAPA mức độ nhẹ/trung bình lên bảng.
- [SECURITY] Khóa toàn bộ quyền thao tác (Ghi CAPA, Xử lý, Xuất báo cáo) với VIEWER.
"""
import datetime as dt
import os
from PySide6.QtCore import Qt, Signal, QSize, QTimer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QHeaderView,
    QTableWidgetItem, QAbstractItemView, QFileDialog
)
from PySide6.QtGui import (
    QColor, QTextDocument, QPdfWriter, QPageSize, QPageLayout
)

# --- SERVICES ---
from app.services.alert_service import AlertService
from app.services.capa_service import CapaService

# --- DIALOGS ---
try:
    from app.ui.views.capa.capa_page import CapaDetailDialog
except ImportError:
    try:
        from app.features.capa.capa_page import CapaDetailDialog
    except ImportError:
        pass

# --- FLUENT WIDGETS ---
from qfluentwidgets import (
    PrimaryPushButton, PushButton, FluentIcon as FIF,
    CardWidget, TableWidget, ComboBox, SearchLineEdit,
    StrongBodyLabel, TitleLabel, BodyLabel, CaptionLabel,
    InfoBar, ToolButton
)


# --- HELPER: Tính thời gian ---
def time_ago(date_obj):
    if not date_obj: return ""
    if isinstance(date_obj, str):
        try:
            date_obj = dt.datetime.fromisoformat(date_obj)
        except Exception:
            try:
                date_obj = dt.datetime.strptime(date_obj, "%Y-%m-%d")
            except Exception:
                return str(date_obj)

    if isinstance(date_obj, dt.date) and not isinstance(date_obj, dt.datetime):
        date_obj = dt.datetime.combine(date_obj, dt.datetime.min.time())

    now = dt.datetime.now()
    diff = now - date_obj
    seconds = diff.total_seconds()

    if seconds < 60: return "Vừa xong"
    if seconds < 3600: return f"{int(seconds // 60)} phút trước"
    if seconds < 86400: return f"{int(seconds // 3600)} giờ trước"
    days = int(seconds // 86400)
    if days < 7: return f"{days} ngày trước"
    return date_obj.strftime("%d/%m/%Y")


# --- WIDGET: THẺ THỐNG KÊ (STAT CARD) ---
class StatCard(CardWidget):
    clicked = Signal()

    def __init__(self, icon, title, value, color, parent=None):
        super().__init__(parent)
        self.setFixedHeight(90)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        h = QHBoxLayout(self)
        h.setContentsMargins(24, 0, 24, 0)
        h.setSpacing(20)

        btn_icon = PushButton(icon, "", self)
        btn_icon.setFixedSize(48, 48)
        btn_icon.setIconSize(QSize(24, 24))

        btn_icon.setStyleSheet(f"""
            QPushButton {{ 
                background-color: {color}1A; 
                color: {color}; 
                border: none; 
                border-radius: 24px; 
            }}
        """)
        btn_icon.clicked.connect(self.clicked.emit)

        v = QVBoxLayout()
        v.setSpacing(2)
        v.setAlignment(Qt.AlignmentFlag.AlignVCenter)

        self.lbl_val = TitleLabel(str(value), self)
        self.lbl_val.setStyleSheet(f"color: {color}; font-family: 'Segoe UI Variable Display'; font-size: 28px;")

        self.lbl_title = BodyLabel(title, self)
        self.lbl_title.setTextColor(QColor("#606060"), QColor("#d0d0d0"))

        v.addWidget(self.lbl_val)
        v.addWidget(self.lbl_title)

        h.addWidget(btn_icon)
        h.addLayout(v)
        h.addStretch(1)

    def set_value(self, value):
        self.lbl_val.setText(str(value))

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        self.clicked.emit()


# --- TRANG CHÍNH: ALERTS PAGE ---
class AlertsPage(QWidget):
    def __init__(self, *args, **kwargs):
        # Lấy parent một cách an toàn dù Router truyền kiểu gì
        parent = args[0] if args and isinstance(args[0], QWidget) else kwargs.get('parent')
        super().__init__(parent)
        self.setObjectName("alerts_page")

        # 🌟 "CHIẾU YÊU KÍNH": QUÉT MỌI HƯỚNG ĐỂ TÌM QUYỀN VIEWER 🌟
        self.role = "USER"

        all_vals = [str(a).upper() for a in args] + [str(v).upper() for v in kwargs.values()]
        for val in all_vals:
            if val in ["VIEWER", "ADMIN", "SUPERADMIN", "QA", "TRUONG_KHOA"]:
                self.role = val
                break

        if parent and hasattr(parent, 'role') and parent.role:
            self.role = str(parent.role).upper()

        self.is_viewer = (self.role == "VIEWER")
        # ==========================================================

        self.alert_service = AlertService()
        self.capa_service = CapaService()
        self.dismissed_ids = set()

        self._init_ui()
        self._load_data()
        self._apply_permissions()

        self.auto_refresh_timer = QTimer(self)
        self.auto_refresh_timer.timeout.connect(self._silent_reload)
        self.auto_refresh_timer.start(5 * 60 * 1000)

    def _init_ui(self):
        main = QVBoxLayout(self)
        main.setContentsMargins(30, 30, 30, 30)
        main.setSpacing(24)

        header = QHBoxLayout()
        v_head = QVBoxLayout()
        v_head.setSpacing(4)
        v_head.addWidget(TitleLabel("Trung tâm Cảnh báo & Giám sát", self))
        v_head.addWidget(CaptionLabel(f"Hôm nay: {dt.date.today().strftime('%d tháng %m, %Y')}", self))

        self.btn_export_pdf = PushButton(FIF.PRINT, "Báo cáo Giao ban Sáng", self)
        self.btn_export_pdf.clicked.connect(self._export_morning_briefing)

        self.btn_refresh = PrimaryPushButton(FIF.SYNC, "Cập nhật dữ liệu", self)
        self.btn_refresh.clicked.connect(self._reload_full)

        header.addLayout(v_head)
        header.addStretch(1)
        header.addWidget(self.btn_export_pdf)
        header.addWidget(self.btn_refresh)
        main.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(16)

        self.card_total = StatCard(FIF.FOLDER, "Tổng Hồ sơ CAPA", "0", "#0078d4")
        self.card_open = StatCard(FIF.SYNC, "Đang xử lý", "0", "#ffaa00")
        self.card_overdue = StatCard(FIF.CALENDAR, "Đã quá hạn", "0", "#d13438")
        self.card_risk = StatCard(FIF.INFO, "Rủi ro Cao", "0", "#ea4300")

        self.card_total.clicked.connect(lambda: self._quick_filter("Tất cả"))
        self.card_overdue.clicked.connect(lambda: self._quick_filter("Hồ sơ tồn (CAPA)"))

        cards.addWidget(self.card_total)
        cards.addWidget(self.card_open)
        cards.addWidget(self.card_overdue)
        cards.addWidget(self.card_risk)
        main.addLayout(cards)

        v_table = QVBoxLayout()
        v_table.setSpacing(10)

        h_tbl = QHBoxLayout()
        h_tbl.setSpacing(12)
        h_tbl.addWidget(StrongBodyLabel("🔥 Tiêu điểm cần xử lý gấp (Cảnh báo & Hồ sơ)", self))
        h_tbl.addStretch()

        self.txt_search = SearchLineEdit(self)
        self.txt_search.setPlaceholderText("Tìm theo Xét nghiệm, nội dung...")
        self.txt_search.setFixedWidth(250)
        self.txt_search.textChanged.connect(self._filter_table_ui)
        h_tbl.addWidget(self.txt_search)

        self.cb_filter = ComboBox(self)
        self.cb_filter.addItems(["Tất cả", "Sự cố mới (Alerts)", "Hồ sơ tồn (CAPA)"])
        self.cb_filter.currentIndexChanged.connect(self._load_data)
        h_tbl.addWidget(BodyLabel("Lọc dạng:", self))
        h_tbl.addWidget(self.cb_filter)

        v_table.addLayout(h_tbl)

        self.table = TableWidget(self)
        self.table.setBorderVisible(True)
        self.table.setBorderRadius(8)
        self.table.setWordWrap(False)
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ["Mức độ", "Loại", "Nội dung / Tiêu đề", "Đối tượng / Phụ trách", "Thời gian", "Hành động"])

        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        self.table.setColumnWidth(0, 110)
        self.table.setColumnWidth(1, 140)
        self.table.setColumnWidth(2, 400)
        self.table.setColumnWidth(3, 200)
        self.table.setColumnWidth(4, 120)
        self.table.horizontalHeader().setStretchLastSection(True)

        v_table.addWidget(self.table)
        main.addLayout(v_table)

    def _apply_permissions(self):
        """🌟 HÀM TÀNG HÌNH NÚT NẾU LÀ VIEWER 🌟"""
        if getattr(self, 'is_viewer', False):
            # Ẩn nút Xuất báo cáo giao ban
            self.btn_export_pdf.setVisible(False)

            # Quét bảo mật toàn cục (nếu có)
            try:
                from app.utils.security_ui import SecurityUI
                SecurityUI.enforce_viewer_mode(self)
            except ImportError:
                pass

    def _silent_reload(self):
        self._load_data()

    def _reload_full(self):
        self.dismissed_ids.clear()
        self._load_data()
        InfoBar.success("Đã làm mới", "Dữ liệu Dashboard đã được cập nhật.", parent=self)

    def _quick_filter(self, mode):
        self.cb_filter.setCurrentText(mode)

    def _load_data(self):
        all_capas = self.capa_service.get_all_capas(None)

        count_total = len(all_capas)
        count_open = 0
        count_overdue = 0
        count_high_risk = 0

        today = dt.date.today()
        urgent_capas = []

        for c in all_capas:
            st = c.get("status", "Đang mở")
            risk = c.get("risk_level", "Trung bình")
            due_str = c.get("due_date", "")

            if st != "Đã đóng": count_open += 1

            if risk in ["Nghiêm trọng", "Cao", "Critical", "High"] and st != "Đã đóng":
                count_high_risk += 1

            is_overdue = False
            if due_str and st != "Đã đóng":
                try:
                    if dt.datetime.strptime(due_str, "%Y-%m-%d").date() < today:
                        count_overdue += 1
                        is_overdue = True
                except Exception:
                    pass

            if st != "Đã đóng":
                c['source_type'] = 'CAPA'
                c['sort_date'] = due_str
                c['is_overdue'] = is_overdue
                urgent_capas.append(c)

        self.card_total.set_value(count_total)
        self.card_open.set_value(count_open)
        self.card_overdue.set_value(count_overdue)
        self.card_risk.set_value(count_high_risk)

        raw_alerts = self.alert_service.get_all_alerts()
        active_alerts = []
        for a in raw_alerts:
            uid = f"{a.get('result_id')}_{a.get('name')}"
            if uid not in self.dismissed_ids:
                a['source_type'] = 'ALERT'
                a['sort_date'] = a.get('date', '')
                active_alerts.append(a)

        final_list = []
        mode = self.cb_filter.currentText()

        if mode in ["Tất cả", "Sự cố mới (Alerts)"]:
            final_list.extend(active_alerts)
        if mode in ["Tất cả", "Hồ sơ tồn (CAPA)"]:
            final_list.extend(urgent_capas)

        # Sắp xếp: Cảnh báo nghiêm trọng và ngày cũ lên trước
        final_list.sort(key=lambda x: (
            0 if x.get('level') == 'critical' or x.get('risk_level') in ['Nghiêm trọng', 'Cao', 'Critical',
                                                                         'High'] or x.get('is_overdue') else 1,
            x.get('sort_date', '')
        ))

        self.table.setRowCount(0)
        for i, item in enumerate(final_list):
            self.table.insertRow(i)
            self._render_row(i, item)

        self._filter_table_ui()

    def _render_row(self, row, item):
        source = item.get('source_type')

        if source == 'ALERT':
            is_crit = (item.get('level') == 'critical')
            level_text = "Nghiêm trọng" if is_crit else "Cảnh báo"
        else:
            is_crit = (item.get('risk_level') in ['Nghiêm trọng', 'Cao', 'Critical', 'High'] or item.get('is_overdue'))
            # Phiên dịch Rủi ro tiếng Anh cũ sang Tiếng Việt để hiển thị
            rl = item.get('risk_level', '')
            if rl == 'Critical':
                rl = 'Nghiêm trọng'
            elif rl == 'High':
                rl = 'Cao'
            elif rl == 'Medium':
                rl = 'Trung bình'

            level_text = "Quá hạn" if item.get('is_overdue') else rl

        bg = "#f8d7da" if is_crit else "#fff3cd"
        fg = "#721c24" if is_crit else "#856404"
        self._set_badge(row, 0, level_text, bg, fg)

        type_str = item.get('type') if source == 'ALERT' else "Hồ sơ CAPA"
        self.table.setItem(row, 1, QTableWidgetItem(type_str))

        msg = item.get('message') if source == 'ALERT' else item.get('title')
        self.table.setItem(row, 2, QTableWidgetItem(msg))

        target = item.get('name') if source == 'ALERT' else item.get('owner')
        self.table.setItem(row, 3, QTableWidgetItem(target))

        date_val = item.get('date') if source == 'ALERT' else item.get('due_date')
        self.table.setItem(row, 4, QTableWidgetItem(time_ago(date_val)))

        self._set_action_buttons(row, 5, item, source)

    def _set_badge(self, row, col, text, bg, fg):
        container = QWidget()
        l = QHBoxLayout(container)
        l.setContentsMargins(5, 5, 5, 5)
        l.setAlignment(Qt.AlignmentFlag.AlignLeft)

        lbl = PushButton(text, self)
        lbl.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: none; border-radius: 4px; padding: 4px 8px; font-weight: bold;")
        lbl.setFixedHeight(26)
        l.addWidget(lbl)
        self.table.setCellWidget(row, col, container)

    def _set_action_buttons(self, row, col, item, source):
        container = QWidget()
        l = QHBoxLayout(container)
        l.setContentsMargins(0, 2, 0, 2)
        l.setSpacing(8)
        l.setAlignment(Qt.AlignmentFlag.AlignLeft)

        # 🌟 NẾU LÀ VIEWER: KHÔNG RENDER NÚT THAO TÁC NÀO CẢ 🌟
        if not getattr(self, 'is_viewer', False):
            if source == 'ALERT':
                btn1 = PrimaryPushButton(FIF.EDIT, "Ghi CAPA", self)
                btn1.setFixedWidth(110)
                btn1.clicked.connect(lambda: self._open_create_capa(item))
                l.addWidget(btn1)

                btn2 = ToolButton(FIF.CLOSE, self)
                btn2.setToolTip("Bỏ qua cảnh báo này")
                btn2.clicked.connect(lambda: self._dismiss_alert(item))
                l.addWidget(btn2)

            else:
                btn1 = PushButton(FIF.VIEW, "Xử lý ngay", self)
                btn1.setFixedWidth(110)
                btn1.clicked.connect(lambda: self._open_edit_capa(item))
                l.addWidget(btn1)

        self.table.setCellWidget(row, col, container)

    def _filter_table_ui(self):
        txt = self.txt_search.text().lower()
        for r in range(self.table.rowCount()):
            cell_msg = self.table.item(r, 2).text().lower() if self.table.item(r, 2) else ""
            cell_target = self.table.item(r, 3).text().lower() if self.table.item(r, 3) else ""

            if txt in cell_msg or txt in cell_target:
                self.table.setRowHidden(r, False)
            else:
                self.table.setRowHidden(r, True)

    def _export_morning_briefing(self):
        if self.table.rowCount() == 0:
            InfoBar.warning("Trống", "Không có dữ liệu nào để xuất báo cáo.", parent=self)
            return

        path, _ = QFileDialog.getSaveFileName(self, "Lưu Báo cáo Giao ban",
                                              f"BaoCao_GiaoBan_{dt.date.today().strftime('%Y%m%d')}.pdf", "PDF (*.pdf)")
        if not path: return

        html = f"""
        <h1 style='text-align: center; font-family: Arial;'>BÁO CÁO GIAO BAN KHOA XÉT NGHIỆM</h1>
        <h3 style='text-align: center; font-family: Arial;'>Tiêu điểm sự cố & Cảnh báo (Ngày: {dt.date.today().strftime('%d/%m/%Y')})</h3>
        <table border='1' cellspacing='0' cellpadding='6' width='100%' style='border-collapse: collapse; font-family: Arial; font-size: 12px;'>
            <tr style='background-color: #005FB8; color: white;'>
                <th>Mức độ</th>
                <th>Loại</th>
                <th>Nội dung / Tiêu đề</th>
                <th>Đối tượng / Phụ trách</th>
                <th>Thời gian</th>
            </tr>
        """
        for row in range(self.table.rowCount()):
            if self.table.isRowHidden(row): continue

            container = self.table.cellWidget(row, 0)
            btn = container.findChild(PushButton) if container else None
            lvl = btn.text() if btn else ""

            type_ = self.table.item(row, 1).text() if self.table.item(row, 1) else ""
            msg = self.table.item(row, 2).text() if self.table.item(row, 2) else ""
            tgt = self.table.item(row, 3).text() if self.table.item(row, 3) else ""
            time_ = self.table.item(row, 4).text() if self.table.item(row, 4) else ""

            html += f"<tr><td>{lvl}</td><td>{type_}</td><td>{msg}</td><td>{tgt}</td><td>{time_}</td></tr>"

        html += "</table>"

        doc = QTextDocument()
        doc.setHtml(html)

        writer = QPdfWriter(path)
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageOrientation(QPageLayout.Orientation.Landscape)
        writer.setResolution(300)

        try:
            doc.print_(writer)
            InfoBar.success("Thành công", "Đã xuất báo cáo Giao ban PDF.", parent=self)
            os.startfile(path)
        except Exception as e:
            InfoBar.error("Lỗi xuất PDF", str(e), parent=self)

    def _open_create_capa(self, alert_item):
        prefill = {
            "title": f"Sự cố: {alert_item.get('name')}",
            "source": "Lỗi Nội kiểm (IQC)" if "Westgard" in alert_item.get('type', '') else "Đánh giá rủi ro",
            "description": f"Cảnh báo hệ thống:\n- {alert_item.get('message', '')}\n- Thời gian: {alert_item.get('date')}",
            "risk_level": "Nghiêm trọng" if alert_item.get('level') == 'critical' else "Cao",
            "owner": "Chưa phân công",
            "status": "Đang mở",
            "due_date": dt.date.today().strftime("%Y-%m-%d")
        }

        # Truyền thêm biến is_viewer vào để Form an toàn 100%
        dlg = CapaDetailDialog(self, prefill, is_viewer=getattr(self, 'is_viewer', False))
        if dlg.exec():
            InfoBar.success("Đã ghi nhận", "Hồ sơ CAPA mới đã được tạo từ cảnh báo.", parent=self)
            self._dismiss_alert(alert_item)
            self._load_data()

    def _open_edit_capa(self, capa_item):
        # Truyền thêm biến is_viewer để khóa form Edit nếu mở lên
        dlg = CapaDetailDialog(self, capa_item, is_viewer=getattr(self, 'is_viewer', False))
        if dlg.exec():
            self._load_data()

    def _dismiss_alert(self, item):
        uid = f"{item.get('result_id')}_{item.get('name')}"
        self.dismissed_ids.add(uid)
        self._load_data()