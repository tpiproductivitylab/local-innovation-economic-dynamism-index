"""Four explicit execution paths; no default access to private files or old Git."""
import argparse
import csv
import hashlib
import json
import io
from pathlib import Path
import sys

import pandas as pd

from .acquisition import refresh
from .input_paths import resolve_input_path
from .integrity import compare_release, create_reference_bundle, frozen_qa
from .pipeline import build_indicators, construct_index
from .qa import run_qa
from .reference_fit import load_reference_bundle
from .synthetic import make_synthetic
from .validation import DEFAULT_CONFIG, HYBRID_KIND, HYBRID_NOTICE, canonical_hash, contracts, endpoint_coverage, read_release, validate_inputs, validate_table, verify_files


def _write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')


def _label_hybrid_outputs(output):
    """Append a notice without converting any numerical CSV cell values."""
    output = Path(output)
    for path in output.rglob('*.csv'):
        with path.open(encoding='utf-8', newline='') as stream:
            rows = list(csv.reader(stream))
        if 'result_status' not in rows[0]:
            stream = io.StringIO(newline='')
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow([*rows[0], 'result_status'])
            writer.writerows([*row, HYBRID_NOTICE] for row in rows[1:])
            path.write_text(stream.getvalue(), encoding='utf-8', newline='')
        (path.parent / 'HYBRID_DEMONSTRATION.txt').write_text(HYBRID_NOTICE + '\n', encoding='utf-8')


def _check_output(inputs, output):
    inputs, output = Path(inputs).resolve(), Path(output).resolve()
    if output == inputs or inputs in output.parents or output in inputs.parents:
        raise ValueError('Input and output trees must be separate; choose a new output directory')


def _check_config(config):
    if canonical_hash(config) != canonical_hash(DEFAULT_CONFIG):
        raise ValueError('This preparation candidate preserves the accepted configuration. A changed framework or scoring period requires separate review; it is not a 2024 release.')


def stage1(inputs, output, config, input_manifest=None, release=None):
    _check_output(inputs, output)
    _check_config(config)
    validation = validate_inputs(inputs, input_manifest, release)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    panel = build_indicators(inputs, output, config)
    cfg = pd.read_csv(config).query("status == 'available' and not provisional").set_index('indicator_name')
    _write_json(output / 'validation.json', validation)
    hybrid = validation['data_kind'] == HYBRID_KIND
    if hybrid:
        _label_hybrid_outputs(output)
    elif validation['synthetic']:
        (output / 'SYNTHETIC.txt').write_text('SYNTHETIC observations supplied. These are not accepted or observed index results.\n', encoding='utf-8')
    _write_json(output / 'endpoint_coverage.json', endpoint_coverage(panel, cfg))
    _write_json(output / 'stage1.json', {'inputs': str(Path(inputs).resolve()),
                                      'data_release_id': validation['data_release_id'],
                                      'data_kind': validation['data_kind'],
                                      'configuration_sha256': canonical_hash(config),
                                      'indicator_panel_sha256': canonical_hash(output / 'indicators_panel.csv'),
                                      'inputs_sha256': {spec['path']: canonical_hash(resolve_input_path(inputs, spec['path'])) for spec in contracts().values()}})
    return validation


def stage2(inputs, output, config, fit_id, reference_bundle=None, accepted=False):
    output = Path(output)
    _check_output(inputs, output)
    _check_config(config)
    state = json.loads((output / 'stage1.json').read_text(encoding='utf-8'))
    verify_files(inputs, state['inputs_sha256'])
    if state['configuration_sha256'] != canonical_hash(config):
        raise ValueError('Configuration changed after indicator construction')
    if state['indicator_panel_sha256'] != canonical_hash(output / 'indicators_panel.csv'):
        raise ValueError('Indicator panel changed after validated source extraction')
    if not fit_id or (fit_id == 'smc-2023-v1' and reference_bundle is None and not accepted):
        raise ValueError('A refit needs a new explicit --fit-id; smc-2023-v1 must not be reused for newly fitted parameters')
    if reference_bundle is not None:
        bundle = load_reference_bundle(Path(reference_bundle))
        if bundle['manifest']['fit_id'] != fit_id:
            raise ValueError('Requested fit_id differs from the reference bundle; no silent substitution or refit is allowed')
        if fit_id == 'smc-2023-v1' and hashlib.sha256((Path(reference_bundle) / 'manifest.json').read_bytes()).hexdigest() != read_release()['fit_manifest_sha256']:
            raise ValueError('The reserved smc-2023-v1 ID requires its exact immutable accepted bundle')
    construct_index(inputs, output, config, Path(reference_bundle) if reference_bundle else None)
    if state.get('data_kind') == HYBRID_KIND:
        _label_hybrid_outputs(output)
    _write_json(output / 'model.json', {'fit_id': fit_id, 'reference_year': 2023,
                                      'data_kind': state.get('data_kind', 'observed'),
                                      'fit_mode': 'explicit_frozen_bundle' if reference_bundle else 'refit_on_supplied_2023',
                                      'reference_bundle': str(Path(reference_bundle).resolve()) if reference_bundle else None})


