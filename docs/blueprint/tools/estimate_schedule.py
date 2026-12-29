#!/usr/bin/env python3
"""Regenerate the blueprint's file-based planning estimates from editable assumptions."""

import argparse
import csv
import fcntl
import os
import re
import signal
import stat
import sys
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import zip_longest
from math import ceil, floor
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
THROUGHPUT_INPUTS = {
    'Person-hours per affected file': ('effort_per_file', 'effort', 'person-hours per affected file'),
    'One-stream elapsed time per affected file': ('elapsed_per_file', 'elapsed', 'elapsed hours per affected file'),
    'Parallel streams': ('streams', 'count', 'streams'),
    'Productive hours per person per elapsed hour': (
        'productive_share', 'staffing', 'person-hours per person per elapsed hour',
    ),
    'Effort split by role': ('role_share', 'effort', 'share of person-hours by role'),
}
RATE_KEYS = tuple(key for key, _, _ in THROUGHPUT_INPUTS.values())
LEGACY_STREAMS_ITEM = 'Demonstrated parallel streams'
ASSUMPTION_FIELDS = ('assumption_id', 'approach', 'name', 'applies_to', *BOUNDS,
                     'unit', 'status', 'basis', 'evidence')
BASE_FIELDS = ('basis_id', 'section', 'item', 'approach', 'measure', 'value', 'unit', 'evidence_term',
               'source', 'assumption', 'derivation', 'step_start', 'step_end', 'conditional',
               'rollup_row', 'milestone_id', 'domain')
OUTPUT_FIELDS = (*BASE_FIELDS[:6], *BOUNDS, *BASE_FIELDS[6:], 'assumption_ids')
ZERO_NOTE = 'A zero charge means no newly charged file, not no work or staffing.'
GATE_NOTE = 'Elapsed hours are scheduled working hours and exclude waiting for gates.'


def _basis_identities():
    """Build the delivered row identities in schedule view order, without reading inputs."""
    boundary = 'Codebase boundary and benchmark'
    traditional = 'Without Blitzy roadmap (traditional GSI delivery)'
    assisted = 'Blitzy transformation roadmap'
    first_scope = 'First project scope'
    last_step = len(PHASES)
    total = (1, last_step, 'Total')
    first_project = (1, 3, 'P1;P2')
    rollups = (
        ('P1 Proof slice', (1, 1, 'P1')),
        ('P2 Representative component', (2, 3, 'P2')),
        ('P3 Domain waves', (4, last_step - 2, 'P3')),
        ('P4 Cross-cutting and completion', (last_step - 1, last_step, 'P4')),
        ('Total', total),
    )
    phase_rollups = {step: rollup for _, (start, end, rollup) in rollups[:-1]
                     for step in range(start, end + 1)}
    # The sample and wave owners in Document 5's milestone sequence; the last two spans are cross-domain.
    domain_owners = ('PER', 'PER', 'PER', 'IAM', 'RUN', 'CON', 'IDA', 'OPR')
    milestone_domains = tuple(DOMAINS[owner] for owner in domain_owners) + ('', '')
    units = {'elapsed': 'elapsed hours', 'effort': 'person-hours', 'staffing': 'full-time equivalents',
             'finish': 'elapsed hours', 'step': 'ordinal step', 'count': 'affected files', 'compression': 'proportion'}

    def identity(n, section, item, approach, measure, span=None, *, domain='', unit=None):
        start, end, rollup = span or (0, 0, '')
        return f'SB-{n:03d}', dict(section=section, item=item, approach=approach, measure=measure,
                                   step_start=str(start) if start else '', step_end=str(end) if end else '',
                                   rollup_row=rollup, milestone_id=f'M-{end:02d}' if end else '', domain=domain,
                                   unit=unit or units[measure],
                                   conditional=('no' if start == last_step else 'yes') if start else '')

    def phase_identity(n, step, item, approach, measure, domain=''):
        return identity(n, assisted, item, approach, measure, (step, step, phase_rollups[step]), domain=domain)

    def domain_rows(n, step, domain):
        yield phase_identity(n, step, 'Charged files by phase and domain', 'both', 'count', domain)
        for offset, approach in enumerate(APPROACHES, 1):
            yield phase_identity(n + offset, step, 'Person-hours by phase and domain', approach, 'effort', domain)

    for start_id, approach in zip((1, 6), APPROACHES, strict=True):
        for n, (item, (_, measure, unit)) in enumerate(THROUGHPUT_INPUTS.items(), start_id):
            yield identity(n, boundary, item, approach, measure, unit=unit)
    for n, (item, span) in enumerate(rollups, 11):
        yield identity(n, boundary, f'{item} charged files', 'both', 'count', span)
    for start_id, section, approach in ((16, traditional, 'without'), (31, assisted, 'with')):
        for n, (item, span) in enumerate(rollups):
            for offset, measure in enumerate(('elapsed', 'effort', 'staffing')):
                yield identity(start_id + n * 3 + offset, section, item, approach, measure, span)

    # Later IDs were inserted in phase order rather than renumbering existing rows.
    for step, n in enumerate((46, 49, 52, 55, 58, 180, 61, 64, 67, 70), 1):
        domain = milestone_domains[step - 1]
        yield phase_identity(n, step, 'Milestone sequence', 'both', 'step', domain)
        for offset, approach in enumerate(APPROACHES, 1):
            yield phase_identity(n + offset, step, 'Milestone finish comparison', approach, 'finish', domain)
    for step, n in enumerate((73, 79, 82, 85, 88, 183, 91, 94), 1):
        yield from domain_rows(n, step, milestone_domains[step - 1])
    domains = sorted(set(milestone_domains) - {''})
    for step, starts in ((last_step - 1, (97, 100, 103, 106, 190)), (last_step, (109, 112, 115, 118, 121))):
        for n, domain in zip(starts, domains, strict=True):
            yield from domain_rows(n, step, domain)

    details = ((124, 193), (126, 128), (130, 132), (None, 134), (136, 138),
               (186, 188), (140, 142), (144, 146), (None, 148), (150, 152))
    for step, (smaller, governance) in enumerate(details, 1):
        for n, item in ((smaller, 'Smaller phases'), (governance, 'Technical governance')):
            if n is not None:
                for offset, approach in enumerate(APPROACHES):
                    yield phase_identity(n + offset, step, item, approach, 'effort')

    comparisons = (('Benchmark slice', 'elapsed', None), ('First project', 'elapsed', first_project),
                   ('Full codebase', 'elapsed', total), ('Total sized engineering hours', 'effort', total),
                   ('Peak engineering staffing', 'staffing', total))
    for index, (item, measure, span) in enumerate(comparisons):
        n = 154 + index * 3
        for offset, approach in enumerate(APPROACHES):
            yield identity(n + offset, assisted, item, approach, measure, span)
        yield identity(n + 2, assisted, item, 'both', 'compression', span)

    yield identity(169, first_scope, 'First project charged files', 'both', 'count', first_project)
    for index, role in enumerate((*ROLES, 'Verification pod total')):
        for offset, measure in enumerate(('effort', 'staffing')):
            yield identity(170 + index * 2 + offset, first_scope, role, 'with', measure, first_project)


