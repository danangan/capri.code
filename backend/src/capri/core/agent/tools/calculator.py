import ast
import math
import operator
from collections.abc import Callable

from langchain.tools import tool

MAX_EXPRESSION_CHARS = 500
MAX_POWER_BITS = 10_000

CONSTANTS = {"pi": math.pi, "e": math.e}
FUNCTIONS: dict[str, Callable[..., float]] = {
    "abs": abs,
    "round": round,
    "sqrt": math.sqrt,
    "exp": math.exp,
    "ln": math.log,
    "log": math.log10,
    "log2": math.log2,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "floor": math.floor,
    "ceil": math.ceil,
}


def _power(base: float, exponent: float) -> float:
    if (
        isinstance(base, int)
        and isinstance(exponent, int)
        and base.bit_length() * abs(exponent) > MAX_POWER_BITS
    ):
        raise ValueError("the power is too large")
    if base < 0 and exponent != int(exponent):
        raise ValueError("the result isn't a real number")
    return base**exponent


OPERATORS: dict[type[ast.AST], Callable[..., float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: _power,
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _evaluate(node: ast.AST) -> float:
    match node:
        # True and False are also ints
        case ast.Constant(value=bool()):
            pass
        case ast.Constant(value=int() | float() as value):
            return value
        case ast.Name(id=name) if name in CONSTANTS:
            return CONSTANTS[name]
        case ast.UnaryOp(op=op, operand=operand) if type(op) in OPERATORS:
            return OPERATORS[type(op)](_evaluate(operand))
        case ast.BinOp(left=left, op=op, right=right) if type(op) in OPERATORS:
            return OPERATORS[type(op)](_evaluate(left), _evaluate(right))
        case ast.Call(func=ast.Name(id=name), args=args, keywords=[]) if (
            name in FUNCTIONS
        ):
            return FUNCTIONS[name](*map(_evaluate, args))
    raise ValueError(f"unsupported syntax: {ast.unparse(node)}")


@tool
def calculator(expression: str) -> str:
    """Evaluate a math expression, e.g. `2 * (3 + 4) ^ 2`. Supports + - * / // % ^, pi, e, abs, round, sqrt, exp, ln, log (base 10), log2, sin, cos, tan (radians), floor and ceil."""
    if len(expression) > MAX_EXPRESSION_CHARS:
        return f"Error: the expression is over {MAX_EXPRESSION_CHARS} characters"
    try:
        # In Python, ^ is XOR
        tree = ast.parse(expression.strip().replace("^", "**"), mode="eval")
        return str(_evaluate(tree.body))
    except (
        ArithmeticError,
        MemoryError,
        RecursionError,
        SyntaxError,
        TypeError,
        ValueError,
    ) as e:
        return f"Error: {e}"
