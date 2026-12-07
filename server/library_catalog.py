"""A single catalog entry for each work and its available score formats."""


def catalog_works(scores):
    public = {}
    personal = []
    for score in scores:
        if score['writable']:
            personal.append(score)
            continue
        key = score['id']
        prefix, _, suffix = key.partition('-')
        work_id = 'work-' + suffix if prefix in ('library', 'compact') else key
        formats = public.setdefault(work_id, {})
        notation = score['format']
        preferred_collection = 'full' if notation == 'kern' else 'compact'
        if notation not in formats or score['collection'] == preferred_collection:
            formats[notation] = score

    works = []
    for work_id, formats in public.items():
        score = formats.get('kern') or formats['transcoda']
        works.append({
            **score, 'work_id': work_id, 'collection': 'public',
            'formats': [{'id': variant['id'], 'format': variant['format']}
                        for variant in sorted(formats.values(), key=lambda item: item['format'])],
        })
    return sorted([*works, *personal], key=lambda item: (
        item['style'].casefold(), item['composer'].casefold(), item['title'].casefold(), item['id'],
    ))


def format_coverage(works):
    public = [work for work in works if work['collection'] == 'public']
    missing = {'kern': [], 'transcoda': []}
    counts = dict.fromkeys(missing, 0)
    for work in public:
        available = {variant['format'] for variant in work['formats']}
        for notation in missing:
            if notation in available:
                counts[notation] += 1
            else:
                missing[notation].append({key: work[key] for key in ('work_id', 'id', 'title', 'composer')})
    total = len(public)
    return {'public_works': total, 'both_formats': total - sum(map(len, missing.values())),
            'formats': counts, 'missing': missing}
