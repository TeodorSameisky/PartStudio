from django.urls import path

from partstudio.interfaces.eda.kicad import library, packages, panel

urlpatterns = [
    path("library/v1/", library.start, name="kicad-library"),
    path("library/v1/categories.json", library.categories, name="kicad-categories"),
    path(
        "library/v1/parts/category/<str:category>.json",
        library.parts_of_category,
        name="kicad-category",
    ),
    path("library/v1/parts/<uuid:part_id>.json", library.part, name="kicad-part"),
    path("<str:key>/PartStudio.kicad_httplib", library.settings_file, name="kicad-settings"),
    path("<str:key>/repository.json", packages.repository, name="kicad-repository"),
    path("<str:key>/packages-<str:version>.json", packages.package_list, name="kicad-packages"),
    path("<str:key>/PartStudio-<str:version>.zip", packages.download, name="kicad-package"),
]

# For the panel “Remote Symbols”. KiCad signs in there, and has no key.
sign_in = [
    path(".well-known/kicad-remote-provider", panel.provider, name="kicad-provider"),
    path("kicad/panel/start", panel.start, name="kicad-panel-start"),
    path("kicad/panel/start/<str:code>", panel.enter, name="kicad-panel-enter"),
]
