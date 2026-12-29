#!/usr/bin/env python3
"""Regenerate the blueprint's file-based planning estimates from editable assumptions."""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from math import ceil
from pathlib import Path

ASSUMPTIONS = 'data/5-schedule-assumptions.csv'
ALLOCATION = 'data/5-footprint-allocation.csv'
BACKLOG = 'data/5-backlog.csv'
BASIS = 'data/5-schedule-basis.csv'
BOUNDS = ('low', 'expected', 'high')
APPROACHES = ('without', 'with')
PHASES = ('PH-1', 'PH-2', 'PH-3', 'PH-4.1', 'PH-4.2', 'PH-4.3', 'PH-4.4', 'PH-4.5', 'PH-5', 'PH-6')
DOMAINS = {
    'PER': 'Server platform', 'RUN': 'Server platform', 'IAM': 'Protocols and identity',
    'CON': 'User interfaces', 'IDA': 'Identity integration', 'OPR': 'Cluster operations',
}
ROLES = ('Security architecture', 'Persistence and cluster engineering',
         'IAM and provider engineering', 'Verification engineering')
RATE_KEYS = ('effort_per_file', 'elapsed_per_file', 'streams', 'productive_share', 'role_share')
ASSUMPTION_FIELDS = ('assumption_id', 'approach', 'name', 'applies_to', *BOUNDS,
                     'unit', 'status', 'basis', 'evidence')
BASE_FIELDS = ('basis_id', 'section', 'item', 'approach', 'measure', 'value', 'unit', 'evidence_term',
               'source', 'assumption', 'derivation', 'step_start', 'step_end', 'conditional',
               'rollup_row', 'milestone_id', 'domain')
OUTPUT_FIELDS = (*BASE_FIELDS[:6], *BOUNDS, *BASE_FIELDS[6:], 'assumption_ids')
ZERO_NOTE = 'A zero charge means no newly charged file, not no work or staffing.'
GATE_NOTE = 'Elapsed hours are scheduled working hours and exclude waiting for gates.'


@dataclass(frozen=True)
class Band:
    """Ordered bounds for nonnegative inputs, with transitive assumption IDs."""

    low: Fraction
    expected: Fraction
    high: Fraction
    ids: frozenset = frozenset()

    @property
    def values(self):
        return self.low, self.expected, self.high

    def map(self, fn):
        return Band(*(fn(v) for v in self.values), self.ids)

    def times(self, other):
        return Band(*(x * y for x, y in zip(self.values, other.values)), self.ids | other.ids)

    def per(self, other):
        return Band(*(x / y for x, y in zip(self.values, reversed(other.values))), self.ids | other.ids)


def combine(bands, fn=sum):
    bands = tuple(bands)
    if not bands:
        return Band(0, 0, 0)
    return Band(*(fn(values) for values in zip(*(b.values for b in bands), strict=True)),
                frozenset().union(*(b.ids for b in bands)))


def file_count(n):
    return Band(n, n, n)


def nearest(value, places=2):
    scale = 10 ** places
    return Fraction(round(value * scale), scale)


def up(value):
    return Fraction(ceil(value * 100), 100)


def number(value):
    # All output fractions are finite decimals (inputs or already rounded).
    value = Fraction(value)
    with localcontext() as ctx:
        ctx.prec = len(str(abs(value.numerator))) + 4 * len(str(value.denominator))
        return format(Decimal(value.numerator) / Decimal(value.denominator), 'f')


def read_csv(root, filename, headers=None):
    with (root / filename).open(encoding='utf-8', newline='') as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = tuple(reader.fieldnames or ())
        if not fields or (headers is not None and fields not in headers):
            raise ValueError(f'{filename}: unexpected header')
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f'{filename}:{reader.line_num}: wrong number of cells')
            rows.append(row)
        return rows, fields


