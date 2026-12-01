import 'dart:io';
import 'dart:isolate';

import 'package:system_info2/system_info2.dart';

/// Lightweight scan used before the Python backend or AI models are installed.
/// It reads information from the current device and does not make network calls.
class DeviceAssessmentService {
  static const int _gb = 1024 * 1024 * 1024;

  Future<Map<String, dynamic>> scan() => Isolate.run(_collectSnapshot);

  static String profileForMemory(int totalMemoryBytes) {
    if (totalMemoryBytes <= 0) return 'unknown';
    if (totalMemoryBytes < 4 * _gb) return 'below_minimum';
    if (totalMemoryBytes < 8 * _gb) return 'ultra_low';
    if (totalMemoryBytes < 16 * _gb) return 'entry';
    if (totalMemoryBytes < 32 * _gb) return 'standard';
    return 'high_performance';
  }

  /// Select a cautious first-pass candidate from current resources only.
  /// The backend repeats this assessment and the model must still be benchmarked.
  static String? preliminaryModelFor({
    required String profile,
    required int availableMemoryBytes,
    required int freeDiskBytes,
  }) {
    const gb = 1024 * 1024 * 1024;
    final memoryGb = availableMemoryBytes / gb;
    final diskGb = freeDiskBytes / gb;

    bool fits(double memory, double disk) =>
        memoryGb >= memory && diskGb >= disk;

    switch (profile) {
      case 'ultra_low':
        return fits(1.8, 4) ? 'qwen3.5:0.8b' : null;
      case 'entry':
        if (fits(4.5, 6)) return 'qwen3.5:2b';
        if (fits(1.8, 4)) return 'qwen3.5:0.8b';
        return null;
      case 'standard':
        if (fits(7, 7)) return 'qwen3.5:4b';
        if (fits(4.5, 6)) return 'qwen3.5:2b';
        if (fits(1.8, 4)) return 'qwen3.5:0.8b';
        return null;
      case 'high_performance':
        if (fits(12, 10)) return 'qwen3.5:9b';
        if (fits(7, 7)) return 'qwen3.5:4b';
        if (fits(4.5, 6)) return 'qwen3.5:2b';
        return null;
      default:
        return null;
    }
  }
}

