"""
Math Solver Integration for AutoHive
Provides comprehensive mathematical computation capabilities using SymPy library.

Supports 7 main actions:
1. algebra - Algebraic operations (solve, simplify, expand, factor, substitute)
2. calculus - Calculus operations (derivatives, integrals, limits, series)
3. linear_algebra - Matrix operations and linear systems
4. geometry - Geometric calculations (area, perimeter, volume, distance)
5. statistics - Statistical analysis (mean, median, variance, std_dev)
6. probability - Probability calculations and distributions
7. sympy - Disabled legacy code execution action
"""

# ruff: noqa: F403, F405
from __future__ import annotations
from autohive_integrations_sdk import Integration, ExecutionContext, ActionHandler, ActionResult
from typing import Dict, Any
import sympy as sp
import json
from math import isclose
import ast
import operator
import re as regex
from sympy import *  # noqa: F401, F403
from sympy.geometry import *  # noqa: F401, F403
from sympy.stats import *  # noqa: F401, F403
from sympy.physics import *  # noqa: F401, F403

# Load the integration instance
math_solver = Integration.load()


class SymPyMathSolver:
    """Helper class for safe SymPy expression evaluation and common mathematical operations."""

    def __init__(self):
        """Initialize commonly used mathematical symbols."""
        self.variables = {name: Symbol(name) for name in ("x", "y", "z", "t")}
        self.variables["n"] = Symbol("n", integer=True)

    def symbol_for(self, name):
        """Resolve one plain variable name consistently throughout an operation."""
        if not regex.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
            raise ValueError(f"Invalid variable name: {name!r}")
        return self.variables.setdefault(name, Symbol(name))

    def safe_eval(self, expression_str, *, dependent=None):
        """Interpret an allowlisted math AST without executing Python or parsing strings in SymPy."""
        if not isinstance(expression_str, str) or len(expression_str) > 4096:
            raise ValueError("Invalid expression: expected at most 4096 characters")
        namespace = {
            **self.variables,
            "pi": sp.pi,
            "E": sp.E,
            "I": sp.I,
            "oo": sp.oo,
        }
        functions = {
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "exp": sp.exp,
            "log": sp.log,
            "sqrt": sp.sqrt,
            "Matrix": sp.Matrix,
            "solve": sp.solve,
            "diff": sp.diff,
            "integrate": sp.integrate,
            "limit": sp.limit,
            "series": sp.series,
            "simplify": sp.simplify,
            "expand": sp.expand,
            "factor": sp.factor,
            "cancel": sp.cancel,
            "apart": sp.apart,
            "together": sp.together,
        }
        if dependent is not None:
            function, variable = dependent
            name = function.__name__
            if name == str(variable) or name in functions or name in {"pi", "E", "I", "oo", "symbols"}:
                raise ValueError("Dependent function name conflicts with a built-in or independent variable")
            namespace[name] = function(variable)
            functions[name] = function

        operators = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.Pow: operator.pow,
        }

        def visit(node, depth=0):
            if depth > 40:
                raise ValueError("Expression is too deeply nested")
            if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                return sp.Integer(node.value) if type(node.value) is int else sp.Float(node.value)
            if isinstance(node, ast.Name) and node.id in namespace:
                return namespace[node.id]
            if isinstance(node, (ast.List, ast.Tuple)):
                values = [visit(item, depth + 1) for item in node.elts]
                return tuple(values) if isinstance(node, ast.Tuple) else values
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = visit(node.operand, depth + 1)
                return value if isinstance(node.op, ast.UAdd) else -value
            if isinstance(node, ast.BinOp) and type(node.op) in operators:
                left, right = visit(node.left, depth + 1), visit(node.right, depth + 1)
                if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
                    raise ValueError("Sequence arithmetic is unsupported")
                if isinstance(node.op, ast.Pow) and (
                    right.is_number and (right.is_real is not True or abs(right) > 1000)
                ):
                    raise ValueError("Numeric exponent must be real with magnitude at most 1000")
                result = operators[type(node.op)](left, right)
                if isinstance(result, sp.Integer) and int(result).bit_length() > 16384:
                    raise ValueError("Integer result is too large")
                return result
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
                # This is the only string-bearing constructor; its argument is a symbol name,
                # never a SymPy expression string (which would invoke SymPy's own evaluator).
                if node.func.id == "symbols" and len(node.args) == 1:
                    arg = node.args[0]
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        names = arg.value.replace(",", " ").split()
                        if names and all(regex.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) for name in names):
                            parsed = tuple(self.symbol_for(name) for name in names)
                            return parsed[0] if len(parsed) == 1 else parsed
                    raise ValueError("symbols requires plain symbol names")
                if node.func.id in functions:
                    return functions[node.func.id](*(visit(arg, depth + 1) for arg in node.args))
            raise ValueError("Unsupported mathematical syntax")

        try:
            tree = ast.parse(expression_str.strip(), mode="eval")
            if sum(1 for _ in ast.walk(tree)) > 512:
                raise ValueError("Expression is too large")
            return visit(tree.body)
        except Exception as exc:
            raise ValueError(f"Invalid expression: {exc}") from exc

    def parse_values(self, value):
        """Convert nested user values before SymPy can implicitly evaluate strings."""
        if isinstance(value, str):
            return self.safe_eval(value)
        if isinstance(value, list):
            return [self.parse_values(item) for item in value]
        if isinstance(value, dict):
            raise ValueError("Expected a number, expression, or list, not an object")
        return value


