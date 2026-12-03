import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:ai_research_assistant/services/backend_process_service.dart';

void main() {
  test(
      'finds the project from PWD when macOS changes the app working directory',
      () async {
    final temporary = await Directory.systemTemp.createTemp(
      'ara-development-root-test-',
    );
    try {
      final projectRoot = Directory(
        '${temporary.path}${Platform.pathSeparator}project',
      );
      final flutterDirectory = Directory(
        '${projectRoot.path}${Platform.pathSeparator}flutter_ui',
      );
      final sandboxDirectory = Directory(
        '${temporary.path}${Platform.pathSeparator}app-container',
      );
      await Directory(
        '${projectRoot.path}${Platform.pathSeparator}api',
      ).create(recursive: true);
      await flutterDirectory.create(recursive: true);
      await sandboxDirectory.create(recursive: true);
      await File(
        '${projectRoot.path}${Platform.pathSeparator}api'
        '${Platform.pathSeparator}server.py',
      ).writeAsString('# test marker');
      await File(
        '${projectRoot.path}${Platform.pathSeparator}pyproject.toml',
      ).writeAsString('[project]\nname = "test-project"\n');

      final discovered =
          await BackendProcessService.locateDevelopmentProjectRoot(
        workingDirectoryHint: flutterDirectory.path,
        currentDirectory: sandboxDirectory,
      );

      expect(discovered?.path, projectRoot.absolute.path);
    } finally {
      await temporary.delete(recursive: true);
    }
  });

  test('falls back to the current directory when PWD is stale', () async {
    final temporary = await Directory.systemTemp.createTemp(
      'ara-development-root-fallback-test-',
    );
    try {
      final projectRoot = Directory(
        '${temporary.path}${Platform.pathSeparator}project',
      );
      final flutterDirectory = Directory(
        '${projectRoot.path}${Platform.pathSeparator}flutter_ui',
      );
      await Directory(
        '${projectRoot.path}${Platform.pathSeparator}api',
      ).create(recursive: true);
      await flutterDirectory.create(recursive: true);
      await File(
        '${projectRoot.path}${Platform.pathSeparator}api'
        '${Platform.pathSeparator}server.py',
      ).writeAsString('# test marker');
      await File(
        '${projectRoot.path}${Platform.pathSeparator}pyproject.toml',
      ).writeAsString('[project]\nname = "test-project"\n');

      final discovered =
          await BackendProcessService.locateDevelopmentProjectRoot(
        workingDirectoryHint:
            '${temporary.path}${Platform.pathSeparator}missing',
        currentDirectory: flutterDirectory,
      );

      expect(discovered?.path, projectRoot.absolute.path);
    } finally {
      await temporary.delete(recursive: true);
    }
  });

  test('starts the backend locally and stops the child process', () async {
    final current = Directory.current.absolute;
    final projectRoot =
        await File('${current.path}${Platform.pathSeparator}pyproject.toml')
                .exists()
            ? current
            : current.parent;
    expect(
      await File('${projectRoot.path}${Platform.pathSeparator}pyproject.toml')
          .exists(),
      isTrue,
      reason:
          'This integration test expects to run inside the checked-out project.',
    );

    final supportDirectory =
        await Directory.systemTemp.createTemp('ara-runtime-test-');
    final runtime = BackendProcessService(
      supportDirectory: supportDirectory,
      searchRoot: projectRoot,
      startupTimeout: const Duration(seconds: 35),
    );
    late final int port;

    try {
      final connection = await runtime.start();
      port = connection.port;
      expect(runtime.isRunning, isTrue);
      expect(port, inInclusiveRange(1, 65535));

      final response = await http.get(
        Uri.parse('http://127.0.0.1:$port/api/runtime/health'),
      );
      expect(response.statusCode, 200);
      expect(response.body, contains('"status":"ready"'));
      expect(response.body, contains('"parent_process_supervision":true'));

      final storedDatabase = File(
        '${supportDirectory.path}${Platform.pathSeparator}AIResearchAssistant'
        '${Platform.pathSeparator}research_history.sqlite3',
      );
      expect(await storedDatabase.exists(), isTrue,
          reason:
              'The backend should use the app-specific data directory supplied by Flutter.');
    } finally {
      await runtime.stop();
      await supportDirectory.delete(recursive: true);
    }

    expect(runtime.isRunning, isFalse);
    final client = HttpClient();
    try {
      await expectLater(
        client
            .getUrl(Uri.parse('http://127.0.0.1:$port/api/runtime/health'))
            .then((request) => request.close()),
        throwsA(isA<SocketException>()),
      );
    } finally {
      client.close(force: true);
    }
  }, timeout: const Timeout(Duration(seconds: 60)));
}
