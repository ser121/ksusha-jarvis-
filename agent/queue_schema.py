"""Recognized AGENT queue schemas. V2/V3 exist only in an explicit staged copy."""
LEGACY_VERSION = 0
CONTROL_VERSION = 2
DEPENDENCY_VERSION = 3
# Offline-only successor; ordinary TaskStore intentionally refuses it.
PLAN_VERSION = 4
PLAN_TASK_TABLE = "agent_tasks_v4"
PLAN_DEPENDENCY_TABLE = "agent_dependencies_v4"
PLAN_RUNTIME_VERSION = 5
PLAN_RUNTIME_TASK_TABLE = "agent_tasks_v5"
PLAN_RUNTIME_DEPENDENCY_TABLE = "agent_dependencies_v5"
CONTROL_VERSIONS = (CONTROL_VERSION, DEPENDENCY_VERSION)
LEGACY_TABLE = "agent_tasks"
CONTROL_TABLE = "agent_tasks_v2"
DEPENDENCY_TASK_TABLE = "agent_tasks_v3"
CONTROL_TOOLS = ("clock.now", "memory.search_count")
LEGACY_COLUMNS = ("id", "tool", "arguments_json", "due_at", "status", "created_at",
                  "started_at", "finished_at", "result_json", "error_code")
CONTROL_COLUMNS = ("priority", "paused", "control_revision")
MAX_REVISION = 2**31 - 1
PRIORITY_MAX = 2
CREATE_LEGACY = """
CREATE TABLE agent_tasks (
    id TEXT PRIMARY KEY,
    tool TEXT NOT NULL,
    arguments_json TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('queued','running','succeeded','failed','cancelled')),
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    result_json TEXT,
    error_code TEXT
)
"""
CREATE_DUE_INDEX = "CREATE INDEX agent_tasks_due ON agent_tasks(status, due_at, created_at)"
CREATE_CONTROL_INDEX = "CREATE INDEX agent_tasks_v2_ready ON agent_tasks_v2(status, paused, due_at, priority, created_at, id)"
DEPENDENCY_TABLE = "agent_dependencies"
CREATE_DEPENDENCIES = """CREATE TABLE agent_dependencies (
    task_id TEXT NOT NULL REFERENCES agent_tasks_v3(id) ON DELETE RESTRICT,
    predecessor_id TEXT NOT NULL REFERENCES agent_tasks_v3(id) ON DELETE RESTRICT,
    PRIMARY KEY(task_id, predecessor_id),
    CHECK(task_id <> predecessor_id)
) WITHOUT ROWID"""
CREATE_DEPENDENCY_INDEX = "CREATE INDEX agent_dependencies_predecessor ON agent_dependencies(predecessor_id, task_id)"
CREATE_COMPAT_VIEW = "CREATE VIEW agent_tasks AS SELECT " + ", ".join(LEGACY_COLUMNS) + " FROM agent_tasks_v2"


def _normalize(sql):
    return "".join(sql.lower().split()).replace('"', "")


def _objects(connection):
    return {(row[0], row[1]): (row[2], row[3]) for row in connection.execute(
        "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")}


