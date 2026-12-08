"""The vocals of a song, without the band: BS-RoFormer, through python-audio-separator (PyTorch, on
CUDA or the CPU) or, on an Apple Silicon Mac, its MLX port (mlx-audio-separator): ten times faster
there than PyTorch on Metal for the same model (28 s against 282 s for a 3.4-minute song, M5 Pro)."""
import shutil
from pathlib import Path

from .lazy import Lazy


class VocalSeparator(Lazy):
    def __init__(self, model_filename: str, model_dir: Path, device: str):
        super().__init__(own_thread=device == 'mps')
        self.model_filename, self.model_dir, self.device = model_filename, model_dir, device
        self.output_dir = model_dir / 'separated'

    def _load(self):
        if self.device == 'mps':
            from mlx_audio_separator import Separator
            # The checkpoint is converted to MLX once (with PyTorch) and the conversion kept.
            options = {'save_converted_safetensors': True}
        else:
            from audio_separator.separator import Separator
            options = {'use_autocast': self.device == 'cuda'}
        self.output_dir.mkdir(parents=True, exist_ok=True)
        separator = Separator(model_file_dir=str(self.model_dir), output_dir=str(self.output_dir),
                              output_format='FLAC', output_single_stem='Vocals', **options)
        separator.load_model(model_filename=self.model_filename)
        return separator

    def vocals(self, mix: Path, folder: Path) -> Path:
        """The vocals of `mix` (any format libsndfile reads: WAV, FLAC), as FLAC in `folder`."""
        outputs = self.use(lambda separator: separator.separate(str(mix), {'Vocals': f'vocals-{folder.name}'}))
        if not outputs:      # mlx-audio-separator logs its error and returns no file
            raise RuntimeError(f'The separation of {mix.name} failed: see the log')
        path = Path(outputs[0])
        path = path if path.is_absolute() else self.output_dir / path
        return Path(shutil.move(str(path), str(folder / 'vocals.flac')))
