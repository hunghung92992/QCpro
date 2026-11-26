# -*- coding: utf-8 -*-
from sqlalchemy import Column, String, Integer, Text, ForeignKey, DateTime
from sqlalchemy.orm import relationship
from app.models.base import HybridModel # Không được dùng từ nơi khác
from datetime import datetime, timezone



# 2. Bảng Phòng Ban
class Department(HybridModel):
    __tablename__ = "departments"  # Đổi từ 'department' -> 'departments' (số nhiều)
    name = Column(String(100), unique=True, nullable=False)
    note = Column(Text, nullable=True)
    active = Column(Integer, default=1)

    # Relationships
    devices = relationship("Device", back_populates="department")
    tests = relationship("DepartmentTest", back_populates="department")
    users = relationship("User", back_populates="department")


# 3. Bảng Thiết bị (Instruments)
class Device(HybridModel):
    __tablename__ = "catalog_devices"  # ⚠️ LƯU Ý TÊN BẢNG LÀ catalog_devices

    # --- THÔNG TIN CƠ BẢN ---
    name = Column(String(100), nullable=False)
    code = Column(String(50), nullable=True)
    model = Column(String(100), nullable=True)
    department_id = Column(String(36), ForeignKey("departments.id"), nullable=True)
    active = Column(Integer, default=1)
    note = Column(Text, nullable=True)

    # --- CẤU HÌNH KẾT NỐI CHUNG ---
    connection_type = Column(String(20), default="NONE")  # FILE, RS232, TCPIP...
    protocol = Column(String(20), default="ASTM")
    file_path = Column(String(255), nullable=True)  # Đường dẫn file kết quả

    # --- CẤU HÌNH MẠNG (TCP/IP) ---
    ip_address = Column(String(50), nullable=True)
    ip_port = Column(Integer, nullable=True)

    # --- CẤU HÌNH CỔNG COM (RS232) ---
    com_port = Column(String(20), nullable=True)
    baudrate = Column(Integer, nullable=True)  # Tốc độ baud
    parity = Column(String(20), nullable=True)  # Chẵn lẻ (None, Even, Odd)
    data_bits = Column(Integer, nullable=True)  # 7 hoặc 8
    stop_bits = Column(Integer, nullable=True)  # 1 hoặc 2

    # --- THÔNG TIN BẢO TRÌ ---
    maintenance_cycle = Column(Integer, default=0)  # Chu kỳ bảo trì (ngày/tháng)
    last_maintenance_date = Column(String(50), nullable=True)  # Ngày bảo trì gần nhất

    # --- Relationships ---
    department = relationship("Department", back_populates="devices")
    test_maps = relationship("DeviceTestMap", back_populates="device", cascade="all, delete-orphan")


# 4. Bảng Mapping Mã Xét Nghiệm
class DeviceTestMap(HybridModel):
    __tablename__ = "device_test_maps"
    device_id = Column(String(36), ForeignKey("catalog_devices.id"))
    machine_code = Column(String(50), nullable=False)  # Mã máy gửi về
    internal_code = Column(String(50), nullable=False)  # Mã quy định trong phần mềm

    device = relationship("Device", back_populates="test_maps")


# 5. Bảng User
class User(HybridModel):
    __tablename__ = "users"
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(200), nullable=False)
    fullname = Column(String(100))
    role = Column(String(20), default="VIEWER")  # ADMIN, TECHNICIAN, VIEWER
    department_id = Column(String(36), ForeignKey("departments.id"), nullable=True)
    is_active = Column(Integer, default=1)

    department = relationship("Department", back_populates="users")
    # 👇 THÊM DÒNG NÀY ĐỂ CHỨA CHUỖI JSON PHÂN QUYỀN 👇
    access_control = Column(Text, nullable=True)


# 6. Bảng Audit Log
class AuditLog(HybridModel):
    __tablename__ = "audit_logs"
    ts_utc = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    actor = Column(String(50))
    action = Column(String(50))
    target = Column(String(100))
    before_json = Column(Text, nullable=True)
    after_json = Column(Text, nullable=True)
    note = Column(Text, nullable=True)


# 7. Bảng Danh mục xét nghiệm theo khoa
class DepartmentTest(HybridModel):
    __tablename__ = "department_tests"
    department_id = Column(String(36), ForeignKey("departments.id"), nullable=False)
    test_code = Column(String(50), nullable=False)
    test_name = Column(String(100))
    unit = Column(String(20))
    active = Column(Integer, default=1)

    # 👇 ĐẢM BẢO CÓ ĐỦ 2 DÒNG NÀY 👇
    data_type = Column(String(50))
    method = Column(String(100))  # Thêm cột Phương pháp xét nghiệm

    department = relationship("Department", back_populates="tests")