Map<String, dynamic> _collectSnapshot() {
  final warnings = <String>[];
  var totalMemoryBytes = 0;
  var reportedAvailableMemoryBytes = 0;
  var freeDiskBytes = 0;
  var architecture = 'unknown';
  var operatingSystemName = Platform.operatingSystem;
  var operatingSystemVersion = Platform.operatingSystemVersion;
  var cpuNames = <String>[];
  var logicalCoreCount = 0;

  try {
    architecture = SysInfo.kernelArchitecture.name;
    operatingSystemName = SysInfo.operatingSystemName;
    operatingSystemVersion = SysInfo.operatingSystemVersion;
  } catch (error) {
    warnings.add('Some operating-system details were unavailable: $error');
  }

  try {
    totalMemoryBytes = SysInfo.getTotalPhysicalMemory();
  } catch (error) {
    warnings.add('Total RAM could not be read: $error');
  }
  try {
    reportedAvailableMemoryBytes = Platform.isMacOS
        ? _readMacAvailableMemoryBytes()
        : SysInfo.getAvailablePhysicalMemory();
  } catch (error) {
    warnings.add('Available RAM could not be read: $error');
  }
  try {
    final processors = SysInfo.cores;
    cpuNames = processors
        .map((processor) => processor.name.trim())
        .where((name) => name.isNotEmpty)
        .toSet()
        .toList();
  } catch (error) {
    warnings.add('CPU details could not be read: $error');
  }
  logicalCoreCount = Platform.numberOfProcessors;
  try {
    if (Platform.isWindows) {
      final result = Process.runSync('powershell.exe', [
        '-NoProfile',
        '-NonInteractive',
        '-Command',
        r"$drive = $env:SystemDrive.TrimEnd(':'); (Get-PSDrive -Name $drive).Free",
      ]);
      if (result.exitCode == 0) {
        freeDiskBytes = int.tryParse(result.stdout.toString().trim()) ?? 0;
      }
    } else {
      final home = Platform.environment['HOME'] ?? '/';
      final result = Process.runSync('df', ['-Pk', home]);
      if (result.exitCode == 0) {
        final lines = result.stdout.toString().trim().split('\n');
        if (lines.length >= 2) {
          final columns = lines.last.trim().split(RegExp(r'\s+'));
          if (columns.length >= 4) {
            final availableBlocks = int.tryParse(columns[3]) ?? 0;
            freeDiskBytes = availableBlocks * 1024;
          }
        }
      }
    }
  } catch (error) {
    warnings.add('Free disk space could not be read: $error');
  }
  if (freeDiskBytes <= 0) {
    warnings.add(
        'Free disk space was not available for the preliminary model check.');
  }

  if (cpuNames.isEmpty) {
    try {
      if (Platform.isMacOS) {
        final result =
            Process.runSync('sysctl', ['-n', 'machdep.cpu.brand_string']);
        final value = result.stdout.toString().trim();
        if (result.exitCode == 0 && value.isNotEmpty) cpuNames = [value];
      } else if (Platform.isLinux) {
        final cpuInfo = File('/proc/cpuinfo').readAsStringSync();
        final match = RegExp(r'^(?:model name|Hardware|Processor)\s*:\s*(.+)$',
                multiLine: true, caseSensitive: false)
            .firstMatch(cpuInfo);
        if (match != null) cpuNames = [match.group(1)!.trim()];
      } else if (Platform.isWindows) {
        final result = Process.runSync('powershell.exe', [
          '-NoProfile',
          '-NonInteractive',
          '-Command',
          '(Get-CimInstance Win32_Processor | Select-Object -First 1 -ExpandProperty Name)'
        ]);
        final value = result.stdout.toString().trim();
        if (result.exitCode == 0 && value.isNotEmpty) cpuNames = [value];
      }
    } catch (error) {
      warnings.add('CPU model fallback was unavailable: $error');
    }
  }

  final profile = DeviceAssessmentService.profileForMemory(totalMemoryBytes);
  final profileLabels = <String, String>{
    'below_minimum': 'Below the initial 4 GB target',
    'ultra_low': 'Plan 1 — Ultra Low',
    'entry': 'Plan 2 — Entry Level',
    'standard': 'Plan 3 — Standard',
    'high_performance': 'Plan 4 — High Performance',
    'unknown': 'Unknown — memory unavailable',
  };

  final preliminaryModel = DeviceAssessmentService.preliminaryModelFor(
    profile: profile,
    availableMemoryBytes: reportedAvailableMemoryBytes,
    freeDiskBytes: freeDiskBytes,
  );

  if (Platform.isMacOS &&
      (architecture.toLowerCase().contains('arm') ||
          architecture.toLowerCase().contains('aarch'))) {
    warnings.add(
        'Apple Silicon uses unified memory; GPU memory is not counted as a separate RAM pool.');
  }
  warnings.add(
      'This is a first-pass scan. The Python backend performs a more complete resource and GPU check later.');

  return {
    'os_name': operatingSystemName,
    'os_version': operatingSystemVersion,
    'runtime_platform': Platform.operatingSystem,
    'architecture': architecture,
    'cpu_model': cpuNames.isEmpty
        ? 'Not reported by the operating system'
        : cpuNames.first,
    'logical_cpu_count': logicalCoreCount,
    'total_memory_bytes': totalMemoryBytes,
    'reported_available_memory_bytes': reportedAvailableMemoryBytes,
    'free_disk_bytes': freeDiskBytes,
    'profile': profile,
    'profile_label': profileLabels[profile],
    'preliminary_model': preliminaryModel,
    'warnings': warnings,
    'scan_stage': 'lightweight_flutter_scan',
  };
}

int _readMacAvailableMemoryBytes() {
  final vmStat = Process.runSync('vm_stat', []);
  final pageSizeResult = Process.runSync('sysctl', ['-n', 'hw.pagesize']);
  if (vmStat.exitCode != 0 || pageSizeResult.exitCode != 0) {
    return SysInfo.getAvailablePhysicalMemory();
  }
  final pageSize = int.tryParse(pageSizeResult.stdout.toString().trim()) ?? 0;
  if (pageSize <= 0) return SysInfo.getAvailablePhysicalMemory();

  final output = vmStat.stdout.toString();
  int readPages(String label) {
    final match =
        RegExp('^${RegExp.escape(label)}\\s*:\\s*([0-9,]+)', multiLine: true)
            .firstMatch(output);
    return int.tryParse(match?.group(1)?.replaceAll(',', '') ?? '') ?? 0;
  }

  // macOS can reclaim inactive, speculative and purgeable pages without swapping.
  final reclaimablePages = readPages('Pages free') +
      readPages('Pages inactive') +
      readPages('Pages speculative') +
      readPages('Pages purgeable');
  return reclaimablePages * pageSize;
}
