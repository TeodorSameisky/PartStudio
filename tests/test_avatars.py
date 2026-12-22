import io

import pytest
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from accounts import avatars
from accounts.models import UserAvatar
from accounts.templatetags.people import avatar, initials, person
from audit.models import AuditEvent
from files import pictures


def picture(size=(600, 400), kind="JPEG", mode="RGB", **options):
    stream = io.BytesIO()
    Image.new(mode, size, "teal").save(stream, kind, **options)
    return SimpleUploadedFile("me", stream.getvalue())


@pytest.fixture
def ada(make_user):
    return make_user("ada", first_name="Ada", last_name="Example")


def upload(client, content):
    return client.post(reverse("avatar_set"), {"picture": content}, follow=True)


def test_initials():
    assert initials("Ada Example") == "AE"
    assert initials("Ada van der Berg") == "AB"
    assert initials("rescue") == "RE" and initials("x") == "X"


def test_the_name_is_a_label_not_text(ada):
    html = person(ada)
    assert 'aria-label="Ada Example"' in html and 'data-name="Ada Example"' in html
    assert ">Ada Example<" not in html
    assert 'aria-label="System"' in person(None, "System")


def test_names_cannot_inject_html(make_user):
    user = make_user("eve", first_name="<b>", last_name="<i>")
    assert "<b>" not in person(user) and "&lt;&lt;" in avatar(user)


@pytest.mark.parametrize(
    ("kind", "mode"),
    [("JPEG", "RGB"), ("JPEG", "CMYK"), ("PNG", "RGBA"), ("PNG", "P"), ("WEBP", "RGB")],
)
def test_a_picture_becomes_a_small_square(client, ada, kind, mode):
    client.force_login(ada)
    assert (
        "Your picture was saved" in upload(client, picture(kind=kind, mode=mode)).content.decode()
    )
    ada.refresh_from_db()
    address = reverse("avatar", args=[ada.pk, ada.avatar_key])
    assert address in client.get(reverse("account")).content.decode()
    response = client.get(address)
    assert response["Content-Type"] == "image/webp" and "private" in response["Cache-Control"]
    with Image.open(io.BytesIO(response.content)) as image:
        assert (image.format, image.size) == ("WEBP", (256, 256))


def test_hidden_data_is_removed_and_rotation_applied(ada):
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Camera"  # rotated by 90°, and the maker
    source = Image.new("RGB", (400, 400), "white")
    source.paste("black", (0, 0, 400, 200))  # black on top, on the right once rotated
    stream = io.BytesIO()
    source.save(stream, "JPEG", exif=exif, icc_profile=b"profile")
    avatars.set_avatar(ada, SimpleUploadedFile("me.jpg", stream.getvalue()))
    with Image.open(io.BytesIO(UserAvatar.objects.get().content)) as image:
        assert not image.getexif() and "icc_profile" not in image.info
        assert image.getpixel((230, 128))[0] < 40 and image.getpixel((25, 128))[0] > 215


def test_the_chosen_part_is_cut_out(client, ada):
    source = Image.new("RGB", (800, 400), "white")
    source.paste("black", (600, 0, 800, 200))  # the upper right corner
    stream = io.BytesIO()
    source.save(stream, "PNG")
    client.force_login(ada)

    def shown(**position):
        content = SimpleUploadedFile("me.png", stream.getvalue())
        page = client.post(reverse("avatar_set"), {"picture": content, **position}, follow=True)
        with Image.open(io.BytesIO(UserAvatar.objects.get().content)) as image:
            colours = [image.getpixel(spot)[0] < 128 for spot in ((20, 20), (235, 20), (20, 235))]
        return colours, page.content.decode()

    assert shown()[0] == [False, False, False]
    assert shown(x="0.875", y="0.25", zoom="2")[0] == [True, True, True]
    assert shown(x="1", y="0", zoom="1")[0] == [False, True, False]  # kept inside the picture
    for wrong in ({"x": "nan"}, {"zoom": "0"}, {"zoom": "1000"}, {"y": "-3"}):
        assert "Your picture was saved" not in shown(**wrong)[1]


def test_unsuitable_files_are_refused(client, ada, monkeypatch):
    client.force_login(ada)
    broken = SimpleUploadedFile("me.jpg", picture().read()[:300])
    drawing = SimpleUploadedFile("me.svg", b"<svg onload='alert(1)'/>")
    for content in (broken, drawing, picture(kind="GIF")):
        assert "Choose a JPEG, PNG or WebP" in upload(client, content).content.decode()
    monkeypatch.setattr(pictures, "LARGEST_PICTURE", 1000)
    assert "megapixels" in upload(client, picture()).content.decode()
    monkeypatch.setattr(pictures, "LARGEST_UPLOAD", 10)
    assert "10 MB" in upload(client, picture()).content.decode()
    assert (
        "Choose a picture first" in client.post(reverse("avatar_set"), follow=True).content.decode()
    )
    assert not UserAvatar.objects.exists() and not AuditEvent.objects.exists()


def test_removing_deletes_the_picture(client, ada, manager, make_user):
    user = avatars.set_avatar(ada, picture())
    avatars.set_avatar(user, picture())  # the same picture again changes nothing
    address = reverse("avatar", args=[ada.pk, user.avatar_key])
    with pytest.raises(PermissionDenied):
        avatars.remove_avatar(make_user("eve"), user)
    client.force_login(manager)
    client.post(reverse("avatar_remove", args=[ada.pk]))
    assert client.get(address).status_code == 404 and not UserAvatar.objects.exists()
    told = [(event.action, event.actor_label) for event in AuditEvent.objects.all()]
    assert told == [("user.avatar_removed", "manager"), ("user.avatar_set", "Ada Example")]


def test_pictures_need_a_sign_in(client, ada):
    user = avatars.set_avatar(ada, picture())
    assert client.get(reverse("avatar", args=[ada.pk, user.avatar_key])).status_code == 302


def test_the_log_reads_people_once(client, make_user, django_assert_max_num_queries):
    reader = make_user("reader", "audit.view")
    for number in range(12):
        avatars.set_avatar(make_user(f"person{number}"), picture())
    client.force_login(reader)
    with django_assert_max_num_queries(14):
        page = client.get(reverse("audit_log")).content.decode()
    assert page.split("<main")[1].count('<img class="avatar"') == 12
