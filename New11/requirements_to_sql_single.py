#!/usr/bin/env python3
from __future__ import annotations
INPUT_PATH = r"/mnt/data/sample_requirements_with_joins.csv"
INPUT_SHEET = "Sheet1"
OUTPUT_CSV = r"/mnt/data/output_sql_single.csv"
OUTPUT_XLSX = None
LOG_LEVEL = "INFO"

import json, logging, os, re, sys
from typing import Any, Dict, List, Optional, Union
try:
    import pandas as pd
except Exception:
    pd = None

def safe_split_commas(text: Optional[str]) -> List[str]:
    if not text or not isinstance(text, str): return []
    parts, buf, depth = [], [], 0
    in_single = in_double = False
    for ch in text:
        if ch == "'" and not in_double: in_single = not in_single
        elif ch == '"' and not in_single: in_double = not in_double
        elif ch == '(' and not in_single and not in_double: depth += 1
        elif ch == ')' and not in_single and not in_double and depth > 0: depth -= 1
        if ch == ',' and not in_single and not in_double and depth == 0:
            parts.append(''.join(buf).strip()); buf = []
        else:
            buf.append(ch)
    if buf: parts.append(''.join(buf).strip())
    return [p for p in parts if p]

def is_json_like(s: Any) -> bool:
    if not isinstance(s, str): return False
    s = s.strip()
    return (s.startswith('{') and s.endswith('}')) or (s.startswith('[') and s.endswith(']'))

def json_loads_safe(s: Any):
    if not isinstance(s, str): return None
    try: return json.loads(s)
    except Exception: return None

