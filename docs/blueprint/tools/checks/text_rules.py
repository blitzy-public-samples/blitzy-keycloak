"""Check the blueprint's publication rules; wording checks are lexical, not editorial."""

import csv
import json
import re
import string
import xml.etree.ElementTree as ET
from bisect import bisect_right
from html import unescape
from os.path import normpath
from pathlib import Path
from urllib.parse import unquote, urlsplit

TITLE = "Publication text rules"
DOCUMENTS = (
    "2-business-rules-and-security.md", "3-target-design.md",
    "4-requirements-and-acceptance.md", "5-implementation-plan.md",
)
PLAN = DOCUMENTS[-1]
SCHEDULE = {
    "Codebase boundary and benchmark", "Without Blitzy roadmap (traditional GSI delivery)",
    "Blitzy transformation roadmap", "First project scope",
}
BASIS = "data/5-schedule-basis.csv"
ASSUMPTIONS = "data/5-schedule-assumptions.csv"
SCHEDULE_ART = {
    f"charts/{name}.{ext}"
    for name in ("5-milestone-sequence", "5-milestone-finish", "5-person-hours")
    for ext in ("vl.json", "svg")
}
PHASE_SVG = "charts/5-phase-sequence.svg"
PHASE_ART = {"charts/5-phase-sequence.mmd", PHASE_SVG}
DISCLAIMER = (
    "All schedule estimates in this document are planning estimates from stated assumptions, "
    "not benchmarked figures, and are not a delivery commitment."
)
NUM = r"(?:\d+(?:[,.]\d+)*|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
UNIT = (r"(?:person[- ](?:hours?|days?|weeks?)|hours?|hrs?|h|days?|weeks?|months?|years?|"
        r"seconds?|secs?|minutes?|mins?|milliseconds?|ms)")
