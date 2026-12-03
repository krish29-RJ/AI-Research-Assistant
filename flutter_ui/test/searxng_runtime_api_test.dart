import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  test(
      'SearXNG status, install approval, enable, start and stop use local endpoints',
      () async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      switch (request.url.path) {
        case '/api/runtime/searxng':
          return http.Response(
              jsonEncode({
                'state': 'installed_not_running',
                'base_url': 'http://127.0.0.1:18888',
              }),
              200);
        case '/api/runtime/searxng/install':
          return http.Response(
              jsonEncode({
                'action': 'started',
                'installation': {'state': 'downloading'},
              }),
              200);
        case '/api/runtime/searxng/settings':
          return http.Response(
              jsonEncode({'enabled': true, 'state': 'enabled'}), 200);
        case '/api/runtime/searxng/start':
          return http.Response(
              jsonEncode({'action': 'started_by_this_app', 'api_online': true}),
              200);
        case '/api/runtime/searxng/stop':
          return http.Response(
              jsonEncode(
                  {'action': 'stopped_managed_process', 'api_online': false}),
              200);
        default:
          return http.Response('Not found', 404);
      }
    });
    final api = ApiService(baseUrl: 'http://127.0.0.1:43210', client: client);
    try {
      final status = await api.getSearxngRuntimeStatus();
      final install = await api.installLocalSearxng(approved: true);
      final enabled = await api.setSearxngEnabled(enabled: true);
      final started = await api.startLocalSearxng();
      final stopped = await api.stopLocalSearxng();

      expect(status['base_url'], 'http://127.0.0.1:18888');
      expect(install['installation']['state'], 'downloading');
      expect(enabled['enabled'], isTrue);
      expect(started['api_online'], isTrue);
      expect(stopped['api_online'], isFalse);
      expect(requests.map((request) => request.url.path), [
        '/api/runtime/searxng',
        '/api/runtime/searxng/install',
        '/api/runtime/searxng/settings',
        '/api/runtime/searxng/start',
        '/api/runtime/searxng/stop',
      ]);
      expect(jsonDecode(requests[1].body), {'approved': true});
      expect(jsonDecode(requests[2].body), {'enabled': true});
      expect(
          requests.every((request) => request.url.host == '127.0.0.1'), isTrue);
    } finally {
      api.close();
    }
  });
}
