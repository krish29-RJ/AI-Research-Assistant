import 'dart:async';

// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../services/api_service.dart';

const _brandBlue = Color(0xFF1E3A8A);
const _officialOllamaUrl = 'https://ollama.com/download';

/// Blocks access to the original research interface until the local runtime,
/// one approved Ollama model, and the local SearXNG component are available.
class FirstLaunchSetupScreen extends StatefulWidget {
  final ApiService api;
  final VoidCallback onReady;

  const FirstLaunchSetupScreen({
    super.key,
    required this.api,
    required this.onReady,
  });

  @override
  State<FirstLaunchSetupScreen> createState() => _FirstLaunchSetupScreenState();
}

class _FirstLaunchSetupScreenState extends State<FirstLaunchSetupScreen> {
  Map<String, dynamic>? _settings;
  Map<String, dynamic>? _ollamaStatus;
  Map<String, dynamic>? _modelCatalogue;
  Map<String, dynamic>? _searxngStatus;
  Map<String, dynamic>? _modelPull;
  Map<String, dynamic>? _searxngInstall;

  String? _selectedModel;
  String? _error;
  bool _checking = false;
  bool _startingOllama = false;
  bool _startingSearxng = false;
  bool _downloadingModel = false;
  bool _installingSearxng = false;
  bool _finishing = false;

  List<Map<String, dynamic>> get _models {
    final raw = _modelCatalogue?['models'];
    if (raw is! List) return const [];
    return raw
        .whereType<Map>()
        .map((item) => item.cast<String, dynamic>())
        .toList(growable: false);
  }

  bool get _ollamaInstalled => _ollamaStatus?['installed'] == true;
  bool get _ollamaOnline => _ollamaStatus?['api_online'] == true;
  bool get _searxngInstalled => _searxngStatus?['installed'] == true;
  bool get _searxngOnline => _searxngStatus?['api_online'] == true;
  bool get _searxngAvailable =>
      _searxngOnline ||
      (_searxngInstalled && _searxngStatus?['state'] == 'disabled');
  bool get _searxngIncomplete =>
      _searxngStatus?['state'] == 'runtime_incomplete';

  Map<String, dynamic>? get _selectedModelEntry {
    for (final model in _models) {
      if (model['tag'] == _selectedModel) return model;
    }
    return null;
  }

  bool get _selectedModelInstalled => _selectedModelEntry?['installed'] == true;

  bool get _allRequirementsReady =>
      _ollamaOnline && _selectedModelInstalled && _searxngAvailable;

  bool get _selectedModelIsPreferred =>
      _selectedModel != null && _selectedModel == _settings?['preferred_model'];

  bool get _canDownloadSelectedModel =>
      _ollamaOnline &&
      _selectedModelEntry != null &&
      !_selectedModelInstalled &&
      _selectedModelEntry?['recommended_for_current_device'] == true &&
      !_downloadingModel;

  @override
  void initState() {
    super.initState();
    _refreshStatuses();
  }

  @override
  void dispose() {
    super.dispose();
  }

  void _setError(Object error) {
    if (!mounted) return;
    setState(() => _error = error.toString());
  }

  Future<void> _refreshStatuses({bool allowAutomaticContinue = true}) async {
    if (_checking ||
        _startingOllama ||
        _startingSearxng ||
        _downloadingModel ||
        _installingSearxng ||
        _finishing) {
      return;
    }

    setState(() {
      _checking = true;
      _error = null;
    });

    var shouldAutomaticallyContinue = false;
    try {
      final settings = await widget.api.getSettings();
      final ollama = await widget.api.getOllamaRuntimeStatus();
      Map<String, dynamic>? catalogue;
      if (ollama['api_online'] == true) {
        catalogue = await widget.api.getModelCatalogue();
      }
      final searxng = await widget.api.getSearxngRuntimeStatus();

      final availableModels = catalogue == null
          ? <Map<String, dynamic>>[]
          : (catalogue['models'] as List? ?? const [])
              .whereType<Map>()
              .map((item) => item.cast<String, dynamic>())
              .toList();
      final installed =
          availableModels.where((item) => item['installed'] == true).toList();
      final preferred = settings['preferred_model']?.toString();

      String? selected;
      if (installed.any((item) => item['tag'] == preferred)) {
        selected = preferred;
      } else if (installed.isNotEmpty) {
        final hardwareFit = installed.where(
          (item) => item['recommended_for_current_device'] == true,
        );
        selected = (hardwareFit.isNotEmpty
                ? hardwareFit.first
                : installed.first)['tag']
            ?.toString();
      } else {
        final recommended = availableModels.where(
          (item) => item['recommended_for_current_device'] == true,
        );
        if (recommended.isNotEmpty) {
          selected = recommended.first['tag']?.toString();
        }
      }

      if (!mounted) return;
      setState(() {
        _settings = settings;
        _ollamaStatus = ollama;
        _modelCatalogue = catalogue;
        _searxngStatus = searxng;
        _selectedModel = selected;
        _checking = false;
        _error = null;
      });

      shouldAutomaticallyContinue = allowAutomaticContinue &&
          ollama['api_online'] == true &&
          installed.any((item) => item['tag'] == preferred) &&
          (searxng['api_online'] == true ||
              (searxng['installed'] == true && searxng['state'] == 'disabled'));
    } catch (error) {
      debugPrint('Initial component check failed: $error');
      if (!mounted) return;
      setState(() {
        _checking = false;
        _error = error.toString();
      });
    }

    if (shouldAutomaticallyContinue && mounted) {
      await _completeSetup();
    }
  }

