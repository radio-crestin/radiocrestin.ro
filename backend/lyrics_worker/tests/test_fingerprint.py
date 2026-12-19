from array import array

from lyrics_worker import fingerprint


def test_the_sound_starts_after_the_recordings_silence():
    rate = 11025
    silence, tone = [0] * int(rate * 0.73), [3000 if i % 20 < 10 else -3000 for i in range(rate)]
    pcm = array('h', silence + tone).tobytes()
    assert abs(fingerprint.sound_start(pcm, rate) - 0.73) <= fingerprint.FRAME_SECONDS
    assert fingerprint.sound_start(array('h', tone).tobytes(), rate) == 0.0
