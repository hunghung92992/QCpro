# -*- coding: utf-8 -*-
"""
app/services/sync_manager.py
Orchestration: Quản lý luồng chạy ngầm (QThread) và điều phối SyncService.
FIXED: Tích hợp đọc cấu hình Công tắc Bật/Tắt Server (Offline Mode).
"""
import logging
import json
import os
from PySide6.QtCore import QThread, Signal

from app.services.sync_service import SyncService
from app.core.path_manager import PathManager

logger = logging.getLogger(__name__)


class SyncManager(QThread):
    # Các tín hiệu (Signals) bắn ra để UI cập nhật
    sync_started = Signal()
    sync_finished = Signal(bool, str)  # (Success, Message)
    sync_progress = Signal(str)  # Log realtime cho giao diện
    sync_stats = Signal(int, int)  # (Pushed Count, Pulled Count)

    # 🌟 THÊM SIGNAL BÁO TRẠNG THÁI OFFLINE CHO TRANG TỔNG QUAN 🌟
    sync_status = Signal(int, str)  # (Status Code, Message) - Giống hàm update_sync_status_ui của em

    def __init__(self, parent=None, interval_seconds=30):
        super().__init__(parent)
        self.interval = interval_seconds
        self._is_running = False
        self.sync_service = SyncService()

    def _is_sync_enabled(self) -> bool:
        """Đọc config.json để kiểm tra xem Công tắc Server có đang Bật không"""
        config_path = PathManager.get_config_path()
        if not os.path.exists(config_path):
            return False  # Mặc định là Tắt nếu không có file

        try:
            from PySide6.QtCore import QSettings
            settings = QSettings("NguyenHung", "QCLabManager")
            # Đọc cờ enable_server_sync, mặc định là false
            val = settings.value("enable_server_sync", "false")
            return str(val).lower() == "true"
        except Exception as e:
            logger.error(f"Lỗi đọc cấu hình đồng bộ: {e}")
            return False

    def run(self):
        """Vòng lặp vĩnh cửu chạy ngầm, gọi mỗi X giây."""
        self._is_running = True
        logger.info(f"🔄 [SyncManager] Thread đã khởi động (Chu kỳ {self.interval}s).")

        while self._is_running and not self.isInterruptionRequested():

            # 🌟 TRẠM KIỂM SOÁT CÔNG TẮC 🌟
            if not self._is_sync_enabled():
                # Bắn tín hiệu Offline cho giao diện (Status Code: 0 - Ngừng hoạt động)
                self.sync_status.emit(0, "Đã tắt tính năng đồng bộ Server (Offline Mode)")

                # Ngủ chờ chu kỳ tiếp theo mà KHÔNG gọi push/pull
                self._sleep_with_interrupt(self.interval)
                continue

            # NẾU CÔNG TẮC BẬT, TIẾN HÀNH ĐỒNG BỘ BÌNH THƯỜNG
            self.sync_started.emit()
            self.sync_status.emit(1, "Đang kết nối Server...")  # Status Code: 1 - Đang kết nối
            self.sync_progress.emit("Đang kiểm tra kết nối API Server...")

            try:
                # 1. Thực hiện PUSH
                self.sync_progress.emit("Đang đẩy dữ liệu lên Server...")
                push_ok, push_count, push_errors = self.sync_service.push_changes()

                if self.isInterruptionRequested():
                    break

                    # 2. Thực hiện PULL
                self.sync_progress.emit("Đang lấy dữ liệu mới từ Server...")
                pull_ok, pull_count, pull_errors = self.sync_service.pull_changes()

                if self.isInterruptionRequested():
                    break

                    # Emit thống kê cho UI
                self.sync_stats.emit(push_count, pull_count)

                # Đánh giá tổng thể
                if push_ok and pull_ok:
                    msg = f"Hoàn tất! Đẩy: {push_count} | Kéo: {pull_count}"
                    self.sync_finished.emit(True, msg)
                    self.sync_status.emit(2, msg)  # Status Code: 2 - Đồng bộ OK
                else:
                    err_msg = "Lỗi "
                    if not push_ok: err_msg += f"Push: {push_errors} "
                    if not pull_ok: err_msg += f"Pull: {pull_errors}"
                    self.sync_finished.emit(False, err_msg)
                    self.sync_status.emit(3, "Mất kết nối hoặc sai thông tin Server")  # Status Code: 3 - Lỗi mạng

            except Exception as e:
                logger.error(f"❌ [SyncManager] Crash Exception: {e}")
                self.sync_finished.emit(False, f"Lỗi nghiêm trọng: {e}")
                self.sync_status.emit(3, "Lỗi kết nối nghiêm trọng")

            # Nghỉ ngơi chờ chu kỳ tiếp theo
            self._sleep_with_interrupt(self.interval)

        logger.info("🛑 [SyncManager] Thread đã dừng hoàn toàn.")

    def _sleep_with_interrupt(self, seconds: int):
        """Hàm ngủ an toàn, có thể ngắt ngang lập tức nếu nhận lệnh tắt app"""
        for _ in range(seconds):
            if (not self._is_running) or self.isInterruptionRequested():
                break
            self.msleep(1000)

    def stop(self, timeout_ms: int = 2500):
        """Dừng QThread an toàn chuẩn mực."""
        logger.info("⏳ [SyncManager] Nhận lệnh dừng. Đang đợi luồng đồng bộ kết thúc...")
        self._is_running = False
        self.requestInterruption()
        self.quit()

        if not self.wait(timeout_ms):
            logger.warning("⚠️ [SyncManager] Luồng không tự dừng kịp, tiến hành terminate().")
            self.terminate()
            self.wait(1000)