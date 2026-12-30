"""Check SVG evidence against the blueprint's CSV projections and flowcharts."""

import csv
import html
import json
import math
import re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

SVG = "{http://www.w3.org/2000/svg}"
NON_RENDERED = {SVG + name for name in (
    "defs", "desc", "title", "clipPath", "marker", "style", "symbol", "mask", "pattern",
    "filter", "linearGradient", "radialGradient", "metadata",
)}
TEXT_RUNS = {SVG + "text", SVG + "tspan"}
INHERITED_PAINT = {
    "visibility": "visible", "color": "black", "fill": "black", "fill-opacity": "1",
    "stroke": "none", "stroke-opacity": "1", "stroke-width": "1", "font-size": "16px",
}
PAINT_DEFAULTS = {
    **INHERITED_PAINT, "display": "inline", "opacity": "1", "content-visibility": "visible",
    "filter": "none", "mask": "none", "mask-image": "none", "clip-path": "none",
}
CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
CSS_RULE = re.compile(r"\s*([^{}]+)\{([^{}]*)\}")
# These renderer-supplied keyframes move the dashes without changing paint.
CSS_DASH_KEYFRAMES = re.compile(
    r"\s*@keyframes\s+(?:edge-animation-frame|dash)\s*\{\s*(?:from|to)\s*"
    r"\{\s*stroke-dashoffset\s*:\s*0\s*;?\s*\}\s*\}"
)
CSS_NAME = r"[A-Za-z_][\w-]*"
CSS_TOKEN = re.compile(
    rf'(?P<tag>{CSS_NAME}|\*)|#(?P<id>{CSS_NAME})|\.(?P<class>{CSS_NAME})|'
    rf'\[(?P<attribute>{CSS_NAME})(?P<operator>\$?=)"(?P<value>[^"\s]+)"\]|'
    r':nth-last-child\(-n\+(?P<last>\d+)\)'
)
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?"
LENGTH_UNITS = r"px|pt|pc|cm|mm|in|q"
DRAW_SEGMENT = re.compile(r"[AaCcHhLlQqSsTtVv]\s*[+\-.0-9]")
OPAQUE_NAMES = {"black", "white", "red", "green", "blue", "gray", "grey"}
UNRESOLVED = "to be verified"
ROADMAP = "Blitzy transformation roadmap"
FINISH = "Milestone finish comparison"
ORDINAL_FINISH_SEPARATOR = ", finish with Blitzy: "
APPROACH = {"without": "Without Blitzy", "with": "With Blitzy"}
EFFORT_PANELS = {
    "Person-hours by phase and domain": "Person-hours by phase and domain",
    "Smaller phases": "Smaller phases (separate scale)",
    "Technical governance": "Technical governance",
}
FLOW_ID = r"[A-Za-z_]\w*"
FLOW_NODE = re.compile(rf'({FLOW_ID})\["([^"\n]+)"\](?:[:]{{3}}{FLOW_ID})?')
FLOW_TOKEN = re.compile(rf'{FLOW_NODE.pattern}|"[^"\n]*"|\|[^|\n]*\|')
FLOW_ENDPOINTS = rf"{FLOW_ID}(?:\s*&\s*{FLOW_ID})*"
FLOW_INVISIBLE = re.compile(rf"{FLOW_ENDPOINTS}(?:\s+~~~\s+{FLOW_ENDPOINTS})+")
FLOW_EDGE = re.compile(
    rf'({FLOW_ID})\s+(?:({FLOW_ID})@)?'
    r'(?:(?:-+>|<-+>|-\.+->)(?:\|([^|]+)\|)?|-\.\s+(.+?)\s+\.->)\s*'
    rf'({FLOW_ENDPOINTS})'
)
PHASE_FINISH = re.compile(
    r'(?P<heading>PH-[\d.]+ .+? · (?P<milestone>M-\d{2})\b.*?)\s+'
    r'(?:ESTIMATED )?finish of (?P=milestone), elapsed hours: without Blitzy ([^;]+); with Blitzy (.+)',
    re.IGNORECASE,
)
TRANSLATE = re.compile(r'translate\(([^,]+),\s*([^()]+)\)')


def normalized(text):
    return " ".join(text.split())


