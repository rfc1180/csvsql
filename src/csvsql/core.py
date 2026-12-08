"""In-memory SQLite loader and query runner for CSV, TSV, and JSONL files."""

from __future__ import annotations

import csv
import io
import json
import math
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_IDENT_RE = re.compile(r"[^A-Za-z0-9_]+")
_INT_RE = re.compile(r"^[+-]?(?:0|[1-9][0-9]*)$")
_LEADING_ZERO_RE = re.compile(r"^[+-]?0[0-9]+$")


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    sql_type: str


@dataclass(frozen=True)
class TableInfo:
    name: str
    source: str
    columns: List[ColumnInfo]
    row_count: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "table": self.name,
            "source": self.source,
            "row_count": self.row_count,
            "columns": [{"name": c.name, "type": c.sql_type} for c in self.columns],
        }


@dataclass(frozen=True)
class QueryResult:
    columns: List[str]
    rows: List[Tuple[Any, ...]]


def sanitize_identifier(name: str, fallback: str = "col") -> str:
    cleaned = _IDENT_RE.sub("_", name.strip()).strip("_")
    if not cleaned:
        cleaned = fallback
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _infer_column_type(values: Sequence[Any]) -> str:
    saw_value = False
    all_int = True
    all_real = True

    for val in values:
        if val is None:
            continue
        if isinstance(val, bool):
            all_int = False
            all_real = False
            saw_value = True
            break
        if isinstance(val, int):
            saw_value = True
            continue
        if isinstance(val, float):
            saw_value = True
            all_int = False
            if not math.isfinite(val):
                all_real = False
                break
            continue
        text = str(val).strip()
        if text == "":
            continue
        saw_value = True
        if _LEADING_ZERO_RE.match(text):
            all_int = False
            all_real = False
            break
        if all_int and not _INT_RE.match(text):
            all_int = False
        if all_real:
            try:
                num = float(text)
                if not math.isfinite(num):
                    all_real = False
            except ValueError:
                all_real = False
                break

    if not saw_value:
        return "TEXT"
    if all_int:
        return "INTEGER"
    if all_real:
        return "REAL"
    return "TEXT"


def _coerce_value(val: Any, sql_type: str) -> Any:
    if val is None:
        return None
    if isinstance(val, (dict, list)):
        return json.dumps(val, ensure_ascii=False)
    if isinstance(val, bool):
        return int(val) if sql_type == "INTEGER" else str(val).lower()
    text = str(val).strip()
    if text == "":
        return None
    if sql_type == "INTEGER":
        return int(text) if not isinstance(val, int) else val
    if sql_type == "REAL":
        return float(text) if not isinstance(val, (int, float)) else float(val)
    return str(val)


def _detect_delimiter(sample: str, suffix: str) -> str:
    if suffix == ".tsv":
        return "\t"
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        return dialect.delimiter
    except csv.Error:
        first_line = sample.splitlines()[0] if sample.splitlines() else ""
        for delim in ("\t", ",", ";", "|"):
            if delim in first_line:
                return delim
        return ","