QUANTITY = rf"{NUM}(?:\s*(?:-|to)\s*{NUM})?"
DURATION = rf"{QUANTITY}(?:\s+|-){UNIT}"
TIME = re.compile(
    rf"\b{DURATION}\b|\b(?:person[- ]hours?|elapsed (?:time|hours?)|productive hours?|"
    r"full[- ]time equivalents?|staffing (?:estimate|range)|schedule compression)\b", re.IGNORECASE
)
RETAINED = r"(?:(?:audit\s+)?logs?|records?|(?:personal\s+)?data|backups?)"
DEADLINE = r"(?:regulatory|statutory)\s+(?:(?:breach|incident|reporting|notification|filing|compliance)\s+)*deadline"
PERIOD = rf"(?:(?:{RETAINED}\s+)?retention\s+period|{DEADLINE})"
# An interval must modify the period or deadline itself, not the work done for it.
ALLOWED_TIME = re.compile(
    rf"\b(?:(?:{RETAINED}\s+retention|{PERIOD})\b\s*"
    rf"(?:(?::|=|\b(?:is(?: set to)?|of|lasts?|set to)\b)\s*(?:(?:in|within)\s+)?)?"
    rf"(?:(?:at least|at most|up to|no more than)\s+)?{DURATION}|"
    rf"{QUANTITY}-{UNIT}\s+{PERIOD}|"
    rf"retains?\s+{RETAINED}\s+for\s+{DURATION}|"
    rf"{RETAINED}\s+(?:(?:is|are)\s+)?(?:retained|kept)\s+for\s+{DURATION})\b",
    re.IGNORECASE,
)
MONEY = re.compile(
    r"\b(?:costs?|pricing|prices?|priced|budgets?|budgeted|dollars?|euros?|ROI|return on investment)\b|[$€£]\s*\d+",
    re.IGNORECASE,
)
SIZE_BUDGET = re.compile(r"\b(?:bytes?|bits?)[ -]+budget(?:s|ed)?\b", re.IGNORECASE)
RATE = re.compile(r"\brates?\b", re.IGNORECASE)
PRODUCTIVITY_RATE = re.compile(
    rf"\b(?:(?:productivity|throughput|velocity|per[- ]file|parallel streams?|productive hours?|role shares?)\s+rates?|"
    rf"rates?\s*(?::|=|\bof\b|\bis\b)\s*(?:{NUM}\s+)?"
    r"(?:(?:person[- ]hours?|elapsed hours?|productive hours?|hours?)\s+per\s+"
    r"(?:affected file|file|person|governance item)|(?:parallel|delivery) streams?))\b", re.IGNORECASE,
)
VEGA_REPLACEMENT = re.compile(
    r"""\breplace\(\s*[^,]+,\s*/((?:\\.|[^/\\\r\n])+)/[a-z]*,\s*(['"])((?:\$[1-9]\d?|\\[nr])+?)\2\s*\)"""
)
PROCESS = re.compile(
    r"\b(?:draft(?:s|ed)?|earlier versions?|Blueprint Program|ARC42|reference examples?|review feedback|"
    r"tool limits?|fallbacks used|run summary|validation blockers?|"
    r"(?:this|the) (?:blueprint generation|documentation run|validation run)|"
    r"(?:validation|package|whole.package) check results?|user prompt|(?:original|input) prompt|"
    r"roadmap attachment)\b", re.IGNORECASE
)
MISSING_INPUT = re.compile(
    r"\b(?:missing inputs?|benchmark(?:ing)? (?:was not run|(?:is|was) (?:absent|missing))|"
    r"(?:no|without a) (?:authorized )?benchmark (?:record|input|run) (?:was |is )?(?:supplied|provided|available))\b",
    re.IGNORECASE,
)
REASON = re.compile(r"\bto be verified\b\s*([:;(-]|because\b)\s*", re.IGNORECASE)
REASON_BOUNDARY = re.compile(r"""[|;!?()]|\.(?=\s|[)\]*_`"']|$)""")
BENCHMARK_AUXILIARY = r"(?:is|are|was|were|has|have|had|did)"
NOT_BENCHMARKED = re.compile(
    rf"\b(?:un-?benchmarked|(?:not(?:\s+yet)?|never|{BENCHMARK_AUXILIARY}n['\u2019]t)\s+"
    r"(?:(?:been|independently|formally|externally|actually)\s+)*"
    r"(?:(?:based on|derived from|backed by|supported by|validated against)\s+(?:an?\s+)?)?benchmark(?:s|ed|ing)?|"
    r"(?:no|without)\s+(?:an?\s+|any\s+)?benchmark(?:s|ing|ed figures| data|(?=\s*(?:[.,;:!?]|$)))|"
    rf"benchmark(?:ing)?\s+{BENCHMARK_AUXILIARY}(?:n['\u2019]t|(?:\s+been)?\s+(?:never|not))|"
    r"(?:not(?: intended as| considered)?|nor|no|does not constitute)\s+(?:a\s+)?delivery commitment)\b", re.IGNORECASE,
)
PLANNING = re.compile(r"\bplanning estimates?\b", re.IGNORECASE)
UNVERIFIED = re.compile(r"\bto be verified\b", re.IGNORECASE)
ESTIMATED = re.compile(r"\bESTIMATED\b")
ESTIMATE_NUMBER = re.compile(r"\bESTIMATED\s+[-+]?\d|\bplanning estimate\s*[:=]?\s*\d", re.IGNORECASE)
PHASE_FINISH = re.compile(
    r"\b(?:ESTIMATED\s+finish\s+of\s+M-\d{2}\s*,\s*elapsed\s+hours?\b|"
    r"finish of M-\d{2}, elapsed hours: without Blitzy to be verified; with Blitzy to be verified\b)",
    re.IGNORECASE,
)
VERSIONS = re.compile(r"\bv\d+(?:\.\d+)+(?![\w/-]|\.\d)|(?<![\w:-])v\d+\b(?![/-]|\.\d)", re.IGNORECASE)
ADDRESSES = re.compile(
    r"\[(?:[\w./+-]+\.[\w-]+|[\w./+-]+/[\w.-]+):[^\]\n]+\]|"
    r"(?:https?://|mailto:)[^\s<>)\]]+", re.IGNORECASE
)
REDACTED = "[REDACTED]"
REDACTION_PATTERN = rf"(?-i:{re.escape(REDACTED)})"
BARE_CREDENTIAL_VALUE = r"""[^\s"'<>|,;]"""
BARE_REDACTION = rf"{REDACTION_PATTERN}(?!{BARE_CREDENTIAL_VALUE})|`?{REDACTION_PATTERN}`+(?=$|[\s.,;:!?|)])"
SENSITIVE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)-----|\b(?:ssh-ed25519|ssh-rsa)\s+[A-Za-z0-9+/]{40,}|"
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b|"
    r"\bMII[A-Za-z0-9+/]{70,}={0,2}|"
    r"\b(?:password|(?:client|api)[_-]?secret|(?:access|refresh|bearer)[_-]?token|private[_-]?key)"
    rf"""["']?\s*[:=]\s*(?P<quote>["'])(?!{REDACTION_PATTERN}(?P=quote))[^\s"'<>]{{4,}}["']|"""
    r"\b(?:password|client[_-]?secret|access[_-]?token)\s*=\s*"
    rf"(?!{BARE_REDACTION}){BARE_CREDENTIAL_VALUE}{{4,}}",
    re.IGNORECASE,
)
LABEL_FIELDS = {"evidence_term", "status"}
EVIDENCE = {"measured", "inferred", "proposed", "unknown"}
EVIDENCE_SENTENCE = "**Evidence limits.**"
BASIS_REFERENCE = re.compile(r"(?<![\w.-])5-schedule-basis\.csv(?![\w-]|\.+[\w-])")
WORKED_EXAMPLES = dict(zip(DOCUMENTS, (
    "Worked example: Cluster certificates",
    "Representative component and proposed proof slice",
    "Representative component and proposed proof slice",
    "Proposed proof slice",
)))
SLICE = r"proof[-\s]+slice"
LOCAL_SLICE = rf"(?:{SLICE}|slice)"
PROPOSAL = re.compile(
    rf"\b(?:proposed\s+{LOCAL_SLICE}|{LOCAL_SLICE}(?:\s+status)?\s*"
    r"(?::|is\b|remains\b)\s*(?:(?:still|only|explicitly)\s+)*proposed|"
    rf"proposes?\s+(?:the\s+|a\s+|this\s+)?{LOCAL_SLICE})\b", re.IGNORECASE,
)
EXECUTED = r"(?:demonstrated|executed|ran|run|completed|implemented|built|validated|verified|tested|proved|passed)"
QUALIFIERS = r"(?:(?:already|successfully|previously|now|actually|fully|since|in fact)\s+)*"
EXECUTION_STATUS = rf"(?::\s*|(?:is|was|were)\s+|(?:has|had)\s+{QUALIFIERS}(?:been\s+)?)?{QUALIFIERS}"
NON_ASSERTION = re.compile(
    r"(?:\b(?:not(?!\s+(?:only|just)\b)|never|without|no(?:\s+one)?)\s+"
    rf"(?:(?:yet|a|an|the|any|such)\s+)*{QUALIFIERS}|"
    r"\b(?:no\s+(?:claim|evidence|record|confirmation|indication)|not\s+(?:true|claim))\s+"
    r"(?:that|of)\s+(?:(?:a|an|the|any)\s+)?|"
    r"\b(?:if|when|whether|once|before|after|until|unless|assuming)\b[^,:;.!?]*|"
    r"\b(?:must|shall|should|will|would|could|can|may|might)\s+(?:(?:have|be|only|also)\s+)*|"
    r"\b(?:requires?|aims? for|goal is)\s+(?:(?:a|the|an)\s+)?)$", re.IGNORECASE,
)
CLAUSE_BREAK = re.compile(r"(?<=[.!?;])\s+")


