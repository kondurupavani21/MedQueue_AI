from app.database.mongodb import get_mongodb

db = get_mongodb()

collections = [
    "patients",
    "encounters",
    "queue_entries",
    "ai_summaries",
    "announcement_events",
    "document_extractions",
    "previous_consultations",
    "audit_events",
    "queue_token_counters",
    "stage14_persistence_check",
]

for name in collections:
    col = db[name]
    doc = col.find_one({}, {"_id": 0})

    print(f"\n{name}: {col.count_documents({})} documents")

    if doc:
        print("Fields:", sorted(doc.keys()))
        print("Reference fields:", {
            k: v for k, v in doc.items()
            if any(term in k.lower() for term in
                   ["patient", "encounter", "queue", "entry", "resource"])
        })
    else:
        print("No documents")
