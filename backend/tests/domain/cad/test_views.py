import pytest
from procrastinate.contrib.django.models import ProcrastinateJob

from partstudio.core.errors import Unavailable
from partstudio.domain.cad import views
from partstudio.domain.cad.kicad.scene import NoView, View
from partstudio.domain.cad.models import ModelView
from partstudio.domain.cad.revisions import approved_cad, change_library, new_version
from partstudio.domain.cad.tasks import make_views
from partstudio.domain.cad.uploads import File
from partstudio.domain.cad.views import missing_views
from partstudio.platform.files.store import open_file
from tests import cad_files as kicad
from tests import world


def footprints(*names, **parts):
    return [File(f"{name}.kicad_mod", kicad.footprint(name, **parts)) for name in names]


def with_models(*names):
    models = [File(f"{name}.step", kicad.step(1 + len(name) / 10)) for name in names]
    return [*footprints(*names), *models]


@pytest.fixture
def quick(monkeypatch):
    """The real program needs a second for each view. `test_scene` tries it."""
    monkeypatch.setattr(views, "build_view", lambda text: View(b"glTF", (1.0, 2.0, 3.0)))


def test_a_footprint_with_a_model_gets_a_view(ada, part):
    world.new_cad(ada, part)
    assert ProcrastinateJob.objects.filter(task_name="cad.views", status="todo").count() == 1
    assert make_views() == "1 views made"
    view = ModelView.objects.get()
    with open_file(view.file) as stream:
        assert stream.read(4) == b"glTF"
    assert (view.size, view.problem) == ([1.6, 0.8, 0.45], "")
    assert not missing_views() and make_views() == "0 views made"


def test_only_models_in_the_file_can_be_seen(ada, quick):
    theirs = "${KICAD11_3DMODEL_DIR}/R.3dshapes/R_0603.step"
    files = [*footprints("A", models=[theirs]), *footprints("B")]
    change_library(ada, "New", files)
    assert not missing_views()


def test_a_new_model_gets_a_new_view(ada, ben, part, quick):
    world.cad_for(ada, ben, part)
    make_views()
    drawn = approved_cad(part).footprint
    new_version(ada, drawn, "Better model", [File("better.step", kicad.step(1.5))])
    assert make_views() == "1 views made" and ModelView.objects.count() == 2


def test_one_bad_model_does_not_stop_the_others(ada, monkeypatch):
    change_library(ada, "New", with_models("Bad", "Odd", "Good"))

    def build(text):
        if '"Bad"' in text:
            raise NoView("The 3D model could not be read.")
        if '"Odd"' in text:
            raise ZeroDivisionError
        return View(b"glTF", None)

    monkeypatch.setattr(views, "build_view", build)
    assert make_views() == "1 views made, 2 not possible"
    problems = set(ModelView.objects.values_list("problem", flat=True))
    assert problems == {
        "",
        "The 3D model could not be read.",
        "The 3D view could not be made.",
    }
    assert not missing_views()  # they are not tried again and again


def test_a_model_that_stops_the_worker_is_tried_twice(ada, monkeypatch):
    change_library(ada, "New", with_models("A"))

    def stop(text):
        view = ModelView.objects.get()
        states.append((view.file, view.problem))
        raise SystemExit

    states = []
    monkeypatch.setattr(views, "build_view", stop)
    for _ in range(2):
        with pytest.raises(SystemExit):
            make_views()
    assert states == [(None, ""), (None, "The 3D view could not be made.")]
    assert make_views() == "0 views made"


def test_all_views_are_made_again_when_they_are_drawn_differently(ada, quick, monkeypatch):
    change_library(ada, "New", with_models("A"))
    make_views()
    monkeypatch.setattr(views, "SCENE", 2)
    assert make_views() == "1 views made" and ModelView.objects.get().drawing == 2


def test_the_storage_does_not_answer(ada, quick, monkeypatch):
    change_library(ada, "New", with_models("A"))

    def refuse(stream):
        raise Unavailable("The storage does not answer.")

    monkeypatch.setattr(views, "store", refuse)
    with pytest.raises(Unavailable):
        make_views()
    monkeypatch.undo()
    assert len(missing_views()) == 1
