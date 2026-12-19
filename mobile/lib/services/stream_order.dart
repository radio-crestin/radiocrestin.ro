/// Whether [stream], an entry of a station's `station_streams`, is an HLS
/// stream. Every other type (`direct_stream`, `proxied_stream`) is a direct,
/// MP3-style stream.
bool isHlsStream(Object? stream) =>
    stream is Map && stream['type']?.toString() == 'HLS';

/// Returns [streams] in the order a load tries them.
///
/// They come HLS first (see `Utils.getStationStreamObjects`). With
/// [directFirst] the direct streams move ahead of the HLS ones; each group
/// keeps its own order, so the station's preferred direct stream still
/// comes first.
///
/// With [withoutHls] (the API is in maintenance, and the HLS origin with
/// it) the HLS streams are left out, so that a station starts on its proxy
/// or its own server at once; a station with only HLS keeps it, as there
/// is nothing else to try.
List<T> orderStreams<T>(
  List<T> streams, {
  required bool directFirst,
  bool withoutHls = false,
}) {
  final direct = streams.where((stream) => !isHlsStream(stream)).toList();
  if (withoutHls && direct.isNotEmpty) return direct;
  if (!directFirst) return streams;
  return [...direct, ...streams.where(isHlsStream)];
}
