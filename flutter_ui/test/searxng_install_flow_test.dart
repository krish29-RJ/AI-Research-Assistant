import 'dart:convert';

// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/screens/device_assessment_screen.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  testWidgets('SearXNG installation waits for explicit user approval',
      (tester) async {
    final requests = <http.Request>[];
    var installStarted = false;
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
                  'notes': []
                },
                'ollama': {
                  'online': true,
                  'version': 'test',
                  'installed_models': [],
                  'loaded_models': []
                },
                'model_recommendations': [],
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
                'storage_path': '/tmp/models'
              }),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        case '/api/runtime/models/pull/current':
          return http.Response('null', 200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        case '/api/runtime/searxng':
          return http.Response(
              jsonEncode({
                'platform': 'macos',
                'state': installStarted ? 'running' : 'installation_required',
                'installed': installStarted,
                'source_present': installStarted,
                'api_online': installStarted,
                'base_url': 'http://127.0.0.1:18888',
                'message': installStarted
                    ? 'SearXNG running locally.'
                    : 'SearXNG is not installed locally.',
                'deployment_note': 'Experimental native local service.',
                'installation_state': installStarted
                    ? {
                        'state': 'completed',
                        'stage': 'SearXNG installed locally',
                        'progress_percent': 100,
                      }
                    : null,
              }),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        case '/api/runtime/searxng/install':
          installStarted = true;
          return http.Response(
              jsonEncode({
                'action': 'started',
                'installation': {
                  'state': 'preparing',
                  'stage': 'Preparing local installation',
                  'progress_percent': 0,
                },
              }),
              200,
              headers: {'content-type': 'application/json; charset=utf-8'});
        default:
          return http.Response('Not found', 404);
      }
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:45232', client: client);

    await tester
        .pumpWidget(MaterialApp(home: DeviceAssessmentScreen(api: api)));
    await tester.tap(find.text('Run detailed assessment'));
    for (var attempt = 0; attempt < 20; attempt++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    await tester.scrollUntilVisible(find.text('Local SearXNG manager'), 400);
    final installButton =
        find.widgetWithText(FilledButton, 'Install SearXNG locally');
    await tester.scrollUntilVisible(installButton, 250);
    await tester.pumpAndSettle();
    await tester.tap(installButton);
    await tester.pumpAndSettle();

    expect(find.text('Install local SearXNG?'), findsOneWidget);
    expect(find.text('Approve local installation'), findsOneWidget);
    expect(
      requests.where(
          (request) => request.url.path == '/api/runtime/searxng/install'),
      isEmpty,
      reason: 'Opening the confirmation dialog must not install SearXNG.',
    );

    await tester.tap(find.text('Approve local installation'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump();

    final installRequest = requests.singleWhere(
      (request) => request.url.path == '/api/runtime/searxng/install',
    );
    expect(jsonDecode(installRequest.body), {'approved': true});
    expect(find.text('Preparing local installation'), findsOneWidget);
    await tester.pump(const Duration(seconds: 1));
    await tester.pump(const Duration(milliseconds: 100));

    await tester.pumpWidget(const SizedBox.shrink());
    api.close();
  });
}
