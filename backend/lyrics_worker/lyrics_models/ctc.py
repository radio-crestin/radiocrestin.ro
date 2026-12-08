"""CTC forced alignment: where each letter of known lyrics is sung, from a CTC model's per-frame
letter probabilities (Viterbi over the letters with optional blanks between them)."""
from dataclasses import dataclass

import numpy as np

NEG = -1e30


@dataclass(frozen=True)
class Path:
    token_frames: list[tuple[int, int]]   # first and last frame of each token
    score: float                          # mean log-probability over the frames on tokens


def align(log_probs: np.ndarray, tokens: list[int], blank: int) -> Path | None:
    """The most likely path through `tokens` (frames x vocabulary log-probabilities); None when the
    audio is shorter than the tokens."""
    frames, count = log_probs.shape[0], len(tokens)
    if count == 0 or frames < count:
        return None
    states = np.full(2 * count + 1, blank, dtype=np.int64)
    states[1::2] = tokens
    # A token may follow the one before the blank directly unless it repeats it.
    skip = np.zeros(len(states), dtype=bool)
    skip[3::2] = states[3::2] != states[1:-2:2]
    emissions = log_probs[:, states]
    score = np.full(len(states), NEG)
    score[:2] = emissions[0, :2]
    moves = np.zeros((frames, len(states)), dtype=np.int8)
    for frame in range(1, frames):
        one = np.concatenate(([NEG], score[:-1]))
        two = np.concatenate(([NEG, NEG], score[:-2]))
        two[~skip] = NEG
        candidates = np.stack((score, one, two))
        move = candidates.argmax(axis=0)
        moves[frame] = move
        score = candidates[move, np.arange(len(states))] + emissions[frame]
    state = len(states) - 1 if score[-1] >= score[-2] else len(states) - 2
    path = np.empty(frames, dtype=np.int64)
    for frame in range(frames - 1, -1, -1):
        path[frame] = state
        # int(): NumPy 2 would make the state an int8 (the moves' type), which overflows past 127.
        state -= int(moves[frame, state])
    on_tokens = path % 2 == 1
    token_frames = []
    for index in range(count):
        where = np.flatnonzero(path == 2 * index + 1)
        token_frames.append((int(where[0]), int(where[-1])))
    mean = float(emissions[np.arange(frames), path][on_tokens].mean())
    return Path(token_frames, mean)
