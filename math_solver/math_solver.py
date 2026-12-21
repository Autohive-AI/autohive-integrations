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
7. sympy - Advanced SymPy code execution
"""

# ruff: noqa: F403, F405
from __future__ import annotations
from autohive_integrations_sdk import Integration, ExecutionContext, ActionHandler, ActionResult
from typing import Dict, Any
import sympy as sp
import io
import base64
import os
import tempfile
import traceback
import json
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
        self.x, self.y, self.z, self.t = symbols("x y z t")
        self.n = Symbol("n", integer=True)

    def safe_eval(self, expression_str, local_vars=None):
        """
        Safely evaluate a SymPy expression string in a controlled namespace.

        Args:
            expression_str: String representation of mathematical expression
            local_vars: Optional dictionary of additional local variables

        Returns:
            Evaluated SymPy expression object

        Raises:
            ValueError: If expression cannot be evaluated
        """
        if local_vars is None:
            local_vars = {}

        # Add common symbols and functions to the namespace
        namespace = {
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "t": self.t,
            "n": self.n,
            "pi": sp.pi,
            "E": sp.E,
            "I": sp.I,
            "oo": sp.oo,
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "exp": sp.exp,
            "log": sp.log,
            "sqrt": sp.sqrt,
            "Matrix": sp.Matrix,
            "symbols": sp.symbols,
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
            **local_vars,
        }

        try:
            return eval(expression_str, {"__builtins__": {}}, namespace)  # nosec B307
        except Exception as e:
            raise ValueError(f"Invalid expression: {str(e)}")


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
            # Parse and evaluate the mathematical expression
            expr = solver.safe_eval(expression_str)

            # Perform the requested algebraic operation
            if operation == "solve":
                if variables:
                    vars_symbols = [symbols(var) for var in variables]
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
                        subs_dict[symbols(var.strip())] = solver.safe_eval(val.strip())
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
            # Parse expression and variable
            expr = solver.safe_eval(expression_str)
            var_symbol = symbols(variable)

            # Perform the requested calculus operation
            if operation == "derivative":
                order = parameters.get("order", 1)
                result = diff(expr, var_symbol, order)
                steps = f"Taking the {order}-order derivative of {expr} with respect to {variable}"
            elif operation == "integral":
                # Check if definite or indefinite integral
                if "limits" in parameters:
                    limits = parameters["limits"]
                    result = integrate(expr, (var_symbol, limits[0], limits[1]))
                    steps = f"Computing definite integral from {limits[0]} to {limits[1]}"
                else:
                    result = integrate(expr, var_symbol)
                    steps = f"Computing indefinite integral with respect to {variable}"
            elif operation == "limit":
                point = parameters.get("point", 0)
                direction = parameters.get("direction", "+-")
                result = limit(expr, var_symbol, point, direction)
                steps = f"Computing limit as {variable} approaches {point}"
            elif operation == "series":
                point = parameters.get("point", 0)
                order = parameters.get("order", 6)
                result = series(expr, var_symbol, point, order)
                steps = f"Taylor series expansion around {variable}={point} up to order {order}"
            elif operation == "differential_equation":
                # Solve ordinary differential equations
                func = Function(parameters.get("function", "y"))
                ode = solver.safe_eval(expression_str.replace("y", f"{func}({variable})"))
                result = dsolve(ode, func(var_symbol))
                steps = f"Solving differential equation: {ode}"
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
                data = json.loads(matrix_data)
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
                        data2 = json.loads(second_matrix)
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
            # Calculate based on shape and problem type
            if shape == "circle":
                if "radius" in parameters:
                    r = parameters["radius"]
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
                        result = triangle.area
                        steps = f"Computing area of triangle with vertices {parameters['vertices']} using coordinate geometry"  # noqa: E501
                    elif problem_type == "perimeter":
                        result = triangle.perimeter
                        steps = f"Computing perimeter of triangle with vertices {parameters['vertices']}"
                elif "sides" in parameters:
                    # Calculate using Heron's formula
                    a, b, c = parameters["sides"]
                    s = (a + b + c) / 2
                    if problem_type == "area":
                        result = sqrt(s * (s - a) * (s - b) * (s - c))
                        steps = f"Computing area using Heron's formula with sides {a}, {b}, {c}: s = {s}, A = √(s(s-a)(s-b)(s-c))"  # noqa: E501
                    elif problem_type == "perimeter":
                        result = a + b + c
                        steps = f"Computing perimeter by summing sides: {a} + {b} + {c}"

            elif shape == "rectangle":
                length = parameters.get("length", parameters.get("width", 1))
                width = parameters.get("width", parameters.get("height", 1))
                if problem_type == "area":
                    result = length * width
                    steps = (
                        f"Computing area of rectangle with length {length} and width {width} using formula A = l × w"  # noqa: E501
                    )
                elif problem_type == "perimeter":
                    result = 2 * (length + width)
                    steps = f"Computing perimeter of rectangle with length {length} and width {width} using formula P = 2(l + w)"  # noqa: E501

            elif shape == "sphere":
                r = parameters.get("radius", 1)
                if problem_type == "volume":
                    result = 4 * pi * r**3 / 3
                    steps = f"Computing volume of sphere with radius {r} using formula V = (4/3)πr³"
                elif problem_type == "area":  # Surface area
                    result = 4 * pi * r**2
                    steps = f"Computing surface area of sphere with radius {r} using formula A = 4πr²"

            elif shape == "line":
                if "points" in parameters:
                    p1, p2 = [Point(p) for p in parameters["points"]]
                    Line(p1, p2)
                    if problem_type == "distance":
                        result = p1.distance(p2)
                        steps = f"Computing distance between points {parameters['points'][0]} and {parameters['points'][1]} using distance formula"  # noqa: E501

            else:
                raise ValueError(f"Unsupported shape: {shape}")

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
                    result = prob_data["favorable"] / prob_data["total"]
                    explanation = f"Probability = {prob_data['favorable']}/{prob_data['total']}"
                    steps = f"Computing simple probability: P(event) = favorable outcomes / total outcomes = {prob_data['favorable']} / {prob_data['total']} = {result}"  # noqa: E501
                else:
                    raise ValueError("Required keys: 'favorable' and 'total'")

            elif operation == "distribution":
                if distribution_type == "normal":
                    params = json.loads(data)
                    mu = params.get("mean", 0)
                    sigma = params.get("std", 1)
                    Normal("X", mu, sigma)
                    result = f"Normal distribution N({mu}, {sigma}²)"
                    explanation = f"Normal distribution with mean={mu}, std={sigma}"
                    steps = f"Creating normal distribution with parameters: mean (μ) = {mu}, standard deviation (σ) = {sigma}"  # noqa: E501
                elif distribution_type == "binomial":
                    params = json.loads(data)
                    n = params.get("n", 10)
                    p = params.get("p", 0.5)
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
                    result = sum(v * p for v, p in zip(values, probabilities))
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
    """
    SymPy Code Execution Handler

    Allows execution of custom SymPy Python code for advanced mathematical operations.

    Input parameters:
        - python_code: Python code string using SymPy functions
        - problem_description: Description of the problem being solved

    Returns:
        - result: stdout from code execution
        - files: List of generated output files (plots, data files, etc.)
        - steps: Description of the execution process
        - error: stderr if execution failed (optional)

    Note: Code executes in isolated temporary directory with full SymPy namespace.
    """

    async def execute(self, inputs: Dict[str, Any], context: ExecutionContext) -> Dict[str, Any]:
        python_code = inputs["python_code"]
        problem_description = inputs.get("problem_description", "Advanced mathematical computation")

        if not python_code:
            raise ValueError("python_code is required")

        with tempfile.TemporaryDirectory() as temp_dir:
            context.logger.info(f"Executing SymPy code in temporary directory: {temp_dir}")

            # Create isolated working directory
            work_dir = os.path.join(temp_dir, "math_output")
            os.makedirs(work_dir, exist_ok=True)

            # Take snapshot of existing files to identify new outputs
            existing_files_snapshot = set()
            for root, _dirs, files in os.walk(work_dir):
                for fname in files:
                    rel_path = os.path.relpath(os.path.join(root, fname), work_dir)
                    existing_files_snapshot.add(rel_path)

            stdout_io = io.StringIO()
            stderr_io = io.StringIO()

            # Build execution namespace with SymPy symbols and functions
            exec_globals = {
                "__name__": "__main__",
                "__file__": "<sympy_code>",
                "OUTPUT_DIR": ".",
                # Import all of SymPy
                **{name: getattr(sp, name) for name in dir(sp) if not name.startswith("_")},
                # Additional useful imports
                "json": json,
                "os": os,
                "base64": base64,
            }

            # Execute user code with output redirection
            returncode = 0
            try:
                original_cwd = os.getcwd()
                os.chdir(work_dir)

                import contextlib

                with contextlib.redirect_stdout(stdout_io), contextlib.redirect_stderr(stderr_io):
                    exec(python_code, exec_globals)  # nosec B102

            except Exception:
                returncode = 1
                stderr_io.write(traceback.format_exc())
            finally:
                try:
                    os.chdir(original_cwd)
                except Exception as e:
                    context.logger.error(f"Failed to restore working directory: {e}")

            stdout = stdout_io.getvalue()
            stderr = stderr_io.getvalue()

            # Collect output files created during execution
            output_files = []
            for root, _dirs, files in os.walk(work_dir):
                for fname in files:
                    rel_path = os.path.relpath(os.path.join(root, fname), work_dir)
                    if rel_path in existing_files_snapshot:
                        continue

                    file_abs_path = os.path.join(root, fname)
                    try:
                        # Read and encode file content
                        with open(file_abs_path, "rb") as f_out:
                            file_content_bytes = f_out.read()
                        content_b64 = base64.b64encode(file_content_bytes).decode("utf-8")

                        # Detect content type from file extension
                        if fname.endswith((".png", ".jpg", ".jpeg")):
                            content_type = f"image/{fname.split('.')[-1]}"
                        elif fname.endswith(".pdf"):
                            content_type = "application/pdf"
                        elif fname.endswith(".txt"):
                            content_type = "text/plain"
                        elif fname.endswith(".json"):
                            content_type = "application/json"
                        else:
                            content_type = "application/octet-stream"

                        output_files.append({"name": rel_path, "content": content_b64, "contentType": content_type})
                    except Exception as e:
                        context.logger.error(f"Failed to process output file {rel_path}: {e}")

            # Generate execution steps description
            code_lines = len(python_code.split("\n"))
            steps = f"Executing custom SymPy code for: {problem_description}\n"
            steps += f"Code execution: {code_lines} lines of Python code with full SymPy namespace\n"
            steps += "Working directory: isolated temporary environment\n"

            if output_files:
                steps += f"Generated {len(output_files)} output file(s): {', '.join([f['name'] for f in output_files])}"
            else:
                steps += "No output files generated"

            result_data = {"result": stdout, "files": output_files, "steps": steps}

            if stderr:
                result_data["error"] = stderr

            if returncode != 0:
                context.logger.error("SymPy script execution failed")

            return ActionResult(data=result_data, cost_usd=0.0)