def _execution_claim(slice_name):
    activity = r"(?:demonstration|execution)"
    success = rf"(?:{EXECUTION_STATUS}(?:succeeded|passed)|(?:was|has\s+been)\s+{QUALIFIERS}successful)"
    return re.compile(
        rf"\b(?:{slice_name}\b(?:\s+status)?\s*{EXECUTION_STATUS}(?:{EXECUTED}|{activity}\s+{success})|"
        rf"{activity}\s+of\s+(?:(?:the|this|a)\s+)?(?:proposed\s+)?{slice_name}\s+{success}|"
        rf"{slice_name}\s+(?:is|was|remains)\s+(?:still\s+)?proposed\s*,?\s+(?:but|and)\s+"
        rf"(?:it\s+)?{EXECUTION_STATUS}{EXECUTED}|"
        rf"{EXECUTED}\s+(?:(?:successfully|already|the|this|a|proposed)\s+)*{slice_name}|"
        rf"(?:demonstrated|proved|verified)\s+that\s+(?:the\s+)?(?:proposed\s+)?{slice_name}\s+"
        r"(?:works|worked|passed|succeeded))\b", re.IGNORECASE,
    )


EXECUTION_CLAIM = _execution_claim(SLICE)
LOCAL_EXECUTION_CLAIM = _execution_claim(LOCAL_SLICE)


