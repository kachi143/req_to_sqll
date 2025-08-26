from __future__ import annotations
import argparse, logging, os, sys
from .core import process_dataframe
try:
    import pandas as pd
except Exception:
    pd = None

def read_input(path: str, sheet: str | None):
    if pd is None:
        raise RuntimeError("pandas is required but not installed.")
    ext = os.path.splitext(path.lower())[1]
    if ext in {".xlsx",".xls"}:
        return pd.read_excel(path, sheet_name=sheet or 0, dtype=str, keep_default_na=False)
    if ext == ".csv":
        return pd.read_csv(path, dtype=str, keep_default_na=False)
    raise ValueError(f"Unsupported file extension: {ext}")

def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Generate SQL SELECT statements from Excel/CSV requirements (enhanced joins).")
    p.add_argument("--input", required=True, help="Path to input Excel/CSV file")
    p.add_argument("--sheet", default=None, help="Excel sheet name (if Excel)")
    p.add_argument("--out", default="output_sql.csv", help="Output CSV path")
    p.add_argument("--out-excel", default=None, help="Optional output Excel path")
    p.add_argument("--log-level", default="INFO", help="Logging level")
    args = p.parse_args(argv)

    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)s %(message)s")

    if not os.path.exists(args.input):
        logging.error("Input not found: %s", args.input); return 2

    try:
        df_in = read_input(args.input, args.sheet)
    except Exception as e:
        logging.exception("Failed to read input: %s", e); return 3

    try:
        df_out = process_dataframe(df_in)
    except Exception as e:
        logging.exception("Failed to process: %s", e); return 4

    try:
        if args.out: df_out.to_csv(args.out, index=False)
        if args.out_excel: df_out.to_excel(args.out_excel, index=False)
    except Exception as e:
        logging.exception("Failed to write outputs: %s", e); return 5

    logging.info("Done.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
