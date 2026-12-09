"""Prepare source pages and run the isolated Transcoda interpreter."""

import asyncio
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageOps


MAX_PAGES = 100
MAX_IMAGE_PIXELS = 64_000_000
PREVIEW_EDGE = 2480
IMAGE_FORMATS = ('PNG', 'JPEG', 'WEBP')
ROOT = Path(__file__).resolve().parents[1]


def _poppler(command: list[str], error: str, timeout: int) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors='replace',
                                env={**os.environ, 'LC_ALL': 'C'}, timeout=timeout)
    except FileNotFoundError as exc:
        raise RuntimeError('Install poppler-utils to convert PDF files.') from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError('PDF preparation timed out.') from exc
    if result.returncode:
        raise ValueError(error)
    return result.stdout


def _rasterize_pdf(source: Path, directory: Path) -> int:
    info = _poppler(['pdfinfo', str(source)], 'Could not read the PDF. Check whether it is damaged or password-protected.', 20)
    match = re.search(r'^Pages:\s+(\d+)\s*$', info, re.MULTILINE)
    if not match or int(match[1]) < 1:
        raise ValueError('The PDF has no readable pages.')
    count = int(match[1])
    if count > MAX_PAGES:
        raise ValueError(f'Upload a PDF with at most {MAX_PAGES} pages.')
    _poppler(['pdftoppm', '-png', '-scale-to', str(PREVIEW_EDGE), '-cropbox',
              str(source), str(directory / 'raster')], 'Could not rasterize the PDF pages.', 300)
    rendered = sorted(directory.glob('raster-*.png'))
    if len(rendered) != count:
        raise ValueError('Could not rasterize all PDF pages.')
    for number, page in enumerate(rendered, 1):
        page.rename(directory / f'page-{number}.png')
    return count


def stage_source(source: Path, directory: Path) -> int:
    source = source.resolve()
    directory = directory.resolve()
    with source.open('rb') as stream:
        is_pdf = b'%PDF-' in stream.read(1024)
    if is_pdf:
        return _rasterize_pdf(source, directory)
    try:
        with Image.open(source, formats=IMAGE_FORMATS) as upload:
            if upload.width * upload.height > MAX_IMAGE_PIXELS:
                raise ValueError('The image exceeds 64 megapixels.')
            if getattr(upload, 'is_animated', False):
                raise ValueError('Use one still image or a multi-page PDF.')
            image = ImageOps.exif_transpose(upload)
            image.thumbnail((PREVIEW_EDGE, PREVIEW_EDGE), Image.Resampling.LANCZOS)
            if 'A' in image.getbands() or 'transparency' in image.info:
                rgb = Image.new('RGB', image.size, 'white')
                rgba = image.convert('RGBA')
                rgb.paste(rgba, mask=rgba.getchannel('A'))
            else:
                rgb = image.convert('RGB')
            rgb.save(directory / 'page-1.png')
    except Image.DecompressionBombError as exc:
        raise ValueError('The image exceeds 64 megapixels.') from exc
    except (OSError, SyntaxError) as exc:
        raise ValueError('Use a readable PDF, PNG, JPEG, or WebP file.') from exc
    return 1


async def recognize_pages(directory: Path, numbers: list[int], on_page: Callable[[int, str | None, str | None], None]) -> None:
    if not numbers:
        return
    transcoda = Path(os.environ.get('SCOREVIEWER_TRANSCODA_DIR') or ROOT.parent / 'transcoda').expanduser().resolve()
    if not (transcoda / 'transcoda' / 'inference' / 'runtime.py').is_file():
        raise RuntimeError('Transcoda is unavailable. Set SCOREVIEWER_TRANSCODA_DIR to its checkout.')
    venv_python = transcoda / '.venv' / 'bin' / 'python'
    python = os.environ.get('SCOREVIEWER_TRANSCODA_PYTHON') or (str(venv_python) if venv_python.is_file() else sys.executable)
    checkpoint = os.environ.get('SCOREVIEWER_TRANSCODA_CHECKPOINT')
    if checkpoint:
        checkpoint = str(Path(checkpoint).expanduser().resolve())
    async def recognize(number):
        try:
            worker = await asyncio.create_subprocess_exec(
                os.path.expanduser(python), '-u', str(Path(__file__).with_name('omr_worker.py')),
                str(directory.resolve()), str(number), cwd=transcoda,
                env={**os.environ, 'SCOREVIEWER_TRANSCODA_CHECKPOINT': checkpoint or '', 'TOKENIZERS_PARALLELISM': 'false'},
                stdout=asyncio.subprocess.PIPE,
            )
        except OSError:
            on_page(number, None, 'Could not start the Transcoda Python interpreter. Check SCOREVIEWER_TRANSCODA_PYTHON.')
            return
        try:
            stdout, _ = await worker.communicate()
        finally:
            if worker.returncode is None:
                try:
                    worker.kill()
                except ProcessLookupError:
                    pass
                await worker.wait()
        try:
            message = json.loads(stdout)
        except (json.JSONDecodeError, UnicodeError):
            message = None
        if not isinstance(message, dict):
            on_page(number, None, 'The Transcoda worker exited before returning a valid result. Check the server log.')
        elif message.get('fatal'):
            on_page(number, None, message['fatal'])
        elif worker.returncode != 0 or message.get('page') != number:
            on_page(number, None, 'The Transcoda worker did not return the requested page. Check the server log.')
        else:
            on_page(number, message.get('text'), message.get('error'))

    results = await asyncio.gather(*(recognize(number) for number in numbers), return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result
