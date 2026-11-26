# -*- coding: utf-8 -*-
from sqlalchemy import create_engine, MetaData


def inspect_database(db_url):
    """
    Hàm kết nối và phân tích cấu trúc Database
    """
    print(f"🔍 Đang kết nối tới Database: {db_url}\n")
    try:
        # Khởi tạo engine kết nối
        engine = create_engine(db_url)

        # Khởi tạo MetaData và phản chiếu (reflect) toàn bộ cấu trúc DB
        metadata = MetaData()
        metadata.reflect(bind=engine)

        tables = metadata.tables

        if not tables:
            print("⚠️ Database hiện tại đang trống (Không có bảng nào).")
            return

        print(f"✅ Tìm thấy {len(tables)} bảng trong Database.\n")
        print("=" * 60)

        # Duyệt qua từng bảng
        for table_name, table in tables.items():
            print(f"📦 BẢNG: {table_name.upper()}")
            print("-" * 50)

            # 1. In danh sách các cột
            print("  [CỘT DỮ LIỆU]")
            for column in table.columns:
                pk_flag = " 🔑(Primary Key)" if column.primary_key else ""
                nullable_flag = " (Null)" if column.nullable else " (Not Null)"
                print(f"    🔹 {column.name:<20} | Type: {str(column.type):<15} | {nullable_flag}{pk_flag}")

            # 2. In danh sách các mối quan hệ (Khóa ngoại - Foreign Keys)
            print("\n  [MỐI QUAN HỆ - FOREIGN KEYS]")
            if table.foreign_keys:
                for fk in table.foreign_keys:
                    print(f"    🔗 Cột [{fk.parent.name}] ---> tham chiếu tới ---> {fk.target_fullname}")
            else:
                print("    (Không có khóa ngoại)")

            print("=" * 60 + "\n")

    except Exception as e:
        print(f"❌ Lỗi khi đọc Database: {e}")


if __name__ == "__main__":
    # ĐƯỜNG DẪN CHÍNH XÁC TỚI FILE DB CỦA EM
    # Lưu ý: 3 dấu /// cho đường dẫn tuyệt đối trên Windows
    DB_URL = "sqlite:///C:/Users/User/AppData/Local/QCLabManager/Datauser.db"

    # Chạy hàm kiểm tra
    inspect_database(DB_URL)