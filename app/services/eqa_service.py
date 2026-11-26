# -*- coding: utf-8 -*-
"""
app/services/eqa_service.py
Dịch vụ lõi: Quản lý Ngoại kiểm (EQA).
(FINAL ULTIMATE VERSION PHASE 7.9 - MAGIC CLEANER, WESTGARD LABELS & EDIT TASK FIX)
- Cắt bỏ tính năng Auto-learn dư thừa để chống nhân bản thông số.
- Bổ sung lệnh tự động dọn dẹp các thông số bị trùng lặp trong DB.
- Nâng cấp thuật toán evaluate_trend chuẩn ISO/Westgard.
- Sửa lỗi tạo dòng mới khi cập nhật Lịch phân công (Dùng ID đích danh).
"""
from sqlalchemy import text
import datetime
import math
import json
import uuid
from typing import List, Optional, Dict, Any, Tuple
from app.core.database_orm import SessionLocal


class EQAService:

    def __init__(self):
        self._ensure_tables()

    def _ensure_tables(self):
        """Khởi tạo các bảng EQA và tự động MIGRATION các cột còn thiếu."""
        session = SessionLocal()
        try:
            # 1. TẠO CÁC BẢNG CƠ SỞ
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_providers (
                    id VARCHAR(36) PRIMARY KEY, name TEXT NOT NULL UNIQUE, contact_info TEXT,
                    active INTEGER DEFAULT 1, created_at DATETIME, updated_at DATETIME
                )
            """))
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_programs (
                    id VARCHAR(36) PRIMARY KEY, provider_id VARCHAR(36) NOT NULL, name TEXT NOT NULL, code TEXT,
                    year INTEGER, active INTEGER DEFAULT 1, created_at DATETIME, updated_at DATETIME
                )
            """))
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_device (
                    id VARCHAR(36) PRIMARY KEY, name TEXT NOT NULL, program_id VARCHAR(36), provider_id VARCHAR(36),
                    created_at DATETIME, UNIQUE(name, program_id)
                )
            """))
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_round (
                    id VARCHAR(36) PRIMARY KEY, program_id VARCHAR(36), program_name TEXT, year INTEGER,
                    round_no TEXT, device_name TEXT, status TEXT, created_at DATETIME
                )
            """))
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_param_template (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, program_id VARCHAR(36), analyte TEXT, unit TEXT
                )
            """))
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_result (
                    id VARCHAR(36) PRIMARY KEY, round_id VARCHAR(36), analyte TEXT, unit TEXT,
                    result_site TEXT, result_center TEXT, note TEXT, created_at DATETIME, updated_at DATETIME, provider_analyte TEXT
                )
            """))
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_tasks_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, task_id VARCHAR(36), ts DATETIME, actor TEXT, action TEXT, note TEXT
                )
            """))
            session.execute(text("""
                CREATE TABLE IF NOT EXISTS eqa_tasks (
                    id VARCHAR(36) PRIMARY KEY, year INTEGER, round_no TEXT, provider_id VARCHAR(36), provider_name TEXT,
                    program_id VARCHAR(36), program_name TEXT, sample_code TEXT, device_name TEXT, assigned_to TEXT,
                    start_date TEXT, end_date TEXT, deadline TEXT, status TEXT, note TEXT, created_at DATETIME, updated_at DATETIME
                )
            """))
            session.commit()

            # 2. AUTO-MIGRATION EQA_TASKS
            missing_columns = {
                "start_date": "TEXT", "end_date": "TEXT", "provider_id": "VARCHAR(36)", "provider_name": "TEXT",
                "program_id": "VARCHAR(36)", "program_name": "TEXT", "device_name": "TEXT", "assigned_to": "TEXT",
                "sample_code": "TEXT"
            }
            for col_name, col_type in missing_columns.items():
                try:
                    session.execute(text(f"ALTER TABLE eqa_tasks ADD COLUMN {col_name} {col_type}"))
                    session.commit()
                except Exception:
                    session.rollback()

            # 🌟 3. MAGIC CLEANER: XÓA CÁC DÒNG THÔNG SỐ BỊ TRÙNG LẶP TRONG DATABASE 🌟
            session.execute(text("""
                DELETE FROM eqa_param_template 
                WHERE id NOT IN (
                    SELECT MIN(id) 
                    FROM eqa_param_template 
                    GROUP BY program_id, analyte
                )
            """))
            session.commit()

        except Exception as e:
            print(f"⚠️ [EQAService] Lỗi khởi tạo bảng: {e}")
            session.rollback()
        finally:
            session.close()

    def _to_float(self, x: Any) -> Optional[float]:
        try:
            if x is None: return None
            s = str(x).strip().replace(",", ".")
            if s == "": return None
            return float(s)
        except Exception:
            return None

    # =========================================================================
    # 1. LOGIC TÍNH TOÁN (ISO 15189 & 13528)
    # =========================================================================
    def calculate_z_score(self, result: Any, assigned: Any, sd: Any) -> Optional[float]:
        r, a, s = self._to_float(result), self._to_float(assigned), self._to_float(sd)
        if r is None or a is None or s in (None, 0.0): return None
        return (r - a) / s

    def calculate_percent_bias(self, result: Any, assigned: Any) -> Optional[float]:
        r, a = self._to_float(result), self._to_float(assigned)
        if r is None or a in (None, 0.0): return None
        return 100.0 * (r - a) / a

    def calculate_en_score(self, result: Any, ref: Any, u_lab: Any, u_ref: Any) -> Optional[float]:
        r, a = self._to_float(result), self._to_float(ref)
        ul, ur = self._to_float(u_lab) or 0.0, self._to_float(u_ref) or 0.0
        if r is None or a is None: return None
        denom = math.sqrt(ul * ul + ur * ur)
        if denom == 0.0: return None
        return (r - a) / denom

    def classify_z_score(self, z: Optional[float], warn: float = 2.0, fail: float = 3.0) -> Tuple[str, str]:
        try:
            if z is None or math.isnan(z): return ("NA", "#DDDDDD")
            az = abs(float(z))
            if az < warn: return ("PASS", "#D6F5D6")
            if az < fail: return ("WARN", "#FFF2B2")
            return ("FAIL", "#F8C4C4")
        except Exception:
            return ("NA", "#DDDDDD")

    def evaluate_single_result(self, lab_value: Any, peer_mean: Any, peer_sd: Any) -> Dict[str, Any]:
        sdi = self.calculate_z_score(lab_value, peer_mean, peer_sd)
        bias_pct = self.calculate_percent_bias(lab_value, peer_mean)

        if sdi is None: return {"sdi": None, "bias_pct": None, "evaluation": "Invalid", "pass_fail": 0}
        abs_sdi = abs(sdi)
        if abs_sdi >= 3.0:
            evaluation, pass_fail = "Unacceptable", 0
        elif 2.0 < abs_sdi < 3.0:
            evaluation, pass_fail = "Warning", 1
        else:
            evaluation, pass_fail = "Acceptable", 1

        return {"sdi": round(sdi, 2), "bias_pct": round(bias_pct, 2) if bias_pct is not None else None,
                "evaluation": evaluation, "pass_fail": pass_fail}

    # 🌟 THUẬT TOÁN ĐÁNH GIÁ XU HƯỚNG & TỰ ĐỘNG GỢI Ý BIỆN PHÁP KHẮC PHỤC 🌟
    def evaluate_trend(self, sdi_history: List[float], round_labels: List[str] = None) -> Dict[str, Any]:
        if not round_labels:
            round_labels = [f"Đợt {i + 1}" for i in range(len(sdi_history))]

        valid_data = [(s, r) for s, r in zip(sdi_history, round_labels) if s is not None and not math.isnan(s)]

        if not valid_data:
            return {"trend_warning": False, "is_error": False, "message": "---", "actions": "Chưa có dữ liệu",
                    "warnings": []}

        warnings = []
        actions = set()  # Dùng set để tránh lặp lại cùng 1 gợi ý
        latest_z, latest_r = valid_data[-1]
        is_error = False

        # 1. Quy tắc điểm đơn (Westgard 1_3s, 1_2s) - Lỗi ngẫu nhiên hoặc hệ thống lớn
        if abs(latest_z) >= 3.0:
            warnings.append(f"[{latest_r}] Lỗi hành động: |Z|={abs(latest_z):.2f} ≥ 3.0")
            actions.add(
                "Kiểm tra lại mẫu EQA (có bọt khí, đục, hoàn nguyên sai tỉ lệ không?). Xem xét Calib lại thông số này.")
            is_error = True
        elif 2.0 < abs(latest_z) < 3.0:
            warnings.append(f"[{latest_r}] Cảnh báo: 2.0 < |Z|={abs(latest_z):.2f} < 3.0")
            actions.add("Theo dõi chặt chẽ. Kiểm tra tình trạng hóa chất và hạn sử dụng của Calibrator.")

        # 2. Quy tắc đa điểm (Westgard 2_2s) - Lỗi hệ thống
        if len(valid_data) >= 2:
            s1, r1 = valid_data[-2]
            s2, r2 = valid_data[-1]
            if (s1 > 1.5 and s2 > 1.5) or (s1 < -1.5 and s2 < -1.5):
                warnings.append(f"[{r1} & {r2}] 2 kỳ liên tiếp Z > 1.5 (Cùng chiều)")
                actions.add("Lỗi hệ thống: Bắt buộc Calib lại thiết bị. Thử chạy mẫu trên lô hóa chất mới.")

        # 3. Quy tắc dịch chuyển và trượt (Westgard 4_1s, Trend) - Suy giảm linh kiện/hóa chất
        if len(valid_data) >= 4:
            tail = valid_data[-4:]
            if all(s > 1.0 for s, r in tail) or all(s < -1.0 for s, r in tail):
                warnings.append(f"[{tail[0][1]} ➔ {tail[-1][1]}] Dịch chuyển: 4 kỳ Z > 1.0")
                actions.add(
                    "Dịch chuyển hệ thống: Kiểm tra lại các điều kiện môi trường phòng Lab (Nhiệt độ, độ ẩm, nước cất).")

            is_increasing = all(tail[i][0] < tail[i + 1][0] for i in range(3))
            is_decreasing = all(tail[i][0] > tail[i + 1][0] for i in range(3))
            if is_increasing or is_decreasing:
                warnings.append(f"[{tail[0][1]} ➔ {tail[-1][1]}] Trượt: 4 kỳ liên tiếp cùng hướng")
                actions.add(
                    "Xu hướng trượt: Vật tư tiêu hao/bóng đèn quang học/điện cực có thể đang suy giảm hoặc bám bẩn. Cần bảo trì thiết bị.")

        is_warning = len(warnings) > 0

        # Định dạng lại danh sách hành động khắc phục
        if not actions:
            actions_str = "Tiếp tục duy trì hệ thống."
        else:
            actions_str = "- " + "\n- ".join(list(actions))

        return {
            "trend_warning": is_warning,
            "is_error": is_error,
            "message": "\n".join(warnings) if is_warning else "OK",
            "actions": actions_str,  # Trả về Biện pháp khắc phục
            "warnings": warnings
        }
    # =========================================================================
    # 2. DANH MỤC PROVIDER & PROGRAM (CRUD)
    # =========================================================================
    def list_providers(self) -> List[Dict[str, Any]]:
        session = SessionLocal()
        try:
            rows = session.execute(text("SELECT id, name FROM eqa_providers ORDER BY name")).fetchall()
            return [{"id": r[0], "name": r[1]} for r in rows]
        except Exception as e:
            print(f"❌ [EQAService ERROR] list_providers: {e}")
            return []
        finally:
            session.close()

    def upsert_provider(self, name: str, prov_id: Optional[str] = None) -> bool:
        if not name.strip(): return False
        session = SessionLocal()
        now = datetime.datetime.now()
        try:
            if prov_id is not None:
                sql = text("UPDATE eqa_providers SET name = :name, updated_at = :now WHERE id = :id")
                session.execute(sql, {"name": name.strip(), "now": now, "id": prov_id})
            else:
                new_id = str(uuid.uuid4())
                sql = text(
                    "INSERT INTO eqa_providers (id, name, created_at, updated_at) VALUES (:id, :name, :now, :now)")
                session.execute(sql, {"id": new_id, "name": name.strip(), "now": now})
            session.commit()
            return True
        except Exception as e:
            print(f"❌ [EQAService ERROR] upsert_provider: {e}")
            session.rollback()
            return False
        finally:
            session.close()

    def delete_provider(self, prov_id: str) -> bool:
        session = SessionLocal()
        try:
            session.execute(text("DELETE FROM eqa_programs WHERE provider_id = :id"), {"id": prov_id})
            session.execute(text("DELETE FROM eqa_providers WHERE id = :id"), {"id": prov_id})
            session.commit()
            return True
        except Exception as e:
            print(f"❌ [EQAService ERROR] delete_provider: {e}")
            session.rollback()
            return False
        finally:
            session.close()

    def list_programs(self, provider_id: Optional[str] = None) -> List[Dict[str, Any]]:
        session = SessionLocal()
        try:
            if provider_id is not None:
                sql = text(
                    "SELECT id, name, COALESCE(code,'') as code FROM eqa_programs WHERE provider_id = :pid ORDER BY name")
                rows = session.execute(sql, {"pid": provider_id}).fetchall()
            else:
                sql = text("SELECT id, name, COALESCE(code,'') as code FROM eqa_programs ORDER BY name")
                rows = session.execute(sql).fetchall()
            return [{"id": r[0], "name": r[1], "code": r[2]} for r in rows]
        except Exception as e:
            print(f"❌ [EQAService ERROR] list_programs: {e}")
            return []
        finally:
            session.close()

    def upsert_program(self, provider_id: str, name: str, code: Optional[str] = None,
                       prog_id: Optional[str] = None) -> bool:
        if not name.strip(): return False
        session = SessionLocal()
        now = datetime.datetime.now()
        try:
            if prog_id is not None:
                sql = text("UPDATE eqa_programs SET name = :name, code = :code, updated_at = :now WHERE id = :id")
                session.execute(sql, {"name": name.strip(), "code": code.strip() if code else None, "now": now,
                                      "id": prog_id})
            else:
                new_id = str(uuid.uuid4())
                sql = text(
                    "INSERT INTO eqa_programs (id, provider_id, name, code, created_at, updated_at) VALUES (:id, :pid, :name, :code, :now, :now)")
                session.execute(sql, {"id": new_id, "pid": provider_id, "name": name.strip(),
                                      "code": code.strip() if code else None, "now": now})
            session.commit()
            return True
        except Exception as e:
            print(f"❌ [EQAService ERROR] upsert_program: {e}")
            session.rollback()
            return False
        finally:
            session.close()

    def delete_program(self, prog_id: str) -> bool:
        session = SessionLocal()
        try:
            session.execute(text("DELETE FROM eqa_programs WHERE id = :id"), {"id": prog_id})
            session.commit()
            return True
        except Exception as e:
            print(f"❌ [EQAService ERROR] delete_program: {e}")
            session.rollback()
            return False
        finally:
            session.close()

    # =========================================================================
    # 3. QUẢN LÝ LỊCH & TASK
    # =========================================================================
    def list_tasks(self, year: int) -> List[Dict[str, Any]]:
        session = SessionLocal()
        try:
            sql = text("""
                SELECT 
                    id, year, round_no, 
                    provider_id, provider_name, program_id, program_name, 
                    sample_code as sample_plan, device_name, assigned_to, 
                    start_date, end_date, deadline as due_date, status, note 
                FROM eqa_tasks 
                WHERE year = :year
                ORDER BY deadline IS NULL, deadline ASC, id DESC
            """)
            result = session.execute(sql, {"year": year}).fetchall()
            return [dict(row._mapping) for row in result]
        except Exception as e:
            print(f"❌ [EQAService ERROR] list_tasks: {e}")
            return []
        finally:
            session.close()

    # 🌟 CẬP NHẬT: HÀM UPSERT_TASK ĐÃ ĐƯỢC VÁ LỖI TẠO DÒNG MỚI BẰNG task_id 🌟
    def upsert_task(self, data: Dict[str, Any], actor: str = "system") -> str:
        now = datetime.datetime.now()
        session = SessionLocal()
        try:
            task_id = data.get("id") # 🌟 Bắt đích danh ID từ giao diện truyền xuống
            pid = data.get("provider_id")
            progid = data.get("program_id")

            prov_name = session.execute(text("SELECT name FROM eqa_providers WHERE id=:pid"),
                                        {"pid": pid}).fetchone() if pid else None
            prog_name = session.execute(text("SELECT name FROM eqa_programs WHERE id=:progid"),
                                        {"progid": progid}).fetchone() if progid else None

            prov_name_str = prov_name[0] if prov_name else data.get("provider_name")
            prog_name_str = prog_name[0] if prog_name else data.get("program_name")

            row = None
            if task_id:
                # Nếu có ID truyền xuống -> Tìm chính xác dòng đó để SỬA
                row = session.execute(text("SELECT id FROM eqa_tasks WHERE id=:id"), {"id": task_id}).fetchone()
            else:
                # Nếu không có ID -> THÊM MỚI (Và check xem có trùng dữ liệu không)
                sql_check = text("""
                    SELECT id FROM eqa_tasks WHERE year=:year AND round_no=:round_no
                    AND COALESCE(provider_id,'')=COALESCE(:pid,'') AND COALESCE(program_id,'')=COALESCE(:progid,'')
                    AND COALESCE(device_name,'')=COALESCE(:dev_name, '')
                """)
                row = session.execute(sql_check, {
                    "year": int(data.get("year", 0)), "round_no": str(data.get("round_no") or ""),
                    "pid": pid or "", "progid": progid or "", "dev_name": str(data.get("device_name") or "")
                }).fetchone()

            if row:
                # ĐÃ TÌM THẤY DÒNG (Để sửa) -> CHẠY LỆNH UPDATE
                tid = str(row[0])
                sql_update = text("""
                    UPDATE eqa_tasks SET 
                       provider_id=:pid, provider_name=:prov_name, program_id=:progid, program_name=:prog_name,
                       sample_code=:sample_code, assigned_to=:assigned, 
                       start_date=:start, end_date=:end, deadline=:due, 
                       status=:status, note=:note, updated_at=:updated
                    WHERE id=:id
                """)
                session.execute(sql_update, {
                    "pid": pid, "prov_name": prov_name_str, "progid": progid, "prog_name": prog_name_str,
                    "sample_code": str(data.get("sample_plan") or ""), "assigned": str(data.get("assigned_to") or ""),
                    "start": str(data.get("start_date") or ""), "end": str(data.get("end_date") or ""),
                    "due": str(data.get("due_date") or ""), "status": str(data.get("status") or ""),
                    "note": str(data.get("note") or ""), "updated": now, "id": tid
                })
                session.commit()
                return tid
            else:
                # KHÔNG TÌM THẤY DÒNG NÀO -> CHẠY LỆNH INSERT MỚI
                new_id = str(uuid.uuid4())
                sql_insert = text("""
                    INSERT INTO eqa_tasks (
                        id, year, round_no, provider_id, provider_name, program_id, program_name, 
                        sample_code, device_name, assigned_to, deadline, status, note, 
                        created_at, updated_at, start_date, end_date
                    ) VALUES(
                        :id, :year, :round_no, :pid, :prov_name, :progid, :prog_name, 
                        :sample_code, :dev_name, :assigned, :due, :status, :note, 
                        :created, :updated, :start, :end
                    )
                """)
                session.execute(sql_insert, {
                    "id": new_id, "year": int(data.get("year", 0)), "round_no": str(data.get("round_no") or ""),
                    "pid": pid, "prov_name": prov_name_str, "progid": progid, "prog_name": prog_name_str,
                    "sample_code": str(data.get("sample_plan") or ""), "dev_name": str(data.get("device_name") or ""),
                    "assigned": str(data.get("assigned_to") or ""), "due": str(data.get("due_date") or ""),
                    "status": str(data.get("status") or ""), "note": str(data.get("note") or ""),
                    "created": now, "updated": now, "start": str(data.get("start_date") or ""),
                    "end": str(data.get("end_date") or "")
                })
                session.commit()
                return new_id
        except Exception as e:
            print(f"❌ [EQAService ERROR] upsert_task: {e}")
            session.rollback()
            return ""
        finally:
            session.close()

    def update_task_status(self, task_id: str, new_status: str) -> bool:
        session = SessionLocal()
        try:
            session.execute(text("UPDATE eqa_tasks SET status = :status, updated_at = :now WHERE id = :id"),
                            {"status": new_status, "now": datetime.datetime.now(), "id": task_id})
            session.commit()
            return True
        except Exception as e:
            print(f"❌ [EQAService ERROR] update_task_status: {e}")
            session.rollback()
            return False
        finally:
            session.close()

    def delete_task(self, task_id: str) -> int:
        session = SessionLocal()
        try:
            try:
                session.execute(text("DELETE FROM eqa_tasks_log WHERE task_id = :id"), {"id": task_id})
            except:
                pass
            result = session.execute(text("DELETE FROM eqa_tasks WHERE id = :id"), {"id": task_id})
            session.commit()
            return result.rowcount
        except Exception as e:
            print(f"❌ [EQAService ERROR] delete_task: {e}")
            session.rollback()
            return 0
        finally:
            session.close()

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        session = SessionLocal()
        try:
            row = session.execute(text("SELECT * FROM eqa_tasks WHERE id = :id"), {"id": task_id}).fetchone()
            return dict(row._mapping) if row else None
        except Exception as e:
            print(f"❌ [EQAService ERROR] get_task: {e}")
            return None
        finally:
            session.close()

    def list_task_logs(self, task_id: str) -> List[Dict[str, Any]]:
        session = SessionLocal()
        try:
            rows = session.execute(text("SELECT * FROM eqa_tasks_log WHERE task_id = :id ORDER BY ts DESC"),
                                   {"id": task_id}).fetchall()
            return [dict(r._mapping) for r in rows]
        except Exception as e:
            print(f"❌ [EQAService ERROR] list_task_logs: {e}")
            return []
        finally:
            session.close()

    def log_task_action(self, task_id: str, actor: str, action: str, note: Optional[str] = None):
        now = datetime.datetime.now()
        session = SessionLocal()
        try:
            session.execute(text(
                "INSERT INTO eqa_tasks_log (task_id, ts, actor, action, note) VALUES (:id, :ts, :actor, :action, :note)"),
                {"id": task_id, "ts": now, "actor": actor, "action": action, "note": note})
            session.commit()
        except Exception as e:
            print(f"❌ [EQAService ERROR] log_task_action: {e}")
            session.rollback()
        finally:
            session.close()

    # =========================================================================
    # 4. KẾT QUẢ NGOẠI KIỂM & YOUDEN
    # =========================================================================
    def get_or_create_round(self, program_id: str, year: int, round_no: str, device_name: Optional[str]) -> str:
        session = SessionLocal()
        try:
            p_info = session.execute(text("SELECT name FROM eqa_programs WHERE id=:id"), {"id": program_id}).fetchone()
            pname = p_info[0] if p_info else None

            sql_check = text(
                "SELECT id FROM eqa_round WHERE program_id=:pid AND year=:yr AND round_no=:rn AND COALESCE(device_name, '') = COALESCE(:dn, '')")
            r = session.execute(sql_check, {"pid": program_id, "yr": int(year), "rn": str(round_no),
                                            "dn": device_name or ''}).fetchone()
            if r: return str(r[0])

            now = datetime.datetime.now()
            new_id = str(uuid.uuid4())
            sql_insert = text("""
                INSERT INTO eqa_round (id, program_id, program_name, year, round_no, device_name, status, created_at)
                VALUES (:id, :pid, :pname, :yr, :rn, :dn, :status, :created)
            """)
            session.execute(sql_insert,
                            {"id": new_id, "pid": program_id, "pname": pname, "yr": int(year), "rn": str(round_no),
                             "dn": device_name, "status": 'draft', "created": now})
            session.commit()
            return new_id
        except Exception as e:
            print(f"❌ [EQAService ERROR] get_or_create_round: {e}")
            session.rollback()
            return ""
        finally:
            session.close()

    def get_param_templates(self, program_id: str) -> List[Dict[str, Any]]:
        session = SessionLocal()
        try:
            rows = session.execute(text(
                "SELECT analyte, COALESCE(unit,'') as unit FROM eqa_param_template WHERE program_id=:pid ORDER BY id"),
                {"pid": program_id}).fetchall()
            return [{"analyte": r[0], "unit": r[1]} for r in rows]
        except Exception as e:
            print(f"❌ [EQAService ERROR] get_param_templates: {e}")
            return []
        finally:
            session.close()

    def save_param_templates_overwrite(self, program_id: str, items: List[Dict[str, Any]]) -> None:
        session = SessionLocal()
        try:
            session.execute(text("DELETE FROM eqa_param_template WHERE program_id = :pid"), {"pid": program_id})
            for item in items:
                analyte, unit = str(item.get("analyte") or "").strip(), str(item.get("unit") or "").strip()
                if analyte:
                    session.execute(
                        text("INSERT INTO eqa_param_template(program_id, analyte, unit) VALUES(:pid, :analyte, :unit)"),
                        {"pid": program_id, "analyte": analyte, "unit": unit})
            session.commit()
        except Exception as e:
            print(f"❌ [EQAService ERROR] save_param_templates_overwrite: {e}")
            session.rollback()
            raise e
        finally:
            session.close()

    def get_results(self, round_id: str) -> List[Dict[str, Any]]:
        session = SessionLocal()
        try:
            rows = session.execute(text("""
                SELECT analyte, unit, result_site, result_center, note, provider_analyte 
                FROM eqa_result WHERE round_id=:rid ORDER BY created_at ASC
            """), {"rid": round_id}).fetchall()

            results = []
            for r in rows:
                results.append({"analyte": r[0], "unit": r[1], "result_site": r[2], "result_center": r[3], "note": r[4],
                                "provider_analyte": r[5]})
            return results
        except Exception as e:
            print(f"❌ [EQAService ERROR] get_results: {e}")
            return []
        finally:
            session.close()

    def save_results(self, round_id: str, items: List[Dict[str, Any]], actor: str = "system"):
        now = datetime.datetime.now()
        session = SessionLocal()
        try:
            session.execute(text("DELETE FROM eqa_result WHERE round_id=:rid"), {"rid": round_id})

            for it in items:
                analyte = str(it.get("analyte") or "")
                if not analyte: continue

                unit = str(it.get("unit") or "")
                site = str(it.get("result_site") or "")
                center = str(it.get("result_center") or "")
                note_content = str(it.get("note") or "")

                new_res_id = str(uuid.uuid4())
                sql_res = text("""
                    INSERT INTO eqa_result (id, round_id, analyte, unit, result_site, result_center, note, created_at, updated_at, provider_analyte) 
                    VALUES (:id, :rid, :analyte, :unit, :site, :center, :note, :created, :updated, :prov_analyte)
                """)
                session.execute(sql_res, {
                    "id": new_res_id, "rid": round_id, "analyte": analyte, "unit": unit,
                    "site": site, "center": center, "note": note_content,
                    "created": now, "updated": now, "prov_analyte": analyte
                })

            session.commit()
        except Exception as e:
            print(f"❌ [EQAService ERROR] save_results: {e}")
            session.rollback()
            raise e
        finally:
            session.close()

    def get_youden_data(self, program_id: str, analyte: str) -> List[Dict[str, Any]]:
        session = SessionLocal()
        try:
            sql = text("""
                SELECT r.round_no, res.result_site, res.result_center, res.unit
                FROM eqa_result res
                JOIN eqa_round r ON res.round_id = r.id
                WHERE r.program_id = :pid AND res.analyte = :analyte
                ORDER BY r.year, r.round_no
            """)
            rows = session.execute(sql, {"pid": program_id, "analyte": analyte}).fetchall()
            data_points = []
            for r in rows:
                lab_val, target_val = self._to_float(r[1]), self._to_float(r[2])
                if lab_val is not None and target_val is not None:
                    data_points.append({"round": r[0], "x": target_val, "y": lab_val, "unit": r[3]})
            return data_points
        except Exception as e:
            print(f"❌ [EQAService ERROR] get_youden_data: {e}")
            return []
        finally:
            session.close()