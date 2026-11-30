# Phase 42 Python 3.11 handoff

`wyrit setup` now joins the bundled skill path one part at a time. The tests check both bundled skills with a path that accepts one part per call. They also check Python source under `src/` for syntax that requires a newer Python, multi-argument `joinpath` calls, and `itertools.batched`.

`wyrit update` passes the running Python executable to uv with `--python`. If the executable is unavailable, Wyrit prints a warning and lets uv choose a Python.

From the repository root, build and test the Python 3.11 image.

```sh
docker build --build-arg PYTHON_VERSION=3.11 -f examples/container/Dockerfile -t wyrit-py311 .
docker run --rm wyrit-py311 python -m unittest discover -s tests
```

Run the suite again with encoding warnings enabled.

```sh
docker run --rm wyrit-py311 python -X warn_default_encoding -m unittest discover -s tests
```

The image defaults to Python 3.12 when `PYTHON_VERSION` is omitted. The Docker daemon was unavailable in the development workspace, so the Python 3.11 container run remains unverified.

On Python 3.13.3, both suite runs passed with 227 tests and 42 skips each. The run with encoding warnings enabled reported existing calls that omit an encoding.