def _vega_replacement(match):
    # A replacement can refer only to groups the pattern actually captures.
    try:
        groups = re.compile(match[1]).groups
    except re.error:
        return match[0]
    replacement = re.sub(r"\$([1-9]\d?)", lambda ref: " " if int(ref[1]) <= groups else ref[0], match[3])
    start = match.start(3) - match.start()
    return match[0][:start] + replacement + match[0][start + len(match[3]):]


def _without_schedule_reasons(text):
    parts = []
    end = 0
    for reason in REASON.finditer(text):
        if reason.start() < end:
            continue
        start = reason.end()
        opening = reason.start(1) if reason[1] == "(" else start
        limit = len(text)
        if text[opening:opening + 1] == "(":
            limit = _balanced(text, opening, "(", ")")
            if limit is None:
                continue
            start = max(start, opening + 1)
        depth = 0
        for boundary in REASON_BOUNDARY.finditer(text, start, limit):
            if boundary[0] == "(":
                depth += 1
            elif boundary[0] == ")" and depth:
                depth -= 1
            else:
                limit = boundary.start()
                break
        parts.extend((text[end:start], " "))
        end = limit
    parts.append(text[end:])
    return "".join(parts)


def _scan(errors, name, number, text, section="", *, phase_embed=False, vega_expression=False):
    plan_schedule = name == PLAN and section in SCHEDULE
    schedule = plan_schedule or name in SCHEDULE_ART | {BASIS, ASSUMPTIONS}
    location = f"{name}:{number}"
    if SENSITIVE.search(text) or _inline_private_jwk(text):
        errors.append(f"{location}: {COPIED_VALUE}")
    if re.search(r"<!--|^\s*\[[^]]+\]:\s*#\s*(?:\(|[\"'])", text, re.MULTILINE):
        errors.append(f"{location}: HTML or Markdown comment")
    if "\u2013" in text or "\u2014" in text:
        errors.append(f"{location}: en or em dash")
    if name.endswith(".mmd") and re.search(r"^\s*(?:%%(?!\{)|#\s)", text):
        errors.append(f"{location}: Mermaid comment")

    visible = re.sub(r"\s+", " ", ADDRESSES.sub(" ", text))
    version_text = re.sub(r"\b[\w.@+-]+(?:/[\w.@+-]+)+|\b[\w+-]+\.v\d+\b", "", visible)
    version_text = version_text.replace("Keycloak Admin API v2 Tests", "").replace("http-client:v2", "")
    version_text = re.sub(r"\bV8\b", "", version_text)
    if VERSIONS.search(version_text):
        errors.append(f"{location}: leading v on a version")
    money_text = VEGA_REPLACEMENT.sub(_vega_replacement, visible) if vega_expression else visible
    rate_text = PRODUCTIVITY_RATE.sub(" ", visible) if schedule else visible
    if MONEY.search(SIZE_BUDGET.sub(" ", money_text)) or RATE.search(rate_text):
        errors.append(f"{location}: commercial wording or a non-productivity rate")
    if not schedule:
        time_text = PHASE_FINISH.sub(" ", visible) if name in PHASE_ART else visible
        if TIME.search(ALLOWED_TIME.sub(" ", time_text)) or ESTIMATE_NUMBER.search(time_text):
            errors.append(f"{location}: time or effort figure outside the schedule")
    if not (schedule or name in PHASE_ART or phase_embed):
        if ESTIMATED.search(visible) or PLANNING.search(visible) or UNVERIFIED.search(visible):
            errors.append(f"{location}: schedule estimate or unresolved value outside the schedule")
    internal_text = _without_schedule_reasons(visible) if plan_schedule else visible
    if PROCESS.search(visible) or MISSING_INPUT.search(internal_text):
        errors.append(f"{location}: internal run or draft wording")
    if NOT_BENCHMARKED.search(visible):
        errors.append(f"{location}: unapproved benchmark disclaimer")
    if not (plan_schedule or name in SCHEDULE_ART | {BASIS}):
        references = BASIS_REFERENCE.finditer(unquote(text) if "%" in text else text)
        if next(references, None) is not None:
            if not phase_embed:
                errors.append(f"{location}: schedule basis reference outside the schedule")
            elif next(references, None) is not None:
                errors.append(f"{location}: more than one schedule basis reference on the phase-sequence image line")


# Parse the Pandoc forms used by the blueprint without requiring Pandoc for this check.
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
ESCAPE = re.compile(r"\\([" + re.escape(string.punctuation) + r"])")
REFERENCE = re.compile(r"^ {0,3}\[((?:\\.|[^\]\\])+)\]:[ \t]*(.*)$")
CODE_TOKEN = re.compile(r"\\[^\n]|`+")