def classes(node):
    return node.get("class", "").split()


def declarations(style):
    for declaration in CSS_COMMENT.sub("", style).split(";"):
        key, sep, value = declaration.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not key:
            continue
        if not sep or key in {"all", "font"}:
            raise ValueError(f"unsupported SVG paint declaration: {declaration!r}")
        if key in PAINT_DEFAULTS:
            value, count = re.subn(r"\s*!\s*important\s*$", "", value, flags=re.I)
            yield key, value.strip().lower(), bool(count)


def selector_tokens(selector):
    parts = []
    specificity = Counter()
    for word in selector.split():
        tokens = []
        position = 0
        while position < len(word):
            match = CSS_TOKEN.match(word, position)
            if match is None:
                raise ValueError(f"unsupported SVG paint selector: {selector!r}")
            kind = match.lastgroup
            if match["attribute"] is not None:
                kind = "attribute"
                value = (match["attribute"], match["operator"], match["value"])
            else:
                value = match[kind]
            if value != "*":
                specificity[kind] += 1
                tokens.append((kind, value))
            position = match.end()
        parts.append(tokens)
    if not parts:
        raise ValueError("empty SVG paint selector")
    return parts, (specificity["id"], sum(specificity[k] for k in ("class", "attribute", "last")), specificity["tag"])


def paint_rules(root):
    # Mermaid supplies scoped stylesheets; Vega uses presentation attributes.
    # This profile supports their static selectors, not arbitrary browser CSS.
    for style in root.iter(SVG + "style"):
        sheet = CSS_COMMENT.sub("", style.text or "").strip()
        if style.attrib.get("media", "all") != "all":
            raise ValueError("conditional SVG stylesheets cannot establish paint")
        position = 0
        while position < len(sheet):
            if keyframes := CSS_DASH_KEYFRAMES.match(sheet, position):
                position = keyframes.end()
                continue
            match = CSS_RULE.match(sheet, position)
            if match is None or match[1].lstrip().startswith("@"):
                raise ValueError("unsupported SVG stylesheet rule")
            if rules := list(declarations(match[2])):
                for selector in match[1].split(","):
                    parts, specificity = selector_tokens(selector)
                    yield parts, specificity, rules
            position = match.end()


def matches_compound(tokens, item):
    node, reverse_index = item
    for kind, value in tokens:
        if kind == "attribute":
            name, operator, token = value
            actual = node.get(name, "")
            if not (actual.endswith(token) if operator == "$=" else actual == token):
                return False
        elif kind == "last" and not 1 <= reverse_index <= int(value):
            return False
        elif kind == "tag" and node.tag.rsplit("}", 1)[-1] != value:
            return False
        elif kind == "id" and node.get("id") != value:
            return False
        elif kind == "class" and value not in classes(node):
            return False
    return True


def matches_selector(parts, ancestors, current):
    if not matches_compound(parts[-1], current):
        return False
    remaining = reversed(ancestors)
    return all(any(matches_compound(part, item) for item in remaining) for part in reversed(parts[:-1]))


def paint_style(rules, ancestors, current, parent):
    node, _ = current
    values = {key: node.get(key, parent[key] if key in INHERITED_PAINT else default)
              for key, default in PAINT_DEFAULTS.items()}
    # Apply CSS specificity and source order first, then the inline tier. An
    # important declaration wins across tiers; a presentation attribute never does.
    important = {}
    for parts, _, style in rules:
        if matches_selector(parts, ancestors, current):
            for key, value, priority in style:
                (important if priority else values)[key] = value
    for key, value, priority in declarations(node.get("style", "")):
        (important if priority else values)[key] = value
    values.update(important)
    for key, value in values.items():
        value = value.strip().lower()
        if value == "inherit" or (key in INHERITED_PAINT and value in {"unset", "revert"}):
            value = parent[key]
        elif value in {"initial", "unset", "revert"}:
            value = PAINT_DEFAULTS[key]
        elif value.startswith("var("):
            raise ValueError(f"unresolved SVG paint declaration: {key}: {value}")
        values[key] = value
    if values["color"] == "currentcolor":
        values["color"] = parent["color"]
    return values


