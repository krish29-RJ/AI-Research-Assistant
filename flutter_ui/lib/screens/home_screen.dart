// ignore: deprecated_member_use
import 'package:flutter/material.dart';
import 'package:file_picker/file_picker.dart';
import '../services/api_service.dart';
import '../models/research_models.dart';
import 'results_screen.dart';
import 'device_assessment_screen.dart';

class HomeScreen extends StatefulWidget {
  final ApiService? api;

  const HomeScreen({super.key, this.api});

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  late final ApiService _api;
  final TextEditingController _queryController = TextEditingController();
  String _selectedMode = 'online';
  int _researchDepth = 3;
  String? _selectedModel;
  List<String> _installedModels = [];
  String? _pdfPath;
  String? _selectedPdfName;
  bool _isLoading = false;
  List<SubTask>? _plannedTasks;
  List<Map<String, dynamic>> _historyItems = [];
  bool _loadingHistory = false;
  String? _historyError;

  final List<Map<String, String>> _modes = [
    {
      'id': 'online',
      'title': 'Online Mode',
      'desc': 'Local SearXNG web search + arXiv + Crossref',
    },
    {
      'id': 'offline_mac',
      'title': 'Offline Mode',
      'desc': 'Search PDFs on this device with page-specific citations',
    },
    {
      'id': 'hybrid',
      'title': 'Hybrid Mode',
      'desc': 'Combines local documents with academic search',
    },
  ];

  @override
  void initState() {
    super.initState();
    _api = widget.api ?? ApiService();
    _loadResearchHistory();
    _loadInstalledModels();
  }

  Future<void> _loadInstalledModels() async {
    try {
      final health = await _api.getHealth();
      final ollama = (health['ollama'] as Map?)?.cast<String, dynamic>() ?? {};
      final models = (ollama['available_models'] as List? ?? [])
          .whereType<String>()
          .toList();
      if (!mounted) return;
      setState(() {
        _installedModels = models;
        if (_selectedModel != null && !models.contains(_selectedModel)) {
          _selectedModel = null;
        }
      });
    } catch (_) {
      // Health check may fail in widget tests without a running backend.
    }
  }

  Future<void> _loadResearchHistory() async {
    if (mounted) setState(() => _loadingHistory = true);
    try {
      final items = await _api.getResearchHistory();
      if (!mounted) return;
      setState(() {
        _historyItems = items;
        _historyError = null;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _historyError = e.toString());
    } finally {
      if (mounted) setState(() => _loadingHistory = false);
    }
  }

  Future<void> _openHistoryItem(String id) async {
    try {
      final report = await _api.getResearchHistoryItem(id);
      if (!mounted) return;
      setState(() {
        _queryController.text = report.query;
        _selectedMode = report.mode;
        _pdfPath = null;
        _selectedPdfName = null;
      });
      await Navigator.push(
        context,
        MaterialPageRoute(
            builder: (ctx) => ResultsScreen(report: report, api: _api)),
      );
      if (mounted) _loadResearchHistory();
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Could not open saved report: $e')),
      );
    }
  }

