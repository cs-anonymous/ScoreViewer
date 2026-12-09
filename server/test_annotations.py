import json
import tempfile
import asyncio
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from server.annotation_assistant import ProposalReply, ProposalRequest, assistant_scope, parse_proposals, propose
from server.annotation_tsv import format_tsv, parse_tsv
from server.annotations import AnnotationGroup, AnnotationStore, group_chords_by_page, migrate_groups, score_index, validate_groups


KERN = """**kern	**kern
*clefF4	*clefG2
*M4/4	*M4/4
=1	=1
4C	4e
4D	4f 4a
4E	4g
4F	4a
!!LO:PB:g=original
=2	=2
4G	4cc
4A	4dd
4B	4ee
4c	4ff
==	==
*-	*-
"""
FINGER = {
    'id': 'f1', 'type': 'fingering', 'page': 1, 'color': '#2457a7', 'description': 'Turn here',
    'items': [{'target': 'note-L6F2S2', 'digit': 3, 'hand': 'right'}],
}
CHORD = {
    'id': 'c1', 'type': 'text', 'page': 1, 'color': '#7546A3',
    'items': [{'target': 'measure-L1', 'staff': 1, 'offset': '1', 'role': 'chord', 'text': 'F/A'}],
}


class AnnotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = score_index(KERN)

    def test_versioned_and_owner_scoped_compare_and_write(self):
        with tempfile.TemporaryDirectory() as directory:
            store = AnnotationStore(Path(directory))
            store.prepare()
            scope = ('first-user', 'shared-score', 'a' * 64)
            groups = [AnnotationGroup.model_validate(FINGER).record()]
            revision, saved = store.save(scope, self.index['digest'], 0, groups)
            self.assertEqual(revision, 1)
            self.assertIsNotNone(saved[0]['updated_at'])
            self.assertEqual(store.save(scope, self.index['digest'], 0, groups), (revision, saved))
            self.assertEqual(store.fetch(('other-user', *scope[1:])), ('', 0, []))
            with self.assertRaises(HTTPException) as conflict:
                store.save(scope, self.index['digest'], 0, [])
            self.assertEqual(conflict.exception.status_code, 409)

    def test_raw_tsv_round_trips_color_and_multiline_text(self):
        revision = 'a' * 64
        chord = {**CHORD, 'color': '#008000', 'description': 'Harmony\n"Opening"\tA', 'source': 'assistant'}
        document = format_tsv(revision, self.index['digest'], [chord])
        self.assertIn('[chord-1]\t1\t#008000', document)
        self.assertNotIn('\tchord\t', document)
        parsed, = parse_tsv(document, revision, 0, self.index, [chord])
        self.assertEqual(parsed.id, chord['id'])
        self.assertEqual(parsed.items[0].role, 'chord')
        self.assertEqual(parsed.color, chord['color'])
        self.assertEqual(parsed.description, chord['description'])
        self.assertEqual(parsed.items[0].text, 'F/A')
        with self.assertRaises(ValueError):
            parse_tsv(document, 'b' * 64, 0, self.index)
        with self.assertRaises(ValueError):
            parse_tsv(document.replace('!annotations\t2', '!annotations\t1'), revision, 0, self.index)

    def test_existing_layers_get_numbered_headings_and_separate_text_from_chords(self):
        with tempfile.TemporaryDirectory() as directory:
            store = AnnotationStore(Path(directory))
            store.prepare()
            scope = ('first-user', 'score', 'a' * 64)
            mixed = {**CHORD, 'items': [*CHORD['items'], {**CHORD['items'][0], 'role': 'text', 'offset': '0'}]}
            with closing(store.connect()) as db, db:
                prior = [AnnotationGroup.model_validate(group).record() for group in [mixed, FINGER]]
                store.upsert(db, scope, self.index['digest'], 1, prior)
            store.prepare()
            store.prepare()
            _, revision, groups = store.fetch(scope)
            self.assertEqual(revision, 2)
            document = format_tsv(scope[-1], self.index['digest'], groups)
            self.assertIn('[text-1]\t', document)
            self.assertIn('[chord-1]\t', document)
            self.assertIn('[fingering-1]\t', document)
            self.assertEqual(groups[0]['id'], mixed['id'])
            self.assertEqual([group.id for group in parse_tsv(document, scope[-1], revision, self.index, groups)],
                             [group['id'] for group in groups])

    def test_merges_chords_by_page_and_keeps_other_annotations(self):
        first = {**CHORD, 'source': 'assistant'}
        second = {**first, 'id': 'second', 'items': [{**first['items'][0], 'offset': '2', 'text': 'G'}]}
        mixed = {**first, 'id': 'mixed', 'items': [
            {**first['items'][0], 'offset': '3', 'text': 'C'},
            {**first['items'][0], 'offset': '0', 'role': 'text', 'text': 'Opening'},
        ]}
        later = {**first, 'id': 'later', 'page': 2, 'items': [
            {**first['items'][0], 'target': self.index['measures'][1]},
        ]}
        merged = group_chords_by_page([first, second, mixed, later, FINGER], self.index['targets'], {1, 2}, color='#008000')
        self.assertEqual([group['id'] for group in merged], ['c1', 'mixed', 'later', 'f1'])
        self.assertEqual([item['text'] for item in merged[0]['items']], ['F/A', 'G', 'C'])
        self.assertEqual([merged[i]['color'] for i in (0, 2)], ['#008000', '#008000'])
        self.assertEqual(merged[1]['color'], mixed['color'])
        self.assertEqual(merged[1]['items'], mixed['items'][1:])
        self.assertEqual(merged[3], FINGER)

    def test_annotation_targets_and_conservative_migration(self):
        self.assertEqual(self.index['targets']['note-L11F2']['page'], 2)
        original = [AnnotationGroup.model_validate(group) for group in (FINGER, CHORD)]
        validate_groups(original, self.index)
        with self.assertRaisesRegex(HTTPException, 'belongs to page 1'):
            validate_groups([original[0].model_copy(update={'page': 2})], self.index)
        groups = [group.record() for group in original]
        migrated, skipped = migrate_groups(groups, self.index, score_index('!!!OTL: Added title\n' + KERN))
        self.assertFalse(skipped)
        self.assertEqual(migrated[0]['items'][0]['target'], 'note-L7F2S2')
        self.assertEqual(migrated[1]['items'][0]['target'], 'measure-L1')
        rewritten = KERN.replace('4D\t4f 4a', '4D\t4f 4b').replace('4F\t4a', '4F\t4b').replace('4c\t4ff', '4c\t4gg')
        self.assertEqual(migrate_groups(groups, self.index, score_index(rewritten)), ([], ['f1', 'c1']))

    def test_assistant_rejects_outside_notes_and_overlapping_fingers(self):
        request = ProposalRequest(score_revision='a' * 64, tasks=['suggest_fingering'],
                                  start_page=1, end_page=1, hand='right')
        events, beats, note_ids, beat_ids = assistant_scope(request, self.index, [])
        addresses = {event['target']: event['id'] for event in events}
        first, second = (addresses['note-L6F2S1'], addresses['note-L6F2S2'])
        outside = addresses['note-L11F2']
        self.assertNotIn(outside, note_ids)
        reply = ProposalReply.model_validate({'annotations': [{
            'type': 'fingering', 'hand': 'right', 'notes': [
                {'id': first, 'digit': 2}, {'id': second, 'digit': 2}, {'id': outside, 'digit': 3},
            ],
        }]})
        groups, rejected = parse_proposals(reply, request, {item['id']: item for item in events},
                                           beats, note_ids, beat_ids, self.index)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]['items']), 1)
        self.assertEqual(len(rejected), 2)

    def test_requests_process_each_page_with_read_only_neighboring_context(self):
        request = ProposalRequest(score_revision='a' * 64, tasks=['identify_chords'], start_page=1, end_page=2)
        scope = assistant_scope(request, self.index, [])
        events = []

        async def collect():
            second_started = asyncio.Event()

            async def generate(instructions, prompt, *, on_model_start, **kwargs):
                on_model_start()
                payload = json.loads(prompt)
                if payload['page'] == 1:
                    await asyncio.wait_for(second_started.wait(), 1)
                    return ProposalReply.model_validate({'annotations': [{
                        'type': 'text', 'role': 'chord', 'text': 'C', 'beatId': payload['editableBeatIds'][0],
                    }]})
                second_started.set()
                raise HTTPException(504, 'Test timeout')

            with patch('server.annotation_assistant.run_agent', side_effect=generate) as model:
                result = await propose(request, self.index, scope, lambda event, **data: events.append(data))
            return result, model.call_args_list

        result, calls = asyncio.run(collect())
        self.assertEqual(events[0], {'start': 1, 'statuses': ['queued', 'queued']})
        self.assertIn({'start': 1, 'statuses': ['running', 'running']}, events)
        self.assertEqual(events[-1], {'start': 1, 'statuses': ['completed', 'failed']})
        self.assertEqual(result['failures'], ['Page 2 · Test timeout'])
        self.assertEqual([group['page'] for group in result['groups']], [1])
        for page, call in enumerate(calls, 1):
            data = json.loads(call.args[1])
            self.assertEqual(data['page'], page)
            self.assertEqual({event['page'] for event in data['events']}, {1, 2})
            for key, field in [('editableNoteIds', 'id'), ('editableBeatIds', 'beatId')]:
                self.assertEqual({event['page'] for event in data['events'] if event[field] in data[key]}, {page})
        with self.assertRaises(HTTPException):
            assistant_scope(request.model_copy(update={'end_page': 3}), self.index, [])


if __name__ == '__main__':
    unittest.main()
