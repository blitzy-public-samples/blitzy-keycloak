"""Lay out the phase flowchart without changing Mermaid's native labels."""

import math
import re
from collections import defaultdict
from itertools import pairwise
from xml.etree import ElementTree as ET

SVG = "{http://www.w3.org/2000/svg}"
STEM = "5-phase-sequence"
ORDER = ("P1", "P2", "P3", "P41", "P42", "P43", "P44", "P45", "P5", "P6", "Review")
KEYS = ("SolidKey", "DottedKey", "PairKey")
# From the cards outward. Non-overlapping routes can reuse a track. The two
# 15-pair routes enter PH-5 on opposite sides, away from the program-order port.
TRACKS = {
    -1: ((("P2", "P41"), ("P43", "P5")), (("P43", "P6"),), (("P42", "P5"),), (("P42", "P6"),)),
    1: ((("P44", "P5"),), (("P41", "P44"),), (("P41", "P5"),), (("P3", "P5"),)),
}
HEADING = re.compile(r"^PH-[\d.]+ .+? · (M-\d{2})\b")
FINISH = re.compile(r"(?:(?P<status>ESTIMATED) )?finish of (?P<mid>M-\d{2}), elapsed hours: ")
UNAVAILABLE = "to be verified"
PORT_SPACING = 19
BRIDGE_RADIUS = 3
ARROW_TIP = 3.2  # Mermaid's 8 px marker extends 4 viewBox units beyond refX.


def finish_row_start(rows):
    """Find the finish role at a row boundary, even if its heading wraps."""
    label = " ".join(rows)
    offset = 0
    for index, row in enumerate(rows):
        if FINISH.match(label, offset):
            return index
        offset += len(row) + 1
    return None


def by_class(tree, name):
    return [node for node in tree.iter() if name in node.get("class", "").split()]


def only_element(tree, name):
    matches = by_class(tree, name)
    if len(matches) != 1:
        raise ValueError(f"{STEM}: expected a single Mermaid {name} in {tree.get('id', tree.tag)}")
    return matches[0]


def dimension(rect, name):
    value = float(rect.get(name, "0"))
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{STEM}: invalid Mermaid label {name}: {value}")
    return value


def position(node, x, y):
    node.set("transform", f"translate({x:g}, {y:g})")


def checked_index(elements, key, expected):
    nodes = {key(element): element for element in elements}
    if nodes.keys() != set(expected) or len(nodes) != len(elements):
        raise ValueError(f"{STEM}: Mermaid phase nodes or dependency routes do not match the layout")
    return nodes


def ink_length(text):
    return sum(not char.isspace() for char in text)


def finish_style_mask(heading, labels, estimated):
    """Return the estimate role of each non-whitespace character, ignoring Mermaid line wraps."""
    without, assisted = labels
    return ((any(estimated),) * ink_length(heading) +
            (estimated[0],) * ink_length(without + ";") + (estimated[1],) * ink_length(assisted))


def finish_runs(node):
    rows = by_class(node, "row")
    labels = [" ".join("".join(row.itertext()).split()) for row in rows]
    start = finish_row_start(labels)
    heading = HEADING.match(" ".join(labels[:start]))
    label = " ".join(labels[start:])
    finish = FINISH.match(label) if start is not None else None
    if not (heading and finish and heading[1] == finish["mid"]):
        raise ValueError(f"{STEM}: missing keyed milestone finish in {node.get('id')}")
    approaches = label[finish.end():].split("; ")
    if len(approaches) != 2 or any(not part for part in approaches):
        raise ValueError(f"{STEM}: expected one finish per approach in {node.get('id')}")
    estimated = [bool(finish["status"]) and not part.endswith(f" {UNAVAILABLE}") for part in approaches]
    mask = finish_style_mask(finish[0], approaches, estimated)
    offset = 0
    for row in rows[start:]:
        for run in by_class(row, "text-inner-tspan"):
            end = offset + ink_length("".join(run.itertext()))
            roles = set(mask[offset:end])
            if roles == {True}:
                run.set("class", f"{run.get('class')} phase-finish")
            elif len(roles) > 1:
                raise ValueError(f"{STEM}: Mermaid text span crosses an estimate boundary in {node.get('id')}")
            offset = end
    if offset != len(mask):
        raise ValueError(f"{STEM}: Mermaid text spans do not cover the milestone finish in {node.get('id')}")


