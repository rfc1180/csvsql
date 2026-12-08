"""csvsql: Query CSV, TSV, and JSONL files directly with SQLite SQL."""

from .core import QueryResult, TableInfo, format_csv, format_json, format_table, load_files, run_query

__all__ = [
    "QueryResult",
    "TableInfo",
    "format_csv",
    "format_json",
    "format_table",
    "load_files",
    "run_query",
]
__version__ = "0.1.0"