def _active_lines(lines):
    quote = re.compile(r"^ {0,3}> ?")
    item = re.compile(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])( +|$)")
    rule = re.compile(r" {0,3}(?:(?:- *){3,}|(?:\* *){3,})")
    containers = []  # None consumes a quote marker; list items consume their content indentation.
    fence = ""
    in_comment = False
    for line in lines:
        expanded = content = line.expandtabs(4)
        retained = 0
        for indent in containers:
            if indent is None:
                match = quote.match(content)
                if not match:
                    break
                content = content[match.end():]
            elif not content.strip() or content.startswith(" " * indent):
                content = content[indent:]
            else:
                break
            retained += 1
        if retained < len(containers):
            del containers[retained:]
            fence = ""
            in_comment = False
        if not (fence or in_comment):
            while True:
                if match := quote.match(content):
                    containers.append(None)
                    content = content[match.end():]
                elif (match := item.match(content)) and not rule.fullmatch(content):
                    padding = len(match[1])
                    indent = match.start(1) + (padding if 1 <= padding <= 4 else 1)
                    containers.append(indent)
                    content = content[indent:]
                else:
                    break
        marker = FENCE.fullmatch(content)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            yield None
        elif in_comment or (not content.startswith("    ") and content.lstrip().startswith("<!--")):
            in_comment = "-->" not in content
            yield None
        elif marker and (marker[1].startswith("~") or "`" not in marker[2]):
            fence = marker[1]
            yield None
        elif content.startswith("    "):
            yield None
        else:
            yield line if content == expanded else content


def _code_spans(text):
    pos = 0
    while token := CODE_TOKEN.search(text, pos):
        pos = token.end()
        if token[0].startswith("`"):
            if end := re.search(r"(?<!`)" + token[0] + r"(?!`)", text[pos:]):
                pos += end.end()
                yield token.start(), pos


def _mask_code(text):
    for start, end in list(_code_spans(text))[::-1]:
        text = text[:start] + re.sub(r"[^\n]", "\0", text[start:end]) + text[end:]
    return text


def _markdown_text(text):
    pieces = []
    pos = 0
    for start, end in _code_spans(text):
        pieces.extend((unescape(ESCAPE.sub(r"\1", text[pos:start])), text[start:end]))
        pos = end
    pieces.append(unescape(ESCAPE.sub(r"\1", text[pos:])))
    return "".join(pieces)


def _balanced(text, start, opening, closing):
    depth = 1
    for token in re.finditer(r"\\.|[" + re.escape(opening + closing) + "]", text[start + 1:], re.DOTALL):
        if token[0] == opening:
            depth += 1
        elif token[0] == closing:
            depth -= 1
            if not depth:
                return start + 1 + token.start()
    return None


def _destination(text, start):
    start += len(text[start:]) - len(text[start:].lstrip())
    if text[start:start + 1] == "<":
        if match := re.match(r"<((?:\\.|[^<>\\\n])+)>", text[start:]):
            return match[1], start + match.end()
        return None
    depth = 0
    end = start
    for token in re.finditer(r"\\.|.", text[start:], re.DOTALL):
        if token[0].isspace() or (token[0] == ")" and not depth):
            break
        depth += (token[0] == "(") - (token[0] == ")")
        end = start + token.end()
    if not depth and end > start:
        return text[start:end], end
    return None


def _inline_target(text, start):
    destination = _destination(text, start + 1)
    if destination is None:
        return None
    target, end = destination
    if match := re.match(r'''(?:\s+(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\((?:\\.|[^)\\])*\)))?\s*\)''',
                         text[end:]):
        return target, end + match.end()
    return None


def _reference_id(text):
    return " ".join(_markdown_text(text).split()).casefold()


def _references(active):
    references = {}
    definitions = set()
    for index, line in enumerate(active):
        if line is not None and (ref := REFERENCE.fullmatch(line)):
            value = ref[2] or (active[index + 1] if index + 1 < len(active) else None)
            if value and (target := _destination(value, 0)):
                references.setdefault(_reference_id(ref[1]), target[0])
                definitions.add(index)
                if not ref[2]:
                    definitions.add(index + 1)
    return references, definitions


