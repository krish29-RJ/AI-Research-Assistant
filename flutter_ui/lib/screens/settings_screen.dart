import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';

class SettingsScreen extends StatefulWidget {
  final ApiService api;

  const SettingsScreen({super.key, required this.api});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  Map<String, dynamic>? _settings;
  List<Map<String, dynamic>> _installedModels = [];
  String? _selectedModel;
  String? _error;
  bool _loading = true;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _loadSettings();
  }

  Future<void> _loadSettings() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final results = await Future.wait<Map<String, dynamic>>([
        widget.api.getSettings(),
        widget.api.getModelCatalogue(),
      ]);
      final settings = results[0];
      final catalogue = results[1];
      final rawModels = catalogue['models'] as List? ?? const [];
      final installedModels = rawModels
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .where((item) =>
              item['installed'] == true &&
              item['tag'] is String &&
              (item['tag'] as String).isNotEmpty)
          .toList()
        ..sort((a, b) => (a['tag'] as String).compareTo(b['tag'] as String));

      final savedModel = settings['preferred_model']?.toString();
      final savedModelIsInstalled =
          installedModels.any((item) => item['tag'] == savedModel);

      if (!mounted) return;
      setState(() {
        _settings = settings;
        _installedModels = installedModels;
        _selectedModel = savedModelIsInstalled ? savedModel : null;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _savePreferredModel() async {
    final settings = _settings;
    final model = _selectedModel;
    if (settings == null || model == null || _saving) return;

    setState(() {
      _saving = true;
      _error = null;
    });

    try {
      // Preserve every other preference returned by the backend.
      final payload = Map<String, dynamic>.from(settings)
        ..['preferred_model'] = model;
      final saved = await widget.api.updateSettings(settings: payload);
      if (!mounted) return;
      setState(() => _settings = saved);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Preferred model saved.')),
      );
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final settings = _settings;
    final savedModel = settings?['preferred_model']?.toString();
    final selectedIsSaved = savedModel != null && savedModel == _selectedModel;
    final savedModelIsInstalled =
        _installedModels.any((item) => item['tag'] == savedModel);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Settings'),
        backgroundColor: const Color(0xFF1E3A8A),
        foregroundColor: Colors.white,
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null && settings == null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(Icons.error_outline, size: 36),
                        const SizedBox(height: 12),
                        Text(_error!, textAlign: TextAlign.center),
                        const SizedBox(height: 16),
                        FilledButton.icon(
                          onPressed: _loadSettings,
                          icon: const Icon(Icons.refresh),
                          label: const Text('Retry'),
                        ),
                      ],
                    ),
                  ),
                )
              : ListView(
                  padding: const EdgeInsets.all(20),
                  children: [
                    const Text(
                      'Local application preferences',
                      style:
                          TextStyle(fontSize: 20, fontWeight: FontWeight.bold),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      'These settings are saved on this computer and applied by the local research backend.',
                      style: TextStyle(color: Colors.grey.shade700),
                    ),
                    const SizedBox(height: 20),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Text(
                              'Preferred research model',
                              style: TextStyle(
                                  fontSize: 16, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 8),
                            Text(
                              savedModel == null
                                  ? 'No preferred model is currently saved.'
                                  : 'Currently saved: $savedModel',
                              style: TextStyle(color: Colors.grey.shade700),
                            ),
                            const SizedBox(height: 14),
                            if (!savedModelIsInstalled && savedModel != null)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 12),
                                child: Text(
                                  'The saved model is not currently installed. Download an approved model from Device compatibility, then select it here.',
                                  style: TextStyle(
                                    color: Theme.of(context).colorScheme.error,
                                  ),
                                ),
                              ),
                            if (_installedModels.isEmpty)
                              const Text(
                                'No approved catalogue models are installed. Open Device compatibility to check Ollama and download a suitable model.',
                              )
                            else
                              DropdownButtonFormField<String>(
                                initialValue: _selectedModel,
                                isExpanded: true,
                                decoration: const InputDecoration(
                                  border: OutlineInputBorder(),
                                  labelText: 'Installed local model',
                                ),
                                items: _installedModels.map((item) {
                                  final tag = item['tag'] as String;
                                  final name = item['name']?.toString() ?? tag;
                                  return DropdownMenuItem<String>(
                                    value: tag,
                                    child: Text('$name ($tag)'),
                                  );
                                }).toList(),
                                onChanged: _saving
                                    ? null
                                    : (value) =>
                                        setState(() => _selectedModel = value),
                              ),
                            const SizedBox(height: 8),
                            Text(
                              'Only approved models already installed in Ollama can be selected. Choosing a model here does not download it.',
                              style: TextStyle(
                                  color: Colors.grey.shade700, fontSize: 12),
                            ),
                            const SizedBox(height: 16),
                            FilledButton.icon(
                              onPressed: _saving ||
                                      _selectedModel == null ||
                                      selectedIsSaved
                                  ? null
                                  : _savePreferredModel,
                              icon: _saving
                                  ? const SizedBox(
                                      width: 16,
                                      height: 16,
                                      child: CircularProgressIndicator(
                                          strokeWidth: 2),
                                    )
                                  : const Icon(Icons.save_outlined),
                              label: Text(
                                  _saving ? 'Saving…' : 'Save preferred model'),
                            ),
                          ],
                        ),
                      ),
                    ),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            const Text(
                              'Other saved preferences',
                              style: TextStyle(
                                  fontSize: 15, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 10),
                            _preferenceRow(
                              'Maximum research subtasks',
                              settings?['max_subtasks']?.toString() ??
                                  'Unavailable',
                            ),
                            const SizedBox(height: 6),
                            _preferenceRow(
                              'Local web search',
                              settings?['searxng_enabled'] == true
                                  ? 'Enabled'
                                  : settings?['searxng_enabled'] == false
                                      ? 'Disabled'
                                      : 'Unavailable',
                            ),
                            const SizedBox(height: 8),
                            Text(
                              'Saving the preferred model keeps these preferences unchanged.',
                              style: TextStyle(
                                  color: Colors.grey.shade700, fontSize: 12),
                            ),
                          ],
                        ),
                      ),
                    ),
                    if (_error != null) ...[
                      const SizedBox(height: 8),
                      Text(
                        _error!,
                        style: TextStyle(
                            color: Theme.of(context).colorScheme.error),
                      ),
                    ],
                    Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton.icon(
                        onPressed: _loading || _saving ? null : _loadSettings,
                        icon: const Icon(Icons.refresh),
                        label: const Text('Refresh settings'),
                      ),
                    ),
                  ],
                ),
    );
  }

  Widget _preferenceRow(String label, String value) {
    return Row(
      children: [
        Expanded(child: Text(label)),
        const SizedBox(width: 12),
        Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
      ],
    );
  }
}