def positive(value, units=r"%"):
    match = re.fullmatch(rf"({NUMBER})(?:{units})?", value)
    return bool(match and math.isfinite(amount := float(match[1])) and amount > 0)


def opaque_color(value):
    if value in OPAQUE_NAMES:
        return True
    if re.fullmatch(r"#[0-9a-f]{3,8}", value):
        digits = value[1:]
        return len(digits) in {3, 6} or (len(digits) == 4 and digits[-1] != "0") or (
            len(digits) == 8 and digits[-2:] != "00")
    if match := re.fullmatch(r"(rgba?|hsla?|hwb)\(([^()]*)\)", value):
        body = match[2].strip()
        channels = re.split(r"\s*,\s*", body)
        if len(channels) == 1:
            base, slash, alpha = body.partition("/")
            channels = base.split() + ([alpha.strip()] if slash else [])
        elif match[1] == "hwb":
            return False
        rgb = match[1].startswith("rgb")
        units = ("%?",) * 3 if rgb else (r"(?:deg|grad|rad|turn)?", "%", "%")
        return (len(channels) in {3, 4}
                and all(re.fullmatch(NUMBER + unit, channel) for channel, unit in zip(channels, units))
                and (len(channels) == 3 or positive(channels[3])))
    # A paint server or unsupported color expression is not proof of visible ink.
    return False


def has_paint(values, channel):
    color = values[channel]
    return positive(values[f"{channel}-opacity"]) and opaque_color(
        values["color"] if color == "currentcolor" else color)


def painted_surface(root):
    """Project the pinned SVGs to painted evidence before checking chart keys.

    This checks static paint and simple mark geometry, not pixel coverage or occlusion.
    Resolve styles against the intact tree before removing non-evidence elements.
    """
    rules = sorted(paint_rules(root), key=lambda rule: rule[1])
    clips = {"none"}
    clips.update(f"url(#{node.get('id')})".lower() for node in root.iter(SVG + "clipPath")
                 if node.get("id") and len(node) == 1 and node[0].tag == SVG + "rect"
                 and all(positive(node[0].get(axis, ""), LENGTH_UNITS) for axis in ("width", "height")))

    def project(item, ancestors, inherited):
        node, _ = item
        if node.tag in NON_RENDERED:
            return False
        values = paint_style(rules, ancestors, item, inherited)
        if (values["display"] not in {"inline", "inline-block", "block"} or values["content-visibility"] != "visible"
                or not positive(values["opacity"]) or values["clip-path"] not in clips
                or any(values[key] != "none" for key in ("mask", "mask-image", "filter"))):
            return False  # Descendants cannot undo ancestor compositing or display suppression.
        ink = values["visibility"] == "visible"
        stroke = ink and positive(values["stroke-width"], LENGTH_UNITS) and has_paint(values, "stroke")
        fill = ink and has_paint(values, "fill")
        if node.tag == SVG + "path":
            # A Mermaid link needs a drawn line, not just a marker or path fill.
            return bool(DRAW_SEGMENT.search(node.get("d", ""))
                        and (stroke or (fill and "flowchart-link" not in classes(node))))
        if node.tag == SVG + "line":
            if not stroke:
                return False
            x1, y1, x2, y2 = (float(node.get(key, "0")) for key in ("x1", "y1", "x2", "y2"))
            return all(math.isfinite(value) for value in (x1, y1, x2, y2)) and (x1, y1) != (x2, y2)
        for reverse_index, child in enumerate(reversed(node), 1):
            keep = project((child, reverse_index), (*ancestors, item), values)
            if not keep:
                removed.append((node, child))
        if node.tag in TEXT_RUNS and not ((fill or stroke) and positive(values["font-size"], LENGTH_UNITS)):
            node.text = None
        return True

    removed = []
    if not project((root, 0), (), PAINT_DEFAULTS):
        root.clear()
    else:
        for parent, child in removed:
            parent.remove(child)


def elements(root, *required):
    return (node for node in root.iter() if all(name in classes(node) for name in required))


def text(node):
    return normalized(" ".join(child.text for child in node.iter() if child.tag in TEXT_RUNS and child.text))


def surface_labels(root, *required):
    groups = elements(root, *required) if required else (root,)
    return [label for group in groups for node in group.iter(SVG + "text") if (label := text(node))]


