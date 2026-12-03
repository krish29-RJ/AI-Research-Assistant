import 'dart:convert';

// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:ai_research_assistant/screens/first_launch_setup_screen.dart';
import 'package:ai_research_assistant/services/api_service.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const _preferred = 'qwen3.5:2b';
const _installedAlternative = 'qwen3.5:9b';

Map<String, dynamic> _model({
  required String tag,
  required bool installed,
  required bool recommended,
}) =>
    {
      'name': tag == _installedAlternative ? 'Qwen 3.5 9B' : 'Qwen 3.5 2B',
      'tag': tag,
      'installed': installed,
      'already_installed': installed,
      'recommended_for_current_device': recommended,
      'approximate_download_size': '2.7-3.1 GB',
      'minimum_available_memory_gb': tag == _installedAlternative ? 12 : 4.5,
      'minimum_free_disk_gb': 6,
    };

void main() {
  testWidgets(
    'automatically opens original UI when preferred model and both services are ready',
    (tester) async {
      final requests = <http.Request>[];
      var readyCalled = false;
      final api = ApiService(
        baseUrl: 'http://127.0.0.1:45001',
        client: MockClient((request) async {
          requests.add(request);
          switch (request.url.path) {
            case '/api/settings':
              return http.Response(
                jsonEncode({
                  'preferred_model': _preferred,
                  'max_subtasks': 3,
                  'searxng_enabled': true,
                }),
                200,
              );
            case '/api/runtime/ollama':
              return http.Response(
                jsonEncode({
                  'installed': true,
                  'api_online': true,
                  'state': 'running'
                }),
                200,
              );
            case '/api/runtime/models':
              return http.Response(
                jsonEncode({
                  'models': [
                    _model(tag: _preferred, installed: true, recommended: true),
                    _model(
                        tag: _installedAlternative,
                        installed: false,
                        recommended: false),
                  ],
                  'installed_models': [
                    {'name': _preferred, 'size': 1000},
                  ],
                  'ollama_api_online': true,
                }),
                200,
              );
            case '/api/runtime/searxng':
              return http.Response(
                jsonEncode({
                  'installed': true,
                  'api_online': true,
                  'state': 'running',
                  'enabled': true,
                  'message': 'SearXNG is running locally.',
                }),
                200,
              );
            default:
              return http.Response('Not found', 404);
          }
        }),
      );

      await tester.pumpWidget(
        MaterialApp(
          home: FirstLaunchSetupScreen(
            api: api,
            onReady: () => readyCalled = true,
          ),
        ),
      );
      for (var frame = 0; frame < 12; frame++) {
        await tester.pump(const Duration(milliseconds: 50));
      }

      expect(readyCalled, isTrue);
      expect(
        requests
            .where((request) => request.url.path == '/api/runtime/models/pull'),
        isEmpty,
        reason: 'An installed preferred model must never be downloaded again.',
      );
      expect(
        requests.where(
            (request) => request.url.path == '/api/runtime/searxng/install'),
        isEmpty,
      );
      api.close();
    },
  );

  testWidgets(
    'reuses an installed model and requires approval before installing missing SearXNG',
    (tester) async {
      final requests = <http.Request>[];
      var installStarted = false;
      var readyCalled = false;
      final api = ApiService(
        baseUrl: 'http://127.0.0.1:45002',
        client: MockClient((request) async {
          requests.add(request);
          switch (request.url.path) {
            case '/api/settings':
              if (request.method == 'PUT') {
                return http.Response(request.body, 200);
              }
              return http.Response(
                jsonEncode({
                  'preferred_model': _preferred,
                  'max_subtasks': 3,
                  'searxng_enabled': true,
                }),
                200,
              );
            case '/api/runtime/ollama':
              return http.Response(
                jsonEncode({
                  'installed': true,
                  'api_online': true,
                  'state': 'running'
                }),
                200,
              );
            case '/api/runtime/models':
              return http.Response(
                jsonEncode({
                  'models': [
                    _model(
                        tag: _preferred, installed: false, recommended: true),
                    _model(
                        tag: _installedAlternative,
                        installed: true,
                        recommended: false),
                  ],
                  'installed_models': [
                    {'name': _installedAlternative, 'size': 7600000000},
                  ],
                  'ollama_api_online': true,
                }),
                200,
              );
            case '/api/runtime/searxng':
              return http.Response(
                jsonEncode({
                  'installed': installStarted,
                  'api_online': installStarted,
                  'state': installStarted ? 'running' : 'installation_required',
                  'enabled': true,
                  'message': installStarted
                      ? 'SearXNG installed and running locally.'
                      : 'SearXNG is not installed locally.',
                  'installation_state': installStarted
                      ? {
                          'state': 'preparing',
                          'stage': 'Preparing local installation',
                          'progress_percent': 0,
                        }
                      : null,
                }),
                200,
              );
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
              );
            default:
              return http.Response('Not found', 404);
          }
        }),
      );

      await tester.pumpWidget(
        MaterialApp(
          home: FirstLaunchSetupScreen(
            api: api,
            onReady: () => readyCalled = true,
          ),
        ),
      );
      for (var frame = 0; frame < 12; frame++) {
        await tester.pump(const Duration(milliseconds: 50));
      }

      expect(readyCalled, isFalse);
      expect(find.text('Install SearXNG'), findsOneWidget);
      expect(find.textContaining('Qwen 3.5 9B'), findsOneWidget);
      expect(
        requests
            .where((request) => request.url.path == '/api/runtime/models/pull'),
        isEmpty,
        reason: 'The installed 9B model must be reused rather than downloaded.',
      );

      await tester.ensureVisible(find.text('Install SearXNG'));
      await tester.pump();
      await tester.tap(find.text('Install SearXNG'));
      for (var frame = 0; frame < 12; frame++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(find.text('Install local SearXNG?'), findsOneWidget);
      expect(
        requests.where(
            (request) => request.url.path == '/api/runtime/searxng/install'),
        isEmpty,
        reason: 'Showing the confirmation dialog must not begin installation.',
      );

      await tester.tap(find.text('Approve installation'));
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      await tester.pump(const Duration(milliseconds: 250));
      final installRequest = requests.singleWhere(
        (request) => request.url.path == '/api/runtime/searxng/install',
      );
      expect(jsonDecode(installRequest.body), {'approved': true});
      expect(readyCalled, isFalse);

      await tester.pumpWidget(const SizedBox.shrink());
      api.close();
    },
  );

  testWidgets(
    'completed approved model download is detected and opens the original UI',
    (tester) async {
      final requests = <http.Request>[];
      var modelInstalled = false;
      var readyCalled = false;
      final api = ApiService(
        baseUrl: 'http://127.0.0.1:45004',
        client: MockClient((request) async {
          requests.add(request);
          switch (request.url.path) {
            case '/api/settings':
              return http.Response(
                jsonEncode({
                  'preferred_model': _preferred,
                  'max_subtasks': 3,
                  'searxng_enabled': true,
                }),
                200,
              );
            case '/api/runtime/ollama':
              return http.Response(
                jsonEncode({
                  'installed': true,
                  'api_online': true,
                  'state': 'running',
                }),
                200,
              );
            case '/api/runtime/models':
              return http.Response(
                jsonEncode({
                  'models': [
                    _model(
                      tag: _preferred,
                      installed: modelInstalled,
                      recommended: true,
                    ),
                  ],
                  'installed_models': modelInstalled
                      ? [
                          {'name': _preferred, 'size': 3000000000},
                        ]
                      : <Map<String, dynamic>>[],
                  'ollama_api_online': true,
                }),
                200,
              );
            case '/api/runtime/searxng':
              return http.Response(
                jsonEncode({
                  'installed': true,
                  'api_online': true,
                  'state': 'running',
                  'enabled': true,
                }),
                200,
              );
            case '/api/runtime/models/pull':
              expect(jsonDecode(request.body), {
                'model': _preferred,
                'approved': true,
              });
              return http.Response(
                jsonEncode({
                  'action': 'started',
                  'job': {
                    'job_id': 'setup-model-job',
                    'model': _preferred,
                    'state': 'starting',
                    'status': 'Preparing local model download...',
                  },
                }),
                200,
              );
            case '/api/runtime/models/pull/setup-model-job':
              modelInstalled = true;
              return http.Response(
                jsonEncode({
                  'job_id': 'setup-model-job',
                  'model': _preferred,
                  'state': 'completed',
                  'installed': true,
                  'verification': 'verified_by_ollama',
                  'layer_progress_percent': 100,
                  'status': 'Model downloaded and verified.',
                }),
                200,
              );
            default:
              return http.Response('Not found', 404);
          }
        }),
      );

      await tester.pumpWidget(
        MaterialApp(
          home: FirstLaunchSetupScreen(
            api: api,
            onReady: () => readyCalled = true,
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(readyCalled, isFalse);
      expect(find.text('Download model'), findsOneWidget);
      await tester.ensureVisible(find.text('Download model'));
      await tester.pump();
      await tester.tap(find.text('Download model'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Download Qwen 3.5 2B?'), findsOneWidget);
      await tester.tap(find.text('Approve download'));
      await tester.pumpAndSettle();
      // The download job is polled on a one-second timer. Advance enough fake
      // time for the start request, poll request, and completion refresh.
      for (var attempt = 0; attempt < 4 && !readyCalled; attempt++) {
        await tester.pump(const Duration(seconds: 1));
        await tester.pump();
      }
      await tester.pumpAndSettle();

      expect(modelInstalled, isTrue);
      expect(readyCalled, isTrue);
      expect(
        requests.where(
          (request) =>
              request.url.path == '/api/runtime/models/pull' &&
              request.method == 'POST',
        ),
        hasLength(1),
      );
      expect(
        requests.where(
            (request) => request.url.path == '/api/runtime/searxng/install'),
        isEmpty,
      );
      await tester.pumpWidget(const SizedBox.shrink());
      api.close();
    },
  );

  testWidgets(
    'approved SearXNG installation is verified and opens the original UI',
    (tester) async {
      final requests = <http.Request>[];
      var searxngInstalled = false;
      var readyCalled = false;
      final api = ApiService(
        baseUrl: 'http://127.0.0.1:45005',
        client: MockClient((request) async {
          requests.add(request);
          switch (request.url.path) {
            case '/api/settings':
              return http.Response(
                jsonEncode({
                  'preferred_model': _preferred,
                  'max_subtasks': 3,
                  'searxng_enabled': true,
                }),
                200,
              );
            case '/api/runtime/ollama':
              return http.Response(
                jsonEncode({
                  'installed': true,
                  'api_online': true,
                  'state': 'running',
                }),
                200,
              );
            case '/api/runtime/models':
              return http.Response(
                jsonEncode({
                  'models': [
                    _model(tag: _preferred, installed: true, recommended: true),
                  ],
                  'installed_models': [
                    {'name': _preferred, 'size': 1000},
                  ],
                  'ollama_api_online': true,
                }),
                200,
              );
            case '/api/runtime/searxng':
              return http.Response(
                jsonEncode({
                  'installed': searxngInstalled,
                  'api_online': searxngInstalled,
                  'state':
                      searxngInstalled ? 'running' : 'installation_required',
                  'enabled': true,
                  'installation_state': searxngInstalled
                      ? {
                          'state': 'completed',
                          'stage': 'SearXNG installed and service ready',
                          'progress_percent': 100,
                          'installed': true,
                          'service_started': true,
                        }
                      : null,
                }),
                200,
              );
            case '/api/runtime/searxng/install':
              expect(request.method, 'POST');
              expect(jsonDecode(request.body), {'approved': true});
              searxngInstalled = true;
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
              );
            default:
              return http.Response('Not found', 404);
          }
        }),
      );

      await tester.pumpWidget(
        MaterialApp(
          home: FirstLaunchSetupScreen(
            api: api,
            onReady: () => readyCalled = true,
          ),
        ),
      );
      for (var frame = 0; frame < 12; frame++) {
        await tester.pump(const Duration(milliseconds: 50));
      }
      expect(readyCalled, isFalse);
      expect(find.text('Install SearXNG'), findsOneWidget);
      await tester.ensureVisible(find.text('Install SearXNG'));
      await tester.pump();

      await tester.tap(find.text('Install SearXNG'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Approve installation'));
      await tester.pump();
      await tester.pump(const Duration(seconds: 2));
      for (var frame = 0; frame < 12; frame++) {
        await tester.pump(const Duration(milliseconds: 50));
      }

      expect(searxngInstalled, isTrue);
      expect(readyCalled, isTrue);
      expect(
        requests.where((request) =>
            request.url.path == '/api/runtime/searxng/install' &&
            request.method == 'POST'),
        hasLength(1),
      );
      await tester.pumpWidget(const SizedBox.shrink());
      api.close();
    },
  );

  testWidgets('cancelled SearXNG install confirmation makes no request',
      (tester) async {
    final requests = <http.Request>[];
    final api = ApiService(
      baseUrl: 'http://127.0.0.1:45003',
      client: MockClient((request) async {
        requests.add(request);
        switch (request.url.path) {
          case '/api/settings':
            return http.Response(
              jsonEncode({
                'preferred_model': _preferred,
                'max_subtasks': 3,
                'searxng_enabled': true
              }),
              200,
            );
          case '/api/runtime/ollama':
            return http.Response(
                jsonEncode({'installed': true, 'api_online': true}), 200);
          case '/api/runtime/models':
            return http.Response(
              jsonEncode({
                'models': [
                  _model(tag: _preferred, installed: true, recommended: true)
                ],
                'installed_models': [
                  {'name': _preferred}
                ],
                'ollama_api_online': true,
              }),
              200,
            );
          case '/api/runtime/searxng':
            return http.Response(
              jsonEncode({
                'installed': false,
                'api_online': false,
                'state': 'installation_required'
              }),
              200,
            );
          default:
            return http.Response('Not found', 404);
        }
      }),
    );

    await tester.pumpWidget(
      MaterialApp(home: FirstLaunchSetupScreen(api: api, onReady: () {})),
    );
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Install SearXNG'));
    await tester.pump();
    await tester.tap(find.text('Install SearXNG'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();

    expect(
      requests.where(
          (request) => request.url.path == '/api/runtime/searxng/install'),
      isEmpty,
    );
    api.close();
  });
}