def validate_basis(rows):
    """Reject reordered rows and mismatched schedule metadata before estimation."""
    rows = iter(rows)
    for position, (basis_id, identity) in enumerate(_basis_identities(), 1):
        row = next(rows, None)
        if row is None:
            raise ValueError(f'{BASIS}: {basis_id}: missing row at position {position}')
        if row.get('basis_id') != basis_id:
            raise ValueError(f'{BASIS}: {basis_id}: expected at position {position}, found {row.get("basis_id")!r}')
        for field, expected in identity.items():
            actual = row.get(field)
            # Only the original basis schema used the pre-estimate label.
            if (field == 'item' and expected == 'Parallel streams' and actual == LEGACY_STREAMS_ITEM
                    and 'assumption_ids' not in row):
                continue
            if actual != expected:
                raise ValueError(f'{BASIS}: {basis_id}.{field}: expected {expected!r}, found {actual!r}')
    extra = next(rows, None)
    if extra is not None:
        raise ValueError(f'{BASIS}: {extra.get("basis_id")!r}: unexpected extra row')


HOURS_PLACES = 2
COMPRESSION_PLACES = 4


@dataclass(frozen=True)
class Band:
    """Ordered bounds of a signed interval, with transitive assumption IDs."""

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
        """Multiply nonnegative bands using matching endpoints."""
        if isinstance(other, Unresolved):
            return other
        return Band(*(x * y for x, y in zip(self.values, other.values)), self.ids | other.ids)

    def per(self, other, operand):
        """Divide a nonnegative band by a positive band using opposite endpoints."""
        if isinstance(other, Unresolved):
            return other
        if other.low == 0:
            return Unresolved(f'Undefined result: {operand} is zero.')
        return Band(*(Fraction(x) / y for x, y in zip(self.values, reversed(other.values))), self.ids | other.ids)


@dataclass(frozen=True)
class Unresolved:
    reason: str

    def map(self, fn):
        return self

    def times(self, other):
        return self

    def per(self, other, operand):
        return self


def first_unresolved(bands):
    return next((band for band in bands if isinstance(band, Unresolved)), None)


def combine(bands, fn=sum):
    bands = tuple(bands)
    if missing := first_unresolved(bands):
        return missing
    if not bands:
        return Band(0, 0, 0)
    return Band(*(fn(values) for values in zip(*(b.values for b in bands), strict=True)),
                frozenset().union(*(b.ids for b in bands)))


