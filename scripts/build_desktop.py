#!/usr/bin/env python3
"""Build the current operating system's Flutter desktop app and local backend."""
from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FLUTTER_ROOT = ROOT / "flutter_ui"


def native_platform() -> str:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    raise RuntimeError(f"Unsupported desktop operating system: {sys.platform}")


def run(command: list[str], *, cwd: Path) -> None:
    resolved = [shutil.which(command[0]) or command[0], *command[1:]]
    print("+", " ".join(resolved), flush=True)
    subprocess.run(resolved, cwd=cwd, check=True)


def copy_backend(backend_source: Path, app_bundle: Path, target: str) -> Path:
    if target == "macos":
        destination = app_bundle / "Contents" / "Resources" / "backend"
    else:
        destination = app_bundle / "backend"
    if destination.exists():
        shutil.rmtree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(backend_source / "backend", destination)
    return destination


def macos_binary_architectures(executable: Path) -> set[str]:
    """Return the architecture slices reported by Apple's lipo tool."""
    result = subprocess.run(
        ["lipo", "-info", str(executable)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    output = f"{result.stdout}\n{result.stderr}"
    fat_match = re.search(r"\bare:\s*(.+)", output)
    if fat_match:
        return set(fat_match.group(1).strip().split())
    thin_match = re.search(r"\bis architecture:\s*([A-Za-z0-9_]+)", output)
    if thin_match:
        return {thin_match.group(1)}
    raise RuntimeError(f"Could not determine macOS launcher architectures from lipo output: {output.strip()}")


def thin_macos_runner(app_bundle: Path, architecture: str) -> Path:
    """Keep the Flutter launcher slice aligned with the bundled native backend."""
    if architecture not in {"arm64", "x86_64"}:
        raise RuntimeError(f"Unsupported macOS application architecture: {architecture}")
    executable = app_bundle / "Contents" / "MacOS" / "ai_research_assistant"
    if not executable.is_file():
        raise RuntimeError(f"The macOS Flutter launcher is missing: {executable}")

    available_architectures = macos_binary_architectures(executable)
    if architecture not in available_architectures:
        available = ", ".join(sorted(available_architectures)) or "none detected"
        raise RuntimeError(
            f"The macOS Flutter launcher does not contain the requested {architecture} slice; "
            f"available architecture(s): {available}. Build Flutter for the matching architecture."
        )

    # Recent Xcode versions can produce an already-thin executable. Only invoke
    # `lipo -thin` when multiple slices are actually present.
    if available_architectures != {architecture}:
        temporary = executable.with_name(executable.name + ".thin")
        try:
            run(["lipo", "-thin", architecture, "-output", str(temporary), str(executable)], cwd=ROOT)
            temporary.replace(executable)
        finally:
            temporary.unlink(missing_ok=True)

    run(["lipo", str(executable), "-verify_arch", architecture], cwd=ROOT)
    return executable


def validate_macos_signing_options(signing_identity: str, notary_profile: str) -> None:
    """Reject a notarization request that cannot produce a notarizable signature."""
    if notary_profile and signing_identity == "-":
        raise RuntimeError(
            "macOS notarization requires a Developer ID signing identity, not ad-hoc '-'. "
            "Set APPLE_SIGNING_IDENTITY and APPLE_NOTARY_PROFILE."
        )


def macos_codesign_command(
    app_bundle: Path, signing_identity: str, entitlements: Path
) -> list[str]:
    command = [
        "codesign", "--force", "--deep", "--sign", signing_identity,
        "--entitlements", str(entitlements),
    ]
    if signing_identity != "-":
        command.extend(["--options", "runtime", "--timestamp"])
    command.append(str(app_bundle))
    return command


def sign_macos_app(app_bundle: Path, signing_identity: str, entitlements: Path) -> None:
    """Sign the app bundle, then verify the resulting nested signatures."""
    run(macos_codesign_command(app_bundle, signing_identity, entitlements), cwd=ROOT)
    run(
        ["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app_bundle)],
        cwd=ROOT,
    )


def notarize_macos_app(artifact: Path, app_bundle: Path, notary_profile: str) -> None:
    """Submit the app archive, staple the ticket, and validate Gatekeeper acceptance."""
    run(
        [
            "xcrun", "notarytool", "submit", str(artifact),
            "--keychain-profile", notary_profile, "--wait",
        ],
        cwd=ROOT,
    )
    run(["xcrun", "stapler", "staple", str(app_bundle)], cwd=ROOT)
    run(["xcrun", "stapler", "validate", str(app_bundle)], cwd=ROOT)
    run(
        ["spctl", "--assess", "--type", "execute", "--verbose=2", str(app_bundle)],
        cwd=ROOT,
    )


def package_artifact(app_bundle: Path, target: str, architecture: str) -> Path:
    releases = ROOT / "dist" / "releases"
    releases.mkdir(parents=True, exist_ok=True)
    name = f"AI-Research-Assistant-{target}-{architecture}"
    output = releases / (name + (".zip" if target in {"macos", "windows"} else ".tar.gz"))
    output.unlink(missing_ok=True)
    if target == "macos":
        run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", str(app_bundle), str(output)], cwd=ROOT)
    elif target == "windows":
        import zipfile
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in app_bundle.rglob("*"):
                if path.is_file():
                    archive.write(path, Path(name) / path.relative_to(app_bundle))
    else:
        run(["tar", "-czf", str(output), "-C", str(app_bundle.parent), app_bundle.name], cwd=ROOT)
    return output


def linux_smoke_test_command(app_bundle: Path) -> list[str]:
    """Run the Linux GUI smoke test with a D-Bus session inside Xvfb."""
    xvfb_run = shutil.which("xvfb-run")
    if xvfb_run is None:
        raise RuntimeError("Linux desktop smoke testing requires xvfb-run; install xvfb.")
    dbus_run_session = shutil.which("dbus-run-session")
    if dbus_run_session is None:
        raise RuntimeError(
            "Linux desktop smoke testing requires dbus-run-session; install dbus-daemon."
        )

    # Start Xvfb first so DISPLAY is inherited by the D-Bus session daemon and
    # its activated GTK accessibility services.
    return [
        xvfb_run,
        "-a",
        dbus_run_session,
        "--",
        sys.executable,
        str(ROOT / "scripts" / "smoke_test_linux_desktop.py"),
        str(app_bundle),
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", choices=("auto", "macos", "windows", "linux"), default="auto")
    parser.add_argument("--skip-backend", action="store_true", help="Reuse dist/packaged-backend; intended for quick Flutter-only iterations.")
    parser.add_argument(
        "--codesign-identity",
        default=os.getenv("APPLE_SIGNING_IDENTITY", "-"),
        help="macOS signing identity (defaults to ad-hoc '-' or APPLE_SIGNING_IDENTITY).",
    )
    parser.add_argument(
        "--notary-profile",
        default=os.getenv("APPLE_NOTARY_PROFILE", ""),
        help="Optional notarytool keychain profile for macOS notarization (or APPLE_NOTARY_PROFILE).",
    )
    args = parser.parse_args()
    target = native_platform() if args.platform == "auto" else args.platform
    if target != native_platform():
        raise RuntimeError(f"A {target} desktop build must run on {target}; PyInstaller/Flutter builds are native per operating system.")

    signing_identity = (args.codesign_identity or "-").strip() or "-"
    notary_profile = (args.notary_profile or "").strip()
    if target == "macos":
        # Fail before building the backend/Flutter app if notarization was
        # requested with an ad-hoc signature, which Apple will reject.
        validate_macos_signing_options(signing_identity, notary_profile)

    if not args.skip_backend:
        run([sys.executable, str(ROOT / "scripts" / "build_backend.py"), "--clean"], cwd=ROOT)
    backend_source = ROOT / "dist" / "packaged-backend"
    if not (backend_source / "backend").is_dir():
        raise RuntimeError("Run scripts/build_backend.py first; the packaged backend sidecar was not found.")
    run([sys.executable, str(ROOT / "scripts" / "smoke_test_backend.py"), str(backend_source / "backend")], cwd=ROOT)

    run(["flutter", "pub", "get"], cwd=FLUTTER_ROOT)
    run(["flutter", "build", target, "--release"], cwd=FLUTTER_ROOT)
    if target == "macos":
        architecture = platform.machine().lower()
        app_bundle = FLUTTER_ROOT / "build" / "macos" / "Build" / "Products" / "Release" / "ai_research_assistant.app"
    elif target == "windows":
        architecture = platform.machine().lower()
        app_bundle = FLUTTER_ROOT / "build" / "windows" / "x64" / "runner" / "Release"
    else:
        architecture = platform.machine().lower()
        app_bundle = FLUTTER_ROOT / "build" / "linux" / "x64" / "release" / "bundle"
    if not app_bundle.is_dir():
        raise RuntimeError(f"Flutter did not create its expected {target} application bundle: {app_bundle}")

    if target == "macos":
        runner_executable = thin_macos_runner(app_bundle, architecture)
        print(f"- Native macOS launcher: {runner_executable}")

    backend_destination = copy_backend(backend_source, app_bundle, target)
    if target == "linux":
        run(linux_smoke_test_command(app_bundle), cwd=ROOT)

    binary_name = "ai-research-backend.exe" if target == "windows" else "ai-research-backend"
    if not (backend_destination / binary_name).is_file():
        raise RuntimeError("The backend sidecar executable was not copied into the desktop app bundle.")
    python_executable = (
        backend_destination / "python" / "python.exe"
        if target == "windows"
        else backend_destination / "python" / "bin" / "python3"
    )
    if not python_executable.is_file():
        raise RuntimeError("The standalone Python bootstrap was not copied into the desktop app bundle.")

    if target == "macos":
        sign_macos_app(
            app_bundle,
            signing_identity,
            FLUTTER_ROOT / "macos" / "Runner" / "Release.entitlements",
        )

    artifact = package_artifact(app_bundle, target, architecture)
    if target == "macos" and notary_profile:
        notarize_macos_app(artifact, app_bundle, notary_profile)
        artifact = package_artifact(app_bundle, target, architecture)

    run([
        sys.executable, str(ROOT / "scripts" / "verify_desktop_package.py"),
        str(artifact), "--platform", target, "--architecture", architecture,
    ], cwd=ROOT)
    print(f"Desktop application packaged for {target} ({architecture}):")
    print(f"- App bundle: {app_bundle}")
    print(f"- Backend sidecar: {backend_destination}")
    print(f"- Python bootstrap: {python_executable}")
    print(f"- Archive: {artifact}")
    if target == "macos" and signing_identity == "-":
        print("Note: this artifact is ad-hoc signed for local testing. Provide APPLE_SIGNING_IDENTITY and APPLE_NOTARY_PROFILE for Gatekeeper distribution.")
    elif target == "macos" and not notary_profile:
        print("Note: this artifact is Developer ID signed but not notarized; it is not ready for unrestricted Gatekeeper distribution.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
