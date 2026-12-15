"""Role-based security tests for queue policy configuration."""

import pytest


QUEUE_CONFIG_URL = "/api/v1/queue/config"

VALID_CONFIG = {
    "active_policy": "FCFS",
    "starvation_threshold_minutes": 60,
    "priority_weight": 1.2,
    "wait_weight": 0.7,
}


def test_admin_can_update_queue_configuration(admin_client):
    response = admin_client.post(QUEUE_CONFIG_URL, json=VALID_CONFIG)

    assert response.status_code == 200
    data = response.json()
    assert data["active_policy"] == VALID_CONFIG["active_policy"]
    assert data["starvation_threshold_minutes"] == VALID_CONFIG["starvation_threshold_minutes"]
    assert data["priority_weight"] == VALID_CONFIG["priority_weight"]
    assert data["wait_weight"] == VALID_CONFIG["wait_weight"]


def test_doctor_cannot_update_queue_configuration(authenticated_client):
    response = authenticated_client.post(QUEUE_CONFIG_URL, json=VALID_CONFIG)

    assert response.status_code == 403


def test_receptionist_cannot_update_queue_configuration(receptionist_client):
    response = receptionist_client.post(QUEUE_CONFIG_URL, json=VALID_CONFIG)

    assert response.status_code == 403