def track_paths(layer, edges, tracks, ports, sides):
    """Draw orthogonal tracks and bridge a horizontal arm over any vertical track it crosses."""
    bridges = defaultdict(list)

    def distance(edge):
        side, x = tracks[edge]
        return abs(x - sides[side])

    for edge, (side, _) in tracks.items():
        for other, (other_side, other_x) in tracks.items():
            if side == other_side and distance(other) < distance(edge):
                for y in ports[edge]:
                    if ports[other][0] < y < ports[other][1]:
                        bridges[edge, y].append(other_x)

    def arm(edge, y, start, end):
        sign = 1 if start < end else -1
        return "".join(f" H{x - sign * BRIDGE_RADIUS:g} Q{x:g},{y - 2 * BRIDGE_RADIUS:g} "
                       f"{x + sign * BRIDGE_RADIUS:g},{y:g}"
                       for x in sorted(bridges[edge, y], reverse=sign < 0)) + f" H{end:g}"

    # Paint from inner to outer tracks. A white knockout behind the bridge
    # leaves each path continuous, so print renderers paint only its final arrow.
    for edge in sorted(tracks, key=distance):
        side, x = tracks[edge]
        start, end = ports[edge]
        boundary = sides[side]
        for y in (start, end):
            for crossed in bridges[edge, y]:
                ET.SubElement(layer, SVG + "rect", {"class": "route-bridge-clearance", "aria-hidden": "true",
                                                    "x": f"{crossed - 1.5:g}", "y": f"{y - BRIDGE_RADIUS - 1:g}",
                                                    "width": "3", "height": f"{2 * BRIDGE_RADIUS + 2:g}",
                                                    "fill": "white"})
        path = f"M{boundary:g},{start:g}" + arm(edge, start, boundary, x)
        path += f" V {end:g}" + arm(edge, end, x, boundary + side * ARROW_TIP)
        element = edges[edge]
        element.set("d", path)
        layer.remove(element)
        layer.append(element)