@math_solver.action("algebra")
class Algebra(ActionHandler):
    """
    Algebraic Operations Handler

    Supports operations: solve, simplify, expand, factor, substitute

    Input parameters:
        - expression: Mathematical expression string
        - operation: Type of operation to perform
        - variables: Optional list of variables (for solve/substitute)

    Returns:
        - result: String representation of result
        - latex: LaTeX formatted result
        - steps: Step-by-step solution process
    """

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        solver = SymPyMathSolver()
        expression_str = inputs["expression"]
        operation = inputs["operation"]
        variables = inputs.get("variables", [])

        try:
            # Register the caller's variables before interpreting occurrences in the expression.
            if operation == "solve":
                vars_symbols = [solver.symbol_for(var) for var in variables]
            elif operation == "substitute":
                for substitution in variables:
                    if "=" in substitution:
                        solver.symbol_for(substitution.split("=", 1)[0].strip())
            expr = solver.safe_eval(expression_str)

            # Perform the requested algebraic operation
            if operation == "solve":
                if variables:
                    result = solve(expr, vars_symbols)
                    steps = f"Solving equation {expr} for variables {variables}"
                else:
                    result = solve(expr)
                    steps = f"Solving equation {expr} for all variables"
                steps += f"\nSolution(s): {result}"
            elif operation == "simplify":
                result = simplify(expr)
                steps = f"Simplifying expression {expr} to {result}"
            elif operation == "expand":
                result = expand(expr)
                steps = f"Expanding expression {expr} to {result}"
            elif operation == "factor":
                result = factor(expr)
                steps = f"Factoring expression {expr} to {result}"
            elif operation == "substitute":
                # Parse variable substitutions in "var=value" format
                subs_dict = {}
                for var_val in variables:
                    if "=" in var_val:
                        var, val = var_val.split("=", 1)
                        subs_dict[solver.symbol_for(var.strip())] = solver.safe_eval(val.strip())
                result = expr.subs(subs_dict)
                steps = f"Substituting {subs_dict} into expression {expr} gives {result}"
            else:
                raise ValueError(f"Unknown operation: {operation}")

            latex_result = latex(result)

            return ActionResult(data={"result": str(result), "latex": latex_result, "steps": steps}, cost_usd=0.0)

        except Exception as e:
            context.logger.error(f"Algebra operation failed: {str(e)}")
            return ActionResult(
                data={
                    "result": f"Error: {str(e)}",
                    "latex": "",
                    "steps": f"Failed to perform {operation} on {expression_str}",
                },
                cost_usd=0.0,
            )


