import 'package:flutter/material.dart';
import '../services/api_service.dart';
import '../models/research_models.dart';
import 'results_screen.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({Key? key}) : super(key: key);

  @override
  _HomeScreenState createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  final ApiService _api = ApiService();
  final TextEditingController _queryController = TextEditingController(text: 'Solar energy storage');
  String _selectedMode = 'online';
  String? _pdfPath = 'examples/sample.pdf';
  bool _isLoading = false;
  List<SubTask>? _plannedTasks;

  final List<Map<String, String>> _modes = [
    {
      'id': 'online',
      'title': 'Online Mode',
      'desc': 'arXiv + Crossref with automatic PDF retrieval',
    },
    {
      'id': 'offline_mac',
      'title': 'Offline Mac Mode',
      'desc': 'Local PDF indexation with page-accurate citations',
    },
    {
      'id': 'android_device',
      'title': 'Android On-Device',
      'desc': 'Edge inference simulation via MethodChannel',
    },
    {
      'id': 'hybrid',
      'title': 'Hybrid Mode',
      'desc': 'Combines local documents with academic search',
    },
  ];

  Future<void> _previewPlan() async {
    final query = _queryController.text.trim();
    if (query.isEmpty) return;

    setState(() => _isLoading = true);
    try {
      final tasks = await _api.generatePlan(
        query: query,
        mode: _selectedMode,
        localPdfPath: _pdfPath,
      );
      setState(() => _plannedTasks = tasks);
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Plan generation failed: $e')),
      );
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Future<void> _runResearch() async {
    final query = _queryController.text.trim();
    if (query.isEmpty) return;

    setState(() => _isLoading = true);
    try {
      final report = await _api.runResearch(
        query: query,
        mode: _selectedMode,
        localPdfPath: _pdfPath,
      );
      if (!mounted) return;
      Navigator.push(
        context,
        MaterialPageRoute(
          builder: (ctx) => ResultsScreen(report: report, api: _api),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Research execution failed: $e')),
      );
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('AI Research Assistant'),
        backgroundColor: const Color(0xFF1E3A8A),
        foregroundColor: Colors.white,
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24.0),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Research Topic / Query',
              style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _queryController,
              decoration: const InputDecoration(
                border: OutlineInputBorder(),
                hintText: 'Enter topic or research assertion...',
              ),
            ),
            const SizedBox(height: 20),

            const Text(
              'Select Research Mode',
              style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
            ),
            const SizedBox(height: 8),
            GridView.count(
              crossAxisCount: 2,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              childAspectRatio: 3.2,
              mainAxisSpacing: 8,
              crossAxisSpacing: 8,
              children: _modes.map((m) {
                final isSelected = _selectedMode == m['id'];
                return InkWell(
                  onTap: () => setState(() => _selectedMode = m['id']!),
                  child: Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(
                      color: isSelected ? Colors.blue.shade50 : Colors.white,
                      border: Border.all(
                        color: isSelected ? const Color(0xFF1E3A8A) : Colors.grey.shade300,
                        width: isSelected ? 2 : 1,
                      ),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Text(
                          m['title']!,
                          style: TextStyle(
                            fontWeight: FontWeight.bold,
                            color: isSelected ? const Color(0xFF1E3A8A) : Colors.black87,
                            fontSize: 13,
                          ),
                        ),
                        Text(
                          m['desc']!,
                          style: TextStyle(color: Colors.grey.shade600, fontSize: 11),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ],
                    ),
                  ),
                );
              }).toList(),
            ),
            const SizedBox(height: 20),

            if (_selectedMode == 'offline_mac' || _selectedMode == 'hybrid') ...[
              const Text(
                'Document Upload (PDF)',
                style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
              ),
              const SizedBox(height: 8),
              Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  border: Border.all(color: Colors.grey.shade300),
                  borderRadius: BorderRadius.circular(6),
                  color: Colors.grey.shade50,
                ),
                child: Row(
                  children: [
                    const Icon(Icons.picture_as_pdf, color: Color(0xFF1E3A8A)),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Text(_pdfPath ?? 'No PDF selected'),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 20),
            ],

            Row(
              children: [
                ElevatedButton(
                  onPressed: _isLoading ? null : _runResearch,
                  style: ElevatedButton.styleFrom(
                    backgroundColor: const Color(0xFF1E3A8A),
                    padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
                  ),
                  child: _isLoading
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(color: Colors.white, strokeWidth: 2),
                        )
                      : const Text('Run Autonomous Research', style: TextStyle(color: Colors.white)),
                ),
                const SizedBox(width: 12),
                OutlinedButton(
                  onPressed: _isLoading ? null : _previewPlan,
                  style: OutlinedButton.styleFrom(
                    padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 14),
                  ),
                  child: const Text('Preview Subtasks'),
                ),
              ],
            ),
            const SizedBox(height: 24),

            if (_plannedTasks != null) ...[
              const Text(
                'Subtask Plan Decomposition',
                style: TextStyle(fontWeight: FontWeight.bold, fontSize: 15),
              ),
              const SizedBox(height: 8),
              ..._plannedTasks!.map((t) => Card(
                margin: const EdgeInsets.only(bottom: 6),
                elevation: 0,
                shape: RoundedRectangleBorder(
                  side: BorderSide(color: Colors.grey.shade200),
                  borderRadius: BorderRadius.circular(6),
                ),
                child: ListTile(
                  dense: true,
                  title: Text(t.goal, style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text('Tool: ${t.toolName} • Query: "${t.query}"'),
                  trailing: Text(t.status.toUpperCase(), style: const TextStyle(fontSize: 10)),
                ),
              )),
            ],
          ],
        ),
      ),
    );
  }
}
