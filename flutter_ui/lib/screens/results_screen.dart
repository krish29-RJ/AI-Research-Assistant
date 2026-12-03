// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:file_picker/file_picker.dart';
import 'package:url_launcher/url_launcher.dart';
import '../models/research_models.dart';
import '../services/api_service.dart';

class ResultsScreen extends StatefulWidget {
  final ResearchReport report;
  final ApiService api;

  const ResultsScreen({
    super.key,
    required this.report,
    required this.api,
  });

  @override
  State<ResultsScreen> createState() => _ResultsScreenState();
}

class _ResultsScreenState extends State<ResultsScreen> {
  bool _exporting = false;

  Color _getStatusColor(String status) {
    switch (status.toLowerCase()) {
      case 'verified':
        return Colors.green.shade700;
      case 'conflicting':
        return Colors.red.shade700;
      case 'insufficient':
        return Colors.orange.shade800;
      default:
        return Colors.grey.shade700;
    }
  }

  String _sourceTypeLabel(String sourceType) {
    switch (sourceType) {
      case 'web':
        return 'General website';
      case 'arxiv':
        return 'arXiv preprint';
      case 'crossref':
        return 'Crossref publication record';
      case 'deep_pdf_chunk':
        return 'Full-text PDF passage';
      case 'local_pdf':
        return 'Uploaded PDF';
      default:
        return sourceType.replaceAll('_', ' ');
    }
  }

  Color _getStatusBg(String status) {
    switch (status.toLowerCase()) {
      case 'verified':
        return Colors.green.shade50;
      case 'conflicting':
        return Colors.red.shade50;
      case 'insufficient':
        return Colors.orange.shade50;
      default:
        return Colors.grey.shade100;
    }
  }

