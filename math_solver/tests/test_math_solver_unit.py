from unittest.mock import Mock

import pytest
import sympy as sp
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
        (" \t x**2 + 1 \n", "x**2 + 1"),
        ("Matrix([[1, 2], [3, 4]])", "Matrix([[1, 2], [3, 4]])"),
        ("symbols('a')**2", "a**2"),
        ("x**n", "x**n"),
        ("-x + +y", "-x + y"),
    ],
)
def test_supported_math(expression, expected):
    assert str(SymPyMathSolver().safe_eval(expression)) == expected


@pytest.mark.parametrize(
    "expression",
    [
        "().__class__.__bases__[0].__subclasses__()",
        "sin.__globals__",
        "__import__('os')",
        "open('file')",
        "(lambda: 1)()",
        "[x for x in [1]]",
        "x[0]",
        "(x := 1)",
        "sin(x, **{})",
        "Matrix([['1+1']])",
        "simplify('x+1')",
        "symbols('__class__')",
        "symbols('x:1000000')",
        "symbols('a.b')",
        "'x'",
        "True",
        "{}",
        "2**1001",
        "[1]*1000",
        "1+" * 300 + "1",
        "sin(" * 50 + "x" + ")" * 50,
    ],
)
def test_rejects_python_and_string_parsing(expression):
    with pytest.raises(ValueError):
        SymPyMathSolver().safe_eval(expression)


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
        ("linear_algebra", {"matrix_data": '[[" 1 ",2],[3,4]]', "operation": "determinant"}, "-2"),
        ("linear_algebra", {"matrix_data": "Matrix([[1,2],[3,4]])", "operation": "determinant"}, "-2"),
        ("geometry", {"shape": "circle", "problem_type": "area", "parameters": {"radius": "sqrt(4)"}}, "4*pi"),
        ("algebra", {"expression": "a**2-4", "operation": "solve", "variables": ["a"]}, "[-2, 2]"),
        ("algebra", {"expression": "n+1", "operation": "substitute", "variables": ["n=2"]}, "3"),
        ("algebra", {"expression": "2", "operation": "substitute", "variables": ["x=1"]}, "2"),
        ("calculus", {"expression": "a**2", "operation": "derivative", "variable": "a"}, "2*a"),
        ("calculus", {"expression": "diff(y,x)-y", "operation": "differential_equation"}, "Eq(y(x), C1*exp(x))"),
        ("calculus", {"expression": "diff(y(x),x)-y(x)", "operation": "differential_equation"}, "Eq(y(x), C1*exp(x))"),
        (
            "geometry",
            {"shape": "triangle", "problem_type": "area", "parameters": {"vertices": [[0, 0], [0, 4], [3, 0]]}},
            "6",
        ),
        ("geometry", {"shape": "rectangle", "problem_type": "area", "parameters": {"width": 3, "height": 4}}, "12"),
        ("geometry", {"shape": "line", "problem_type": "distance", "parameters": {"points": [[1, 1], [1, 1]]}}, "0"),
        (
            "probability",
            {"operation": "expected_value", "data": '{"values":[10,20],"probabilities":[0.5,0.5]}'},
            "15.0",
        ),
        ("algebra", {"expression": "(x**2-1)/(x-1)", "operation": "simplify"}, "x + 1"),
        ("algebra", {"expression": "(x+1)**2", "operation": "expand"}, "x**2 + 2*x + 1"),
        ("algebra", {"expression": "x**2-1", "operation": "factor"}, "(x - 1)*(x + 1)"),
        (
            "calculus",
            {"expression": "exp(x)", "operation": "series", "parameters": {"order": 3}},
            "1 + x + x**2/2 + O(x**3)",
        ),
        ("linear_algebra", {"matrix_data": "[[2,0],[0,4]]", "operation": "inverse"}, "Matrix([[1/2, 0], [0, 1/4]])"),
        ("linear_algebra", {"matrix_data": "[[2]]", "operation": "eigenvalues"}, "{2: 1}"),
        ("linear_algebra", {"matrix_data": "[[2]]", "operation": "eigenvectors"}, "[(2, 1, [Matrix([[1]])])]"),
        ("linear_algebra", {"matrix_data": "[[1,2]]", "operation": "transpose"}, "Matrix([[1], [2]])"),
        (
            "linear_algebra",
            {"matrix_data": "[[1,2]]", "operation": "multiply", "second_matrix": "Matrix([[3],[4]])"},
            "Matrix([[11]])",
        ),
        (
            "linear_algebra",
            {"matrix_data": "[[1,0,3],[0,1,4]]", "operation": "solve_system"},
            "Matrix([[3], [4]])",
        ),
        ("geometry", {"shape": "circle", "problem_type": "perimeter", "parameters": {"radius": 2}}, "4*pi"),
        ("geometry", {"shape": "triangle", "problem_type": "perimeter", "parameters": {"sides": [3, 4, 5]}}, "12"),
        (
            "geometry",
            {"shape": "rectangle", "problem_type": "perimeter", "parameters": {"length": 4, "width": 3}},
            "14",
        ),
        ("geometry", {"shape": "sphere", "problem_type": "area", "parameters": {"radius": 3}}, "36*pi"),
        ("geometry", {"shape": "sphere", "problem_type": "volume", "parameters": {"radius": 3}}, "36*pi"),
        ("statistics", {"operation": "median", "data": "[3,1,2,4]"}, "2.5"),
        ("statistics", {"operation": "variance", "data": "[1,3]"}, "1.0"),
        ("statistics", {"operation": "std_dev", "data": "[1,3]"}, "1.0"),
        (
            "probability",
            {"operation": "distribution", "distribution_type": "normal", "data": '{"mean":0,"std":2}'},
            "Normal distribution N(0, 2²)",
        ),
        (
            "probability",
            {"operation": "distribution", "distribution_type": "binomial", "data": '{"n":5,"p":0.5}'},
            "Binomial distribution B(5, 0.5)",
        ),
        ("statistics", {"operation": "mean", "data": "[1,2,3]"}, "2.0"),
        ("probability", {"operation": "simple", "data": '{"favorable": 1, "total": 2}'}, "0.5"),
    ],
)
async def test_action_success(action, inputs, expected):
    assert (await run_action(action, inputs))["result"] == expected


