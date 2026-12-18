"""Import Windows foreground schema v2 snapshots. Dry-run unless --apply is supplied."""
import argparse
from datetime import datetime
import hashlib
import json
from .store import Store

GAMES = {"aniimo.exe": "Aniimo", "genshinimpact.exe": "Genshin Impact",
         "soc.exe": "Sword of Convallaria", "umamusumeprettyderby.exe": "Umamusume"}

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def group(program):
    exe = program["executable"].lower()
    if exe in GAMES:
        return GAMES[exe], "gaming"
    if exe in ("cursor.exe", "windowsterminal.exe", "robloxstudiobeta.exe"):
        return program["executable"] + " — development tools", "development"
    return program["executable"], "other"

def plan(store, data, allow_overlap=False):
    if data.get("schema_version") != 2 or data.get("source") != "windows_foreground_tracker":
        raise ValueError("Expected a Windows foreground tracker schema_version 2 export")
    started = data["tracking_started_at"]
    exported = datetime.fromisoformat(data["exported_at"])
    existing = store.list("entries")
    changes, warnings = [], []
    for day in data["days"]:
        date = day["date"]
        others = [r for r in existing if r["date"] == date and not r["id"].startswith("windows-fg-")
                  and ("foreground" in (r.get("note") or "").lower() or r["id"].startswith("foreground-"))]
        if others and not allow_overlap:
            warnings.append(f"{date}: existing foreground entries; skipped to avoid double counting")
            continue
        groups = {}
        for p in day["programs"]:
            seconds = float(p["seconds"])
            if seconds < 0:
                raise ValueError("Negative duration")
            subject, category = group(p)
            key = p["executable"].lower()
            groups[key] = {"subject": subject, "category": category, "seconds": seconds,
                           "domains": p.get("browser_domains", [])}
        target = round(sum(g["seconds"] for g in groups.values()) / 60)
        minutes = {k: int(g["seconds"] // 60) for k, g in groups.items()}
        remainder = target - sum(minutes.values())
        for key in sorted(groups, key=lambda k: (-(groups[k]["seconds"] / 60 % 1), k))[:remainder]:
            minutes[key] += 1
        for key, g in groups.items():
            ident = "windows-fg-" + digest([started, date, key])[:32]
            old = store.get("entries", ident)
            if not minutes[key]:
                if old:
                    warnings.append(f"{date}: retained sub-minute prior record for {key}")
                continue
            if old:
                meta = old.get("_foreground", {})
                content = {k: v for k, v in old.items() if k != "_foreground"}
                if meta.get("digest") != digest(content):
                    warnings.append(f"{date}: edited record retained for {key}")
                    continue
                if datetime.fromisoformat(meta["exportedAt"]) >= exported:
                    continue
            domains = "; ".join(f"{d['hostname']} {d['seconds']/60:.2f}m" for d in g["domains"])
            note = (f"Windows foreground tracker export {data['exported_at']}. "
                    f"Measured {g['seconds']/60:.3f}m. Aggregate foreground time; intent unknown.")
            if domains:
                note += " Browser labels: " + domains
            record = {"id": ident, "date": date, "subject": g["subject"], "minutes": minutes[key],
                      "category": g["category"], "categoryId": g["category"], "intention": "unclassified",
                      "note": note, "displacedActivity": ""}
            record["_foreground"] = {"exportedAt": data["exported_at"], "digest": digest(record)}
            changes.append(record)
    return changes, warnings

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--db", default="activity-tracker.sqlite3")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--allow-overlap", action="store_true",
                        help="Allow importing dates with existing foreground entries after reviewing overlap")
    args = parser.parse_args()
    with open(args.file, encoding="utf-8-sig") as f:
        data = json.load(f)
    store = Store(args.db)
    changes, warnings = plan(store, data, args.allow_overlap)
    if args.apply:
        for row in changes:
            store.put("entries", row)
    print(json.dumps({"mode": "applied" if args.apply else "dry-run", "records": len(changes),
                      "minutes": sum(r["minutes"] for r in changes), "warnings": warnings}, indent=2))

if __name__ == "__main__":
    main()
