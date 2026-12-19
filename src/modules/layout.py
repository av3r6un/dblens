"""Map source identifiers once. Only catalog keys are accepted by the HTTP API."""

import re


def available(name, reserved):
    base = name
    suffix = 0
    while name.casefold() in reserved:
        suffix += 1
        name = base + "_" if suffix == 1 else f"{base}_{suffix}"
    reserved.add(name.casefold())
    return name


def compatible(name, mysql, *, column=False):
    if not name or "\x00" in name:
        return False
    if not mysql:
        return True
    if len(name) > 64 or name.endswith(" ") or any(ord(char) > 0xFFFF for char in name):
        return False
    if column:
        return name.upper() not in ("DB_ROW_ID", "DB_TRX_ID", "DB_ROLL_PTR")
    return not re.search(r"[/\\.]", name) and not name.lower().startswith("#mysql50#")


def assign(items, mysql, *, columns=False):
    reserved = {item["name"].casefold() for item in items}
    used = set()
    for i, item in enumerate(items):
        name = item["name"]
        if not compatible(name, mysql, column=columns) or (mysql and name.casefold() in used):
            name = available(f"__dblens_{'column' if columns else 'table'}_{i}", reserved)
        used.add(name.casefold())
        item["physical"] = name
    return reserved


def prepare(catalog, mysql):
    assign(catalog["tables"], mysql)
    for table in catalog["tables"]:
        reserved = assign(table["columns"], mysql, columns=True)
        table["ordinal"] = available("__dblens_ordinal", reserved)
        table["packed"] = len(table["columns"]) > (256 if mysql else 1999)
        for col in table["columns"]:
            col["nativeMixed"] = not mysql and col["mapping"] == "mixed" and not col.get("encoded")
            col["comparable"] = not table["packed"] and col["mapping"] in (
                "text",
                "integer",
                "real",
            )
            col["sortable"] = col["comparable"] and not (mysql and col.get("long"))