@pytest.mark.parametrize(
    ("action", "inputs"),
    [
        ("algebra", {"expression": "sin.__globals__", "operation": "simplify"}),
        ("algebra", {"expression": "x", "operation": "substitute", "variables": ["x=sin.__globals__"]}),
        ("calculus", {"expression": "sin.__globals__", "operation": "derivative"}),
        ("calculus", {"expression": "x", "operation": "limit", "parameters": {"point": "sin.__globals__"}}),
        ("calculus", {"expression": "x", "operation": "derivative", "parameters": {"order": "sin.__globals__"}}),
        ("linear_algebra", {"matrix_data": '[["sin.__globals__"]]', "operation": "determinant"}),
        ("linear_algebra", {"matrix_data": "Matrix([['sin.__globals__']])", "operation": "determinant"}),
        ("linear_algebra", {"matrix_data": "[[1]]", "second_matrix": '[["sin.__globals__"]]', "operation": "multiply"}),
        (
            "geometry",
            {"shape": "line", "problem_type": "distance", "parameters": {"points": [["sin.__globals__", 0], [0, 0]]}},
        ),
        (
            "probability",
            {"operation": "distribution", "distribution_type": "normal", "data": '{"mean": "sin.__globals__"}'},
        ),
    ],
)
async def test_actions_reject_unsafe_inputs(action, inputs):
    assert (await run_action(action, inputs))["result"].startswith("Error:")


async def test_legacy_code_action_never_executes(tmp_path):
    sentinel = tmp_path / "executed"
    data = await run_action("sympy", {"python_code": f"open({str(sentinel)!r}, 'w').write('unsafe')"})
    assert "disabled" in data["error"]
    assert "Rejected" in data["steps"]
    assert data["result"] == ""
    assert data["files"] == []
    assert not sentinel.exists()


def test_symbols_remain_symbolic():
    assert SymPyMathSolver().safe_eval("symbols('a')") == sp.Symbol("a")


@pytest.mark.parametrize("action", ["algebra", "calculus", "linear_algebra", "geometry", "probability"])
async def test_injection_has_no_side_effects(action, tmp_path):
    import json

    sentinel = tmp_path / "injected"
    payload = f"__import__('pathlib').Path({str(sentinel)!r}).write_text('unsafe')"
    inputs = {
        "algebra": {"expression": payload, "operation": "simplify"},
        "calculus": {"expression": "x", "operation": "integral", "parameters": {"limits": [0, payload]}},
        "linear_algebra": {"matrix_data": json.dumps([[payload]]), "operation": "determinant"},
        "geometry": {"shape": "line", "problem_type": "distance", "parameters": {"points": [[payload, 0], [0, 0]]}},
        "probability": {
            "operation": "distribution",
            "distribution_type": "normal",
            "data": json.dumps({"mean": payload}),
        },
    }
    assert (await run_action(action, inputs[action]))["result"].startswith("Error:")
    assert not sentinel.exists()


def test_rejects_object_values():
    with pytest.raises(ValueError):
        SymPyMathSolver().parse_values({"unexpected": 1})


@pytest.mark.parametrize(
    ("action", "inputs", "message"),
    [
        (
            "geometry",
            {"shape": "circle", "problem_type": "perimeter", "parameters": {"radius": -2}},
            "radius must be positive",
        ),
        (
            "geometry",
            {"shape": "triangle", "problem_type": "area", "parameters": {"sides": [1, 1, 3]}},
            "triangle inequality",
        ),
        ("probability", {"operation": "simple", "data": '{"favorable":5,"total":2}'}, "Outcome counts"),
        (
            "probability",
            {"operation": "expected_value", "data": '{"values":[10,20],"probabilities":[1]}'},
            "equal, nonzero number",
        ),
        (
            "probability",
            {"operation": "expected_value", "data": '{"values":[10,20],"probabilities":[1,1]}'},
            "sum to one",
        ),
    ],
)
async def test_invalid_math_models_return_errors(action, inputs, message):
    result = (await run_action(action, inputs))["result"]
    assert result.startswith("Error:")
    assert message in result
