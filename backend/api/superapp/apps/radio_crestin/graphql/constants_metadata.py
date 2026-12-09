STATIONS_METADATA_GRAPHQL_QUERY = '''
query GetStationsMetadata($timestamp: Int, $changes_from_timestamp: Int, $station_slugs: [String!], $exclude_station_slugs: [String!]) @cached(ttl: 0) {
  stations_metadata(timestamp: $timestamp, changes_from_timestamp: $changes_from_timestamp, station_slugs: $station_slugs, exclude_station_slugs: $exclude_station_slugs) {
    id
    slug
    title
    uptime {
      is_up
      latency_ms
      timestamp
    }
    now_playing {
      timestamp
      listeners
      recording_started_at
      recording_rate
      song {
        id
        name
        thumbnail_url
        has_lyrics
        youtube_url
        categories
        artist {
          id
          name
          thumbnail_url
        }
      }
    }
  }
}
'''

STATIONS_METADATA_HISTORY_GRAPHQL_QUERY = '''
query GetStationsMetadataHistory($station_slug: String!, $from_timestamp: Int, $to_timestamp: Int) @cached(ttl: 0) {
  stations_metadata_history(station_slug: $station_slug, from_timestamp: $from_timestamp, to_timestamp: $to_timestamp) {
    station_id
    station_slug
    station_title
    from_timestamp
    to_timestamp
    count
    history {
      timestamp
      listeners
      recording_started_at
      recording_rate
      song {
        id
        name
        thumbnail_url
        has_lyrics
        youtube_url
        categories
        artist {
          id
          name
          thumbnail_url
        }
      }
    }
  }
}
'''
