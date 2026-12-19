import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

/// Large media files (the fireplace's video and sound) downloaded once into
/// the app's cache folder and played from there, never from the network;
/// Apple TV's `MediaFileCache`.
///
/// Each copy is kept under its address and its version (the server's ETag,
/// else its size): it is checked against the server once a day with a
/// conditional request, which costs nothing while the file is unchanged
/// (304) and brings the new version when it changed. Without the network
/// the copy kept goes on playing. Android may empty the cache folder when
/// it lacks room; the next look downloads the files again.
class TvMediaFileCache {
  TvMediaFileCache({
    required this.folder,
    required SharedPreferences prefs,
    required String key,
    http.Client Function()? client,
    this.checkEvery = const Duration(days: 1),
  })  : _prefs = prefs,
        _key = key,
        _client = client ?? http.Client.new {
    _entries = {
      for (final entry in _load(prefs.getString(key))) entry.url: entry,
    };
  }

  final Directory folder;
  final SharedPreferences _prefs;
  final String _key;
  final http.Client Function() _client;
  final Duration checkEvery;
  late Map<String, _Entry> _entries;

  /// The copy kept for [url], if its file is still here.
  String? cachedFile(String url) {
    final entry = _entries[url];
    if (entry == null) return null;
    final file = File('${folder.path}/${entry.name}');
    return file.existsSync() ? file.path : null;
  }

  /// The file for [url]: the copy kept (checked once a day), else a
  /// download. Throws only when no copy is here and the download failed.
  Future<String> file(String url, {void Function(double)? onProgress}) async {
    final kept = cachedFile(url);
    final entry = _entries[url];
    if (kept == null || entry == null) {
      return await _download(url, etag: null, onProgress: onProgress) ??
          (throw StateError('$url: not modified, yet nothing kept'));
    }
    if (DateTime.now().difference(entry.checkedAt) < checkEvery) return kept;
    try {
      final fresh = await _download(url, etag: entry.etag);
      if (fresh != null) return fresh;
      _entries[url] = entry.checkedNow();
      await _save();
      return kept;
    } catch (e) {
      // Offline, or the server failing: the copy kept plays on.
      debugPrint('TvMediaFileCache: check of $url failed: $e');
      return kept;
    }
  }

  /// Removes every copy but those of [urls], and anything else in the
  /// folder (an older version, a download cut short).
  Future<void> keepOnly(Iterable<String> urls) async {
    final wanted = urls.toSet();
    _entries.removeWhere((url, _) => !wanted.contains(url));
    await _save();
    final kept = _entries.values.map((entry) => entry.name).toSet();
    if (!await folder.exists()) return;
    await for (final item in folder.list()) {
      final name = item.uri.pathSegments.last;
      if (item is File && !kept.contains(name)) await item.delete();
    }
  }

  /// Downloads [url] into the folder; null when the server says the copy
  /// with [etag] is current (304).
  Future<String?> _download(
    String url, {
    required String? etag,
    void Function(double)? onProgress,
  }) async {
    final client = _client();
    final partial = File('${folder.path}/${md5.convert(utf8.encode(url))}.part');
    try {
      final request = http.Request('GET', Uri.parse(url));
      if (etag != null) request.headers['If-None-Match'] = etag;
      final response =
          await client.send(request).timeout(const Duration(seconds: 20));
      if (response.statusCode == 304) return null;
      if (response.statusCode != 200) {
        throw HttpException('HTTP ${response.statusCode}', uri: request.url);
      }
      await folder.create(recursive: true);
      final total = response.contentLength;
      var received = 0;
      final sink = partial.openWrite();
      try {
        await for (final chunk
            in response.stream.timeout(const Duration(seconds: 30))) {
          sink.add(chunk);
          received += chunk.length;
          if (total != null && total > 0) onProgress?.call(received / total);
        }
      } finally {
        await sink.close();
      }
      if (total != null && received != total) {
        throw HttpException('cut short at $received of $total bytes');
      }
      return await _store(partial, url,
          etag: response.headers['etag'], length: received);
    } catch (_) {
      if (await partial.exists()) await partial.delete();
      rethrow;
    } finally {
      client.close();
    }
  }

  Future<String> _store(File downloaded, String url,
      {required String? etag, required int length}) async {
    final name = fileName(url, etag: etag, length: length);
    final target = File('${folder.path}/$name');
    await downloaded.rename(target.path);
    final old = _entries[url];
    if (old != null && old.name != name) {
      final oldFile = File('${folder.path}/${old.name}');
      if (await oldFile.exists()) await oldFile.delete();
    }
    _entries[url] = _Entry(
      url: url,
      name: name,
      etag: etag,
      length: length,
      checkedAt: DateTime.now(),
    );
    await _save();
    return target.path;
  }

  /// "`address hash`-`version hash`-hearth.mp4": a new version gets a new
  /// name, so a player holding the old one is never fed the new bytes.
  static String fileName(String url, {String? etag, int? length}) {
    final version = etag ?? length?.toString() ?? '';
    final last = Uri.parse(url).pathSegments.lastOrNull ?? 'file';
    return '${_hash(url)}-${_hash(version)}-$last';
  }

  static String _hash(String text) =>
      md5.convert(utf8.encode(text)).toString().substring(0, 12);

  Future<void> _save() => _prefs.setString(
      _key, jsonEncode([for (final e in _entries.values) e.toJson()]));

  static List<_Entry> _load(String? saved) {
    if (saved == null) return const [];
    try {
      return [
        for (final item in jsonDecode(saved) as List)
          _Entry.fromJson(item as Map<String, dynamic>),
      ];
    } catch (_) {
      return const [];
    }
  }
}

/// A copy on this TV.
@immutable
class _Entry {
  const _Entry({
    required this.url,
    required this.name,
    required this.etag,
    required this.length,
    required this.checkedAt,
  });

  factory _Entry.fromJson(Map<String, dynamic> json) => _Entry(
        url: json['url'] as String,
        name: json['name'] as String,
        etag: json['etag'] as String?,
        length: json['length'] as int?,
        checkedAt: DateTime.fromMillisecondsSinceEpoch(
            json['checkedAt'] as int? ?? 0),
      );

  final String url;
  final String name;
  final String? etag;
  final int? length;
  final DateTime checkedAt;

  _Entry checkedNow() => _Entry(
      url: url,
      name: name,
      etag: etag,
      length: length,
      checkedAt: DateTime.now());

  Map<String, Object?> toJson() => {
        'url': url,
        'name': name,
        'etag': etag,
        'length': length,
        'checkedAt': checkedAt.millisecondsSinceEpoch,
      };
}
