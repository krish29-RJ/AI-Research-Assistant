import 'dart:async';

// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';

import '../services/api_service.dart';
import '../services/device_assessment_service.dart';
import 'package:url_launcher/url_launcher.dart';

class DeviceAssessmentScreen extends StatefulWidget {
  final ApiService api;

  const DeviceAssessmentScreen({super.key, required this.api});

  @override
  State<DeviceAssessmentScreen> createState() => _DeviceAssessmentScreenState();
}

class _DeviceAssessmentScreenState extends State<DeviceAssessmentScreen> {
  final DeviceAssessmentService _scanner = DeviceAssessmentService();
  Map<String, dynamic>? _localScan;
  Map<String, dynamic>? _detailedAssessment;
  Map<String, dynamic>? _benchmark;
  Map<String, dynamic>? _ollamaRuntime;
  Map<String, dynamic>? _searxngRuntime;
  Map<String, dynamic>? _modelCatalogue;
  Map<String, dynamic>? _pullJob;
  Timer? _pullPollTimer;
  Timer? _searxngPollTimer;
  bool _pollingPull = false;
  bool _startingPull = false;
  bool _cancellingPull = false;
  bool _managingSearxng = false;
  String? _searxngError;
  String? _modelError;
  String? _selectedModel;
  String? _scanError;
  String? _backendError;
  bool _scanning = false;
  bool _loadingDetailed = false;
  bool _benchmarking = false;
  bool _managingOllama = false;
  String? _ollamaError;

  @override
  void initState() {
    super.initState();
    _scanDevice();
  }

  Future<void> _scanDevice() async {
    setState(() {
      _scanning = true;
      _scanError = null;
      _localScan = null;
    });
    try {
      final result = await _scanner.scan();
      if (!mounted) return;
      setState(() => _localScan = result);
    } catch (error) {
      if (!mounted) return;
      setState(() => _scanError = error.toString());
    } finally {
      if (mounted) setState(() => _scanning = false);
    }
  }

