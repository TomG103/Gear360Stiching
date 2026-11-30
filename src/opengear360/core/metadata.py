"""360° metadata handling for JPEG (EXIF + GPano XMP), PNG (iTXt XMP), and MP4 (GSpherical)."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import struct
import tempfile
import zlib
import piexif

from opengear360 import APP_NAME, __version__

logger = logging.getLogger(__name__)

_XMP_HEADER = b"http://ns.adobe.com/xap/1.0/\x00"
_GSPHERICAL_UUID = bytes.fromhex("ffcc8263f8554a938814587a02521fdd")

_GPANO_XMP_TEMPLATE = """<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 5.1.0-jc003">
  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
    <rdf:Description rdf:about=""
        xmlns:GPano="http://ns.google.com/photos/1.0/panorama/"
        GPano:UsePanoramaViewer="True"
        GPano:ProjectionType="equirectangular"
        GPano:CroppedAreaImageWidthPixels="{width}"
        GPano:CroppedAreaImageHeightPixels="{height}"
        GPano:FullPanoWidthPixels="{width}"
        GPano:FullPanoHeightPixels="{height}"
        GPano:CroppedAreaLeftPixels="0"
        GPano:CroppedAreaTopPixels="0"
        GPano:StitchingSoftware="{software}">
    </rdf:Description>
  </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""

_MP4_SPHERICAL_XML = f"""<rdf:SphericalVideo
xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
xmlns:GSpherical="http://ns.google.com/videos/1.0/spherical/">
  <GSpherical:Spherical>true</GSpherical:Spherical>
  <GSpherical:Stitched>true</GSpherical:Stitched>
  <GSpherical:StitchingSoftware>{APP_NAME} {__version__}</GSpherical:StitchingSoftware>
  <GSpherical:ProjectionType>equirectangular</GSpherical:ProjectionType>
</rdf:SphericalVideo>""".encode("utf-8")


def build_gpano_xmp_bytes(width: int, height: int) -> bytes:
    """Build UTF-8 GPano XMP packet bytes for equirectangular photos."""
    return _GPANO_XMP_TEMPLATE.format(
        width=int(width),
        height=int(height),
        software=f"{APP_NAME} {__version__}",
    ).encode("utf-8")


def _atomic_write_bytes(target: Path, payload: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".meta_", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def copy_and_update_exif(src_path: Path, dst_path: Path, width: int, height: int) -> bool:
    """Copy EXIF from source JPEG to destination JPEG with sanitized orientation and size."""
    if src_path.suffix.lower() not in {".jpg", ".jpeg"} or dst_path.suffix.lower() not in {".jpg", ".jpeg"}:
        return False
    try:
        exif_dict = piexif.load(str(src_path))
    except Exception as exc:
        logger.debug("No readable EXIF in %s: %s", src_path.name, exc)
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}

    # Drop stale un-stitched thumbnail and reset orientation (already upright)
    exif_dict["thumbnail"] = None
    exif_dict["1st"] = {}
    exif_dict.setdefault("0th", {})
    exif_dict.setdefault("Exif", {})
    exif_dict["0th"][piexif.ImageIFD.Orientation] = 1
    exif_dict["0th"][piexif.ImageIFD.Software] = f"{APP_NAME} {__version__}".encode("utf-8")
    exif_dict["0th"][piexif.ImageIFD.ImageWidth] = int(width)
    exif_dict["0th"][piexif.ImageIFD.ImageLength] = int(height)
    exif_dict["Exif"][piexif.ExifIFD.PixelXDimension] = int(width)
    exif_dict["Exif"][piexif.ExifIFD.PixelYDimension] = int(height)

    try:
        exif_bytes = piexif.dump(exif_dict)
    except Exception:
        # Fallback if a corrupt maker note/tag blocks piexif.dump
        minimal = {
            "0th": {
                piexif.ImageIFD.Orientation: 1,
                piexif.ImageIFD.Software: f"{APP_NAME} {__version__}".encode("utf-8"),
            },
            "Exif": {
                piexif.ExifIFD.PixelXDimension: int(width),
                piexif.ExifIFD.PixelYDimension: int(height),
            },
            "GPS": exif_dict.get("GPS", {}),
        }
        exif_bytes = piexif.dump(minimal)

    try:
        piexif.insert(exif_bytes, str(dst_path))
        return True
    except Exception as exc:
        logger.warning("Failed to insert EXIF into %s: %s", dst_path.name, exc)
        return False