def charged_work(root):
    backlog, _ = read_csv(root, BACKLOG)
    items = {r['id']: r for r in backlog if r['row_type'] == 'work item'}
    if len(items) != sum(r['row_type'] == 'work item' for r in backlog):
        raise ValueError(f'{BACKLOG}: repeated work item ID')
    ranks = {item: i for i, item in enumerate(items)}
    phases = Counter()
    domains = Counter()
    charged_items = set()
    allocation, _ = read_csv(root, ALLOCATION)
    paths = defaultdict(list)
    for row in allocation:
        path, phase, wid = (row[k] for k in ('path', 'phase', 'work_item_id'))
        if row['charged'] == 'no' and not wid:
            continue
        if (wid not in items or phase not in PHASES or phase != items[wid]['phase']
                or row['component'] not in DOMAINS or row['charged'] not in ('yes', 'no')):
            raise ValueError(f'{ALLOCATION}: invalid work item, phase, component or charge for {path}: {wid}')
        paths[path].append((PHASES.index(phase), ranks[wid], row['charged']))
        if row['charged'] == 'yes':
            phases[phase] += 1
            domains[phase, DOMAINS[row['component']]] += 1
            charged_items.add(wid)
    for path, touches in paths.items():
        if touches and (sum(charged == 'yes' for _, _, charged in touches) != 1 or min(touches)[2] != 'yes'):
            raise ValueError(f'{ALLOCATION}: {path} must be charged once, at its earliest ranked touch')
    return phases, domains, items, charged_items


def read_assumptions(root, counts):
    rows, _ = read_csv(root, ASSUMPTIONS, (ASSUMPTION_FIELDS,))
    required = {(a, key, 'all') for a in APPROACHES for key in
                ('effort_per_file', 'elapsed_per_file', 'productive_share', 'governance_effort')}
    required |= {(a, 'role_share', role) for a in APPROACHES for role in ROLES}
    required |= {(a, 'streams', phase) for a in APPROACHES for phase in PHASES}
    required.add(('both', 'working_week', 'all'))
    lookup, by_id = {}, {}
    for row in rows:
        sid, approach, key, scope = (row[k] for k in ASSUMPTION_FIELDS[:4])
        if not re.fullmatch(r'SA-\d{2}', sid) or sid in by_id:
            raise ValueError(f'{ASSUMPTIONS}: invalid or repeated assumption ID {sid!r}')
        scopes = scope.split(';') if key == 'streams' else (scope,)
        if row['status'] != 'ESTIMATED' or not all(row[k].strip() for k in ('unit', 'basis', 'evidence')):
            raise ValueError(f'{sid}: ESTIMATED status, unit, basis and evidence are required')
        values = []
        for bound in BOUNDS:
            try:
                value = Fraction(Decimal(row[bound]))
            except (InvalidOperation, OverflowError, ValueError) as exc:
                raise ValueError(f'{sid}: {bound} must be a finite number') from exc
            values.append(value)
        lo, mid, hi = values
        if not lo <= mid <= hi:
            raise ValueError(f'{sid}: require low <= expected <= high')
        if key in ('role_share', 'productive_share'):
            if lo < 0 or hi > 1 or (key == 'productive_share' and lo == 0):
                interval = '(0, 1]' if key == 'productive_share' else '[0, 1]'
                raise ValueError(f'{sid}: {key} must be in {interval}')
        elif lo <= 0:
            raise ValueError(f'{sid}: {key} must be positive')
        elif key in ('streams', 'effort_per_file') and any(v.denominator != 1 for v in values):
            raise ValueError(f'{sid}: {key} must use whole numbers')
        for applicable in scopes:
            k = approach, key, applicable
            if k not in required or k in lookup:
                raise ValueError(f'{sid}: unexpected or repeated assumption {" / ".join(k)}')
            if key == 'streams' and counts[applicable] and hi > counts[applicable]:
                raise ValueError(f'{sid}: high streams exceed {counts[applicable]} charged files in {applicable}')
            lookup[k] = sid
        by_id[sid] = row, Band(lo, mid, hi, frozenset({sid}))
    if missing := required - lookup.keys():
        raise ValueError(f'{ASSUMPTIONS}: missing assumption row(s): '
                         + '; '.join(' / '.join(k) for k in sorted(missing)))
    for a in APPROACHES:
        role_ids = [lookup[a, 'role_share', role] for role in ROLES]
        if sum(by_id[sid][1].expected for sid in role_ids) != 1:
            raise ValueError(f'{";".join(role_ids)}: {a} expected role shares must sum to 1')
    return lookup, by_id


@dataclass(frozen=True)
class Work:
    phases: Counter
    domains: Counter
    items: dict
    charged_items: set

    def governance(self, row, phase):
        match = re.search(rf'{re.escape(BACKLOG)}:((?:WI-\d+;)*WI-\d+|WP-\d+)', row['source'])
        if not match:
            raise ValueError(f'{row["basis_id"]}: missing governance work-item source')
        reference = match[1]
        ids = ([wid for wid, item in self.items.items() if item['work_package'] == reference]
               if reference.startswith('WP-') else reference.split(';'))
        if not ids or len(set(ids)) != len(ids):
            raise ValueError(f'{row["basis_id"]}: empty or repeated governance work items')
        for wid in ids:
            if wid in self.charged_items or wid not in self.items or self.items[wid]['phase'] != phase:
                raise ValueError(f'{row["basis_id"]}: governance item {wid} must be uncharged and belong to {phase}')
        return len(ids), f'{BACKLOG}:{reference};{ALLOCATION}'


