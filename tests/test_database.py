import json
import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from database import create_task, finish_task, initialize_database, log_turn
from metrics import calculate_cost


class TurnSchemaTests(unittest.TestCase):
    insert = "INSERT INTO turns (task_id, turn_number) VALUES (?, ?)"

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.db"
        self.conn = initialize_database(self.path)
        self.addCleanup(self.conn.close)
        self.task = create_task(self.conn, "First", "baseline", "mock")

    def test_log_turn_stores_all_fields_and_returns_generated_id(self):
        metrics = {
            "input_tokens": 5000, "cached_tokens": 2000, "cache_write_tokens": 300,
            "ordinary_input_tokens": 2700, "output_tokens": 500,
            "reasoning_tokens": 100, "total_tokens": 5500,
        }
        costs = calculate_cost(metrics)
        expected = dict(metrics, **costs, task_id=self.task, turn_number=3,
                        context_latency=0.002, response_latency=1.25)
        with self.conn:
            self.conn.execute(self.insert, (self.task, 1))
        turn_id = log_turn(self.conn, self.task, 3, metrics, costs, 0.002, 1.25)
        self.conn.commit()
        with closing(initialize_database(self.path)) as reader:
            row = reader.execute("SELECT * FROM turns WHERE turn_id = ?", (turn_id,)).fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(dict(row), dict(expected, turn_id=turn_id))

    def test_log_turn_preserves_nulls_and_allows_rollback(self):
        metrics = {
            "input_tokens": 1000, "cached_tokens": 0, "cache_write_tokens": None,
            "ordinary_input_tokens": None, "output_tokens": 50,
            "reasoning_tokens": None, "total_tokens": 1050,
        }
        with self.conn:
            self.conn.execute(self.insert, (self.task, 1))
        turn_id = log_turn(self.conn, self.task, 2, metrics, calculate_cost(metrics), 0.001, 0.8)
        row = self.conn.execute("SELECT * FROM turns WHERE turn_id = ?", (turn_id,)).fetchone()
        self.assertEqual(row["cached_tokens"], 0)
        for key in ("cache_write_tokens", "ordinary_input_tokens", "reasoning_tokens",
                    "cache_write_cost", "ordinary_input_cost", "total_cost"):
            self.assertIsNone(row[key])
        self.conn.rollback()
        self.assertEqual([r[0] for r in self.conn.execute("SELECT turn_number FROM turns")], [1])

    def test_turn_numbers_are_unique_per_task(self):
        other = create_task(self.conn, "Second", "baseline", "mock")
        with self.conn:
            self.conn.executemany(self.insert, [(self.task, 1), (self.task, 2), (other, 1)])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"), self.conn:
            self.conn.execute(self.insert, (self.task, 1))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM turns").fetchone()[0], 3)

    def test_turn_requires_existing_task_and_turn_number(self):
        for pair, constraint in [((self.task + 1, 1), "FOREIGN KEY"),
                                 ((None, 1), "NOT NULL"), ((self.task, None), "NOT NULL")]:
            with self.subTest(pair=pair):
                with self.assertRaisesRegex(sqlite3.IntegrityError, constraint), self.conn:
                    self.conn.execute(self.insert, pair)

    def test_existing_task_and_partial_metrics_survive_initialization(self):
        # Simulate the previous schema with a task already recorded.
        self.conn.execute("DROP TABLE tool_calls")
        self.conn.execute("DROP TABLE turns")
        self.conn.close()
        with closing(initialize_database(self.path)) as conn, conn:
            turn_id = conn.execute(
                """INSERT INTO turns (task_id, turn_number, input_tokens, cached_tokens,
                                      context_latency, response_latency)
                   VALUES (?, 1, 1200, 0, 0.002, 1.25)""", (self.task,)
            ).lastrowid
        with closing(initialize_database(self.path)) as conn:
            row, = conn.execute("SELECT * FROM turns JOIN tasks USING (task_id)")
            self.assertEqual(row["prompt"], "First")
            self.assertEqual(row["turn_id"], turn_id)
            self.assertEqual(row["input_tokens"], 1200)
            self.assertEqual(row["cached_tokens"], 0)
            self.assertEqual(row["context_latency"], 0.002)
            self.assertEqual(row["response_latency"], 1.25)
            for column in ("cache_write_tokens", "ordinary_input_tokens", "output_tokens",
                           "reasoning_tokens", "total_tokens", "ordinary_input_cost",
                           "cached_input_cost", "cache_write_cost", "output_cost", "total_cost"):
                self.assertIsNone(row[column])


