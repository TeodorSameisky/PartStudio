import io

import pytest
from PIL import Image, ImageDraw

from partstudio.core.errors import Denied, Invalid
from partstudio.platform.audit.models import AuditEvent
from partstudio.platform.files import pictures
from partstudio.platform.files.models import Picture, StoredFile
from partstudio.platform.files.pictures import read_avatar, read_picture, store_image
from partstudio.platform.files.store import open_file
from partstudio.platform.identity.pictures import remove_picture, set_picture


def saved(image: Image.Image, kind: str, **options) -> io.BytesIO:
    stream = io.BytesIO()
    image.save(stream, kind, **options)
    stream.seek(0)
    return stream


def drawing(size=(600, 400), kind="JPEG", mode="RGB") -> io.BytesIO:
    return saved(Image.new(mode, size, "teal"), kind)


def opened(content: bytes) -> Image.Image:
    return Image.open(io.BytesIO(content))


def stored(file: StoredFile) -> Image.Image:
    with open_file(file) as stream:
        return opened(stream.read())


@pytest.mark.parametrize(
    ("kind", "mode"),
    [("JPEG", "RGB"), ("JPEG", "CMYK"), ("PNG", "RGBA"), ("PNG", "P"), ("WEBP", "RGB")],
)
def test_a_picture_is_kept_small(kind, mode):
    picture = read_picture(drawing((1600, 800), kind, mode))
    sizes = [(opened(c).format, opened(c).size) for c in (picture.content, picture.thumbnail)]
    assert sizes == [("WEBP", (1200, 600)), ("WEBP", (160, 80))]
    portrait = read_avatar(drawing((600, 400), kind, mode))
    assert opened(portrait.content).size == (256, 256)
    assert opened(portrait.thumbnail).size == (80, 80)


def test_hidden_data_is_removed_and_rotation_applied(db):
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, "Camera"  # rotated by 90°, and the maker
    source = Image.new("RGB", (400, 400), "white")
    source.paste("black", (0, 0, 400, 200))  # black on top, on the right once rotated
    stream = saved(source, "JPEG", exif=exif, icc_profile=b"profile")
    for image in (opened(read_avatar(stream).content), stored(store_image(stream).file)):
        assert not image.getexif() and "icc_profile" not in image.info
        right, left = (image.getpixel((int(image.width * x), 128)) for x in (0.9, 0.1))
        assert right[0] < 40 and left[0] > 215


def test_damaged_camera_data_does_not_matter():
    exif = Image.Exif()
    exif[0x0112], exif[0x0100] = 6, 600  # rotated by 90°, and the width
    content = saved(Image.new("RGB", (600, 400)), "JPEG", exif=exif).getvalue()
    # The width claims to be a text, so it cannot be written again.
    damaged = content.replace(b"\x01\x00\x00\x04", b"\x01\x00\x00\x02")
    assert damaged != content
    assert opened(read_picture(io.BytesIO(damaged)).content).size == (400, 600)


def test_sixteen_bits_of_grey_stay_grey():
    source = Image.new("I;16", (4, 1))
    for x, value in enumerate((0, 20_000, 40_000, 65_535)):
        source.putpixel((x, 0), value)
    source = source.resize((400, 100), Image.Resampling.NEAREST)
    image = opened(read_picture(saved(source, "PNG")).content)
    found = [image.getpixel((50 + 100 * x, 50))[0] for x in range(4)]
    assert found == pytest.approx([0, 78, 156, 255], abs=2)


def test_the_chosen_part_is_cut_out():
    source = Image.new("RGB", (800, 400), "white")
    source.paste("black", (600, 0, 800, 200))  # the upper right corner
    stream = saved(source, "PNG")

    def shown(**position):
        with opened(read_avatar(stream, **position).content) as image:
            return [image.getpixel(spot)[0] < 128 for spot in ((20, 20), (235, 20), (20, 235))]

    assert shown() == [False, False, False]
    assert shown(center=(0.875, 0.25), zoom=2) == [True, True, True]
    assert shown(center=(1, 0), zoom=1) == [False, True, False]  # kept inside the picture


def test_unsuitable_files_are_refused(monkeypatch):
    broken = io.BytesIO(drawing().getvalue()[:300])
    vector = io.BytesIO(b"<svg onload='alert(1)'/>")
    for content in (broken, vector, drawing(kind="GIF")):
        with pytest.raises(Invalid, match="Choose a JPEG, PNG or WebP"):
            read_picture(content)
    monkeypatch.setattr(pictures, "LARGEST_PICTURE", 1000)
    with pytest.raises(Invalid, match="megapixels"):
        read_picture(drawing())
    with pytest.raises(Invalid, match="10 MB"):
        read_picture(io.BytesIO(bytes(10 * 1024 * 1024 + 1)))


# --- Images in which every detail can matter -------------------------------


def lines(size=(900, 500)) -> Image.Image:
    """Thin lines in many colours, as in a layout."""
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    for x in range(0, size[0], 3):
        draw.line((x, 0, size[0] - x, size[1]), fill=(x % 256, 40, 255 - x % 256))
    return image


def test_a_screenshot_keeps_every_pixel(db):
    source = lines()
    image = store_image(saved(source, "PNG"))
    assert (image.width, image.height) == (900, 500)
    assert stored(image.file).convert("RGB").tobytes() == source.tobytes()
    assert stored(image.preview).size == (640, 356)
    photo = store_image(saved(source, "JPEG", quality=95))
    assert stored(photo.file).convert("RGB").tobytes() != source.tobytes()


def test_a_small_image_is_its_own_preview(db):
    image = store_image(drawing((640, 200), "PNG"))
    assert image.preview == image.file and StoredFile.objects.count() == 1
    assert store_image(drawing((640, 200), "PNG")) == image  # and is never kept twice


def test_very_large_images_are_made_smaller(db, monkeypatch):
    strip = store_image(drawing((20_000, 10), "PNG"))
    assert (strip.width, strip.height) == stored(strip.file).size == (16_000, 8)
    monkeypatch.setattr(pictures, "IMAGE_PIXELS", 60_000)
    image = store_image(drawing((600, 400)))
    assert (image.width, image.height) == stored(image.file).size == (300, 200)
    with pytest.raises(Invalid, match="30 MB"):
        store_image(io.BytesIO(bytes(30 * 1024 * 1024 + 1)))
    with pytest.raises(Invalid, match="Choose a JPEG, PNG or WebP"):
        store_image(drawing(kind="GIF"))


def test_people_choose_only_their_own_picture(ada, boss, nobody):
    user = set_picture(ada, drawing())
    first = user.picture
    user = set_picture(user, drawing())
    assert user.picture != first and Picture.objects.count() == 1  # the old one is gone for good
    with pytest.raises(Denied):
        remove_picture(nobody, user)
    assert remove_picture(boss, user).picture is None  # may manage users
    assert not Picture.objects.exists()
    told = AuditEvent.objects.filter(entity_type="user").order_by("at")
    assert [(event.action, event.actor_label) for event in told] == [
        *(("user.picture_set", "ada"), ("user.picture_set", "ada")),
        ("user.picture_removed", "boss"),
    ]