def replace_params_placeholders(text: str, params: Dict[str, Any]):
    used_params: Dict[str, Any] = {}
    def repl(m):
        name = m.group(1).strip()
        if name in params: used_params[name] = params[name]
        return f":{name}"
    out = re.sub(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", repl, text)
    return out, used_params

def apply_params_in_json(val: Any, params: Dict[str, Any], used_params: Dict[str, Any]):
    if isinstance(val, str):
        m = re.fullmatch(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", val.strip())
        if m:
            name = m.group(1)
            if name in params: used_params[name] = params[name]
            return f":{name}"
        return val
    if isinstance(val, list):
        return [apply_params_in_json(x, params, used_params) for x in val]
    if isinstance(val, dict):
        return {k: apply_params_in_json(v, params, used_params) for k, v in val.items()}
    return val

def parse_order_by(order_by: Optional[str]) -> List[str]:
    return [it.strip() for it in safe_split_commas(order_by) if (it or '').strip()]

def parse_group_by(group_by: Optional[str]) -> List[str]:
    return [x for x in safe_split_commas(group_by) if x]

def parse_select_columns(select_cols: str) -> List[str]:
    return [c for c in safe_split_commas(select_cols) if c]

def normalize_bool(val: Any) -> Optional[bool]:
    if val is None: return None
    if isinstance(val, bool): return val
    s = str(val).strip().lower()
    if s in {'1','true','t','yes','y'}: return True
    if s in {'0','false','f','no','n'}: return False
    return None

def criteria_to_where(criteria: Any, params: Dict[str, Any]):
    used: Dict[str, Any] = {}
    if criteria is None or (isinstance(criteria, str) and not criteria.strip()):
        return "", used
    if isinstance(criteria, str) and not is_json_like(criteria):
        out, used = replace_params_placeholders(criteria, params)
        out = re.sub(r"=\s*NULL\b", "IS NULL", out, flags=re.IGNORECASE)
        out = re.sub(r"!=\s*NULL\b", "IS NOT NULL", out, flags=re.IGNORECASE)
        return out, used
    if isinstance(criteria, str):
        criteria = json_loads_safe(criteria)
    def render_item(item: Dict[str, Any]) -> str:
        if "group" in item:
            inner = [render_item(x) for x in (item.get("group") or []) if isinstance(x, dict)]
            inner = [s for s in inner if s]
            joiner = (item.get("logic") or "AND").upper()
            return "(" + f" {joiner} ".join(inner) + ")" if inner else ""
        col = item.get("col")
        op = (item.get("op") or "=").upper()
        val = item.get("val")
        if val is not None:
            val = apply_params_in_json(val, params, used)
        if op in {"IS NULL", "IS NOT NULL"}:
            return f"{col} {op}" if col else ""
        if op in {"IN","NOT IN"} and isinstance(val, list):
            vals = []
            for v in val:
                if isinstance(v, str) and not v.startswith(":") and not (v.startswith("'") and v.endswith("'")):
                    vals.append("'" + v.replace("'", "''") + "'")
                else:
                    vals.append(str(v))
            return f"{col} {op} (" + ", ".join(vals) + ")"
        if op == "BETWEEN" and isinstance(val, list) and len(val) == 2:
            def fmt(v):
                if isinstance(v, str) and not v.startswith(":") and not (v.startswith("'") and v.endswith("'")):
                    return "'" + v.replace("'", "''") + "'"
                return str(v)
            return f"{col} BETWEEN {fmt(val[0])} AND {fmt(val[1])}"
        def fmt_scalar(v):
            if isinstance(v, str) and not v.startswith(":") and not (v.startswith("'") and v.endswith("'")):
                return "'" + v.replace("'", "''") + "'"
            return str(v)
        if col is None: return ""
        return f"{col} {op} {fmt_scalar(val)}"
    if isinstance(criteria, list):
        parts = [render_item(it) for it in criteria if isinstance(it, dict)]
        parts = [p for p in parts if p]
        return " AND ".join(parts), used
    if isinstance(criteria, dict):
        return render_item(criteria), used
    return "", used

from typing import Union
def _render_on_conditions(spec: Union[List[Dict[str, Any]], Dict[str, Any]]) -> str:
    if isinstance(spec, list):
        parts = []
        for cond in spec:
            if not isinstance(cond, dict): continue
            left = cond.get("left"); op = (cond.get("op") or "=").upper(); right = cond.get("right")
            if left and right:
                parts.append(f"{left} {op} {right}")
        return " AND ".join(parts)
    if isinstance(spec, dict):
        if "group" in spec:
            inner = [_render_on_conditions(x) for x in (spec.get("group") or [])]
            inner = [s for s in inner if s]
            joiner = (spec.get("logic") or "AND").upper()
            return "(" + f" {joiner} ".join(inner) + ")" if inner else ""
        else:
            left = spec.get("left"); op = (spec.get("op") or "=").upper(); right = spec.get("right")
            if left and right:
                return f"{left} {op} {right}"
    return ""

def build_joins(joins_json: Any) -> str:
    if not joins_json: return ""
    if isinstance(joins_json, str):
        joins_json = json_loads_safe(joins_json)
    if not isinstance(joins_json, list):
        return ""
    parts: List[str] = []
    for j in joins_json:
        if not isinstance(j, dict): continue
        jtype = (j.get("type") or "inner").strip().upper()
        if jtype not in {"INNER","LEFT","RIGHT","FULL","CROSS"}: jtype = "INNER"
        table = j.get("table") or j.get("name")
        alias = j.get("alias")
        hint = j.get("hint")
        method = (j.get("method") or "on").strip().lower()
        on_spec = j.get("on")
        using_cols = j.get("using")
        if not table: 
            continue
        head = (hint + " " if hint else "") + f"{jtype} JOIN {table}"
        if alias and alias not in table.split():
            head += f" {alias}"
        if jtype == "CROSS":
            parts.append(head); continue
        if method == "using" and isinstance(using_cols, list) and using_cols:
            cols = ", ".join(using_cols)
            parts.append(f"{head} USING ({cols})"); continue
        cond = _render_on_conditions(on_spec) if on_spec is not None else ""
        parts.append(f"{head} ON {cond or '1=1'}")
    return "\n".join(parts)

def build_select_sql(row: Dict[str, Any]):
    messages: List[str] = []
    rid = str(row.get("Requirement_ID", "")).strip()
    target = str(row.get("Target_Table", "")).strip()
    select_cols = str(row.get("Select_Columns", "")).strip()
    if not rid: messages.append("Missing Requirement_ID")
    if not target: messages.append("Missing Target_Table")
    if not select_cols: messages.append("Missing Select_Columns")
    if messages: return "", {}, messages
    distinct_flag = normalize_bool(row.get("Distinct_Flag"))
    select_list = parse_select_columns(select_cols)
    window_exprs = row.get("Window_Functions_JSON")
    window_exprs = json_loads_safe(window_exprs) if isinstance(window_exprs, str) else window_exprs
    if isinstance(window_exprs, list):
        for item in window_exprs:
            if isinstance(item, dict) and item.get("alias") and item.get("expr"):
                partition_by = item.get("partition_by") or []
                order_by = item.get("order_by") or []
                frame = item.get("frame")
                over_parts = []
                if partition_by: over_parts.append("PARTITION BY " + ", ".join(partition_by))
                if order_by: over_parts.append("ORDER BY " + ", ".join(order_by))
                if frame: over_parts.append(frame)
                over_clause = " OVER (" + " ".join(over_parts) + ")" if over_parts else " OVER ()"
                select_list.append(f"{item['expr']}{over_clause} AS {item['alias']}")
    if not select_list:
        messages.append("Empty Select_Columns after parsing")
        return "", {}, messages
    select_clause = "SELECT " + ("DISTINCT " if distinct_flag else "") + ", ".join(select_list)
    from_clause = f"FROM {target}"
    joins_clause = build_joins(row.get("Joins_JSON"))
    joins_clause = ("\n" + joins_clause) if joins_clause else ""
    params_all = row.get("Parameters_JSON")
    params_all = json_loads_safe(params_all) if isinstance(params_all, str) else params_all
    if not isinstance(params_all, dict):
        params_all = {}
        messages.append("Parameters_JSON is not a JSON object; ignoring.")
    where_text, used_params_where = criteria_to_where(row.get("Criteria"), params_all)
    where_clause = f"WHERE {where_text}" if where_text else ""
    group_items = parse_group_by(row.get("Group_By"))
    group_clause = "GROUP BY " + ", ".join(group_items) if group_items else ""
    having_text, used_params_having = criteria_to_where(row.get("Having"), params_all)
    having_clause = f"HAVING {having_text}" if having_text else ""
    order_items = parse_order_by(row.get("Order_By"))
    order_clause = "ORDER BY " + ", ".join(order_items) if order_items else ""
    limit_val = str(row.get("Limit", "")).strip()
    offset_val = str(row.get("Offset", "")).strip()
    limit_clause = ""
    if limit_val.isdigit():
        limit_clause = f"LIMIT {limit_val}"
        if offset_val.isdigit(): limit_clause += f" OFFSET {offset_val}"
    elif offset_val.isdigit():
        limit_clause = f"OFFSET {offset_val}"
    parts = [select_clause, from_clause, joins_clause, where_clause, group_clause, having_clause, order_clause, limit_clause]
    sql = "\n".join([p for p in parts if p])
    used_params = {}; used_params.update(used_params_where); used_params.update(used_params_having)
    return sql, used_params, messages

def read_input(path: str, sheet: Optional[str]):
    if pd is None:
        raise RuntimeError("pandas is required but not installed. pip install pandas")
    ext = os.path.splitext(path.lower())[1]
    if ext in {".xlsx",".xls"}:
        return pd.read_excel(path, sheet_name=sheet or 0, dtype=str, keep_default_na=False)
    if ext == ".csv":
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    raise ValueError(f"Unsupported file extension: {ext}")

def process_dataframe(df_in: "pd.DataFrame") -> "pd.DataFrame":
    if pd is None:
        raise RuntimeError("pandas is required but not installed.")
    cols_needed = [
        "Requirement_ID","Target_Table","Select_Columns","Criteria","Distinct_Flag","Group_By","Having",
        "Order_By","Limit","Offset","Joins_JSON","Window_Functions_JSON","Parameters_JSON","Notes"
    ]
    for c in cols_needed:
        if c not in df_in.columns:
            df_in[c] = ""
    out_rows = []
    for _, row in df_in.iterrows():
        row_dict = {k: (None if pd.isna(v) else v) for k, v in row.items()}
        sql, used_params, messages = build_select_sql(row_dict)
        status = "OK" if not messages else ("ERROR" if any("Missing" in m for m in messages) else "OK")
        out_rows.append({
            **row_dict,
            "SQL_Query": sql,
            "SQL_Params_JSON": json.dumps(used_params, ensure_ascii=False),
            "Validation_Status": status,
            "Validation_Message": "; ".join(messages)
        })
    return pd.DataFrame(out_rows)

def write_outputs(df: "pd.DataFrame", out_csv: Optional[str], out_excel: Optional[str]):
    if pd is None: raise RuntimeError("pandas is required but not installed.")
    if out_csv: df.to_csv(out_csv, index=False)
    if out_excel: df.to_excel(out_excel, index=False)

def run():
    logging.basicConfig(level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(message)s")
    if not os.path.exists(INPUT_PATH):
        logging.error("Input not found: %s", INPUT_PATH)
        return 2
    try:
        df_in = read_input(INPUT_PATH, INPUT_SHEET)
    except Exception as e:
        logging.exception("Failed to read input: %s", e); return 3
    try:
        df_out = process_dataframe(df_in)
    except Exception as e:
        logging.exception("Failed to process: %s", e); return 4
    try:
        write_outputs(df_out, OUTPUT_CSV, OUTPUT_XLSX)
    except Exception as e:
        logging.exception("Failed to write outputs: %s", e); return 5
    logging.info("Done. Wrote outputs to: %s%s",
                 OUTPUT_CSV or "<None>",
                 (", " + OUTPUT_XLSX) if OUTPUT_XLSX else "")
    return 0

if __name__ == "__main__":
    sys.exit(run())