def zero_with_known_inputs(*inputs):
    """Keep a no-file elapsed or staffing zero only if a relevant input traces it."""
    ids = frozenset().union(*(band.ids for band in inputs if isinstance(band, Band)))
    if not ids and (missing := first_unresolved(inputs)):
        return missing
    return Band(0, 0, 0, ids)


def file_count(n):
    return Band(n, n, n)


def rounded(value, rounding=round, places=HOURS_PLACES):
    scale = 10 ** places
    return Fraction(rounding(value * scale), scale)


def number(value):
    # All output fractions are finite decimals (inputs or already rounded).
    value = Fraction(value)
    with localcontext() as ctx:
        ctx.prec = len(str(abs(value.numerator))) + 4 * len(str(value.denominator))
        return format(Decimal(value.numerator) / Decimal(value.denominator), 'f')


@dataclass(frozen=True)
class CsvSnapshot:
    rows: list
    fields: tuple
    lines: list
    header_end: int
    spans: list


def validate_csv_header(filename, fields, headers):
    if headers is not None and fields not in headers:
        comparisons = (tuple(zip_longest(schema, fields)) for schema in headers)
        closest = min(comparisons, key=lambda pairs: sum(want != got for want, got in pairs), default=())
        for column, (want, got) in enumerate(closest, 1):
            if want != got:
                expected = 'end of header' if want is None else repr(want)
                received = 'end of header' if got is None else repr(got)
                raise ValueError(f'{filename}:1: header column {column}: expected {expected}, got {received}')
        raise ValueError(f'{filename}:1: no permitted header')
    if not fields or '' in fields:
        raise ValueError(f'{filename}:1: header requires nonempty column names')
    for name, count in Counter(fields).items():
        if count > 1:
            raise ValueError(f'{filename}:1: repeated header column {name!r}')


def read_csv_snapshot(root, filename, headers=None):
    lines = []

    def physical_lines(stream):
        for line in stream:
            # Detect undecodable bytes here, not when the stream buffers a later record.
            if re.search(r'[\udc80-\udcff]', line):
                raise UnicodeError('invalid UTF-8')
            lines.append(line)
            yield line

    with (root / filename).open(encoding='utf-8', errors='surrogateescape', newline='') as stream:
        reader = csv.reader(physical_lines(stream), strict=True)

        def next_record():
            start = reader.line_num + 1
            try:
                return next(reader, None)
            except (csv.Error, UnicodeError) as exc:
                raise ValueError(f'{filename}:{start}: {exc}') from exc

        fields = tuple(next_record() or ())
        validate_csv_header(filename, fields, headers)
        rows, spans = [], []
        header_end = reader.line_num
        while True:
            start = reader.line_num
            record = next_record()
            if record is None:
                break
            if record:
                if len(record) != len(fields):
                    raise ValueError(f'{filename}:{start + 1}: expected {len(fields)} cells, got {len(record)}')
                rows.append(dict(zip(fields, record, strict=True)))
                spans.append((start, reader.line_num))
        return CsvSnapshot(rows, fields, lines, header_end, spans)


def read_csv(root, filename, headers=None, *, required=()):
    snapshot = read_csv_snapshot(root, filename, headers)
    if missing := [name for name in required if name not in snapshot.fields]:
        raise ValueError(f'{filename}:1: missing required columns: {", ".join(missing)}')
    return snapshot.rows, snapshot.fields


STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM)


class PublicationInterrupted(Exception):
    """A handled termination signal that lets publication clean up before exit."""


def interrupt_publication(signum, _frame):
    raise PublicationInterrupted(signum)


def publish_basis(path, snapshot, result):
    mode = path.lstat().st_mode
    if not stat.S_ISREG(mode):
        raise ValueError(f'{BASIS}: target is not a regular file')
    if not mode & 0o222 or not os.access(path, os.W_OK, effective_ids=True):
        raise PermissionError(f'{BASIS}: target is read-only')

    # Defer termination until both the temporary name and its open descriptor can be cleaned up.
    fd = temporary = None
    mask = signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
    try:
        fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=f'.{path.name}.', suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as stream:
            fd = None
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)
            writer = csv.DictWriter(stream, fieldnames=OUTPUT_FIELDS, lineterminator='\n')
            writer.writeheader()
            if snapshot.fields == OUTPUT_FIELDS:
                # Keep the original spelling of a header whose schema is not changing.
                stream.seek(0)
                stream.writelines(snapshot.lines[:snapshot.header_end])
                stream.truncate()
            previous = snapshot.header_end
            for (start, end), old, new in zip(snapshot.spans, snapshot.rows, result, strict=True):
                stream.writelines(snapshot.lines[previous:start])
                if old == new:
                    stream.writelines(snapshot.lines[start:end])
                else:
                    writer.writerow(new)
                previous = end
            stream.writelines(snapshot.lines[previous:])
            stream.flush()
            os.fchmod(stream.fileno(), stat.S_IMODE(mode))
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        signal.pthread_sigmask(signal.SIG_BLOCK, STOP_SIGNALS)
        try:
            if fd is not None:
                os.close(fd)
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, mask)


