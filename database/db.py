import sqlite3

from config.settings import load_app_config, BASE_DIR


def get_connection():
    cfg = load_app_config()

    db_path = BASE_DIR / cfg.get(
        "database",
        "data/monitoring.db"
    )

    db_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    conn = sqlite3.connect(
        db_path,
        timeout=20
    )

    conn.row_factory = sqlite3.Row

    return conn


def init_db():
    with get_connection() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS monitoring_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                website_id TEXT NOT NULL,
                website_name TEXT NOT NULL,
                checked_at TEXT NOT NULL,

                http_status INTEGER,
                response_time REAL,
                status TEXT NOT NULL,
                message TEXT,

                workflow_status TEXT,
                workflow_duration REAL,
                workflow_message TEXT,

                page_load_time REAL,
                final_url TEXT,
                page_title TEXT,
                workflow_steps TEXT
            )
        """)

        # Menambahkan kolom baru jika database sudah pernah dibuat.
        existing_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(monitoring_results)"
            ).fetchall()
        }

        new_columns = {
            "page_load_time": "REAL",
            "final_url": "TEXT",
            "page_title": "TEXT",
            "workflow_steps": "TEXT"
        }

        for column_name, column_type in new_columns.items():
            if column_name not in existing_columns:
                conn.execute(
                    f"""
                    ALTER TABLE monitoring_results
                    ADD COLUMN {column_name} {column_type}
                    """
                )
        # Tabel untuk menyimpan status gangguan Telegram.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alert_states (
                website_id TEXT PRIMARY KEY,
                is_alerting INTEGER NOT NULL DEFAULT 0,
                last_alert_status TEXT,
                updated_at TEXT
            )
        """)

        conn.commit()


def get_latest_results():
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT m.*
            FROM monitoring_results m
            INNER JOIN (
                SELECT website_id, MAX(id) AS max_id
                FROM monitoring_results
                GROUP BY website_id
            ) latest
            ON m.id = latest.max_id
            ORDER BY website_name
        """).fetchall()

    return [dict(row) for row in rows]


def get_history(limit=None):
    with get_connection() as conn:

        if limit is None:
            rows = conn.execute("""
                SELECT *
                FROM monitoring_results
                ORDER BY id ASC
            """).fetchall()

        else:
            rows = conn.execute(
                """
                SELECT *
                FROM monitoring_results
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,)
            ).fetchall()

            rows = rows[::-1]

    return [dict(row) for row in rows]



def get_summary():
    latest = get_latest_results()

    total = len(latest)

    online = sum(
        1 for result in latest
        if result.get("status") == "ONLINE"
    )

    slow = sum(
        1 for result in latest
        if result.get("status") == "SLOW"
    )

    errors = sum(
        1 for result in latest
        if result.get("status") == "ERROR"
    )

    response_values = [
        result.get("response_time")
        for result in latest
        if result.get("response_time") is not None
    ]

    page_load_values = [
        result.get("page_load_time")
        for result in latest
        if result.get("page_load_time") is not None
    ]

    workflow_values = [
        result.get("workflow_duration")
        for result in latest
        if result.get("workflow_duration") is not None
    ]

    return {
        "total": total,
        "online": online,
        "slow": slow,
        "error": errors,

        "avg_response": (
            sum(response_values) / len(response_values)
            if response_values else None
        ),

        "avg_page_load": (
            sum(page_load_values) / len(page_load_values)
            if page_load_values else None
        ),

        "avg_workflow": (
            sum(workflow_values) / len(workflow_values)
            if workflow_values else None
        )
    }

    
def get_alert_state(website_id: str):
    """Mengambil status gangguan terakhir suatu website."""

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT *
            FROM alert_states
            WHERE website_id = ?
            """,
            (website_id,)
        ).fetchone()

    return dict(row) if row else None


def update_alert_state(
    website_id: str,
    is_alerting: bool,
    last_alert_status: str = None,
    updated_at: str = None
):
    """Menyimpan status gangguan suatu website."""

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO alert_states (
                website_id,
                is_alerting,
                last_alert_status,
                updated_at
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(website_id)
            DO UPDATE SET
                is_alerting = excluded.is_alerting,
                last_alert_status = excluded.last_alert_status,
                updated_at = excluded.updated_at
            """,
            (
                website_id,
                int(is_alerting),
                last_alert_status,
                updated_at
            )
        )

        conn.commit()
