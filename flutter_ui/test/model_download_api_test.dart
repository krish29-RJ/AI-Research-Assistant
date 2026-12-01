import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  test('model catalogue, approved pull, status and cancel use local endpoints',
      () async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      switch (request.url.path) {
        case '/api/runtime/models':
          return http.Response(
              jsonEncode({'models': [], 'free_disk_gb': 100}), 200);
        case '/api/runtime/models/pull':
          return http.Response(
              jsonEncode({
                'action': 'started',
                'job': {'job_id': 'job123', 'state': 'downloading'},
              }),
              200);
        case '/api/runtime/models/pull/job123':
          return http.Response(
              jsonEncode({'job_id': 'job123', 'state': 'downloading'}), 200);
        case '/api/runtime/models/pull/job123/cancel':
          return http.Response(
              jsonEncode({'job_id': 'job123', 'state': 'cancelling'}), 200);
        case '/api/runtime/models/pull/current':
          return http.Response('null', 200);
        default:
          return http.Response('Not found', 404);
      }
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:43210', client: client);
    try {
      final catalogue = await api.getModelCatalogue();
      final started =
          await api.startModelPull(model: 'qwen3.5:2b', approved: true);
      final status = await api.getModelPullStatus('job123');
      final cancelled = await api.cancelModelPull('job123');
      final current = await api.getCurrentModelPull();

      expect(catalogue['free_disk_gb'], 100);
      expect(started['job']['job_id'], 'job123');
      expect(status['state'], 'downloading');
      expect(cancelled['state'], 'cancelling');
      expect(current, isNull);
      expect(requests.map((request) => request.url.path), [
        '/api/runtime/models',
        '/api/runtime/models/pull',
        '/api/runtime/models/pull/job123',
        '/api/runtime/models/pull/job123/cancel',
        '/api/runtime/models/pull/current',
      ]);
      final pullBody = jsonDecode(requests[1].body) as Map<String, dynamic>;
      expect(pullBody['model'], 'qwen3.5:2b');
      expect(pullBody['approved'], isTrue);
      expect(
          requests.every((request) => request.url.host == '127.0.0.1'), isTrue);
    } finally {
      api.close();
    }
  });
}
