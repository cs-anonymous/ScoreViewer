"""Run the editor's Kern rhythm checker for MuseAgent."""

import asyncio
import json
import subprocess
from pathlib import Path

from fastapi import HTTPException
from pydantic_ai import ModelRetry


CHECKER = Path(__file__).resolve().parents[1] / 'tools' / 'kern-rhythm.cjs'


async def kern_rhythm_issues(kern):
    try:
        result = await asyncio.to_thread(
            subprocess.run, ['node', str(CHECKER)], input=kern, text=True,
            capture_output=True, timeout=20, check=True,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise HTTPException(422, 'Could not check the rhythm of this Kern source.') from exc


async def check_kern_rhythm(kern: str):
    """Check the complete proposed Kern for rhythmic alignment and return source lines and reasons."""
    try:
        return await kern_rhythm_issues(kern)
    except HTTPException as exc:
        raise ModelRetry(str(exc.detail)) from exc


class InvalidKernRhythm(HTTPException):
    def __init__(self, issues):
        details = '\n'.join(f"Line {issue['line']} · {issue['message']}" for issue in issues[:30])
        if len(issues) > 30:
            details += f'\n{len(issues) - 30} further rhythm errors.'
        super().__init__(422, 'Correct the rhythm in the proposed Kern before submitting it again.\n' + details)


async def require_aligned_kern(kern):
    if issues := await kern_rhythm_issues(kern):
        raise InvalidKernRhythm(issues)