@math_solver.action("calculus")
class Calculus(ActionHandler):
    """
    Calculus Operations Handler

    Supports operations: derivative, integral, limit, series, differential_equation

    Input parameters:
        - expression: Mathematical expression string
        - operation: Type of calculus operation
        - variable: Variable with respect to which operation is performed (default: 'x')
        - parameters: Additional parameters (order, limits, point, direction, function)

    Returns:
        - result: String representation of result
        - latex: LaTeX formatted result
        - steps: Explanation of steps performed
    """

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        solver = SymPyMathSolver()
        expression_str = inputs["expression"]
        operation = inputs["operation"]
        variable = inputs.get("variable", "x")
        parameters = inputs.get("parameters", {})

        try:
            var_symbol = solver.symbol_for(variable)
            if operation == "differential_equation":
                function_name = parameters.get("function", "y")
                solver.symbol_for(function_name)
                func = Function(function_name)
                expr = solver.safe_eval(expression_str, dependent=(func, var_symbol))
            else:
                expr = solver.safe_eval(expression_str)

            # Perform the requested calculus operation
            if operation == "derivative":
                order = solver.parse_values(parameters.get("order", 1))
                result = diff(expr, var_symbol, order)
                steps = f"Taking the {order}-order derivative of {expr} with respect to {variable}"
            elif operation == "integral":
                # Check if definite or indefinite integral
                if "limits" in parameters:
                    limits = solver.parse_values(parameters["limits"])
                    result = integrate(expr, (var_symbol, limits[0], limits[1]))
                    steps = f"Computing definite integral from {limits[0]} to {limits[1]}"
                else:
                    result = integrate(expr, var_symbol)
                    steps = f"Computing indefinite integral with respect to {variable}"
            elif operation == "limit":
                point = solver.parse_values(parameters.get("point", 0))
                direction = parameters.get("direction", "+-")
                result = limit(expr, var_symbol, point, direction)
                steps = f"Computing limit as {variable} approaches {point}"
            elif operation == "series":
                point = solver.parse_values(parameters.get("point", 0))
                order = solver.parse_values(parameters.get("order", 6))
                result = series(expr, var_symbol, point, order)
                steps = f"Taylor series expansion around {variable}={point} up to order {order}"
            elif operation == "differential_equation":
                result = dsolve(expr, func(var_symbol))
                steps = f"Solving differential equation: {expr}"
            else:
                raise ValueError(f"Unknown calculus operation: {operation}")

            latex_result = latex(result)

            return ActionResult(data={"result": str(result), "latex": latex_result, "steps": steps}, cost_usd=0.0)

        except Exception as e:
            context.logger.error(f"Calculus operation failed: {str(e)}")
            return ActionResult(
                data={"result": f"Error: {str(e)}", "latex": "", "steps": f"Failed to perform {operation}"},
                cost_usd=0.0,
            )