  Future<void> _handleExport(String format) async {
    setState(() => _exporting = true);
    try {
      final response = await widget.api.exportReport(
        report: widget.report,
        format: format,
      );
      final extension = format == 'markdown' ? 'md' : format;
      final savedPath = await FilePicker.platform.saveFile(
        dialogTitle: 'Save research report',
        fileName: 'research_report_${widget.report.mode}.$extension',
        type: FileType.custom,
        allowedExtensions: [extension],
        bytes: response.bodyBytes,
      );
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            savedPath == null
                ? 'Export cancelled.'
                : 'Report saved to $savedPath',
          ),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Export error: $e')),
      );
    } finally {
      if (mounted) setState(() => _exporting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final report = widget.report;
    final sourceNumbers = <String, int>{};
    for (var index = 0; index < report.evidencePool.length; index++) {
      sourceNumbers[report.evidencePool[index].id] = index + 1;
    }
    String sourceReferences(List<String> ids) {
      final values = ids
          .map((id) => sourceNumbers[id])
          .whereType<int>()
          .toSet()
          .map((number) => '[$number]')
          .toList();
      return values.isEmpty ? 'None' : values.join(', ');
    }

    String readerFinding(String value) {
      var result = value;
      final sortedEntries = sourceNumbers.entries.toList()
        ..sort((a, b) => b.key.length.compareTo(a.key.length));
      for (final entry in sortedEntries) {
        result = result.replaceAll('[${entry.key}]', '[${entry.value}]');
        final escaped = RegExp.escape(entry.key);
        result = result.replaceAll(
          RegExp('(?<![A-Za-z0-9_])$escaped(?![A-Za-z0-9_])'),
          '[${entry.value}]',
        );
      }
      return result;
    }

    bool metadataOnly(Evidence evidence) {
      final words = RegExp(r"\b[A-Za-z][A-Za-z'-]{2,}\b")
          .allMatches(evidence.excerpt)
          .length;
      final excerptTokens = RegExp(r'[a-z0-9]+')
          .allMatches(evidence.excerpt.toLowerCase())
          .map((match) => match.group(0)!)
          .toSet();
      final titleTokens = RegExp(r'[a-z0-9]+')
          .allMatches(evidence.sourceTitle.toLowerCase())
          .map((match) => match.group(0)!)
          .toSet();
      final overlap = titleTokens.isEmpty
          ? 0.0
          : excerptTokens.intersection(titleTokens).length / titleTokens.length;
      return words < 5 ||
          (overlap >= 0.85 && excerptTokens.length <= titleTokens.length + 3);
    }

    return Scaffold(
      appBar: AppBar(
        title: Text('Research: ${report.query}'),
        backgroundColor: const Color(0xFF1E3A8A),
        foregroundColor: Colors.white,
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24.0),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // Metadata header card
            Card(
              elevation: 0,
              shape: RoundedRectangleBorder(
                side: BorderSide(color: Colors.grey.shade300),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Padding(
                padding: const EdgeInsets.all(16.0),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceAround,
                  children: [
                    _metricCol('Mode', report.mode.toUpperCase()),
                    _metricCol('Sources', '${report.totalSourcesConsulted}'),
                    _metricCol('Retries', '${report.totalRetries}'),
                    _metricCol('Claims', '${report.claims.length}'),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 12),
            if (report.researchTopic != null &&
                report.researchTopic!.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(bottom: 20),
                child: Text(
                  'Research topic used for source matching: ${report.researchTopic}',
                  style: TextStyle(fontSize: 12, color: Colors.grey.shade700),
                ),
              ),
            if (report.providerNotices.isNotEmpty) ...[
              Container(
                width: double.infinity,
                margin: const EdgeInsets.only(bottom: 16),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: Colors.orange.shade50,
                  border: Border.all(color: Colors.orange.shade200),
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Text(
                  'Source notices: ${report.providerNotices.join(" • ")}',
                  style: TextStyle(fontSize: 12, color: Colors.orange.shade900),
                ),
              ),
            ],

            // Executive Summary
            const Text(
              'Executive Summary',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.all(16),
              decoration: BoxDecoration(
                color: Colors.blue.shade50,
                border: Border(
                    left: BorderSide(color: Colors.blue.shade800, width: 4)),
                borderRadius:
                    const BorderRadius.horizontal(right: Radius.circular(4)),
              ),
              child: Text(
                report.executiveSummary,
                style: const TextStyle(fontSize: 14, height: 1.5),
              ),
            ),
            const SizedBox(height: 24),

            // Key Findings
            const Text(
              'Key Findings',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            ...report.findings.asMap().entries.map((entry) => Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text('${entry.key + 1}. ',
                          style: const TextStyle(fontWeight: FontWeight.bold)),
                      Expanded(child: Text(readerFinding(entry.value))),
                    ],
                  ),
                )),
            const SizedBox(height: 24),

            // Verified Claims Table
            const Text(
              'Claim Assessment',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 6),
            Text(
              'These checks compare claims with cited passages using deterministic heuristics. They do not establish scientific truth or peer review.',
              style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
            ),
            const SizedBox(height: 8),
            Card(
              elevation: 0,
              shape: RoundedRectangleBorder(
                side: BorderSide(color: Colors.grey.shade300),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Column(
                children: report.claims
                    .map((c) => Container(
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            border: Border(
                                bottom:
                                    BorderSide(color: Colors.grey.shade200)),
                          ),
                          child: Row(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Container(
                                padding: const EdgeInsets.symmetric(
                                    horizontal: 8, vertical: 4),
                                decoration: BoxDecoration(
                                  color: _getStatusBg(c.verificationStatus),
                                  borderRadius: BorderRadius.circular(4),
                                ),
                                child: Text(
                                  c.verificationStatus == 'verified'
                                      ? 'TEXTUALLY SUPPORTED (HEURISTIC)'
                                      : c.verificationStatus == 'conflicting'
                                          ? 'POSSIBLE CONFLICT'
                                          : c.verificationStatus ==
                                                  'insufficient'
                                              ? 'INSUFFICIENT EVIDENCE'
                                              : 'NOT ASSESSED',
                                  style: TextStyle(
                                    color:
                                        _getStatusColor(c.verificationStatus),
                                    fontWeight: FontWeight.bold,
                                    fontSize: 11,
                                  ),
                                ),
                              ),
                              const SizedBox(width: 12),
                              Expanded(
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Text(c.statement,
                                        style: const TextStyle(
                                            fontWeight: FontWeight.w600)),
                                    const SizedBox(height: 4),
                                    Text(
                                      'Supporting sources: ${sourceReferences(c.evidenceIds)}',
                                      style: TextStyle(
                                          fontSize: 12,
                                          color: Colors.grey.shade600),
                                    ),
                                  ],
                                ),
                              ),
                            ],
                          ),
                        ))
                    .toList(),
              ),
            ),
            const SizedBox(height: 24),

            // Evidence Pool
            const Text(
              'Sources & Evidence Passages',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            ...report.evidencePool.map((ev) => Card(
                  margin: const EdgeInsets.only(bottom: 12),
                  elevation: 0,
                  shape: RoundedRectangleBorder(
                    side: BorderSide(color: Colors.grey.shade300),
                    borderRadius: BorderRadius.circular(8),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            Expanded(
                              child: Text(
                                '[${sourceNumbers[ev.id] ?? '-'}] ${ev.sourceTitle}',
                                style: const TextStyle(
                                    fontWeight: FontWeight.bold, fontSize: 14),
                              ),
                            ),
                            if (ev.pageNumber != null)
                              Chip(
                                label: Text('Page ${ev.pageNumber}'),
                                labelStyle: const TextStyle(fontSize: 11),
                                padding: EdgeInsets.zero,
                              ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        Text(
                          [
                            'Source: ${_sourceTypeLabel(ev.sourceType)}',
                            if (ev.publicationType != null &&
                                ev.publicationType!.isNotEmpty)
                              ev.publicationType!,
                            if (!metadataOnly(ev))
                              'Passage relevance estimate: ${(ev.relevanceScore * 100).round()}%',
                            ev.citation
                          ].join(' • '),
                          style: TextStyle(
                              fontSize: 12, color: Colors.grey.shade600),
                        ),
                        if (ev.url != null &&
                            ev.url!.isNotEmpty &&
                            (Uri.tryParse(ev.url!)?.scheme == 'https' ||
                                Uri.tryParse(ev.url!)?.scheme == 'http'))
                          Align(
                            alignment: Alignment.centerLeft,
                            child: TextButton.icon(
                              onPressed: () async {
                                final uri = Uri.tryParse(ev.url!);
                                if (uri == null ||
                                    !(uri.scheme == 'https' ||
                                        uri.scheme == 'http') ||
                                    uri.host.isEmpty) {
                                  return;
                                }
                                await launchUrl(uri,
                                    mode: LaunchMode.externalApplication);
                              },
                              icon: const Icon(Icons.open_in_new, size: 16),
                              label: const Text('Open source'),
                            ),
                          ),
                        const SizedBox(height: 8),
                        if (metadataOnly(ev))
                          Text(
                            'Metadata-only record. Not used as substantive claim evidence.',
                            style: TextStyle(
                                fontSize: 12, color: Colors.grey.shade600),
                          )
                        else
                          Container(
                            padding: const EdgeInsets.all(10),
                            decoration: BoxDecoration(
                              color: Colors.grey.shade50,
                              borderRadius: BorderRadius.circular(4),
                            ),
                            child: Text(
                              '“${ev.excerpt}”',
                              style:
                                  const TextStyle(fontSize: 13, height: 1.45),
                            ),
                          ),
                      ],
                    ),
                  ),
                )),
            const SizedBox(height: 24),

            // Export Actions
            Row(
              children: [
                ElevatedButton(
                  onPressed:
                      _exporting ? null : () => _handleExport('markdown'),
                  style: ElevatedButton.styleFrom(
                      backgroundColor: const Color(0xFF1E3A8A)),
                  child: const Text('Export Markdown',
                      style: TextStyle(color: Colors.white)),
                ),
                const SizedBox(width: 12),
                ElevatedButton(
                  onPressed: _exporting ? null : () => _handleExport('html'),
                  style: ElevatedButton.styleFrom(
                      backgroundColor: Colors.grey.shade800),
                  child: const Text('Export HTML',
                      style: TextStyle(color: Colors.white)),
                ),
                const SizedBox(width: 12),
                ElevatedButton(
                  onPressed: _exporting ? null : () => _handleExport('pdf'),
                  style: ElevatedButton.styleFrom(
                      backgroundColor: Colors.grey.shade800),
                  child: const Text('Export PDF',
                      style: TextStyle(color: Colors.white)),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _metricCol(String title, String val) {
    return Column(
      children: [
        Text(val,
            style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
        const SizedBox(height: 2),
        Text(title,
            style: TextStyle(color: Colors.grey.shade600, fontSize: 12)),
      ],
    );
  }
}
