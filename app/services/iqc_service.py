# -*- coding: utf-8 -*-
"""
app/services/iqc_service.py
(PHIÊN BẢN MASTER - TÍCH HỢP WESTGARD PIPELINE & ORM)
Tự động tính toán Z-Score, Pass/Fail và dán nhãn lỗi Westgard.
Đã fix lỗi get_history 'is_active' và tối ưu Parser.
"""

from __future__ import annotations
from typing import List, Dict, Any, Optional, Tuple
import datetime as dt
import json, os

# Import SQLAlchemy
from sqlalchemy import desc, asc, func,or_
# Imports từ core ORM
from app.core.database_orm import SessionLocal
from app.models.iqc_models import IQCRun, IQCResult
from app.models.catalog_models import CatalogAnalyte

# 🌟 IMPORT BỘ NÃO WESTGARD
from app.utils.westgard import eval_rules, get_highest_priority_violation, eval_multilevel

try:
    import pandas as pd
except ImportError:
    pd = None

# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------
def _to_float(x: Any) -> Optional[float]:
    try:
        if x is None: return None
        s = str(x).strip().replace(",", ".")
        if s == "": return None
        return float(s)
    except Exception:
        return None

def _to_bool(x: Any) -> Optional[int]:
    if x is None: return None
    s = str(x).strip().lower()
    if s in ("1", "true", "yes", "pos", "+", "positive", "dương", "duong"):
        return 1
    if s in ("0", "false", "no", "neg", "-", "negative", "âm", "am"):
        return 0
    return None



# 🌟 THÊM HÀM GỌT TÊN XÉT NGHIỆM VÀO ĐÂY 🌟
def standardize_test_code(raw_name: str) -> str:
    """Hàm gọt giũa tên xét nghiệm từ dài ngoằng về chuẩn mã ngắn"""
    if not raw_name: return ""
    raw_upper = str(raw_name).upper()

    rescue_map = {
        "ALT": ["ALT", "GPT"],
        "AST": ["AST", "GOT"],
        "GGT": ["GGT", "GAMA GLUTAMYL"],
        "AU": ["ACID URIC", "URIC", "UA", "AU"],
        "ALB": ["ALBUMIN", "ALB"],
        "CHO": ["CHOLESTEROL", "CHO"],
        "CRE": ["CREATININ", "CREA", "CRE"],
        "GLU": ["GLUCOSE", "GLU"],
        "HDL": ["HDL"],
        "LDL": ["LDL"],
        "PRO": ["PROTEIN", "PRO"],
        "TRI": ["TRIGLYCERID", "TRI"],
        "UREA": ["UREA", "URE", "URÊ", "URÊA"],
        "FE": ["SẮT", "FE", "IRON"],
        "CA": ["CALCI", "CANXI", "CA"]
    }

    for standard_code, keywords in rescue_map.items():
        if any(kw in raw_upper for kw in keywords):
            return standard_code

    return str(raw_name).strip()

