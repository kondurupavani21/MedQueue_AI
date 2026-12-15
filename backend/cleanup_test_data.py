
import sys
from pathlib import Path

from app.database.mongodb import get_mongodb

BACKUP = Path(
    "backups/medqueue_ai_20261207_192531"
)

EXPECTED = {
    "patients": 20,
    "encounters": 23,
    "queue_entries": 15,
    "announcement_events": 26,
    "document_extractions": 8,
    "previous_consultations": 2,
    "ai_summaries": 15,
}

def main():
    db = get_mongodb()

    if not BACKUP.is_dir():
        raise RuntimeError("Backup directory not found.")

    patients = list(
        db.patients.find({}, {"patient_code": 1, "_id": 0})
    )
    codes = [p["patient_code"] for p in patients]

    if len(codes) != 20 or len(set(codes)) != 20:
        raise RuntimeError("Unexpected patient IDs or count.")

    encounters = list(
        db.encounters.find(
            {"patient_code": {"$in": codes}},
            {"encounter_id": 1, "_id": 0},
        )
    )
    encounter_ids = [
        e["encounter_id"] for e in encounters
        if e.get("encounter_id")
    ]

    queries = {
        "patients": {"patient_code": {"$in": codes}},
        "encounters": {"patient_code": {"$in": codes}},
        "queue_entries": {"patient_code": {"$in": codes}},
        "announcement_events": {"patient_code": {"$in": codes}},
        "document_extractions": {"patient_code": {"$in": codes}},
        "previous_consultations": {"patient_code": {"$in": codes}},
        "ai_summaries": {
            "$or": [
                {"patient_id": {"$in": codes}},
                {"encounter_id": {"$in": encounter_ids}},
            ]
        },
    }

    print("Pre-deletion verification:")
    for name, query in queries.items():
        actual = db[name].count_documents(query)
        print(f"{name}: {actual}")
        if actual != EXPECTED[name]:
            raise RuntimeError(
                f"Unexpected count in {name}; aborting."
            )

    if "--execute" not in sys.argv:
        print("\nDRY RUN ONLY. No records deleted.")
        print("Review counts, then run with --execute.")
        return

    print("\nDeleting associated synthetic records...")

    for name, query in queries.items():
        result = db[name].delete_many(query)
        print(f"{name}: deleted {result.deleted_count}")

    print("\nRemaining document counts:")
    for name in EXPECTED:
        print(f"{name}: {db[name].count_documents({})}")

    print("\nPreserved audit events:",
          db.audit_events.count_documents({}))
    print("Preserved staff users:",
          db.users.count_documents({}))


if __name__ == "__main__":
    main()
