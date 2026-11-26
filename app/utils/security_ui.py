# -*- coding: utf-8 -*-
"""
app/utils/security_ui.py
Công cụ quản lý phân quyền giao diện tự động.
"""
from PySide6.QtWidgets import QWidget, QPushButton, QTableWidget, QAbstractItemView


class SecurityUI:
    @staticmethod
    def enforce_viewer_mode(parent_widget: QWidget):
        """
        Quét đệ quy toàn bộ giao diện và tự động tước quyền chỉnh sửa nếu người dùng là VIEWER.
        Chỉ cần gọi hàm này ở cuối _build_ui() của bất kỳ trang nào.
        """
        # 1. Danh sách "từ khóa tử thần" (Các nút làm thay đổi Database)
        action_keywords = [
            "lưu", "save", "thêm", "add", "xoá", "xóa", "delete", "sửa", "edit",
            "nhập", "import", "tạo", "create", "cập nhật", "update", "duyệt", "approve", "clone"
        ]

        # 2. Danh sách "từ khóa an toàn" (VIEWER được phép dùng)
        safe_keywords = [
            "xuất", "export", "lọc", "tìm kiếm", "tải lại", "refresh", "xem", "view", "chi tiết"
        ]

        # --- A. QUÉT VÀ ẨN CÁC NÚT BẤM (BUTTONS) ---
        for btn in parent_widget.findChildren(QPushButton):
            text = btn.text().lower()

            # Kiểm tra xem nút có chứa từ khóa hành động không
            is_action_btn = any(k in text for k in action_keywords)
            is_safe_btn = any(k in text for k in safe_keywords)

            # Nếu là nút thao tác dữ liệu VÀ không chứa chữ an toàn (như "Xuất Excel")
            if is_action_btn and not is_safe_btn:
                btn.setVisible(False)  # Ẩn nút đi cho giao diện sạch sẽ

        # --- B. QUÉT VÀ KHÓA TOÀN BỘ BẢNG (TABLES) ---
        for table in parent_widget.findChildren(QTableWidget):
            # Cấm đúp chuột vào bảng để sửa text
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)