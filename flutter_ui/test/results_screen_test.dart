// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:ai_research_assistant/models/research_models.dart';
import 'package:ai_research_assistant/screens/results_screen.dart';
import 'package:ai_research_assistant/services/api_service.dart';

void main() {
  testWidgets('results use numbered source references instead of internal IDs',
      (tester) async {
    final report = ResearchReport(
      query: 'Healthcare artificial intelligence',
      researchTopic: 'healthcare artificial intelligence',
      mode: 'online',
      status: 'completed',
      executiveSummary: 'A concise summary grounded in the supplied evidence.',
      findings: [
        'Artificial intelligence supports healthcare imaging [internal_evidence_1]'
      ],
      evidencePool: [
        Evidence(
          id: 'internal_evidence_1',
          sourceTitle: 'Artificial Intelligence in Healthcare',
          sourceType: 'arxiv',
          citation: 'arXiv:2401.12345',
          excerpt:
              'Artificial intelligence supports healthcare clinical imaging workflows in hospitals.',
          url: 'https://arxiv.org/abs/2401.12345',
          relevanceScore: 0.82,
        ),
        Evidence(
          id: 'internal_evidence_2',
          sourceTitle: 'Healthcare Professionals and Artificial Intelligence',
          sourceType: 'crossref',
          citation: 'DOI:10.1000/example',
          excerpt: 'Healthcare Professionals and Artificial Intelligence',
          doi: '10.1000/example',
          relevanceScore: 0.9,
        ),
      ],
      claims: [
        Claim(
          claimId: 'internal_claim_1',
          statement:
              'Artificial intelligence supports healthcare clinical imaging workflows.',
          evidenceIds: ['internal_evidence_1'],
          confidence: 0.7,
          verificationStatus: 'verified',
        ),
      ],
      totalSourcesConsulted: 2,
      totalRetries: 0,
    );

    await tester.pumpWidget(
      MaterialApp(
        home: ResultsScreen(report: report, api: ApiService()),
      ),
    );

    expect(find.textContaining('internal_evidence_1'), findsNothing);
    expect(find.textContaining('internal_claim_1'), findsNothing);
    expect(find.textContaining('[1]'), findsWidgets);
    expect(find.text('TEXTUALLY SUPPORTED (HEURISTIC)'), findsOneWidget);
    expect(find.textContaining('Confidence:'), findsNothing);
    expect(find.textContaining('Metadata-only record'), findsOneWidget);
  });
}
