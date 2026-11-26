# -*- coding: utf-8 -*-
"""
app/services/overview_service.py
FIXED:
- Khắc phục triệt để lỗi CAPA 0/0 bằng mô hình dự phòng ORM + Raw SQL.
- Sử dụng Regex thông minh để sửa lỗi hiển thị sai thời gian trong bảng (2026-).
"""
import os
import re
import datetime as dt
from sqlalchemy import func, desc, text, Column, Integer, String
from app.core.database_orm import SessionLocal, Base

# --- Nạp các Models từ Database ---
try:
    from app.models.core_models import Department, Device
except ImportError:
    Department, Device = None, None

try:
    from app.models.iqc_models import IQCResult, IQCRun
except ImportError:
    IQCResult, IQCRun = None, None

# Mô hình dự phòng cực kỳ an toàn cho CAPA
try:
    from app.models.capa_models import CapaReport
except ImportError:
    class CapaReport(Base):
        __tablename__ = "audit_capas"
        id = Column(Integer, primary_key=True)
        status = Column(String)
        risk_level = Column(String)
        due_date = Column(String)


class OverviewService:
    def _get_db(self):
        if SessionLocal is not None:
            return SessionLocal()
        return None

    def get_departments(self):
        db = self._get_db()
        if not db or not Department: return ["Tất cả"]
        try:
            depts = db.query(Department.name).order_by(Department.name).all()
            return [d[0] for d in depts] if depts else ["Tất cả"]
        except Exception:
            return ["Tất cả"]
        finally:
            db.close()

    def check_system_health(self):
        status = {"db": False, "backup": False}
        db = self._get_db()
        if db:
            try:
                db.execute(text("SELECT 1"))
                status["db"] = True
            except Exception:
                pass
            finally:
                db.close()

        try:
            possible_dirs = ["backups", "database/backups", "../backups"]
            app_data = os.getenv('APPDATA')
            if app_data:
                possible_dirs.append(os.path.join(app_data, "QCLabManager", "backups"))

            for b_dir in possible_dirs:
                if os.path.exists(b_dir):
                    now = dt.datetime.now()
                    files = [os.path.join(b_dir, f) for f in os.listdir(b_dir) if f.endswith(f"{os.extsep}db")]
                    if files:
                        latest = max(files, key=os.path.getmtime)
                        if (now - dt.datetime.fromtimestamp(os.path.getmtime(latest))).total_seconds() < 86400:
                            status["backup"] = True
                            break
        except Exception:
            pass
        return status

    def get_kpi_data(self, dept_name=None):
        today = dt.date.today().isoformat()
        kpi = {"total_samples": 0, "pass_rate": 0, "device_status": "0/0", "capa_status": "0/0"}

        db = self._get_db()
        if not db: return kpi

        try:
            # --- 1. IQC ---
            if IQCResult and IQCRun:
                query = db.query(IQCResult).join(IQCRun, IQCResult.run_id == IQCRun.id)
                query = query.filter(IQCRun.run_date.like(f"{today}%"))

                if dept_name and dept_name != "Tất cả" and Department:
                    query = query.join(Department, IQCRun.department_id == Department.id)
                    query = query.filter(Department.name == dept_name)

                results = query.all()
                total = len(results)
                passed = sum(
                    1 for r in results if str(r.pass_fail).lower().strip() in ['1', 'true', 'pass', 'dat', 'ok', 'đạt'])

                kpi["total_samples"] = total
                kpi["pass_rate"] = round((passed / total * 100), 1) if total > 0 else 0.0

            # --- 2. THIẾT BỊ ---
            if Device:
                devices = db.query(Device).all()
                dev_total = len(devices)
                dev_broken = 0
                for d in devices:
                    if hasattr(d, 'active') and str(d.active) in ['0', 'False', 'false']:
                        dev_broken += 1
                    elif hasattr(d, 'status') and str(d.status).lower() in ['broken', 'hỏng', 'lỗi']:
                        dev_broken += 1
                kpi["device_status"] = f"{dev_broken}/{dev_total}"

            # --- 3. 🌟 CAPA (Khắc phục lỗi 0/0) 🌟 ---
            try:
                capas = db.query(CapaReport).all()
                open_count = 0
                overdue_count = 0
                today_date = dt.date.today()

                for c in capas:
                    stt = str(c.status).lower().strip() if c.status else ""
                    if stt not in ['closed', 'đã đóng', 'done', 'hoàn thành']:
                        open_count += 1
                        if c.due_date:
                            try:
                                due_str = str(c.due_date).strip()[:10]
                                due = dt.datetime.strptime(due_str, "%Y-%m-%d").date()
                                if due < today_date:
                                    overdue_count += 1
                            except Exception:
                                pass
                kpi["capa_status"] = f"{overdue_count}/{open_count}"
            except Exception as e_orm:
                # Nếu ORM vẫn lỗi (do cấu trúc database chưa đồng bộ), dùng SQL thuần bọc lót
                print(f"Chuyển sang bọc lót SQL thuần cho CAPA: {e_orm}")
                try:
                    capas = db.execute(text("SELECT status, due_date FROM audit_capas")).fetchall()
                    open_count = 0
                    overdue_count = 0
                    today_date = dt.date.today()
                    for c in capas:
                        stt = str(c[0]).lower().strip() if c[0] else ""
                        if stt not in ['closed', 'đã đóng', 'done', 'hoàn thành']:
                            open_count += 1
                            if c[1]:
                                try:
                                    due_str = str(c[1]).strip()[:10]
                                    due = dt.datetime.strptime(due_str, "%Y-%m-%d").date()
                                    if due < today_date:
                                        overdue_count += 1
                                except Exception:
                                    pass
                    kpi["capa_status"] = f"{overdue_count}/{open_count}"
                except Exception:
                    pass

        except Exception as e:
            print(f"❌ Lỗi KPI Overview: {e}")
        finally:
            db.close()

        return kpi

    def get_chart_data(self, dept_name=None):
        today = dt.date.today()
        dates, counts = [], []
        db = self._get_db()
        if not db: return [], []

        try:
            start_date = (today - dt.timedelta(days=6)).isoformat()

            if IQCRun and IQCResult:
                query = db.query(IQCRun.run_date, func.count(IQCResult.id)) \
                    .join(IQCResult, IQCRun.id == IQCResult.run_id) \
                    .filter(IQCRun.run_date >= start_date)

                if dept_name and dept_name != "Tất cả" and Department:
                    query = query.join(Department, IQCRun.department_id == Department.id) \
                        .filter(Department.name == dept_name)

                query = query.group_by(IQCRun.run_date)
                data_map = {str(row[0])[:10]: row[1] for row in query.all() if row[0]}
            else:
                data_map = {}

            for i in range(6, -1, -1):
                d = today - dt.timedelta(days=i)
                d_str = d.isoformat()
                dates.append(d.strftime("%d/%m"))
                counts.append(data_map.get(d_str, 0))

        except Exception as e:
            print(f"❌ Lỗi Chart Overview: {e}")
        finally:
            db.close()

        return dates, counts

    def get_recent_table(self, limit=10, dept_name=None):
        data = []
        db = self._get_db()
        if not db: return []

        try:
            if IQCResult and IQCRun:
                query = db.query(IQCResult, IQCRun).join(IQCRun, IQCResult.run_id == IQCRun.id)

                if dept_name and dept_name != "Tất cả" and Department:
                    query = query.join(Department, IQCRun.department_id == Department.id) \
                        .filter(Department.name == dept_name)

                query = query.order_by(desc(IQCRun.run_date), desc(IQCRun.run_time)).limit(limit)
                rows = query.all()

                for res, run in rows:
                    pf = str(res.pass_fail).lower()
                    st = "Đạt" if pf in ['1', 'true', 'pass', 'dat', 'ok', 'đạt'] else "Lỗi"

                    r_date = str(run.run_date)[:10] if run.run_date else ""
                    r_time_str = str(run.run_time).strip() if run.run_time else ""

                    # 🌟 THUẬT TOÁN TÌM KIẾM GIỜ PHÚT THÔNG MINH (REGEX) 🌟
                    # Tìm định dạng 00:00 hoặc 00:00:00 trong chuỗi
                    time_match = re.search(r'(\d{2}:\d{2})', r_time_str)
                    if time_match:
                        r_time_str = time_match.group(1)  # Bắt chính xác Giờ:Phút
                    else:
                        r_time_str = ""

                    d_name = "-"
                    if Department and run.department_id:
                        dept = db.query(Department).filter(Department.id == run.department_id).first()
                        if dept: d_name = dept.name

                    data.append({
                        "time": f"{r_date[5:]} {r_time_str}".strip(),
                        "dept": d_name,
                        "test": res.test_code,
                        "level": res.level,
                        "value": res.value,
                        "status": st
                    })
        except Exception as e:
            print(f"❌ Lỗi Table Overview: {e}")
        finally:
            db.close()

        return data