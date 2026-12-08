# csvsql

[![CI](https://github.com/rfc1180/csvsql/actions/workflows/ci.yml/badge.svg)](https://github.com/rfc1180/csvsql/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Query one or more **CSV, TSV, or JSONL** files directly using standard SQLite SQL in a single command.

## Why

Joining a `users.csv` with an `orders.tsv` or aggregating a `events.jsonl` log shouldn't require writing a Python script or spinning up a database. `csvsql` loads your files into an in-memory SQLite database with automatic delimiter and type detection, runs your SQL query, and prints a formatted table, CSV, or JSON.

## Install

```bash
# Try instantly without installing (requires uv)
uvx --from git+https://github.com/rfc1180/csvsql.git csvsql --help

# Or install permanently
pip install git+https://github.com/rfc1180/csvsql.git@v0.1.0
```

Zero runtime dependencies. Requires Python 3.9+.

## Usage

```bash
# Inspect inferred table names, columns, and types
csvsql users.csv orders.tsv --schema

# Join CSV and TSV files with standard SQL
csvsql users.csv orders.tsv -q "
  SELECT u.name, COUNT(o.id) AS orders, SUM(o.amount) AS total
  FROM users u
  JOIN orders o ON o.user_id = u.id
  GROUP BY u.name
  ORDER BY total DESC
"

# Query JSONL logs and export as JSON
csvsql events.jsonl -q "SELECT level, COUNT(*) AS n FROM events GROUP BY level" --json

# Export query results as CSV
csvsql sales.csv -q "SELECT * FROM sales WHERE amount > 100" --csv > big_sales.csv
```

## Options

| Flag | Description |
| --- | --- |
| `files` | One or more `.csv`, `.tsv`, or `.jsonl`/`.ndjson` files |
| `-q, --query SQL` | SQLite SQL query to execute |
| `--schema` | Show inferred tables, column types, and row counts |
| `--csv` | Output query results as CSV |
| `--json` | Output query results (or `--schema`) as JSON |
| `--version` | Print installed version |

## Related

- [csvlint](https://github.com/rfc1180/csvlint) — streaming CSV/TSV auditor, schema/type-drift detector & normalizer
- [sqlitediff](https://github.com/rfc1180/sqlitediff) — SQLite schema/data diff & SQL migration generator

## License

MIT