def stage3(output, config):
    output = Path(output)
    if (output / 'qa/baseline_reconciliation.csv').exists():
        raise FileExistsError('QA evidence exists; choose a fresh run instead of overwriting it')
    state = json.loads((output / 'model.json').read_text(encoding='utf-8'))
    model = frozen_qa(output, config, state['reference_bundle']) if state['reference_bundle'] else None
    run_qa(output, output / 'qa', Path(config), model=model)
    if state.get('data_kind') == HYBRID_KIND:
        _label_hybrid_outputs(output)
        summary = output / 'qa/sensitivity_summary.md'
        summary.write_text(HYBRID_NOTICE + '\n\n' + summary.read_text(encoding='utf-8'), encoding='utf-8')


def build(inputs, output, config, fit_id, input_manifest=None, reference_bundle=None, release=None, kind='prepared_inputs'):
    validation = stage1(inputs, output, config, input_manifest, release)
    if validation['data_kind'] == HYBRID_KIND:
        kind = HYBRID_KIND
    elif validation['synthetic']:
        kind = 'synthetic'
    stage2(inputs, output, config, fit_id, reference_bundle, accepted=release is not None)
    stage3(output, config)
    _write_json(Path(output) / 'run.json', {'kind': kind, 'data_release_id': validation['data_release_id'],
                                         'fit_id': fit_id, 'reference_year': 2023, 'scoring_years': [2020, 2021, 2022, 2023],
                                         'fit_mode': 'explicit_frozen_bundle' if reference_bundle else 'refit_on_supplied_2023',
                                         'synthetic': validation['synthetic'], 'data_kind': validation['data_kind'],
                                         'result_status': HYBRID_NOTICE if kind == HYBRID_KIND else None,
                                         'published_release_reproduction': False})
    if kind == 'synthetic':
        (Path(output) / 'SYNTHETIC.txt').write_text('SYNTHETIC demonstration only. These are not observed or published index scores.\n', encoding='utf-8')


