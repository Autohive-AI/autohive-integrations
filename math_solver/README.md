# Math Solver Integration for Autohive

## Description

Symbolic mathematics powered by [SymPy](https://docs.sympy.org/latest/index.html):
algebra, calculus, matrices, geometry, statistics, and probability. Mathematical
results include a string representation, and most actions also return LaTeX and
an explanation.

This migration preserves version 1.0.0 and its existing behavior. **This version
executes Python supplied through expressions and the `sympy` action. It is not a
sandbox for untrusted input.** A separate security fix must be reviewed before
using it with untrusted requests. A temporary working directory does not isolate
code from the host process's credentials, files, or permissions.

## Setup & Authentication

No authentication, API keys, external service, or environment variables are
required. Computation runs locally using SymPy.

## Actions

| Action | Implemented operations | Main inputs |
| --- | --- | --- |
| `algebra` | solve, simplify, expand, factor, substitute | `expression`, `operation`, optional `variables` |
| `calculus` | derivative, integral, limit, series; legacy differential-equation path | `expression`, `operation`, optional `variable`, `parameters` |
| `linear_algebra` | determinant, inverse, eigenvalues, eigenvectors, transpose, multiply, solve_system | `matrix_data`, `operation`, optional `second_matrix` |
| `geometry` | circle/rectangle/triangle area and perimeter, sphere area and volume, distance between line points | `shape`, `problem_type`, `parameters` |
| `statistics` | mean, median, population variance, population standard deviation | `operation`, `data` as a JSON array string |
| `probability` | simple probability, normal/binomial distribution descriptions, expected value | `operation`, `data` as a JSON object string, optional `distribution_type` |
| `sympy` | Custom Python execution with SymPy imports; unsafe for untrusted input | `python_code`, optional `problem_description` |

The legacy config also lists options not implemented by the handlers, including
correlation, additional geometry shapes/operations, and additional probability
distributions. These are preserved during migration and should not be relied on.
The differential-equation path has limited expression support and is not covered
by the migrated tests.

`algebra` substitutions use entries such as `"x=2"` in `variables`. Matrices may
be JSON strings such as `"[[1,2],[3,4]]"` or `Matrix(...)` expressions.
Calculus parameters include derivative `order`, integral `limits`, and limit or
series `point`. Geometry parameters depend on the shape, such as `radius`,
`length`/`width`, `sides`, `vertices`, or `points`.

Most actions return `result`, `latex`, and `steps`. Geometry also returns
`diagram`; statistics and probability return `explanation`. The `sympy` action
returns captured output in `result`, `steps`, generated base64 `files`, and an
optional `error`. Existing handlers report many calculation failures as a
`result` string beginning with `Error:`.

## Requirements

- Python 3.13+
- `autohive-integrations-sdk~=2.0.0` (preserved from the source integration)
- `sympy`

## Usage Examples

Solve a quadratic using `algebra`:

```json
{"expression": "x**2 - 4", "operation": "solve", "variables": ["x"]}
```

Result: `[-2, 2]`.

Differentiate using `calculus`:

```json
{"expression": "x**3", "operation": "derivative", "variable": "x"}
```

Result: `3*x**2`.

Calculate a determinant using `linear_algebra`:

```json
{"matrix_data": "[[1,2],[3,4]]", "operation": "determinant"}
```

Result: `-2`.

## Testing

From the repository root, use the [contributor validation workflow](../CONTRIBUTING.md#local-validation):

```bash
hiveup validate --base-ref origin/master math_solver
hiveup test math_solver
```

Canonical offline tests cover supported expressions and SDK action results. They
use the real SymPy library without external requests or credentials. The legacy
manual harness is omitted because it does not follow the SDK result contract or
canonical test discovery. No root `.env.example` entries are needed.
