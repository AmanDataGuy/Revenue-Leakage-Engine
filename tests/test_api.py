"""API tests. get_expected_price is monkeypatched so these don't depend on the full pipeline's
revenue_leakage.db having been built (keeps them fast and CI-safe)."""
from fastapi.testclient import TestClient

import api

client = TestClient(api.app)


def test_check_order_line_flags_undercharged_line(monkeypatch):
    monkeypatch.setattr(api, "get_expected_price", lambda conn, product, quantity, contract_rate=None: 10.0)
    response = client.post("/check-order-line", json={"product": "X", "quantity": 6, "billed_price": 8.0})
    assert response.status_code == 200
    body = response.json()
    assert body["leaked"] is True
    assert body["leaked_amount"] == 12.0  # (10 - 8) * 6


def test_check_order_line_within_tolerance_is_not_leaked(monkeypatch):
    monkeypatch.setattr(api, "get_expected_price", lambda conn, product, quantity, contract_rate=None: 10.0)
    response = client.post("/check-order-line", json={"product": "X", "quantity": 6, "billed_price": 9.8})
    assert response.status_code == 200
    body = response.json()
    assert body["leaked"] is False
    assert body["leaked_amount"] == 0.0