@math_solver.action("linear_algebra")
class LinearAlgebra(ActionHandler):
    """
    Linear Algebra Operations Handler

    Supports operations: determinant, inverse, eigenvalues, eigenvectors, transpose, multiply, solve_system

    Input parameters:
        - matrix_data: Matrix data as JSON string or Matrix() expression
        - operation: Type of matrix operation
        - second_matrix: Second matrix for multiplication (optional)

    Returns:
        - result: String representation of result
        - latex: LaTeX formatted result
        - steps: Step-by-step solution process
    """

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        solver = SymPyMathSolver()
        matrix_data = inputs["matrix_data"]
        operation = inputs["operation"]
        second_matrix = inputs.get("second_matrix")

        try:
            # Parse matrix data from JSON or Matrix() format
            if matrix_data.startswith("Matrix"):
                matrix = solver.safe_eval(matrix_data)
            else:
                # Assume it's a list format
                data = solver.parse_values(json.loads(matrix_data))
                matrix = Matrix(data)

            if operation == "determinant":
                result = matrix.det()
                steps = f"Computing determinant of {matrix.shape[0]}x{matrix.shape[1]} matrix"
            elif operation == "inverse":
                result = matrix.inv()
                steps = f"Computing inverse of {matrix.shape[0]}x{matrix.shape[1]} matrix"
            elif operation == "eigenvalues":
                result = matrix.eigenvals()
                steps = f"Computing eigenvalues of {matrix.shape[0]}x{matrix.shape[1]} matrix"
            elif operation == "eigenvectors":
                result = matrix.eigenvects()
                steps = f"Computing eigenvectors of {matrix.shape[0]}x{matrix.shape[1]} matrix"
            elif operation == "transpose":
                result = matrix.T
                steps = f"Computing transpose of {matrix.shape[0]}x{matrix.shape[1]} matrix"
            elif operation == "multiply":
                if second_matrix:
                    if second_matrix.startswith("Matrix"):
                        matrix2 = solver.safe_eval(second_matrix)
                    else:
                        data2 = solver.parse_values(json.loads(second_matrix))
                        matrix2 = Matrix(data2)
                    result = matrix * matrix2
                    steps = f"Multiplying {matrix.shape[0]}x{matrix.shape[1]} matrix by {matrix2.shape[0]}x{matrix2.shape[1]} matrix"  # noqa: E501
                else:
                    raise ValueError("Second matrix required for multiplication")
            elif operation == "solve_system":
                # Solve linear system from augmented matrix [A|b]
                n_cols = matrix.cols
                A = matrix[:, : n_cols - 1]
                b = matrix[:, n_cols - 1]
                result = A.LUsolve(b)
                steps = f"Solving linear system using LU decomposition from {A.shape[0]}x{A.shape[1]} augmented matrix"
            else:
                raise ValueError(f"Unknown linear algebra operation: {operation}")

            latex_result = latex(result)

            return ActionResult(data={"result": str(result), "latex": latex_result, "steps": steps}, cost_usd=0.0)

        except Exception as e:
            context.logger.error(f"Linear algebra operation failed: {str(e)}")
            return ActionResult(
                data={"result": f"Error: {str(e)}", "latex": "", "steps": f"Failed to perform {operation}"},
                cost_usd=0.0,
            )


