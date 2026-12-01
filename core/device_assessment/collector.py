"""Collect system information using local OS APIs and psutil only."""

import json
import platform
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import psutil

from .models import HardwareSnapshot


def _run_command(args: list[str], timeout: float = 2.5) -> str:
    """Run a fixed, local diagnostic command without invoking a shell."""
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _normalise_os() -> tuple[str, str, str]:
    system = platform.system()
    if system == "Darwin":
        return "macOS", platform.mac_ver()[0] or platform.release(), platform.release()
    if system == "Windows":
        return "Windows", platform.version(), platform.release()
    if system == "Linux":
        try:
            details = platform.freedesktop_os_release()
            name = details.get("PRETTY_NAME") or details.get("NAME") or "Linux"
        except (AttributeError, OSError):
            name = "Linux"
        return name, platform.version(), platform.release()
    return system or "Unknown", platform.version(), platform.release()


def _cpu_model() -> Optional[str]:
    value = platform.processor().strip()
    system = platform.system()

    if system == "Darwin":
        value = _run_command(["sysctl", "-n", "machdep.cpu.brand_string"]) or value
    elif system == "Windows":
        script = "(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)"
        value = _run_command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]) or value
    elif system == "Linux":
        try:
            cpuinfo = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
            match = re.search(r"^(?:model name|Hardware|Processor)\s*:\s*(.+)$", cpuinfo, re.MULTILINE | re.IGNORECASE)
            if match:
                value = match.group(1).strip()
        except OSError:
            pass

    return value or None


def _detect_gpu() -> tuple[Optional[str], Optional[str], Optional[int], str]:
    """Best-effort GPU detection. Failure must never block CPU-only operation."""
    system = platform.system()

    if system == "Darwin":
        raw = _run_command(["system_profiler", "SPDisplaysDataType", "-json"], timeout=4.0)
        if raw:
            try:
                displays = json.loads(raw).get("SPDisplaysDataType", [])
                if displays:
                    display = displays[0]
                    name = display.get("sppci_model") or display.get("_name")
                    vendor = display.get("sppci_vendor")
                    if name:
                        # Apple Silicon uses unified memory; do not report it as separate VRAM.
                        return str(name), str(vendor) if vendor else None, None, "system_profiler_unified_memory"
            except (ValueError, TypeError, AttributeError):
                pass
        return None, None, None, "unavailable"

    if system == "Windows":
        script = "Get-CimInstance Win32_VideoController | Select-Object -First 1 Name,AdapterRAM | ConvertTo-Json -Compress"
        raw = _run_command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], timeout=3.0)
        if raw:
            try:
                details = json.loads(raw)
                name = details.get("Name") if isinstance(details, dict) else None
                memory = details.get("AdapterRAM") if isinstance(details, dict) else None
                return str(name) if name else None, None, int(memory) if memory else None, "powershell_cim"
            except (ValueError, TypeError):
                pass
        return None, None, None, "unavailable"

    if system == "Linux":
        nvidia = _run_command([
            "nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"
        ], timeout=2.0)
        if nvidia:
            first = nvidia.splitlines()[0].split(",", 1)
            name = first[0].strip() if first else None
            vram = None
            if len(first) > 1:
                try:
                    vram = int(float(first[1].strip()) * 1024 * 1024)
                except ValueError:
                    pass
            return name, "NVIDIA", vram, "nvidia_smi"

        pci = _run_command(["lspci", "-mm"], timeout=2.0)
        if pci:
            for line in pci.splitlines():
                lower = line.lower()
                if "vga compatible controller" in lower or "3d controller" in lower or "display controller" in lower:
                    fields = re.findall(r'"([^"]+)"', line)
                    name = fields[-1] if fields else line.strip()
                    return name, None, None, "lspci"
        return None, None, None, "unavailable"

    return None, None, None, "unsupported_platform"


def collect_hardware_snapshot() -> HardwareSnapshot:
    """Return a fresh snapshot of this computer; no values are sent externally."""
    warnings: list[str] = []
    os_name, os_version, os_release = _normalise_os()

    try:
        memory = psutil.virtual_memory()
        total_memory = int(memory.total)
        available_memory = int(memory.available)
        available_percent = round(float(memory.available) / float(memory.total) * 100, 1) if memory.total else None
    except (OSError, RuntimeError, AttributeError) as exc:
        total_memory = 0
        available_memory = 0
        available_percent = None
        warnings.append(f"Could not read system memory: {exc}")

    try:
        disk = shutil.disk_usage(Path.home())
        total_disk = int(disk.total)
        free_disk = int(disk.free)
    except OSError as exc:
        total_disk = 0
        free_disk = 0
        warnings.append(f"Could not read free disk space: {exc}")

    logical_cpu = psutil.cpu_count(logical=True)
    physical_cpu = psutil.cpu_count(logical=False)
    gpu_name, gpu_vendor, gpu_vram, gpu_method = _detect_gpu()
    if not gpu_name:
        warnings.append("GPU details could not be detected. CPU-compatible recommendations remain available.")

    return HardwareSnapshot(
        os_name=os_name,
        os_version=os_version,
        os_release=os_release,
        architecture=platform.machine() or "unknown",
        cpu_model=_cpu_model(),
        logical_cpu_count=logical_cpu,
        physical_cpu_count=physical_cpu,
        total_memory_bytes=total_memory,
        available_memory_bytes=available_memory,
        memory_available_percent=available_percent,
        total_disk_bytes=total_disk,
        free_disk_bytes=free_disk,
        gpu_name=gpu_name,
        gpu_vendor=gpu_vendor,
        gpu_vram_bytes=gpu_vram,
        gpu_detection_method=gpu_method,
        warnings=warnings,
    )