def inject_jpeg_xmp(jpeg_path: Path, width: int, height: int) -> bool:
    """Safely parse JPEG segments, strip stale XMP APP1, and insert GPano XMP APP1."""
    data = jpeg_path.read_bytes()
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        logger.warning("Invalid JPEG header in %s", jpeg_path.name)
        return False

    xmp_payload = _XMP_HEADER + build_gpano_xmp_bytes(width, height)
    xmp_segment = b"\xff\xe1" + struct.pack(">H", len(xmp_payload) + 2) + xmp_payload

    segments: list[tuple[int, bytes]] = []
    pos = 2
    sos_index = -1
    length = len(data)

    while pos < length:
        if data[pos] != 0xFF:
            logger.warning("Malformed JPEG marker stream in %s", jpeg_path.name)
            return False
        while pos < length and data[pos] == 0xFF:
            pos += 1
        if pos >= length:
            break
        marker = data[pos]
        pos += 1

        # SOS (0xDA) or EOI (0xD9): remaining stream goes verbatim
        if marker == 0xDA or marker == 0xD9:
            sos_index = pos - 2
            break
        # Standalone markers (RST0-RST7, TEM, SOI)
        if marker == 0x00 or marker == 0x01 or (0xD0 <= marker <= 0xD7):
            segments.append((marker, b""))
            continue

        if pos + 2 > length:
            return False
        seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > length:
            return False
        seg_body = data[pos + 2 : pos + seg_len]
        pos += seg_len

        # Strip existing XMP APP1 segment so we never leave duplicates
        if marker == 0xE1 and seg_body.startswith(_XMP_HEADER):
            continue
        segments.append((marker, seg_body))

    if sos_index == -1:
        logger.warning("Could not locate SOS marker in %s", jpeg_path.name)
        return False

    # Insert XMP right after APP0/APP1 (EXIF) segments
    insert_at = 0
    for idx, (marker, _) in enumerate(segments):
        if marker in (0xE0, 0xE1):
            insert_at = idx + 1
        else:
            break

    out_chunks = [b"\xff\xd8"]
    for idx, (marker, body) in enumerate(segments):
        if idx == insert_at:
            out_chunks.append(xmp_segment)
        if marker == 0x01 or (0xD0 <= marker <= 0xD7):
            out_chunks.append(bytes([0xFF, marker]))
        else:
            out_chunks.append(bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body)
    if insert_at == len(segments):
        out_chunks.append(xmp_segment)

    out_chunks.append(data[sos_index:])
    _atomic_write_bytes(jpeg_path, b"".join(out_chunks))
    return True


def inject_png_xmp(png_path: Path, width: int, height: int) -> bool:
    """Inject GPano XMP metadata into a PNG file as an iTXt chunk."""
    data = png_path.read_bytes()
    png_sig = b"\x89PNG\r\n\x1a\n"
    if len(data) < 8 or not data.startswith(png_sig):
        logger.warning("Invalid PNG header in %s", png_path.name)
        return False

    xmp_bytes = build_gpano_xmp_bytes(width, height)
    # iTXt layout: keyword\0 compression_flag(0) compression_method(0) lang\0 translated_kw\0 text
    itxt_body = b"XML:com.adobe.xmp\x00\x00\x00\x00\x00" + xmp_bytes
    itxt_type = b"iTXt"
    itxt_crc = zlib.crc32(itxt_type + itxt_body) & 0xFFFFFFFF
    itxt_chunk = struct.pack(">I", len(itxt_body)) + itxt_type + itxt_body + struct.pack(">I", itxt_crc)

    out_chunks = [png_sig]
    pos = 8
    inserted = False
    while pos + 12 <= len(data):
        chunk_len = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        chunk_end = pos + 12 + chunk_len
        if chunk_end > len(data):
            return False
        chunk_body = data[pos + 8 : pos + 8 + chunk_len]
        pos = chunk_end

        # Strip existing XMP iTXt chunk to prevent duplicates
        if chunk_type == b"iTXt" and chunk_body.startswith(b"XML:com.adobe.xmp\x00"):
            continue

        out_chunks.append(struct.pack(">I", chunk_len) + chunk_type + chunk_body + data[chunk_end - 4 : chunk_end])
        if chunk_type == b"IHDR" and not inserted:
            out_chunks.append(itxt_chunk)
            inserted = True

    if not inserted:
        return False
    _atomic_write_bytes(png_path, b"".join(out_chunks))
    return True


def process_image_metadata(src_path: str | Path, dst_path: str | Path, width: int, height: int) -> bool:
    """Copy EXIF (for JPEG) and inject GPano 360 XMP metadata into JPEG or PNG output."""
    src = Path(src_path)
    dst = Path(dst_path)
    ext = dst.suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        copy_and_update_exif(src, dst, width, height)
        return inject_jpeg_xmp(dst, width, height)
    if ext == ".png":
        return inject_png_xmp(dst, width, height)
    return False


# ---------------------------------------------------------------------------
# MP4 Spatial Media V1 (GSpherical) Box Injector
# ---------------------------------------------------------------------------

def _iter_boxes(buf: bytearray, start: int, end: int):
    """Yield (offset, size, box_type, header_size) for ISOBMFF boxes in [start, end)."""
    pos = start
    while pos + 8 <= end:
        size32 = struct.unpack(">I", buf[pos : pos + 4])[0]
        btype = bytes(buf[pos + 4 : pos + 8])
        if size32 == 1:
            if pos + 16 > end:
                break
            size = struct.unpack(">Q", buf[pos + 8 : pos + 16])[0]
            hdr = 16
        elif size32 == 0:
            size = end - pos
            hdr = 8
        else:
            size = size32
            hdr = 8
        if size < hdr or pos + size > end:
            break
        yield pos, size, btype, hdr
        pos += size


