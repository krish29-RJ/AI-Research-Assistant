import 'dart:convert';
import 'package:file_picker/file_picker.dart';
import 'package:http/http.dart' as http;
import '../models/research_models.dart';

class ApiService {
  final String baseUrl;
  final http.Client _client;

  ApiService({
    this.baseUrl = 'http://127.0.0.1:8000',
    http.Client? client,
  }) : _client = client ?? http.Client();

  void close() => _client.close();

  Future<Map<String, dynamic>> getDeviceAssessment() async {
    final response = await _client.get(
      Uri.parse('$baseUrl/api/device-assessment'),
    );
    if (response.statusCode != 200) {
      throw Exception('Detailed device assessment failed: ${response.body}');
    }
    return (jsonDecode(response.body) as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> benchmarkInstalledModel({
    required String model,
    int numPredict = 32,
  }) async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/device-assessment/benchmark'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'model': model, 'num_predict': numPredict}),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(
          message ?? 'Model benchmark failed: ${response.statusCode}');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> getOllamaRuntimeStatus() async {
    final response = await _client.get(
      Uri.parse('$baseUrl/api/runtime/ollama'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not inspect local Ollama runtime.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> startLocalOllama() async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/runtime/ollama/start'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not start local Ollama.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> stopLocalOllama() async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/runtime/ollama/stop'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(
          message ?? 'Could not stop the app-managed Ollama process.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> getModelCatalogue() async {
    final response = await _client.get(
      Uri.parse('$baseUrl/api/runtime/models'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not read the local model catalogue.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> startModelPull({
    required String model,
    required bool approved,
  }) async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/runtime/models/pull'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'model': model, 'approved': approved}),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not start the model download.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>?> getCurrentModelPull() async {
    final response = await _client.get(
      Uri.parse('$baseUrl/api/runtime/models/pull/current'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not read the current model download.');
    }
    if (data == null) return null;
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> getModelPullStatus(String jobId) async {
    final response = await _client.get(
      Uri.parse(
          '$baseUrl/api/runtime/models/pull/${Uri.encodeComponent(jobId)}'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not read model download progress.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> cancelModelPull(String jobId) async {
    final response = await _client.post(
      Uri.parse(
          '$baseUrl/api/runtime/models/pull/${Uri.encodeComponent(jobId)}/cancel'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not cancel the model download.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> getSearxngRuntimeStatus() async {
    final response = await _client.get(
      Uri.parse('$baseUrl/api/runtime/searxng'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not inspect local SearXNG.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> installLocalSearxng(
      {required bool approved}) async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/runtime/searxng/install'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'approved': approved}),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not install local SearXNG.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> startLocalSearxng() async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/runtime/searxng/start'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not start local SearXNG.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> stopLocalSearxng() async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/runtime/searxng/stop'),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not stop app-managed SearXNG.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  String _extractErrorDetail(String body, String fallback) {
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map && decoded['detail'] != null) {
        return decoded['detail'].toString();
      }
    } catch (_) {}
    return fallback;
  }

  Future<Map<String, dynamic>> getHealth() async {
    final res = await _client.get(Uri.parse('$baseUrl/api/health'));
    if (res.statusCode != 200) {
      throw Exception('Backend health check failed: ${res.statusCode}');
    }
    return (jsonDecode(res.body) as Map).cast<String, dynamic>();
  }

  Future<Map<String, dynamic>> setSearxngEnabled({
    required bool enabled,
  }) async {
    final response = await _client.post(
      Uri.parse('$baseUrl/api/runtime/searxng/settings'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'enabled': enabled}),
    );
    final data = jsonDecode(response.body);
    if (response.statusCode != 200) {
      final message = data is Map ? data['detail'] : null;
      throw Exception(message ?? 'Could not update local SearXNG settings.');
    }
    return (data as Map).cast<String, dynamic>();
  }

  Future<bool> checkHealth() async {
    try {
      final res = await _client.get(Uri.parse('$baseUrl/api/health'));
      return res.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<List<SubTask>> generatePlan({
    required String query,
    required String mode,
    String? localPdfPath,
    int maxSubtasks = 3,
  }) async {
    final res = await _client.post(
      Uri.parse('$baseUrl/api/research/plan'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'query': query,
        'mode': mode,
        'local_pdf_path': localPdfPath,
        'max_subtasks': maxSubtasks,
      }),
    );

    if (res.statusCode == 200) {
      final List data = jsonDecode(res.body);
      return data.map((item) => SubTask.fromJson(item)).toList();
    } else {
      throw Exception(
        _extractErrorDetail(
          res.body,
          'Failed to generate plan (${res.statusCode}).',
        ),
      );
    }
  }

  Future<ResearchReport> runResearch({
    required String query,
    required String mode,
    String? localPdfPath,
    int maxSubtasks = 3,
    bool autoExtractTopPdf = true,
    String? model,
  }) async {
    final res = await _client.post(
      Uri.parse('$baseUrl/api/research/run'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'query': query,
        'mode': mode,
        'local_pdf_path': localPdfPath,
        'max_subtasks': maxSubtasks,
        'auto_extract_top_pdf': autoExtractTopPdf,
        if (model != null && model.isNotEmpty) 'model': model,
      }),
    );

    if (res.statusCode == 200) {
      return ResearchReport.fromJson(jsonDecode(res.body));
    } else {
      throw Exception(
        _extractErrorDetail(
          res.body,
          'Failed to run research (${res.statusCode}).',
        ),
      );
    }
  }

  Future<List<Map<String, dynamic>>> getResearchHistory(
      {String query = ''}) async {
    final uri = Uri.parse('$baseUrl/api/research/history').replace(
      queryParameters: {'limit': '50', 'query': query},
    );
    final response = await _client.get(uri);
    if (response.statusCode != 200) {
      throw Exception('Failed to load research history: ${response.body}');
    }
    final List<dynamic> data = jsonDecode(response.body);
    return data.cast<Map<String, dynamic>>();
  }

  Future<ResearchReport> getResearchHistoryItem(String reportId) async {
    final response = await _client.get(
      Uri.parse(
          '$baseUrl/api/research/history/${Uri.encodeComponent(reportId)}'),
    );
    if (response.statusCode != 200) {
      throw Exception('Failed to open saved report: ${response.body}');
    }
    return ResearchReport.fromJson(jsonDecode(response.body));
  }

  Future<void> deleteResearchHistoryItem(String reportId) async {
    final response = await _client.delete(
      Uri.parse(
          '$baseUrl/api/research/history/${Uri.encodeComponent(reportId)}'),
    );
    if (response.statusCode != 200) {
      throw Exception('Failed to delete saved report: ${response.body}');
    }
  }

  Future<Map<String, dynamic>> uploadPdf(PlatformFile file) async {
    final bytes = file.bytes;
    if (bytes == null || bytes.isEmpty) {
      throw Exception(
          'The selected PDF could not be read. Please select it again.');
    }

    final request = http.MultipartRequest(
      'POST',
      Uri.parse('$baseUrl/api/research/upload-pdf'),
    );
    request.files.add(http.MultipartFile.fromBytes(
      'file',
      bytes,
      filename: file.name,
    ));

    final streamed = await _client.send(request);
    final response = await http.Response.fromStream(streamed);
    final Map<String, dynamic> data = jsonDecode(response.body);
    if (response.statusCode == 200) return data;
    throw Exception(
        data['detail'] ?? 'PDF upload failed: ${response.statusCode}');
  }

  Future<http.Response> exportReport({
    required ResearchReport report,
    required String format,
  }) async {
    final res = await _client.post(
      Uri.parse('$baseUrl/api/research/export'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({
        'report': report.toJson(),
        'format': format,
      }),
    );

    if (res.statusCode == 200) {
      return res;
    } else {
      throw Exception('Export failed: ${res.body}');
    }
  }
}
