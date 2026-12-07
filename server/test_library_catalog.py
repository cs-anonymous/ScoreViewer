from unittest import TestCase

from server.library_catalog import catalog_works, format_coverage
from server.omr_assistant import CatalogQuery, catalog_results


def score(id, format, collection, title='Invention No. 1'):
    return {'id': id, 'format': format, 'collection': collection, 'title': title,
            'composer': 'Bach', 'style': 'Baroque', 'writable': collection == 'my'}


class LibraryCatalogTests(TestCase):
    def test_work_identity_format_coverage_and_agent_counts(self):
        works = catalog_works([
            score('compact-example', 'transcoda', 'compact', 'Transcoda version title'),
            score('library-example', 'kern', 'full'),
            score('library-kern-only', 'kern', 'full'),
            score('sample-example', 'transcoda', 'compact'),
            score('personal-copy', 'kern', 'my'),
        ])
        entry = next(work for work in works if work.get('work_id') == 'work-example')
        self.assertEqual(entry['id'], 'library-example')
        self.assertEqual(entry['title'], 'Invention No. 1')
        self.assertEqual([variant['id'] for variant in entry['formats']], ['library-example', 'compact-example'])
        self.assertEqual(len(works), 4)
        coverage = format_coverage(works)
        self.assertEqual(coverage['public_works'], 3)
        self.assertEqual(coverage['both_formats'], 1)
        self.assertEqual(coverage['formats'], {'kern': 2, 'transcoda': 2})
        self.assertEqual(coverage['missing']['transcoda'][0]['id'], 'library-kern-only')
        grouped = catalog_results(works, CatalogQuery(filters=[{'field': 'collection', 'values': ['public']}],
                                                     group_by='composer'))
        self.assertEqual(grouped['groups'], [('Bach', 3)])
        filtered = catalog_results(works, CatalogQuery(filters=[{'field': 'format', 'values': ['transcoda']}]))
        self.assertEqual({work['id'] for work in filtered['preview']}, {'library-example', 'sample-example'})