def _read_tabular_file(path: Path) -> Tuple[List[str], List[List[Any]]]:
    suffix = path.suffix.lower()
    raw_text = path.read_text(encoding="utf-8-sig")

    if suffix in (".jsonl", ".ndjson"):
        records: List[Dict[str, Any]] = []
        col_order: List[str] = []
        seen_cols = set()
        for line_no, line in enumerate(raw_text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue
            obj = json.loads(stripped)
            if not isinstance(obj, dict):
                raise ValueError(f"{path}:{line_no}: expected JSON object per line")
            records.append(obj)
            for k in obj.keys():
                if k not in seen_cols:
                    seen_cols.add(k)
                    col_order.append(str(k))
        rows = [[rec.get(col) for col in col_order] for rec in records]
        return col_order, rows

    delimiter = _detect_delimiter(raw_text[:8192], suffix)
    reader = csv.reader(io.StringIO(raw_text), delimiter=delimiter)
    all_rows = list(reader)
    if not all_rows:
        return [], []
    headers = [h.strip() or f"col_{idx + 1}" for idx, h in enumerate(all_rows[0])]
    data_rows: List[List[Any]] = []
    width = len(headers)
    for row in all_rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        padded = list(row[:width]) + [None] * max(0, width - len(row))
        data_rows.append(padded)
    return headers, data_rows


def load_files(paths: Sequence[Path]) -> Tuple[sqlite3.Connection, List[TableInfo]]:
    """Load one or more CSV/TSV/JSONL files into an in-memory SQLite database."""
    conn = sqlite3.connect(":memory:")
    tables: List[TableInfo] = []
    used_names: Dict[str, int] = {}

    for path in paths:
        headers, rows = _read_tabular_file(path)
        base_name = sanitize_identifier(path.stem, fallback="table")
        count = used_names.get(base_name, 0) + 1
        used_names[base_name] = count
        table_name = base_name if count == 1 else f"{base_name}_{count}"

        # Deduplicate column names within the table
        col_names: List[str] = []
        seen_col_counts: Dict[str, int] = {}
        for idx, raw_col in enumerate(headers):
            clean = sanitize_identifier(raw_col, fallback=f"col_{idx + 1}")
            c_count = seen_col_counts.get(clean, 0) + 1
            seen_col_counts[clean] = c_count
            col_names.append(clean if c_count == 1 else f"{clean}_{c_count}")

        columns: List[ColumnInfo] = []
        for col_idx, col_name in enumerate(col_names):
            col_vals = [row[col_idx] for row in rows]
            sql_type = _infer_column_type(col_vals)
            columns.append(ColumnInfo(name=col_name, sql_type=sql_type))

        if columns:
            col_defs = ", ".join(f"{_quote_ident(c.name)} {c.sql_type}" for c in columns)
            conn.execute(f"CREATE TABLE {_quote_ident(table_name)} ({col_defs})")
            placeholders = ", ".join("?" for _ in columns)
            insert_sql = f"INSERT INTO {_quote_ident(table_name)} VALUES ({placeholders})"
            coerced_rows = [
                tuple(_coerce_value(row[i], columns[i].sql_type) for i in range(len(columns)))
                for row in rows
            ]
            conn.executemany(insert_sql, coerced_rows)
            conn.commit()
        else:
            conn.execute(f"CREATE TABLE {_quote_ident(table_name)} (_empty TEXT)")
            conn.commit()

        tables.append(
            TableInfo(
                name=table_name,
                source=str(path),
                columns=columns,
                row_count=len(rows),
            )
        )

    return conn, tables


def run_query(conn: sqlite3.Connection, sql: str) -> QueryResult:
    """Execute a SQL query against the SQLite connection."""
    cursor = conn.execute(sql)
    if cursor.description is None:
        conn.commit()
        return QueryResult(columns=["rows_affected"], rows=[(cursor.rowcount,)])
    columns = [desc[0] for desc in cursor.description]
    rows = cursor.fetchall()
    return QueryResult(columns=columns, rows=rows)


def format_table(result: QueryResult) -> str:
    """Render a QueryResult as a clean aligned ASCII table."""
    if not result.columns:
        return ""
    str_rows = [["" if v is None else str(v) for v in row] for row in result.rows]
    widths = [len(col) for col in result.columns]
    for row in str_rows:
        for idx, cell in enumerate(row):
            if len(cell) > widths[idx]:
                widths[idx] = len(cell)

    def fmt_row(cells: Sequence[str]) -> str:
        return " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(cells))

    sep = "-+-".join("-" * w for w in widths)
    lines = [fmt_row(result.columns), sep]
    for row in str_rows:
        lines.append(fmt_row(row))
    return "\n".join(lines)


def format_csv(result: QueryResult) -> str:
    """Render a QueryResult as RFC 4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(result.columns)
    for row in result.rows:
        writer.writerow(["" if v is None else v for v in row])
    return buf.getvalue().rstrip("\n")


def format_json(result: QueryResult) -> str:
    """Render a QueryResult as a JSON array of objects."""
    records = [dict(zip(result.columns, row)) for row in result.rows]
    return json.dumps(records, indent=2, ensure_ascii=False)
