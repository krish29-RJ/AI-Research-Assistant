import 'dart:convert';

// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:ai_research_assistant/screens/home_screen.dart';
import 'package:ai_research_assistant/screens/pdf_library_screen.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  testWidgets('PDF deletion is confirmed inside the app and refreshes library',
      (tester) async {
    const id = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
    var deleted = false;
    final client = MockClient((request) async {
      if (request.method == 'GET' && request.url.path == '/api/library/pdfs') {
        return http.Response(
          jsonEncode({
            'items': deleted
                ? []
                : [
                    {
                      'id': id,
                      'filename': 'sample-research.pdf',
                      'size_bytes': 4096,
                      'page_count': 4,
                      'chunks_indexed': 9,
                      'uploaded_at': '2026-12-03T08:00:00+00:00',
                      'file_path': '/tmp/sample-research.pdf',
                    }
                  ],
            'total': deleted ? 0 : 1,
          }),
          200,
        );
      }
      if (request.method == 'DELETE' &&
          request.url.path == '/api/library/pdfs/$id') {
        deleted = true;
        return http.Response(
          jsonEncode({
            'deleted': true,
            'id': id,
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

    await tester.pumpWidget(
      MaterialApp(home: PdfLibraryScreen(api: api)),
    );
    await tester.pumpAndSettle();

    expect(find.text('sample-research.pdf'), findsOneWidget);
    expect(find.text('PDF Library'), findsOneWidget);

    await tester.tap(find.widgetWithText(TextButton, 'Delete'));
    await tester.pumpAndSettle();

    expect(find.text('Delete PDF?'), findsOneWidget);
    expect(find.textContaining('research history and exported reports'),
        findsOneWidget);
    expect(deleted, isFalse);

    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(deleted, isFalse);
    expect(find.text('sample-research.pdf'), findsOneWidget);

    await tester.tap(find.widgetWithText(TextButton, 'Delete'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Delete PDF'));
    await tester.pumpAndSettle();

    expect(deleted, isTrue);
    expect(find.text('Your PDF Library is empty'), findsOneWidget);
    expect(find.textContaining('was deleted from your PDF Library'),
        findsOneWidget);

    api.close();
  });

  testWidgets('research toolbar opens the native PDF Library screen',
      (tester) async {
    final client = MockClient((request) async {
      if (request.method == 'GET' &&
          request.url.path == '/api/research/history') {
        return http.Response('[]', 200);
      }
      if (request.method == 'GET' && request.url.path == '/api/library/pdfs') {
        return http.Response(jsonEncode({'items': [], 'total': 0}), 200);
      }
      return http.Response('Not found', 404);
    });
    final api = ApiService(
      baseUrl: 'http://127.0.0.1:43210',
      client: client,
    );

    await tester.pumpWidget(MaterialApp(home: HomeScreen(api: api)));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('PDF Library'));
    await tester.pumpAndSettle();

    expect(find.text('Your research documents'), findsOneWidget);
    expect(find.text('Your PDF Library is empty'), findsOneWidget);

    api.close();
  });

  testWidgets('Hybrid run requires per-run privacy approval', (tester) async {
    const id = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
    var runCalls = 0;
    Map<String, dynamic>? runPayload;
    final client = MockClient((request) async {
      if (request.method == 'GET' &&
          request.url.path == '/api/research/history') {
        return http.Response('[]', 200);
      }
      if (request.method == 'GET' && request.url.path == '/api/library/pdfs') {
        return http.Response(
          jsonEncode({
            'items': [
              {
                'id': id,
                'filename': 'private-paper.pdf',
                'size_bytes': 4096,
                'page_count': 4,
                'chunks_indexed': 9,
                'uploaded_at': '2026-12-03T08:00:00+00:00',
                'file_path': '/tmp/private-paper.pdf',
              }
            ],
            'total': 1,
          }),
          200,
        );
      }
      if (request.method == 'POST' && request.url.path == '/api/research/run') {
        runCalls += 1;
        runPayload = jsonDecode(request.body) as Map<String, dynamic>;
        return http.Response(
          jsonEncode({'detail': 'test API response'}),
          400,
        );
      }
      return http.Response('Not found', 404);
    });
    final api = ApiService(
      baseUrl: 'http://127.0.0.1:43210',
      client: client,
    );

    await tester.pumpWidget(MaterialApp(home: HomeScreen(api: api)));
    await tester.pumpAndSettle();

    await tester.tap(find.byTooltip('PDF Library'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Use for Research'));
    await tester.pumpAndSettle();

    final hybridMode = find.text('Hybrid Mode');
    await tester.ensureVisible(hybridMode);
    await tester.tap(hybridMode);
    await tester.pumpAndSettle();
    expect(
      find.textContaining(
          'must approve each run before external search begins'),
      findsOneWidget,
    );
    await tester.enterText(
      find.byType(TextField).first,
      'compare methods in this paper',
    );

    final runButton = find.text('Run Autonomous Research');
    await tester.ensureVisible(runButton);
    await tester.tap(runButton);
    await tester.pumpAndSettle();

    expect(find.text('Allow external academic search?'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(runCalls, 0);

    await tester.ensureVisible(runButton);
    await tester.tap(runButton);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Approve & Run'));
    await tester.pumpAndSettle();

    expect(runCalls, 1);
    expect(runPayload?['hybrid_external_search_approved'], isTrue);
    expect(runPayload?['mode'], 'hybrid');

    api.close();
  });
}
