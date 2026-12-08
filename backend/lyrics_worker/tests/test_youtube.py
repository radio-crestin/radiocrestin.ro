import unittest

from lyrics_worker.youtube import YouTube

SONG_ART = 'https://lh3.googleusercontent.com/art=w120-h120-l90-rj'
VIDEO_FRAME = 'https://i.ytimg.com/vi/vid/hqdefault.jpg'


class FakeMusic:
    def search(self, query, filter, limit):
        if filter == 'songs':
            return [{'videoId': 'song', 'title': 'Song', 'duration_seconds': 200,
                     'thumbnails': [{'url': SONG_ART, 'width': 120}]}]
        return [{'videoId': 'vid', 'title': 'Song (Official Video)', 'duration_seconds': 210,
                 'thumbnails': [{'url': VIDEO_FRAME, 'width': 400}]}]


class SearchCoverTests(unittest.TestCase):
    def test_a_songs_cover_is_its_album_art_and_a_music_video_keeps_its_own_best_thumbnail(self):
        youtube = YouTube()
        youtube._music = FakeMusic
        youtube._video_search = lambda query, limit: []
        found = {c.video_id: c for c in youtube.search('Song', 'Artist')}
        self.assertEqual(found['song'].cover_url, 'https://lh3.googleusercontent.com/art=w1200-h1200-l90-rj')
        # Empty: the download writes the video's best thumbnail (up to 1280x720), not the 400x225 frame.
        self.assertEqual(found['vid'].cover_url, '')


if __name__ == '__main__':
    unittest.main()