  Future<void> _openOllamaDownload() async {
    final uri = Uri.parse(_officialOllamaUrl);
    try {
      final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
      if (!opened) {
        throw StateError('Could not open the official Ollama download page.');
      }
    } catch (error) {
      _setError(error);
    }
  }

  Future<void> _startOllama() async {
    setState(() {
      _startingOllama = true;
      _error = null;
    });
    try {
      await widget.api.startLocalOllama();
      if (mounted) setState(() => _startingOllama = false);
      await _refreshAfterOperation();
    } catch (error) {
      _setError(error);
    } finally {
      if (mounted) setState(() => _startingOllama = false);
    }
  }

  Future<void> _startSearxng() async {
    setState(() {
      _startingSearxng = true;
      _error = null;
    });
    try {
      await widget.api.startLocalSearxng();
      if (mounted) setState(() => _startingSearxng = false);
      await _refreshAfterOperation();
    } catch (error) {
      _setError(error);
    } finally {
      if (mounted) setState(() => _startingSearxng = false);
    }
  }

  Future<void> _refreshAfterOperation() async {
    if (!mounted) return;
    await _refreshStatuses(allowAutomaticContinue: true);
  }

  Future<bool> _confirm({
    required String title,
    required String message,
    required String approveLabel,
  }) async {
    return await showDialog<bool>(
          context: context,
          builder: (dialogContext) => AlertDialog(
            title: Text(title),
            content: Text(message),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(dialogContext, true),
                child: Text(approveLabel),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _installSearxng() async {
    final approved = await _confirm(
      title: 'Install local SearXNG?',
      message:
          'This downloads the pinned SearXNG source and its dependencies into this user account. It uses local storage and does not require Docker or administrator access.',
      approveLabel: 'Approve installation',
    );
    if (!approved || !mounted) return;

    setState(() {
      _installingSearxng = true;
      _error = null;
      _searxngInstall = {
        'state': 'preparing',
        'stage': 'Preparing local installation',
        'progress_percent': 0,
      };
    });

    try {
      final started = await widget.api.installLocalSearxng(approved: true);
      if (started['action'] == 'already_installed') {
        if (mounted) setState(() => _installingSearxng = false);
        await _refreshStatuses(allowAutomaticContinue: true);
        return;
      }
      final initial = started['installation'];
      if (initial is Map) {
        setState(() => _searxngInstall = initial.cast<String, dynamic>());
      }

      final terminalStates = {
        'completed',
        'failed',
        'cancelled',
        'installed_not_started',
        'service_start_failed',
      };
      while (mounted) {
        await Future<void>.delayed(const Duration(seconds: 2));
        final status = await widget.api.getSearxngRuntimeStatus();
        final install = status['installation_state'];
        final installMap = install is Map
            ? install.cast<String, dynamic>()
            : <String, dynamic>{};
        setState(() {
          _searxngStatus = status;
          _searxngInstall = installMap.isEmpty ? _searxngInstall : installMap;
        });
        final state = installMap['state']?.toString();
        if ((status['installed'] == true && status['api_online'] == true) ||
            (state != null && terminalStates.contains(state))) {
          break;
        }
      }
      if (mounted) setState(() => _installingSearxng = false);
      await _refreshStatuses(allowAutomaticContinue: true);
    } catch (error) {
      _setError(error);
    } finally {
      if (mounted) setState(() => _installingSearxng = false);
    }
  }

  Future<void> _downloadSelectedModel() async {
    final model = _selectedModelEntry;
    if (model == null || !_canDownloadSelectedModel) return;
    final tag = model['tag']?.toString();
    if (tag == null || tag.isEmpty) return;

    final approved = await _confirm(
      title: 'Download ${model['name'] ?? tag}?',
      message:
          'Download $tag using your local Ollama service? Approximate download: ${model['approximate_download_size'] ?? 'unknown'}. The compatibility check requires at least ${model['minimum_available_memory_gb'] ?? '?'} GB of available RAM and ${model['minimum_free_disk_gb'] ?? '?'} GB of free storage.',
      approveLabel: 'Approve download',
    );
    if (!approved || !mounted) return;

    setState(() {
      _downloadingModel = true;
      _error = null;
      _modelPull = {
        'model': tag,
        'state': 'starting',
        'status': 'Preparing local model download…',
      };
    });

    try {
      final result = await widget.api.startModelPull(
        model: tag,
        approved: true,
      );
      if (result['action'] == 'already_installed') {
        if (mounted) setState(() => _downloadingModel = false);
        await _refreshStatuses(allowAutomaticContinue: true);
        return;
      }

      final initial = result['job'];
      if (initial is Map) {
        setState(() => _modelPull = initial.cast<String, dynamic>());
      }
      final jobId =
          (initial is Map ? initial['job_id'] : result['job_id'])?.toString();
      if (jobId == null || jobId.isEmpty) {
        throw StateError('The local model download did not return a job ID.');
      }

      const activeStates = {
        'starting',
        'downloading',
        'verifying',
        'cancelling'
      };
      while (mounted) {
        await Future<void>.delayed(const Duration(seconds: 1));
        final job = await widget.api.getModelPullStatus(jobId);
        setState(() => _modelPull = job);
        final state = job['state']?.toString();
        if (state == 'completed' ||
            state == 'failed' ||
            state == 'cancelled' ||
            (state != null && !activeStates.contains(state))) {
          break;
        }
      }
      if (mounted) setState(() => _downloadingModel = false);
      // Once the pull finishes, re-check every prerequisite. If the preferred
      // model is now installed and SearXNG is ready, proceed without trapping
      // the user on a completed setup screen.
      await _refreshStatuses(allowAutomaticContinue: true);
    } catch (error) {
      _setError(error);
    } finally {
      if (mounted) setState(() => _downloadingModel = false);
    }
  }

  Future<void> _cancelModelDownload() async {
    final jobId = _modelPull?['job_id']?.toString();
    if (jobId == null || jobId.isEmpty) return;
    try {
      final status = await widget.api.cancelModelPull(jobId);
      if (mounted) setState(() => _modelPull = status);
    } catch (error) {
      _setError(error);
    }
  }

  Future<void> _completeSetup() async {
    if (!_allRequirementsReady || _selectedModel == null || _finishing) return;
    setState(() {
      _finishing = true;
      _error = null;
    });
    try {
      if (_selectedModel != _settings?['preferred_model']) {
        final settings = Map<String, dynamic>.from(_settings ?? {});
        settings['preferred_model'] = _selectedModel;
        _settings = await widget.api.updateSettings(settings: settings);
      }
      if (mounted) widget.onReady();
    } catch (error) {
      if (mounted) {
        setState(() {
          _finishing = false;
          _error = 'Could not save the selected local model: $error';
        });
      }
    }
  }

  String get _ollamaLabel {
    if (_ollamaStatus == null) return 'Not checked';
    if (_ollamaOnline) return 'Connected';
    if (_ollamaInstalled) return 'Installed · not running';
    return 'Not installed';
  }

  String get _modelLabel {
    if (!_ollamaOnline) return 'Waiting for Ollama';
    if (_selectedModelInstalled) return 'Model installed';
    if (_selectedModel != null) return 'Model required';
    return 'No compatible model selected';
  }

  String get _searxngLabel {
    if (_searxngStatus == null) return 'Not checked';
    if (_searxngOnline) return 'Running';
    if (_searxngInstalled) {
      return _searxngStatus?['enabled'] == false
          ? 'Installed · disabled in preferences'
          : 'Installed · not running';
    }
    if (_searxngIncomplete) return 'Installation needs repair';
    return 'Not installed';
  }

  Widget _statusCard({
    required IconData icon,
    required String title,
    required String status,
    required String description,
    required Widget details,
    bool ready = false,
  }) {
    return Card(
      margin: EdgeInsets.zero,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: BorderSide(color: Colors.blueGrey.shade100),
      ),
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(icon, color: _brandBlue, size: 22),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    title,
                    style: const TextStyle(
                      fontSize: 16,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                _statusPill(status, ready: ready),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              description,
              style: TextStyle(color: Colors.blueGrey.shade700, height: 1.4),
            ),
            const SizedBox(height: 12),
            details,
          ],
        ),
      ),
    );
  }

  Widget _statusPill(String text, {required bool ready}) {
    final background =
        ready ? const Color(0xFFDCFCE7) : const Color(0xFFFEF3C7);
    final foreground =
        ready ? const Color(0xFF166534) : const Color(0xFF92400E);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: background,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        text,
        style: TextStyle(
          color: foreground,
          fontSize: 11,
          fontWeight: FontWeight.w700,
        ),
      ),
    );
  }

  Widget _ollamaDetails() {
    if (_checking) return const LinearProgressIndicator();
    if (!_ollamaInstalled) {
      return Wrap(
        spacing: 10,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          OutlinedButton.icon(
            onPressed: _openOllamaDownload,
            icon: const Icon(Icons.open_in_new),
            label: const Text('Install Ollama'),
          ),
          TextButton(
            onPressed: _refreshStatuses,
            child: const Text('Recheck'),
          ),
        ],
      );
    }
    if (!_ollamaOnline) {
      return Wrap(
        spacing: 10,
        runSpacing: 8,
        children: [
          FilledButton.tonalIcon(
            onPressed: _startingOllama ? null : _startOllama,
            icon: _startingOllama
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.play_arrow),
            label: Text(_startingOllama ? 'Starting Ollama…' : 'Start Ollama'),
          ),
          TextButton(
            onPressed: _checking ? null : _refreshStatuses,
            child: const Text('Recheck'),
          ),
        ],
      );
    }
    return Row(
      children: [
        const Icon(Icons.check_circle, color: Colors.green, size: 18),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            _ollamaStatus?['message']?.toString() ??
                'Connected to the local Ollama service. Existing models will be reused.',
          ),
        ),
      ],
    );
  }

  Widget _modelDetails() {
    if (!_ollamaOnline) {
      return const Text(
          'Start or install Ollama to inspect your existing models.');
    }
    if (_modelCatalogue == null) {
      return const Text(
          'The local Ollama model catalogue could not be loaded.');
    }
    if (_models.isEmpty) {
      return const Text(
          'No approved local model choices are currently available.');
    }

    final selected = _selectedModelEntry;
    final isRecommended = selected?['recommended_for_current_device'] == true;
    final jobState = _modelPull?['state']?.toString();
    final progress = _modelPull?['layer_progress_percent'];
    final progressValue =
        progress is num ? progress.toDouble().clamp(0, 100) : null;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        DropdownButtonFormField<String>(
          initialValue: _selectedModel,
          isExpanded: true,
          decoration: const InputDecoration(
            border: OutlineInputBorder(),
            labelText: 'Choose a compatible local AI model',
          ),
          items: _models.map((model) {
            final tag = model['tag']?.toString() ?? '';
            final installed = model['installed'] == true;
            final recommended = model['recommended_for_current_device'] == true;
            final state = installed
                ? (recommended
                    ? 'Installed · recommended'
                    : 'Installed · memory warning')
                : recommended
                    ? 'Available to download'
                    : 'Not recommended for this device';
            return DropdownMenuItem<String>(
              value: tag,
              enabled: installed || recommended,
              child: Text(
                '${model['name'] ?? tag} — $state',
                overflow: TextOverflow.ellipsis,
              ),
            );
          }).toList(),
          onChanged: _downloadingModel
              ? null
              : (value) => setState(() => _selectedModel = value),
        ),
        if (selected != null) ...[
          const SizedBox(height: 9),
          Text(
            'Model tag: ${selected['tag']} · Download: ${selected['approximate_download_size'] ?? 'already installed'}',
            style: TextStyle(color: Colors.blueGrey.shade700, fontSize: 12),
          ),
          if (selected['installed'] == true && !isRecommended) ...[
            const SizedBox(height: 7),
            const Text(
              'This model is already installed, but current available memory is below the app’s preferred threshold. You can still use it; performance may be slower or memory pressure may increase.',
              style: TextStyle(
                  color: Color(0xFF92400E), fontSize: 12, height: 1.4),
            ),
          ],
        ],
        if (_downloadingModel || jobState != null) ...[
          const SizedBox(height: 12),
          Text(_modelPull?['status']?.toString() ?? 'Preparing model…'),
          if (progressValue != null) ...[
            const SizedBox(height: 6),
            LinearProgressIndicator(value: progressValue / 100),
            const SizedBox(height: 4),
            Text('${progressValue.round()}%'),
          ] else if (_downloadingModel) ...[
            const SizedBox(height: 6),
            const LinearProgressIndicator(),
          ],
          if (_downloadingModel && _modelPull?['job_id'] != null)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                onPressed: _cancelModelDownload,
                icon: const Icon(Icons.cancel_outlined),
                label: const Text('Cancel download'),
              ),
            ),
        ],
        const SizedBox(height: 12),
        Wrap(
          spacing: 10,
          runSpacing: 8,
          children: [
            if (_canDownloadSelectedModel)
              OutlinedButton.icon(
                onPressed: _downloadSelectedModel,
                icon: const Icon(Icons.download),
                label: const Text('Download model'),
              ),
            if (_checking)
              const SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
          ],
        ),
        if (_selectedModelInstalled && _selectedModelIsPreferred)
          const Row(
            children: [
              Icon(Icons.check_circle, color: Colors.green, size: 18),
              SizedBox(width: 8),
              Text('Your preferred model is installed and ready.'),
            ],
          ),
      ],
    );
  }

  Widget _searxngDetails() {
    if (_checking) return const LinearProgressIndicator();

    final state = _searxngStatus?['state']?.toString();
    if (state == 'installed_not_running') {
      return Wrap(
        spacing: 10,
        runSpacing: 8,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          FilledButton.tonalIcon(
            onPressed: _startingSearxng ? null : _startSearxng,
            icon: _startingSearxng
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.play_arrow),
            label:
                Text(_startingSearxng ? 'Starting service…' : 'Start service'),
          ),
          TextButton(
            onPressed: _checking ? null : _refreshStatuses,
            child: const Text('Recheck'),
          ),
        ],
      );
    }

    if (_searxngAvailable) {
      return Row(
        children: [
          const Icon(Icons.check_circle, color: Colors.green, size: 18),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              _searxngStatus?['message']?.toString() ??
                  'Local SearXNG is installed and available.',
            ),
          ),
        ],
      );
    }

    if (_searxngIncomplete) {
      return Text(
        _searxngStatus?['message']?.toString() ??
            'SearXNG source exists, but its local Python runtime is incomplete. Existing files will not be overwritten automatically.',
        style: const TextStyle(color: Color(0xFF92400E)),
      );
    }

    return Wrap(
      spacing: 10,
      runSpacing: 8,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        FilledButton.tonalIcon(
          onPressed: _installingSearxng ? null : _installSearxng,
          icon: _installingSearxng
              ? const SizedBox(
                  width: 16,
                  height: 16,
                  child: CircularProgressIndicator(strokeWidth: 2),
                )
              : const Icon(Icons.download),
          label: Text(
            _installingSearxng ? 'Installing SearXNG…' : 'Install SearXNG',
          ),
        ),
        TextButton(
          onPressed: _checking || _installingSearxng ? null : _refreshStatuses,
          child: const Text('Recheck'),
        ),
      ],
    );
  }

  Widget _requirementRow(String title, bool ready) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 7),
      child: Row(
        children: [
          Icon(
            ready ? Icons.check_circle : Icons.radio_button_unchecked,
            size: 17,
            color: ready ? Colors.green : Colors.blueGrey.shade400,
          ),
          const SizedBox(width: 9),
          Text(title, style: TextStyle(color: Colors.blueGrey.shade800)),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final ollamaReady = _ollamaOnline;
    final modelReady = _selectedModelInstalled;
    final searxngReady = _searxngAvailable;
    final allReady = _allRequirementsReady;

    return Scaffold(
      backgroundColor: const Color(0xFFF8FAFC),
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 760),
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Row(
                    children: [
                      Icon(Icons.auto_awesome, size: 30, color: _brandBlue),
                      SizedBox(width: 12),
                      Text(
                        'AI Research Assistant',
                        style: TextStyle(
                            fontSize: 22, fontWeight: FontWeight.w800),
                      ),
                    ],
                  ),
                  const SizedBox(height: 28),
                  const Text(
                    'Prepare your local research environment',
                    style: TextStyle(fontSize: 25, fontWeight: FontWeight.w800),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Before opening the research workspace, this app checks Ollama, an installed AI model and your local SearXNG service. Existing installations and models are reused.',
                    style:
                        TextStyle(color: Colors.blueGrey.shade700, height: 1.5),
                  ),
                  const SizedBox(height: 18),
                  if (_checking) ...[
                    const LinearProgressIndicator(),
                    const SizedBox(height: 8),
                    Text('Checking local components…',
                        style: TextStyle(color: Colors.blueGrey.shade600)),
                    const SizedBox(height: 18),
                  ],
                  _statusCard(
                    icon: Icons.memory_outlined,
                    title: 'Ollama local runtime',
                    status: _ollamaLabel,
                    ready: ollamaReady,
                    description:
                        'The AI model runs on your computer through your existing Ollama installation. The app will not replace it.',
                    details: _ollamaDetails(),
                  ),
                  const SizedBox(height: 14),
                  _statusCard(
                    icon: Icons.psychology_outlined,
                    title: 'Local AI model',
                    status: _modelLabel,
                    ready: modelReady,
                    description:
                        'An installed model from the app’s compatible catalogue is required. Existing models are detected before any download is offered.',
                    details: _modelDetails(),
                  ),
                  const SizedBox(height: 14),
                  _statusCard(
                    icon: Icons.travel_explore_outlined,
                    title: 'Local SearXNG service',
                    status: _searxngLabel,
                    ready: searxngReady,
                    description:
                        'SearXNG provides general web search locally. Installation downloads the pinned source and dependencies into this user account.',
                    details: _searxngDetails(),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 14),
                    Container(
                      width: double.infinity,
                      padding: const EdgeInsets.all(12),
                      decoration: BoxDecoration(
                        color: const Color(0xFFFEF2F2),
                        borderRadius: BorderRadius.circular(10),
                        border: Border.all(color: const Color(0xFFFECACA)),
                      ),
                      child: Text(
                        _error!,
                        style: const TextStyle(color: Color(0xFF991B1B)),
                      ),
                    ),
                  ],
                  if (_searxngInstall != null && _installingSearxng) ...[
                    const SizedBox(height: 12),
                    Text(
                      _searxngInstall?['stage']?.toString() ??
                          'Installing SearXNG…',
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                    if (_searxngInstall?['progress_percent'] is num) ...[
                      const SizedBox(height: 6),
                      LinearProgressIndicator(
                        value: ((_searxngInstall!['progress_percent'] as num)
                                    .toDouble() /
                                100)
                            .clamp(0, 1),
                      ),
                    ],
                    const SizedBox(height: 6),
                    Text(
                      'The installation runs locally. Closing the app safely cancels an unfinished installation and rolls back temporary files.',
                      style: TextStyle(
                          color: Colors.blueGrey.shade600, fontSize: 12),
                    ),
                  ],
                  const SizedBox(height: 18),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(16),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      border: Border.all(color: Colors.blueGrey.shade100),
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'Startup checklist',
                          style: TextStyle(fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 12),
                        _requirementRow('Ollama is running', ollamaReady),
                        _requirementRow(
                            'A compatible AI model is installed', modelReady),
                        _requirementRow('SearXNG is installed', searxngReady),
                      ],
                    ),
                  ),
                  const SizedBox(height: 18),
                  Row(
                    children: [
                      OutlinedButton.icon(
                        onPressed:
                            _checking || _installingSearxng || _downloadingModel
                                ? null
                                : _refreshStatuses,
                        icon: const Icon(Icons.refresh),
                        label: const Text('Check again'),
                      ),
                      const Spacer(),
                      if (allReady && !_selectedModelIsPreferred)
                        FilledButton.icon(
                          onPressed: _finishing ||
                                  _installingSearxng ||
                                  _downloadingModel
                              ? null
                              : () => _completeSetup(),
                          icon: _finishing
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child:
                                      CircularProgressIndicator(strokeWidth: 2),
                                )
                              : const Icon(Icons.arrow_forward),
                          label: Text(
                            _finishing
                                ? 'Opening workspace…'
                                : 'Continue with ${_selectedModel ?? 'installed model'}',
                          ),
                        ),
                      if (allReady && _selectedModelIsPreferred)
                        const Chip(
                          avatar:
                              Icon(Icons.check, color: Colors.green, size: 18),
                          label: Text('All requirements ready'),
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