@dataclass(frozen=True)
class Phase:
    effort: Band
    elapsed: Band
    staffing: Band


def phase_estimates(a, work, rate):
    estimates = {}
    for p in PHASES:
        n = work.phases[p]
        effort = rate(a, 'effort_per_file').times(file_count(n))
        if n:
            elapsed = rate(a, 'elapsed_per_file').times(file_count(n)).per(rate(a, 'streams', p)).map(up)
            staffing = effort.per(elapsed.times(rate(a, 'productive_share'))).map(up)
        else:
            elapsed = Band(0, 0, 0)
            staffing = Band(0, 0, 0)
        estimates[p] = Phase(effort, elapsed, staffing)
    return estimates


def role_hours(total, shares):
    raw = [total.times(share) for share in shares]
    cents = [int(b.expected * 100) for b in raw]
    # Allocate leftover hundredths by largest remainder so the visible expected parts reconcile.
    remainder_order = sorted(range(len(raw)), key=lambda i: raw[i].expected * 100 - cents[i], reverse=True)
    for i in remainder_order[:int(total.expected * 100) - sum(cents)]:
        cents[i] += 1
    ids = frozenset().union(*(b.ids for b in raw))
    return {role: Band(Fraction(int(b.low * 100), 100), Fraction(c, 100), up(b.high), ids)
            for role, b, c in zip(ROLES, raw, cents, strict=True)}


class Schedule:
    def __init__(self, work, lookup, assumptions):
        self.work = work
        self.lookup = lookup
        self.assumptions = assumptions
        self.phases = {a: phase_estimates(a, work, self.rate) for a in APPROACHES}
        first = combine(self.phases['with'][p].effort for p in PHASES[:3])
        shares = [self.rate('with', 'role_share', role) for role in ROLES]
        self.pod_hours = role_hours(first, shares)
        window = self.rollup('with', 'elapsed', PHASES[:3]).times(self.rate('with', 'productive_share'))
        self.pod_staff = {role: hours.per(window).map(nearest) for role, hours in self.pod_hours.items()}

    def rate(self, approach, key, scope='all'):
        return self.assumptions[self.lookup[approach, key, scope]][1]

    def rollup(self, approach, measure, phases):
        selected = [getattr(self.phases[approach][p], measure) for p in phases
                    if measure != 'staffing' or self.work.phases[p]]
        if not selected:
            return self.rate(approach, 'effort_per_file').times(file_count(0))
        return combine(selected, max if measure == 'staffing' else sum)

    def stream_groups(self, approach):
        ids = dict.fromkeys(self.lookup[approach, 'streams', phase] for phase in PHASES)
        return {self.assumptions[sid][0]['applies_to'].replace(';', '+'): self.assumptions[sid][1] for sid in ids}


def scalar(band, formula, note, source=''):
    return cells([number(v) for v in band.values], band.ids, formula, note, source)


def list_cells(bands, formula, note, source=''):
    values = [';'.join(f'{label}={number(b.values[i])}' for label, b in bands.items()) for i in range(len(BOUNDS))]
    return cells(values, frozenset().union(*(b.ids for b in bands.values())), formula, note, source)


def cells(values, ids, formula, note, source):
    ids = ';'.join(sorted(ids))
    return dict(zip(BOUNDS, values), value=values[1], evidence_term='ESTIMATED', assumption_ids=ids,
                source=f'{ASSUMPTIONS};{source}' if source else ASSUMPTIONS,
                assumption=note, derivation=f'{formula} Assumptions: {ids}.')


def throughput(row, schedule):
    index = (int(row['basis_id'][3:]) - 1) % len(RATE_KEYS)
    key, a = RATE_KEYS[index], row['approach']
    if key == 'streams':
        return list_cells(schedule.stream_groups(a), 'Read streams per phase group.',
                          'A stream works on one affected file at a time.', ALLOCATION) | {'item': 'Parallel streams'}
    if key == 'role_share':
        bands = {role: schedule.rate(a, key, role) for role in ROLES}
        return list_cells(bands, 'Read the shares in verification pod role order.',
                          'Expected shares sum to one; bounds are independent by role.')
    return scalar(schedule.rate(a, key), 'Read the approach-specific input.',
                  GATE_NOTE if key == 'elapsed_per_file' else 'Approach-specific planning assumption.')