def _images(active, references, definitions, root, name):
    directory = (root.absolute() / name).parent
    charts = Path(normpath(root.absolute() / "charts"))
    first = 0
    while first < len(active):
        last = first
        while last < len(active) and (active[last] or "").strip() and last not in definitions:
            last += 1
        lines = active[first:last]
        first_line, first = first, last + 1
        if not lines:
            continue
        text = "\n".join(lines)
        structural = _mask_code(text)
        breaks = [match.start() for match in re.finditer("\n", text)]
        link_targets = []
        for image in re.finditer(r"\\.|!\[|\[", structural):
            if (image[0] not in {"![", "["}
                    or any(start <= image.start() < end for start, end in link_targets)):
                continue
            label_end = _balanced(structural, image.end() - 1, "[", "]")
            if label_end is None:
                continue
            end = label_end + 1
            inline = False
            target = None
            if structural[end:end + 1] == "(":
                if destination := _inline_target(text, end):
                    target, end = destination
                    link_targets.append((label_end + 1, end))
                    inline = True
            elif image[0] == "![":
                label = text[image.end():label_end]
                suffix = re.match(r"[ \t]*(?:\n[ \t]*)?\[", structural[end:])
                if suffix:
                    opening = end + suffix.end() - 1
                    close = _balanced(structural, opening, "[", "]")
                    if close is None:
                        continue
                    label, end = text[opening + 1:close] or label, close + 1
                target = references.get(_reference_id(label))
            if image[0] != "![" or target is None:
                continue
            try:
                url = urlsplit(_markdown_text(target))
                path = unquote(url.path)
                if url.scheme or url.netloc or path.startswith("/") or Path(path).suffix != ".svg":
                    continue
                if not Path(normpath(directory / path)).is_relative_to(charts):
                    continue
            except ValueError:
                continue
            if attr := re.match(r"\{[^{}\n]*\}", structural[end:]):
                end += attr.end()
            start_line = bisect_right(breaks, image.start())
            end_line = bisect_right(breaks, end - 1)
            offset = breaks[start_line - 1] + 1 if start_line else 0
            standalone_phase = (inline and target == PHASE_SVG and start_line == end_line
                                and not lines[start_line][:image.start() - offset].strip()
                                and not lines[start_line][end - offset:].strip())
            yield first_line + start_line, first_line + end_line, standalone_phase


def _table_cells(line):
    if not line or HEADING.fullmatch(line):
        return []
    line = line.strip()
    pipes = [token.start() for token in re.finditer(r"\\.|\|", _mask_code(line)) if token[0] == "|"]
    if not pipes:
        return []
    bounds = [-1, *pipes, len(line)]
    cells = [line[left + 1:right].strip() for left, right in zip(bounds, bounds[1:])]
    return cells[int(pipes[0] == 0):len(cells) - int(pipes[-1] == len(line) - 1)]


def _tables(active):
    tables = {}
    index = 0
    cells = [_table_cells(line) for line in active]
    while index + 1 < len(cells):
        header, divider = cells[index:index + 2]
        if (header and len(header) == len(divider)
                and all(re.fullmatch(r":?-+:?", cell) for cell in divider)):
            end = index + 2
            while end < len(cells) and cells[end]:
                end += 1
            tables[index] = cells[index + 2:end]
            index = end
        else:
            index += 1
    return tables


def _proof_example(active, headings, name, errors):
    blocks = [index for index, match in headings.items()
              if match[1] == "###" and match[2] == WORKED_EXAMPLES[name]]
    if len(blocks) != 1:
        errors.append(f"{name}: expected one canonical proof-slice worked example, found {len(blocks)}")
    local = {}
    for start in blocks:
        end = next((index for index, match in headings.items()
                    if index > start and len(match[1]) <= 3), len(active))
        local.update((index, start) for index in range(start + 1, end))
    proposed = set()
    index = 0
    while index < len(active):
        start = index
        block = local.get(index)
        while (index < len(active) and (active[index] or "").strip()
               and not HEADING.fullmatch(active[index]) and local.get(index) == block):
            index += 1
        if start == index:
            index += 1
            continue
        prose = "\n".join(active[start:index])
        prose = _markdown_text(_mask_code(prose)).replace("\0", " ")
        prose = re.sub(r"[*_]", "", ADDRESSES.sub(" ", prose))
        claim = LOCAL_EXECUTION_CLAIM if block is not None else EXECUTION_CLAIM
        offset = 0
        for text in CLAUSE_BREAK.split(prose):
            # Keep the sentence location even when status or a claim wraps onto several lines.
            at = prose.find(text, offset)
            offset = at + len(text)
            if block is not None and any(not NON_ASSERTION.search(text[:match.start()])
                                         for match in PROPOSAL.finditer(text)):
                proposed.add(block)
            if any(not NON_ASSERTION.search(text[:match.start()]) for match in claim.finditer(text)):
                number = start + prose.count("\n", 0, at) + 1
                errors.append(f"{name}:{number}: proof-slice execution claim conflicts with proposed status; editorial review required")
    for start in blocks:
        if start not in proposed:
            errors.append(f"{name}:{start + 1}: worked example body must expressly describe the proof slice as proposed")


