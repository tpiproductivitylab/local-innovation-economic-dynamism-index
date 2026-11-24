"""Download and prepare identified official vintages, without benchmark observations.

Run ``python -m smc_index.public_sources --help``. Each preparation is a new,
unapproved candidate; accepted evidence is used only by the separate compare command.
"""
import argparse
import json
from pathlib import Path

from .source_compare import compare_table, compare_runs
from .source_io import download_plan, private_destination, verified_sources, write_json
from .source_parsers import (add_geography, business_counts, bridge_counts, code_changes,
                             prepare_business, prepare_business_2017, prepare_earnings,
                             prepare_geographies, prepare_housing, prepare_mye,
                             prepare_productivity, save_candidate)
from .validation import RESOURCES
from .input_assembly import assemble_public, validate_public_assembly


PREPARED = ['geography', 'memberships', 'productivity', 'population', 'migration',
            'housing', 'business_2017', 'business', 'earnings']
HISTORICAL = (['productivity_2025', 'business_2017', 'business_2021', 'business_2023',
               'mye_2011_2024', 'housing_2026', 'itl_2023', 'itl_2025', 'mca_2025',
               'code_history_2023'] + [f'{prefix}{year}' for year in range(2015, 2025)
                                      for prefix in ['ashe_', 'ni_ashe_']])


def catalogue():
    return json.loads((RESOURCES / 'source_catalogue.json').read_text(encoding='utf-8'))['sources']


