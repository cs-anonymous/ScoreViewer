import tempfile
import unittest
from pathlib import Path

from fastapi import HTTPException

from server.annotation_assistant import ProposalReply, ProposalRequest, assistant_scope, parse_proposals
from server.annotations import AnnotationGroup, AnnotationStore, migrate_groups, score_index, validate_groups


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
                                  targets=['note-L6F2S1', 'note-L6F2S2'], hand='right')
        _, _, events, beats, note_ids, beat_ids = assistant_scope(request, self.index, [])
        first, second = sorted(note_ids)
        reply = ProposalReply.model_validate({'annotations': [{
            'type': 'fingering', 'hand': 'right', 'notes': [
                {'id': first, 'digit': 2}, {'id': second, 'digit': 2}, {'id': 'outside', 'digit': 3},
            ],
        }]})
        groups, rejected = parse_proposals(reply, request, {item['id']: item for item in events},
                                           beats, note_ids, beat_ids, self.index)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]['items']), 1)
        self.assertEqual(len(rejected), 2)


if __name__ == '__main__':
    unittest.main()
