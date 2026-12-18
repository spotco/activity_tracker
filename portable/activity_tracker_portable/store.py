"""SQLite-backed tracker records and schemaVersion 1 backup interchange."""
from contextlib import contextmanager
from datetime import date, datetime, timezone
import json
import sqlite3
import uuid

COLLECTIONS = (
    "categories", "fieldDefinitions", "customFieldValues", "entries", "games",
    "dailies", "dailyCompletions", "plannedSessions", "deadlines",
)
REQUIRED = {
    "categories": ("id", "name"),
    "fieldDefinitions": ("key", "displayName", "fieldType", "recordType"),
    "customFieldValues": ("recordType", "recordId", "key", "value"),
    "entries": ("id", "date", "subject", "intention"),
    "games": ("id", "name", "tier"),
    "dailies": ("id", "name", "importance"),
    "dailyCompletions": ("date", "dailyId", "completed"),
    "plannedSessions": ("id", "date", "subject", "category", "status"),
    "deadlines": ("id", "game", "title", "date", "dateQuality", "priority"),
}
ENUMS = {
    "entries": {"intention": ("planned", "necessary", "distraction", "unclassified")},
    "games": {"tier": ("main", "secondary", "optional", "backlog", "future")},
    "dailies": {"importance": ("hard", "soft")},
    "plannedSessions": {"status": ("planned", "completed", "displaced", "skipped")},
    "deadlines": {"dateQuality": ("confirmed", "estimated"), "priority": ("hard", "soft")},
    "fieldDefinitions": {
        "recordType": ("session", "game", "deadline", "planned_session"),
        "fieldType": ("short_text", "long_text", "integer", "decimal", "boolean",
                      "date", "time", "datetime", "duration", "single_choice",
                      "multi_choice", "url", "reference"),
    },
    "customFieldValues": {"recordType": ("session", "game", "deadline", "planned_session")},
}

def now():
    return datetime.now(timezone.utc).isoformat()

def record_key(collection, record):
    if collection == "fieldDefinitions":
        return record["key"]
    if collection == "dailyCompletions":
        return json.dumps([record["date"], record["dailyId"]], separators=(",", ":"))
    if collection == "customFieldValues":
        return json.dumps([record["recordType"], record["recordId"], record["key"]], separators=(",", ":"))
    return record["id"]

def validate(collection, record):
    if collection not in COLLECTIONS or not isinstance(record, dict):
        raise ValueError("Unknown collection or invalid record")
    for field in REQUIRED[collection]:
        if field not in record or (field != "value" and record[field] is None):
            raise ValueError(f"{collection}: missing {field}")
    for field in ("id", "key", "dailyId", "recordId"):
        if field in record and (not isinstance(record[field], str) or not record[field].strip()):
            raise ValueError(f"{field} must be a nonempty string")
    for field, choices in ENUMS.get(collection, {}).items():
        if record.get(field) not in choices:
            raise ValueError(f"Invalid {field}")
    if "date" in record:
        try:
            if date.fromisoformat(record["date"]).isoformat() != record["date"]:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValueError("date must be YYYY-MM-DD") from None
    for field in ("minutes", "plannedMinutes"):
        if field in record and record[field] is not None:
            if type(record[field]) is not int or not 1 <= record[field] <= 1440:
                raise ValueError(f"{field} must be null or 1–1440")
    if collection == "dailyCompletions" and type(record["completed"]) is not bool:
        raise ValueError("completed must be boolean")
    json.dumps(record, allow_nan=False)
    return record