def prepare(manifests, destination, selected, split_recast=False, business_vintage='business_2023', data_vintage=None):
    """Only official preserved downloads enter extraction; no accepted-input option."""
    destination = private_destination(destination)
    if destination.exists():
        raise FileExistsError('Use a new preparation directory')
    paths, evidence = {}, {}
    pinned = {s['id']: s for s in catalogue()}
    for manifest in manifests:
        supplied, record = verified_sources(manifest)
        for key in supplied:
            item = record['downloads'][key]
            if key not in pinned:
                raise ValueError(f'Unknown catalogue source: {key}')
            if item['sha256'] != pinned[key].get('expected_sha256'):
                if not (data_vintage and item.get('data_vintage_id') == data_vintage
                        and item.get('historical_sha256') == pinned[key].get('expected_sha256')):
                    raise ValueError(f'{key}: changed source requires its explicit --data-vintage ID; it is not the historical catalogue vintage')
            if record['downloads'][key]['url'] != pinned[key]['url']:
                raise ValueError(f'Source URL differs from reviewed catalogue: {key}')
            if key in evidence and evidence[key]['sha256'] != record['downloads'][key]['sha256']:
                raise ValueError(f'Conflicting source identities: {key}')
        paths.update(supplied)
        evidence.update(record['downloads'])
    def need(*ids):
        missing = set(ids) - set(paths)
        if missing:
            raise ValueError(f'Missing verified official downloads: {sorted(missing)}')
        return [paths[key] for key in ids]
    # The independently sourced dictionary supplies names and the explicit 361-LAD domain.
    geo, memberships = prepare_geographies(*need('itl_2023', 'itl_2025', 'mca_2025'))
    target = set(geo.lad_code)
    destination.mkdir(parents=True)
    results = {}
    def save(source, frame, ids, rules):
        results[source] = save_candidate(frame, source, destination,
            {'parser': f'smc_index.source_parsers / {source}',
             'official_sources': {key: evidence[key] for key in ids},
             'rules': rules, 'benchmark_observations_used': False, 'data_vintage_id': data_vintage})
    for source in selected:
        if source == 'geography':
            save(source, geo, ['itl_2023'], 'Unique LAD23/ITL21 memberships, long format; all three levels.')
        elif source == 'memberships':
            save(source, memberships, ['itl_2025', 'mca_2025'],
                 'LAD25/ITL25 joined to May 2025 CAUTH. No invented London membership or display-name edits. Multiple ITL3 memberships retained.')
        elif source == 'productivity':
            frame = add_geography(prepare_productivity(need('productivity_2025')[0]), geo)
            save(source, frame, ['productivity_2025', 'itl_2023'],
                 'A3/B3 smoothed nominal levels; Productivity Hours/Jobs; suffix years; explicit Barnsley/Sheffield bridge. No further smoothing.')
        elif source in ['population', 'migration']:
            population, migration = prepare_mye(need('mye_2011_2024')[0])
            frame = add_geography(population, geo) if source == 'population' else migration
            save(source, frame, ['mye_2011_2024', 'itl_2023'],
                 'MYEB3, row 2 headers, LAD23. Population 2011-2024 all ages only; migration 2012-2024, signed net flows. December dates label source years.')
        elif source == 'housing':
            save(source, prepare_housing(need('housing_2026')[0]), ['housing_2026'],
                 'UK_Completions; ending financial year; [low]=0, [x]=missing, [r]=revision flag; explicit code bridge.')
        elif source in ['business', 'business_2017']:
            changes = code_changes(need('code_history_2023')[0])
            if source == 'business_2017':
                ids = ['business_2017', 'code_history_2023', 'itl_2023']
                frame = prepare_business_2017(need('business_2017')[0], target, changes)
                frame['source_vintage'] = 'Business Demography 2017'
                if split_recast:
                    recast = bridge_counts(business_counts(need('business_2021')[0], 'Table 3.1'), target, changes, 2017).set_index('lad_code')
                    unresolved = frame.count_active_business.isna()
                    frame.loc[unresolved, 'count_active_business'] = frame.loc[unresolved, 'lad_code'].map(recast.value)
                    frame.loc[unresolved, 'source_lad_codes'] = frame.loc[unresolved, 'lad_code'].map(recast.source_lad_codes)
                    frame.loc[unresolved, 'source_vintage'] = 'Business Demography 2021 explicit recast candidate'
                    ids.append('business_2021')
                save(source, frame, ids,
                     f'Table 3.1b (2017). Complete additive predecessors only; refuse split allocations. Explicit later-vintage recast for unresolved splits: {split_recast}.')
            else:
                population, _ = prepare_mye(need('mye_2011_2024')[0])
                frame = prepare_business(*need('business_2021', business_vintage), target, changes, population)
                save(source, add_geography(frame, geo), ['business_2021', business_vintage, 'code_history_2023', 'mye_2011_2024', 'itl_2023'],
                     'Tables 1.1/2.1/3.1/7.1; 2018 from 2021 edition, 2019-2023 from named edition. Complete additive predecessors only. Birth/death rates per 100 active, high growth per 1000 active; density per 10000 MYEB3 residents.')
        elif source == 'earnings':
            ids = [f'{prefix}{year}' for year in range(2015, 2025) for prefix in ['ashe_', 'ni_ashe_']]
            need(*ids)
            frame = prepare_earnings({y: paths[f'ashe_{y}'] for y in range(2015, 2025)},
                                     {y: paths[f'ni_ashe_{y}'] for y in range(2015, 2025)}, geo)
            save(source, frame, ids + ['itl_2023'],
                 'ONS 7.1a Full-Time plus NISRA workplace LGD all-sex full-time gross weekly median. 2015-2024. Suppression missing; do not average predecessor medians. Intersect LAD23 domain, retain code bridge; unresolved historical boundaries absent.')
    write_json(destination / 'preparation_summary.json', results)
    return results


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest='command', required=True)
    sub.add_parser('list', help='Show catalogue IDs and historical download profile')
    download = sub.add_parser('download')
    download.add_argument('--ids', nargs='+', help='Explicit source IDs; default: historical reconstruction profile')
    download.add_argument('--destination', type=Path, required=True)
    download.add_argument('--workers', type=int, default=3, choices=range(1, 5))
    download.add_argument('--data-vintage', help='Explicit ID for changed official source bytes; never relabels them as historical')
    prep = sub.add_parser('prepare')
    prep.add_argument('--manifest', type=Path, action='append', required=True)
    prep.add_argument('--destination', type=Path, required=True)
    prep.add_argument('--sources', nargs='+', choices=PREPARED, default=PREPARED)
    prep.add_argument('--split-recast-2021', action='store_true', help='Explicit separate candidate: use 2021-edition 2017 counts only for unresolved splits')
    prep.add_argument('--business-vintage', choices=['business_2023', 'business_2024'], default='business_2023')
    prep.add_argument('--data-vintage', help='ID recorded when downloading a changed official source')
    comparison = sub.add_parser('compare', help='Read-only full-key comparison; no extraction performed')
    comparison.add_argument('--source', choices=PREPARED + ['nomis', 'nisra'], required=True)
    comparison.add_argument('--candidate', type=Path, required=True)
    comparison.add_argument('--accepted', type=Path, required=True)
    comparison.add_argument('--destination', type=Path, required=True)
    runs = sub.add_parser('compare-runs', help='Level B/C diagnostics on two separate completed internal runs')
    runs.add_argument('--candidate', type=Path, required=True)
    runs.add_argument('--accepted', type=Path, required=True)
    runs.add_argument('--destination', type=Path, required=True)
    assembly = sub.add_parser('assemble', help='Assemble nine observed public tables and actual provenance; no restricted inputs')
    assembly.add_argument('--prepared', type=Path, required=True)
    assembly.add_argument('--nomis', type=Path, required=True)
    assembly.add_argument('--nisra', type=Path, required=True)
    assembly.add_argument('--destination', type=Path, required=True)
    assembly.add_argument('--data-release-id', required=True)
    assembly.add_argument('--include-lookup-candidates', action='store_true', help='Private candidate lookups only; publication/provenance remain unapproved')
    assembled = sub.add_parser('validate-assembly', help='Validate public tables/provenance without inventing missing inputs')
    assembled.add_argument('--inputs', type=Path, required=True)
    return result


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    try:
        if args.command == 'list':
            print(json.dumps({'historical_profile': HISTORICAL, 'catalogue': catalogue()}, indent=2))
        elif args.command == 'download':
            ids = args.ids or HISTORICAL
            entries = {s['id']: s for s in catalogue()}
            if len(set(ids)) != len(ids) or set(ids) - set(entries):
                raise ValueError('Use unique known catalogue IDs')
            specs = [{**entries[key], **({'data_vintage_id': args.data_vintage} if args.data_vintage else {})} for key in ids]
            result = download_plan(specs, args.destination, args.workers)
            return 2 if result['failures'] else 0
        elif args.command == 'prepare':
            result = prepare(args.manifest, args.destination, args.sources, args.split_recast_2021, args.business_vintage, args.data_vintage)
            print(json.dumps({k: {'rows': v['rows'], 'validation': v['validation']} for k, v in result.items()}, indent=2))
            if 'business_2017' in result and not result['business_2017']['validation'].get('valid_schema'):
                print('Expected strict business_2017 failure: two split-area denominators are unresolved. '
                      'Retain the diagnostic or explicitly choose --split-recast-2021 in a new candidate; no automatic substitution.')
            return 2 if any(not v['validation'].get('valid_schema') for v in result.values()) else 0
        elif args.command == 'assemble':
            print(json.dumps(assemble_public(args.prepared, args.nomis, args.nisra, args.destination,
                                            args.data_release_id, args.include_lookup_candidates), indent=2))
        elif args.command == 'validate-assembly':
            print(json.dumps(validate_public_assembly(args.inputs), indent=2))
        elif args.command == 'compare-runs':
            compare_runs(args.candidate, args.accepted, args.destination)
            print('Comparison recorded; a completed candidate build does not establish accepted-release equality.')
        else:
            result = compare_table(args.candidate, args.accepted, args.source, args.destination)
            print(json.dumps(result, indent=2))
            return 0 if result['complete_table_equal'] else 1
    except (ValueError, OSError, KeyError) as exc:
        cli.exit(2, f'ERROR: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
