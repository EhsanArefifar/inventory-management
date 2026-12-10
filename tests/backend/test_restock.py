"""
Tests for restocking API endpoints.
"""
from datetime import datetime

import pytest

import mock_data


@pytest.fixture(autouse=True)
def clear_restock_orders():
    """Restock orders live in a module-level list; empty it around each test
    so tests stay independent. Clear in place: main.py holds the same list."""
    mock_data.restock_orders.clear()
    yield
    mock_data.restock_orders.clear()


def forecasts_by_sku(client):
    return {f["item_sku"]: f for f in client.get("/api/demand").json()}


class TestRestockEndpoints:
    """Test suite for restocking-related endpoints."""

    def test_demand_forecast_has_cost_and_lead_time(self, client):
        """Test that every forecast carries a unit cost and lead time."""
        response = client.get("/api/demand")
        assert response.status_code == 200

        for forecast in response.json():
            assert isinstance(forecast["unit_cost"], (int, float))
            assert forecast["unit_cost"] > 0
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["lead_time_days"] > 0

    def test_get_all_restock_orders_empty(self, client):
        """Test that no restock orders exist before any are submitted."""
        response = client.get("/api/restock-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restock_order(self, client):
        """Test submitting a restock order and reading it back."""
        payload = {"items": [{"sku": "WDG-001", "quantity": 10}], "budget": 1000}
        response = client.post("/api/restock-orders", json=payload)
        assert response.status_code == 201

        order = response.json()
        assert order["order_number"] == "RST-0001"
        assert order["status"] == "Submitted"
        assert order["budget"] == 1000
        assert len(order["items"]) == 1
        assert order["items"][0]["sku"] == "WDG-001"
        assert order["items"][0]["quantity"] == 10

        listed = client.get("/api/restock-orders").json()
        assert len(listed) == 1
        assert listed[0]["id"] == order["id"]

    def test_restock_orders_newest_first(self, client):
        """Test that the list returns the most recent order first."""
        for _ in range(2):
            client.post(
                "/api/restock-orders",
                json={"items": [{"sku": "GSK-203", "quantity": 1}], "budget": 100},
            )

        listed = client.get("/api/restock-orders").json()
        assert [o["order_number"] for o in listed] == ["RST-0002", "RST-0001"]

    def test_restock_order_total_cost_calculation(self, client):
        """Test that the server prices the order from forecast data."""
        forecasts = forecasts_by_sku(client)
        lines = [{"sku": "WDG-001", "quantity": 4}, {"sku": "FLT-405", "quantity": 7}]
        expected = sum(forecasts[l["sku"]]["unit_cost"] * l["quantity"] for l in lines)

        response = client.post(
            "/api/restock-orders",
            json={"items": lines, "budget": 10000, "unit_cost": 0.01},
        )
        assert response.status_code == 201

        order = response.json()
        assert abs(order["total_cost"] - expected) < 0.01
        for item in order["items"]:
            assert item["unit_cost"] == forecasts[item["sku"]]["unit_cost"]
            assert abs(item["line_total"] - item["unit_cost"] * item["quantity"]) < 0.01

    def test_restock_order_lead_time_calculation(self, client):
        """Test that order lead time is the longest item lead time."""
        forecasts = forecasts_by_sku(client)
        skus = ["WDG-001", "MTR-304", "GSK-203"]
        expected = max(forecasts[s]["lead_time_days"] for s in skus)

        response = client.post(
            "/api/restock-orders",
            json={"items": [{"sku": s, "quantity": 1} for s in skus], "budget": 10000},
        )
        order = response.json()
        assert order["lead_time_days"] == expected

        submitted = datetime.fromisoformat(order["submitted_date"])
        delivery = datetime.fromisoformat(order["expected_delivery"])
        assert (delivery - submitted).days == expected

    def test_restock_order_over_budget(self, client):
        """Test that an order costing more than the budget is rejected."""
        response = client.post(
            "/api/restock-orders",
            json={"items": [{"sku": "MTR-304", "quantity": 100}], "budget": 50},
        )
        assert response.status_code == 400
        assert "exceeds budget" in response.json()["detail"]
        assert client.get("/api/restock-orders").json() == []

    def test_restock_order_nonexistent_sku(self, client):
        """Test that an unknown SKU returns 404."""
        response = client.post(
            "/api/restock-orders",
            json={"items": [{"sku": "NOPE-999", "quantity": 1}], "budget": 1000},
        )
        assert response.status_code == 404
        assert "NOPE-999" in response.json()["detail"]

    def test_restock_order_empty_items(self, client):
        """Test that an order with no items is rejected."""
        response = client.post("/api/restock-orders", json={"items": [], "budget": 1000})
        assert response.status_code == 422

    def test_restock_order_invalid_quantity(self, client):
        """Test that zero or negative quantities are rejected."""
        for quantity in (0, -5):
            response = client.post(
                "/api/restock-orders",
                json={"items": [{"sku": "WDG-001", "quantity": quantity}], "budget": 1000},
            )
            assert response.status_code == 422
