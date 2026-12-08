import pytest

from loom_code.core.agent.tools.calculator import calculator


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("99 + 99", "198"),
        ("2 * (3 + 4) ^ 2", "98"),
        ("2 ** 64", "18446744073709551616"),
        ("-7 // 2 + 7 % 4", "-1"),
        ("sqrt(16) + abs(-2)", "6.0"),
        ("round(pi, 2)", "3.14"),
        (" log(1000) ", "3.0"),
        ("(-8) ^ 3", "-512"),
        ("2 ^ -1", "0.5"),
    ],
)
def test_evaluates(expression, expected):
    assert calculator.invoke({"expression": expression}) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('true')",
        "(1).__class__",
        "abs.__self__",
        "[1 for _ in range(3)]",
        "'a' * 3",
        "True + 1",
        "x",
        "round(1.5, ndigits=1)",
        "1 / 0",
        "0 ^ -1",
        "sqrt(-1)",
        "(-8) ^ 0.5",
        "2.0 ^ 100000",
        "2 ^ (1 / 0.0)",
        "1e999 // 1 ^ floor(1e999)",
        "sqrt()",
        "1 +",
        "",
        "9 ^ 9 ^ 9",
        "((9 ^ 3000) ^ 3000) ^ 3000",
        "-" * 499 + "1" + "+",
        "(" * 400,
        "1" * 501,
        "(-8) ^ 1e999",
        "(-8) ^ (1e999 - 1e999)",
    ],
)
def test_rejects_without_raising(expression):
    assert calculator.invoke({"expression": expression}).startswith("Error: ")
