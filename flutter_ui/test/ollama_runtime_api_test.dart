import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  test('Ollama runtime API methods call only the local runtime endpoints',
      () async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      return http.Response(
        jsonEncode({
          'state': 'running',
          'api_online': true,
          'action': request.url.path.endsWith('/start')
              ? 'reused_existing_service'
              : request.url.path.endsWith('/stop')
                  ? 'left_existing_service_running'
                  : null,
        }),
        200,
        headers: {'content-type': 'application/json'},
      );
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:43210', client: client);
    try {
      final status = await api.getOllamaRuntimeStatus();
      final started = await api.startLocalOllama();
      final stopped = await api.stopLocalOllama();

      expect(status['api_online'], isTrue);
      expect(started['action'], 'reused_existing_service');
      expect(stopped['action'], 'left_existing_service_running');
      expect(
          requests.map((request) => request.method), ['GET', 'POST', 'POST']);
      expect(requests.map((request) => request.url.path), [
        '/api/runtime/ollama',
        '/api/runtime/ollama/start',
        '/api/runtime/ollama/stop',
      ]);
      expect(
          requests.every((request) => request.url.host == '127.0.0.1'), isTrue);
    } finally {
      api.close();
    }
  });
}
