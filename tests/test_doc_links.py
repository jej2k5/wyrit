"""Check local Markdown links and headings in the checkout."""

import json
from pathlib import Path
import re
import tomllib
import unittest
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
GIFS = {"media/console-tour.gif", "media/worklet-review.gif", "media/recording.gif"}
LINK = re.compile(r"!?\[[^\]\n]+\]\((?:<([^>]+)>|([^\s)]+))(?:\s+\"[^\"]*\")?\)")
FENCE = re.compile(r"^```[^\n]*\n.*?^```[^\n]*$", re.MULTILINE | re.DOTALL)


def headings(text):
    anchors = set()
    for title in re.findall(r"^#{1,6}\s+(.+?)\s*#*$", FENCE.sub("", text), re.MULTILINE):
        base = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
        slug = base
        number = 0
        while slug in anchors:
            number += 1
            slug = f"{base}-{number}"
        anchors.add(slug)
    return anchors


def archived_target(path, target):
    # These archived files refer to source checkouts and evidence outside this phase.
    if path.name == "cloudflare-code-mode-rea.md":
        return target.startswith(("../agents/", "../mcp/")) or target in {
            "evidence/rea-bundle.json", "evidence/runtime-all.json",
            "evidence/runtime-rea-evidence.json", "evidence/probe-package-lock.json",
            "evidence/manifest.json", "probes/host.ts", "probes/run.mjs",
        }
    return path.name == "HANDOFF_PHASE_16.md" and target == "../examples/recipes/ticket-count-and-sum.json"


class DocumentationLinksTests(unittest.TestCase):
    def test_unreleased_notes_and_versions(self):
        notes = (ROOT / "CHANGELOG.md").read_text()
        project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
        package = json.loads((ROOT / "package.json").read_text())
        self.assertEqual(project["version"], package["version"])
        headings = re.findall(r"^## (.+)$", notes, re.MULTILINE)
        self.assertIn("0.1.0", headings)
        for older in headings[1:]:
            self.assertRegex(older, r"^\d+\.\d+\.\d+")
        newest = re.fullmatch(r"(\d+\.\d+\.\d+) \((unreleased|\d{4}-\d{2}-\d{2})\)", headings[0])
        self.assertIsNotNone(newest, "the newest entry is '<version> (unreleased)' or '<version> (YYYY-MM-DD)'")
        self.assertEqual(newest.group(1), project["version"])

    def test_relative_links_and_headings(self):
        for page in [ROOT / "README.md", *(ROOT / "docs").rglob("*.md")]:
            for match in LINK.finditer(FENCE.sub("", page.read_text())):
                url = urlsplit(match[1] or match[2])
                if url.scheme or url.netloc:
                    continue
                target = unquote(url.path)
                if archived_target(page, target):
                    continue
                if page.name == "CONSOLE.md" and target in GIFS and match[0].startswith("!["):
                    continue
                file = page.parent / target if target else page
                with self.subTest(page=page.relative_to(ROOT), target=match[0]):
                    self.assertTrue(file.is_file(), f"Missing file {target}")
                    if url.fragment:
                        self.assertIn(unquote(url.fragment), headings(file.read_text()))