def layout_phase_sequence(tree):
    """Keep phase text at native scale and control ports independently of Dagre's ranks."""
    root = tree.getroot()
    nodes = checked_index(by_class(root, "node"),
                          lambda node: node.get("id", "").rpartition("-")[0].rpartition("-")[2],
                          (*ORDER, *KEYS, "Estimate"))
    solid = tuple(pairwise(ORDER))
    track_numbers = {edge: (side, slot) for side, lanes in TRACKS.items()
                     for slot, lane in enumerate(lanes) for edge in lane}
    dotted = tuple(track_numbers)
    edges = checked_index(by_class(root, "flowchart-link"),
                          lambda path: tuple(path.get("data-id", "").split("_")[1:-1]), (*solid, *dotted))
    label_groups = checked_index(by_class(root, "edgeLabel"), lambda group: only_element(group, "label").get("data-id"),
                                 (edge.get("data-id") for edge in edges.values()))
    rects = {name: only_element(node, "label-container") for name, node in nodes.items()}
    widths = {name: dimension(rect, "width") for name, rect in rects.items()}
    heights = {name: dimension(rect, "height") for name, rect in rects.items()}
    for name in ORDER[:-1]:
        finish_runs(nodes[name])

    # Reserve an unobstructed label gutter before the first bypass track.
    label_width = max(dimension(only_element(label_groups[edges[edge].get("data-id")], "background"), "width")
                      for edge in dotted)
    gutter, step, margin = math.ceil(label_width) + 9, 6, 5
    outer = gutter + step * max(slot for _, slot in track_numbers.values())
    card = max(widths[name] for name in ORDER)
    left = outer + margin
    center = left + card / 2
    sides = {-1: left, 1: left + card}
    tracks = {edge: (side, sides[side] + side * (gutter + step * slot))
              for edge, (side, slot) in track_numbers.items()}

    # Stack the dependency keys and put the estimate beside the short solid key,
    # not beyond the longest key. Size each row from its actual labels.
    y = margin
    key_centers = {}
    key_left = margin + 34
    legend_x = key_left + widths["SolidKey"] + 10
    for index, name in enumerate(KEYS):
        if index:
            y += 2  # Keep adjacent key strokes from painting over each other.
        row_height = max(heights[name], heights["Estimate"]) if name == "SolidKey" else heights[name]
        key_centers[name] = y + row_height / 2
        position(nodes[name], key_left + widths[name] / 2, key_centers[name])
        y += row_height
    position(nodes["Estimate"], legend_x + widths["Estimate"] / 2, key_centers["SolidKey"])
    marker = edges[solid[0]].get("marker-end")
    if not marker or any(path.get("marker-end") != marker for path in edges.values()):
        raise ValueError(f"{STEM}: expected a Mermaid arrow marker on each route")
    key = ET.SubElement(root, SVG + "g", {"aria-hidden": "true"})
    for name, style in (("SolidKey", "solid-key"), ("DottedKey", "dotted-key")):
        mid = key_centers[name]
        ET.SubElement(key, SVG + "path", {"class": style, "d": f"M{margin},{mid:g} h25",
                                         "marker-end": marker, "fill": "none", "stroke": "#666"})

    order_labels = {edge: label_groups[edges[edge].get("data-id")] for edge in solid}
    order_label_bounds = {edge: by_class(label, "background") for edge, label in order_labels.items()}
    ports = defaultdict(dict)
    top, bottom = {}, {}
    y += 6
    for name, following in pairwise((*ORDER, None)):
        rects[name].set("width", f"{card:g}")
        rects[name].set("x", f"{-card / 2:g}")
        top[name], bottom[name] = y, y + heights[name]
        mid = (top[name] + bottom[name]) / 2
        position(nodes[name], center, mid)
        for side in sides:
            incoming = sorted((edge for edge in dotted if edge[1] == name and tracks[edge][0] == side),
                              key=lambda edge: track_numbers[edge][1])
            outgoing = sorted((edge for edge in dotted if edge[0] == name and tracks[edge][0] == side),
                              key=lambda edge: -track_numbers[edge][1])
            for index, edge in enumerate(incoming + outgoing):
                port = mid + (index - (len(incoming) + len(outgoing) - 1) / 2) * PORT_SPACING
                if not top[name] + 5 < port < bottom[name] - 5:
                    raise ValueError(f"{STEM}: insufficient room for distinct dependency ports at {name}")
                ports[edge][name] = port
        text_bg = order_label_bounds.get((name, following))
        y = bottom[name] + (dimension(text_bg[0], "height") + 6 if text_bg else 12)

    for edge in solid:
        start, end = edge
        path = edges[edge]
        path.set("d", f"M{center:g},{bottom[start]:g} V {top[end] - ARROW_TIP:g}")
        if text_bg := order_label_bounds[edge]:
            width = dimension(text_bg[0], "width")
            position(order_labels[edge], center + width / 2 + 7, (bottom[start] + top[end]) / 2)

    track_paths(only_element(root, "edgePaths"), edges, tracks,
                {edge: (ports[edge][edge[0]], ports[edge][edge[1]]) for edge in dotted}, sides)
    for edge in dotted:
        side, _ = tracks[edge]
        label = label_groups[edges[edge].get("data-id")]
        # Bias the label toward the bypass tracks, clear of adjacent arrowheads.
        position(label, sides[side] + side * (gutter / 2 + 3.5), ports[edge][edge[0]] - 9)
    for path in edges.values():
        path.attrib.pop("data-points", None)

    legend_right = max(key_left + max(widths[name] for name in KEYS), legend_x + widths["Estimate"])
    width = math.ceil(max(2 * left + card, legend_right + margin))
    height = math.ceil(bottom["Review"] + margin)
    root.attrib.update(width=str(width), height=str(height), viewBox=f"0 0 {width} {height}",
                       style="background-color: white;")
