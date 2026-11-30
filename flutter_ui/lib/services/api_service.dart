import 'dart:convert';
import 'package:http/http.dart' as http;
import '../models/research_models.dart';

class ApiService {
  final String baseUrl;

  ApiService({this.baseUrl = 'http://127.0.0.1:8000'});

  Future<bool> checkHealth() async {
    try {
      final res = await http.get(Uri.parse('$baseUrl/api/health'));
      return res.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<List<SubTask>> generatePlan({
    required String query,
    required String mode,
    String? localPdfPath,
  }) async {
    final res = await http.post(
      Uri.parse('$baseUrl/api/research/plan'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'query': query,
        'mode': mode,
        'local_pdf_path': localPdfPath,
      }),
    );

    if (res.statusCode == 200) {
      final List data = jsonDecode(res.body);
      return data.map((item) => SubTask.fromJson(item)).toList();
    } else {
      throw Exception('Failed to generate plan: ${res.body}');
    }
  }

  Future<ResearchReport> runResearch({
    required String query,
    required String mode,
    String? localPdfPath,
    int maxSubtasks = 3,
    bool autoExtractTopPdf = true,
  }) async {
    final res = await http.post(
      Uri.parse('$baseUrl/api/research/run'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'query': query,
        'mode': mode,
        'local_pdf_path': localPdfPath,
        'max_subtasks': maxSubtasks,
        'auto_extract_top_pdf': autoExtractTopPdf,
      }),
    );

    if (res.statusCode == 200) {
      return ResearchReport.fromJson(jsonDecode(res.body));
    } else {
      throw Exception('Failed to run research: ${res.body}');
    }
  }

  Future<String> exportReport({
    required ResearchReport report,
    required String format,
  }) async {
    final res = await http.post(
      Uri.parse('$baseUrl/api/research/export'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'report': report.toJson(),
        'format': format,
      }),
    );

    if (res.statusCode == 200) {
      return res.body;
    } else {
      throw Exception('Export failed: ${res.body}');
    }
  }
}