def reproduce(inputs, output, config, reference_bundle, expected_outputs, release_path=None):
    release = read_release(release_path)
    if not reference_bundle or not Path(reference_bundle).is_dir():
        raise FileNotFoundError('Accepted reproduction requires the authorised reference bundle; no refit or synthetic fallback is permitted')
    manifest = Path(reference_bundle) / 'manifest.json'
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != release['fit_manifest_sha256']:
        raise ValueError('Reference-fit manifest differs from the accepted release; check fit and data-release identifiers')
    bundle = load_reference_bundle(Path(reference_bundle))
    if bundle['manifest']['fit_id'] != release['fit_id'] or canonical_hash(config) != release['configuration_sha256']:
        raise ValueError('Accepted configuration or fit ID mismatch')
    if not expected_outputs:
        raise FileNotFoundError('Supply --expected-outputs pointing to authorised immutable accepted outputs; release evidence must not be skipped')
    verify_files(expected_outputs, release['outputs'])
    if not (Path(expected_outputs) / 'indicators_panel.csv').exists():
        raise FileNotFoundError('Accepted indicator-panel evidence is missing from --expected-outputs')
    verify_files(expected_outputs, {'indicators_panel.csv': release['indicator_panel_sha256']})
    build(inputs, output, config, release['fit_id'], reference_bundle=reference_bundle, release=release, kind='accepted_release_reproduction')
    comparison = compare_release(output, expected_outputs, config)
    _write_json(Path(output) / 'release_comparison.json', comparison)
    state = json.loads((Path(output) / 'run.json').read_text(encoding='utf-8'))
    state['published_release_reproduction'] = True
    _write_json(Path(output) / 'run.json', state)
    return comparison


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest='command', required=True)
    demo = sub.add_parser('demo', help='Run a fabricated 361-area demonstration, without credentials')
    demo.add_argument('--output-dir', type=Path, required=True)
    table = sub.add_parser('validate-table', help='Schema checks for one table; full semantics and coverage require validate')
    table.add_argument('--source', choices=list(contracts()), required=True)
    table.add_argument('--file', type=Path, required=True)
    for name in ['validate', 'build', 'indicators', 'score']:
        command = sub.add_parser(name)
        command.add_argument('--inputs', type=Path, required=True)
        command.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
        if name != 'score':
            command.add_argument('--input-manifest', type=Path)
        if name != 'validate':
            command.add_argument('--output-dir', type=Path, required=True)
        if name in ['build', 'score']:
            command.add_argument('--fit-id', required=True)
            command.add_argument('--reference-bundle', type=Path)
    qa = sub.add_parser('qa')
    qa.add_argument('--output-dir', type=Path, required=True)
    qa.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    rep = sub.add_parser('reproduce')
    rep.add_argument('--inputs', type=Path, required=True)
    rep.add_argument('--output-dir', type=Path, required=True)
    rep.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    rep.add_argument('--reference-bundle', type=Path, required=True)
    rep.add_argument('--expected-outputs', type=Path, required=True)
    rep.add_argument('--release', type=Path)
    acquire = sub.add_parser('refresh')
    acquire.add_argument('source', choices=['nomis', 'nisra'])
    acquire.add_argument('--staging-dir', type=Path, required=True)
    acquire.add_argument('--geography', type=Path)
    acquire.add_argument('--raw-directory', type=Path)
    acquire.add_argument('--extraction-date')
    fit = sub.add_parser('prepare-fit')
    fit.add_argument('--output-dir', type=Path, required=True, help='A completed baseline run to read')
    fit.add_argument('--destination', type=Path, required=True)
    fit.add_argument('--fit-id', required=True)
    fit.add_argument('--data-release-id', required=True)
    fit.add_argument('--config', type=Path, default=DEFAULT_CONFIG)
    verify = sub.add_parser('verify-release')
    verify.add_argument('--inputs', type=Path, required=True)
    verify.add_argument('--expected-outputs', type=Path, required=True)
    verify.add_argument('--release', type=Path)
    readiness = sub.add_parser('readiness')
    readiness.add_argument('--year', type=int, default=2024)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == 'demo':
            args.output_dir.mkdir(parents=True, exist_ok=False)
            make_synthetic(args.output_dir / 'inputs')
            build(args.output_dir / 'inputs', args.output_dir / 'SYNTHETIC_RESULTS', DEFAULT_CONFIG,
                  'synthetic-2023-fit-v1', kind='synthetic')
        elif args.command == 'validate':
            print(json.dumps(validate_inputs(args.inputs, args.input_manifest), indent=2))
        elif args.command == 'validate-table':
            print(json.dumps(validate_table(args.file, args.source), indent=2))
        elif args.command == 'build':
            build(args.inputs, args.output_dir, args.config, args.fit_id, args.input_manifest, args.reference_bundle)
        elif args.command == 'indicators':
            stage1(args.inputs, args.output_dir, args.config, args.input_manifest)
        elif args.command == 'score':
            stage2(args.inputs, args.output_dir, args.config, args.fit_id, args.reference_bundle)
        elif args.command == 'qa':
            stage3(args.output_dir, args.config)
        elif args.command == 'reproduce':
            print(json.dumps(reproduce(args.inputs, args.output_dir, args.config, args.reference_bundle, args.expected_outputs, args.release), indent=2))
        elif args.command == 'refresh':
            refresh(args.source, args.staging_dir, args.geography, args.raw_directory, args.extraction_date)
        elif args.command == 'prepare-fit':
            create_reference_bundle(args.output_dir, args.config, args.destination, args.fit_id, args.data_release_id)
        elif args.command == 'verify-release':
            release = read_release(args.release)
            verify_files(args.inputs, release['inputs'])
            verify_files(args.expected_outputs, release['outputs'])
            verify_files(args.expected_outputs, {'indicators_panel.csv': release['indicator_panel_sha256']})
            print('All required accepted-release fingerprints verified; no files regenerated')
        elif args.command == 'readiness':
            config = pd.read_csv(DEFAULT_CONFIG).query("status == 'available' and not provisional")
            print(json.dumps({'year': args.year, 'ready': False,
                              'configured_end_before_requested_year': config.loc[config.end_year.lt(args.year), 'indicator_name'].tolist(),
                              'additional_blocker': 'Patent reader annual cap remains 2022; assess the 2023 priority-year series for a 2024 score.',
                              'note': 'This status reads configuration only; no newer source availability is inferred and no scores are generated.'}, indent=2))
        return 0
    except (ValueError, FileNotFoundError, FileExistsError, KeyError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 2
