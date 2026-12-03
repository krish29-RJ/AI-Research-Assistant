import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  test('settings GET and PUT use local settings endpoints', () async {
    final requests = <http.Request>[];
    final savedSettings = <String, dynamic>{
      'preferred_model': 'qwen3.5:4b',
      'max_subtasks': 4,
      'searxng_enabled': false,
    };
    final client = MockClient((request) async {
      requests.add(request);
      if (request.method == 'GET' && request.url.path == '/api/settings') {
        return http.Response(
          jsonEncode({
            'preferred_model': 'qwen3.5:2b',
            'max_subtasks': 4,
            'searxng_enabled': false,
          }),
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      if (request.method == 'PUT' && request.url.path == '/api/settings') {
        return http.Response(
          jsonEncode(savedSettings),
          200,
          headers: {'content-type': 'application/json'},
        );
      }
      return http.Response('Not found', 404);
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:43210', client: client);

    try {
      final loaded = await api.getSettings();
      final saved = await api.updateSettings(settings: {
        ...loaded,
        'preferred_model': 'qwen3.5:4b',
      });

      expect(loaded['preferred_model'], 'qwen3.5:2b');
      expect(saved, savedSettings);
      expect(requests.map((request) => request.method), ['GET', 'PUT']);
      expect(
        requests.map((request) => request.url.path),
        ['/api/settings', '/api/settings'],
      );
      expect(
          requests.every((request) => request.url.host == '127.0.0.1'), isTrue);
      expect(
        requests[1].headers['content-type'],
        contains('application/json'),
      );
      expect(jsonDecode(requests[1].body), {
        'preferred_model': 'qwen3.5:4b',
        'max_subtasks': 4,
        'searxng_enabled': false,
      });
    } finally {
      api.close();
    }
  });

  test('settings API surfaces backend validation errors', () async {
    final client = MockClient((request) async => http.Response(
          jsonEncode({'detail': 'Choose an installed approved model.'}),
          422,
          headers: {'content-type': 'application/json'},
        ));
    final api = ApiService(baseUrl: 'http://127.0.0.1:43210', client: client);

    try {
      await expectLater(
        api.updateSettings(settings: {
          'preferred_model': 'not-approved',
          'max_subtasks': 3,
          'searxng_enabled': true,
        }),
        throwsA(isA<Exception>().having(
          (error) => error.toString(),
          'message',
          contains('Choose an installed approved model.'),
        )),
      );
    } finally {
      api.close();
    }
  });
}