def marks(root, layer, tag):
    name = f"{layer}_marks" if layer else "marks"
    return [node for group in elements(root, "role-mark", name) for node in group
            if node.tag == SVG + tag and (tag != "text" or text(node))]


def aria(node, *fields):
    values = dict(part.split(": ", 1) for part in node.get("aria-label", "").split("; ") if ": " in part)
    return tuple(normalized(values.get(field, "")) for field in fields)


def compare(errors, description, expected, actual):
    wanted, found = Counter(expected), Counter(actual)
    for key in sorted(wanted.keys() | found.keys(), key=repr):
        if found[key] != wanted[key]:
            errors.append(f"{description} {key!r}: expected {wanted[key]}, found {found[key]}")


def require_labels(errors, description, expected, actual):
    for label in sorted(set(expected) - set(actual)):
        errors.append(f"missing visible {description} {label!r}")


def facets(root):
    for scope in elements(root, "role-scope", "cell"):
        for cell in scope:
            if cell.tag == SVG + "g":
                labels = surface_labels(cell, "role-title-text")
                if len(labels) != 1:
                    raise ValueError(f"expected one visible facet title, found {labels!r}")
                yield labels[0], cell


def coordinate(node, axis):
    match = TRANSLATE.fullmatch(node.get("transform", ""))
    if match is None or not math.isfinite(position := float(match[axis + 1])):
        raise ValueError(f"invalid position for {node.get('aria-label') or text(node)!r}")
    return position


def heading_columns(nodes, errors):
    """Use the painted headings, not the order or the values beneath them."""
    labels = [text(node) for node in nodes]
    compare(errors, "visible column key", APPROACH.values(), labels)
    columns = {label: coordinate(node, 0) for label, node in zip(labels, nodes, strict=True)}
    if len(set(columns.values())) != len(columns):
        errors.append("comparison headings must occupy separate columns")
    return columns


def comparison_slot(node, positions, columns, *, range_start=False):
    x, y = (coordinate(node, axis) for axis in (0, 1))
    if range_start:
        # A range begins at its low endpoint, not necessarily at the baseline.
        approach = max((label for label in columns if columns[label] <= x), key=columns.get,
                       default="(unmatched position)")
    else:
        approach = nearest(columns, x, 0.01)
    if node.tag == SVG + "line":
        # The two strokes sit below any wrapped lines, but before the next row's key.
        row = max((label for label in positions if positions[label] < y), key=positions.get,
                  default="(unmatched position)")
    else:
        row = nearest(positions, y, 0.01)
    return row, approach


def nearest(positions, point, tolerance):
    matches = sorted((abs(value - point), key) for key, value in positions.items())
    if not matches or matches[0][0] > tolerance or (len(matches) > 1 and matches[0][0] == matches[1][0]):
        return "(unmatched position)"
    return matches[0][1]


def asset_marks(root, rows, errors):
    counts = Counter((row["class"], row["scope_tag"]) for row in rows if row["row_type"] == "asset")
    if not counts:
        raise ValueError("asset projection is empty")
    compare(errors, "asset bar (class, scope, count)",
            [(kind, scope, f"{count:,}") for (kind, scope), count in counts.items()],
            [aria(node, "Class", "Scope tag", "Measured asset count") for node in marks(root, "", "path")])
    require_labels(errors, "class label", (kind for kind, _ in counts), surface_labels(root, "role-axis-label"))
    require_labels(errors, "scope label", (scope for _, scope in counts), surface_labels(root, "role-legend-label"))


def risk_marks(root, rows, errors):
    counts = Counter((row["domain"], row["risk_band"]) for row in rows
                     if row["row_type"] == "asset" and row["scope_tag"] == "PROD")
    if not counts:
        raise ValueError("production risk projection is empty")
    cells = list(facets(root))
    compare(errors, "risk facet", set(domain for domain, _ in counts), [domain for domain, _ in cells])
    for domain, cell in cells:
        expected = [(band, f"{count:,}") for (owner, band), count in counts.items() if owner == domain]
        compare(errors, f"risk cell in {domain!r} (domain, band, count)",
                [(domain, *item) for item in expected],
                [aria(node, "Accountable domain", "Inferred risk band", "Measured asset count")
                 for node in marks(cell, "child_layer_0", "path")])
        ticks = {label: coordinate(node, 0) for group in elements(cell, "role-axis-label") for node in group
                 if node.tag == SVG + "text" and (label := text(node))}
        compare(errors, f"visible count in {domain!r} (band, count)",
                [(band if band == "UNKNOWN" else f"Band {band}", count) for band, count in expected],
                [(nearest(ticks, coordinate(node, 0), 1), text(node)) for node in marks(cell, "child_layer_1", "text")])


