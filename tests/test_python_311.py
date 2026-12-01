import ast
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.wyrit.worklet_skills import skill_text


ROOT = Path(__file__).resolve().parents[1]


def check_python_311(path):
    tree = ast.parse(path.read_bytes(), filename=str(path), feature_version=(3, 11))
    modules = {"itertools"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.asname or alias.name for alias in node.names if alias.name == "itertools")

    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "joinpath" and len(node.args) + len(node.keywords) > 1):
            raise ValueError(f"{path}:{node.lineno}: Pass one part per joinpath call.")
        if (isinstance(node, ast.ImportFrom) and node.module == "itertools"
                and any(alias.name == "batched" for alias in node.names)
                or isinstance(node, ast.Attribute) and node.attr == "batched"
                and isinstance(node.value, ast.Name) and node.value.id in modules):
            raise ValueError(f"{path}:{node.lineno}: itertools.batched needs Python 3.12.")


class SinglePartResource:
    def __init__(self, path):
        self.path = path

    def joinpath(self, part):
        return SinglePartResource(self.path / part)

    def read_text(self, *, encoding):
        return self.path.read_text(encoding=encoding)


class Python311Tests(unittest.TestCase):
    def test_skills_with_single_part_resource_paths(self):
        package = ROOT / "src" / "wyrit"
        with patch("src.wyrit.worklet_skills.files", return_value=SinglePartResource(package)):
            for name in ("record-a-worklet", "make-a-worklet", "use-wyrit"):
                with self.subTest(name=name):
                    expected = (package / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
                    self.assertEqual(skill_text(name), expected)

    def test_source_supports_python_311(self):
        for path in sorted((ROOT / "src").rglob("*.py")):
            with self.subTest(path=path.relative_to(ROOT)):
                check_python_311(path)

    def test_guard_rejects_incompatible_examples(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sample.py"
            for source, error in (
                ('resources.joinpath("skills", "SKILL.md")', ValueError),
                ("type Alias = int", SyntaxError),
                ("class Example[T]: pass", SyntaxError),
                ("from itertools import batched as batch", ValueError),
                ("import itertools as it\nit.batched(items, 2)", ValueError),
            ):
                with self.subTest(source=source):
                    path.write_text(source, encoding="utf-8")
                    with self.assertRaises(error):
                        check_python_311(path)

    def test_container_defaults_to_python_312(self):
        lines = (ROOT / "examples" / "container" / "Dockerfile").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "ARG PYTHON_VERSION=3.12")
        self.assertIn("FROM python:${PYTHON_VERSION}-slim-bookworm", lines)
