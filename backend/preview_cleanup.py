from app.database.mongodb import get_mongodb

db = get_mongodb()

patients = list(db.patients.find({}, {"_id": 0, "patient_code": 1}))
codes = [p["patient_code"] for p in patients if p.get("patient_code")]

encounters = list(db.encounters.find(
    {"patient_code": {"$in": codes}},
    {"_id": 0, "encounter_id": 1, "patient_code": 1}
))
encounter_ids = [e["encounter_id"] for e in encounters if e.get("encounter_id")]

checks = {
    "patients": {"patient_code": {"$in": codes}},
    "encounters": {"patient_code": {"$in": codes}},
    "queue_entries": {"patient_code": {"$in": codes}},
    "announcement_events": {"patient_code": {"$in": codes}},
    "document_extractions": {"patient_code": {"$in": codes}},
    "previous_consultations": {"patient_code": {"$in": codes}},
    "ai_summaries": {
        "$or": [
            {"patient_id": {"$in": codes}},
            {"encounter_id": {"$in": encounter_ids}}
        ]
    }
}

print("SYNTHETIC PATIENTS:", len(codes))
print("ENCOUNTERS ASSOCIATED:", len(encounter_ids))
print("\nDOCUMENTS THAT WOULD BE DELETED:")

for collection, query in checks.items():
    print(f"{collection}: {db[collection].count_documents(query)}")

print("\nAUDIT EVENTS PRESERVED:", db.audit_events.count_documents({}))
print("STAFF USERS PRESERVED:", db.users.count_documents({}))