COMPARISONS = {
    'Benchmark slice': ('elapsed', None, 'SB-154;SB-155'),
    'First project': ('elapsed', PHASES[:3], 'SB-157;SB-158'),
    'Full codebase': ('elapsed', PHASES, 'SB-160;SB-161'),
    'Total sized engineering hours': ('effort', PHASES, 'SB-163;SB-164'),
    'Peak engineering staffing': ('staffing', PHASES, 'SB-166;SB-167'),
}
MEASURE_FORMULAS = {
    'effort': 'Sum phase person-hours (charged files times person-hours per file).',
    'elapsed': 'Sum rounded phase elapsed hours (charged files times one-stream hours per file divided by streams).',
    'staffing': 'Maximum phase person-hours divided by (phase elapsed hours times productive share), excluding uncharged phases.',
}


def comparison(row, schedule):
    measure, span, pair = COMPARISONS[row['item']]
    a = row['approach']
    if span is None:
        def value(approach):
            return schedule.rate(approach, 'elapsed_per_file')
        note = 'One affected file in one stream is the unit of extrapolation, not an observed run.'
        formula = 'Multiply one-stream elapsed hours per file by one affected file.'
        source = ''
    else:
        def value(approach):
            return schedule.rollup(approach, measure, span)
        note = 'Both approaches use the same charged files.'
        if measure == 'elapsed':
            note += f' {GATE_NOTE}'
        formula = MEASURE_FORMULAS[measure]
        source = ALLOCATION
    if a != 'both':
        return scalar(value(a), formula, note, source)
    quotient = value('with').per(value('without'))
    compression = Band(*(nearest(1 - v, 4) for v in reversed(quotient.values)), quotient.ids)
    return scalar(compression, f'Compute 1 - with / without from {pair} using opposite bounds.', note,
                  f'{source};{pair}' if source else pair)


def pod(row, schedule):
    effort = row['measure'] == 'effort'
    role = row['item']
    data = schedule.pod_hours if effort else schedule.pod_staff
    if role == 'Verification pod total':
        note = ('Expected role hours reconcile to the first project; range endpoints sum independent role bounds.'
                if effort else 'This is average staffing through M-03, not the program peak.')
        return scalar(combine(data.values()), 'Sum the rounded values for all four roles.', note, ALLOCATION)
    formula = ('Multiply P1 plus P2 person-hours by the role share and reconcile expected role rounding.' if effort else
               'Divide rounded role person-hours by (M-03 elapsed hours times productive share).')
    note = (row['assumption'] if effort else 'Average over the scheduled working hours through M-03.')
    return scalar(data[role], formula, note, ALLOCATION)


def phase_span(row):
    first, last = int(row['step_start']), int(row['step_end'])
    if not 1 <= first <= last <= len(PHASES):
        raise ValueError(f'{row["basis_id"]}: invalid phase span {first}–{last}')
    return PHASES[first - 1:last]


def estimate(row, schedule):
    a, item, measure = row['approach'], row['item'], row['measure']
    if row['section'] == 'Codebase boundary and benchmark':
        return throughput(row, schedule)
    if row['section'] == 'First project scope':
        return pod(row, schedule)
    if item in COMPARISONS:
        return comparison(row, schedule)
    span = phase_span(row)
    p = span[-1]
    if item == 'Person-hours by phase and domain':
        n = schedule.work.domains[p, row['domain']]
        return scalar(schedule.rate(a, 'effort_per_file').times(file_count(n)),
                      f'{n} charged files in {p} / {row["domain"]} times person-hours per file.', ZERO_NOTE, ALLOCATION)
    if item == 'Smaller phases':
        return scalar(schedule.phases[a][p].effort, f'Sum the sized person-hours across domains in {p}.',
                      f'The detail repeats the phase total. {ZERO_NOTE}', ALLOCATION)
    if item == 'Technical governance':
        n, source = schedule.work.governance(row, p)
        basis = row['assumption'].split('. No separately charged file', 1)[0].split('. Governance is', 1)[0]
        return scalar(schedule.rate(a, 'governance_effort').times(file_count(n)),
                      f'{n} uncharged work item(s) in {p} times person-hours per governance item.',
                      f'{basis}. Governance is separate from sized engineering hours.', source)
    if item == 'Milestone finish comparison':
        span = PHASES[:int(row['step_end'])]
        return scalar(schedule.rollup(a, 'elapsed', span),
                      f'Sum rounded phase elapsed hours from PH-1 through {p} (files times one-stream hours per file divided by streams).',
                      f'{GATE_NOTE} {ZERO_NOTE}', ALLOCATION)
    if item == 'Total' or row['rollup_row'] in ('P1', 'P2', 'P3', 'P4'):
        note = f'{GATE_NOTE} {ZERO_NOTE}' if measure == 'elapsed' else ZERO_NOTE
        return scalar(schedule.rollup(a, measure, span), MEASURE_FORMULAS[measure], note, ALLOCATION)
    raise ValueError(f'{row["basis_id"]}: no formula for {item}')


