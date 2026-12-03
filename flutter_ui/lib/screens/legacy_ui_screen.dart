import 'dart:async';

import 'package:file_picker/file_picker.dart';
// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_all/webview_all.dart';

/// Shows the original HTML/CSS/JavaScript interface inside the native desktop
/// window. The page continues to use its existing same-origin backend APIs.
class LegacyUiScreen extends StatefulWidget {
  final String baseUrl;

  const LegacyUiScreen({super.key, required this.baseUrl});

  @override
  State<LegacyUiScreen> createState() => _LegacyUiScreenState();
}

class _LegacyUiScreenState extends State<LegacyUiScreen> {
  late final WebViewController _controller;
  bool _loading = true;
  int _progress = 0;
  String? _loadError;

  Uri get _localOrigin => Uri.parse(widget.baseUrl);

  @override
  void initState() {
    super.initState();
    _controller = WebViewController();
    _configureAndLoad();
  }

  Future<void> _configureAndLoad() async {
    try {
      await _controller.setJavaScriptMode(JavaScriptMode.unrestricted);
      // The original HTML page uses native <input type="file"> controls for
      // its PDF upload flows. Route those requests through the OS file picker
      // rather than relying on a platform WebView's default file chooser.
      await _controller.platform.setFileSelector(_selectFiles);
      await _controller.setPopupPolicy(WebViewPopupWindowPolicy.sameView);
      await _controller.setNavigationDelegate(
        NavigationDelegate(
          onNavigationRequest: _handleNavigation,
          onPageStarted: (_) {
            if (mounted) {
              setState(() {
                _loading = true;
                _loadError = null;
              });
            }
          },
          onProgress: (value) {
            if (mounted) setState(() => _progress = value.clamp(0, 100));
          },
          onPageFinished: (_) {
            if (mounted) {
              setState(() {
                _loading = false;
                _progress = 100;
                _loadError = null;
              });
            }
          },
          onWebResourceError: (error) {
            if (error.isForMainFrame == false) return;
            if (mounted) {
              setState(() {
                _loading = false;
                _loadError = error.description;
              });
            }
          },
        ),
      );
      await _controller.setDownloadDelegate(
        WebViewDownloadDelegate(
          onDownloadRequest: _handleDownloadRequest,
          onDownloadResult: _handleDownloadResult,
        ),
      );
      await _controller.setOnJavaScriptAlertDialog(_handleJavaScriptAlert);
      await _controller.setOnJavaScriptConfirmDialog(_handleJavaScriptConfirm);
      await _controller.loadRequest(Uri.parse('${widget.baseUrl}/dev'));
    } catch (error) {
      if (mounted) {
        setState(() {
          _loading = false;
          _loadError = error.toString();
        });
      }
    }
  }

