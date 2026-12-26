import json
import struct
import subprocess

import pytest

from partstudio.domain.cad.kicad import scene
from partstudio.domain.cad.kicad.footprints import read_footprint, with_models
from partstudio.domain.cad.kicad.scene import NoView, build_view
from tests.cad_files import footprint, pad, step


def content(uploads, **parts):
    return with_models(read_footprint("R", footprint("R", **parts)), uploads).text


def names(view):
    """The things in a GLB file."""
    size = struct.unpack("<I", view.content[12:16])[0]
    found = json.loads(view.content[20 : 20 + size])
    return {node.get("name") for node in found["nodes"]}


def test_a_model_on_its_board():
    view = build_view(content({"body.step": step()}))
    assert view.content.startswith(b"glTF") and view.size == (1.6, 0.8, 0.45)
    assert {"body.step", "board", "pads"} <= names(view)


def test_a_board_with_holes():
    view = build_view(content({"b.step": step()}, pads=[pad("1", drill=0.6), pad("2", 2)]))
    assert "pads" in names(view)


def test_without_a_model_there_is_no_view():
    theirs = "${KICAD11_3DMODEL_DIR}/R.3dshapes/R_0603.step"
    with pytest.raises(NoView, match="not in the file"):
        build_view(content({}, models=[theirs]))


def test_a_model_that_cannot_be_read():
    with pytest.raises(NoView, match="could not be read"):
        build_view(content({"b.step": b"ISO-10303-21; nothing"}))


def test_the_program_that_reads_models_sees_no_secrets(monkeypatch):
    seen = {}
    monkeypatch.setenv("SECRET_KEY", "secret")

    def note(command, **options):
        seen.update(options["env"])
        return subprocess.CompletedProcess(command, 1)

    monkeypatch.setattr(subprocess, "run", note)
    with pytest.raises(NoView):
        build_view(content({"b.step": step()}))
    assert seen and "SECRET_KEY" not in seen


def test_a_model_that_takes_too_long(monkeypatch):
    monkeypatch.setattr(scene, "SECONDS", 0.001)
    with pytest.raises(NoView, match="too complicated"):
        build_view(content({"b.step": step()}))
