"""P4 regression tests for demographic OCR candidates.

OCR candidates must remain UNVERIFIED and must not silently overwrite
registered patient demographics.
"""

from app.services.ocr_service import parse_clinical_entities


def test_extracts_gender_and_blood_group_as_unverified_candidates():
    fields, _, _ = parse_clinical_entities(
        "Patient: Ananya Rao\n"
        "Age: 34\n"
        "Gender: Female\n"
        "Blood Group: B+"
    )

    by_name = {field.field_name: field for field in fields}

    assert by_name["gender"].extracted_value == "Female"
    assert by_name["blood_group"].extracted_value == "B+"
    assert by_name["gender"].status == "UNVERIFIED"
    assert by_name["blood_group"].status == "UNVERIFIED"


def test_extracts_compact_age_sex_layout():
    fields, _, _ = parse_clinical_entities(
        "Patient: Ravi Kumar\nAge/Sex: 42/M"
    )

    by_name = {field.field_name: field for field in fields}

    assert by_name["gender"].extracted_value == "Male"
    assert by_name["gender"].status == "UNVERIFIED"
    assert by_name["patient_age"].extracted_value == "42"
    assert by_name["patient_age"].status == "UNVERIFIED"
