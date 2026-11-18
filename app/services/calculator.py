"""Strict, bounded arithmetic evaluator for the local calculator tool."""

import ast
import math
from decimal import Decimal, DecimalException, ROUND_FLOOR, localcontext

MAX_EXPRESSION_LENGTH = 200
MAX_AST_NODES = 50
MAX_ABSOLUTE_VALUE = Decimal("1e100")
MAX_EXPONENT = 100


class CalculatorError(ValueError):
    """An expression is malformed, unsupported, or outside calculator limits."""


def _bounded(value: Decimal) -> Decimal:
    if not value.is_finite():
        raise CalculatorError("The result must be a finite real number.")
    if abs(value) > MAX_ABSOLUTE_VALUE:
        raise CalculatorError(
            "The result exceeds the calculator magnitude limit (1e100)."
        )
    return value


def _evaluate_node(node: ast.AST) -> Decimal:
    if isinstance(node, ast.Constant):
        if type(node.value) not in (int, float):
            raise CalculatorError(
                "Only integer and decimal numeric literals are allowed."
            )
        if isinstance(node.value, float) and not math.isfinite(node.value):
            raise CalculatorError("Numeric literals must be finite.")
        return _bounded(Decimal(str(node.value)))

    if isinstance(node, ast.UnaryOp):
        operand = _evaluate_node(node.operand)
        if isinstance(node.op, ast.UAdd):
            return operand
        if isinstance(node.op, ast.USub):
            return _bounded(-operand)
        raise CalculatorError("This unary operator is not supported.")

    if not isinstance(node, ast.BinOp):
        raise CalculatorError("Only arithmetic expressions are allowed.")

    left = _evaluate_node(node.left)
    right = _evaluate_node(node.right)

    if isinstance(node.op, ast.Add):
        result = left + right
    elif isinstance(node.op, ast.Sub):
        result = left - right
    elif isinstance(node.op, ast.Mult):
        result = left * right
    elif isinstance(node.op, ast.Div):
        if right == 0:
            raise CalculatorError("Division by zero is not allowed.")
        result = left / right
    elif isinstance(node.op, ast.FloorDiv):
        if right == 0:
            raise CalculatorError("Division by zero is not allowed.")
        result = (left / right).to_integral_value(rounding=ROUND_FLOOR)
    elif isinstance(node.op, ast.Mod):
        if right == 0:
            raise CalculatorError("Modulo by zero is not allowed.")
        quotient = (left / right).to_integral_value(rounding=ROUND_FLOOR)
        result = left - quotient * right
    elif isinstance(node.op, ast.Pow):
        if right != right.to_integral_value():
            raise CalculatorError("The exponent must be an integer.")
        if abs(right) > MAX_EXPONENT:
            raise CalculatorError(
                f"The exponent magnitude must not exceed {MAX_EXPONENT}."
            )
        if left == 0 and right < 0:
            raise CalculatorError("Zero cannot be raised to a negative exponent.")
        result = left ** int(right)
    else:
        raise CalculatorError("This arithmetic operator is not supported.")

    return _bounded(result)


def calculate(expression: str) -> int | float:
    """Evaluate a bounded arithmetic expression without executing Python code."""
    if not isinstance(expression, str):
        raise CalculatorError("Expression must be text.")
    if not expression.strip():
        raise CalculatorError("Expression must not be empty.")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise CalculatorError(
            f"Expression must be at most {MAX_EXPRESSION_LENGTH} characters."
        )

    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise CalculatorError("Expression syntax is invalid.") from exc

    if sum(1 for _ in ast.walk(tree)) > MAX_AST_NODES:
        raise CalculatorError(
            f"Expression must contain at most {MAX_AST_NODES} syntax nodes."
        )

    try:
        with localcontext() as context:
            context.prec = 50
            value = _bounded(_evaluate_node(tree.body))
    except CalculatorError:
        raise
    except (DecimalException, OverflowError, ValueError) as exc:
        raise CalculatorError("Expression could not be calculated safely.") from exc

    if value == value.to_integral_value():
        return int(value)
    result = float(value)
    if not math.isfinite(result):
        raise CalculatorError("The result must be a finite real number.")
    return result