  Future<List<String>> _selectFiles(WebViewFileSelectorParams params) async {
    if (params.mode == WebViewFileSelectorMode.save ||
        params.allowsDirectories == true) {
      return const <String>[];
    }

    // The original interface currently accepts PDFs only. Keep the OS picker
    // filtered to PDFs and return paths for the page's existing FormData upload.
    final selection = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['pdf'],
      allowMultiple: params.mode == WebViewFileSelectorMode.openMultiple,
      withData: false,
    );
    if (selection == null) return const <String>[];
    return selection.files
        .map((file) => file.path)
        .whereType<String>()
        .where((path) => path.isNotEmpty)
        .toList(growable: false);
  }

  NavigationDecision _handleNavigation(NavigationRequest request) {
    final uri = Uri.tryParse(request.url);
    if (uri == null) return NavigationDecision.prevent;

    // Blob/data navigation is used by the original page for generated report
    // downloads. Let the WebView's download delegate receive those requests.
    if (uri.scheme == 'blob' || uri.scheme == 'data') {
      return NavigationDecision.navigate;
    }

    final localOrigin = _localOrigin;
    if (uri.scheme == localOrigin.scheme &&
        uri.host == localOrigin.host &&
        uri.port == localOrigin.port) {
      return NavigationDecision.navigate;
    }

    if (uri.scheme == 'https' ||
        uri.scheme == 'http' ||
        uri.scheme == 'mailto') {
      unawaited(_openExternal(uri));
    }
    return NavigationDecision.prevent;
  }

  Future<void> _openExternal(Uri uri) async {
    try {
      await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (error) {
      _showMessage('Could not open the external link: $error');
    }
  }

  String _safeFilename(String? value) {
    final raw =
        (value == null || value.trim().isEmpty) ? 'research_report' : value;
    final basename = raw.replaceAll('\\', '/').split('/').last;
    final cleaned = basename
        .replaceAll(RegExp(r'[\x00-\x1f\x7f]'), '')
        .replaceAll(RegExp(r'[^A-Za-z0-9._ -]'), '_')
        .trim();
    if (cleaned.isEmpty || cleaned == '.' || cleaned == '..') {
      return 'research_report';
    }
    return cleaned.length > 160 ? cleaned.substring(0, 160) : cleaned;
  }

  Future<WebViewDownloadDecision> _handleDownloadRequest(
    WebViewDownloadRequest request,
  ) async {
    if (!request.supportedActions.contains(WebViewDownloadAction.saveToFile)) {
      if (request.supportedActions
          .contains(WebViewDownloadAction.platformDefault)) {
        return const WebViewDownloadDecision.platformDefault();
      }
      return const WebViewDownloadDecision.cancel();
    }

    final path = await FilePicker.platform.saveFile(
      dialogTitle: 'Save downloaded research report',
      fileName: _safeFilename(request.suggestedFilename),
      type: FileType.any,
    );
    if (path == null || path.trim().isEmpty) {
      return const WebViewDownloadDecision.cancel();
    }
    return WebViewDownloadDecision.saveToFile(path);
  }

  void _handleDownloadResult(WebViewDownloadResult result) {
    if (!mounted) return;
    if (result.status == WebViewDownloadStatus.completed) {
      _showMessage(
          'File saved${result.path == null ? '' : ': ${result.path}'}');
    } else if (result.status == WebViewDownloadStatus.failed) {
      _showMessage(
          'Download failed: ${result.description ?? result.errorCode ?? 'Unknown error'}');
    }
  }

  Future<void> _handleJavaScriptAlert(
      JavaScriptAlertDialogRequest request) async {
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        content: SelectableText(request.message),
        actions: [
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('OK'),
          ),
        ],
      ),
    );
  }

  Future<bool> _handleJavaScriptConfirm(
    JavaScriptConfirmDialogRequest request,
  ) async {
    if (!mounted) return false;
    return await showDialog<bool>(
          context: context,
          builder: (dialogContext) => AlertDialog(
            content: SelectableText(request.message),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(dialogContext, true),
                child: const Text('OK'),
              ),
            ],
          ),
        ) ??
        false;
  }

  void _showMessage(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(message)),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loadError != null && !_loading) {
      return Scaffold(
        backgroundColor: Colors.white,
        body: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 520),
            child: Padding(
              padding: const EdgeInsets.all(28),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.web_asset_off, size: 42, color: Colors.red),
                  const SizedBox(height: 14),
                  const Text(
                    'The original research interface could not be opened.',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 10),
                  SelectableText(_loadError!, textAlign: TextAlign.center),
                  const SizedBox(height: 18),
                  FilledButton.icon(
                    onPressed: () {
                      setState(() {
                        _loading = true;
                        _loadError = null;
                      });
                      _configureAndLoad();
                    },
                    icon: const Icon(Icons.refresh),
                    label: const Text('Reload interface'),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    }

    return Scaffold(
      backgroundColor: Colors.white,
      body: Stack(
        children: [
          Positioned.fill(child: WebViewWidget(controller: _controller)),
          if (_loading)
            Align(
              alignment: Alignment.topCenter,
              child: LinearProgressIndicator(
                value: _progress == 0 ? null : _progress / 100,
                minHeight: 2,
              ),
            ),
        ],
      ),
    );
  }
}
