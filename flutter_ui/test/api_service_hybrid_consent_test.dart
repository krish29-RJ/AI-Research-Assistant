import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  test('runResearch sends explicit Hybrid approval to the API', () async {
    late Map<String, dynamic> payload;
    final client = MockClient((request) async {
      payload = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(jsonEncode({'detail': 'test response'}), 400);
    });
    final api = ApiService(client: client);

    await expectLater(
      api.runResearch(
        query: 'compare this paper',
        mode: 'hybrid',
        localPdfPath: '/local/paper.pdf',
        hybridExternalSearchApproved: true,
      ),
      throwsException,
    );

    expect(payload['hybrid_external_search_approved'], isTrue);
    expect(payload['mode'], 'hybrid');
    api.close();
  });

  test('runResearch defaults Hybrid approval to false', () async {
    late Map<String, dynamic> payload;
    final client = MockClient((request) async {
      payload = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(jsonEncode({'detail': 'test response'}), 400);
    });
    final api = ApiService(client: client);

    await expectLater(
      api.runResearch(
        query: 'compare this paper',
        mode: 'hybrid',
        localPdfPath: '/local/paper.pdf',
      ),
      throwsException,
    );

    expect(payload['hybrid_external_search_approved'], isFalse);
    api.close();
  });
}
