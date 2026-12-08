"""Unit tests for csvsql."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from csvsql.cli import main
from csvsql.core import load_files, run_query


class TestCsvSql(unittest.TestCase):
    def test_join_csv_and_tsv_with_type_inference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            users = Path(tmp) / "users.csv"
            orders = Path(tmp) / "orders.tsv"
            users.write_text("id,name,zip\n1,Alice,01234\n2,Bob,90210\n", encoding="utf-8")
            orders.write_text("id\tuser_id\tamount\n10\t1\t25.50\n11\t1\t14.50\n12\t2\t10.00\n", encoding="utf-8")

            conn, tables = load_files([users, orders])
            try:
                user_types = {c.name: c.sql_type for c in tables[0].columns}
                self.assertEqual(user_types["id"], "INTEGER")
                self.assertEqual(user_types["name"], "TEXT")
                # Leading zero preserved as TEXT
                self.assertEqual(user_types["zip"], "TEXT")

                order_types = {c.name: c.sql_type for c in tables[1].columns}
                self.assertEqual(order_types["amount"], "REAL")

                res = run_query(
                    conn,
                    "SELECT u.name, SUM(o.amount) AS total FROM users u "
                    "JOIN orders o ON o.user_id = u.id GROUP BY u.name ORDER BY total DESC",
                )
                self.assertEqual(res.columns, ["name", "total"])
                self.assertEqual(res.rows, [("Alice", 40.0), ("Bob", 10.0)])
            finally:
                conn.close()

    def test_jsonl_loading_and_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            events = Path(tmp) / "events.jsonl"
            events.write_text(
                '{"level":"info","ms":12}\n{"level":"error","ms":45}\n{"level":"error","ms":55}\n',
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([str(events), "-q", "SELECT level, AVG(ms) AS avg_ms FROM events GROUP BY level ORDER BY level", "--json"])
            self.assertEqual(rc, 0)
            rows = json.loads(buf.getvalue())
            self.assertEqual(rows, [{"level": "error", "avg_ms": 50.0}, {"level": "info", "avg_ms": 12.0}])

    def test_schema_inspection_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "metrics.csv"
            data.write_text("host;cpu;ok\nweb1;0.42;true\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([str(data), "--schema", "--json"])
            self.assertEqual(rc, 0)
            schema = json.loads(buf.getvalue())
            self.assertEqual(schema[0]["table"], "metrics")
            self.assertEqual(schema[0]["row_count"], 1)
            self.assertEqual(schema[0]["columns"][1], {"name": "cpu", "type": "REAL"})

    def test_csv_output_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            items = Path(tmp) / "items.csv"
            items.write_text("sku,qty\nA1,5\nB2,2\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([str(items), "-q", "SELECT sku, qty FROM items WHERE qty > 3", "--csv"])
            self.assertEqual(rc, 0)
            self.assertEqual(buf.getvalue().strip().splitlines(), ["sku,qty", "A1,5"])

    def test_sql_error_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            items = Path(tmp) / "items.csv"
            items.write_text("sku,qty\nA1,5\n", encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main([str(items), "-q", "SELECT * FROM nonexistent_table"])
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