def schema_version(connection):
    """Validate structural identity; no writes, no automatic migration."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    objects = _objects(connection)
    if version == LEGACY_VERSION:
        table, cols = LEGACY_TABLE, LEGACY_COLUMNS
        expected = {("table", table), ("index", "agent_tasks_due")}
    elif version in CONTROL_VERSIONS:
        table, cols = (DEPENDENCY_TASK_TABLE if version==DEPENDENCY_VERSION else CONTROL_TABLE), LEGACY_COLUMNS + CONTROL_COLUMNS
        expected = {("table", table), ("index", "agent_tasks_due"),
                    ("index", "agent_tasks_v2_ready"), ("view", LEGACY_TABLE)}
        if version == DEPENDENCY_VERSION:
            expected |= {("table", DEPENDENCY_TABLE), ("index", "agent_dependencies_predecessor")}
            if (("table", DEPENDENCY_TABLE) not in objects or
                    _normalize(objects[("table", DEPENDENCY_TABLE)][1]) != _normalize(CREATE_DEPENDENCIES) or
                    ("index", "agent_dependencies_predecessor") not in objects or
                    _normalize(objects[("index","agent_dependencies_predecessor")][1]) != _normalize(CREATE_DEPENDENCY_INDEX)):
                raise ValueError("Invalid AGENT dependency schema")
        if ("view", LEGACY_TABLE) not in objects or _normalize(objects[("view", LEGACY_TABLE)][1]) != _normalize(CREATE_COMPAT_VIEW.replace(CONTROL_TABLE,table)):
            raise ValueError("Invalid AGENT compatibility guard")
    else:
        raise ValueError("Unrecognized AGENT queue version")
    if set(objects) != expected:
        raise ValueError("Unrecognized AGENT queue objects")
    info = connection.execute(f"PRAGMA table_info({table})").fetchall()
    if tuple(row[1] for row in info) != cols or info[0][5] != 1:
        raise ValueError("AGENT queue columns do not match schema")
    if any(row[2] != ("INTEGER" if row[1] in CONTROL_COLUMNS else "TEXT") for row in info):
        raise ValueError("AGENT queue column type mismatch")
    if (objects[("index", "agent_tasks_due")][0] != table or
            tuple(row[2] for row in connection.execute("PRAGMA index_info(agent_tasks_due)")) != ("status","due_at","created_at")):
        raise ValueError("Invalid AGENT due index")
    if version == LEGACY_VERSION and _normalize(objects[("table",table)][1]) != _normalize(CREATE_LEGACY):
        raise ValueError("Invalid AGENT legacy table constraints")
    if version in CONTROL_VERSIONS:
        if (objects[("index","agent_tasks_v2_ready")][0] != table or
                tuple(row[2] for row in connection.execute("PRAGMA index_info(agent_tasks_v2_ready)")) !=
                ("status","paused","due_at","priority","created_at","id")):
            raise ValueError("Invalid AGENT ready index")
        # Inspect actual definitions, not only column names, for schema bounds.
        expected_sql = _normalize(CREATE_LEGACY.replace(LEGACY_TABLE, table, 1).rstrip()[:-1] +
            ", " + ", ".join(CONTROL_DEFINITIONS) + ")")
        if _normalize(objects[("table",table)][1]) != expected_sql:
            raise ValueError("Invalid AGENT v2 table constraints")
    return version


CONTROL_DEFINITIONS = (
    "priority INTEGER NOT NULL DEFAULT 0 CHECK(typeof(priority)='integer' AND priority BETWEEN 0 AND 2 AND (priority=0 OR tool IN ('clock.now','memory.search_count')))",
    "paused INTEGER NOT NULL DEFAULT 0 CHECK(typeof(paused)='integer' AND paused IN (0,1) AND (paused=0 OR (status='queued' AND tool IN ('clock.now','memory.search_count'))))",
    "control_revision INTEGER NOT NULL DEFAULT 0 CHECK(typeof(control_revision)='integer' AND control_revision BETWEEN 0 AND 2147483647)",
)


def install_controls(connection):
    if schema_version(connection) != LEGACY_VERSION:
        raise ValueError("AGENT control staging requires the legacy queue")
    connection.execute("ALTER TABLE agent_tasks RENAME TO agent_tasks_v2")
    for definition in CONTROL_DEFINITIONS:
        connection.execute("ALTER TABLE agent_tasks_v2 ADD COLUMN " + definition)
    connection.execute(CREATE_CONTROL_INDEX)
    # Older binaries cannot mutate through this read-only view, including
    # claim, cancel, finish, and scheduling. No INSTEAD OF triggers.
    connection.execute(CREATE_COMPAT_VIEW)
    connection.execute("PRAGMA user_version=2")
    if schema_version(connection) != CONTROL_VERSION:
        raise ValueError("AGENT control schema installation failed")


def install_dependencies(connection):
    if schema_version(connection) != CONTROL_VERSION:
        raise ValueError("Dependency staging requires the v2 control queue")
    # Rename writable queue so even a cached v2 instance cannot bypass DAG.
    connection.execute("ALTER TABLE agent_tasks_v2 RENAME TO agent_tasks_v3")
    connection.execute(CREATE_DEPENDENCIES)
    connection.execute(CREATE_DEPENDENCY_INDEX)
    connection.execute("PRAGMA user_version=3")
    if schema_version(connection) != DEPENDENCY_VERSION:
        raise ValueError("AGENT dependency schema installation failed")
