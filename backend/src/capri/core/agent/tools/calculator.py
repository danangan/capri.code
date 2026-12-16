import ast
import math
import operator
from collections.abc import Callable
from decimal import Decimal

from ..binding import ToolBinding, binding, string_arg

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


def format_number(value: float) -> str:
    """As Go formats a float64: whole numbers without a decimal point."""
    value = float(value)
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    # strconv.FormatFloat(value, 'g', -1, 64): the shortest digits, with an exponent
    # outside 1e-4 to 1e6
    sign, digits, exponent = Decimal(repr(value)).normalize().as_tuple()
    text = "".join(map(str, digits))
    point = len(text) + int(exponent)
    prefix = "-" if sign else ""
    if point - 1 < -4 or point - 1 >= 6:
        mantissa = text[0] + ("." + text[1:] if len(text) > 1 else "")
        return f"{prefix}{mantissa}e{point - 1:+03d}"
    if point <= 0:
        return f"{prefix}0.{'0' * -point}{text}"
    if point >= len(text):
        return prefix + text + "0" * (point - len(text))
    return f"{prefix}{text[:point]}.{text[point:]}"


def evaluate(expression: str) -> str:
    if len(expression) > MAX_EXPRESSION_CHARS:
        return f"Error: the expression is over {MAX_EXPRESSION_CHARS} characters"
    try:
        # In Python, ^ is XOR
        tree = ast.parse(expression.strip().replace("^", "**"), mode="eval")
        return format_number(_evaluate(tree.body))
    except (
        ArithmeticError,
        MemoryError,
        RecursionError,
        SyntaxError,
        TypeError,
        ValueError,
    ) as e:
        return f"Error: {e}"


def calculator() -> ToolBinding:
    return binding(
        "calculator", lambda _, args: evaluate(string_arg(args, "expression"))
    )
