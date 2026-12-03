import 'package:file_picker/file_picker.dart';
// ignore: deprecated_member_use
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../services/api_service.dart';

class PdfLibraryScreen extends StatefulWidget {
  final ApiService api;

  const PdfLibraryScreen({super.key, required this.api});

  @override
  State<PdfLibraryScreen> createState() => _PdfLibraryScreenState();
}

class _PdfLibraryScreenState extends State<PdfLibraryScreen> {
  final TextEditingController _searchController = TextEditingController();
  final Set<String> _deletingIds = <String>{};
  List<Map<String, dynamic>> _items = <Map<String, dynamic>>[];
  int _total = 0;
  bool _loading = true;
  bool _uploading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadPdfs();
  }

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  Future<void> _loadPdfs({bool clearSearch = false}) async {
    if (clearSearch) _searchController.clear();
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final result =
          await widget.api.getPdfLibrary(query: _searchController.text.trim());
      final rawItems = result['items'];
      final items = rawItems is List
          ? rawItems
              .whereType<Map>()
              .map((item) => Map<String, dynamic>.from(item))
              .toList()
          : <Map<String, dynamic>>[];
      if (!mounted) return;
      setState(() {
        _items = items;
        _total = (result['total'] as num?)?.toInt() ?? items.length;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _uploadPdf() async {
    try {
      final selection = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: const ['pdf'],
        allowMultiple: false,
        withData: true,
      );
      if (selection == null || selection.files.isEmpty) return;

      setState(() => _uploading = true);
      final file = selection.files.single;
      final result = await widget.api.uploadPdf(file);
      final details = result['details'] as Map<String, dynamic>? ?? {};
      if (!mounted) return;

      await _loadPdfs(clearSearch: true);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'Added ${file.name} · ${details['page_count'] ?? 'PDF'} pages · '
            '${details['chunks_indexed'] ?? 0} passages indexed.',
          ),
        ),
      );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('PDF upload failed: $error')),
      );
    } finally {
      if (mounted) setState(() => _uploading = false);
    }
  }

  Future<void> _deletePdf(Map<String, dynamic> item) async {
    final id = item['id']?.toString() ?? '';
    if (id.isEmpty || _deletingIds.contains(id)) return;

    final filename = item['filename']?.toString() ?? 'this PDF';
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        icon: const Icon(Icons.delete_outline, color: Colors.red),
        title: const Text('Delete PDF?'),
        content: Text(
          'Remove "$filename" from your local PDF Library? '
          'Existing research history and exported reports will not be deleted.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Colors.red.shade700,
              foregroundColor: Colors.white,
            ),
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Delete PDF'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() => _deletingIds.add(id));
    try {
      final result = await widget.api.deleteUploadedPdf(id);
      await _loadPdfs();
      if (!mounted) return;
      final metadataDeleted = result['metadata_deleted'] != false;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            metadataDeleted
                ? '"$filename" was deleted from your PDF Library.'
                : '"$filename" was deleted, but its metadata could not be fully removed.',
          ),
        ),
      );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Could not delete "$filename": $error')),
      );
    } finally {
      if (mounted) setState(() => _deletingIds.remove(id));
    }
  }

  Future<void> _openPdf(Map<String, dynamic> item) async {
    final path = item['file_path']?.toString();
    final filename = item['filename']?.toString() ?? 'PDF';
    if (path == null || path.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('The local PDF path is unavailable.')),
      );
      return;
    }

    try {
      final opened = await launchUrl(
        Uri.file(path),
        mode: LaunchMode.externalApplication,
      );
      if (!opened && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content: Text('Could not open "$filename" in the PDF viewer.')),
        );
      }
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Could not open "$filename": $error')),
      );
    }
  }

  void _useForResearch(Map<String, dynamic> item) {
    Navigator.pop(context, item);
  }

  String _formatSize(dynamic value) {
    final bytes = (value as num?)?.toInt() ?? 0;
    if (bytes < 1024 * 1024) {
      return '${(bytes / 1024).toStringAsFixed(0)} KB';
    }
    return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
  }

  String _formatDate(dynamic value) {
    final date = DateTime.tryParse(value?.toString() ?? '');
    if (date == null) return 'Date unavailable';
    final local = date.toLocal();
    final day = local.day.toString().padLeft(2, '0');
    final month = local.month.toString().padLeft(2, '0');
    return 'Added $day/$month/${local.year}';
  }

  Widget _buildPdfCard(Map<String, dynamic> item) {
    final id = item['id']?.toString() ?? '';
    final filename = item['filename']?.toString() ?? 'Untitled PDF';
    final pageCount = (item['page_count'] as num?)?.toInt() ?? 0;
    final chunks = (item['chunks_indexed'] as num?)?.toInt() ?? 0;
    final deleting = _deletingIds.contains(id);

    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Padding(
                  padding: EdgeInsets.only(top: 2),
                  child: Icon(
                    Icons.picture_as_pdf_outlined,
                    size: 30,
                    color: Color(0xFF1E3A8A),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        filename,
                        style: const TextStyle(
                          fontWeight: FontWeight.w700,
                          fontSize: 15,
                        ),
                      ),
                      const SizedBox(height: 5),
                      Text(
                        '$pageCount pages · $chunks passages · '
                        '${_formatSize(item['size_bytes'])} · '
                        '${_formatDate(item['uploaded_at'])}',
                        style: TextStyle(
                          color: Colors.grey.shade700,
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.icon(
                  onPressed: deleting ? null : () => _useForResearch(item),
                  icon: const Icon(Icons.science_outlined, size: 17),
                  label: const Text('Use for Research'),
                ),
                OutlinedButton.icon(
                  onPressed: deleting ? null : () => _openPdf(item),
                  icon: const Icon(Icons.open_in_new, size: 17),
                  label: const Text('Open PDF'),
                ),
                TextButton.icon(
                  onPressed: deleting ? null : () => _deletePdf(item),
                  icon: deleting
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.delete_outline, size: 17),
                  label: Text(deleting ? 'Deleting…' : 'Delete'),
                  style: TextButton.styleFrom(
                    foregroundColor: Colors.red.shade700,
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('PDF Library'),
        backgroundColor: const Color(0xFF1E3A8A),
        foregroundColor: Colors.white,
        actions: [
          IconButton(
            tooltip: 'Refresh PDF library',
            onPressed: _loading ? null : _loadPdfs,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 1040),
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    const Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            'Your research documents',
                            style: TextStyle(
                              fontSize: 22,
                              fontWeight: FontWeight.bold,
                            ),
                          ),
                          SizedBox(height: 5),
                          Text(
                            'PDFs are stored locally on this computer.',
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 12),
                    FilledButton.icon(
                      onPressed: _uploading ? null : _uploadPdf,
                      icon: _uploading
                          ? const SizedBox(
                              width: 17,
                              height: 17,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: Colors.white,
                              ),
                            )
                          : const Icon(Icons.add),
                      label: Text(_uploading ? 'Adding…' : 'Add PDF'),
                    ),
                  ],
                ),
                const SizedBox(height: 20),
                TextField(
                  controller: _searchController,
                  textInputAction: TextInputAction.search,
                  onChanged: (_) => setState(() {}),
                  onSubmitted: (_) => _loadPdfs(),
                  decoration: InputDecoration(
                    hintText: 'Search PDFs by filename…',
                    prefixIcon: const Icon(Icons.search),
                    border: const OutlineInputBorder(),
                    suffixIcon: IconButton(
                      tooltip: 'Clear search',
                      onPressed: _searchController.text.isEmpty
                          ? null
                          : () => _loadPdfs(clearSearch: true),
                      icon: const Icon(Icons.clear),
                    ),
                  ),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Text(
                      _loading
                          ? 'Loading your library…'
                          : '$_total PDF${_total == 1 ? '' : 's'}',
                      style: TextStyle(
                        color: Colors.grey.shade700,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const Spacer(),
                    Text(
                      'Private · Stored on this device',
                      style: TextStyle(
                        color: Colors.green.shade800,
                        fontSize: 12,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Expanded(
                  child: _loading && _items.isEmpty
                      ? const Center(child: CircularProgressIndicator())
                      : _error != null && _items.isEmpty
                          ? _buildMessage(
                              'PDF library unavailable',
                              _error!,
                              Icons.error_outline,
                              onRetry: _loadPdfs,
                            )
                          : _items.isEmpty
                              ? _buildMessage(
                                  _searchController.text.isEmpty
                                      ? 'Your PDF Library is empty'
                                      : 'No matching PDFs',
                                  _searchController.text.isEmpty
                                      ? 'Add a research PDF to keep it available for future Offline and Hybrid research.'
                                      : 'Try another filename or clear your search.',
                                  Icons.picture_as_pdf_outlined,
                                  onRetry: _searchController.text.isEmpty
                                      ? null
                                      : () => _loadPdfs(clearSearch: true),
                                )
                              : RefreshIndicator(
                                  onRefresh: _loadPdfs,
                                  child: ListView.separated(
                                    itemCount: _items.length,
                                    separatorBuilder: (_, __) =>
                                        const SizedBox(height: 10),
                                    itemBuilder: (context, index) =>
                                        _buildPdfCard(_items[index]),
                                  ),
                                ),
                ),
                if (_error != null && _items.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      'Refresh warning: $_error',
                      style: TextStyle(color: Colors.red.shade700),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildMessage(
    String title,
    String message,
    IconData icon, {
    VoidCallback? onRetry,
  }) {
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 42, color: Colors.blueGrey.shade400),
          const SizedBox(height: 12),
          Text(title, style: const TextStyle(fontWeight: FontWeight.bold)),
          const SizedBox(height: 6),
          Text(message, textAlign: TextAlign.center),
          if (onRetry != null) ...[
            const SizedBox(height: 14),
            OutlinedButton(
              onPressed: onRetry,
              child: const Text('Try again'),
            ),
          ],
        ],
      ),
    );
  }
}
