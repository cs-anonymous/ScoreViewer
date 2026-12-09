import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from .agent_context import context_window
from .agent_store import automatic_heading, thread_summary
from .omr import OmrJobs
from .omr_chat import Context


class AgentHistoryTests(IsolatedAsyncioTestCase):
    async def test_cancel_preserves_streamed_reply(self):
        with TemporaryDirectory() as root:
            jobs = OmrJobs(Path(root), str, None, None)
            jobs.prepare_database()
            jobs.chat.recover()
            context = Context('alice', 'general')
            thread = jobs.chat.state(context)['id']
            streaming = asyncio.Event()

            async def reply(history, emit):
                emit('text', text='First')
                emit('text', text=' second')
                streaming.set()
                await asyncio.Future()

            run = jobs.chat.submit(context, thread, 'ask', 'Question', reply, require_model=False)['run']
            await asyncio.wait_for(streaming.wait(), 2)
            jobs.chat.cancel('alice', run, stop_review=jobs.reviews.stop)
            await asyncio.gather(jobs.chat.tasks[run], return_exceptions=True)
            state = jobs.chat.state(context, thread)
            self.assertEqual(state['messages'][-1]['text'], 'First second')
            self.assertEqual(len(state['messages']), 2)

    async def test_long_conversation_keeps_a_summary_and_recent_turns(self):
        with TemporaryDirectory() as root:
            jobs = OmrJobs(Path(root), str, None, None)
            jobs.prepare_database()
            store = jobs.chat.store
            with jobs.database() as db:
                thread = store.create(db, 'alice', 'score', 'piece', 'Piece')['id']
            for number in range(7):
                run = str(number)
                store.start(run, thread, 'ask', 0, f'Question {number}')
                store.finish(run, thread, f'Answer {number}')
            cached = store.start('new', thread, 'ask', 0, 'Follow-up')
            with patch('server.omr_chat.run_agent', new_callable=AsyncMock, return_value='The form is ABA.') as model:
                history = await jobs.chat.compact_history(thread, *cached, lambda *args, **kwargs: None)
                self.assertEqual(len(history), 14)
                model.assert_not_awaited()
                window = context_window.set(1024)
                try:
                    history = await jobs.chat.compact_history(thread, *cached, lambda *args, **kwargs: None, prompt='x' * 2600)
                finally:
                    context_window.reset(window)
                summarized = json.loads(model.call_args.args[1])
                self.assertEqual(summarized['messages'][0]['text'], 'Question 0')
                self.assertEqual(summarized['messages'][-1]['text'], 'Question 6')
            self.assertIn('The form is ABA.', history[0].content)
            self.assertEqual(history[-1].content, 'Answer 6')
            store.finish('new', thread, 'Follow-up answer')
            summary, recent = store.start('next', thread, 'ask', 0, 'Next question')
            self.assertEqual(summary, 'The form is ABA.')
            self.assertEqual(recent[0]['text'], 'Answer 6')
            self.assertEqual(len(store.state('alice', thread, 'score', 'piece', 0)['messages']), 17)


