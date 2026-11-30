import 'package:flutter/material.dart';
import '../models/research_models.dart';
import '../services/api_service.dart';

class ResultsScreen extends StatefulWidget {
  final ResearchReport report;
  final ApiService api;

  const ResultsScreen({
    Key? key,
    required this.report,
    required this.api,
  }) : super(key: key);

  @override
  _ResultsScreenState createState() => _ResultsScreenState();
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
      final exported = await widget.api.exportReport(
        report: widget.report,
        format: format,
      );
      if (!mounted) return;
      showDialog(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text('Export Complete ($format)'),
          content: SingleChildScrollView(
            child: Text(
              exported.length > 500
                  ? '${exported.substring(0, 500)}...\n\n[Full file generated]'
                  : exported,
              style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(ctx),
              child: const Text('Close'),
            ),
          ],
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
            const SizedBox(height: 20),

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
                border: Border(left: BorderSide(color: Colors.blue.shade800, width: 4)),
                borderRadius: const BorderRadius.horizontal(right: Radius.circular(4)),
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
                  Text('${entry.key + 1}. ', style: const TextStyle(fontWeight: FontWeight.bold)),
                  Expanded(child: Text(entry.value)),
                ],
              ),
            )),
            const SizedBox(height: 24),

            // Verified Claims Table
            const Text(
              'Verified Claims & Citations',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            Card(
              elevation: 0,
              shape: RoundedRectangleBorder(
                side: BorderSide(color: Colors.grey.shade300),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Column(
                children: report.claims.map((c) => Container(
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    border: Border(bottom: BorderSide(color: Colors.grey.shade200)),
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Container(
                        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                        decoration: BoxDecoration(
                          color: _getStatusBg(c.verificationStatus),
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: Text(
                          c.verificationStatus.toUpperCase(),
                          style: TextStyle(
                            color: _getStatusColor(c.verificationStatus),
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
                            Text(c.statement, style: const TextStyle(fontWeight: FontWeight.w600)),
                            const SizedBox(height: 4),
                            Text(
                              'References: ${c.evidenceIds.join(", ")} | Confidence: ${(c.confidence * 100).toInt()}%',
                              style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                )).toList(),
              ),
            ),
            const SizedBox(height: 24),

            // Evidence Pool
            const Text(
              'Evidence Pool & Source Excerpts',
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
                            '[${ev.id}] ${ev.sourceTitle}',
                            style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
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
                      'Source: ${ev.sourceType} • ${ev.citation}',
                      style: TextStyle(fontSize: 12, color: Colors.grey.shade600),
                    ),
                    const SizedBox(height: 8),
                    Container(
                      padding: const EdgeInsets.all(10),
                      decoration: BoxDecoration(
                        color: Colors.grey.shade50,
                        borderRadius: BorderRadius.circular(4),
                      ),
                      child: Text(
                        '"${ev.excerpt}"',
                        style: const TextStyle(fontStyle: FontStyle.italic, fontSize: 13),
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
                  onPressed: _exporting ? null : () => _handleExport('markdown'),
                  style: ElevatedButton.styleFrom(backgroundColor: const Color(0xFF1E3A8A)),
                  child: const Text('Export Markdown', style: TextStyle(color: Colors.white)),
                ),
                const SizedBox(width: 12),
                ElevatedButton(
                  onPressed: _exporting ? null : () => _handleExport('html'),
                  style: ElevatedButton.styleFrom(backgroundColor: Colors.grey.shade800),
                  child: const Text('Export HTML', style: TextStyle(color: Colors.white)),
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
        Text(val, style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
        const SizedBox(height: 2),
        Text(title, style: TextStyle(color: Colors.grey.shade600, fontSize: 12)),
      ],
    );
  }
}
