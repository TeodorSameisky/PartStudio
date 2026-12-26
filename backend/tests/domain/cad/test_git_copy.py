"""The copy in a Git repository, here in a folder of the test."""

import os
import subprocess

import pytest

from partstudio.domain.cad.git_copy import GitFailed, copy_to_git
from tests import world

SYMBOL = "symbols/PartStudio.kicad_symdir/R.kicad_sym"
FOOTPRINT = "footprints/PartStudio.pretty/R_0603.kicad_mod"


class Repository:
    def __init__(self, folder):
        self.folder = folder
        self.git("init", "--quiet", "--bare", "--initial-branch=main", ".")
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")

    def git(self, *arguments, given=None):
        done = subprocess.run(  # noqa: S603
            ["git", *arguments],  # noqa: S607
            cwd=self.folder,
            input=given,
            capture_output=True,
            check=True,
            env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull},
        )
        return done.stdout.decode()

    @property
    def files(self):
        return self.git("ls-tree", "-r", "--name-only", "main").split()

    def read(self, path):
        return self.git("show", f"main:{path}")

    @property
    def messages(self):
        """The newest first."""
        found = self.git("log", "-z", "--format=%B", "main").split("\0")
        return [message.strip() for message in found if message]

    def write(self, path, text):
        """What somebody else pushes."""
        given = (
            "commit refs/heads/main\ncommitter Somebody <x> 1766000000 +0000\ndata 4\nMine\n"
            f"from refs/heads/main^0\nM 100644 inline {path}\ndata {len(text)}\n{text}\n"
        )
        self.git("fast-import", "--quiet", given=given.encode())


@pytest.fixture
def repository(settings, tmp_path):
    folder = tmp_path / "library.git"
    folder.mkdir()
    settings.KICAD_GIT_URL = folder.as_uri()
    return Repository(folder)


@pytest.fixture
def library(ada, ben, part):
    world.cad_for(ada, ben, part)


def test_the_first_copy(repository, library, settings):
    copied = copy_to_git()
    assert copied.changes == ["Add the description", "Add symbol R", "Add footprint R_0603"]
    assert repository.files == ["README.md", FOOTPRINT, SYMBOL]
    assert repository.git("rev-parse", "main").strip() == copied.commit
    assert repository.read(SYMBOL).startswith("(kicad_symbol_lib")
    assert settings.BASE_URL in repository.read("README.md")
    [message] = repository.messages
    assert message.startswith("3 changes of the library\n\n- Add the description\n")


def test_nothing_new_means_no_commit(repository, library):
    copy_to_git()
    assert copy_to_git() is None
    assert len(repository.messages) == 1


def test_a_commit_only_has_what_changed(ada, ben, repository, library):
    first = copy_to_git()
    world.approve_it(ada, ben, world.next_footprint(ada))
    second = copy_to_git()
    assert second.changes == ["Change footprint R_0603"]
    assert repository.messages[0] == "Change footprint R_0603"
    assert repository.git("rev-parse", "main^").strip() == first.commit
    assert repository.git("diff", "--name-only", "main^", "main").split() == [FOOTPRINT]


def test_no_names_of_people(ada, repository, library):
    copy_to_git()
    names = repository.git("log", "--format=%an, %ae, %cn, %ce", "main").strip().split(", ")
    assert names == ["PartStudio", "noreply@partstudio.invalid"] * 2


def test_what_others_change_is_put_right(repository, library):
    copy_to_git()
    repository.write("notes/setup.md", "For the team")
    repository.write(FOOTPRINT, "broken")
    repository.write("footprints/PartStudio.pretty/Mine.kicad_mod", "mine")
    copied = copy_to_git()
    assert copied.changes == [
        "Change footprint R_0603",
        "Remove footprints/PartStudio.pretty/Mine.kicad_mod",
    ]
    assert repository.files == ["README.md", FOOTPRINT, "notes/setup.md", SYMBOL]


def test_another_branch(repository, library, settings):
    settings.KICAD_GIT_BRANCH = "kicad/library"
    copy_to_git()
    assert "kicad/library" in repository.git("branch", "--list")


def test_a_failure_does_not_show_the_token(library, settings, tmp_path):
    settings.KICAD_GIT_URL = (tmp_path / "missing.git").as_uri()
    settings.KICAD_GIT_TOKEN = "secret-token"
    with pytest.raises(GitFailed, match="git ls-remote: ") as failure:
        copy_to_git()
    assert "secret-token" not in str(failure.value)


def test_the_token_is_not_in_a_command(repository, library, settings, monkeypatch):
    settings.KICAD_GIT_TOKEN = "secret-token"
    settings.KICAD_GIT_USER = "robot"
    commands, run = [], subprocess.run

    def watched(command, **options):
        commands.append((command, options["env"]))
        return run(command, **options)

    monkeypatch.setattr(subprocess, "run", watched)
    copy_to_git()
    monkeypatch.undo()
    assert len(commands) > 5
    for command, environment in commands:
        assert "c2VjcmV0" not in str(command) and "secret-token" not in str(command)
        assert "Authorization: Basic cm9ib3Q6c2VjcmV0LXRva2Vu" in environment.values()
        assert "SECRET_KEY" not in environment and "DATABASE_URL" not in environment