def _markdown(root, name, errors):
    lines = (root / name).read_text(encoding="utf-8").splitlines()
    active = list(_active_lines(lines))
    headings = {index: heading for index, line in enumerate(active)
                if line == lines[index] and (heading := HEADING.fullmatch(line))}
    references, definitions = _references(active)
    tables = _tables(active)
    phase_embeds = set()

    def next_block(index):
        while index < len(lines) and (not lines[index].strip() or index in definitions
                                      or (active[index] is not None and not active[index].strip())):
            index += 1
        return index

    for start, end, phase_embed in _images(active, references, definitions, root, name):
        if name == PLAN and phase_embed and lines[start] == active[start]:
            phase_embeds.add(start)
        following = next_block(end + 1)
        heading = HEADING.fullmatch(active[following] or "") if following < len(lines) else None
        if heading and heading[1] in {"###", "####"}:
            following = next_block(following + 1)
        if not any(any(row) for row in tables.get(following, ())):
            errors.append(f"{name}:{start + 1}: chart does not have an adjacent nonempty data table")
    for start, rows in tables.items():
        if len(rows) > 50:
            errors.append(f"{name}:{start + 1}: table exceeds 50 data rows")

    section = ""
    evidence_count = 0
    for index, line in enumerate(lines):
        content = active[index]
        heading = headings.get(index)
        if heading and heading[1] == "##":
            section = heading[2]
        number = index + 1
        evidence = _mask_code(content or "").count(EVIDENCE_SENTENCE)
        if evidence:
            evidence_count += evidence
            if (section != "Executive summary" or not line.startswith(EVIDENCE_SENTENCE + " ")
                    or not line.rstrip().endswith(".")):
                errors.append(f"{name}:{number}: Evidence limits must start a sentence in the executive summary")
        sequencing = name == PLAN and section == "Implementation sequencing"
        if sequencing and content == line == DISCLAIMER:
            following = index + 1
            if following < len(lines) and not lines[following].strip():
                following += 1
            if following in phase_embeds:
                continue  # Count and order of disclosures are owned by estimates.py.
        _scan(errors, name, number, _markdown_text(line) if content is not None else line, section,
              phase_embed=sequencing and index in phase_embeds)
    if evidence_count != 1:
        errors.append(f"{name}: executive summary: expected one Evidence limits sentence, found {evidence_count}")
    _proof_example(active, headings, name, errors)


CREDENTIAL_NAMES = {
    "password", "passwd", "passphrase", "clientsecret", "apisecret", "apikey", "accesstoken",
    "refreshtoken", "bearertoken", "token", "privatekey", "secretkey",
}
CREDENTIAL_METADATA = {"status", "location", "algorithm"}
CREDENTIAL_VALUE_FIELDS = ("value", "content")
JWK_PRIVATE_FIELDS = {"d", "k", "p", "q", "dp", "dq", "qi", "oth"}
COPIED_VALUE = "possible copied key, certificate or credential material"


def _credential_name(key):
    return isinstance(key, str) and re.sub(r"[\s_-]", "", key).casefold() in CREDENTIAL_NAMES


def _credential_value(value, *, allow_metadata=False):
    if isinstance(value, str):
        return bool(value) and value.strip() != REDACTED
    if allow_metadata and isinstance(value, dict):
        # Only a credential-named object may describe a credential rather than carry it.
        for field, item in value.items():
            if field in CREDENTIAL_METADATA and (item is None or isinstance(item, str)):
                continue
            if field in CREDENTIAL_VALUE_FIELDS and not _credential_value(item):
                continue
            return True
        return False
    return value not in (None, [], {})


def _private_jwk(fields):
    return bool(fields.get("kty") and any(_credential_value(fields.get(key)) for key in JWK_PRIVATE_FIELDS))


def _inline_private_jwk(text):
    if '"kty"' not in text:
        return False
    decoder = json.JSONDecoder()
    for start in re.finditer(r'\{\s*"', text):
        try:
            fields, _ = decoder.raw_decode(text, start.start())
        except (ValueError, RecursionError):
            continue
        if _private_jwk(fields):
            return True
    return False