  Future<void> _deleteHistoryItem(String id) async {
    final shouldDelete = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Delete saved research?'),
        content: const Text(
            'This report will be permanently removed from local history.'),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('Cancel')),
          TextButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: const Text('Delete')),
        ],
      ),
    );
    if (shouldDelete != true) return;
    try {
      await _api.deleteResearchHistoryItem(id);
      await _loadResearchHistory();
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Could not delete saved report: $e')),
      );
    }
  }

  Future<void> _selectAndUploadPdf() async {
    try {
      final selection = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf'],
        allowMultiple: false,
        withData: true,
      );
      if (selection == null || selection.files.isEmpty) return;

      final file = selection.files.single;
      setState(() {
        _isLoading = true;
        _pdfPath = null;
        _selectedPdfName = file.name;
      });
      final upload = await _api.uploadPdf(file);
      if (!mounted) return;
      final details = upload['details'] as Map<String, dynamic>;
      setState(() {
        _pdfPath = upload['file_path'] as String?;
        _selectedPdfName = file.name;
      });
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'Uploaded ${file.name}: ${details['page_count']} pages, '
            '${details['chunks_indexed']} passages indexed.',
          ),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _pdfPath = null;
        _selectedPdfName = null;
      });
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('PDF upload failed: $e')),
      );
    } finally {
      if (mounted) setState(() => _isLoading = false);
    }
  }

  Future<void> _previewPlan() async {
    final query = _queryController.text.trim();
    if (query.isEmpty) return;
    if ((_selectedMode == 'offline_mac' || _selectedMode == 'hybrid') &&
        _pdfPath == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
            content: Text('Upload a PDF before using this research mode.')),
      );
      return;
    }

    setState(() => _isLoading = true);
    try {
      final tasks = await _api.generatePlan(
        query: query,
        mode: _selectedMode,
        localPdfPath: _pdfPath,
        maxSubtasks: _researchDepth,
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
    if ((_selectedMode == 'offline_mac' || _selectedMode == 'hybrid') &&
        _pdfPath == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
            content: Text('Upload a PDF before using this research mode.')),
      );
      return;
    }

    setState(() => _isLoading = true);
    try {
      final report = await _api.runResearch(
        query: query,
        mode: _selectedMode,
        localPdfPath: _pdfPath,
        maxSubtasks: _researchDepth,
        model: _selectedModel,
      );
      if (!mounted) return;
      await Navigator.push(
        context,
        MaterialPageRoute(
          builder: (ctx) => ResultsScreen(report: report, api: _api),
        ),
      );
      if (mounted) _loadResearchHistory();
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
  void dispose() {
    _queryController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final screenWidth = MediaQuery.sizeOf(context).width;
    final modeColumns = screenWidth >= 1050
        ? 3
        : screenWidth >= 650
            ? 2
            : 1;
    final modeAspectRatio = screenWidth >= 1050
        ? 2.65
        : screenWidth >= 650
            ? 3.2
            : 5.4;
    return Scaffold(
      appBar: AppBar(
        title: const Text('AI Research Assistant'),
        backgroundColor: const Color(0xFF1E3A8A),
        foregroundColor: Colors.white,
        actions: [
          IconButton(
            tooltip: 'Device compatibility',
            icon: const Icon(Icons.memory_outlined),
            onPressed: () => Navigator.push(
              context,
              MaterialPageRoute(
                builder: (context) => DeviceAssessmentScreen(api: _api),
              ),
            ),
          ),
        ],
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.all(24.0),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(20),
              decoration: BoxDecoration(
                color: const Color(0xFFEFF4FF),
                borderRadius: BorderRadius.circular(12),
                border: Border.all(color: const Color(0xFFD7E3FF)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'LOCAL-FIRST RESEARCH WORKSPACE',
                    style: TextStyle(
                      color: Color(0xFF1E3A8A),
                      fontSize: 11,
                      letterSpacing: 1.1,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 8),
                  const Text(
                    'Turn a research question into evidence.',
                    style: TextStyle(
                      fontSize: 22,
                      fontWeight: FontWeight.bold,
                      letterSpacing: -0.4,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Search public websites and academic literature, analyze your own PDFs, and build a source-linked report with your local AI model.',
                    style:
                        TextStyle(color: Colors.blueGrey.shade800, height: 1.4),
                  ),
                  const SizedBox(height: 10),
                  const Row(
                    children: [
                      Icon(Icons.shield_outlined,
                          size: 16, color: Color(0xFF166534)),
                      SizedBox(width: 6),
                      Text(
                        'Private PDFs stay on this device',
                        style: TextStyle(
                          color: Color(0xFF166534),
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            const SizedBox(height: 22),
            const Text(
              'Research Topic / Query',
              style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _queryController,
              decoration: const InputDecoration(
                border: OutlineInputBorder(),
                hintText: 'Enter a research question or topic...',
              ),
            ),
            const SizedBox(height: 20),
            const Text(
              'Select Research Mode',
              style: TextStyle(fontWeight: FontWeight.bold, fontSize: 14),
            ),
            const SizedBox(height: 8),
            GridView.count(
              crossAxisCount: modeColumns,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              childAspectRatio: modeAspectRatio,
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
                        color: isSelected
                            ? const Color(0xFF1E3A8A)
                            : Colors.grey.shade300,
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
                            color: isSelected
                                ? const Color(0xFF1E3A8A)
                                : Colors.black87,
                            fontSize: 13,
                          ),
                        ),
                        Text(
                          m['desc']!,
                          style: TextStyle(
                              color: Colors.grey.shade600, fontSize: 11),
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
            if (_selectedMode == 'offline_mac' ||
                _selectedMode == 'hybrid') ...[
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
                      child: Text(_selectedPdfName ?? 'No PDF uploaded'),
                    ),
                    OutlinedButton.icon(
                      onPressed: _isLoading ? null : _selectAndUploadPdf,
                      icon: const Icon(Icons.upload_file),
                      label: const Text('Choose PDF'),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 20),
            ],
            Row(
              children: [
                Expanded(
                  child: DropdownButtonFormField<int>(
                    isExpanded: true,
                    initialValue: _researchDepth,
                    decoration: const InputDecoration(
                      border: OutlineInputBorder(),
                      labelText: 'Research Depth',
                    ),
                    items: const [
                      DropdownMenuItem(
                        value: 2,
                        child: Text(
                          'Focused (2 subtasks)',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      DropdownMenuItem(
                        value: 3,
                        child: Text(
                          'Standard (3 subtasks)',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      DropdownMenuItem(
                        value: 4,
                        child: Text(
                          'Comprehensive (4 subtasks)',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                    ],
                    onChanged: _isLoading
                        ? null
                        : (val) {
                            if (val != null) {
                              setState(() => _researchDepth = val);
                            }
                          },
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: DropdownButtonFormField<String?>(
                    isExpanded: true,
                    initialValue: _installedModels.contains(_selectedModel)
                        ? _selectedModel
                        : null,
                    decoration: const InputDecoration(
                      border: OutlineInputBorder(),
                      labelText: 'Local AI Model',
                    ),
                    items: [
                      const DropdownMenuItem<String?>(
                        value: null,
                        child: Text(
                          'Automatic (extractive fallback)',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                      ..._installedModels.map(
                        (name) => DropdownMenuItem<String?>(
                          value: name,
                          child: Text(
                            '$name (Installed)',
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ),
                    ],
                    onChanged: _isLoading
                        ? null
                        : (val) => setState(() => _selectedModel = val),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            Row(
              children: [
                ElevatedButton(
                  onPressed: _isLoading ? null : _runResearch,
                  style: ElevatedButton.styleFrom(
                    backgroundColor: const Color(0xFF1E3A8A),
                    padding: const EdgeInsets.symmetric(
                        horizontal: 24, vertical: 14),
                  ),
                  child: _isLoading
                      ? const SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(
                              color: Colors.white, strokeWidth: 2),
                        )
                      : const Text('Run Autonomous Research',
                          style: TextStyle(color: Colors.white)),
                ),
                const SizedBox(width: 12),
                OutlinedButton(
                  onPressed: _isLoading ? null : _previewPlan,
                  style: OutlinedButton.styleFrom(
                    padding: const EdgeInsets.symmetric(
                        horizontal: 20, vertical: 14),
                  ),
                  child: const Text('Preview Subtasks'),
                ),
              ],
            ),
            const SizedBox(height: 18),
            Card(
              child: ExpansionTile(
                title: Text('Research History (${_historyItems.length})',
                    style: const TextStyle(fontWeight: FontWeight.bold)),
                trailing: IconButton(
                  tooltip: 'Refresh research history',
                  onPressed: _loadingHistory ? null : _loadResearchHistory,
                  icon: const Icon(Icons.refresh),
                ),
                children: [
                  if (_loadingHistory)
                    const Padding(
                      padding: EdgeInsets.all(16),
                      child: CircularProgressIndicator(),
                    )
                  else if (_historyError != null)
                    Padding(
                      padding: const EdgeInsets.all(16),
                      child: Text('History unavailable: $_historyError'),
                    )
                  else if (_historyItems.isEmpty)
                    const Padding(
                      padding: EdgeInsets.all(16),
                      child:
                          Text('Completed research runs will be saved here.'),
                    )
                  else
                    ..._historyItems.map((item) {
                      final timestamp =
                          (item['created_at'] as num?)?.toDouble() ?? 0;
                      final date = DateTime.fromMillisecondsSinceEpoch(
                        (timestamp * 1000).round(),
                      ).toLocal();
                      final reportId = item['id'] as String;
                      return ListTile(
                        title: Text(
                            item['query'] as String? ?? 'Untitled research'),
                        subtitle: Text('${item['mode']} • $date'),
                        onTap: () => _openHistoryItem(reportId),
                        trailing: IconButton(
                          tooltip: 'Delete saved report',
                          icon: const Icon(Icons.delete_outline),
                          onPressed: () => _deleteHistoryItem(reportId),
                        ),
                      );
                    }),
                ],
              ),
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
                      title: Text(t.goal,
                          style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle:
                          Text('Tool: ${t.toolName} • Query: "${t.query}"'),
                      trailing: Text(t.status.toUpperCase(),
                          style: const TextStyle(fontSize: 10)),
                    ),
                  )),
            ],
          ],
        ),
      ),
    );
  }
}
