import 'dart:convert';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/screens/home_screen.dart';
import 'package:ai_research_assistant/screens/settings_screen.dart';
import 'package:ai_research_assistant/services/api_service.dart';

Map<String, dynamic> _settings({
  String preferredModel = 'qwen3.5:2b',
}) {
  return {
    'preferred_model': preferredModel,
    'max_subtasks': 4,
    'searxng_enabled': false,
  };
}

Map<String, dynamic> _catalogue() {
  return {
    'models': [
      {
        'name': 'Qwen 3.5 2B',
        'tag': 'qwen3.5:2b',
        'installed': true,
      },
      {
        'name': 'Qwen 3.5 4B',
        'tag': 'qwen3.5:4b',
        'installed': true,
      },
      {
        'name': 'Qwen 3.5 9B',
        'tag': 'qwen3.5:9b',
        'installed': false,
      },
    ],
    'installed_models': [
      {'name': 'qwen3.5:2b'},
      {'name': 'qwen3.5:4b'},
    ],
  };
}

void main() {
  testWidgets(
      'settings only offers installed models and preserves other preferences',
      (tester) async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      if (request.method == 'GET' && request.url.path == '/api/settings') {
        return http.Response(jsonEncode(_settings()), 200);
      }
      if (request.method == 'GET' &&
          request.url.path == '/api/runtime/models') {
        return http.Response(jsonEncode(_catalogue()), 200);
      }
      if (request.method == 'PUT' && request.url.path == '/api/settings') {
        return http.Response(request.body, 200);
      }
      return http.Response('Not found', 404);
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:43210', client: client);

    tester.view.physicalSize = const Size(1200, 900);
    tester.view.devicePixelRatio = 1;
    await tester.pumpWidget(
      MaterialApp(home: SettingsScreen(api: api)),
    );
    await tester.pumpAndSettle();

    expect(find.text('Currently saved: qwen3.5:2b'), findsOneWidget);
    expect(find.textContaining('Qwen 3.5 9B'), findsNothing);
    expect(find.text('Save preferred model'), findsOneWidget);

    await tester.tap(find.byType(DropdownButtonFormField<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Qwen 3.5 4B (qwen3.5:4b)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Save preferred model'));
    await tester.pumpAndSettle();

    final saveRequest = requests.singleWhere(
      (request) => request.method == 'PUT',
    );
    final payload = jsonDecode(saveRequest.body) as Map<String, dynamic>;
    expect(payload['preferred_model'], 'qwen3.5:4b');
    expect(payload['max_subtasks'], 4);
    expect(payload['searxng_enabled'], false);
    expect(find.text('Preferred model saved.'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
    api.close();
  });

  testWidgets('Settings is accessible from the native home screen',
      (tester) async {
    final client = MockClient((request) async {
      if (request.method == 'GET' &&
          request.url.path == '/api/research/history') {
        return http.Response('[]', 200);
      }
      if (request.method == 'GET' && request.url.path == '/api/settings') {
        return http.Response(jsonEncode(_settings()), 200);
      }
      if (request.method == 'GET' &&
          request.url.path == '/api/runtime/models') {
        return http.Response(jsonEncode(_catalogue()), 200);
      }
      return http.Response('Not found', 404);
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:43210', client: client);

    await tester.pumpWidget(
      MaterialApp(home: HomeScreen(api: api)),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Settings'));
    await tester.pumpAndSettle();

    expect(find.text('Settings'), findsOneWidget);
    expect(find.text('Preferred research model'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
    api.close();
  });
}
