"""CLI entrypoint for csvsql."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .core import TableInfo, format_csv, format_json, format_table, load_files, run_query


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="csvsql",
        description="Query one or more CSV, TSV, or JSONL files using standard SQLite SQL.",
    )
    parser.add_argument(
        "files",
        nargs="+",
        type=Path,
        help="Input CSV, TSV, or JSONL files (each becomes a table named after its file stem)",
    )
    parser.add_argument(
        "-q",
        "--query",
        help="SQL query to run against the loaded tables",
    )
    parser.add_argument(
        "--schema",
        action="store_true",
        help="Print inferred table names, columns, types, and row counts",
    )
    fmt_group = parser.add_mutually_exclusive_group()
    fmt_group.add_argument("--csv", action="store_true", dest="as_csv", help="Output result as CSV")
    fmt_group.add_argument("--json", action="store_true", dest="as_json", help="Output result as JSON")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def format_schema(tables: List[TableInfo]) -> str:
    lines: List[str] = []
    for table in tables:
        lines.append(f"Table: {table.name} ({table.row_count} rows) <- {table.source}")
        for col in table.columns:
            lines.append(f"  - {col.name}: {col.sql_type}")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    for path in args.files:
        if not path.is_file():
            print(f"csvsql: file not found: {path}", file=sys.stderr)
            return 2

    if not args.schema and not args.query:
        parser.error("provide --query SQL or --schema")

    try:
        conn, tables = load_files(args.files)
    except (ValueError, json.JSONDecodeError, OSError) as exc:
        print(f"csvsql: failed to load input: {exc}", file=sys.stderr)
        return 2

    try:
        if args.schema:
            if args.as_json:
                print(json.dumps([t.to_dict() for t in tables], indent=2))
            else:
                print(format_schema(tables))
            if not args.query:
                return 0

        assert args.query is not None
        try:
            result = run_query(conn, args.query)
        except sqlite3.Error as exc:
            print(f"csvsql: SQL error: {exc}", file=sys.stderr)
            return 1

        if args.as_json:
            print(format_json(result))
        elif args.as_csv:
            print(format_csv(result))
        else:
            print(format_table(result))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
