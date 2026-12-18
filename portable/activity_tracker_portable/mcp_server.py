"""Standard MCP stdio server using the official Python SDK."""
import argparse
import os
from .store import COLLECTIONS, Store, now

def build_server(store):
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("Activity Tracker")

    @server.tool()
    def tracker_state() -> dict:
        """Read the complete tracker including preferences and all records."""
        return store.export()

    @server.tool()
    def list_records(collection: str, start: str | None = None, end: str | None = None) -> list:
        """List records by collection, optionally filtering inclusive YYYY-MM-DD dates.
        Collections include entries, games, deadlines, dailies and plannedSessions.
        """
        return store.list(collection, start, end)

    @server.tool()
    def create_session(date: str, subject: str, intention: str, category: str = "other",
                       minutes: int | None = None, note: str = "", displaced_activity: str = "",
                       id: str | None = None) -> dict:
        """Log an activity or journal entry. Use null minutes when duration is unknown.
        Supply a stable ID to avoid duplicates when retrying.
        """
        record = {"date": date, "subject": subject, "intention": intention, "category": category,
                  "categoryId": category, "minutes": minutes, "note": note,
                  "displacedActivity": displaced_activity, "createdAt": now(), "updatedAt": now()}
        if id is not None:
            record["id"] = id
        return store.put("entries", record, create=True)

    @server.tool()
    def activity_report(start: str, end: str) -> dict:
        """Summarize known minutes by category and count journal-only entries separately."""
        return store.activity_report(start, end)

    @server.tool()
    def set_daily_completion(daily_id: str, date: str, completed: bool) -> dict:
        """Set a dated daily checklist completion without adding activity time."""
        if store.get("dailies", daily_id) is None:
            raise ValueError("Unknown daily ID")
        return store.put("dailyCompletions", {"dailyId": daily_id, "date": date,
                                             "completed": completed, "updatedAt": now()})

    @server.tool()
    def set_custom_fields(record_type: str, record_id: str, values: dict) -> list:
        """Set validated custom field values for an existing record."""
        return store.set_custom_fields(record_type, record_id, values)

    @server.tool()
    def save_record(collection: str, record: dict, create: bool = True) -> dict:
        """Create a record, or set create=false to upsert a full record by its stable key. Read existing records before editing."""
        return store.put(collection, record, create=create)

    @server.tool()
    def tracker_preferences() -> dict:
        """Read tracker preferences."""
        return store.preferences()

    @server.tool()
    def save_preferences(preferences: dict) -> dict:
        """Replace tracker preferences with the supplied object."""
        return store.preferences(preferences)

    @server.tool()
    def import_backup(backup: dict) -> dict:
        """Merge a schemaVersion 1 backup. Existing IDs and preferences are preserved."""
        return store.import_backup(backup)

    return server

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.environ.get("ACTIVITY_TRACKER_DB", "activity-tracker.sqlite3"))
    args = parser.parse_args()
    build_server(Store(args.db)).run(transport="stdio")

if __name__ == "__main__":
    main()
