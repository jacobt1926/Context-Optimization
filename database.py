import json
import sqlite3
from datetime import datetime, timezone


def initialize_database(db_path):
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                task_id INTEGER PRIMARY KEY AUTOINCREMENT,
                prompt TEXT NOT NULL,
                strategy TEXT NOT NULL,
                model TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT,
                status TEXT NOT NULL,
                success INTEGER CHECK (success IN (0, 1)),
                elapsed_time REAL
            );

            CREATE TABLE IF NOT EXISTS turns (
                turn_id INTEGER PRIMARY KEY,
                task_id INTEGER NOT NULL REFERENCES tasks(task_id),
                turn_number INTEGER NOT NULL,
                input_tokens INTEGER,
                cached_tokens INTEGER,
                cache_write_tokens INTEGER,
                ordinary_input_tokens INTEGER,
                output_tokens INTEGER,
                reasoning_tokens INTEGER,
                total_tokens INTEGER,
                ordinary_input_cost REAL,
                cached_input_cost REAL,
                cache_write_cost REAL,
                output_cost REAL,
                total_cost REAL,
                -- Both latencies are measured in seconds.
                context_latency REAL,
                response_latency REAL,
                UNIQUE (task_id, turn_number)
            );

            CREATE TABLE IF NOT EXISTS tool_calls (
                tool_call_id INTEGER PRIMARY KEY,
                turn_id INTEGER NOT NULL REFERENCES turns(turn_id),
                call_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                arguments TEXT,
                status TEXT NOT NULL,
                execution_seconds REAL CHECK (execution_seconds >= 0),
                observation_bytes INTEGER CHECK (observation_bytes >= 0),
                formatted_bytes INTEGER CHECK (formatted_bytes >= 0)
            );
        """)
        # Keep historical runs intact. Their unmeasured fields remain NULL.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(tool_calls)")}
        with conn:
            if "execution_seconds" not in columns:
                conn.execute("ALTER TABLE tool_calls ADD COLUMN execution_seconds REAL CHECK (execution_seconds >= 0)")
            if "observation_bytes" not in columns:
                conn.execute("ALTER TABLE tool_calls ADD COLUMN observation_bytes INTEGER CHECK (observation_bytes >= 0)")
            if "formatted_bytes" not in columns:
                conn.execute("ALTER TABLE tool_calls ADD COLUMN formatted_bytes INTEGER CHECK (formatted_bytes >= 0)")
    except sqlite3.Error:
        conn.close()
        raise
    return conn


def create_task(conn, prompt, strategy, model):
    cursor = conn.cursor()

    sql = """
        INSERT INTO tasks (prompt, strategy, model, start_time, status)
        VALUES (?, ?, ?, ?, ?)
    """
    values = (
        prompt,
        strategy,
        model,
        datetime.now(timezone.utc).isoformat(),
        "running",
    )

    cursor.execute(sql, values)
    conn.commit()

    return cursor.lastrowid


def finish_task(conn, task_id, status, elapsed_time, success=None):
    cursor = conn.cursor()

    end_time = datetime.now(timezone.utc).isoformat()

    sql = """
        UPDATE tasks
        SET end_time = ?,
            elapsed_time = ?,
            status = ?,
            success = ?
        WHERE task_id = ?
    """

    values = (
        end_time,
        elapsed_time,
        status,
        success,
        task_id,
    )

    with conn:
        cursor.execute(sql, values)
        if cursor.rowcount == 0:
            raise ValueError(f"Task {task_id} does not exist")



def log_turn(
    conn,
    task_id,
    turn_number,
    metrics,
    costs,
    context_latency,
    response_latency
):
    cursor = conn.cursor()

    comb_dict = {
        "task_id": task_id,
        "turn_number": turn_number,
        **metrics,
        **costs,
        "context_latency": context_latency,
        "response_latency": response_latency,
    }

    sql = """
        INSERT INTO turns (
            task_id,
            turn_number,
            input_tokens,
            cached_tokens,
            cache_write_tokens,
            ordinary_input_tokens,
            output_tokens,
            reasoning_tokens,
            total_tokens,
            ordinary_input_cost,
            cached_input_cost,
            cache_write_cost,
            output_cost,
            total_cost,
            context_latency,
            response_latency
        )
        VALUES (
            :task_id,
            :turn_number,
            :input_tokens,
            :cached_tokens,
            :cache_write_tokens,
            :ordinary_input_tokens,
            :output_tokens,
            :reasoning_tokens,
            :total_tokens,
            :ordinary_input_cost,
            :cached_input_cost,
            :cache_write_cost,
            :output_cost,
            :total_cost,
            :context_latency,
            :response_latency
        )
    """

    cursor.execute(sql, comb_dict)

    return cursor.lastrowid


def log_tool_call(conn, turn_id, call_id, tool_name, arguments, status, *,
                  execution_seconds=None, observation_bytes=None, formatted_bytes=None):
    """Leave commit/rollback to the caller that owns the whole turn."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except (ValueError, RecursionError):
            arguments = None
    # Do not persist unknown payloads, raw tool results or malformed arguments.
    if isinstance(arguments, dict):
        arguments = {k: v for k, v in arguments.items()
                     if (k in ("path", "query", "symbol") and isinstance(v, str))
                     or (tool_name == "read_file" and k in ("start_line", "end_line") and type(v) is int)}
        payload = json.dumps(arguments, sort_keys=True)
    else:
        payload = None
    cursor = conn.execute("""
        INSERT INTO tool_calls (turn_id, call_id, tool_name, arguments, status,
                                execution_seconds, observation_bytes, formatted_bytes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (turn_id, call_id, tool_name, payload, status, execution_seconds, observation_bytes, formatted_bytes))
    return cursor.lastrowid