  Future<void> _loadDetailedAssessment() async {
    setState(() {
      _loadingDetailed = true;
      _backendError = null;
      _benchmark = null;
    });
    try {
      final result = await widget.api.getDeviceAssessment();
      Map<String, dynamic>? runtimeStatus;
      Map<String, dynamic>? modelCatalogue;
      Map<String, dynamic>? currentPull;
      Map<String, dynamic>? searxngStatus;
      String? runtimeError;
      String? searxngError;
      try {
        runtimeStatus = await widget.api.getOllamaRuntimeStatus();
      } catch (error) {
        runtimeError = error.toString();
      }
      try {
        modelCatalogue = await widget.api.getModelCatalogue();
      } catch (error) {
        runtimeError ??= error.toString();
      }
      try {
        currentPull = await widget.api.getCurrentModelPull();
      } catch (error) {
        runtimeError ??= error.toString();
      }
      try {
        searxngStatus = await widget.api.getSearxngRuntimeStatus();
      } catch (error) {
        searxngError = error.toString();
      }
      if (!mounted) return;
      final ollama = (result['ollama'] as Map?)?.cast<String, dynamic>() ?? {};
      final installed = (ollama['installed_models'] as List?) ?? [];
      final modelNames = installed
          .whereType<Map>()
          .map((item) => item['name']?.toString())
          .whereType<String>()
          .toList();
      setState(() {
        _detailedAssessment = result;
        _ollamaRuntime = runtimeStatus;
        _searxngRuntime = searxngStatus;
        _searxngError = searxngError;
        _modelCatalogue = modelCatalogue;
        _pullJob = currentPull;
        _ollamaError = runtimeError;
        _selectedModel = modelNames.isEmpty ? null : modelNames.first;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _backendError = error.toString());
    } finally {
      if (mounted) setState(() => _loadingDetailed = false);
      _syncPullPolling();
    }
  }

  @override
  void dispose() {
    _pullPollTimer?.cancel();
    _searxngPollTimer?.cancel();
    super.dispose();
  }

  bool get _pullIsActive {
    final state = _pullJob?['state']?.toString();
    return state == 'starting' ||
        state == 'downloading' ||
        state == 'verifying' ||
        state == 'cancelling';
  }

  void _syncPullPolling() {
    if (_pullIsActive && _pullPollTimer == null) {
      _pullPollTimer =
          Timer.periodic(const Duration(seconds: 1), (_) => _pollModelPull());
    } else if (!_pullIsActive) {
      _pullPollTimer?.cancel();
      _pullPollTimer = null;
    }
  }

  Future<void> _pollModelPull() async {
    final jobId = _pullJob?['job_id']?.toString();
    if (!mounted || jobId == null || _pollingPull) return;
    _pollingPull = true;
    try {
      final status = await widget.api.getModelPullStatus(jobId);
      if (!mounted) return;
      setState(() => _pullJob = status);
      if (status['state'] == 'completed') {
        _pullPollTimer?.cancel();
        _pullPollTimer = null;
        await _loadDetailedAssessment();
      } else if (status['state'] == 'failed' ||
          status['state'] == 'cancelled') {
        _pullPollTimer?.cancel();
        _pullPollTimer = null;
      }
    } catch (error) {
      if (mounted) setState(() => _modelError = error.toString());
    } finally {
      _pollingPull = false;
      _syncPullPolling();
    }
  }

  Future<void> _confirmAndDownloadModel(Map item) async {
    final model = item['ollama_tag']?.toString();
    if (model == null || model.isEmpty) return;
    if (_ollamaRuntime?['api_online'] != true) {
      setState(() => _modelError =
          'Start the local Ollama service before downloading a model.');
      return;
    }
    final catalog = _modelCatalogue ?? {};
    final freeDisk = catalog['free_disk_gb']?.toString() ?? 'unknown';
    final availableMemory =
        catalog['available_memory_gb']?.toString() ?? 'unknown';
    final storagePath = catalog['storage_path']?.toString() ??
        'Ollama-managed local model folder';
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text('Download $model?'),
        content: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                  'Approximate download: ${item['approximate_download_size'] ?? 'unknown'}'),
              Text(
                  'Minimum free disk space: ${item['minimum_free_disk_gb'] ?? 'unknown'} GB'),
              Text('Currently available on model-storage volume: $freeDisk GB'),
              Text('Currently available RAM: $availableMemory GB'),
              const SizedBox(height: 8),
              const Text(
                  'The download will be handled by your local Ollama service and stored in its model directory:'),
              const SizedBox(height: 4),
              SelectableText(storagePath, style: const TextStyle(fontSize: 12)),
              const SizedBox(height: 10),
              const Text(
                  'This requires an internet connection. Your private PDFs and research history are not uploaded as part of this model download.'),
              const SizedBox(height: 10),
              const Text(
                  'Ollama will verify downloaded model layers using SHA-256 before the app marks the model as verified.'),
            ],
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('Cancel')),
          FilledButton(
              onPressed: () => Navigator.pop(dialogContext, true),
              child: const Text('Approve download')),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    await _startModelPull(model);
  }

  Future<void> _startModelPull(String model) async {
    setState(() {
      _startingPull = true;
      _modelError = null;
    });
    try {
      final result =
          await widget.api.startModelPull(model: model, approved: true);
      if (!mounted) return;
      if (result['action'] == 'already_installed') {
        ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(content: Text('This model is already installed.')));
        await _loadDetailedAssessment();
        return;
      }
      final job = (result['job'] as Map?)?.cast<String, dynamic>();
      setState(() => _pullJob = job);
      _syncPullPolling();
    } catch (error) {
      if (mounted) setState(() => _modelError = error.toString());
    } finally {
      if (mounted) setState(() => _startingPull = false);
    }
  }

  Future<void> _cancelModelPull() async {
    final jobId = _pullJob?['job_id']?.toString();
    if (jobId == null) return;
    setState(() {
      _cancellingPull = true;
      _modelError = null;
    });
    try {
      final result = await widget.api.cancelModelPull(jobId);
      if (!mounted) return;
      setState(() => _pullJob = result);
      _syncPullPolling();
    } catch (error) {
      if (mounted) setState(() => _modelError = error.toString());
    } finally {
      if (mounted) setState(() => _cancellingPull = false);
    }
  }

  Future<void> _refreshModelCatalogue() async {
    try {
      final result = await widget.api.getModelCatalogue();
      if (!mounted) return;
      setState(() => _modelCatalogue = result);
    } catch (error) {
      if (mounted) setState(() => _modelError = error.toString());
    }
  }

  bool get _searxngInstallActive {
    final state =
        (_searxngRuntime?['installation_state'] as Map?)?['state']?.toString();
    return state == 'preparing' ||
        state == 'downloading' ||
        state == 'extracting' ||
        state == 'creating_environment' ||
        state == 'installing_dependencies' ||
        state == 'configuring' ||
        state == 'installed';
  }

  bool get _searxngInstallHasStatus {
    final state =
        (_searxngRuntime?['installation_state'] as Map?)?['state']?.toString();
    return _searxngInstallActive ||
        const {
          'completed',
          'failed',
          'cancelled',
          'installed_not_started',
          'service_start_failed',
        }.contains(state);
  }

  void _syncSearxngPolling() {
    if (_searxngInstallActive && _searxngPollTimer == null) {
      _searxngPollTimer = Timer.periodic(
        const Duration(seconds: 1),
        (_) => _pollSearxngInstallation(),
      );
    } else if (!_searxngInstallActive) {
      _searxngPollTimer?.cancel();
      _searxngPollTimer = null;
    }
  }

  Future<void> _pollSearxngInstallation() async {
    if (!mounted || _managingSearxng) return;
    _managingSearxng = true;
    try {
      final status = await widget.api.getSearxngRuntimeStatus();
      if (!mounted) return;
      setState(() => _searxngRuntime = status);
      if (!_searxngInstallActive) {
        _searxngPollTimer?.cancel();
        _searxngPollTimer = null;
      }
    } catch (error) {
      if (mounted) setState(() => _searxngError = error.toString());
    } finally {
      _managingSearxng = false;
      _syncSearxngPolling();
    }
  }

  Future<void> _refreshSearxngRuntime() async {
    setState(() {
      _managingSearxng = true;
      _searxngError = null;
    });
    try {
      final status = await widget.api.getSearxngRuntimeStatus();
      if (!mounted) return;
      setState(() => _searxngRuntime = status);
    } catch (error) {
      if (mounted) setState(() => _searxngError = error.toString());
    } finally {
      if (mounted) setState(() => _managingSearxng = false);
      _syncSearxngPolling();
    }
  }

  Future<void> _confirmAndInstallSearxng() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Install local SearXNG?'),
        content: const SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                  'This downloads a pinned SearXNG source revision and its Python dependencies into this user account’s application-data folder.'),
              SizedBox(height: 10),
              Text(
                  'The installation creates a private Python environment and a local settings file. It does not install system packages, request administrator access, use Docker, or change your system services.'),
              SizedBox(height: 10),
              Text(
                  'The service binds only to 127.0.0.1. Searches contact external search engines over the internet, but the SearXNG service itself runs on this computer.'),
              SizedBox(height: 10),
              Text(
                  'Requirements: internet for this one-time setup and Python 3.10–3.13. The native Waitress server is an experimental compatibility route; upstream officially documents Granian only for its container installation.'),
              SizedBox(height: 10),
              Text(
                  'Windows and Linux still need physical-machine validation before this installation can be called supported.'),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Approve local installation'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() {
      _managingSearxng = true;
      _searxngError = null;
    });
    try {
      final result = await widget.api.installLocalSearxng(approved: true);
      if (!mounted) return;
      final installation =
          (result['installation'] as Map?)?.cast<String, dynamic>();
      setState(() {
        _searxngRuntime = {
          ...?_searxngRuntime,
          'installation_state': installation,
          'state': 'installation_in_progress',
        };
      });
      _syncSearxngPolling();
    } catch (error) {
      if (mounted) setState(() => _searxngError = error.toString());
    } finally {
      if (mounted) setState(() => _managingSearxng = false);
    }
  }

  Future<void> _manageSearxng({required bool start}) async {
    setState(() {
      _managingSearxng = true;
      _searxngError = null;
    });
    try {
      final status = await widget.api.setSearxngEnabled(enabled: start);
      if (!mounted) return;
      setState(() => _searxngRuntime = status);
    } catch (error) {
      if (mounted) setState(() => _searxngError = error.toString());
    } finally {
      if (mounted) setState(() => _managingSearxng = false);
      _syncSearxngPolling();
    }
  }

  Future<void> _refreshOllamaRuntime() async {
    setState(() {
      _managingOllama = true;
      _ollamaError = null;
    });
    try {
      final status = await widget.api.getOllamaRuntimeStatus();
      if (!mounted) return;
      setState(() => _ollamaRuntime = status);
    } catch (error) {
      if (!mounted) return;
      setState(() => _ollamaError = error.toString());
    } finally {
      if (mounted) setState(() => _managingOllama = false);
    }
  }

  Future<void> _manageOllama({required bool start}) async {
    setState(() {
      _managingOllama = true;
      _ollamaError = null;
    });
    try {
      final status = start
          ? await widget.api.startLocalOllama()
          : await widget.api.stopLocalOllama();
      if (!mounted) return;
      setState(() => _ollamaRuntime = status);
      await _loadDetailedAssessment();
    } catch (error) {
      if (!mounted) return;
      setState(() => _ollamaError = error.toString());
    } finally {
      if (mounted) setState(() => _managingOllama = false);
    }
  }

  Future<void> _openOfficialOllamaDownload() async {
    final uri = Uri.parse('https://ollama.com/download');
    final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
    if (!opened && mounted) {
      setState(() => _ollamaError =
          'Could not open the official Ollama download page. Visit https://ollama.com/download manually.');
    }
  }

  Future<void> _runBenchmark() async {
    final model = _selectedModel;
    if (model == null) return;
    setState(() {
      _benchmarking = true;
      _benchmark = null;
    });
    try {
      final result = await widget.api.benchmarkInstalledModel(model: model);
      if (!mounted) return;
      setState(() => _benchmark = result);
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Benchmark failed: $error')),
      );
    } finally {
      if (mounted) setState(() => _benchmarking = false);
    }
  }

  String _formatBytes(dynamic value) {
    final bytes = value is num ? value.toDouble() : 0.0;
    if (bytes <= 0) return 'Unavailable';
    final gb = bytes / (1024 * 1024 * 1024);
    return '${gb.toStringAsFixed(1)} GB';
  }

  @override
  Widget build(BuildContext context) {
    final local = _localScan;
    final hardware =
        (_detailedAssessment?['hardware'] as Map?)?.cast<String, dynamic>();
    final compatibility = (_detailedAssessment?['compatibility'] as Map?)
        ?.cast<String, dynamic>();
    final ollama =
        (_detailedAssessment?['ollama'] as Map?)?.cast<String, dynamic>();
    final recommendations =
        (_detailedAssessment?['model_recommendations'] as List?) ?? [];
    final installedModels = (ollama?['installed_models'] as List?) ?? [];
    final ollamaRuntime = _ollamaRuntime;
    final searxngRuntime = _searxngRuntime;
    final modelCatalogue = _modelCatalogue;
    final pullJob = _pullJob;
    final runtimePolicy = (compatibility?['suggested_runtime_policy'] as Map?)
        ?.cast<String, dynamic>();

    return Scaffold(
      appBar: AppBar(
        title: const Text('Device compatibility'),
        backgroundColor: const Color(0xFF1E3A8A),
        foregroundColor: Colors.white,
      ),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          const Text(
            'Check this computer before installing local AI components.',
            style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 6),
          Text(
            'The first scan runs inside Flutter and does not require the Python backend, Ollama or an internet connection.',
            style: TextStyle(color: Colors.grey.shade700),
          ),
          const SizedBox(height: 18),
          _sectionTitle('Stage A · Lightweight device scan'),
          if (_scanning)
            const Card(
                child: Padding(
              padding: EdgeInsets.all(20),
              child: Row(children: [
                CircularProgressIndicator(),
                SizedBox(width: 14),
                Text('Reading local hardware…')
              ]),
            ))
          else if (_scanError != null)
            _errorCard(_scanError!)
          else if (local != null) ...[
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                          local['profile_label']?.toString() ??
                              'Profile unavailable',
                          style: const TextStyle(
                              fontSize: 18, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 12),
                      _metric('Operating system',
                          '${local['os_name']} · ${local['os_version']}'),
                      _metric('Architecture',
                          local['architecture']?.toString() ?? 'Unknown'),
                      _metric(
                          'CPU', local['cpu_model']?.toString() ?? 'Unknown'),
                      _metric('Logical CPU cores',
                          local['logical_cpu_count']?.toString() ?? 'Unknown'),
                      _metric('Total RAM',
                          _formatBytes(local['total_memory_bytes'])),
                      _metric(
                          'Reported available RAM',
                          _formatBytes(
                              local['reported_available_memory_bytes'])),
                      _metric('Free disk space',
                          _formatBytes(local['free_disk_bytes'])),
                      if (local['preliminary_model'] != null) ...[
                        const Divider(height: 24),
                        const Text('Preliminary model candidate',
                            style: TextStyle(fontWeight: FontWeight.w600)),
                        Text(local['preliminary_model'].toString(),
                            style: const TextStyle(fontSize: 16)),
                        const SizedBox(height: 4),
                        Text(
                            'This is only a first-pass estimate. Do not download until the detailed assessment and benchmark confirm it.',
                            style: TextStyle(
                                color: Colors.grey.shade700, fontSize: 12)),
                      ] else ...[
                        const Divider(height: 24),
                        const Text(
                            'No safe model candidate can be selected from this first scan.',
                            style: TextStyle(fontWeight: FontWeight.w600)),
                      ],
                      if ((local['warnings'] as List?)?.isNotEmpty == true) ...[
                        const Divider(height: 24),
                        ...((local['warnings'] as List)
                            .map((warning) => Padding(
                                  padding: const EdgeInsets.only(bottom: 5),
                                  child: Text('• $warning',
                                      style: TextStyle(
                                          color: Colors.grey.shade700,
                                          fontSize: 12)),
                                ))),
                      ],
                    ]),
              ),
            ),
            OutlinedButton.icon(
              onPressed: _scanDevice,
              icon: const Icon(Icons.refresh),
              label: const Text('Scan again'),
            ),
          ],
          const SizedBox(height: 22),
          _sectionTitle('Stage B · Detailed local assessment'),
          Text(
              'This stage reads live RAM and disk information, optionally detects the GPU, checks installed Ollama models, and calculates model candidates. It only contacts Ollama on localhost.',
              style: TextStyle(color: Colors.grey.shade700)),
          const SizedBox(height: 10),
          FilledButton.icon(
            onPressed: _loadingDetailed ? null : _loadDetailedAssessment,
            icon: _loadingDetailed
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(
                        strokeWidth: 2, color: Colors.white))
                : const Icon(Icons.memory),
            label: Text(_loadingDetailed
                ? 'Checking local services…'
                : 'Run detailed assessment'),
          ),
          if (_backendError != null) _errorCard(_backendError!),
          if (hardware != null) ...[
            const SizedBox(height: 12),
            Card(
                child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text('Hardware details',
                        style: TextStyle(
                            fontSize: 16, fontWeight: FontWeight.bold)),
                    const SizedBox(height: 12),
                    _metric('CPU',
                        hardware['cpu_model']?.toString() ?? 'Not detected'),
                    _metric('CPU cores',
                        '${hardware['physical_cpu_count'] ?? '—'} physical / ${hardware['logical_cpu_count'] ?? '—'} logical'),
                    _metric('Total RAM',
                        _formatBytes(hardware['total_memory_bytes'])),
                    _metric('Available RAM now',
                        _formatBytes(hardware['available_memory_bytes'])),
                    _metric('Free disk space',
                        _formatBytes(hardware['free_disk_bytes'])),
                    _metric('GPU',
                        hardware['gpu_name']?.toString() ?? 'Not detected'),
                    _metric(
                        'GPU memory',
                        hardware['gpu_vram_bytes'] == null
                            ? 'Not separately reported'
                            : _formatBytes(hardware['gpu_vram_bytes'])),
                    if (compatibility != null) ...[
                      const Divider(height: 24),
                      Text(
                          compatibility['profile_label']?.toString() ??
                              'Hardware profile',
                          style: const TextStyle(fontWeight: FontWeight.bold)),
                      Text('Compatibility: ${compatibility['status']}'),
                      ...((compatibility['notes'] as List?) ?? []).map((note) =>
                          Text('• $note',
                              style: TextStyle(
                                  fontSize: 12, color: Colors.grey.shade700))),
                    ],
                  ]),
            )),
            if (runtimePolicy != null)
              Card(
                  child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text('Applied runtime limits',
                          style: TextStyle(
                              fontSize: 16, fontWeight: FontWeight.bold)),
                      const SizedBox(height: 8),
                      _metric('Ollama context cap',
                          '${runtimePolicy['ollama_context_tokens']} tokens'),
                      _metric(
                          'Research tasks per run (sequential)',
                          runtimePolicy['max_parallel_local_jobs']
                                  ?.toString() ??
                              '—'),
                      _metric(
                          'App-managed SearXNG threads',
                          runtimePolicy['suggested_searxng_threads']
                                  ?.toString() ??
                              '—'),
                      _metric(
                          'PDF fetching (sequential)',
                          runtimePolicy['max_parallel_page_fetches']
                                  ?.toString() ??
                              '—'),
                      Text(
                          compatibility?['runtime_policy_note']?.toString() ??
                              '',
                          style: TextStyle(
                              fontSize: 12, color: Colors.grey.shade700)),
                    ]),
              )),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const Expanded(
                          child: Text('Ollama runtime manager',
                              style: TextStyle(
                                  fontSize: 16, fontWeight: FontWeight.bold)),
                        ),
                        IconButton(
                          tooltip: 'Refresh Ollama status',
                          onPressed:
                              _managingOllama ? null : _refreshOllamaRuntime,
                          icon: const Icon(Icons.refresh),
                        ),
                      ],
                    ),
                    if (_ollamaError != null)
                      Text(_ollamaError!,
                          style: TextStyle(
                              color: Theme.of(context).colorScheme.error,
                              fontSize: 12)),
                    if (ollamaRuntime == null)
                      const Text(
                          'Run the detailed assessment to inspect Ollama installation and service state.')
                    else ...[
                      Row(
                        children: [
                          Icon(
                            ollamaRuntime['api_online'] == true
                                ? Icons.check_circle
                                : ollamaRuntime['installed'] == true
                                    ? Icons.pause_circle_outline
                                    : Icons.download_outlined,
                            color: ollamaRuntime['api_online'] == true
                                ? Colors.green
                                : Colors.grey,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              ollamaRuntime['state']
                                      ?.toString()
                                      .replaceAll('_', ' ') ??
                                  'Unknown',
                              style:
                                  const TextStyle(fontWeight: FontWeight.w600),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      _metric(
                          'Ollama version',
                          ollamaRuntime['api_version']?.toString() ??
                              ollamaRuntime['cli_version']?.toString() ??
                              'Not detected'),
                      _metric(
                          'CLI location',
                          ollamaRuntime['executable_path']?.toString() ??
                              'Not detected'),
                      _metric(
                          'Local API',
                          ollamaRuntime['api_url']?.toString() ??
                              '127.0.0.1:11434'),
                      _metric(
                          'Process owner',
                          ollamaRuntime['process_owner']
                                  ?.toString()
                                  .replaceAll('_', ' ') ??
                              'Unknown'),
                      const SizedBox(height: 6),
                      Text(ollamaRuntime['message']?.toString() ?? '',
                          style: TextStyle(
                              color: Colors.grey.shade700, fontSize: 12)),
                      const SizedBox(height: 10),
                      if (ollamaRuntime['api_online'] == true &&
                          ollamaRuntime['can_stop'] == true)
                        OutlinedButton.icon(
                          onPressed: _managingOllama
                              ? null
                              : () => _manageOllama(start: false),
                          icon: const Icon(Icons.stop_circle_outlined),
                          label: const Text('Stop Ollama started by this app'),
                        )
                      else if (ollamaRuntime['api_online'] == true)
                        const Text(
                            'This is an independently running Ollama service. The app will reuse it and will not stop it.',
                            style: TextStyle(fontSize: 12))
                      else if (ollamaRuntime['executable_found'] == true)
                        FilledButton.tonalIcon(
                          onPressed: _managingOllama
                              ? null
                              : () => _manageOllama(start: true),
                          icon: _managingOllama
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child:
                                      CircularProgressIndicator(strokeWidth: 2))
                              : const Icon(Icons.play_arrow),
                          label: Text(_managingOllama
                              ? 'Starting Ollama…'
                              : 'Start local Ollama service'),
                        )
                      else
                        FilledButton.tonalIcon(
                          onPressed: _managingOllama
                              ? null
                              : _openOfficialOllamaDownload,
                          icon: const Icon(Icons.open_in_new),
                          label: const Text('Open official Ollama installer'),
                        ),
                      if (ollamaRuntime['installation_required'] == true)
                        Padding(
                          padding: const EdgeInsets.only(top: 8),
                          child: Text(
                            'The official installer will open in your browser. Review and run it yourself; this app does not execute remote installation scripts or request administrator permissions automatically.',
                            style: TextStyle(
                                color: Colors.grey.shade700, fontSize: 12),
                          ),
                        ),
                    ],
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
                    Row(
                      children: [
                        const Expanded(
                          child: Text('Local SearXNG manager',
                              style: TextStyle(
                                  fontSize: 16, fontWeight: FontWeight.bold)),
                        ),
                        IconButton(
                          tooltip: 'Refresh local SearXNG status',
                          onPressed:
                              _managingSearxng ? null : _refreshSearxngRuntime,
                          icon: const Icon(Icons.refresh),
                        ),
                      ],
                    ),
                    if (_searxngError != null)
                      Text(_searxngError!,
                          style: TextStyle(
                              color: Theme.of(context).colorScheme.error,
                              fontSize: 12)),
                    if (searxngRuntime == null)
                      const Text(
                          'Run the detailed assessment to inspect local SearXNG.')
                    else ...[
                      Row(
                        children: [
                          Icon(
                            searxngRuntime['api_online'] == true
                                ? Icons.check_circle
                                : searxngRuntime['installed'] == true
                                    ? Icons.pause_circle_outline
                                    : Icons.search,
                            color: searxngRuntime['api_online'] == true
                                ? Colors.green
                                : Colors.grey,
                          ),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              searxngRuntime['api_online'] == true
                                  ? 'Running'
                                  : searxngRuntime['state'] ==
                                          'installed_not_running'
                                      ? 'Installed · Stopped'
                                      : searxngRuntime['state']
                                              ?.toString()
                                              .replaceAll('_', ' ') ??
                                          'Unknown',
                              style:
                                  const TextStyle(fontWeight: FontWeight.w600),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 8),
                      _metric(
                          'SearXNG version',
                          searxngRuntime['version']?.toString() ??
                              'Not installed'),
                      _metric(
                          'Local search API',
                          searxngRuntime['base_url']?.toString() ??
                              '127.0.0.1:18888'),
                      _metric(
                          'Python runtime',
                          searxngRuntime['python_version']?.toString() ??
                              'Not available'),
                      _metric(
                          'Installer Python runtime',
                          searxngRuntime['bootstrap_python_available'] == true
                              ? 'Available locally'
                              : 'Missing from this app build'),
                      _metric(
                          'Process owner',
                          searxngRuntime['process_owner']
                                  ?.toString()
                                  .replaceAll('_', ' ') ??
                              'Not running'),
                      if (searxngRuntime['installation_state'] is Map &&
                          _searxngInstallHasStatus) ...[
                        const SizedBox(height: 10),
                        Builder(builder: (context) {
                          final install =
                              (searxngRuntime['installation_state'] as Map)
                                  .cast<String, dynamic>();
                          final percent = install['progress_percent'] is num
                              ? (install['progress_percent'] as num).toDouble()
                              : 0.0;
                          return Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                  install['stage']?.toString() ??
                                      install['state']?.toString() ??
                                      'Installing',
                                  style: const TextStyle(
                                      fontWeight: FontWeight.w600)),
                              const SizedBox(height: 6),
                              LinearProgressIndicator(
                                  value: _searxngInstallActive
                                      ? (percent > 0 ? percent / 100 : null)
                                      : (install['installed'] == true ? 1 : 0)),
                              const SizedBox(height: 4),
                              Text(
                                  '${install['progress_percent'] ?? 0}% · ${install['state'] ?? ''}',
                                  style: TextStyle(
                                      fontSize: 12,
                                      color: Colors.grey.shade700)),
                              if (install['error'] != null ||
                                  install['service_error'] != null)
                                Text(
                                    (install['error'] ??
                                            install['service_error'])
                                        .toString(),
                                    style: TextStyle(
                                        fontSize: 12,
                                        color: Theme.of(context)
                                            .colorScheme
                                            .error)),
                            ],
                          );
                        }),
                      ],
                      const SizedBox(height: 8),
                      Text(
                          searxngRuntime['deployment_note']?.toString() ??
                              'Local-only search service.',
                          style: TextStyle(
                              fontSize: 12, color: Colors.grey.shade700)),
                      const SizedBox(height: 10),
                      if (searxngRuntime['enabled'] == false &&
                          searxngRuntime['installed'] == true)
                        FilledButton.tonalIcon(
                          onPressed: _managingSearxng || _searxngInstallActive
                              ? null
                              : () => _manageSearxng(start: true),
                          icon: const Icon(Icons.play_arrow),
                          label: const Text('Enable & Start local SearXNG'),
                        )
                      else if (searxngRuntime['api_online'] == true &&
                          searxngRuntime['can_stop'] == true)
                        OutlinedButton.icon(
                          onPressed: _managingSearxng
                              ? null
                              : () => _manageSearxng(start: false),
                          icon: const Icon(Icons.stop_circle_outlined),
                          label: const Text('Stop SearXNG started by this app'),
                        )
                      else if (searxngRuntime['api_online'] == true)
                        OutlinedButton.icon(
                          onPressed: _managingSearxng
                              ? null
                              : () => _manageSearxng(start: false),
                          icon: const Icon(Icons.pause_circle_outline),
                          label: const Text('Disable external web search'),
                        )
                      else if (searxngRuntime['installed'] == true)
                        FilledButton.tonalIcon(
                          onPressed: _managingSearxng || _searxngInstallActive
                              ? null
                              : () => _manageSearxng(start: true),
                          icon: _managingSearxng
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child:
                                      CircularProgressIndicator(strokeWidth: 2))
                              : const Icon(Icons.play_arrow),
                          label: Text(_managingSearxng
                              ? 'Starting SearXNG…'
                              : 'Start local SearXNG'),
                        )
                      else if (searxngRuntime['source_present'] == true)
                        const Text(
                            'An incomplete installation was detected. Existing component files were preserved; inspect logs before repair.',
                            style: TextStyle(fontSize: 12))
                      else
                        FilledButton.tonalIcon(
                          onPressed: _managingSearxng || _searxngInstallActive
                              ? null
                              : _confirmAndInstallSearxng,
                          icon: _managingSearxng || _searxngInstallActive
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child:
                                      CircularProgressIndicator(strokeWidth: 2))
                              : const Icon(Icons.download),
                          label: Text(_searxngInstallActive
                              ? 'Installing SearXNG…'
                              : 'Install SearXNG locally'),
                        ),
                    ],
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
                    const Text('Ollama status',
                        style: TextStyle(
                            fontSize: 16, fontWeight: FontWeight.bold)),
                    const SizedBox(height: 8),
                    Text(ollama?['online'] == true
                        ? 'Ollama is running · version ${ollama?['version'] ?? 'unknown'}'
                        : 'Ollama is not available locally'),
                    const SizedBox(height: 10),
                    if (installedModels.isEmpty)
                      const Text('No installed models were found.')
                    else
                      ...installedModels.whereType<Map>().map((item) => _metric(
                            item['name']?.toString() ?? 'Model',
                            '${_formatBytes(item['size_bytes'])} · ${item['parameter_size'] ?? 'size details unavailable'} · ${item['quantization_level'] ?? 'quantization unknown'}',
                          )),
                  ]),
            )),
            Card(
                child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        const Expanded(
                          child: Text('Model candidates',
                              style: TextStyle(
                                  fontSize: 16, fontWeight: FontWeight.bold)),
                        ),
                        IconButton(
                          tooltip: 'Refresh model storage and installed models',
                          onPressed: _refreshModelCatalogue,
                          icon: const Icon(Icons.refresh),
                        ),
                      ],
                    ),
                    if (modelCatalogue != null) ...[
                      Text(
                        'Model storage: ${modelCatalogue['storage_path'] ?? 'Ollama-managed'} · ${modelCatalogue['free_disk_gb'] ?? '—'} GB free',
                        style: TextStyle(
                            color: Colors.grey.shade700, fontSize: 12),
                      ),
                      const SizedBox(height: 8),
                    ],
                    if (_modelError != null)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: Text(_modelError!,
                            style: TextStyle(
                                color: Theme.of(context).colorScheme.error,
                                fontSize: 12)),
                      ),
                    if (pullJob != null) ...[
                      Card(
                        color: Theme.of(context)
                            .colorScheme
                            .surfaceContainerHighest,
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('Model download · ${pullJob['model'] ?? ''}',
                                  style: const TextStyle(
                                      fontWeight: FontWeight.w600)),
                              const SizedBox(height: 4),
                              Text(pullJob['status']?.toString() ??
                                  pullJob['state']?.toString() ??
                                  ''),
                              const SizedBox(height: 8),
                              if (_pullIsActive) ...[
                                LinearProgressIndicator(
                                  value:
                                      pullJob['layer_progress_percent'] is num
                                          ? (pullJob['layer_progress_percent']
                                                      as num)
                                                  .toDouble() /
                                              100
                                          : null,
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  pullJob['layer_progress_percent'] is num
                                      ? 'Current layer: ${pullJob['layer_progress_percent']}% · ${_formatBytes(pullJob['completed_bytes'])} / ${_formatBytes(pullJob['total_bytes'])}'
                                      : 'Waiting for the next layer progress update…',
                                  style: TextStyle(
                                      color: Colors.grey.shade700,
                                      fontSize: 12),
                                ),
                                const SizedBox(height: 8),
                                OutlinedButton.icon(
                                  onPressed:
                                      _cancellingPull ? null : _cancelModelPull,
                                  icon: _cancellingPull
                                      ? const SizedBox(
                                          width: 16,
                                          height: 16,
                                          child: CircularProgressIndicator(
                                              strokeWidth: 2))
                                      : const Icon(Icons.pause_circle_outline),
                                  label: Text(_cancellingPull
                                      ? 'Pausing…'
                                      : 'Cancel download (can resume later)'),
                                ),
                              ] else ...[
                                Text(
                                    'State: ${pullJob['state'] ?? 'unknown'} · Verification: ${pullJob['verification'] ?? 'pending'}'),
                                if (pullJob['final_digest'] != null)
                                  SelectableText(
                                      'SHA-256: ${pullJob['final_digest']}',
                                      style: const TextStyle(fontSize: 11)),
                                if (pullJob['error'] != null)
                                  Text(pullJob['error'].toString(),
                                      style: TextStyle(
                                          color: Theme.of(context)
                                              .colorScheme
                                              .error,
                                          fontSize: 12)),
                                if (pullJob['state'] == 'cancelled')
                                  const Text(
                                      'Downloaded layers are retained by Ollama. Approving the same model again asks Ollama to resume.',
                                      style: TextStyle(fontSize: 12)),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ],
                    if (recommendations.isEmpty)
                      const Text(
                          'No candidate currently meets both the available-memory and disk-space rules. Try again when more resources are available.')
                    else
                      ...recommendations.whereType<Map>().map((item) {
                        final installed = item['already_installed'] == true;
                        final sameModelActive = _pullIsActive &&
                            pullJob?['model'] == item['ollama_tag'];
                        return ListTile(
                          contentPadding: EdgeInsets.zero,
                          title: Text(item['ollama_tag']?.toString() ?? ''),
                          subtitle: Text(
                            '${item['approximate_download_size']} · needs about ${item['minimum_free_disk_gb']} GB free · ${item['recommendation']}\n${item['reason']}',
                          ),
                          isThreeLine: true,
                          trailing: installed
                              ? const Chip(label: Text('Installed'))
                              : OutlinedButton.icon(
                                  onPressed: _startingPull ||
                                          _pullIsActive ||
                                          ollamaRuntime?['api_online'] != true
                                      ? null
                                      : () => _confirmAndDownloadModel(item),
                                  icon: const Icon(Icons.download),
                                  label: Text(sameModelActive
                                      ? 'Downloading'
                                      : pullJob?['state'] == 'cancelled' &&
                                              pullJob?['model'] ==
                                                  item['ollama_tag']
                                          ? 'Resume'
                                          : 'Download'),
                                ),
                        );
                      }),
                    if (installedModels.isNotEmpty) ...[
                      const Divider(height: 24),
                      const Text('Benchmark an already installed model',
                          style: TextStyle(fontWeight: FontWeight.w600)),
                      const SizedBox(height: 6),
                      Text(
                        'The test may load this model into RAM and use CPU/GPU resources temporarily. Run it only when you are comfortable with that.',
                        style: TextStyle(
                            color: Colors.grey.shade700, fontSize: 12),
                      ),
                      const SizedBox(height: 8),
                      DropdownButtonFormField<String>(
                        initialValue: installedModels.any((item) =>
                                item is Map && item['name'] == _selectedModel)
                            ? _selectedModel
                            : null,
                        decoration: const InputDecoration(
                            border: OutlineInputBorder(),
                            labelText: 'Installed model'),
                        items: installedModels.whereType<Map>().map((item) {
                          final name = item['name']?.toString() ?? '';
                          return DropdownMenuItem(
                              value: name, child: Text(name));
                        }).toList(),
                        onChanged: (value) => setState(() {
                          _selectedModel = value;
                          _benchmark = null;
                        }),
                      ),
                      const SizedBox(height: 8),
                      FilledButton.tonalIcon(
                        onPressed: _benchmarking || _selectedModel == null
                            ? null
                            : _runBenchmark,
                        icon: _benchmarking
                            ? const SizedBox(
                                width: 16,
                                height: 16,
                                child:
                                    CircularProgressIndicator(strokeWidth: 2))
                            : const Icon(Icons.speed),
                        label: Text(_benchmarking
                            ? 'Running short test…'
                            : 'Run short performance test'),
                      ),
                      if (_benchmark != null) ...[
                        const SizedBox(height: 10),
                        _metric('Generated tokens',
                            _benchmark!['generated_tokens']?.toString() ?? '—'),
                        _metric(
                            'Generation speed',
                            _benchmark!['tokens_per_second'] == null
                                ? 'Unavailable'
                                : '${_benchmark!['tokens_per_second']} tokens/sec'),
                        _metric('Total time',
                            '${_benchmark!['total_seconds']} seconds'),
                        Text(_benchmark!['note']?.toString() ?? '',
                            style: TextStyle(
                                fontSize: 12, color: Colors.grey.shade700)),
                      ],
                    ],
                  ]),
            )),
          ],
        ],
      ),
    );
  }

  Widget _sectionTitle(String text) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Text(text,
            style: const TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
      );

  Widget _metric(String label, String value) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(
              width: 145,
              child:
                  Text(label, style: TextStyle(color: Colors.grey.shade700))),
          const SizedBox(width: 8),
          Expanded(
              child: Text(value,
                  style: const TextStyle(fontWeight: FontWeight.w500))),
        ]),
      );

  Widget _errorCard(String message) => Card(
        color: Theme.of(context).colorScheme.errorContainer,
        child: Padding(padding: const EdgeInsets.all(12), child: Text(message)),
      );
}
