"""Test Suite for Bilingual Token Announcements and Public Display Feed."""

import pytest

from app.services.auth_service import seed_default_accounts


@pytest.fixture(autouse=True)
def setup_accounts():
    """Ensure seeded doctor and receptionist accounts exist."""
    seed_default_accounts()


def test_announcements_board_empty_or_default(authenticated_client):
    """Verify the waiting-room board returns a structured payload."""
    resp = authenticated_client.get("/api/v1/announcements/board")
    assert resp.status_code == 200, resp.text

    data = resp.json()
    assert "active_called_tokens" in data
    assert "recent_call_history" in data
    assert "total_waiting" in data
    assert "server_time" in data


def test_call_patient_creates_bilingual_announcement(authenticated_client):
    """Verify token-based bilingual announcements protect patient identity."""
    client = authenticated_client

    # Register patient.
    p_resp = client.post(
        "/api/v1/patients",
        json={
            "full_name": "Venkateswara Rao",
            "contact": "9988776655",
            "age": 62,
            "gender": "Male",
        },
    )
    assert p_resp.status_code == 201, p_resp.text
    pat_code = p_resp.json()["patient_code"]

    # Doctor creates the clinical encounter.
    e_resp = client.post(
        "/api/v1/encounters",
        json={
            "patient_code": pat_code,
            "department": "Cardiology",
            "chief_complaint": "Exertional dyspnea",
        },
    )
    assert e_resp.status_code == 201, e_resp.text
    enc_id = e_resp.json()["encounter_id"]

    # Enqueue patient.
    q_resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": pat_code,
            "encounter_id": enc_id,
            "department": "Cardiology",
            "initial_priority": 2,
        },
    )
    assert q_resp.status_code == 201, q_resp.text
    entry_id = q_resp.json()["entry_id"]
    token_num = q_resp.json()["token_number"]

    # Call patient into Room 3.
    call_resp = client.post(
        f"/api/v1/queue/{entry_id}/call?room_number=Room%203",
    )
    assert call_resp.status_code == 200, call_resp.text
    assert call_resp.json()["queue_status"] == "CALLED"

    # Verify public announcement board.
    board_resp = client.get("/api/v1/announcements/board")
    assert board_resp.status_code == 200, board_resp.text
    board = board_resp.json()

    active = next(
        (
            item
            for item in board["active_called_tokens"]
            if item["token_number"] == token_num
        ),
        None,
    )
    assert active is not None
    assert "Room 3" in active["room_number"]

    # Patient name is masked on the public display.
    assert active["patient_initials"] == "V. R."
    assert active["patient_name"] == "V. R."

    # Full patient name must not be exposed in public announcements.
    assert "Venkateswara Rao" not in active["speech_text_en"]
    assert "Venkateswara Rao" not in active["speech_text_te"]

    # Verify token-based bilingual announcement.
    assert "Token" in active["speech_text_en"]
    assert "Room 3" in active["speech_text_en"]
    assert "టోకెన్" in active["speech_text_te"]
    assert pat_code in active["speech_text_te"]

    # Verify latest announcement endpoint.
    latest_resp = client.get("/api/v1/announcements/latest")
    assert latest_resp.status_code == 200, latest_resp.text

    latest = latest_resp.json()
    assert latest is not None
    assert latest["token_number"] == token_num
    assert latest["patient_name"] == "V. R."
    assert latest["patient_initials"] == "V. R."

    # Latest endpoint must also protect identity.
    assert "Venkateswara Rao" not in latest["speech_text_en"]
    assert "Venkateswara Rao" not in latest["speech_text_te"]


def test_receptionist_can_call_patient(receptionist_client, authenticated_client):
    """Receptionist may call a queue entry but cannot create clinical encounters."""
    # Receptionist registers the patient profile.
    p_resp = receptionist_client.post(
        "/api/v1/patients",
        json={
            "full_name": "Pavani Konduru",
            "contact": "9887766554",
            "age": 28,
            "gender": "Female",
        },
    )
    assert p_resp.status_code == 201, p_resp.text
    pat_code = p_resp.json()["patient_code"]

    # Doctor creates the clinical encounter under the agreed role policy.
    e_resp = authenticated_client.post(
        "/api/v1/encounters",
        json={
            "patient_code": pat_code,
            "department": "General Medicine",
            "chief_complaint": "Routine follow-up",
        },
    )
    assert e_resp.status_code == 201, e_resp.text
    enc_id = e_resp.json()["encounter_id"]

    # Enqueue the encounter.
    q_resp = authenticated_client.post(
        "/api/v1/queue",
        json={
            "patient_code": pat_code,
            "encounter_id": enc_id,
            "initial_priority": 3,
        },
    )
    assert q_resp.status_code == 201, q_resp.text
    entry_id = q_resp.json()["entry_id"]

    # Receptionist calls the already-created queue entry.
    call_resp = receptionist_client.post(
        f"/api/v1/queue/{entry_id}/call?room_number=Reception%20Booth%201",
    )
    assert call_resp.status_code == 200, call_resp.text

    call_data = call_resp.json()
    assert call_data["queue_status"] == "CALLED"
    assert call_data["assigned_room"] == "Reception Booth 1"

    # Verify the public announcement board.
    board_resp = receptionist_client.get("/api/v1/announcements/board")
    assert board_resp.status_code == 200, board_resp.text
    board = board_resp.json()

    active = next(
        (
            item
            for item in board["active_called_tokens"]
            if item["patient_code"] == pat_code
        ),
        None,
    )
    assert active is not None
    assert active["patient_name"] == "P. K."
    assert active["patient_initials"] == "P. K."
    assert "Reception Booth 1" in active["speech_text_en"]
    assert "Pavani Konduru" not in active["speech_text_en"]
    assert "Pavani Konduru" not in active["speech_text_te"]
    assert "Token" in active["speech_text_en"]
    assert "టోకెన్" in active["speech_text_te"]


def test_missing_name_handled_safely(authenticated_client):
    """Verify public announcements handle placeholder patient names safely."""
    client = authenticated_client

    p_resp = client.post(
        "/api/v1/patients",
        json={
            "full_name": "Patient",
            "contact": "9112233445",
            "age": 35,
        },
    )
    assert p_resp.status_code == 201, p_resp.text
    pat_code = p_resp.json()["patient_code"]

    e_resp = client.post(
        "/api/v1/encounters",
        json={
            "patient_code": pat_code,
            "chief_complaint": "Intake",
        },
    )
    assert e_resp.status_code == 201, e_resp.text
    enc_id = e_resp.json()["encounter_id"]

    q_resp = client.post(
        "/api/v1/queue",
        json={
            "patient_code": pat_code,
            "encounter_id": enc_id,
            "initial_priority": 3,
        },
    )
    assert q_resp.status_code == 201, q_resp.text
    entry_id = q_resp.json()["entry_id"]

    call_resp = client.post(
        f"/api/v1/queue/{entry_id}/call?room_number=Room%201",
    )
    assert call_resp.status_code == 200, call_resp.text

    board_resp = client.get("/api/v1/announcements/board")
    assert board_resp.status_code == 200, board_resp.text
    board = board_resp.json()

    active = next(
        (
            item
            for item in board["active_called_tokens"]
            if item["patient_code"] == pat_code
        ),
        None,
    )
    assert active is not None
    assert "Token" in active["speech_text_en"]
    assert "Room 1" in active["speech_text_en"]
    assert "టోకెన్" in active["speech_text_te"]
