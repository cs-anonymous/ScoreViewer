import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from fastapi import HTTPException
from pydantic_ai.messages import ModelResponse

from . import agent_model
from .inspire import InspireJobs
from .omr import OmrJobs
from .omr_assistant import AssistantReply
from .omr_engine import recognize_pages


class ModelConcurrencyTests(IsolatedAsyncioTestCase):
    async def test_stream_and_nonstream_requests_share_ten_slots(self):
        release = asyncio.Event()
        full = asyncio.Event()
        running = peak = 0

        @asynccontextmanager
        async def model_call():
            nonlocal running, peak
            running += 1
            peak = max(peak, running)
            if running == 10:
                full.set()
            try:
                await release.wait()
                yield
            finally:
                running -= 1

        async def request(*args):
            async with model_call():
                return ModelResponse(parts=[])

        @asynccontextmanager
        async def stream(*args):
            async with model_call():
                yield SimpleNamespace(_request_start_ns=None)

        model = object.__new__(agent_model.OpenAIResponsesModel)
        model.__dict__['profile'] = {}

        async def consume():
            async with model.request_stream([], None, None):
                pass

        with (patch.object(agent_model, 'llm_slots', asyncio.Semaphore(agent_model.LLM_CONCURRENCY)),
              patch.object(agent_model.ResponsesModel, 'request', request),
              patch.object(agent_model.ResponsesModel, 'request_stream', stream)):
            tasks = [asyncio.create_task(consume() if i % 2 else model.request([], None, None)) for i in range(16)]
            try:
                await asyncio.wait_for(full.wait(), 2)
                self.assertEqual(running, 10)
            finally:
                release.set()
                await asyncio.gather(*tasks)
        self.assertEqual(peak, 10)


class ReviewConcurrencyTests(IsolatedAsyncioTestCase):
    async def test_completed_review_can_run_again_and_keeps_both_notes(self):
        with TemporaryDirectory() as root:
            jobs = OmrJobs(Path(root), str, None, None)
            key = 'c' * 32
            attempts = 0

            async def review(image, number, base, request, *, on_model_start, **kwargs):
                nonlocal attempts
                attempts += 1
                on_model_start()
                kern = base.replace('1c', '1d') if attempts == 1 else base.replace('1d', '1e')
                return AssistantReply(message=f'Review pass {attempts}', kern=kern)

            with (patch('server.omr_review.available', return_value=True),
                  patch('server.omr_review.propose_kern', side_effect=review),
                  patch.object(jobs, 'prepare_chat_kern', side_effect=str),
                  patch.object(jobs, 'validate_chat_kern')):
                jobs.start()
                try:
                    with jobs.database() as db:
                        db.execute("INSERT INTO jobs (id,filename,status,created_at,title,owner) VALUES (?,'x.pdf','ready','','x','alice')", (key,))
                        db.execute("INSERT INTO pages (job,number,status,generated) VALUES (?,1,'ready',?)",
                                   (key, '**kern\n1c\n*-\n'))

                    async def wait_for_review():
                        while True:
                            with jobs.database() as db:
                                result = jobs.reviews.summary(db, key)
                            if result['status'] in {'ready', 'failed'}:
                                return result
                            await asyncio.sleep(.01)

                    first = jobs.reviews.start(key, 'alice', 'Check the page')
                    self.assertEqual((await asyncio.wait_for(wait_for_review(), 3))['status'], 'ready')
                    with jobs.database() as db:
                        self.assertIsNone(jobs.reviews.score_pages(db, key)[0]['draft'])
                    jobs.reviews.decide_page(key, 1, 'alice', first['id'], True)
                    second = jobs.reviews.start(key, 'alice', 'Check the page')
                    self.assertNotEqual(first['id'], second['id'])
                    self.assertEqual((await asyncio.wait_for(wait_for_review(), 3))['status'], 'ready')
                    with jobs.database() as db:
                        page = jobs.reviews.score_pages(db, key)[0]
                        self.assertEqual(page['draft'], '**kern\n1d\n*-\n')
                        self.assertEqual(jobs.reviews.suggestion(db, key, 1)['kern'], '**kern\n1e\n*-\n')
                        self.assertEqual(jobs.reviews.notes(db, key, 1), ['Review pass 1', 'Review pass 2'])
                finally:
                    await jobs.close()

    async def test_pages_overlap_and_only_failed_pages_retry(self):
        with TemporaryDirectory() as root:
            jobs = OmrJobs(Path(root), str, None, None)
            key = 'a' * 32
            attempts = Counter()
            all_started = asyncio.Event()

            async def review(image, number, base, request, *, on_model_start, **kwargs):
                on_model_start()
                attempts[number] += 1
                if len(attempts) == 3:
                    all_started.set()
                await asyncio.wait_for(all_started.wait(), 2)
                if number == 2 or (number == 3 and attempts[number] < 4):
                    raise HTTPException(503, 'Test model unavailable')
                return AssistantReply(message='Checked', kern='**kern\n4c\n*-\n' if number == 1 else None)

            with (patch('server.omr_review.available', return_value=True),
                  patch('server.omr_review.propose_kern', side_effect=review),
                  patch.object(jobs, 'prepare_chat_kern', side_effect=str),
                  patch.object(jobs, 'validate_chat_kern')):
                jobs.start()
                try:
                    with jobs.database() as db:
                        db.execute("INSERT INTO jobs (id,filename,status,created_at,title,owner) VALUES (?,'x.pdf','ready','','x','alice')", (key,))
                        db.executemany("INSERT INTO pages (job,number,status,generated) VALUES (?,?,'ready','**kern')",
                                       ((key, page) for page in range(1, 4)))
                    jobs.reviews.start(key, 'alice', 'Review pages')

                    async def finished():
                        while True:
                            with jobs.database() as db:
                                result = jobs.reviews.summary(db, key)
                            if result['status'] == 'failed':
                                return result
                            await asyncio.sleep(.01)

                    result = await asyncio.wait_for(finished(), 5)
                    self.assertEqual([p['status'] for p in result['pages']], ['changed', 'failed', 'unchanged'])
                    self.assertEqual(attempts, {1: 1, 2: 4, 3: 4})
                    jobs.reviews.apply(key, 'alice')
                    with jobs.database() as db:
                        first, failed, third = jobs.reviews.score_pages(db, key)
                        self.assertEqual(first['draft'], '**kern\n4c\n*-\n')
                        self.assertIsNone(failed['draft'])
                        self.assertEqual(third['proofreading_note'], 'Checked')
                        self.assertEqual(first['reviewed'], 1)
                finally:
                    await jobs.close()

    async def test_stop_retains_pending_page_for_verification(self):
        with TemporaryDirectory() as root:
            jobs = OmrJobs(Path(root), str, None, None)
            key = 'a' * 32
            cancelled = asyncio.Event()

            async def review(image, number, base, request, *, on_model_start, **kwargs):
                on_model_start()
                if number == 1:
                    return AssistantReply(message='Corrected pitch', kern='**kern\n4d\n*-\n')
                try:
                    await asyncio.Future()
                finally:
                    cancelled.set()

            async def wait_until_proposed():
                while True:
                    with jobs.database() as db:
                        summary = jobs.reviews.summary(db, key)
                        if [p['status'] for p in summary['pages']] == ['changed', 'running']:
                            return
                    await asyncio.sleep(.01)

            with (patch('server.omr_review.available', return_value=True),
                  patch('server.omr_review.propose_kern', side_effect=review),
                  patch.object(jobs, 'prepare_chat_kern', side_effect=str)):
                jobs.start()
                try:
                    with jobs.database() as db:
                        db.execute("INSERT INTO jobs (id,filename,status,created_at,title,owner) VALUES (?,'x.pdf','ready','','x','alice')", (key,))
                        db.executemany("INSERT INTO pages (job,number,status,generated) VALUES (?,?,'ready',?)",
                                       [(key, number, '**kern\n4c\n*-\n') for number in (1, 2)])
                    summary = jobs.reviews.start(key, 'alice', 'Review both pages')
                    await asyncio.wait_for(wait_until_proposed(), 3)
                    jobs.chat.cancel('alice', summary['agent_run'], stop_review=jobs.reviews.stop)
                    await asyncio.wait_for(cancelled.wait(), 3)
                    with jobs.database() as db:
                        result = jobs.reviews.summary(db, key)
                        self.assertEqual(result['status'], 'stopped')
                        self.assertEqual([p['status'] for p in result['pages']], ['changed', 'stopped'])
                        self.assertIsNone(jobs.reviews.score_pages(db, key)[0]['draft'])
                    jobs.reviews.decide_page(key, 1, 'alice', result['id'], True)
                    with jobs.database() as db:
                        first, second = jobs.reviews.score_pages(db, key)
                        self.assertEqual(first['draft'], '**kern\n4d\n*-\n')
                        self.assertEqual(first['proofreading_note'], 'Corrected pitch')
                        self.assertIsNone(second['draft'])
                finally:
                    await jobs.close()


