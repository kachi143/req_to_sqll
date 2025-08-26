# req-to-sql

Generate **SQL SELECT** statements from Excel/CSV requirements with **enhanced join condition** support.

## Install (editable)

```bash
pip install -e ".[dev]"
```

## CLI

```bash
req2sql --input data/samples/sample_requirements_with_joins.csv --out output_sql.csv
# or Excel:
req2sql --input data/samples/sample_requirements_with_joins.xlsx --sheet Sheet1 --out output_sql.csv
```

## Expected columns

- Requirement_ID, Target_Table, Select_Columns, Criteria, Distinct_Flag, Group_By, Having, Order_By, Limit, Offset, Joins_JSON, Window_Functions_JSON, Parameters_JSON, Notes

## Joins_JSON schema (enhanced)

```json
[
  {
    "type": "inner|left|right|full|cross",
    "table": "schema.table t2",
    "alias": "t2",
    "hint": "/*+ BROADCAST(t2) */",
    "method": "on|using",
    "on": {
      "group": [
        {"left":"t1.id","op":"=","right":"t2.order_id"},
        {"group":[{"left":"t1.region","op":"=","right":"'US'"},{"left":"t2.active","op":"=","right":"1"}],"logic":"OR"}
      ],
      "logic":"AND"
    },
    "using": ["customer_id","order_id"]
  }
]
```

- If `method: "using"` and `using` is provided → `USING (col1, col2)`.
- If `method: "on"` → supports **nested boolean logic** with groups and AND/OR.
- No conditions? It falls back to `ON 1=1`.

## Criteria / Having
- Accepts JSON arrays/dicts **or** a DSL string; supports placeholders `{{param}}` → `:param` with values from `Parameters_JSON`.

## Development

```bash
pytest -q
```

## License
MIT
