"""Pruebas de regresión adicionales para el cierre financiero."""

from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient

from app.services import build_financial_series
from app.store import SESSIONS, store

from .conftest import graphql


CREATE_TRANSACTION = """
mutation Create($input: CreateTransactionInput!) {
  createTransaction(input: $input) { id }
}
"""


def test_single_day_excludes_later_movements_and_carries_opening_balance() -> None:
    day = date(2026, 11, 3)
    series = build_financial_series(
        store, SESSIONS["admin-empresa-a"], "account-a-bank", day, day
    )

    assert len(series.points) == 1
    point = series.points[0]
    assert point.date == day
    assert point.total_income == point.total_expense == point.net == Decimal("0.00")
    assert series.opening_balance == point.balance == series.closing_balance == Decimal("1400.00")


def test_cross_company_write_is_rejected_without_creating_a_movement(
    client: TestClient,
) -> None:
    account_id = "account-b-private"
    before = store.list_transactions(account_id)
    payload = graphql(
        client,
        "admin-empresa-a",
        CREATE_TRANSACTION,
        {
            "input": {
                "accountId": account_id,
                "transactionDate": "2026-11-07",
                "transactionType": "INCOME",
                "amount": "25.00",
                "idempotencyKey": "rechazo-de-escritura",
            }
        },
    )

    assert payload["data"] is None
    assert payload["errors"][0]["message"] == "Cuenta no disponible"
    assert store.list_transactions(account_id) == before


def test_retry_compares_normalized_values_and_distinct_keys_create_distinct_movements(
    client: TestClient,
) -> None:
    account_id = "account-a-bank"
    before = len(store.list_transactions(account_id))
    operation = {
        "accountId": account_id,
        "transactionDate": "2026-11-07",
        "transactionType": "income",
        "amount": "25.0",
        "idempotencyKey": "  ingreso-1  ",
    }

    first = graphql(client, "admin-empresa-a", CREATE_TRANSACTION, {"input": operation})
    normalized = {
        **operation,
        "transactionType": "INCOME",
        "amount": "25.00",
        "idempotencyKey": "ingreso-1",
    }
    retry = graphql(client, "admin-empresa-a", CREATE_TRANSACTION, {"input": normalized})
    other_key = {**normalized, "idempotencyKey": "ingreso-2"}
    second = graphql(client, "admin-empresa-a", CREATE_TRANSACTION, {"input": other_key})

    assert all("errors" not in response for response in (first, retry, second))
    first_id = first["data"]["createTransaction"]["id"]
    assert retry["data"]["createTransaction"]["id"] == first_id
    assert second["data"]["createTransaction"]["id"] != first_id
    assert len(store.list_transactions(account_id)) == before + 2