def _check_object(fields, name, location, errors):
    if (any(_credential_name(key) and _credential_value(value, allow_metadata=True)
            for key, value in fields.items())
            or (_credential_name(fields.get("name"))
                and any(_credential_value(fields.get(key)) for key in CREDENTIAL_VALUE_FIELDS))
            or _private_jwk(fields)):
        errors.append(f"{name}:{location}: {COPIED_VALUE}")


def _csv(file, name, errors):
    with file.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        for field in header:
            _scan(errors, name, reader.line_num, field)
        labels = [(index, field) for index, field in enumerate(header) if field in LABEL_FIELDS]
        for row in reader:
            if not row:
                continue
            _check_object(dict(zip(header, row)), name, reader.line_num, errors)
            for field in row:
                _scan(errors, name, reader.line_num, field)
            for index, field in labels:
                value = row[index].strip() if index < len(row) else ""
                if value.lower() not in EVIDENCE and not (value == "ESTIMATED" and name in {BASIS, ASSUMPTIONS}):
                    errors.append(f"{name}:{reader.line_num}: unsupported {field} evidence term")


def _unique_keys(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON object key")
    return fields


def _json(file, name, errors):
    with file.open(encoding="utf-8") as stream:
        document = json.load(stream, object_pairs_hook=_unique_keys)
    vega = name.endswith(".vl.json")
    pending = [(None, document)]
    index = 0
    while pending:
        key, value = pending.pop()
        index += 1
        location = f"JSON field {index}"
        if key is not None:
            _scan(errors, name, location, key)
        if isinstance(value, dict):
            _check_object(value, name, location, errors)
            pending.extend(reversed(value.items()))
        elif isinstance(value, list):
            pending.extend((None, item) for item in reversed(value))
        elif isinstance(value, str):
            _scan(errors, name, location, value,
                  vega_expression=vega and key in {"calculate", "expr", "labelExpr"})


def _local_name(tag):
    return tag.rsplit("}", 1)[-1]


def _svg_text(node):
    if node.text:
        yield node.text
    for child in node:
        if _local_name(child.tag) == "tspan" and {"x", "y", "dy"} & child.attrib.keys():
            yield " "  # Positioned spans are separate lines, not concatenated words.
        yield from _svg_text(child)
        if child.tail:
            yield child.tail


def _svg(file, name, errors):
    parser = ET.iterparse(file, events=("comment", "end"))
    for event, node in parser:
        if event == "comment":
            errors.append(f"{name}: XML comment")
            _scan(errors, name, "comment", node.text or "")
    text_elements = {"text", "title", "desc", "metadata", "tspan", "textPath"}
    pending = [(parser.root, False)]
    index = 0
    while pending:
        node, in_text = pending.pop()
        index += 1
        location = f"element {index}"
        owns_text = _local_name(node.tag) in text_elements
        if not in_text:
            text = "".join(_svg_text(node)) if owns_text else node.text or ""
            if text.strip():
                _scan(errors, name, location, text)
        if not in_text and node.tail and node.tail.strip():
            _scan(errors, name, location, node.tail)
        attributes = [(_local_name(key), value) for key, value in node.attrib.items()]
        _check_object(dict(attributes), name, location, errors)
        for key, value in attributes:
            _scan(errors, name, location, key)
            _scan(errors, name, location, value)
        pending.extend((child, in_text or owns_text) for child in reversed(node))


def run(root: Path) -> list[str]:
    errors = []
    for name in DOCUMENTS:
        try:
            _markdown(root, name, errors)
        except (OSError, UnicodeError) as exc:
            errors.append(f"{name}: cannot read text: {exc}")
    files = [*(root / "data").glob("*"), *(root / "charts").glob("*")]
    for file in sorted(files):
        name = file.relative_to(root).as_posix()
        try:
            if file.suffix == ".svg":
                _svg(file, name, errors)
            elif file.suffix == ".csv":
                _csv(file, name, errors)
            elif file.suffix == ".json":
                _json(file, name, errors)
            elif file.suffix == ".mmd":
                for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
                    _scan(errors, name, number, unescape(line))
        except (OSError, ValueError, csv.Error, ET.ParseError, RecursionError) as exc:
            errors.append(f"{name}: cannot check text: {exc}")
    return list(dict.fromkeys(errors))
