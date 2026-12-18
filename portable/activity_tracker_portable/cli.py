"""Portable tracker backup and reporting commands."""
import argparse
import json
from pathlib import Path
from .store import Store

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="activity-tracker.sqlite3")
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export")
    exp.add_argument("file")
    exp.add_argument("--overwrite", action="store_true")
    imp = sub.add_parser("import")
    imp.add_argument("file")
    report = sub.add_parser("report")
    report.add_argument("start")
    report.add_argument("end")
    args = parser.parse_args()
    store = Store(args.db)
    if args.command == "export":
        with Path(args.file).open("w" if args.overwrite else "x", encoding="utf-8") as f:
            json.dump(store.export(), f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write("\n")
        print("Backup written")
    elif args.command == "import":
        with Path(args.file).open(encoding="utf-8-sig") as f:
            print(json.dumps(store.import_backup(json.load(f)), indent=2))
    else:
        print(json.dumps(store.activity_report(args.start, args.end), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