def _find_child_box(buf: bytearray, start: int, end: int, target_type: bytes):
    for off, size, btype, hdr in _iter_boxes(buf, start, end):
        if btype == target_type:
            return off, size, hdr
    return None


def _is_video_trak(buf: bytearray, trak_off: int, trak_size: int, trak_hdr: int) -> bool:
    mdia = _find_child_box(buf, trak_off + trak_hdr, trak_off + trak_size, b"mdia")
    if not mdia:
        return False
    m_off, m_size, m_hdr = mdia
    hdlr = _find_child_box(buf, m_off + m_hdr, m_off + m_size, b"hdlr")
    if not hdlr:
        return False
    h_off, h_size, h_hdr = hdlr
    # FullBox header (4 bytes) + pre_defined (4 bytes) + handler_type (4 bytes)
    if h_off + h_hdr + 12 > h_off + h_size:
        return False
    handler_type = bytes(buf[h_off + h_hdr + 8 : h_off + h_hdr + 12])
    return handler_type == b"vide"


def _shift_chunk_offsets(buf: bytearray, start: int, end: int, delta: int) -> None:
    """Recursively shift all stco (32-bit) and co64 (64-bit) offsets inside moov by delta."""
    container_types = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}
    for off, size, btype, hdr in _iter_boxes(buf, start, end):
        if btype in container_types:
            _shift_chunk_offsets(buf, off + hdr, off + size, delta)
        elif btype == b"stco":
            entry_count_pos = off + hdr + 4
            if entry_count_pos + 4 <= off + size:
                count = struct.unpack(">I", buf[entry_count_pos : entry_count_pos + 4])[0]
                table_pos = entry_count_pos + 4
                for idx in range(count):
                    p = table_pos + idx * 4
                    if p + 4 <= off + size:
                        val = struct.unpack(">I", buf[p : p + 4])[0]
                        struct.pack_into(">I", buf, p, val + delta)
        elif btype == b"co64":
            entry_count_pos = off + hdr + 4
            if entry_count_pos + 4 <= off + size:
                count = struct.unpack(">I", buf[entry_count_pos : entry_count_pos + 4])[0]
                table_pos = entry_count_pos + 4
                for idx in range(count):
                    p = table_pos + idx * 8
                    if p + 8 <= off + size:
                        val = struct.unpack(">Q", buf[p : p + 8])[0]
                        struct.pack_into(">Q", buf, p, val + delta)


def _write_box_size(buf: bytearray, box_off: int, new_size: int) -> None:
    old_size32 = struct.unpack(">I", buf[box_off : box_off + 4])[0]
    if old_size32 == 1:
        struct.pack_into(">Q", buf, box_off + 8, new_size)
    else:
        struct.pack_into(">I", buf, box_off, new_size)


def inject_mp4_spherical_metadata(mp4_path: str | Path) -> bool:
    """Inject Google Spatial Media V1 GSpherical UUID box into an MP4 video track."""
    path = Path(mp4_path)
    if not path.is_file():
        return False

    data = bytearray(path.read_bytes())
    total_len = len(data)

    moov = _find_child_box(data, 0, total_len, b"moov")
    mdat = _find_child_box(data, 0, total_len, b"mdat")
    if not moov:
        logger.warning("No moov box found in %s", path.name)
        return False

    moov_off, moov_size, moov_hdr = moov
    # Build UUID box
    uuid_payload = _GSPHERICAL_UUID + _MP4_SPHERICAL_XML
    uuid_box = struct.pack(">I", 8 + len(uuid_payload)) + b"uuid" + uuid_payload
    delta = len(uuid_box)

    # Locate video trak inside moov
    video_trak = None
    for off, size, btype, hdr in _iter_boxes(data, moov_off + moov_hdr, moov_off + moov_size):
        if btype == b"trak" and _is_video_trak(data, off, size, hdr):
            video_trak = (off, size, hdr)
            break

    if not video_trak:
        logger.warning("No video track found in %s", path.name)
        return False

    trak_off, trak_size, trak_hdr = video_trak

    # Avoid duplicate GSpherical uuid box
    for off, size, btype, hdr in _iter_boxes(data, trak_off + trak_hdr, trak_off + trak_size):
        if btype == b"uuid" and bytes(data[off + hdr : off + hdr + 16]) == _GSPHERICAL_UUID:
            return True

    # If moov precedes mdat, mdat bytes shift forward by delta so stco/co64 must be updated
    if mdat is not None and moov_off < mdat[0]:
        _shift_chunk_offsets(data, moov_off + moov_hdr, moov_off + moov_size, delta)

    # Update trak and moov sizes before splicing uuid_box at end of video trak
    _write_box_size(data, trak_off, trak_size + delta)
    _write_box_size(data, moov_off, moov_size + delta)

    insert_pos = trak_off + trak_size
    out_bytes = bytes(data[:insert_pos]) + uuid_box + bytes(data[insert_pos:])
    _atomic_write_bytes(path, out_bytes)
    return True