def charged_work(root):
    backlog, _ = read_csv(root, BACKLOG, required=(
        'row_type', 'id', 'priority_band', 'risk_score_sum', 'phase', 'component', 'work_package',
    ))
    priority_bands = ('1', '2', '3', 'UNKNOWN')
    items, ranks = {}, {}
    for item in backlog:
        if item['row_type'] != 'work item':
            continue
        wid = item['id']
        if not re.fullmatch(r'WI-[0-9]{3}', wid) or wid in items:
            raise ValueError(f'{BACKLOG}: invalid or repeated work item ID {wid!r}')
        items[wid] = item
        try:
            band = priority_bands.index(item['priority_band'])
            score = int(item['risk_score_sum'])
        except ValueError as exc:
            raise ValueError(f'{BACKLOG}: {wid}: invalid priority band or known risk score sum') from exc
        if score < 0:
            raise ValueError(f'{BACKLOG}: {wid}: negative known risk score sum')
        ranks[wid] = band, -score, wid

    phases = Counter()
    domains = Counter()
    touched_items = set()
    allocation_fields = ('path', 'phase', 'work_item_id', 'component', 'charged')
    allocation, _ = read_csv(root, ALLOCATION, required=allocation_fields)
    paths = defaultdict(dict)
    for row in allocation:
        path, phase, wid, component, charged = (row[k] for k in allocation_fields)
        if (not path or component not in DOMAINS or charged not in ('yes', 'no')
                or (phase and phase not in PHASES)):
            raise ValueError(f'{ALLOCATION}: invalid path, phase, component or charge for {path!r}: {wid!r}')
        if wid:
            if (wid not in items or not phase
                    or (phase, component) != (items[wid]['phase'], items[wid]['component'])):
                raise ValueError(f'{ALLOCATION}: {path}: invalid work item or phase/component mismatch for {wid}')
            touched_items.add(wid)
        elif charged != 'no':
            raise ValueError(f'{ALLOCATION}: {path}: a charge requires a work item')
        if wid in paths[path]:
            raise ValueError(f'{ALLOCATION}: {path}: duplicate path/work-item pair for {wid!r}')
        paths[path][wid] = row

    uncharged = []
    for path, touches in paths.items():
        charged = [wid for wid, row in touches.items() if row['charged'] == 'yes']
        if not charged:
            uncharged.append(path)
            continue
        earliest = min((wid for wid in touches if wid),
                       key=lambda wid: (PHASES.index(touches[wid]['phase']), ranks[wid]))
        if charged != [earliest]:
            raise ValueError(f'{ALLOCATION}: {path} must be uncharged or charged once, '
                             f'at its earliest ranked touch ({earliest})')
        row = touches[earliest]
        phases[row['phase']] += 1
        domains[row['phase'], DOMAINS[row['component']]] += 1
    for path in sorted(uncharged):
        print(f'{ALLOCATION}: uncharged path: {path}', file=sys.stderr)
    return phases, domains, items, touched_items


ASSUMPTION_UNITS = {
    'effort_per_file': 'person-hours per affected file',
    'elapsed_per_file': 'elapsed hours per affected file in one stream',
    'streams': 'streams',
    'productive_share': 'person-hours per person per elapsed hour',
    'role_share': 'share of person-hours',
    'governance_effort': 'person-hours per technical-governance work item',
    'working_week': 'elapsed hours per working week',
}
DECIMAL_TEXT = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE]([+-]?[0-9]+))?')


def assumption_bound(sid, bound, text):
    # Cap both significand and scale before Fraction constructs its integers.
    if len(text) > 64:
        raise ValueError(f'{sid}: {bound} must be at most 64 characters')
    match = DECIMAL_TEXT.fullmatch(text.strip())
    if not match:
        raise ValueError(f'{sid}: {bound} must be a finite decimal')
    if abs(int(match[1] or '0')) > 12:
        raise ValueError(f'{sid}: {bound} exponent must be between -12 and 12')
    value = Decimal(match[0])
    parts = value.as_tuple()
    if len(parts.digits) > 18 or parts.exponent < -12:
        raise ValueError(f'{sid}: {bound} must have at most 18 significant digits and 12 decimal places')
    if value.copy_abs() > 10 ** 9:
        raise ValueError(f'{sid}: {bound} magnitude must be at most 1000000000')
    return Fraction(value)