class AgentStoreTests(TestCase):
    def setUp(self):
        self.addCleanup((root := TemporaryDirectory()).cleanup)
        self.jobs = OmrJobs(Path(root.name), str, None, None)
        self.store = self.jobs.chat.store

    def test_migrates_transcript_and_pending_edit_once(self):
        with self.jobs.database() as db:
            db.executescript("""
                CREATE TABLE omr_chat_threads (position INTEGER, owner TEXT, job TEXT, page INTEGER, id TEXT, metadata TEXT);
                CREATE TABLE omr_chat_items (position INTEGER, thread TEXT, item TEXT);
            """)
            metadata = {'metadata': {'pages': {'0': {'suggestion': {'id': 'preview', 'kern': '4d', 'base': '4c'}}}}}
            item = {'id': 'old-message', 'type': 'user_message', 'content': [{'text': 'Change C to D'}]}
            db.execute('INSERT INTO omr_chat_threads VALUES (1,?,?,0,?,?)',
                       ('alice', 'reader:sample', 'old-thread', json.dumps(metadata)))
            db.execute('INSERT INTO omr_chat_items VALUES (1,?,?)', ('old-thread', json.dumps(item)))

        self.jobs.prepare_database()
        self.jobs.prepare_database()
        state = self.store.state('alice', 'old-thread', 'score', 'sample', 0)
        self.assertEqual([item['id'] for item in state['messages']], ['old-message'])
        self.assertEqual(state['suggestion']['id'], 'preview')
        for owner, score in (('bob', 'sample'), ('alice', 'other')):
            with self.assertRaises(HTTPException) as error:
                self.store.state(owner, 'old-thread', 'score', score, 0)
            self.assertEqual(error.exception.status_code, 404)

    def test_persists_ordered_events_for_reconnection_with_isolated_runs(self):
        self.jobs.prepare_database()
        with self.jobs.database() as db:
            thread = self.store.create(db, 'alice', 'general', '', 'General')['id']
        self.store.start('running', thread, 'ask', 0, 'Question')
        with self.assertRaises(HTTPException) as error:
            self.store.start('duplicate', thread, 'ask', 0, 'Question')
        self.assertEqual(error.exception.status_code, 409)
        self.store.publish('running', 'text', text='First')
        state, events = self.store.events('alice', 'running', 0)
        self.assertEqual(state, 'running')
        first = events[0]['seq']
        self.store.publish('running', 'text', text=' Second')
        self.store.finish('running', thread, 'First Second')
        state, replay = self.store.events('alice', 'running', first)
        self.assertEqual(state, 'completed')
        self.assertEqual([json.loads(item['payload'])['type'] for item in replay], ['text', 'done'])
        with self.assertRaises(HTTPException) as error:
            self.store.events('bob', 'running', first)
        self.assertEqual(error.exception.status_code, 404)

    def test_migrates_and_clears_proposals_by_kind(self):
        self.jobs.prepare_database()
        with self.jobs.database() as db:
            thread = self.store.create(db, 'alice', 'score', 'piece', 'Piece')['id']
        self.store.start('old-edit', thread, 'edit', 0, 'Edit the score')
        with self.jobs.database() as db:
            db.execute("DELETE FROM agent_migrations WHERE name='proposal-kinds'")
            db.execute("UPDATE agent_runs SET state='completed', artifact=? WHERE id='old-edit'",
                       (json.dumps({'id': 'old-kern'}),))
        self.jobs.prepare_database()
        self.jobs.prepare_database()

        def state():
            return self.store.state('alice', thread, 'score', 'piece', 0)

        self.assertEqual(state()['suggestion']['id'], 'old-kern')
        self.store.start('combined', thread, 'ask', 0, 'Edit and annotate the score')
        self.store.finish('combined', thread, 'Staged', {
            'edit': {'id': 'new-kern'}, 'annotate': {'id': 'annotations'},
        })
        self.assertEqual(state()['suggestion']['id'], 'new-kern')
        self.assertEqual(state()['annotations']['id'], 'annotations')
        self.store.clear('alice', thread, 0, 'annotations', 'annotate')
        self.assertEqual(state()['suggestion']['id'], 'new-kern')
        self.assertIsNone(state()['annotations'])
        self.store.clear('alice', thread, 0, 'new-kern', 'edit')
        self.assertIsNone(state()['suggestion'])

    def test_conversation_titles_and_owner_scoped_deletion(self):
        self.jobs.prepare_database()
        with self.jobs.database() as db:
            automatic = self.store.create(db, 'alice', 'score', 'piece', 'Song title', automatic=True)['id']
            custom = self.store.create(db, 'alice', 'score', 'piece', 'Song title')['id']
        self.store.start('sample-run', automatic, 'ask', 0, '  Explain the form\n briefly ')
        threads = {item['id']: thread_summary(item, 'Song title') for item in self.store.list_threads('alice')}
        self.assertEqual(threads[automatic]['title'], 'Explain the form briefly')
        self.assertEqual(threads[automatic]['context_title'], 'Song title')
        self.assertEqual(threads[custom]['title'], 'Song title')
        with self.assertRaises(HTTPException) as blocked:
            self.store.delete('alice', automatic)
        self.assertEqual(blocked.exception.status_code, 409)
        self.store.finish('sample-run', automatic, 'The form is ABA.')
        with self.assertRaises(HTTPException) as forbidden:
            self.store.delete('bob', automatic)
        self.assertEqual(forbidden.exception.status_code, 404)
        self.store.delete('alice', automatic)
        self.assertEqual([item['id'] for item in self.store.list_threads('alice')], [custom])
        with self.assertRaises(HTTPException) as deleted:
            self.store.events('alice', 'sample-run', 0)
        self.assertEqual(deleted.exception.status_code, 404)

    def test_automatic_heading_uses_a_short_phrase(self):
        self.assertEqual(automatic_heading('Could you analyze the form of this piece?'), 'Could you analyze the form of…')
        self.assertEqual(automatic_heading('请分析乐曲结构。再看结尾。'), '请分析乐曲结构…')
        self.assertEqual(automatic_heading('Pages 2–3 · Generate annotations\nAdd fingering.'), 'Pages 2–3 · Annotations')
