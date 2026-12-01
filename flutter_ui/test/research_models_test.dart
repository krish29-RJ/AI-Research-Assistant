import 'package:flutter_test/flutter_test.dart';
import 'package:ai_research_assistant/models/research_models.dart';

void main() {
  group('Research report models', () {
    test('parses backend report JSON and preserves evidence references', () {
      final report = ResearchReport.fromJson({
        'query': 'Solar storage',
        'mode': 'offline_mac',
        'research_topic': 'solar storage',
        'status': 'completed',
        'executive_summary': 'Extractive summary.',
        'findings': ['A source passage.'],
        'evidence_pool': [
          {
            'id': 'offline_a1',
            'source_title': 'sample.pdf',
            'source_type': 'local_pdf',
            'citation': 'sample.pdf, Page 1',
            'excerpt': 'Solar panels convert sunlight.',
            'page_number': 1,
            'page_label': '1',
            'relevance_score': 0.9,
            'publication_type': 'journal-article',
          }
        ],
        'claims': [
          {
            'claim_id': 'claim_1',
            'statement': 'Solar panels convert sunlight.',
            'evidence_ids': ['offline_a1'],
            'confidence': 0.8,
            'verification_status': 'verified',
          }
        ],
        'total_sources_consulted': 1,
        'total_retries': 0,
      });

      expect(report.query, 'Solar storage');
      expect(report.researchTopic, 'solar storage');
      expect(report.evidencePool.single.publicationType, 'journal-article');
      expect(report.toJson()['research_topic'], 'solar storage');
      expect(report.evidencePool.single.pageNumber, 1);
      expect(report.claims.single.evidenceIds, ['offline_a1']);
      expect(report.toJson()['evidence_pool'], hasLength(1));
    });

    test('uses safe defaults for optional backend fields', () {
      final report = ResearchReport.fromJson({
        'query': 'Test',
        'mode': 'online',
        'executive_summary': '',
      });

      expect(report.findings, isEmpty);
      expect(report.evidencePool, isEmpty);
      expect(report.claims, isEmpty);
      expect(report.totalSourcesConsulted, 0);
    });
  });
}