def unavailable(approach, name, scope):
    return Unresolved(f'Unavailable input: {approach} / {name} / {scope}.')


def input_rate(lookup, assumptions, approach, key, scope):
    if sid := lookup.get((approach, key, scope)):
        return assumptions[sid][1]
    # A deleted stream row does not identify its former group. Name the uncovered phase.
    return unavailable(approach, key, scope)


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
        unit = ASSUMPTION_UNITS.get(key)
        if unit is None:
            raise ValueError(f'{sid}: unknown assumption name {key!r}')
        if row['unit'] != unit:
            raise ValueError(f'{sid}: {key} unit must be {unit!r}, not {row["unit"]!r}')
        if row['status'] == 'unknown' and all(row[b] == '' for b in BOUNDS):
            band = unavailable(approach, key, scope)
        elif row['status'] == 'ESTIMATED' and all(row[k].strip() for k in ('basis', 'evidence')):
            values = [assumption_bound(sid, b, row[b]) for b in BOUNDS]
            lo, mid, hi = values
            if not lo <= mid <= hi:
                raise ValueError(f'{sid}: require low <= expected <= high')
            if key in ('role_share', 'productive_share'):
                if lo < 0 or hi > 1 or (key == 'productive_share' and lo == 0):
                    interval = '(0, 1]' if key == 'productive_share' else '[0, 1]'
                    raise ValueError(f'{sid}: {key} must be in {interval}')
            elif key in ('effort_per_file', 'governance_effort'):
                if lo < 0:
                    raise ValueError(f'{sid}: {key} must be nonnegative')
            elif lo <= 0:
                raise ValueError(f'{sid}: {key} must be positive')
            if key == 'streams' and any(v.denominator != 1 for v in values):
                raise ValueError(f'{sid}: streams must use whole numbers')
            band = Band(lo, mid, hi, frozenset({sid}))
        else:
            raise ValueError(f'{sid}: use ESTIMATED with a basis and evidence or unknown with three empty bounds')
        scopes = scope.split(';') if key == 'streams' else (scope,)
        for applicable in scopes:
            k = approach, key, applicable
            if k not in required or k in lookup:
                raise ValueError(f'{sid}: unexpected or repeated assumption {" / ".join(k)}')
            if (key == 'streams' and isinstance(band, Band)
                    and counts[applicable] and band.high > counts[applicable]):
                raise ValueError(f'{sid}: high streams exceed {counts[applicable]} charged files in {applicable}')
            lookup[k] = sid
        by_id[sid] = row, band
    for a in APPROACHES:
        shares = [input_rate(lookup, by_id, a, 'role_share', role) for role in ROLES]
        known = [share for share in shares if isinstance(share, Band)]
        total = sum(share.expected for share in known)
        if total > 1 or (len(known) == len(ROLES) and total != 1):
            ids = ';'.join(sorted(set().union(*(share.ids for share in known))))
            raise ValueError(f'{ids}: {a} expected role shares must sum to 1')
    unavailable_inputs = (input_rate(lookup, by_id, *key) for key in sorted(required))
    for reason in dict.fromkeys(band.reason for band in unavailable_inputs if isinstance(band, Unresolved)):
        print(f'estimate_schedule: {reason}', file=sys.stderr)
    return lookup, by_id


@dataclass(frozen=True)
class Work:
    phases: Counter
    domains: Counter
    items: dict
    touched_items: set

    def governance(self, row, phase):
        selector = r'(WI-[0-9]{3}(?:;WI-[0-9]{3})*|WP-[0-9]{2})'
        pattern = rf'(?:{re.escape(ASSUMPTIONS)};)?{re.escape(BACKLOG)}:{selector};{re.escape(ALLOCATION)}'
        match = re.fullmatch(pattern, row['source'])
        sid = row['basis_id']
        if not match:
            raise ValueError(f'{sid}: invalid governance source; expected a backlog WI list or WP, then the allocation')
        reference = match[1]
        ids = ([wid for wid, item in self.items.items() if item['work_package'] == reference]
               if reference.startswith('WP-') else reference.split(';'))
        if not ids or len(set(ids)) != len(ids):
            raise ValueError(f'{sid}: empty or repeated governance work items in {reference}')
        for wid in ids:
            if wid not in self.items or self.items[wid]['phase'] != phase:
                raise ValueError(f'{sid}: governance item {wid} must exist and belong to {phase}')
            if wid in self.touched_items:
                raise ValueError(f'{sid}: governance item {wid} has an allocation touch')
        return len(ids), f'{BACKLOG}:{reference};{ALLOCATION}'


@dataclass(frozen=True)
class Phase:
    effort: Band | Unresolved
    elapsed: Band | Unresolved
    staffing: Band | Unresolved