def agility_marks(root, rows, errors):
    units, scopes, scores, statuses = [], [], [], []
    for row in rows:
        unit = row["unit"]
        scope = row["agility_scope"].strip() or "No scope"
        current, target = (row[key].strip().lower() for key in ("agility_current", "agility_target"))
        units.append(unit)
        scopes.append((unit, scope))
        status = []
        if current in "12345" and len(current) == 1:
            scores.append((unit, "Inferred current", current, scope))
        else:
            status.append({"not assessable": "Not assessable", "not applicable": "Not applicable"}
                          .get(current, "Current unknown"))
        if row["unit_type"] == "component" and target in "12345" and len(target) == 1:
            scores.append((unit, "Proposed target", target, scope))
        else:
            status.append("No target" if row["unit_type"] == "area" or target in {"", "none", "no target"} else
                          {"not assessable": "Target not assessable", "not applicable": "Target not applicable"}
                          .get(target, "Target unknown"))
        if status:
            statuses.append((unit, "; ".join([status[0], *[item.lower() for item in status[1:]]])))
    compare(errors, "visible agility unit", units, [text(node) for node in marks(root, "concat_0", "text")])
    compare(errors, "visible current scope (unit, scope)", scopes,
            [(aria(node, "Unit")[0], text(node)) for node in marks(root, "concat_1", "text")])
    compare(errors, "agility point (unit, assessment, level, scope)", scores,
            [aria(node, "Unit", "Assessment", "Agility level", "Current scope")
             for node in marks(root, "concat_2", "path")])
    compare(errors, "visible unscored evidence (unit, status)", statuses,
            [(aria(node, "Unit")[0], text(node)) for node in marks(root, "concat_3", "text")])


def finish_rows(rows):
    return [row for row in rows if row["section"] == ROADMAP and row["item"] == FINISH
            and row["measure"] == "finish" and row["approach"] in APPROACH]


def unresolved(row):
    return row["value"] == UNRESOLVED


def display_evidence(shown):
    if shown == UNRESOLVED:
        return UNRESOLVED
    return "value" if shown and UNRESOLVED not in shown else "(missing or invalid label)"


