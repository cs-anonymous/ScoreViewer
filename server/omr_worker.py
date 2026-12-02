"""Emit one JSON result per page using Transcoda's published inference settings."""

import json
import os
import sys
import traceback
from contextlib import redirect_stdout
from pathlib import Path


def recognize(directory: Path, pages: list[int], emit):
    # The parent starts this interpreter in the separately installed Transcoda checkout.
    sys.path.insert(0, str(Path.cwd()))
    import torch
    from PIL import Image
    from transcoda.inference.assets import resolve_checkpoint
    from transcoda.inference.runtime import GenerationOptions, InferenceRuntime, PreprocessingOptions

    torch.set_num_threads(int(os.environ.get('SCOREVIEWER_TRANSCODA_THREADS', '4')))
    device = torch.device(os.environ.get('SCOREVIEWER_TRANSCODA_DEVICE', 'cpu'))
    checkpoint = os.environ.get('SCOREVIEWER_TRANSCODA_CHECKPOINT')
    runtime = InferenceRuntime.load(resolve_checkpoint(Path(checkpoint) if checkpoint else None),
                                    device=device, use_grammar=True,
                                    grammar_path=Path('grammars/kern-transcoda-v2.gbnf'))
    preprocessing = PreprocessingOptions(normalize_layout=False, whitespace_trim=False)
    generation = GenerationOptions(max_length=2048, strategy='greedy', num_beams=1,
                                   repetition_penalty=1.1, length_penalty=1.0)

    for page in pages:
        try:
            with Image.open(directory / f'page-{page}.png') as image:
                result = runtime.run(image.convert('RGB'), preprocessing=preprocessing, generation=generation,
                                     use_grammar=True, use_spine_structure_constraints=True,
                                     spine_structure_barline_width='compact', spine_structure_empty_field_mode='data_only')
            text = result.kern_text.rstrip('\r\n')
            if not text.strip():
                emit(page=page, error='Transcoda found no notation on this page.')
                continue
            if result.generation_metadata['truncated']:
                text = '!! Transcoda stopped before completing this page. Check the end against the original.\n' + text
            emit(page=page, text=text + '\n')
        except Exception:
            traceback.print_exc()
            emit(page=page, error='Transcoda could not recognize this page. Check the server log.')


if __name__ == '__main__':
    output = sys.stdout

    def emit(**message):
        print(json.dumps(message), file=output, flush=True)

    try:
        with redirect_stdout(sys.stderr):
            recognize(Path(sys.argv[1]), [int(page) for page in sys.argv[2:]], emit)
    except Exception:
        traceback.print_exc()
        emit(fatal='Could not initialize Transcoda. Check the Python environment, checkpoint and device in the server log.')
        sys.exit(1)
