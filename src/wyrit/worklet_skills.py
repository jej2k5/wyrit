"""Read the packaged worklet skills."""

from importlib.resources import files

SKILLS = ("record-a-worklet", "make-a-worklet", "use-wyrit")


def skill_text(name):
    return files(__package__).joinpath("skills").joinpath(name).joinpath("SKILL.md").read_text(encoding="utf-8")
