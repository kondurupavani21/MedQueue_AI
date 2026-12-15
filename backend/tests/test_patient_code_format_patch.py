import pytest
from app.schemas.patient_encounter import PatientCreate


def patient_payload(**overrides):
    data = {
        "full_name": "Test Patient",
        "age": 30,
        "contact": "9876543210",
    }
    data.update(overrides)
    return data


@pytest.mark.parametrize("code", ["P1001", "P2", "P123456"])
def test_patient_code_accepts_p_digits(code):
    assert PatientCreate(**patient_payload(patient_code=code)).patient_code == code


@pytest.mark.parametrize("code", ["PAT-1001", "1001", "P-1001", "p1001", "PABC"])
def test_patient_code_rejects_noncanonical_format(code):
    with pytest.raises(Exception):
        PatientCreate(**patient_payload(patient_code=code))


def test_generate_next_patient_code_uses_highest_existing_suffix(monkeypatch):
    import mongomock
    from app.services import patient_encounter_service

    mongo = mongomock.MongoClient()
    db = mongo["medqueue_patient_id_test"]
    db["patients"].insert_many([
        {"patient_code": "P1001"},
        {"patient_code": "P1012"},
        {"patient_code": "PAT-9999"},
    ])

    monkeypatch.setattr(patient_encounter_service, "get_patients_col", lambda: db["patients"])
    monkeypatch.setattr(patient_encounter_service, "get_mongodb", lambda: db)

    assert patient_encounter_service.generate_next_patient_code() == "P1013"
    assert patient_encounter_service.generate_next_patient_code() == "P1014"


def test_generate_next_patient_code_respects_existing_counter(monkeypatch):
    import mongomock
    from app.services import patient_encounter_service

    mongo = mongomock.MongoClient()
    db = mongo["medqueue_patient_id_counter_test"]
    db["patients"].insert_one({"patient_code": "P1005"})
    db["patient_code_counters"].insert_one({"_id": "PATIENT_CODE", "sequence": 1008})

    monkeypatch.setattr(patient_encounter_service, "get_patients_col", lambda: db["patients"])
    monkeypatch.setattr(patient_encounter_service, "get_mongodb", lambda: db)

    assert patient_encounter_service.generate_next_patient_code() == "P1009"
