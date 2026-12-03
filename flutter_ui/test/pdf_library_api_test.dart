import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  test('PDF library lists by query and deletes through local API routes',
      () async {
    const fileId = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      if (request.method == 'GET' && request.url.path == '/api/library/pdfs') {
        return http.Response(
          jsonEncode({
            'items': [
              {
                'id': fileId,
                'filename': 'paper-one.pdf',
                'size_bytes': 2048,
                'page_count': 12,
                'chunks_indexed': 18,
                'uploaded_at': '2026-12-03T08:00:00+00:00',
                'file_path': '/tmp/paper-one.pdf',
                'download_url': '/api/library/pdfs/$fileId/content',
              }
            ],
            'total': 1,
          }),
          200,
        );
      }
      if (request.method == 'DELETE' &&
          request.url.path == '/api/library/pdfs/$fileId') {
        return http.Response(
          jsonEncode({
            'deleted': true,
            'id': fileId,
            'indexed_documents_removed': 1,
            'metadata_deleted': true,
          }),
          200,
        );
      }
      return http.Response('Not found', 404);
    });

    final api = ApiService(
      baseUrl: 'http://127.0.0.1:43210',
      client: client,
    );
    try {
      final library = await api.getPdfLibrary(query: 'paper one');
      final deleted = await api.deleteUploadedPdf(fileId);

      expect(library['total'], 1);
      expect((library['items'] as List).single['filename'], 'paper-one.pdf');
      expect(deleted['deleted'], isTrue);
      expect(deleted['metadata_deleted'], isTrue);
      expect(requests.first.url.queryParameters, {
        'limit': '500',
        'query': 'paper one',
      });
      expect(requests.last.method, 'DELETE');
      expect(
          requests.every((request) => request.url.host == '127.0.0.1'), isTrue);
    } finally {
      api.close();
    }
  });
}
