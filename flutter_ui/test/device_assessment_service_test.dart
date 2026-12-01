import 'package:flutter_test/flutter_test.dart';
import 'package:ai_research_assistant/services/device_assessment_service.dart';

void main() {
  group('Device assessment hardware profiles', () {
    test('uses the same inclusive profile boundaries as the backend', () {
      const gb = 1024 * 1024 * 1024;
      expect(DeviceAssessmentService.profileForMemory(4 * gb), 'ultra_low');
      expect(DeviceAssessmentService.profileForMemory(8 * gb), 'entry');
      expect(DeviceAssessmentService.profileForMemory(16 * gb), 'standard');
      expect(DeviceAssessmentService.profileForMemory(32 * gb),
          'high_performance');
      expect(DeviceAssessmentService.profileForMemory(4 * gb - 1),
          'below_minimum');
    });

    test('reports unknown when the platform cannot provide total RAM', () {
      expect(DeviceAssessmentService.profileForMemory(0), 'unknown');
    });

    test('collects a first-pass snapshot from the current device', () async {
      final snapshot = await DeviceAssessmentService().scan();
      expect(snapshot['runtime_platform'], isNotEmpty);
      expect(snapshot['architecture'], isNotEmpty);
      expect(snapshot, contains('total_memory_bytes'));
      expect(snapshot, contains('reported_available_memory_bytes'));
      expect(snapshot, contains('free_disk_bytes'));
      expect(snapshot['scan_stage'], 'lightweight_flutter_scan');
    }, timeout: const Timeout(Duration(seconds: 30)));

    test('chooses a candidate using both available RAM and free disk', () {
      const gb = 1024 * 1024 * 1024;
      expect(
        DeviceAssessmentService.preliminaryModelFor(
          profile: 'standard',
          availableMemoryBytes: 5 * gb,
          freeDiskBytes: 8 * gb,
        ),
        'qwen3.5:2b',
      );
      expect(
        DeviceAssessmentService.preliminaryModelFor(
          profile: 'standard',
          availableMemoryBytes: 8 * gb,
          freeDiskBytes: 8 * gb,
        ),
        'qwen3.5:4b',
      );
      expect(
        DeviceAssessmentService.preliminaryModelFor(
          profile: 'standard',
          availableMemoryBytes: 8 * gb,
          freeDiskBytes: 3 * gb,
        ),
        isNull,
      );
    });
  });
}
