from req_to_sql.core import build_joins, build_select_sql
import json

def test_build_joins_nested_and_or():
    joins = [
        {
            "type":"left", "table":"public.customers c", "alias":"c", "method":"on",
            "on":{
                "group":[
                    {"left":"o.customer_id","op":"=","right":"c.id"},
                    {"group":[
                        {"left":"c.region","op":"=","right":"'US'"},
                        {"left":"c.vip","op":"=","right":"1"}
                    ],"logic":"OR"}
                ],
                "logic":"AND"
            }
        }
    ]
    sql = build_joins(joins)
    assert "LEFT JOIN public.customers c c" not in sql
    assert "LEFT JOIN public.customers c" in sql
    assert "ON (" in sql and "OR" in sql and "AND" in sql

def test_build_select_sql_minimal():
    row = {
        "Requirement_ID": "R1",
        "Target_Table": "public.orders o",
        "Select_Columns": "o.id, o.amount",
        "Criteria": "",
        "Distinct_Flag": "false",
        "Group_By": "",
        "Having": "",
        "Order_By": "",
        "Limit": "",
        "Offset": "",
        "Joins_JSON": "",
        "Window_Functions_JSON": "",
        "Parameters_JSON": "{}",
        "Notes": ""
    }
    sql, params, msgs = build_select_sql(row)
    assert "SELECT" in sql and "FROM public.orders o" in sql
    assert params == {}
    assert msgs == []
