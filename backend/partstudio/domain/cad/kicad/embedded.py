"""Files inside a file of KiCad. A footprint carries its 3D models this way.

The content is compressed with Zstandard and written as Base64 between two bars.
"""

import base64
import binascii
import hashlib

import zstandard

from partstudio.domain.cad.kicad.sexpr import Node, Unreadable, quote

LINK = "kicad-embed://"
LARGEST = 100 * 1024 * 1024  # so that a small file cannot fill the memory


def files_in(node: Node) -> dict[str, Node]:
    """The embedded files by their names."""
    return {
        file.value("name"): file
        for block in node.all("embedded_files")
        for file in block.all("file")
    }


def checksums(node: Node) -> list[str]:
    """The embedded files, however they are compressed."""
    return [
        f"{name} {hashlib.sha256(content_of(file)).hexdigest()}"
        for name, file in sorted(files_in(node).items())
    ]


def file_text(name: str, content: bytes) -> str:
    """A 3D model as KiCad embeds it."""
    data = base64.b64encode(zstandard.ZstdCompressor(level=15).compress(content)).decode()
    lines = "\n\t\t\t\t".join(data[at : at + 76] for at in range(0, len(data), 76))
    return (
        f"(file\n\t\t\t(name {quote(name)})\n\t\t\t(type model)\n\t\t\t(data |{lines}|)"
        f"\n\t\t\t(checksum {quote(hashlib.sha256(content).hexdigest())})\n\t\t)"
    )


def block(files: list[str]) -> str:
    return "(embedded_files\n\t\t" + "\n\t\t".join(files) + "\n\t)"


def content_of(file: Node) -> bytes:
    try:
        data = base64.b64decode("".join(file.value("data").split()), validate=True)
        if zstandard.frame_content_size(data) > LARGEST:
            raise Unreadable(f"{file.value('name')} is too large.")
        return zstandard.ZstdDecompressor().decompress(data, max_output_size=LARGEST)
    except (binascii.Error, zstandard.ZstdError):
        raise Unreadable(f"{file.value('name')} in this footprint is damaged.") from None
