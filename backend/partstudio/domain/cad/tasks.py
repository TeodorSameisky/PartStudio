from django.conf import settings

from partstudio.domain.cad.git_copy import copy_to_git
from partstudio.domain.cad.packages import build_package
from partstudio.domain.cad.revisions import GIT, PACKAGE, VIEWS
from partstudio.domain.cad.views import make_view, missing_views
from partstudio.platform.jobs.schedule import scheduled


@scheduled(VIEWS, "Make 3D views of footprints", cron="*/30 * * * *")
def make_views() -> str:
    """Every upload also asks for it, so there is usually nothing left to do."""
    made = [make_view(source) for source in missing_views()]
    failed = sum(bool(view.problem) for view in made)
    return f"{len(made) - failed} views made" + (f", {failed} not possible" if failed else "")


# Both are requested by every approval. The runs at night repair what went wrong then.


@scheduled(PACKAGE, "Build the package for KiCad", cron="20 1 * * *")
def make_package() -> str:
    package = build_package()
    if package is None:
        return "Nothing new"
    return (
        f"Version {package.version} with {package.symbols} symbols "
        f"and {package.footprints} footprints"
    )


@scheduled(GIT, "Copy the library to the Git repository", cron="40 1 * * *")
def fill_repository() -> str:
    if not settings.KICAD_GIT_URL:
        return "No repository is set up"
    copied = copy_to_git()
    return (
        f"{len(copied.changes)} changes, commit {copied.commit[:10]}" if copied else "Nothing new"
    )