def phase_estimates(a, work, rate):
    estimates = {}
    effort_rate = rate(a, 'effort_per_file')
    elapsed_rate = rate(a, 'elapsed_per_file')
    productive_share = rate(a, 'productive_share')
    for p in PHASES:
        n = work.phases[p]
        streams = rate(a, 'streams', p)
        effort = effort_rate.times(file_count(n))
        if n:
            elapsed = elapsed_rate.times(file_count(n)).per(streams, f'parallel streams in {p}')
            staffing = effort.per(elapsed.times(productive_share), f'productive elapsed hours in {p}')
        else:
            elapsed = zero_with_known_inputs(elapsed_rate, streams)
            staffing = zero_with_known_inputs(effort, elapsed, productive_share)
        estimates[p] = Phase(effort, elapsed, staffing)
    return estimates


def role_hours(total, bands):
    """Allocate the published expected total by largest remainder in stable role order."""
    scale = 10 ** HOURS_PLACES
    exact = {role: band.expected * scale for role, band in bands.items()}
    whole = {role: floor(value) for role, value in exact.items()}
    remainder_order = sorted(whole, key=lambda role: exact[role] - whole[role], reverse=True)
    for role in remainder_order[:round(total.expected * scale) - sum(whole.values())]:
        whole[role] += 1
    return {role: Fraction(value, scale) for role, value in whole.items()}


class Schedule:
    def __init__(self, work, lookup, assumptions):
        self.work = work
        self.lookup = lookup
        self.assumptions = assumptions
        self.phases = {a: phase_estimates(a, work, self.rate) for a in APPROACHES}
        self.pod_effort = self.rollup('with', 'effort', PHASES[:3])
        self.pod_hours = {role: self.pod_effort.times(self.rate('with', 'role_share', role)) for role in ROLES}
        productive_window = 'M-03 elapsed hours times productive share'
        window = self.rollup('with', 'elapsed', PHASES[:3]).times(self.rate('with', 'productive_share'))
        self.pod_staffing = self.pod_effort.per(window, productive_window)
        self.pod_staff = {role: hours.per(window, productive_window) for role, hours in self.pod_hours.items()}

    def rate(self, approach, key, scope='all'):
        return input_rate(self.lookup, self.assumptions, approach, key, scope)

    def rollup(self, approach, measure, phases):
        selected = [getattr(self.phases[approach][p], measure) for p in phases
                    if measure != 'staffing' or self.work.phases[p]]
        if not selected:
            return zero_with_known_inputs(*(self.phases[approach][p].staffing for p in phases))
        return combine(selected, max if measure == 'staffing' else sum)

    def stream_groups(self, approach):
        groups = {}
        for phase in PHASES:
            sid = self.lookup.get((approach, 'streams', phase))
            scope = self.assumptions[sid][0]['applies_to'] if sid else phase
            groups[scope.replace(';', '+')] = self.rate(approach, 'streams', phase)
        return groups


def source_cell(source):
    return f'{ASSUMPTIONS};{source}' if source else ASSUMPTIONS


def unresolved_cells(missing, formula, source):
    return dict.fromkeys((*BOUNDS, 'assumption_ids'), '') | dict(
        value='to be verified', evidence_term='unknown', source=source_cell(source),
        assumption=missing.reason, derivation=formula)


def scalar(band, formula, note, source='', *, places=HOURS_PLACES, expected=None, extra_ids=frozenset()):
    if isinstance(band, Unresolved):
        return unresolved_cells(band, formula, source)
    values = (rounded(band.low, floor, places),
              rounded(band.expected, places=places) if expected is None else expected,
              rounded(band.high, ceil, places))
    return cells([number(v) for v in values], band.ids | extra_ids, formula, note, source)


def list_cells(bands, formula, note, source=''):
    if missing := first_unresolved(bands.values()):
        return unresolved_cells(missing, formula, source)
    values = [';'.join(f'{label}={number(b.values[i])}' for label, b in bands.items()) for i in range(len(BOUNDS))]
    return cells(values, frozenset().union(*(b.ids for b in bands.values())), formula, note, source)


def cells(values, ids, formula, note, source):
    if not ids:
        raise ValueError('ESTIMATED result requires at least one assumption ID')
    ids = ';'.join(sorted(ids))
    return dict(zip(BOUNDS, values), value=values[1], evidence_term='ESTIMATED', assumption_ids=ids,
                source=source_cell(source), assumption=note, derivation=f'{formula} Assumptions: {ids}.')


