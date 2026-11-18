"""Calculator service and API tests; no Ollama calls are required."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.calculator import CalculatorError, calculate
from app.services import ollama_client

client = TestClient(app)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3 * 4", 14),
        ("(2 + 3) * 4", 20),
        ("0.1 + 0.2", 0.3),
        ("-2 + +3", 1),
        ("7 / 2", 3.5),
        ("7 // 2", 3),
        ("-7 // 2", -4),
        ("7 % 2", 1),
        ("-7 % 2", 1),
        ("2 ** 10", 1024),
        ("2 ** -3", 0.125),
    ],
)
def test_calculate_supported_arithmetic(expression, expected):
    assert calculate(expression) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "",
        "   ",
        "2 +",
        "x + 1",
        "__import__('os')",
        "abs(-2)",
        "(1).__class__",
        "[1, 2][0]",
        "{1, 2}",
        "1 if 2 else 3",
        "1j + 1",
        "1e309",
        "1 / 0",
        "1 // 0",
        "1 % 0",
        "0 ** -1",
        "2 ** 101",
        "2 ** 1.5",
        "1e100 * 10",
        "1e200",
        "1" * 201,
        "+".join(["1"] * 18),
    ],
)
def test_calculate_rejects_invalid_unsafe_or_over_limit_inputs(expression):
    with pytest.raises(CalculatorError):
        calculate(expression)


def test_calculator_api_returns_original_expression_and_result(monkeypatch):
    monkeypatch.setattr(
        ollama_client,
        "generate_answer",
        lambda message: (_ for _ in ()).throw(AssertionError("Ollama must not run")),
    )

    response = client.post("/tools/calculator", json={"expression": "2 + 3 * 4"})

    assert response.status_code == 200
    assert response.json() == {"expression": "2 + 3 * 4", "result": 14}


def test_calculator_api_maps_invalid_expression_to_422():
    response = client.post("/tools/calculator", json={"expression": "1 / 0"})

    assert response.status_code == 422
    assert response.json()["detail"] == "Division by zero is not allowed."


def test_calculator_api_validates_empty_and_overlong_requests():
    assert client.post("/tools/calculator", json={"expression": " "}).status_code == 422
    assert (
        client.post("/tools/calculator", json={"expression": "1" * 201}).status_code
        == 422
    )
    assert client.post("/tools/calculator", json={}).status_code == 422
