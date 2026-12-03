import 'dart:convert';

// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/screens/device_assessment_screen.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  testWidgets('model download requires explicit confirmation', (tester) async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      switch (request.url.path) {
        case '/api/device-assessment':
          return http.Response(
              jsonEncode({
                'hardware': {
                  'os_name': 'macOS',
                  'total_memory_bytes': 16 * 1024 * 1024 * 1024
                },
                'compatibility': {
                  'profile': 'standard',
                  'profile_label': 'Plan 3 — Standard',
                  'status': 'supported',
                  'notes': [],
                  'suggested_runtime_policy': null
                },
                'ollama': {
                  'online': true,
                  'version': 'test',
                  'installed_models': [],
                  'loaded_models': []
                },
                'model_recommendations': [
                  {
                    'ollama_tag': 'qwen3.5:2b',
                    'approximate_download_size': '2.7–3.1 GB',
                    'minimum_free_disk_gb': 6,
                    'recommendation': 'recommended',
                    'reason': 'Test candidate',
                    'already_installed': false,
                  }
                ],
              }),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        case '/api/runtime/ollama':
          return http.Response(
              jsonEncode({'api_online': true, 'state': 'running'}), 200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        case '/api/runtime/models':
          return http.Response(
              jsonEncode({
                'models': [],
                'free_disk_gb': 100,
                'storage_path': '/tmp/ollama-models',
                'ollama_api_online': true,
              }),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        case '/api/runtime/models/pull/current':
          return http.Response('null', 200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        case '/api/runtime/models/pull':
          return http.Response(
              jsonEncode({
                'action': 'started',
                'job': {
                  'job_id': 'test-job',
                  'model': 'qwen3.5:2b',
                  'state': 'downloading',
                  'status': 'Connected to local Ollama',
                }
              }),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        default:
          return http.Response('Not found', 404);
      }
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:45231', client: client);

    await tester
        .pumpWidget(MaterialApp(home: DeviceAssessmentScreen(api: api)));
    await tester.tap(find.text('Run detailed assessment'));
    for (var attempt = 0; attempt < 20; attempt++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(
      requests.map((request) => request.url.path),
      contains('/api/runtime/models'),
      reason: 'The detailed assessment should load the local model catalogue.',
    );
    await tester.scrollUntilVisible(find.text('Model candidates'), 400);
    await tester.scrollUntilVisible(find.text('qwen3.5:2b'), 300);
    expect(find.text('qwen3.5:2b'), findsOneWidget);
    final downloadButton = find.widgetWithText(OutlinedButton, 'Download');
    await tester.scrollUntilVisible(downloadButton, 250);
    await tester.pumpAndSettle();
    await tester.tap(downloadButton);
    await tester.pumpAndSettle();

    expect(find.text('Download qwen3.5:2b?'), findsOneWidget);
    expect(find.text('Approve download'), findsOneWidget);
    expect(
      requests
          .where((request) => request.url.path == '/api/runtime/models/pull'),
      isEmpty,
      reason: 'Opening the approval dialog must not start a download.',
    );

    await tester.tap(find.text('Approve download'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump();

    final pullRequest = requests.singleWhere(
      (request) => request.url.path == '/api/runtime/models/pull',
    );
    final payload = jsonDecode(pullRequest.body) as Map<String, dynamic>;
    expect(payload['model'], 'qwen3.5:2b');
    expect(payload['approved'], isTrue);
    expect(find.textContaining('Model download · qwen3.5:2b'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
    api.close();
  });
}