class RecognitionConcurrencyTests(IsolatedAsyncioTestCase):
    async def test_all_pages_start_independent_processes(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            runtime = directory / 'transcoda/inference/runtime.py'
            runtime.parent.mkdir(parents=True)
            runtime.touch()
            pages = list(range(1, 13))
            started = []
            all_started = asyncio.Event()
            completed = {}

            async def launch(python, flag, script, workdir, number, **kwargs):
                started.append(int(number))
                if len(started) == len(pages):
                    all_started.set()

                class Worker:
                    returncode = 0

                    async def communicate(self):
                        await asyncio.wait_for(all_started.wait(), 2)
                        return f'{{"page":{number},"text":"Kern"}}'.encode(), None

                return Worker()

            with (patch.dict('os.environ', {'SCOREVIEWER_TRANSCODA_DIR': root}),
                  patch('server.omr_engine.asyncio.create_subprocess_exec', side_effect=launch)):
                await recognize_pages(directory, pages, lambda page, text, error: completed.update({page: (text, error)}))
            self.assertCountEqual(started, pages)
            self.assertEqual(completed, dict.fromkeys(pages, ('Kern', None)))


class SynthesisConcurrencyTests(TestCase):
    def test_same_account_can_start_two_renderers(self):
        jobs = InspireJobs()
        overlapping = Barrier(2, timeout=2)
        all_saved = Event()
        saved = []

        def render(*args):
            overlapping.wait()
            return 1

        def save(key, directory):
            saved.append(key)
            if len(saved) == 2:
                all_saved.set()
            return 'score'

        with (patch('server.inspire.configuration', return_value=True),
              patch('server.inspire.render', side_effect=render)):
            first = jobs.start('alice', 'Kern', save, model='published', labels={})
            second = jobs.start('alice', 'Kern', save, model='published', labels={})
            self.assertTrue(all_saved.wait(3))
        self.assertCountEqual(saved, [first['id'], second['id']])
