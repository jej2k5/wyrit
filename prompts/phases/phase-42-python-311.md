# Phase 42: Works on Python 3.11

`pyproject.toml` says Wyrit supports Python 3.11 and later, but the tests only ever run on 3.13 and 3.14. On 2026-11-30, `wyrit setup` crashed for the operator. uv had installed Wyrit on Python 3.11, and installing the worklet skills failed with:

```
File ".../wyrit/worklet_skills.py", line 9, in skill_text
    return files(__package__).joinpath("skills", name, "SKILL.md").read_text(encoding="utf-8")
TypeError: MultiplexedPath.joinpath() takes 2 positional arguments but 4 were given
```

On Python 3.11, `importlib.resources` paths accept one part per `joinpath` call. Setup had already registered Claude Code and created the config when it stopped. Reinstalling Wyrit on Python 3.13 worked around it.

Fix it, and stop the same kind of break from shipping again:

1. **The crash:** in `src/wyrit/worklet_skills.py`, join one part at a time: `.joinpath("skills").joinpath(name).joinpath("SKILL.md")`. Check every other `importlib.resources` use in `src/` for the same problem.
2. **A guard in the tests:** add a test that parses every file in `src/` and fails on any `joinpath` call with more than one argument.
   - Also check the other Python 3.12+ features Wyrit could slip into: the `type X = ...` statement, generic class syntax `class C[T]`, and `itertools.batched`.
   - Run the suite with `-X warn_default_encoding` off and on, so encoding defaults stay explicit.
   - Keep the guard short and specific. Don't build a general linter.
3. **`wyrit update` keeps the Python it's on.** Today `wyrit update` runs `uv tool install --reinstall <source>`, so uv may pick a different Python, including the 3.11 that broke. Find the Python of the current tool environment and pass it with `--python`, so an update never changes the interpreter. If it can't be found, say so in plain words and continue without it.
4. **A container test on 3.11:** make the Python version in `examples/container/Dockerfile` a build argument (`PYTHON_VERSION`, default `3.12`). The operator can then run the whole suite on 3.11 in Docker. Change nothing else in the image.

Every message is plain words.

Tests (offline):
- `skill_text` reads both skills through a stand-in for a 3.11-style resource path whose `joinpath` takes one argument.
- The guard test fails on a sample file with a multi-argument `joinpath`, and passes on the real `src/`.
- `wyrit update` passes `--python <current interpreter>` to a fake `uv`, and still runs when it can't find the interpreter.
- The Dockerfile has the build argument with default 3.12.
- Every existing test still passes.

Produce the phase handoff, with the operator's commands to build the image on 3.11 and run the suite in it:

```
docker build --build-arg PYTHON_VERSION=3.11 -f examples/container/Dockerfile -t wyrit-py311 .
docker run --rm wyrit-py311 python -m unittest discover -s tests
```

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