def sequence_marks(root, rows, errors):
    steps = [row for row in rows if row["section"] == ROADMAP and row["item"] == "Milestone sequence"
             and row["measure"] == "step" and row["approach"] == "both"]
    finishes = {row["milestone_id"]: row for row in finish_rows(rows) if row["approach"] == "with"}
    first_project = max((int(row["step_end"]) for row in steps if row["rollup_row"] == "P2"), default=None)
    spans, diamonds, phases, labels, notes = [], [], [], [], []
    for row in steps:
        start, end, milestone = (row[key] for key in ("step_start", "step_end", "milestone_id"))
        name, _, note = row["assumption"].partition(". ")
        phase = f"{row['rollup_row']} {name}"
        spans.append((start, end, phase, row["domain"], row["conditional"]))
        diamonds.append((end, milestone))
        phases.append((end, phase))
        # Each ordinal step retains the assisted finish label, even if the join
        # has no usable elapsed-hours value. The step itself is not a time bar.
        finish = finishes.get(milestone)
        absent = not finish or finish["unit"] != "elapsed hours" or not finish["value"] or unresolved(finish)
        labels.append((end, milestone, APPROACH["with"], UNRESOLVED if absent else "value"))
        if int(end) == first_project:
            notes.append((end, "First project ends"))
        elif row["rollup_row"] == "P1" and row["conditional"] == "yes" and note:
            notes.append((end, note.split(". ", 1)[0]))
    points = marks(root, "layer_1_layer_0", "path")
    milestone_text = marks(root, "layer_1_layer_1", "text")
    positions = {aria(node, "step_end")[0]: coordinate(node, 1) for node in milestone_text if text(node)}
    compare(errors, "ordinal span (first step, last step, phase, domain, gate)", spans,
            [aria(node, "First step", "Last step", "Phase", "Domain", "Conditional")
             for node in marks(root, "layer_0", "line") if float(node.get("y2", "0")) != 0])
    compare(errors, "milestone diamond (step, milestone)", diamonds,
            [aria(node, "step_end", "Milestone") for node in points])
    compare(errors, "visible milestone (step, milestone)", diamonds,
            [(aria(node, "step_end")[0], text(node)) for node in milestone_text])
    compare(errors, "visible phase (step, phase)", phases,
            [(aria(node, "step_end")[0], text(node)) for node in marks(root, "layer_1_layer_2", "text")])
    compare(errors, "visible sequence annotation (step, note)", notes,
            [(aria(node, "step_end")[0], text(node)) for layer in ("layer_1_layer_4", "layer_1_layer_5")
             for node in marks(root, layer, "text")])
    compare(errors, "visible ordinal step", {row["step_start"] for row in steps},
            surface_labels(root, "role-axis-label"))
    shown = []
    expected_steps = {milestone: step for step, milestone in diamonds}
    for node in marks(root, "layer_1_layer_3", "text"):
        milestone, separator, _ = node.get("aria-label", "").partition(ORDINAL_FINISH_SEPARATOR)
        step = nearest(positions, coordinate(node, 1), 14)
        if not separator or step != expected_steps.get(milestone):
            errors.append(f"finish label at the wrong sequence step for {milestone!r}")
        shown.append((step, milestone, APPROACH["with"], display_evidence(text(node))))
    compare(errors, "visible sequence finish (step, milestone, approach, evidence)", labels, shown)
    if not steps:
        errors.append("milestone sequence projection is empty")


def effort_label(row):
    return row["milestone_id"] + ("*" if row["conditional"] == "yes" else "") + (
        f" / {row['domain']}" if row["domain"] else "")


def finish_labels(rows):
    final = max(int(row["step_end"]) for row in rows)
    first = max((int(row["step_end"]) for row in rows if row["rollup_row"] == "P2"), default=None)
    gated = {row["milestone_id"] for row in rows if row["conditional"] == "yes"}
    return {row["basis_id"]: (row["milestone_id"] + ("*" if row["milestone_id"] in gated else "") +
                              (" (first project)" if int(row["step_end"]) == first else "") +
                              (" (full codebase)" if int(row["step_end"]) == final else "")) for row in rows}


def effort_rows(rows):
    return [row for row in rows if row["section"] == ROADMAP and row["measure"] == "effort"
            and row["unit"] == "person-hours" and row["approach"] in APPROACH and row["item"] in EFFORT_PANELS
            and row["rollup_row"] in {"P1", "P2", "P3", "P4"} and row["milestone_id"]]


def comparison_panel(root, rows, row_labels, errors):
    columns = heading_columns(marks(root, "comparison_headings", "text"), errors)
    actual_rows = marks(root, "comparison_keys", "text")
    compare(errors, "visible comparison row", set(row_labels.values()), [text(node) for node in actual_rows])
    positions = {text(node): coordinate(node, 1) for node in actual_rows}
    slots = {(row_labels[row["basis_id"]], APPROACH[row["approach"]]): row for row in rows}
    labels, bars, ranges = [], [], []
    for slot, row in slots.items():
        basis = row["basis_id"]
        labels.append((basis, *slot, UNRESOLVED if unresolved(row) else "value"))
        if not unresolved(row):
            amount = float(row["value"])
            if not math.isfinite(amount) or amount < 0:
                raise ValueError(f"{basis}: invalid comparison value")
            if amount > 0:
                bars.append(slot)
            if row["evidence_term"] == "ESTIMATED" and float(row["high"]) > float(row["low"]):
                ranges.append(slot)

    shown = []
    rows_by_id = {row["basis_id"]: row for row in rows}
    for node in marks(root, "comparison_values", "text"):
        basis = node.get("aria-label", "").partition(", ")[0]
        heading, approach = comparison_slot(node, positions, columns)
        if basis in rows_by_id and approach != APPROACH[rows_by_id[basis]["approach"]]:
            errors.append(f"{basis}: comparison mark does not match its approach column {approach!r}")
        shown.append((basis, heading, approach, display_evidence(text(node))))
    compare(errors, "visible comparison value (basis, row, approach, evidence)", labels, shown)
    for kind, expected in (("bar", bars), ("range", ranges)):
        compare(errors, f"comparison {kind} (row, approach)", expected,
                [comparison_slot(node, positions, columns, range_start=(kind == "range"))
                 for node in marks(root, f"comparison_{kind}s", "line") if float(node.get("x2", "0")) > 0])