def _positive_dimension(value, label):
    """Check known dimensions while allowing unresolved symbolic expressions."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = sp.S(value)
    if not isinstance(value, sp.Expr) or value.is_real is False or value.is_nonpositive is True:
        raise ValueError(f"{label} must be positive and real")
    return value


@math_solver.action("geometry")
class Geometry(ActionHandler):
    """
    Geometry Solver Handler

    Supports shapes: circle, triangle, rectangle, sphere, line
    Supports problem types: area, perimeter, volume, distance

    Input parameters:
        - problem_type: Type of calculation (area, perimeter, volume, distance)
        - shape: Geometric shape
        - parameters: Shape-specific parameters (radius, vertices, sides, length, width, points, etc.)

    Returns:
        - result: String representation of result
        - latex: LaTeX formatted result
        - diagram: Description of the geometric problem
        - steps: Step-by-step solution process
    """

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        problem_type = inputs["problem_type"]
        shape = inputs["shape"]
        parameters = inputs["parameters"]

        try:
            parameters = {key: SymPyMathSolver().parse_values(value) for key, value in parameters.items()}
            supported = {
                "circle": ("area", "perimeter"),
                "triangle": ("area", "perimeter"),
                "rectangle": ("area", "perimeter"),
                "sphere": ("area", "volume"),
                "line": ("distance",),
            }
            if problem_type not in supported.get(shape, ()):
                raise ValueError(f"Unsupported calculation: {problem_type} for {shape}")

            if shape == "circle":
                if "radius" in parameters:
                    r = _positive_dimension(parameters["radius"], "radius")
                    if problem_type == "area":
                        result = pi * r**2
                        steps = f"Computing area of circle with radius {r} using formula A = πr²"
                    elif problem_type == "perimeter":
                        result = 2 * pi * r
                        steps = f"Computing circumference of circle with radius {r} using formula C = 2πr"
                elif "center" in parameters and "point" in parameters:
                    center = Point(parameters["center"])
                    point = Point(parameters["point"])
                    circle_obj = Circle(center, center.distance(point))
                    if problem_type == "area":
                        result = circle_obj.area
                        steps = f"Computing area of circle from center {parameters['center']} and point {parameters['point']}"  # noqa: E501
                    elif problem_type == "perimeter":
                        result = circle_obj.circumference
                        steps = f"Computing circumference of circle from center {parameters['center']} and point {parameters['point']}"  # noqa: E501

            elif shape == "triangle":
                if "vertices" in parameters:
                    vertices = [Point(v) for v in parameters["vertices"]]
                    triangle = Triangle(*vertices)
                    if problem_type == "area":
                        result = abs(triangle.area)
                        steps = f"Computing area of triangle with vertices {parameters['vertices']} using coordinate geometry"  # noqa: E501
                    elif problem_type == "perimeter":
                        result = triangle.perimeter
                        steps = f"Computing perimeter of triangle with vertices {parameters['vertices']}"
                elif "sides" in parameters:
                    # Calculate using Heron's formula
                    a, b, c = (_positive_dimension(side, "side") for side in parameters["sides"])
                    if any((x + y - z).is_nonpositive is True for x, y, z in ((a, b, c), (b, c, a), (c, a, b))):
                        raise ValueError("Triangle sides must satisfy the triangle inequality")
                    s = (a + b + c) / 2
                    if problem_type == "area":
                        result = sqrt(s * (s - a) * (s - b) * (s - c))
                        steps = f"Computing area using Heron's formula with sides {a}, {b}, {c}: s = {s}, A = √(s(s-a)(s-b)(s-c))"  # noqa: E501
                    elif problem_type == "perimeter":
                        result = a + b + c
                        steps = f"Computing perimeter by summing sides: {a} + {b} + {c}"

            elif shape == "rectangle":
                if "length" in parameters:
                    length, width = parameters["length"], parameters.get("width", parameters.get("height", 1))
                else:
                    length, width = parameters.get("width", 1), parameters.get("height", 1)
                length = _positive_dimension(length, "length")
                width = _positive_dimension(width, "width")
                if problem_type == "area":
                    result = length * width
                    steps = (
                        f"Computing area of rectangle with length {length} and width {width} using formula A = l × w"  # noqa: E501
                    )
                elif problem_type == "perimeter":
                    result = 2 * (length + width)
                    steps = f"Computing perimeter of rectangle with length {length} and width {width} using formula P = 2(l + w)"  # noqa: E501

            elif shape == "sphere":
                r = _positive_dimension(parameters.get("radius", 1), "radius")
                if problem_type == "volume":
                    result = 4 * pi * r**3 / 3
                    steps = f"Computing volume of sphere with radius {r} using formula V = (4/3)πr³"
                elif problem_type == "area":  # Surface area
                    result = 4 * pi * r**2
                    steps = f"Computing surface area of sphere with radius {r} using formula A = 4πr²"

            elif shape == "line":
                if "points" in parameters:
                    p1, p2 = [Point(p) for p in parameters["points"]]
                    if problem_type == "distance":
                        result = p1.distance(p2)
                        steps = f"Computing distance between points {parameters['points'][0]} and {parameters['points'][1]} using distance formula"  # noqa: E501

            latex_result = latex(result)
            diagram = f"{shape.title()} with {problem_type}: {result}"

            return ActionResult(
                data={"result": str(result), "latex": latex_result, "diagram": diagram, "steps": steps}, cost_usd=0.0
            )

        except Exception as e:
            return ActionResult(
                data={
                    "result": f"Error: {str(e)}",
                    "latex": "",
                    "diagram": f"Failed to solve {shape} {problem_type}",
                    "steps": f"Failed to compute {problem_type} for {shape}",
                },
                cost_usd=0.0,
            )


@math_solver.action("statistics")
class Statistics(ActionHandler):
    """
    Statistics Handler

    Supports operations: mean, median, variance, std_dev, correlation

    Input parameters:
        - operation: Type of statistical operation
        - data: Input data as JSON string (list or lists for operations)

    Returns:
        - result: String representation of result
        - explanation: Description of calculation performed
        - steps: Step-by-step solution process
    """

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        operation = inputs["operation"]
        data = inputs["data"]

        try:
            # Perform statistical calculations
            if operation == "mean":
                values = json.loads(data)
                result = sum(values) / len(values)
                explanation = f"Arithmetic mean of {len(values)} values"
                steps = f"Computing mean: sum({values}) / {len(values)} = {sum(values)} / {len(values)} = {result}"

            elif operation == "median":
                values = sorted(json.loads(data))
                n = len(values)
                if n % 2 == 0:
                    result = (values[n // 2 - 1] + values[n // 2]) / 2
                    steps = f"Computing median: sorted data has {n} values (even), median = ({values[n // 2 - 1]} + {values[n // 2]}) / 2 = {result}"  # noqa: E501
                else:
                    result = values[n // 2]
                    steps = f"Computing median: sorted data has {n} values (odd), median = middle value = {result}"
                explanation = f"Median of {n} values"

            elif operation == "variance":
                values = json.loads(data)
                mean_val = sum(values) / len(values)
                result = sum((x - mean_val) ** 2 for x in values) / len(values)
                explanation = f"Population variance of {len(values)} values"
                steps = f"Computing variance: mean = {mean_val}, variance = Σ(x - mean)² / n = {result}"

            elif operation == "std_dev":
                values = json.loads(data)
                mean_val = sum(values) / len(values)
                variance = sum((x - mean_val) ** 2 for x in values) / len(values)
                result = variance**0.5
                explanation = f"Standard deviation of {len(values)} values"
                steps = f"Computing standard deviation: mean = {mean_val}, variance = {variance}, std_dev = √variance = {result}"  # noqa: E501

            else:
                raise ValueError(f"Unknown statistical operation: {operation}")

            return ActionResult(data={"result": str(result), "explanation": explanation, "steps": steps}, cost_usd=0.0)

        except Exception as e:
            return ActionResult(
                data={
                    "result": f"Error: {str(e)}",
                    "explanation": f"Failed to perform {operation}",
                    "steps": f"Failed to compute {operation}",
                },
                cost_usd=0.0,
            )


@math_solver.action("probability")
class Probability(ActionHandler):
    """
    Probability Handler

    Supports operations: simple, distribution, expected_value

    Input parameters:
        - operation: Type of probability operation
        - data: Input data as JSON string (dict for probability parameters)
        - distribution_type: Type of distribution (normal, binomial, poisson, etc.)

    Returns:
        - result: String representation of result
        - explanation: Description of calculation performed
        - steps: Step-by-step solution process
    """

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        operation = inputs["operation"]
        data = inputs["data"]
        distribution_type = inputs.get("distribution_type")

        try:
            # Perform probability calculations
            if operation == "simple":
                # Calculate simple probability
                prob_data = json.loads(data)
                if "favorable" in prob_data and "total" in prob_data:
                    favorable, total = prob_data["favorable"], prob_data["total"]
                    if (
                        type(favorable) is not int
                        or type(total) is not int
                        or not 0 <= favorable <= total
                        or total == 0
                    ):
                        raise ValueError("Outcome counts must be integers with 0 <= favorable <= total and total > 0")
                    result = favorable / total
                    explanation = f"Probability = {prob_data['favorable']}/{prob_data['total']}"
                    steps = f"Computing simple probability: P(event) = favorable outcomes / total outcomes = {prob_data['favorable']} / {prob_data['total']} = {result}"  # noqa: E501
                else:
                    raise ValueError("Required keys: 'favorable' and 'total'")

            elif operation == "distribution":
                if distribution_type == "normal":
                    params = json.loads(data)
                    mu = SymPyMathSolver().parse_values(params.get("mean", 0))
                    sigma = SymPyMathSolver().parse_values(params.get("std", 1))
                    Normal("X", mu, sigma)
                    result = f"Normal distribution N({mu}, {sigma}²)"
                    explanation = f"Normal distribution with mean={mu}, std={sigma}"
                    steps = f"Creating normal distribution with parameters: mean (μ) = {mu}, standard deviation (σ) = {sigma}"  # noqa: E501
                elif distribution_type == "binomial":
                    params = json.loads(data)
                    n = SymPyMathSolver().parse_values(params.get("n", 10))
                    p = SymPyMathSolver().parse_values(params.get("p", 0.5))
                    Binomial("X", n, p)
                    result = f"Binomial distribution B({n}, {p})"
                    explanation = f"Binomial distribution with n={n}, p={p}"
                    steps = f"Creating binomial distribution with parameters: number of trials (n) = {n}, success probability (p) = {p}"  # noqa: E501
                else:
                    raise ValueError(f"Unsupported distribution type: {distribution_type}")

            elif operation == "expected_value":
                prob_data = json.loads(data)
                if "values" in prob_data and "probabilities" in prob_data:
                    values = prob_data["values"]
                    probabilities = prob_data["probabilities"]
                    if not values or len(values) != len(probabilities):
                        raise ValueError("Provide an equal, nonzero number of values and probabilities")
                    if any(type(p) not in (int, float) or not 0 <= p <= 1 for p in probabilities):
                        raise ValueError("Each probability must be between zero and one")
                    if not isclose(sum(probabilities), 1.0, rel_tol=0, abs_tol=1e-9):
                        raise ValueError("Probabilities must sum to one")
                    result = sum(v * p for v, p in zip(values, probabilities, strict=True))
                    explanation = f"Expected value from {len(values)} outcomes"
                    calculation_steps = " + ".join([f"({v} × {p})" for v, p in zip(values, probabilities)])
                    steps = f"Computing expected value: E(X) = Σ(value × probability) = {calculation_steps} = {result}"  # noqa: E501
                else:
                    raise ValueError("Required keys: 'values' and 'probabilities'")

            else:
                raise ValueError(f"Unknown probability operation: {operation}")

            return ActionResult(data={"result": str(result), "explanation": explanation, "steps": steps}, cost_usd=0.0)

        except Exception as e:
            return ActionResult(
                data={
                    "result": f"Error: {str(e)}",
                    "explanation": f"Failed to perform {operation}",
                    "steps": f"Failed to compute {operation}",
                },
                cost_usd=0.0,
            )


@math_solver.action("sympy")
class SymPy(ActionHandler):
    """Retain the legacy action contract while refusing unsafe in-process Python execution."""

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> ActionResult:
        message = (
            "Custom Python execution is disabled for security. "
            "Use the algebra, calculus, linear_algebra, geometry, statistics, or probability actions."
        )
        steps = (
            f"{message} Rejected {len(inputs['python_code'])} characters for: "
            f"{inputs.get('problem_description', 'Advanced mathematical computation')}"
        )
        return ActionResult(
            data={"result": "", "files": [], "steps": steps, "error": message},
            cost_usd=0.0,
        )
