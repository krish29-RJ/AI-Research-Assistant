from __future__ import annotations

import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def png_dimensions(data: bytes) -> tuple[int, int]:
    assert data.startswith(PNG_SIGNATURE)
    assert data[12:16] == b"IHDR"
    return struct.unpack(">II", data[16:24])


def test_canonical_research_assistant_icon_is_a_1024px_png() -> None:
    icon = ROOT / "packaging/icons/ai_research_assistant.png"
    assert png_dimensions(icon.read_bytes()) == (1024, 1024)


def test_macos_icon_catalog_references_existing_correctly_sized_images() -> None:
    icon_dir = ROOT / "flutter_ui/macos/Runner/Assets.xcassets/AppIcon.appiconset"
    catalog = json.loads((icon_dir / "Contents.json").read_text(encoding="utf-8"))
    expected_sizes = {
        ("16x16", "1x"): 16,
        ("16x16", "2x"): 32,
        ("32x32", "1x"): 32,
        ("32x32", "2x"): 64,
        ("128x128", "1x"): 128,
        ("128x128", "2x"): 256,
        ("256x256", "1x"): 256,
        ("256x256", "2x"): 512,
        ("512x512", "1x"): 512,
        ("512x512", "2x"): 1024,
    }
    actual = {(entry["size"], entry["scale"]): entry for entry in catalog["images"]}
    assert set(actual) == set(expected_sizes)
    for key, expected_size in expected_sizes.items():
        icon = icon_dir / actual[key]["filename"]
        assert png_dimensions(icon.read_bytes()) == (expected_size, expected_size)


def test_windows_ico_contains_expected_png_frames() -> None:
    data = (ROOT / "flutter_ui/windows/runner/resources/app_icon.ico").read_bytes()
    reserved, resource_type, count = struct.unpack_from("<HHH", data, 0)
    assert (reserved, resource_type) == (0, 1)
    sizes: list[int] = []
    for index in range(count):
        offset = 6 + index * 16
        width, height, _, _, planes, bit_count, byte_count, image_offset = struct.unpack_from(
            "<BBBBHHII", data, offset
        )
        width = width or 256
        height = height or 256
        assert width == height
        assert planes == 1
        assert bit_count == 32
        frame = data[image_offset : image_offset + byte_count]
        assert png_dimensions(frame) == (width, height)
        sizes.append(width)
    assert sizes == [16, 24, 32, 48, 64, 128, 256]


def test_android_launcher_icons_have_all_density_sizes() -> None:
    resources = ROOT / "flutter_ui/android/app/src/main/res"
    expected = {
        "mipmap-mdpi": 48,
        "mipmap-hdpi": 72,
        "mipmap-xhdpi": 96,
        "mipmap-xxhdpi": 144,
        "mipmap-xxxhdpi": 192,
    }
    for folder, size in expected.items():
        icon = resources / folder / "ic_launcher.png"
        assert png_dimensions(icon.read_bytes()) == (size, size)


def test_linux_bundle_installs_and_loads_its_window_icon() -> None:
    cmake = (ROOT / "flutter_ui/linux/CMakeLists.txt").read_text(encoding="utf-8")
    runner = (ROOT / "flutter_ui/linux/runner/my_application.cc").read_text(encoding="utf-8")
    icon = ROOT / "flutter_ui/linux/runner/resources/app_icon.png"
    assert png_dimensions(icon.read_bytes()) == (512, 512)
    assert "runner/resources/app_icon.png" in cmake
    assert "gtk_window_set_icon_from_file" in runner
    assert 'g_file_read_link("/proc/self/exe"' in runner

    from scripts.verify_desktop_package import _expected_paths

    assert _expected_paths("linux", "bundle")["icon"] == "bundle/app_icon.png"