def milestone_marks(root, rows, errors):
    rows = finish_rows(rows)
    if not rows:
        raise ValueError("milestone finish projection is empty")
    comparison_panel(root, rows, finish_labels(rows), errors)


def effort_marks(root, rows, errors):
    rows = effort_rows(rows)
    if not rows:
        raise ValueError("person-hours projection is empty")
    cells = list(facets(root))
    by_panel = {title: [row for row in rows if row["item"] == item] for item, title in EFFORT_PANELS.items()}
    compare(errors, "person-hours facet", [title for title, selected in by_panel.items() if selected],
            [title for title, _ in cells])
    for title, cell in cells:
        selected = by_panel.get(title, [])
        labels = {row["basis_id"]: effort_label(row) for row in selected}
        failures = []
        comparison_panel(cell, selected, labels, failures)
        errors.extend(f"{title}: {failure}" for failure in failures)


def mermaid_label(label):
    return normalized(html.unescape(re.sub(r"<br\s*/?>", " ", label.strip('"'), flags=re.IGNORECASE)))


def flowchart(source):
    body = iter(source.splitlines())
    if not any(re.fullmatch(r"flowchart (?:TB|TD|BT|RL|LR)", line.strip()) for line in body):
        raise ValueError("expected a blueprint Mermaid flowchart")
    nodes, clusters, edges = {}, {}, {}
    endpoints = set()

    def node_id(match):
        if match[1] is None:
            return match[0]
        nodes[match[1]] = mermaid_label(match[2])
        return match[1]

    description = False
    for raw in body:
        line = raw.strip()
        if description:
            description = not line.endswith("}")
            continue
        if line.startswith("accDescr {"):
            description = not line.endswith("}")
            continue
        if not line or line == "end" or line.startswith(("%%", "accTitle:", "accDescr:", "direction ",
                                                            "classDef ", "class ")):
            continue
        if line.startswith("subgraph "):
            match = FLOW_NODE.fullmatch(line.removeprefix("subgraph "))
            if match is None:
                raise ValueError(f"unsupported Mermaid subgraph: {line!r}")
            clusters[match[1]] = mermaid_label(match[2])
            continue
        statement = FLOW_TOKEN.sub(node_id, line)
        if match := FLOW_EDGE.fullmatch(statement):
            left, edge_id, piped, dotted, right = match.groups()
            endpoints.add(left)
            for destination in re.split(r"\s*&\s*", right):
                endpoints.add(destination)
                key = edge_id or f"L_{left}_{destination}"
                edges.setdefault(key, []).append(mermaid_label(piped or dotted or ""))
        elif re.fullmatch(FLOW_ID, statement):
            endpoints.add(statement)
        elif not FLOW_INVISIBLE.fullmatch(statement) and not re.fullmatch(rf"{FLOW_ID}@\{{[^}}]+\}}", statement):
            raise ValueError(f"unsupported Mermaid flowchart statement: {line!r}")
    for endpoint in sorted(endpoints - nodes.keys() - clusters.keys()):
        nodes[endpoint] = endpoint
    if not nodes:
        raise ValueError("Mermaid flowchart has no labeled nodes")
    return nodes, clusters, edges


