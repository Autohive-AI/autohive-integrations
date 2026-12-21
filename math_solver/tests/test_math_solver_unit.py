from unittest.mock import Mock

import pytest
from autohive_integrations_sdk import ResultType

from math_solver.math_solver import SymPyMathSolver, math_solver

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("x**2 + 2*x + 1", "x**2 + 2*x + 1"),
        ("sin(pi/2) + sqrt(4)", "3"),
        ("diff(x**3, x)", "3*x**2"),
        ("integrate(x, (x, 0, 2))", "2"),
        ("solve(x**2 - 4, x)", "[-2, 2]"),
        ("Matrix([[1, 2], [3, 4]])", "Matrix([[1, 2], [3, 4]])"),
        ("symbols('a')**2", "a**2"),
        ("x**n", "x**n"),
        ("-x + +y", "-x + y"),
    ],
)
def test_supported_math(expression, expected):
    assert str(SymPyMathSolver().safe_eval(expression)) == expected


async def run_action(action, inputs):
    context = Mock(auth={})
    result = await math_solver.execute_action(action, inputs, context)
    assert result.type == ResultType.ACTION, result
    return result.result.data


@pytest.mark.parametrize(
    ("action", "inputs", "expected"),
    [
        ("algebra", {"expression": "x**2-4", "operation": "solve", "variables": ["x"]}, "[-2, 2]"),
        ("algebra", {"expression": "x+1", "operation": "substitute", "variables": ["x=2"]}, "3"),
        ("calculus", {"expression": "sin(x)/x", "operation": "limit"}, "1"),
        ("calculus", {"expression": "x", "operation": "integral", "parameters": {"limits": [0, "pi"]}}, "pi**2/2"),
        ("linear_algebra", {"matrix_data": "[[1,2],[3,4]]", "operation": "determinant"}, "-2"),
        ("linear_algebra", {"matrix_data": "Matrix([[1,2],[3,4]])", "operation": "determinant"}, "-2"),
        ("geometry", {"shape": "circle", "problem_type": "area", "parameters": {"radius": 2}}, "4*pi"),
        ("statistics", {"operation": "mean", "data": "[1,2,3]"}, "2.0"),
        ("probability", {"operation": "simple", "data": '{"favorable": 1, "total": 2}'}, "0.5"),
    ],
)
async def test_action_success(action, inputs, expected):
    assert (await run_action(action, inputs))["result"] == expected
