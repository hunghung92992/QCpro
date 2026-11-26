# -*- coding: utf-8 -*-
import sys
from sqlalchemy import create_engine, MetaData, text
from sqlalchemy.exc import OperationalError, ProgrammingError
import urllib.parse

# ==============================================================================
# CẢNH BÁO: ĐÂY LÀ HÀNH ĐỘNG NGUY HIỂM!
# SCRIPT NÀY SẼ XÓA SẠCH TOÀN BỘ DỮ LIỆU TRÊN MÁY CHỦ POSTGRESQL.
# HÃY CHẮC CHẮN RẰNG BẠN ĐÃ BACKUP DỮ LIỆU VÀ CƠ SỞ DỮ LIỆU CỤC BỘ (SQLITE)
# LÀ NGUỒN DỮ LIỆU GỐC CHÍNH XÁC DUY NHẤT.
# ==============================================================================

# --- CẤU HÌNH KẾT NỐI MÁY CHỦ (POSTGRESQL) Ở ĐÂY ---
# (Sử dụng thông tin từ ảnh em đã gửi: image_0d4d29.png)
DB_USER = "postgres"
DB_PASSWORD = urllib.parse.quote_plus("XN123456")  # THAY BẰNG MẬT KHẨU THỰC TẾ
DB_HOST = "192.168.1.31"
DB_PORT = "5432"
DB_NAME = "QCLAB1"

# Tạo đường dẫn kết nối SQLAlchemy
server_db_url = f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"


def wipe_server_database(db_url):
    """
    Hàm xóa sạch dữ liệu trong tất cả các bảng của database trên máy chủ.
    Sử dụng TRUNCATE ... CASCADE để xử lý ràng buộc khóa ngoại.
    """
    print(f"\n🆘 --- BẮT ĐẦU QUY TRÌNH XÓA SẠCH DỮ LIỆU TRÊN MÁY CHỦ --- 🆘")
    print(f"🔗 Kết nối tới Máy chủ: {DB_HOST}, Database: {DB_NAME}\n")

    # YÊU CẦU XÁC NHẬN LẦN CUỐI
    print("⚠️ CẢNH BÁO CỰC KỲ NGUY HIỂM! ⚠️")
    print("Hành động này sẽ XÓA SẠCH TOÀN BỘ DỮ LIỆU trong tất cả các bảng vĩnh viễn.")
    print("Bạn KHÔNG THỂ PHỤC HỒI dữ liệu sau khi thực hiện.")
    print("Hãy chắc chắn rằng dữ liệu Cục bộ (SQLite) của bạn là CHÍNH XÁC VÀ ĐẦY ĐỦ.")
    confirm = input(
        f"\nBạn có chắc chắn muốn xóa sạch dữ liệu trên Database '{DB_NAME}' không? (nhập 'Y' để đồng ý, bất kỳ phím nào khác để hủy): ")

    if confirm.upper() != 'Y':
        print("\n❌ Quy trình xóa dữ liệu đã bị người dùng hủy bỏ.")
        return

    engine = None
    try:
        # 1. Khởi tạo engine kết nối
        engine = create_engine(db_url)

        # 2. Phản chiếu (reflect) toàn bộ cấu trúc DB để lấy tên các bảng
        metadata = MetaData()
        print(f"🔍 Đang phản chiếu cấu trúc Database...")
        metadata.reflect(bind=engine)
        tables = metadata.tables

        if not tables:
            print("⚠️ Database hiện tại đang trống (Không có bảng nào để xóa).")
            return

        print(f"✅ Tìm thấy {len(tables)} bảng cần xóa dữ liệu.\n")

        # 3. Thực hiện xóa dữ liệu (TRUNCATE) từng bảng
        # Dùng kết nối trực tiếp để thực hiện lệnh SQL thô
        with engine.connect() as connection:
            print(f"💥 Bắt đầu xóa dữ liệu...")
            for table_name in tables.keys():
                # Tạo lệnh TRUNCATE TABLE ... CASCADE
                # CASCADE sẽ tự động xóa các bản ghi liên quan trong các bảng khác (khóa ngoại)
                truncate_query = text(f"TRUNCATE TABLE {table_name} RESTART IDENTITY CASCADE;")

                print(f"   ▫️ Đang xóa dữ liệu bảng: {table_name.upper()}...")
                connection.execute(truncate_query)

            # Commit thay đổi
            connection.commit()
            print(f"\n🏆 --- THÀNH CÔNG: ĐÃ XÓA SẠCH DỮ LIỆU TRÊN MÁY CHỦ --- 🏆")
            print(f"Hệ thống máy chủ hiện đang sạch dữ liệu và sẵn sàng để đồng bộ lại.")

    except OperationalError as e:
        print(f"\n❌ Lỗi kết nối tới Máy chủ: {e}")
        print("Hãy kiểm tra lại thông tin cấu hình kết nối (Host, Port, User, Password).")
    except ProgrammingError as e:
        print(f"\n❌ Lỗi thực thi SQL: {e}")
        print("Có thể có lỗi trong tên bảng hoặc quyền truy cập của người dùng.")
    except Exception as e:
        print(f"\n❌ Đã xảy ra lỗi không xác định: {e}")
    finally:
        # Đóng engine
        if engine:
            engine.dispose()
            print(f"🔌 Đã đóng kết nối tới Máy chủ.")


if __name__ == "__main__":
    # Chạy hàm xóa sạch dữ liệu
    wipe_server_database(server_db_url)