def regenerate(rows, schedule):
    result = []
    for row in rows:
        if row['measure'] == 'step' or (row['approach'] == 'both' and row['measure'] == 'count'):
            new = row | dict.fromkeys((*BOUNDS, 'assumption_ids'), '')
            if row['measure'] == 'count':
                phases = phase_span(row)
                wanted = (schedule.work.domains[phases[0], row['domain']] if row['domain'] else
                          sum(schedule.work.phases[p] for p in phases))
                if row['value'] != str(wanted):
                    raise ValueError(f'{row["basis_id"]}: protected file count is {row["value"]}, but allocation gives {wanted}')
        else:
            new = row | estimate(row, schedule)
        result.append(new)
    return result


def scenario_rate(lookup, assumptions, sid, value):
    def rate(approach, key, scope='all'):
        selected = lookup[approach, key, scope]
        band = assumptions[selected][1]
        return band.map(lambda _: value) if selected == sid else band
    return rate


def sensitivity(work, lookup, assumptions):
    for approach in APPROACHES:
        deltas = []
        for sid, (row, band) in assumptions.items():
            scenarios = []
            for value in (band.low, band.high):
                phases = phase_estimates(approach, work, scenario_rate(lookup, assumptions, sid, value))
                scenarios.append((sum(p.effort.expected for p in phases.values()),
                                  sum(p.elapsed.expected for p in phases.values())))
            deltas.append((sid, row, tuple(abs(y - x) for x, y in zip(*scenarios))))
        for index, unit in enumerate(('person-hours', 'elapsed hours')):
            print(f'{approach}: swing in total {unit}, low to high with other assumptions at expected')
            ranked = sorted(deltas, key=lambda r: (-r[2][index], r[0]))
            for sid, row, swings in ranked:
                if swings[index]:
                    print(f'  {sid}: {number(swings[index])} {unit} ({row["name"]}: {row["applies_to"]})')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        'Rounding: round phase elapsed hours and peak staffing up to hundredths. Sum rounded phase parts. '
        'Round role hours outward for bounds and use largest remainder to hundredths for expected; '
        'round role staffing to nearest hundredth, then sum displayed roles. Round compression to the nearest '
        'ten-thousandth. Nearest rounding uses ties-to-even.'))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='report stale cells without writing')
    mode.add_argument('--sensitivity', action='store_true', help='rank one-at-a-time swings without writing')
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1],
                        help='blueprint root (defaults to the blueprint containing this script)')
    args = parser.parse_args(argv)
    try:
        work = Work(*charged_work(args.root))
        lookup, assumptions = read_assumptions(args.root, work.phases)
        if args.sensitivity:
            sensitivity(work, lookup, assumptions)
            return 0
        rows, fields = read_csv(args.root, BASIS, (BASE_FIELDS, OUTPUT_FIELDS))
        if len(rows) != 191 or len({r['basis_id'] for r in rows}) != len(rows):
            raise ValueError(f'{BASIS}: expected 191 rows with unique basis IDs')
        result = regenerate(rows, Schedule(work, lookup, assumptions))
        if args.check:
            stale = fields != OUTPUT_FIELDS
            if stale:
                print(f'{BASIS}: stale header', file=sys.stderr)
            for old, new in zip(rows, result):
                for key in OUTPUT_FIELDS:
                    if old.get(key) != new[key]:
                        print(f'{new["basis_id"]}.{key}: {old.get(key)!r} -> {new[key]!r}', file=sys.stderr)
                        stale = True
            return int(stale)
        if fields != OUTPUT_FIELDS or rows != result:
            with (args.root / BASIS).open('w', encoding='utf-8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS, lineterminator='\n')
                writer.writeheader()
                writer.writerows(result)
        return 0
    except (OSError, csv.Error, ValueError, ArithmeticError, KeyError) as exc:
        print(f'estimate_schedule: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
