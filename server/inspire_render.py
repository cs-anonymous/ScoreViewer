"""Render one score MIDI using INSPIRE's published Pianist Transformer."""

import sys


def main(checkpoint, source, output, device):
    import torch
    from miditoolkit import MidiFile
    from src.model.generate import batch_performance_render
    from src.model.pianoformer import PianoT5Gemma

    torch.set_num_threads(4)
    model = PianoT5Gemma.from_pretrained(
        checkpoint, torch_dtype=torch.float32 if device == 'cpu' else torch.bfloat16, local_files_only=True,
    ).to(device).eval()
    performances, _ = batch_performance_render(model, [MidiFile(source)], device=device)
    performances[0].dump(output)


if __name__ == '__main__':
    main(*sys.argv[1:])
