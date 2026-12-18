# Math Solver Integration for Autohive

## Description

Symbolic mathematics powered by [SymPy](https://docs.sympy.org/latest/index.html):
algebra, calculus, matrices, geometry, statistics, and probability. Mathematical
results include a string representation, and most actions also return LaTeX and
an explanation.

Version 2.0.0 replaces Python expression execution with a restricted mathematical
parser. **Breaking change:** the legacy `sympy` action is disabled. It retains its
input/output schema and returns an explanatory `error`, an empty `result`, and no
files. Migrate custom scripts to the dedicated mathematical actions. `steps`
identifies the rejected request without executing it.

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
| `sympy` | Disabled; returns a migration message without executing input | `python_code`, optional `problem_description` |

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
`diagram`; statistics and probability return `explanation`. The disabled `sympy` action
returns an empty `result`, `steps`, no `files`, and an `error`. Existing handlers report many calculation failures as a
`result` string beginning with `Error:`.

## Expression Syntax and Limits

Supported syntax includes numbers, `+`, `-`, `*`, `/`, `**`, lists/tuples, common
symbols `x`, `y`, `z`, `t`, `n`, and constants `pi`, `E`, `I`, `oo`. Allowed direct
calls are `sin`, `cos`, `tan`, `exp`, `log`, `sqrt`, `Matrix`, `symbols`, `solve`,
`diff`, `integrate`, `limit`, `series`, `simplify`, `expand`, `factor`, `cancel`,
`apart`, and `together`. `symbols` accepts plain symbol names such as `symbols('a')`.

Attributes, indexing, comprehensions, keyword arguments, arbitrary Python, and
string arguments to mathematical functions are rejected. String values in JSON
matrices and numeric parameters are interpreted by the same restricted parser.
Inputs are limited to 4096 characters, 512 AST nodes, and 40 nested expression
levels. Numeric exponents must be real with magnitude at most 1000; symbolic
exponents remain supported. Integer arithmetic results are limited to 16384 bits.
These checks do not guarantee a CPU or memory budget for symbolic calculations;
the execution environment still needs a runtime timeout.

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

Canonical offline tests cover supported expressions, SDK action results, rejected
Python syntax, implicit string parsing, and attempted file creation through
injection inputs. The disabled script action is tested to ensure it creates no files. They
use the real SymPy library without external requests or credentials. The legacy
manual harness is omitted because it does not follow the SDK result contract or
canonical test discovery. No root `.env.example` entries are needed.
