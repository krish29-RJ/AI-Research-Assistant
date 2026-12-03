class SubTask {
  final String taskId;
  final String goal;
  final String toolName;
  final String query;
  final String status;

  SubTask({
    required this.taskId,
    required this.goal,
    required this.toolName,
    required this.query,
    required this.status,
  });

  factory SubTask.fromJson(Map<String, dynamic> json) {
    return SubTask(
      taskId: json['task_id'] ?? '',
      goal: json['goal'] ?? '',
      toolName: json['tool_name'] ?? '',
      query: json['query'] ?? '',
      status: json['status'] ?? 'pending',
    );
  }
}

class Evidence {
  final String id;
  final String sourceTitle;
  final String sourceType;
  final String citation;
  final String excerpt;
  final int? pageNumber;
  final String? pageLabel;
  final String? url;
  final String? doi;
  final String? publicationType;
  final double relevanceScore;

  Evidence({
    required this.id,
    required this.sourceTitle,
    required this.sourceType,
    required this.citation,
    required this.excerpt,
    this.pageNumber,
    this.pageLabel,
    this.url,
    this.doi,
    this.publicationType,
    this.relevanceScore = 1.0,
  });

  factory Evidence.fromJson(Map<String, dynamic> json) {
    return Evidence(
      id: json['id'] ?? '',
      sourceTitle: json['source_title'] ?? '',
      sourceType: json['source_type'] ?? '',
      citation: json['citation'] ?? '',
      excerpt: json['excerpt'] ?? '',
      pageNumber: json['page_number'],
      pageLabel: json['page_label'],
      url: json['url'],
      doi: json['doi'],
      publicationType: json['publication_type'],
      relevanceScore: (json['relevance_score'] as num?)?.toDouble() ?? 1.0,
    );
  }
}

class Claim {
  final String claimId;
  final String statement;
  final List<String> evidenceIds;
  final double confidence;
  final String verificationStatus;

  Claim({
    required this.claimId,
    required this.statement,
    required this.evidenceIds,
    required this.confidence,
    required this.verificationStatus,
  });

  factory Claim.fromJson(Map<String, dynamic> json) {
    return Claim(
      claimId: json['claim_id'] ?? '',
      statement: json['statement'] ?? '',
      evidenceIds: List<String>.from(json['evidence_ids'] ?? []),
      confidence: (json['confidence'] as num?)?.toDouble() ?? 0.9,
      verificationStatus: json['verification_status'] ?? 'unverified',
    );
  }
}

class ResearchReport {
  final String query;
  final String? researchTopic;
  final String mode;
  final String status;
  final String executiveSummary;
  final List<String> findings;
  final List<Evidence> evidencePool;
  final List<Claim> claims;
  final int totalSourcesConsulted;
  final int totalRetries;
  final List<String> providerNotices;

  ResearchReport({
    required this.query,
    this.researchTopic,
    required this.mode,
    required this.status,
    required this.executiveSummary,
    required this.findings,
    required this.evidencePool,
    required this.claims,
    required this.totalSourcesConsulted,
    required this.totalRetries,
    this.providerNotices = const [],
  });

  factory ResearchReport.fromJson(Map<String, dynamic> json) {
    return ResearchReport(
      query: json['query'] ?? '',
      researchTopic: json['research_topic'],
      mode: json['mode'] ?? 'online',
      status: json['status'] ?? 'completed',
      executiveSummary: json['executive_summary'] ?? '',
      findings: List<String>.from(json['findings'] ?? []),
      evidencePool: (json['evidence_pool'] as List? ?? [])
          .map((e) => Evidence.fromJson(e))
          .toList(),
      claims: (json['claims'] as List? ?? [])
          .map((c) => Claim.fromJson(c))
          .toList(),
      totalSourcesConsulted: json['total_sources_consulted'] ?? 0,
      totalRetries: json['total_retries'] ?? 0,
      providerNotices: List<String>.from(json['provider_notices'] ?? []),
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'query': query,
      'research_topic': researchTopic,
      'mode': mode,
      'status': status,
      'executive_summary': executiveSummary,
      'findings': findings,
      'evidence_pool': evidencePool
          .map((e) => {
                'id': e.id,
                'source_title': e.sourceTitle,
                'source_type': e.sourceType,
                'citation': e.citation,
                'excerpt': e.excerpt,
                'page_number': e.pageNumber,
                'page_label': e.pageLabel,
                'url': e.url,
                'doi': e.doi,
                'publication_type': e.publicationType,
                'relevance_score': e.relevanceScore,
              })
          .toList(),
      'claims': claims
          .map((c) => {
                'claim_id': c.claimId,
                'statement': c.statement,
                'evidence_ids': c.evidenceIds,
                'confidence': c.confidence,
                'verification_status': c.verificationStatus,
              })
          .toList(),
      'total_sources_consulted': totalSourcesConsulted,
      'total_retries': totalRetries,
      'provider_notices': providerNotices,
    };
  }
}
