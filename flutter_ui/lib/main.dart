import 'dart:async';
import 'dart:ui' show AppExitResponse;

// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';

import 'screens/home_screen.dart';
import 'screens/first_launch_setup_screen.dart';
import 'screens/legacy_ui_screen.dart';
import 'services/api_service.dart';
import 'services/backend_process_service.dart';

void main() {
  runApp(const ResearchAssistantApp(manageBackend: true));
}

class ResearchAssistantApp extends StatefulWidget {
  /// Defaults to false for widget tests and embedded previews.
  /// The actual desktop entry point enables local backend management.
  final bool manageBackend;
  final BackendProcessService? runtimeService;

  const ResearchAssistantApp({
    super.key,
    this.manageBackend = false,
    this.runtimeService,
  });

  @override
  State<ResearchAssistantApp> createState() => _ResearchAssistantAppState();
}

class _ResearchAssistantAppState extends State<ResearchAssistantApp> {
  late final BackendProcessService _runtime;
  AppLifecycleListener? _lifecycleListener;
  ApiService? _api;
  String? _startupError;
  bool _starting = false;
  bool _showOriginalUi = false;

  @override
  void initState() {
    super.initState();
    _runtime = widget.runtimeService ?? BackendProcessService();
    if (widget.manageBackend) {
      _lifecycleListener = AppLifecycleListener(
        onExitRequested: () async {
          await _runtime.stop();
          return AppExitResponse.exit;
        },
      );
      _startBackend();
    }
  }

  Future<void> _startBackend() async {
    setState(() {
      _starting = true;
      _startupError = null;
    });
    try {
      final connection = await _runtime.start();
      if (!mounted) {
        connection.api.close();
        await _runtime.stop();
        return;
      }
      setState(() => _api = connection.api);
    } catch (error) {
      if (mounted) setState(() => _startupError = error.toString());
    } finally {
      if (mounted) setState(() => _starting = false);
    }
  }

  @override
  void dispose() {
    _lifecycleListener?.dispose();
    unawaited(_runtime.stop());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'AI Research Assistant',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF1E3A8A),
          primary: const Color(0xFF1E3A8A),
        ),
        useMaterial3: true,
      ),
      home: !widget.manageBackend
          ? const HomeScreen()
          : _api == null
              ? _BackendStartupScreen(
                  starting: _starting,
                  error: _startupError,
                  onRetry: _startBackend,
                )
              : _showOriginalUi
                  ? LegacyUiScreen(baseUrl: _api!.baseUrl)
                  : FirstLaunchSetupScreen(
                      api: _api!,
                      onReady: () {
                        if (mounted) setState(() => _showOriginalUi = true);
                      },
                    ),
    );
  }
}

class _BackendStartupScreen extends StatelessWidget {
  final bool starting;
  final String? error;
  final VoidCallback onRetry;

  const _BackendStartupScreen({
    required this.starting,
    required this.error,
    required this.onRetry,
  });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 460),
          child: Padding(
            padding: const EdgeInsets.all(28),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.memory, size: 48, color: Color(0xFF1E3A8A)),
                const SizedBox(height: 18),
                const Text(
                  'AI Research Assistant',
                  style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 10),
                Text(
                  starting
                      ? 'Starting the private backend on this computer…'
                      : 'The local backend could not start.',
                  textAlign: TextAlign.center,
                ),
                if (starting) ...[
                  const SizedBox(height: 20),
                  const CircularProgressIndicator(),
                  const SizedBox(height: 12),
                  Text(
                    'No hosted backend is used. Startup diagnostics are saved in the local application data folder.',
                    textAlign: TextAlign.center,
                    style: TextStyle(color: Colors.grey.shade700, fontSize: 12),
                  ),
                ] else ...[
                  if (error != null) ...[
                    const SizedBox(height: 14),
                    SelectableText(
                      error!,
                      textAlign: TextAlign.center,
                      style:
                          TextStyle(color: Theme.of(context).colorScheme.error),
                    ),
                  ],
                  const SizedBox(height: 18),
                  FilledButton.icon(
                    onPressed: onRetry,
                    icon: const Icon(Icons.refresh),
                    label: const Text('Try again'),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}
