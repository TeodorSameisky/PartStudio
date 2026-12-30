"""What Coolify runs, with the settings of a real server: the image and the storage.

    uv run python -m tests.image        (CONTAINER_TOOL=podman if there is no Docker)

Shows what the other tests cannot: that the image is complete, that all its services start, that
the storage makes its bucket and its key, and that files, the worker, the library for KiCad,
security keys and the rules for https work when DEBUG is off.
"""

import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import requests

from tests.software_key import SoftwareKey

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[2]
COMPOSE = [
    *(os.environ.get("CONTAINER_TOOL", "docker"), "compose", "--project-name", "partstudio-image"),
    *("--project-directory", str(PROJECT), "--env-file", str(HERE / "server.env")),
]
FILES = [PROJECT / "compose.yaml", PROJECT / "compose.storage.yaml", HERE / "compose.yaml"]
ADDRESS = "https://partstudio.example.com"
PASSWORD = "only-for-the-test-of-the-image"
NEW_REPOSITORY = """
import subprocess
from django.conf import settings
from partstudio.domain.cad.git_copy import copy_to_git
subprocess.run(["git", "init", "--bare", "--quiet", "/tmp/library.git"], check=True)
settings.KICAD_GIT_URL = "file:///tmp/library.git"
print(len(copy_to_git().changes), "files in the repository")
assert copy_to_git() is None
"""


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        for number, file in enumerate(FILES):
            # Only Coolify knows this word. Docker Compose refuses a file that contains it.
            text = file.read_text("utf-8").replace("    exclude_from_hc: true\n", "")
            copy = Path(folder, f"{number}.yaml")
            copy.write_text(text, "utf-8")
            COMPOSE.extend(("--file", str(copy)))
        check_everything()


def check_everything() -> None:
    try:
        compose("up", "--build", "--wait", "web", "worker")
        for _ in range(2):  # Coolify runs it again with every deployment
            compose("run", "--rm", "-T", "setup")
        manage("check_storage")
        manage("load_example", "--password", PASSWORD)
        manage("verify_files")
        server = Server()
        check_https(server)
        check_app(server)
        check_worker(server)
        check_kicad(server)
        check_security_key(server)
        print("The image works.")
    except Exception:
        compose("logs", "--tail", "60")
        raise
    finally:
        compose("down", "--volumes", "--timeout", "5")


def compose(*arguments: str) -> None:
    subprocess.run([*COMPOSE, *arguments], check=True, stdin=subprocess.DEVNULL)  # noqa: S603


def manage(*arguments: str) -> None:
    compose("exec", "-T", "web", "python", "manage.py", *arguments)


class Server(requests.Session):
    """A browser that reaches the container through a proxy, which ends https."""

    def __init__(self) -> None:
        super().__init__()
        self.headers["Host"] = "partstudio.example.com"
        self.headers["Origin"] = ADDRESS
        self.headers["X-Forwarded-Proto"] = "https"

    def request(self, method, url, headers=None, **options):  # type: ignore[no-untyped-def]
        # The library keeps cookies for https back, because it only sees plain http here.
        cookies = "; ".join(f"{cookie.name}={cookie.value}" for cookie in self.cookies)
        headers = {"Cookie": cookies, **(headers or {})}
        options = {**options, "timeout": 10, "allow_redirects": False}
        return super().request(method, f"http://127.0.0.1:8766{url}", headers=headers, **options)

    def send_form(self, url: str, **fields: str) -> requests.Response:
        token = re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', self.get(url).text)
        assert token
        return self.post(url, data={**fields, "csrfmiddlewaretoken": token[1]})


def check_https(server: Server) -> None:
    plain = server.get("/parts", headers={"X-Forwarded-Proto": "http"})
    assert plain.headers["Location"] == f"{ADDRESS}/parts"
    page = server.get("/accounts/login/")
    assert "max-age=31536000" in page.headers["Strict-Transport-Security"]
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert server.get("/readyz", headers={"Host": "10.0.0.1", "X-Forwarded-Proto": ""}).ok

    signed_in = server.send_form("/accounts/login/", login="admin", password=PASSWORD)
    assert signed_in.headers["Location"] == "/"
    assert all(cookie.secure for cookie in server.cookies)


def check_app(server: Server) -> None:
    for page in ("/", "/kicad/panel", "/kicad/panel/parts"):
        files = re.findall(r'"(/static/app/[^"]+)"', server.get(page).text)
        assert any(file.endswith(".js") for file in files), page
        assert any(file.endswith(".css") for file in files), page
        for file in files:
            answer = server.get(file)
            assert answer.headers["Cache-Control"] == "max-age=315360000, public, immutable", file
            assert answer.headers["Content-Encoding"] == "gzip" or file.endswith(".svg"), file
    session = server.get("/api/v1/session").json()
    assert session["person"]["name"] == "admin"
    assert session["commit"] == "0123456789abcdef0123456789abcdef01234567"


def check_worker(server: Server) -> None:
    headers = {"X-CSRFToken": server.cookies["csrftoken"]}
    assert server.post("/api/v1/jobs/files.check/run", headers=headers).json()["requested"]
    result_of(server, "files.check")


def result_of(server: Server, name: str) -> str:
    """What the worker says about a job. It has a minute for it."""
    for _ in range(60):
        found = server.get("/api/v1/jobs").json()
        [job] = [job for job in found["jobs"] if job["name"] == name]
        if job["last"]:
            assert found["worker_running"] and not job["last"]["failed"], job
            return job["last"]["message"]
        time.sleep(1)
    raise AssertionError(f"The worker did not do {name}.")


def check_kicad(server: Server) -> None:
    """The example has symbols and footprints with 3D models, so there is work for each part."""
    views = result_of(server, "cad.views")
    assert re.fullmatch("[1-9][0-9]* views made", views), views
    assert "symbols" in result_of(server, "cad.package")
    provider = server.get("/.well-known/kicad-remote-provider").json()
    assert provider["panel_url"] == f"{ADDRESS}/kicad/panel"
    assert "allow_insecure_localhost" not in provider
    manage("shell", "--command", NEW_REPOSITORY)


def check_security_key(server: Server) -> None:
    keys, second_step = "/api/v1/session/security-keys", "/accounts/login/key/"
    headers = {"X-CSRFToken": server.cookies["csrftoken"]}
    options = server.post(f"{keys}/options", json={"password": PASSWORD}, headers=headers).json()
    key = SoftwareKey()
    new = {"name": "Key", "credential": key.register(options, origin=ADDRESS)}
    assert server.post(keys, json=new, headers=headers).status_code == 201

    other = Server()
    answer = other.send_form("/accounts/login/", login="admin", password=PASSWORD)
    assert answer.headers["Location"] == second_step and not other.get("/api/v1/session").ok
    page = other.get(second_step).text
    script = re.search(r'src="(/static/web/security-key\.\w+\.js)"', page)
    asked = re.search(r'<script id="options" type="application/json">(.+?)</script>', page)
    assert script and other.get(script[1]).ok and asked
    [token] = re.findall(r'value="(\w+)"', page.split('id="cancel"')[0])
    credential = json.dumps(key.sign_in(json.loads(asked[1]), origin=ADDRESS))
    form = {"credential": credential, "csrfmiddlewaretoken": token}
    assert other.post(second_step, data=form).headers["Location"] == "/"
    assert other.get("/api/v1/session").ok

    manage("remove_security_keys", "admin")
    answer = Server().send_form("/accounts/login/", login="admin", password=PASSWORD)
    assert answer.headers["Location"] == "/"


if __name__ == "__main__":
    main()