def phase_labels(labels, schedule, evidence, errors):
    # Unlike flowchart gates, each phase caption carries two schedule values.
    # Compare their dispositions by milestone and approach, not their amounts.
    found = []
    for label in labels:
        if match := PHASE_FINISH.fullmatch(label):
            _, milestone, without, assisted = match.groups()
            found.extend((milestone, approach, display_evidence(amount))
                         for approach, amount in ((APPROACH["without"], without), (APPROACH["with"], assisted)))
            yield match["heading"].strip()
        else:
            yield label
    compare(errors, f"{evidence} phase finish (milestone, approach, evidence)",
            [(row["milestone_id"], APPROACH[row["approach"]], UNRESOLVED if unresolved(row) else "value")
             for row in finish_rows(schedule)], found)


def mermaid_marks(root, source, schedule, errors):
    nodes, clusters, edges = flowchart(source.read_text(encoding="utf-8"))
    expected, shown = nodes.values(), surface_labels(root, "node")
    if source.name == "5-phase-sequence.mmd":
        expected = list(phase_labels(expected, schedule, "source", errors))
        shown = list(phase_labels(shown, schedule, "visible", errors))
    compare(errors, "visible Mermaid node label", expected, shown)
    compare(errors, "visible Mermaid subgraph label", clusters.values(), surface_labels(root, "cluster-label"))
    edge_labels = {}
    for group in elements(root, "edgeLabel"):
        for label in elements(group, "label"):
            edge_labels[label.get("data-id")] = " ".join(surface_labels(label))
    rendered_edges = []
    for path in elements(root, "flowchart-link"):
        if path.tag == SVG + "path":
            edge_id = path.get("data-id", "")
            # Mermaid adds iteration/layout suffixes to data-id; the source
            # endpoints (or explicit edge ID) stay the same across layouts.
            key = edge_id if edge_id in edges else re.sub(r"(?:_\d+){1,2}$", "", edge_id)
            rendered_edges.append((key, edge_labels.pop(edge_id, "")))
    compare(errors, "visible Mermaid link (source edge, label)",
            [(key, label) for key, labels in edges.items() for label in labels], rendered_edges)
    for edge_id, label in edge_labels.items():
        if label:
            errors.append(f"visible Mermaid edge label {label!r} has no link for {edge_id}")


VEGA_CHECKS = {
    "2-assets-by-class.vl.json": asset_marks,
    "2-prod-risk-by-domain.vl.json": risk_marks,
    "3-agility-scores.vl.json": agility_marks,
    "5-milestone-sequence.vl.json": sequence_marks,
    "5-milestone-finish.vl.json": milestone_marks,
    "5-person-hours.vl.json": effort_marks,
}


def chart_rows(source):
    spec = json.loads(source.read_text(encoding="utf-8"))
    url = spec["data"]["url"]
    if not isinstance(url, str) or not re.fullmatch(r"\.\./data/[A-Za-z0-9_-]+\.csv", url):
        raise ValueError("Vega-Lite source must name a local ../data/*.csv input")
    path = source.parent / url
    if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
        raise ValueError(f"Vega-Lite CSV is not a regular package file: {url}")
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream, strict=True))
    if not rows or any(None in row or None in row.values() for row in rows):
        raise ValueError(f"empty or malformed chart CSV: {url}")
    return rows


def check_chart(svg: Path, source: Path, schedule: list[dict]) -> list[str]:
    """Return evidence failures for one rendered chart; estimate checks are separate."""
    errors = []
    try:
        if source.is_symlink() or source.parent.is_symlink():
            raise ValueError("chart source and its directory must not be symlinks")
        root = ET.parse(svg).getroot()
        if root.tag != SVG + "svg":
            raise ValueError("expected an SVG document")
        if any(node.tag.rsplit("}", 1)[-1] == "foreignObject" for node in root.iter()):
            errors.append("contains an SVG foreignObject; diagram labels must render as native SVG text")
        painted_surface(root)
        if source.suffix == ".mmd":
            mermaid_marks(root, source, schedule, errors)
        elif check := VEGA_CHECKS.get(source.name):
            check(root, chart_rows(source), errors)
        else:
            raise ValueError(f"no chart evidence projection for {source.name}")
    except (ET.ParseError, OSError, ValueError, TypeError, KeyError, csv.Error) as exc:
        errors.append(f"cannot check evidence from {source.name}: {exc}")
    return [f"charts/{svg.name}: {error}" for error in errors]