# ------------------------------------------------------------
# IQCService (Master Pipeline)
# ------------------------------------------------------------
class IQCService:
    def __init__(self):
        pass

    def __del__(self):
        pass

    def _get_db(self):
        return SessionLocal()

    # -------------- RUN (Phiên chạy) --------------
    def create_run(self, run_date: str, user: str, device: str, department: str,
                   levels_count: int = 2, run_type: str = "quant") -> str:
        run_time = f"{run_date} 12:00:00"
        db = self._get_db()
        try:
            # 👉 Đã bổ sung "department" vào chuỗi lưu trữ
            meta_note = json.dumps({
                "levels_count": levels_count,
                "run_type": run_type,
                "device_name": device,
                "department": department
            })

            new_run = IQCRun(
                run_date=run_date,
                run_time=run_time,
                department_id=None,  # Vẫn để None nếu em quản lý qua JSON Note
                operator=user,
                device_id=None,  # Vẫn để None nếu em quản lý qua JSON Note
                note=meta_note,
                sync_flag=1
            )
            db.add(new_run)
            db.commit()
            db.refresh(new_run)
            return str(new_run.id)
        except Exception as e:
            db.rollback()
            print(f"❌ [IQCService ERROR] create_run: {e}")
            raise e
        finally:
            db.close()

    def _get_run_meta_orm(self, db, run_id: str) -> Tuple[int, str]:
        run = db.query(IQCRun).filter(IQCRun.id == str(run_id)).first()
        if run and run.note:
            try:
                meta = json.loads(run.note)
                return int(meta.get("levels_count", 2)), str(meta.get("run_type", "quant"))
            except:
                pass
        return 2, "quant"

    # -------------- 🌟 UPSERT RESULTS (WESTGARD PIPELINE) 🌟 --------------
    def upsert_results(self, run_id: str, rows: List[Dict[str, Any]],
                       department: Optional[str] = None,
                       levels_count_default: int = 2,
                       run_type_default: str = "quant") -> int:
        n_saved = 0
        db = self._get_db()

        try:
            levels_count, run_type = self._get_run_meta_orm(db, run_id)
            levels_count = levels_count or levels_count_default
            run_type = run_type or run_type_default

            default_rules = {"1_3s", "1_2s", "2_2s", "R_4s", "4_1s", "10_x", "7_t"}

            for row_data in rows:
                test_code = (row_data.get("test_code") or "").strip()
                if not test_code: continue
                unit = (row_data.get("unit") or "").strip()

                test_level_data = {}
                current_z_scores = {}

                for lv_index in range(1, levels_count + 1):
                    level_str = f"L{lv_index}"

                    if level_str not in row_data and f"cat_{level_str}" not in row_data and f"qual_{level_str}" not in row_data:
                        continue

                    val_str, val_num, val_cat, val_bool = None, None, None, None
                    data_found = False

                    if run_type == "quant":
                        val = row_data.get(level_str)
                        vnum = _to_float(val)
                        if vnum is not None:
                            val_str, val_num, data_found = str(val), vnum, True
                    elif run_type == "qual":
                        q_val = row_data.get(f"qual_{level_str}")
                        bv = _to_bool(q_val)
                        if bv is not None:
                            val_str, val_bool, data_found = ("POS" if bv == 1 else "NEG"), bv, True
                    elif run_type == "semi":
                        cat_val = row_data.get(f"cat_{level_str}")
                        if cat_val is not None:
                            val_str, val_cat, data_found = str(cat_val), cat_val, True

                    if not data_found: continue

                    # 👉 BẮT LẤY TÊN LOT TỪ GIAO DIỆN GỬI XUỐNG
                    lot_no_from_ui = row_data.get(f"lot_{level_str}", "")

                    # BƯỚC 1: Tìm thông số mục tiêu (Tìm bằng Python để chống lỗi Unicode SQLite)
                    tc_lower = test_code.lower().strip()
                    lv_lower = level_str.lower().strip()

                    candidates = db.query(CatalogAnalyte).filter(CatalogAnalyte.sync_flag != 2).all()

                    analyte = None
                    for a in candidates:
                        a_lvl = str(getattr(a, 'level', '')).lower().strip()
                        if a_lvl != lv_lower: continue

                        a_tc = str(getattr(a, 'test_code', '')).lower().strip()
                        a_tn = str(getattr(a, 'test_name', '')).lower().strip()
                        a_lims = str(getattr(a, 'lims_code', '')).lower().strip()

                        if tc_lower in [a_tc, a_tn, a_lims]:
                            analyte = a
                            break

                    analyte_id = analyte.id if analyte else None
                    lot_id_current = analyte.lot_id if analyte else None

                    mean = getattr(analyte, 'mean', 0.0) if analyte else 0.0
                    sd = getattr(analyte, 'sd', 0.0) if analyte else 0.0
                    sigma_val = getattr(analyte, 'sigma', None) if analyte else None

                    z_score = None
                    pass_fail = 1
                    violation_rule = None

                    # BƯỚC 2: Kích hoạt Westgard Đơn mức
                    if run_type == "quant" and sd > 0.0:
                        query_history = db.query(IQCResult.value_num).join(IQCRun).filter(
                            IQCResult.test_code == test_code,
                            IQCResult.level == level_str,
                            IQCResult.value_num.isnot(None)
                        )

                        if lot_id_current:
                            query_history = query_history.join(
                                CatalogAnalyte, IQCResult.analyte_id == CatalogAnalyte.id
                            ).filter(CatalogAnalyte.lot_id == lot_id_current)

                        history_records = query_history.order_by(
                            IQCRun.run_date.desc(),
                            IQCRun.run_time.desc()
                        ).limit(19).all()

                        history_vals = [r[0] for r in reversed(history_records)]
                        history_vals.append(val_num)

                        z_score = round((val_num - mean) / sd, 2)
                        wg_result = eval_rules(history_vals, mean, sd, default_rules, sigma=sigma_val)

                        if wg_result.get("last_z") is not None:
                            z_score = wg_result.get("last_z")

                        violated = wg_result.get("violated", [])
                        if violated:
                            violation_rule = get_highest_priority_violation(violated)
                            if violation_rule != "1_2s": pass_fail = 0

                    # 👉 ĐỒNG BỘ MÃ LỖI: Ưu tiên lấy những gì Giao diện đã tính toán ra
                    ui_pass_fail = row_data.get(f"pass_fail_{level_str}")
                    ui_violation = row_data.get(f"violation_{level_str}")

                    if ui_pass_fail is not None: pass_fail = ui_pass_fail
                    if ui_violation: violation_rule = ui_violation

                    test_level_data[level_str] = {
                        "val_str": val_str,
                        "val_num": val_num,
                        "analyte_id": analyte_id,
                        "z_score": z_score,
                        "pass_fail": pass_fail,
                        "violation_rule": violation_rule,

                        # Cất tên LOT vào bộ nhớ tạm
                        "lot_no": lot_no_from_ui
                    }

                    if z_score is not None:
                        current_z_scores[level_str] = z_score

                # BƯỚC 2.5: ĐÁNH GIÁ WESTGARD ĐA MỨC
                if run_type == "quant" and len(current_z_scores) >= 2:
                    multi_violations = eval_multilevel(current_z_scores)
                    for lvl, m_rule in multi_violations.items():
                        s_rule = test_level_data[lvl]["violation_rule"]
                        combined_rules = [r for r in (s_rule, m_rule) if r]
                        best_rule = get_highest_priority_violation(combined_rules) if combined_rules else None

                        test_level_data[lvl]["violation_rule"] = best_rule
                        if best_rule and best_rule != "1_2s":
                            test_level_data[lvl]["pass_fail"] = 0

                # BƯỚC 3: LƯU THẲNG VÀO ORM
                for level_str, data in test_level_data.items():

                    # 🌟 QUAN TRỌNG NHẤT: Đóng gói LOT và Department vào chuỗi JSON 🌟
                    extra_note = json.dumps({
                        "lot": data.get("lot_no", ""),
                        "department": department or "",
                        "sdi": data.get("z_score"),
                        "violation": data.get("violation_rule")
                    })

                    existing_result = db.query(IQCResult).filter(
                        IQCResult.run_id == str(run_id),
                        IQCResult.test_code == test_code,
                        IQCResult.level == level_str
                    ).first()

                    if existing_result:
                        existing_result.value = data["val_str"]
                        existing_result.value_num = data["val_num"]
                        existing_result.unit = unit
                        existing_result.analyte_id = data["analyte_id"]

                        if hasattr(existing_result, 'z_score'): existing_result.z_score = data["z_score"]
                        existing_result.pass_fail = data["pass_fail"]
                        if hasattr(existing_result, 'violation_rule'): existing_result.violation_rule = data[
                            "violation_rule"]

                        existing_result.note = extra_note  # Ghi đè NOTE
                        existing_result.sync_flag = 1
                    else:
                        # Cách khởi tạo an toàn bằng dictionary (dict), không sợ văng app
                        params = {
                            "run_id": str(run_id),
                            "test_code": test_code,
                            "level": level_str,
                            "value": data["val_str"],
                            "value_num": data["val_num"],
                            "unit": unit,
                            "analyte_id": data["analyte_id"],
                            "pass_fail": data["pass_fail"],
                            "note": extra_note,  # Ghi NOTE
                            "sync_flag": 1
                        }

                        # Chỉ gán vào Model nếu Model thực sự có cột đó
                        if hasattr(IQCResult, 'z_score'): params["z_score"] = data["z_score"]
                        if hasattr(IQCResult, 'violation_rule'): params["violation_rule"] = data["violation_rule"]
                        if hasattr(IQCResult, 'is_active'):
                            params["is_active"] = 1
                        elif hasattr(IQCResult, 'active'):
                            params["active"] = 1

                        new_res = IQCResult(**params)
                        db.add(new_res)
                    n_saved += 1

            db.commit()
            return n_saved
        except Exception as e:
            db.rollback()
            print(f"❌ [IQCService ERROR] upsert_results: {e}")
            raise e
        finally:
            db.close()
    # -------------- LIST/GET RESULTS (Đọc kết quả) --------------

    def get_history(self,
                    department: Optional[str] = None,
                    run_date_from: Optional[str] = None,
                    run_date_to: Optional[str] = None,
                    test_code: Optional[str] = None,
                    lot_no: Optional[str] = None,
                    level: Optional[str] = None,
                    limit: int = 200,
                    sort_order: str = "DESC",
                    active_only: bool = False
                    ) -> List[Dict[str, Any]]:
        """Lấy lịch sử kết quả (Đã bọc lót Westgard & Python Filter)."""
        db = self._get_db()
        try:
            query = db.query(IQCResult, IQCRun).join(IQCRun, IQCResult.run_id == IQCRun.id)

            if run_date_from and run_date_to:
                query = query.filter(IQCRun.run_date.between(run_date_from, run_date_to))
            elif run_date_from:
                query = query.filter(IQCRun.run_date >= run_date_from)
            elif run_date_to:
                query = query.filter(IQCRun.run_date <= run_date_to)

            # ❌ ĐÃ BỎ LỌC test_code BẰNG SQL ❌
            # Vì SQLite phân biệt Hoa/Thường và Tiếng Việt rất kém,
            # Ta sẽ dời việc lọc test_code xuống xử lý bằng Python ở vòng lặp bên dưới.

            if level:
                query = query.filter(func.lower(IQCResult.level) == level.lower().strip())

            if lot_no:
                query = query.filter(IQCResult.note.ilike(f"%{lot_no.strip()}%"))

            # [FIXED] Xử lý an toàn cột trạng thái
            if active_only:
                if hasattr(IQCResult, 'is_active'):
                    query = query.filter(IQCResult.is_active == 1)
                elif hasattr(IQCResult, 'active'):
                    query = query.filter(IQCResult.active == 1)
                elif hasattr(IQCResult, 'status'):
                    query = query.filter(IQCResult.status == 'active')

            # --- Sắp xếp ---
            if (sort_order or "DESC").upper() == "ASC":
                query = query.order_by(asc(IQCRun.run_date), asc(IQCRun.run_time), asc(IQCResult.id))
            else:
                query = query.order_by(desc(IQCRun.run_date), desc(IQCRun.run_time), desc(IQCResult.id))

            # 👉 MẸO: Nới lỏng SQL limit một chút vì ta lọc bằng Python,
            # để đảm bảo lúc nào cũng lấy đủ số lượng 'limit' thực tế.
            query = query.limit(limit * 5 if test_code else limit)

            results = query.all()
            data_list = []

            # 👉 CHUẨN BỊ TỪ KHÓA ĐỂ LỌC BẰNG PYTHON (Đưa tất cả về chữ thường)
            tc_target_lower = test_code.lower().strip() if test_code else None

            for res, run in results:
                # 🌟 KHIÊN BẢO VỆ 1: Lọc test_code bằng Python (Vô đối với Tiếng Việt, In Hoa, In Thường)
                if tc_target_lower:
                    db_tc = (res.test_code or "").lower().strip()
                    if db_tc != tc_target_lower:
                        continue  # Bỏ qua dòng này nếu tên xét nghiệm không khớp

                # 🌟 KHIÊN BẢO VỆ 2: Đảm bảo số lượng trả về chuẩn đúng giới hạn limit
                if len(data_list) >= limit:
                    break

                # 1. Trích xuất extra từ IQCResult (note)
                extra = {}
                try:
                    if res.note and "{" in res.note:
                        extra = json.loads(res.note)
                except:
                    pass

                # 2. Trích xuất thông tin từ IQCRun (note) - Lấy Thiết bị & Phòng ban
                run_meta = {}
                try:
                    if run.note and "{" in run.note:
                        run_meta = json.loads(run.note)
                except:
                    pass

                # An toàn lấy giá trị is_active để trả về UI
                is_act = getattr(res, 'is_active', getattr(res, 'active', 1))

                item = {
                    "id": str(res.id),
                    "run_date": run.run_date,
                    "run_time": run.run_time,
                    "user": run.operator,

                    # Ưu tiên lấy từ run_meta, nếu không có thì lấy từ extra
                    "run_type": run_meta.get("run_type", extra.get("run_type", "quant")),
                    "test_code": res.test_code,
                    "level": res.level,

                    # Kéo Thiết bị và Phòng ban
                    "department": run_meta.get("department", extra.get("department", "")),
                    "device": run_meta.get("device_name", ""),

                    "value": res.value,
                    "unit": res.unit,
                    "lot": extra.get("lot", ""),
                    "value_num": res.value_num,
                    "pass_fail": res.pass_fail,

                    # Kéo mã WESTGARD từ DB lên
                    "violation_rule": getattr(res, 'violation_rule', ''),

                    "sdi": extra.get("sdi", getattr(res, 'z_score', None)),
                    "note": res.note,
                    "is_active": is_act,
                    "value_cat": extra.get("value_cat"),
                    "value_score": extra.get("value_score"),
                    "value_bool": extra.get("value_bool")
                }
                data_list.append(item)

            return data_list

        except Exception as e:
            print(f"[IQCService ERROR] get_history: {e}")
            return []
        finally:
            db.close()

    # --- ADD NOTE ---
    def add_note_to_result(self, result_id: str, note: str) -> bool:
        db = self._get_db()
        try:
            res = db.query(IQCResult).filter(IQCResult.id == str(result_id)).first()
            if res:
                res.note = note
                res.sync_flag = 1
                db.commit()
                return True
            return False
        except Exception as e:
            print(f"[IQCService ERROR] add_note: {e}")
            db.rollback()
            return False
        finally:
            db.close()

    # --- SET ACTIVE ---
    def set_result_active_status(self, result_id: str, is_active: bool) -> bool:
        db = self._get_db()
        try:
            res = db.query(IQCResult).filter(IQCResult.id == str(result_id)).first()
            if res:
                if hasattr(res, 'is_active'):
                    res.is_active = 1 if is_active else 0
                elif hasattr(res, 'active'):
                    res.active = 1 if is_active else 0
                res.sync_flag = 1
                db.commit()
                return True
            return False
        except Exception as e:
            print(f"[IQCService ERROR] set_active: {e}")
            db.rollback()
            return False
        finally:
            db.close()

    # ------------------------------------------------------------
    # IMPORT EXCEL
    # ------------------------------------------------------------
    def import_qc_from_excel(self, file_path: str, lot_id: str) -> Dict[str, Any]:
        """Nhập QC từ Excel. Tự động nhận diện Test dựa trên LIMS Code hoặc Test Code."""
        try:
            from openpyxl import load_workbook
        except ImportError:
            return {"success": False, "msg": "Thiếu thư viện openpyxl. Hãy cài đặt: pip install openpyxl"}

        session = self._get_db()
        count_success = 0

        try:
            analytes = session.query(CatalogAnalyte).filter(
                CatalogAnalyte.lot_id == str(lot_id),
                CatalogAnalyte.sync_flag != 2
            ).all()

            mapping = {}
            for a in analytes:
                if a.lims_code: mapping[a.lims_code.strip().lower()] = a
                if a.test_code: mapping[a.test_code.strip().lower()] = a
                if a.test_name: mapping[a.test_name.strip().lower()] = a

            if not mapping:
                return {"success": False, "msg": "Lot này chưa có xét nghiệm nào."}

            wb = load_workbook(file_path, data_only=True)
            ws = wb.active

            headers = []
            for cell in ws[1]:
                headers.append(str(cell.value).strip().lower() if cell.value else "")

            for row in ws.iter_rows(min_row=2, values_only=True):
                raw_date = row[0]
                if not raw_date: continue

                run_date_str = dt.datetime.now().strftime("%Y-%m-%d")
                if isinstance(raw_date, (dt.datetime, dt.date)):
                    run_date_str = raw_date.strftime("%Y-%m-%d")
                else:
                    try:
                        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
                            try:
                                run_date_str = dt.datetime.strptime(str(raw_date), fmt).strftime("%Y-%m-%d")
                                break
                            except:
                                pass
                    except:
                        pass

                run_id = self.create_run(
                    run_date=run_date_str,
                    user="ExcelImport",
                    device="Unknown",
                    department="General"
                )

                for idx, val in enumerate(row):
                    if idx == 0: continue
                    if idx >= len(headers): break

                    header = headers[idx]

                    if header in mapping:
                        analyte = mapping[header]

                        val_num = _to_float(val)
                        if val_num is None: continue

                        mean = getattr(analyte, 'mean', 0) or 0
                        sd = getattr(analyte, 'sd', 1) or 1
                        sdi = 0.0
                        if sd > 0:
                            sdi = (val_num - mean) / sd

                        note_data = {
                            "sdi": round(sdi, 2),
                            "lot_id": str(lot_id),
                            "import_source": "excel"
                        }

                        new_res = IQCResult(
                            run_id=str(run_id),
                            test_code=analyte.test_code,
                            level=getattr(analyte, 'level', 'L1') or "L1",
                            value=str(val_num),
                            value_num=val_num,
                            unit=analyte.unit,
                            pass_fail=1,
                            is_active=1,
                            sync_flag=1,
                            note=json.dumps(note_data)
                        )
                        session.add(new_res)
                        count_success += 1

            session.commit()
            return {"success": True, "msg": f"Đã nhập thành công {count_success} kết quả."}

        except Exception as e:
            session.rollback()
            return {"success": False, "msg": f"Lỗi Import: {str(e)}"}
        finally:
            session.close()

    # =========================================================================
    # [CORE] LOGIC GIẢI MÃ DỮ LIỆU CHUNG (Thay thế _parse_raw_data)
    # =========================================================================

    def _parse_data_common(self, content: str) -> List[Dict]:
        """
        [CORE] Phân tích chuỗi dữ liệu (ASTM hoặc Text/CSV).
        - Tự động tìm Giá trị ở index 8 (Sphera), 3, hoặc 4.
        - Tự động lấy Đơn vị (Unit) ở index 4.
        """
        results = []
        try:
            lines = content.splitlines()
            for line in lines:
                line = line.strip()
                if not line: continue

                # --- A. XỬ LÝ ASTM (Bắt đầu bằng R|) ---
                if 'R|' in line:
                    parts = line.split('|')
                    if len(parts) > 2:
                        test_code = parts[2].strip()
                        value = ""
                        unit = ""

                        # 1. Tìm GIÁ TRỊ (VALUE)
                        if len(parts) > 8 and parts[8].strip():
                            value = parts[8].strip()
                        elif len(parts) > 3 and parts[3].strip():
                            val_check = parts[3].strip()
                            if val_check.replace('.', '', 1).isdigit(): value = val_check
                        elif len(parts) > 4 and parts[4].strip():
                            val_check = parts[4].strip()
                            if val_check.replace('.', '', 1).isdigit(): value = val_check

                        # 2. Tìm ĐƠN VỊ (UNIT)
                        if len(parts) > 4:
                            candidate = parts[4].strip()
                            if candidate and candidate != value:
                                unit = candidate

                        if '^' in test_code:
                            test_code = test_code.split('^')[0]

                        # 🌟 BỌC THÉP TẠI ĐÂY: Ép tên dài thành tên ngắn 🌟
                        test_code = standardize_test_code(test_code)

                        if test_code and value:
                            results.append({
                                "test_code": test_code,
                                "value": value,
                                "unit": unit
                            })

                # --- B. XỬ LÝ TEXT/CSV ---
                elif ',' in line or '\t' in line:
                    sep = ',' if ',' in line else '\t'
                    parts = line.split(sep)
                    if len(parts) >= 2:
                        t_c = parts[0].strip()

                        # 🌟 BỌC THÉP TẠI ĐÂY: Ép tên cho cả file CSV/TXT 🌟
                        t_c = standardize_test_code(t_c)

                        t_v = parts[1].strip()
                        t_u = parts[2].strip() if len(parts) > 2 else ""

                        if t_v.lower() not in ['value', 'kq', 'result', 'unit']:
                            results.append({
                                "test_code": t_c,
                                "value": t_v,
                                "unit": t_u
                            })

        except Exception as e:
            print(f"[Parser] Lỗi phân tích: {e}")

        return results

    # =========================================================================
    # 5. DEVICE INTEGRATION (FILE)
    # =========================================================================
    def read_machine_file_by_lot(self, folder_path: str, lot_code: str, target_date: dt.date) -> List[Dict]:
        if not folder_path or not os.path.exists(folder_path) or not lot_code:
            return []

        target_file = None
        SUPPORTED_EXTS = ['.astm', '.txt', '.csv']

        try:
            all_files = os.listdir(folder_path)
            for fname in all_files:
                name, ext = os.path.splitext(fname)
                if name.lower() == lot_code.lower() and ext.lower() in SUPPORTED_EXTS:
                    full_path = os.path.join(folder_path, fname)
                    mtime = os.path.getmtime(full_path)
                    file_date = dt.datetime.fromtimestamp(mtime).date()
                    if file_date == target_date:
                        target_file = full_path
                        break
        except Exception as e:
            print(f"[IQC] Lỗi quét thư mục: {e}")
            return []

        if not target_file: return []

        encodings_to_try = ['utf-8', 'latin-1', 'cp1252']
        results = []
        content = ""
        read_success = False

        for enc in encodings_to_try:
            try:
                with open(target_file, 'r', encoding=enc) as f:
                    content = f.read()
                    read_success = True
                    break
            except UnicodeDecodeError:
                continue
            except Exception:
                break

        if read_success:
            results = self._parse_data_common(content)
            for item in results:
                if not item.get('lot'):
                    item['lot'] = lot_code

        return results

    # =========================================================================
    # 6. TCP/IP INTEGRATION
    # =========================================================================
    def receive_data_via_tcp(self, ip: str, port: int, timeout: int = 5) -> List[Dict]:
        raw_data = b""
        import socket
        import time

        print(f"[TCP] Đang kết nối tới {ip}:{port}...")

        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                s.connect((ip, int(port)))
                time.sleep(0.5)

                start_time = time.time()
                while True:
                    try:
                        chunk = s.recv(4096)
                        if not chunk: break

                        raw_data += chunk
                        if b'\x04' in chunk or b'\x03' in chunk:
                            print("[TCP] Đã nhận ký tự kết thúc (EOT/ETX).")
                            break

                        if raw_data and len(chunk) < 4096:
                            s.settimeout(1.0)

                    except socket.timeout:
                        if raw_data:
                            break
                        if time.time() - start_time > timeout:
                            break
                        continue
        except Exception as e:
            print(f"[TCP] Lỗi kết nối: {e}")
            return []

        if not raw_data: return []

        content = ""
        encodings = ['utf-8', 'latin-1', 'cp1252']
        for enc in encodings:
            try:
                content = raw_data.decode(enc)
                break
            except:
                continue

        results = self._parse_data_common(content)
        return results

    # =========================================================================
    # 7. RS232 INTEGRATION (SERIAL PORT)
    # =========================================================================
    def receive_data_via_serial(self, port: str, baudrate: int,
                                parity: str = 'N', stopbits: int = 1,
                                bytesize: int = 8, timeout: int = 5) -> List[Dict]:
        raw_data = b""
        import time
        try:
            import serial
        except ImportError:
            print("[Serial] Chưa cài đặt module 'pyserial'")
            return []

        ser = None
        try:
            parity_map = {'N': serial.PARITY_NONE, 'E': serial.PARITY_EVEN, 'O': serial.PARITY_ODD}
            p_val = parity_map.get(str(parity).upper(), serial.PARITY_NONE)

            ser = serial.Serial(
                port=port, baudrate=int(baudrate), bytesize=int(bytesize),
                parity=p_val, stopbits=int(stopbits), timeout=timeout
            )
            time.sleep(0.5)

            start_time = time.time()
            while True:
                if ser.in_waiting > 0:
                    chunk = ser.read(ser.in_waiting)
                    raw_data += chunk
                    if b'\x04' in chunk or b'\x03' in chunk:
                        break
                    start_time = time.time()
                else:
                    if raw_data and (time.time() - start_time > 1.0):
                        break
                    if time.time() - start_time > timeout:
                        break
                    time.sleep(0.1)
        except Exception as e:
            print(f"[Serial] Lỗi kết nối: {e}")
            return []
        finally:
            if ser and ser.is_open:
                ser.close()

        if not raw_data: return []

        content = ""
        encodings = ['utf-8', 'latin-1', 'cp1252']
        for enc in encodings:
            try:
                content = raw_data.decode(enc)
                break
            except:
                continue

        results = self._parse_data_common(content)
        return results

    # --- DELETE / UPDATE RESULT ---
    def delete_result(self, result_id: str) -> bool:
        db = self._get_db()
        try:
            db.query(IQCResult).filter(IQCResult.id == str(result_id)).delete()
            db.commit()
            return True
        except Exception as e:
            db.rollback()
            print(f"[IQCService] Delete Result Error: {e}")
            return False
        finally:
            db.close()

    def update_result_value(self, result_id: str, new_val: str, new_unit: str, run_type: str = "quant") -> bool:
        db = self._get_db()
        try:
            res = db.query(IQCResult).filter(IQCResult.id == str(result_id)).first()
            if not res: return False

            res.value = new_val
            res.unit = new_unit
            res.sync_flag = 1

            rt = str(run_type).lower()
            if rt == 'quant':
                res.value_num = _to_float(new_val)
            elif rt == 'qual':
                b_val = _to_bool(new_val)
                res.value_bool = b_val
                if b_val == 1: res.value = "POS"
                elif b_val == 0: res.value = "NEG"
            elif rt == 'semi':
                res.value_cat = new_val
                res.value_score = _to_float(new_val)

            db.commit()
            return True
        except Exception as e:
            db.rollback()
            print(f"[Update Error] {e}")
            return False
        finally:
            db.close()