class Store:
    def __init__(self, path):
        self.path = str(path)
        with self.connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS records (collection TEXT NOT NULL, id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(collection,id))")
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()

    def list(self, collection, start=None, end=None):
        if collection not in COLLECTIONS:
            raise ValueError("Unknown collection")
        with self.connection() as db:
            records = [json.loads(row[0]) for row in db.execute(
                "SELECT payload FROM records WHERE collection=? ORDER BY id", (collection,))]
        if start:
            records = [r for r in records if r.get("date", "") >= start]
        if end:
            records = [r for r in records if r.get("date", "") <= end]
        return records

    def get(self, collection, key):
        if collection not in COLLECTIONS:
            raise ValueError("Unknown collection")
        with self.connection() as db:
            row = db.execute("SELECT payload FROM records WHERE collection=? AND id=?", (collection, key)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, collection, record, create=False):
        record = dict(record)
        if collection not in ("fieldDefinitions", "customFieldValues", "dailyCompletions"):
            record.setdefault("id", str(uuid.uuid4()))
        validate(collection, record)
        key = record_key(collection, record)
        with self.connection() as db:
            if create:
                try:
                    db.execute("INSERT INTO records VALUES (?,?,?)", (collection, key, json.dumps(record, allow_nan=False)))
                except sqlite3.IntegrityError:
                    raise ValueError("Record already exists") from None
            else:
                db.execute("INSERT INTO records VALUES (?,?,?) ON CONFLICT(collection,id) DO UPDATE SET payload=excluded.payload",
                           (collection, key, json.dumps(record, allow_nan=False)))
        return record

    def preferences(self, value=None):
        with self.connection() as db:
            if value is not None:
                if not isinstance(value, dict):
                    raise ValueError("Preferences must be an object")
                db.execute("INSERT INTO settings VALUES ('preferences',?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                           (json.dumps(value, allow_nan=False),))
            row = db.execute("SELECT payload FROM settings WHERE key='preferences'").fetchone()
        return json.loads(row[0]) if row else {}

    def set_custom_fields(self, record_type, record_id, values):
        collection = {"session": "entries", "game": "games", "deadline": "deadlines",
                      "planned_session": "plannedSessions"}.get(record_type)
        record = self.get(collection, record_id) if collection else None
        if not record or not isinstance(values, dict):
            raise ValueError("Unknown record or invalid values")
        definitions = {d["key"]: d for d in self.list("fieldDefinitions")
                       if d["recordType"] == record_type and d.get("active", True)}
        rows = []
        for key, value in values.items():
            definition = definitions.get(key)
            if not definition:
                raise ValueError(f"Unknown or inactive field: {key}")
            if value is not None:
                kind = definition["fieldType"]
                valid = {
                    "boolean": lambda: type(value) is bool,
                    "integer": lambda: type(value) is int,
                    "duration": lambda: type(value) is int and value >= 0,
                    "decimal": lambda: type(value) in (int, float),
                    "single_choice": lambda: value in definition.get("choices", []),
                    "multi_choice": lambda: isinstance(value, list) and all(v in definition.get("choices", []) for v in value),
                }.get(kind, lambda: isinstance(value, str))()
                if not valid:
                    raise ValueError(f"Invalid value for {key}")
            rows.append({"recordType": record_type, "recordId": record_id, "key": key, "value": value})
        record["customFields"] = {**record.get("customFields", {}), **values}
        record["updatedAt"] = now()
        with self.connection() as db:
            db.execute("UPDATE records SET payload=? WHERE collection=? AND id=?",
                       (json.dumps(record, allow_nan=False), collection, record_id))
            for row in rows:
                db.execute("INSERT INTO records VALUES (?,?,?) ON CONFLICT(collection,id) DO UPDATE SET payload=excluded.payload",
                           ("customFieldValues", record_key("customFieldValues", row), json.dumps(row, allow_nan=False)))
        return rows

    def activity_report(self, start, end):
        rows = self.list("entries", start, end)
        totals = {}
        for row in rows:
            if row.get("minutes") is not None:
                category = row.get("categoryId") or row.get("category") or "other"
                totals[category] = totals.get(category, 0) + row["minutes"]
        return {"from": start, "to": end, "minutesByCategory": totals,
                "knownMinutes": sum(totals.values()),
                "journalOnly": sum(r.get("minutes") is None for r in rows), "entries": rows}

    def export(self):
        # One read transaction keeps the snapshot consistent during concurrent writes.
        result = {"schemaVersion": 1}
        with self.connection() as db:
            db.execute("BEGIN")
            for collection in COLLECTIONS:
                result[collection] = [json.loads(row[0]) for row in db.execute(
                    "SELECT payload FROM records WHERE collection=? ORDER BY id", (collection,))]
            row = db.execute("SELECT payload FROM settings WHERE key='preferences'").fetchone()
            result["preferences"] = json.loads(row[0]) if row else {}
        return result

    def import_backup(self, data):
        """Merge only missing IDs in a single transaction. Existing records remain untouched."""
        if not isinstance(data, dict) or data.get("schemaVersion") != 1:
            raise ValueError("Expected a schemaVersion 1 tracker backup")
        prepared = []
        for collection in COLLECTIONS:
            records = data.get(collection, [])
            if not isinstance(records, list):
                raise ValueError(f"{collection} must be an array")
            for record in records:
                validate(collection, record)
                prepared.append((collection, record_key(collection, record), json.dumps(record, allow_nan=False)))
        prefs = data.get("preferences")
        if prefs is not None and not isinstance(prefs, dict):
            raise ValueError("Preferences must be an object")
        inserted = 0
        with self.connection() as db:
            for row in prepared:
                inserted += db.execute("INSERT OR IGNORE INTO records VALUES (?,?,?)", row).rowcount
            if prefs:
                db.execute("INSERT OR IGNORE INTO settings VALUES ('preferences',?)", (json.dumps(prefs, allow_nan=False),))
        return {"inserted": inserted, "existing": len(prepared) - inserted}