class ToolCallSchemaTests(unittest.TestCase):
    insert = """
        INSERT INTO tool_calls (turn_id, call_id, tool_name, arguments, status)
        VALUES (?, ?, ?, ?, ?)
    """

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "test.db"
        self.conn = initialize_database(self.path)
        self.addCleanup(self.conn.close)
        self.task = create_task(self.conn, "Inspect orders", "baseline", "mock")
        with self.conn:
            self.turn = self.conn.execute(TurnSchemaTests.insert, (self.task, 1)).lastrowid

    def test_multiple_calls_survive_reinitialization(self):
        args = json.dumps({"path": "src/orders.py"})
        calls = [
            (self.turn, "call_a", "read_file", args, "executed"),
            (self.turn, "call_b", "list_directory", None, "blocked"),
            (self.turn, "call_c", "search_files", "{}", "error"),
        ]
        with self.conn:
            self.conn.executemany(self.insert, calls)
        with closing(initialize_database(self.path)) as reader:
            rows = reader.execute("""
                SELECT tool_call_id, turn_id, call_id, tool_name, arguments, status
                FROM tool_calls ORDER BY tool_call_id
            """).fetchall()
            self.assertEqual(len({row["tool_call_id"] for row in rows}), 3)
            self.assertEqual([row[1:] for row in rows], calls)

    def test_legacy_calls_remain_unmeasured_after_upgrade(self):
        with self.conn:
            self.conn.execute("ALTER TABLE tool_calls DROP COLUMN execution_seconds")
            self.conn.execute("ALTER TABLE tool_calls DROP COLUMN observation_bytes")
            self.conn.execute(self.insert, (self.turn, "a", "read_file", "{}", "executed"))
        for _ in range(2):
            with closing(initialize_database(self.path)) as conn:
                row, = conn.execute("SELECT call_id, execution_seconds, observation_bytes FROM tool_calls")
                self.assertEqual(tuple(row), ("a", None, None))

    def test_requires_existing_turn_and_call_details(self):
        with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"), self.conn:
            self.conn.execute(self.insert, (self.turn + 1, "a", "read_file", None, "blocked"))
        for index in (0, 1, 2, 4):
            call = [self.turn, "a", "read_file", None, "blocked"]
            call[index] = None
            with self.subTest(index=index):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "NOT NULL"), self.conn:
                    self.conn.execute(self.insert, call)

    def test_failed_third_insert_rolls_back_only_current_turn(self):
        with self.conn:
            self.conn.execute(self.insert, (self.turn, "first", "list_directory", "{}", "executed"))
        with self.assertRaisesRegex(sqlite3.IntegrityError, "tool_calls.status"), self.conn:
            turn = self.conn.execute(TurnSchemaTests.insert, (self.task, 2)).lastrowid
            self.conn.execute(self.insert, (turn, "a", "read_file", "{}", "executed"))
            self.conn.execute(self.insert, (turn, "b", "read_file", "{}", "error"))
            self.conn.execute(self.insert, (turn, "c", "read_file", None, None))
        self.assertEqual([r[0] for r in self.conn.execute("SELECT turn_id FROM turns")], [self.turn])
        self.assertEqual([r[0] for r in self.conn.execute("SELECT call_id FROM tool_calls")], ["first"])


class FinishTaskTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "test.db"
        self.conn = initialize_database(path)
        self.addCleanup(self.conn.close)
        self.reader = sqlite3.connect(path)
        self.addCleanup(self.reader.close)
        self.reader.row_factory = sqlite3.Row
        self.ids = [create_task(self.conn, f"Prompt {i}", "baseline", "mock") for i in range(3)]

    def snapshot(self):
        return {row["task_id"]: dict(row) for row in self.reader.execute("SELECT * FROM tasks")}

    def test_finish_only_matching_task(self):
        cases = [("completed", 12.45, 1), ("timeout", 30.00), ("completed", 8.32, 0)]
        for task_id, args in zip(self.ids, cases):
            with self.subTest(task_id=task_id, args=args):
                expected = self.snapshot()
                before = datetime.now(timezone.utc)
                finish_task(self.conn, task_id, *args)
                after = datetime.now(timezone.utc)
                actual = self.snapshot()
                stamp = actual[task_id]["end_time"]
                self.assertIsNotNone(stamp)
                end = datetime.fromisoformat(stamp)
                self.assertEqual(end.utcoffset(), timedelta(0))
                self.assertLessEqual(before, end)
                self.assertLessEqual(end, after)
                expected[task_id].update(status=args[0], elapsed_time=args[1], end_time=stamp,
                                         success=args[2] if len(args) == 3 else None)
                self.assertEqual(actual, expected)

    def test_missing_task_raises_and_preserves_rows(self):
        before = self.snapshot()
        missing_id = max(self.ids) + 1
        with self.assertRaisesRegex(ValueError, f"Task {missing_id} does not exist"):
            finish_task(self.conn, missing_id, "completed", 1.0, 1)
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.snapshot(), before)
        local = {row["task_id"]: dict(row) for row in self.conn.execute("SELECT * FROM tasks")}
        self.assertEqual(local, before)

    def test_invalid_success_preserves_sqlite_error(self):
        before = self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError):
            finish_task(self.conn, self.ids[0], "completed", 1.0, 2)
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.snapshot(), before)


class DatabaseTests(unittest.TestCase):
    def test_create_task_commits_each_running_task(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.db"
            with closing(initialize_database(path)) as conn, closing(sqlite3.connect(path)) as reader:
                reader.row_factory = sqlite3.Row
                ids = set()
                # Repeating the same prompt should still create independent runs.
                prompt = "What's in 'main.py'?\nCheck the ? operator."
                for _ in range(2):
                    before = datetime.now(timezone.utc)
                    task_id = create_task(conn, prompt, "baseline", "mock")
                    after = datetime.now(timezone.utc)
                    self.assertIsInstance(task_id, int)
                    self.assertNotIn(task_id, ids)
                    ids.add(task_id)

                    # A separate connection sees the insert only after it commits.
                    row = reader.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
                    self.assertIsNotNone(row)
                    self.assertEqual(row["prompt"], prompt)
                    self.assertEqual(row["strategy"], "baseline")
                    self.assertEqual(row["model"], "mock")
                    self.assertEqual(row["status"], "running")
                    for field in ("end_time", "elapsed_time", "success"):
                        self.assertIsNone(row[field])
                    start = datetime.fromisoformat(row["start_time"])
                    self.assertEqual(start.utcoffset(), timedelta(0))
                    self.assertLessEqual(before, start)
                    self.assertLessEqual(start, after)
                self.assertEqual(reader.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 2)

    def test_running_task_survives_reinitialization(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "test.db"
            for first_run in (True, False):
                conn = initialize_database(path)
                self.assertIsInstance(conn, sqlite3.Connection,
                                      "Return an open SQLite connection")
                with closing(conn):
                    self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                    if first_run:
                        cursor = conn.execute(
                            "INSERT INTO tasks (prompt, strategy, model, start_time, status) "
                            "VALUES (?, ?, ?, ?, ?)",
                            ("What's here?", "baseline", "mock", "2026-12-25T12:00:00Z", "running"),
                        )
                        task_id = cursor.lastrowid
                        self.assertIsNotNone(task_id)
                        conn.commit()
                    rows = conn.execute("SELECT task_id, status, success FROM tasks")
                    self.assertEqual([tuple(row) for row in rows], [(task_id, "running", None)])
