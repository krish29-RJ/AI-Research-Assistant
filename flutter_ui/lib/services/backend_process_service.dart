import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';

import 'api_service.dart';

class BackendConnection {
  final ApiService api;
  final int port;

  const BackendConnection({required this.api, required this.port});
}

class BackendProcessService {
  static const String _host = '127.0.0.1';
  static const Duration _defaultStartupTimeout = Duration(seconds: 45);
  static const Duration _healthInterval = Duration(milliseconds: 350);

  BackendProcessService({
    Directory? supportDirectory,
    Directory? searchRoot,
    Duration startupTimeout = _defaultStartupTimeout,
  })  : _supportDirectory = supportDirectory,
        _searchRoot = searchRoot,
        _startupTimeout = startupTimeout;

  final Directory? _supportDirectory;
  final Directory? _searchRoot;
  final Duration _startupTimeout;

  Process? _process;
  StreamSubscription<String>? _stdoutSubscription;
  StreamSubscription<String>? _stderrSubscription;
  IOSink? _logSink;
  BackendConnection? _connection;
  bool _stopping = false;

  bool get isRunning => _process != null && !_stopping;
  int? get port => _connection?.port;

  Future<BackendConnection> start() async {
    final existing = _connection;
    if (existing != null && await _checkLiveness(existing.port)) {
      return existing;
    }
    if (_process != null) {
      await stop();
    }

    final port = await _findAvailablePort();
    final supportDirectory =
        _supportDirectory ?? await getApplicationSupportDirectory();
    final appDataDirectory = Directory(
      '${supportDirectory.path}${Platform.pathSeparator}AIResearchAssistant',
    );
    await appDataDirectory.create(recursive: true);
    final logDirectory = Directory(
      '${appDataDirectory.path}${Platform.pathSeparator}logs',
    );
    await logDirectory.create(recursive: true);
    final logFile = File(
      '${logDirectory.path}${Platform.pathSeparator}backend.log',
    );
    _logSink = logFile.openWrite(mode: FileMode.append);

    try {
      final launch = await _resolveLaunchTarget();
      final environment = <String, String>{
        ...Platform.environment,
        'AI_RESEARCH_ASSISTANT_DATA_DIR': appDataDirectory.path,
        'AI_RESEARCH_BACKEND_HOST': _host,
        'AI_RESEARCH_BACKEND_PORT': '$port',
        'AI_RESEARCH_DESKTOP_PARENT_PID': '$pid',
        'PYTHONUNBUFFERED': '1',
      };
      final configuredBootstrap = environment['AI_RESEARCH_ASSISTANT_PYTHON'];
      if ((configuredBootstrap == null || configuredBootstrap.trim().isEmpty) &&
          launch.bootstrapPython != null) {
        environment['AI_RESEARCH_ASSISTANT_PYTHON'] = launch.bootstrapPython!;
      }

      _process = await Process.start(
        launch.executable,
        [...launch.arguments, '--host', _host, '--port', '$port'],
        workingDirectory: launch.workingDirectory,
        environment: environment,
        runInShell: false,
        mode: ProcessStartMode.normal,
      );
      final process = _process!;
      _stdoutSubscription = process.stdout
          .transform(utf8.decoder)
          .listen((message) => _writeLog('stdout', message));
      _stderrSubscription = process.stderr
          .transform(utf8.decoder)
          .listen((message) => _writeLog('stderr', message));
      unawaited(process.exitCode.then((code) {
        if (!_stopping && _process == process) {
          _writeLog('process', 'Backend exited unexpectedly with code $code\n');
          _process = null;
          _connection = null;
        }
      }));

      final deadline = DateTime.now().add(_startupTimeout);
      while (DateTime.now().isBefore(deadline)) {
        if (_process != process) {
          throw StateError(
              'The local backend exited before it became ready. Check the backend log.');
        }
        if (await _checkLiveness(port)) {
          final connection = BackendConnection(
            api: ApiService(baseUrl: 'http://$_host:$port'),
            port: port,
          );
          _connection = connection;
          _writeLog('process', 'Backend is ready at http://$_host:$port\n');
          return connection;
        }
        await Future<void>.delayed(_healthInterval);
      }
      throw TimeoutException(
        'The local backend did not become ready within ${_startupTimeout.inSeconds} seconds. Check the backend log.',
      );
    } catch (_) {
      await stop();
      rethrow;
    }
  }

  Future<void> stop() async {
    final process = _process;
    _stopping = true;
    _connection?.api.close();
    _connection = null;
    if (process != null) {
      process.kill(ProcessSignal.sigterm);
      try {
        await process.exitCode.timeout(const Duration(seconds: 3));
      } on TimeoutException {
        process.kill();
        try {
          await process.exitCode.timeout(const Duration(seconds: 2));
        } on TimeoutException {
          _writeLog(
              'process', 'Backend did not exit after forced termination.\n');
        }
      }
    }
    await _stdoutSubscription?.cancel();
    await _stderrSubscription?.cancel();
    _stdoutSubscription = null;
    _stderrSubscription = null;
    await _logSink?.flush();
    await _logSink?.close();
    _logSink = null;
    _process = null;
    _stopping = false;
  }

  Future<bool> _checkLiveness(int port) async {
    final client = http.Client();
    try {
      final response = await client
          .get(Uri.parse('http://$_host:$port/api/runtime/health'))
          .timeout(const Duration(seconds: 2));
      if (response.statusCode != 200) return false;
      final body = jsonDecode(response.body);
      return body is Map && body['status'] == 'ready';
    } catch (_) {
      return false;
    } finally {
      client.close();
    }
  }

