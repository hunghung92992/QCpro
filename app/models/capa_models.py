# -*- coding: utf-8 -*-
"""
app/models/capa_models.py
(PHASE 7.3 - CHUẨN HÓA ORM) Model Database cho Báo cáo Khắc phục - Phòng ngừa (CAPA)
FIXED: Đồng bộ 100% với cấu trúc bảng audit_capas hiện tại của Database.
"""
from sqlalchemy import Column, String, Text, Integer
from app.core.database_orm import Base
import uuid


def generate_uuid():
    return str(uuid.uuid4())


class CapaReport(Base):
    # 🌟 BẮT BUỘC PHẢI GIỮ TÊN BẢNG NÀY ĐỂ KHÔNG SẬP CÁC MODULE KHÁC 🌟
    __tablename__ = "audit_capas"

    id = Column(Integer, primary_key=True, autoincrement=True)
    guid = Column(String, unique=True, index=True, default=generate_uuid)

    # Mã hiển thị chuẩn (VD: CP-20260406-001)
    capa_id = Column(String, unique=True, index=True)

    # ID của kết quả IQC hoặc EQA bị lỗi (nếu có)
    result_id = Column(Integer, nullable=True)

    # --- THÔNG TIN NGUỒN GỐC & ĐÁNH GIÁ RỦI RO ---
    source = Column(String)  # Nguồn gốc (IQC, EQA, Audit...)
    title = Column(String)  # Tiêu đề tóm tắt
    risk_level = Column(String)  # Mức độ rủi ro (Trung bình, Cao, Nghiêm trọng)
    status = Column(String)  # Trạng thái (Đang mở, Đã đóng...)
    owner = Column(String)  # Người phụ trách giải quyết
    due_date = Column(String)  # Hạn chót xử lý (YYYY-MM-DD)

    # --- NỘI DUNG CAPA (Khớp 100% với giao diện nhập liệu) ---
    description = Column(Text)  # Mô tả sự cố
    root_cause = Column(Text)  # Nguyên nhân gốc rễ (RCA)
    correction = Column(Text)  # Hành động khắc phục ngay
    corrective = Column(Text)  # Hành động phòng ngừa lâu dài
    verify_evidence = Column(Text)  # Đánh giá hiệu quả minh chứng
    test_info = Column(String)  # Thông tin xét nghiệm liên quan

    # --- AUDIT TRAIL (Dấu vết kiểm toán) ---
    ts_utc = Column(String)  # Thời gian tạo
    closed_at = Column(String)  # Thời gian đóng hồ sơ
    approved_by = Column(String)  # Người duyệt (Lãnh đạo)
    approval_date = Column(String)  # Ngày duyệt
    is_locked = Column(Integer, default=0)  # Cờ khóa hồ sơ sau khi duyệt (1 = Khóa)

    # 🌟 Ý TƯỞNG CỦA EM: Cờ đồng bộ API lên Cloud Server 🌟
    sync_flag = Column(Integer, default=1)


# 🌟 BỔ SUNG BẢNG QUẢN LÝ FILE ĐÍNH KÈM (ẢNH/PDF) 🌟
class CapaAttachment(Base):
    __tablename__ = "audit_capa_attachments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    capa_id = Column(String, index=True)  # Liên kết với CapaReport.capa_id
    file_name = Column(String)  # Tên file hiển thị
    file_path = Column(String)  # Đường dẫn lưu trữ thật trong máy
    upload_date = Column(String)  # Ngày tải lên