def throughput(row, schedule):
    item = 'Parallel streams' if row['item'] == LEGACY_STREAMS_ITEM else row['item']
    if item not in THROUGHPUT_INPUTS:
        raise ValueError(f'{row["basis_id"]}: unknown throughput item {item!r}')
    key, _, _ = THROUGHPUT_INPUTS[item]
    a = row['approach']
    if key == 'streams':
        return list_cells(schedule.stream_groups(a), f'Read parallel streams per phase group for {a} Blitzy.',
                          'A stream works on one affected file at a time.', ALLOCATION) | {'item': 'Parallel streams'}
    if key == 'role_share':
        bands = {role: schedule.rate(a, key, role) for role in ROLES}
        return list_cells(bands, f'Read person-hour shares by verification pod role for {a} Blitzy.',
                          'Expected shares sum to one; bounds are independent by role.')
    return scalar(schedule.rate(a, key), f'Read {ASSUMPTION_UNITS[key]} for {a} Blitzy.',
                  GATE_NOTE if key == 'elapsed_per_file' else 'Approach-specific planning assumption.')


COMPARISONS = {
    'Benchmark slice': ('elapsed', None, 'SB-154;SB-155'),
    'First project': ('elapsed', PHASES[:3], 'SB-157;SB-158'),
    'Full codebase': ('elapsed', PHASES, 'SB-160;SB-161'),
    'Total sized engineering hours': ('effort', PHASES, 'SB-163;SB-164'),
    'Peak engineering staffing': ('staffing', PHASES, 'SB-166;SB-167'),
}
MEASURE_FORMULAS = {
    'effort': 'Sum unrounded phase person-hours (charged files times person-hours per file).',
    'elapsed': 'Sum unrounded phase elapsed hours (charged files times one-stream hours per file divided by streams).',
    'staffing': 'Take the maximum of unrounded phase staffing (phase person-hours divided by '
                '(phase elapsed hours times productive share)), excluding uncharged phases.',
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
    operand = f'without Blitzy {row["item"].lower()} ({pair.split(";")[0]})'
    quotient = value('with').per(value('without'), operand)
    compression = (Band(*(1 - v for v in reversed(quotient.values)), quotient.ids)
                   if isinstance(quotient, Band) else quotient)
    formula = f'Compute 1 - with / without from the unrounded inputs to {pair} using opposite bounds.'
    return scalar(compression, formula, note, f'{source};{pair}' if source else pair, places=COMPRESSION_PLACES)


ROLE_NOTES = {
    'Security architecture': 'Own algorithm policy, capability gates and exception decisions.',
    'Persistence and cluster engineering': (
        'Own cluster certificate SPI, credential and trust configuration, and Persistence cache and import changes.'),
    'IAM and provider engineering': (
        'Qualify the TLS runtime and provider for peer authentication; stage the passive realm JWK for the '
        'Persistence cache refresh check without activating it.'),
    'Verification engineering': 'Own peer interoperability, parity, capacity and rollback evidence.',
}
GOVERNANCE_NOTES = {
    'PH-1': 'profile and runtime qualification for cluster authentication',
    'PH-2': 'Persistence TLS certificate and retained cache authentication qualification',
    'PH-3': 'Persistence family gates and coordinated passive JWK refresh evidence',
    'PH-4.1': 'family gate verification',
    'PH-4.2': 'release and Quarkus runtime fixture qualification',
    'PH-4.3': 'console setting and consumer qualification',
    'PH-4.4': 'broker signing and transport qualification',
    'PH-4.5': 'Operator credential and realm import fixture qualification',
    'PH-5': 'cross-cutting family gate verification',
    'PH-6': 'retirement, exception review and final evidence',
}


def pod(row, schedule):
    effort = row['measure'] == 'effort'
    role = row['item']
    if role == 'Verification pod total':
        nonadditive = 'Role endpoints are marginal ranges and are not additive.'
        if effort:
            formula = f'Sum unrounded P1 and P2 person-hours. {nonadditive}'
            note = f'Expected role hours reconcile to the published first-project total. {nonadditive}'
            return scalar(schedule.pod_effort, formula, note, ALLOCATION)
        formula = f'Divide unrounded P1 plus P2 person-hours by (M-03 elapsed hours times productive share). {nonadditive}'
        note = f'This is average staffing through M-03, not the program peak. {nonadditive}'
        return scalar(schedule.pod_staffing, formula, note, ALLOCATION)
    if not effort:
        formula = ('Divide unrounded role person-hours (P1 plus P2 person-hours times the role share) '
                   'by (M-03 elapsed hours times productive share).')
        return scalar(schedule.pod_staff[role], formula, 'Average over the scheduled working hours through M-03.', ALLOCATION)
    formula = ('Multiply P1 plus P2 person-hours by the role share and reconcile expected role hours '
               'against the published pod total by largest remainder across all role shares.')
    bands = schedule.pod_hours
    if missing := first_unresolved(bands.values()):
        return unresolved_cells(missing, formula, ALLOCATION)
    expected = role_hours(schedule.pod_effort, bands)[role]
    ids = frozenset().union(*(band.ids for band in bands.values()))
    return scalar(bands[role], formula, ROLE_NOTES[role], ALLOCATION, expected=expected, extra_ids=ids)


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
        return scalar(schedule.phases[a][p].effort, f'Sum sized person-hours (charged files times person-hours per file) in {p}.',
                      f'The detail repeats the phase total. {ZERO_NOTE}', ALLOCATION)
    if item == 'Technical governance':
        n, source = schedule.work.governance(row, p)
        return scalar(schedule.rate(a, 'governance_effort').times(file_count(n)),
                      f'{n} uncharged work item(s) in {p} times person-hours per governance item.',
                      f'{p}: {GOVERNANCE_NOTES[p]}. Governance is separate from sized engineering hours.', source)
    if item == 'Milestone finish comparison':
        span = PHASES[:int(row['step_end'])]
        return scalar(schedule.rollup(a, 'elapsed', span),
                      f'Sum unrounded phase elapsed hours from PH-1 through {p} '
                      '(charged files times one-stream hours per file divided by streams).',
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
                count = (schedule.work.domains[phases[0], row['domain']] if row['domain'] else
                         sum(schedule.work.phases[p] for p in phases))
                new['value'] = str(count)
        else:
            try:
                new = row | estimate(row, schedule)
            except (ValueError, ArithmeticError, KeyError) as exc:
                label = f'{row["basis_id"]}:'
                if str(exc).startswith(label):
                    raise
                raise ValueError(f'{label} {exc}') from exc
        result.append(new)
    return result


def scenario_rate(lookup, assumptions, sid, value):
    def rate(approach, key, scope='all'):
        band = input_rate(lookup, assumptions, approach, key, scope)
        return band.map(lambda _: value) if lookup.get((approach, key, scope)) == sid else band
    return rate


def sensitivity(work, lookup, assumptions):
    schedule = Schedule(work, lookup, assumptions)
    for approach in APPROACHES:
        for measure, unit in (('effort', 'person-hours'), ('elapsed', 'elapsed hours')):
            print(f'{approach}: swing in total {unit}, low to high with other assumptions at expected')
            total = schedule.rollup(approach, measure, PHASES)
            if isinstance(total, Unresolved):
                print(f'  to be verified: {total.reason}')
                continue
            deltas = []
            for sid, (row, band) in assumptions.items():
                if row['approach'] != approach or isinstance(band, Unresolved):
                    continue
                scenarios = []
                for value in (band.low, band.high):
                    phases = phase_estimates(approach, work, scenario_rate(lookup, assumptions, sid, value))
                    scenarios.append(sum(getattr(p, measure).expected for p in phases.values()))
                swing = abs(scenarios[1] - scenarios[0])
                if swing:
                    deltas.append((swing, sid, row))
            for swing, sid, row in sorted(deltas, key=lambda r: (-r[0], r[1])):
                print(f'  {sid}: {number(rounded(swing))} {unit} ({row["name"]}: {row["applies_to"]})')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, epilog=(
        'Rounding: keep calculations exact and round only published hours and staffing to hundredths, '
        'and compression to ten-thousandths. Round low down, high up, and expected to nearest with ties to even. '
        'Use largest remainder for published expected role hours so they add up to the published pod effort.'))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='report stale cells without writing')
    mode.add_argument('--sensitivity', action='store_true', help='rank one-at-a-time swings without writing')
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1],
                        help='blueprint root (defaults to the blueprint containing this script)')
    args = parser.parse_args(argv)
    lock = None
    try:
        # Lock the stable directory inode, not the file that publication replaces.
        if not (args.check or args.sensitivity):
            lock = os.open((args.root / BASIS).parent, os.O_RDONLY | os.O_DIRECTORY)
            fcntl.flock(lock, fcntl.LOCK_EX)
        work = Work(*charged_work(args.root))
        lookup, assumptions = read_assumptions(args.root, work.phases)
        if args.sensitivity:
            sensitivity(work, lookup, assumptions)
            return 0
        path = args.root / BASIS
        snapshot = read_csv_snapshot(args.root, BASIS, (BASE_FIELDS, OUTPUT_FIELDS))
        rows, fields = snapshot.rows, snapshot.fields
        validate_basis(rows)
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
            publish_basis(path, snapshot, result)
        return 0
    except (OSError, csv.Error, ValueError, ArithmeticError, KeyError) as exc:
        print(f'estimate_schedule: {exc}', file=sys.stderr)
        return 2
    finally:
        if lock is not None:
            os.close(lock)


def cli():
    handlers = {sig: signal.signal(sig, interrupt_publication) for sig in STOP_SIGNALS}
    try:
        return main()
    except PublicationInterrupted as exc:
        signum, = exc.args
        print(f'estimate_schedule: interrupted by {signal.Signals(signum).name}', file=sys.stderr)
        return 128 + signum
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


if __name__ == '__main__':
    sys.exit(cli())