  Future<int> _findAvailablePort() async {
    final server = await ServerSocket.bind(_host, 0);
    final port = server.port;
    await server.close();
    return port;
  }

  Future<_LaunchTarget> _resolveLaunchTarget() async {
    final configured = Platform.environment['AI_RESEARCH_BACKEND_EXECUTABLE'];
    if (configured != null && configured.trim().isNotEmpty) {
      final executable = File(configured).absolute;
      if (!await executable.exists()) {
        throw FileSystemException(
            'Configured backend executable does not exist', executable.path);
      }
      return _LaunchTarget(
        executable.path,
        const [],
        executable.parent.path,
        bootstrapPython: await _findBundledPython(executable.parent),
      );
    }

    final executableDirectory = File(Platform.resolvedExecutable).parent;
    final bundledCandidates = <File>[
      File(
          '${executableDirectory.path}${Platform.pathSeparator}backend${Platform.pathSeparator}$_backendExecutableName'),
      File(
          '${executableDirectory.path}${Platform.pathSeparator}..${Platform.pathSeparator}Resources${Platform.pathSeparator}backend${Platform.pathSeparator}$_backendExecutableName'),
      File(
          '${executableDirectory.path}${Platform.pathSeparator}..${Platform.pathSeparator}lib${Platform.pathSeparator}ai-research-assistant${Platform.pathSeparator}backend${Platform.pathSeparator}$_backendExecutableName'),
    ];
    for (final candidate in bundledCandidates) {
      if (await candidate.exists()) {
        return _LaunchTarget(
          candidate.path,
          const [],
          candidate.parent.path,
          bootstrapPython: await _findBundledPython(candidate.parent),
        );
      }
    }

    final developmentRoot = await _findDevelopmentProjectRoot();
    if (developmentRoot != null) {
      final python = Platform.isWindows
          ? File(
              '${developmentRoot.path}${Platform.pathSeparator}.venv${Platform.pathSeparator}Scripts${Platform.pathSeparator}python.exe')
          : File(
              '${developmentRoot.path}${Platform.pathSeparator}.venv${Platform.pathSeparator}bin${Platform.pathSeparator}python');
      if (await python.exists()) {
        return _LaunchTarget(
          python.path,
          const ['-m', 'runtime.backend_entry'],
          developmentRoot.path,
        );
      }
    }

    throw StateError(
      'The bundled local backend was not found. Reinstall the application or set AI_RESEARCH_BACKEND_EXECUTABLE for development.',
    );
  }

  Future<String?> _findBundledPython(Directory backendDirectory) async {
    final relativePath = Platform.isWindows
        ? 'python${Platform.pathSeparator}python.exe'
        : 'python${Platform.pathSeparator}bin${Platform.pathSeparator}python3';
    final candidate = File(
      '${backendDirectory.path}${Platform.pathSeparator}$relativePath',
    );
    return await candidate.exists() ? candidate.path : null;
  }

  Future<Directory?> _findDevelopmentProjectRoot() {
    return locateDevelopmentProjectRoot(
      searchRoot: _searchRoot,
      workingDirectoryHint: Platform.environment['PWD'],
      currentDirectory: Directory.current,
    );
  }

  /// Find the source checkout when running a sandboxed macOS debug app.
  ///
  /// macOS can change an app's process working directory to its container, but
  /// Flutter preserves the launch directory in the PWD environment variable.
  /// Validate that hint using project marker files and fall back to the actual
  /// current directory when PWD is missing or stale.
  static Future<Directory?> locateDevelopmentProjectRoot({
    Directory? searchRoot,
    String? workingDirectoryHint,
    Directory? currentDirectory,
  }) async {
    final startingDirectories = <Directory>[];
    if (searchRoot != null) {
      startingDirectories.add(searchRoot.absolute);
    } else {
      final hintedPath = workingDirectoryHint?.trim();
      if (hintedPath != null && hintedPath.isNotEmpty) {
        startingDirectories.add(Directory(hintedPath).absolute);
      }
      final current = (currentDirectory ?? Directory.current).absolute;
      if (!startingDirectories.any((item) => item.path == current.path)) {
        startingDirectories.add(current);
      }
    }

    final visitedPaths = <String>{};
    for (final start in startingDirectories) {
      var directory = start;
      for (var depth = 0; depth < 9; depth++) {
        if (visitedPaths.add(directory.path)) {
          final apiFile = File(
            '${directory.path}${Platform.pathSeparator}api'
            '${Platform.pathSeparator}server.py',
          );
          final metadataFile = File(
            '${directory.path}${Platform.pathSeparator}pyproject.toml',
          );
          if (await apiFile.exists() && await metadataFile.exists()) {
            return directory;
          }
        }

        final parent = directory.parent;
        if (parent.path == directory.path) break;
        directory = parent;
      }
    }
    return null;
  }

  String get _backendExecutableName =>
      Platform.isWindows ? 'ai-research-backend.exe' : 'ai-research-backend';

  void _writeLog(String source, String message) {
    final sink = _logSink;
    if (sink != null) {
      sink.write('[$source] $message');
    }
  }
}

class _LaunchTarget {
  final String executable;
  final List<String> arguments;
  final String workingDirectory;

  final String? bootstrapPython;

  const _LaunchTarget(
    this.executable,
    this.arguments,
    this.workingDirectory, {
    this.bootstrapPython,
  });
}
