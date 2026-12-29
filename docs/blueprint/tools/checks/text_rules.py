"""Check the blueprint's publication rules; wording checks are lexical, not editorial."""

import csv
import re
import xml.etree.ElementTree as ET
from pathlib import Path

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
PHASE_ART = {"charts/5-phase-sequence.mmd", "charts/5-phase-sequence.svg"}
NUM = r"(?:\d+(?:[,.]\d+)*|one|two|three|four|five|six|seven|eight|nine|ten|twelve)"
UNIT = r"(?:person[- ](?:hours?|days?|weeks?)|hours?|hrs?|days?|weeks?|months?|years?|seconds?|secs?|minutes?|mins?|milliseconds?|ms)"
TIME = re.compile(
    rf"\b{NUM}(?:\s*(?:-|to)\s*{NUM})?(?:\s+|-)({UNIT})\b|"
    rf"\b(?:person[- ]hours?|elapsed (?:time|hours?)|productive hours?|"
    rf"full[- ]time equivalents?|staffing (?:estimate|range)|schedule compression)\b", re.IGNORECASE
)
RETENTION = re.compile(r"\b(?:(?:data|records?|logs?) retention|retention period|regulatory deadline|statutory deadline)\b", re.IGNORECASE)
MONEY = re.compile(r"\b(?:costs?|pricing|prices?|priced|budgets?|budgeted|dollars?|euros?|ROI|return on investment)\b|[$€£]\s*\d+", re.IGNORECASE)
RATE = re.compile(r"\brates?\b", re.IGNORECASE)
PRODUCTIVITY = re.compile(
    r"\b(?:productivity|throughput|velocity|files? per|hours? per|per affected file|per file|"
    r"productive hours?|(?:parallel|delivery) streams?|role shares?|share of effort|hours per governance item)\b", re.IGNORECASE
)
PROCESS = re.compile(
    r"\b(?:draft(?:s|ed)?|earlier versions?|Blueprint Program|ARC42|reference examples?|review feedback|"
    r"tool limits?|fallbacks used|run summary|validation blockers?|"
    r"(?:this|the) (?:blueprint generation|documentation run|validation run)|"
    r"(?:validation|package|whole.package) check results?|user prompt|(?:original|input) prompt|"
    r"roadmap attachment|not benchmarked)\b", re.IGNORECASE
)
MISSING_INPUT = re.compile(
    r"\b(?:missing inputs?|benchmark(?:ing)? (?:was not run|(?:is|was) (?:absent|missing))|"
    r"(?:no|without a) (?:authorized )?benchmark (?:record|input|run) (?:was |is )?(?:supplied|provided|available))\b",
    re.IGNORECASE,
)
REASON = re.compile(r"\bto be verified\s*(?:[:;-]|\(|because\b)\s*\S", re.IGNORECASE)
NOT_BENCHMARKED = re.compile(r"\bnot (?:benchmarked(?: figures)?|(?:based on |derived from )?(?:a )?benchmarks?(?:ed figures)?)\b", re.IGNORECASE)
PLANNING = re.compile(r"\bplanning estimates?\b", re.IGNORECASE)
UNVERIFIED = re.compile(r"\bto be verified\b", re.IGNORECASE)
ESTIMATED = re.compile(r"\bESTIMATED\b")
ESTIMATE_NUMBER = re.compile(r"\bESTIMATED\s+[-+]?\d|\bplanning estimate\s*[:=]?\s*\d", re.IGNORECASE)
PHASE_FINISH = re.compile(r"\b(?:finish(?:es)?|M-\d{2}\b[^|]*\b(?:with|without) Blitzy)\b", re.IGNORECASE)
NON_FINISH = re.compile(r"\b(?:effort|person[- ]hours?|staffing|duration|work lasts)\b", re.IGNORECASE)
VERSIONS = re.compile(r"\bv\d+(?:\.\d+)+(?![\w/-]|\.\d)|(?<![\w:-])v\d+\b(?![/-]|\.\d)", re.IGNORECASE)
ADDRESSES = re.compile(
    r"\[(?:[\w./+-]+\.[\w-]+|[\w./+-]+/[\w.-]+):[^\]\n]+\]|"
    r"(?:https?://|mailto:)[^\s<>)\]]+", re.IGNORECASE
)
SENSITIVE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*(?:PRIVATE KEY|CERTIFICATE)-----|\b(?:ssh-ed25519|ssh-rsa)\s+[A-Za-z0-9+/]{40,}|"
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b|"
    r"\bMII[A-Za-z0-9+/]{70,}={0,2}|"
    r"\b(?:password|(?:client|api)[_-]?secret|(?:access|refresh|bearer)[_-]?token|private[_-]?key)"
    r"[\"']?\s*[:=]\s*[\"'][^\s\"'<>]{4,}[\"']|"
    r"\b(?:password|client[_-]?secret|access[_-]?token)\s*=\s*[^\s\"'<>|,;]{4,}", re.IGNORECASE
)
LABEL_FIELDS = {"evidence_term", "status"}
EVIDENCE = {"measured", "inferred", "proposed", "unknown"}
TABLE_LINE = re.compile(r"^\s*\|.*\|\s*$")
TABLE_DIVIDER = re.compile(r"^\s*\|(?:\s*:?-+:?\s*\|)+\s*$")
FIGURE = re.compile(r"!\[[^]]*\]\(<?(?:\./)?charts/[^)\s>]+\.svg>?")
EVIDENCE_SENTENCE = "**Evidence limits.**"


def allowed_estimates(name, section):
    return (name == PLAN and section in SCHEDULE
            or name in SCHEDULE_ART | PHASE_ART | {BASIS, ASSUMPTIONS})


def _scan(errors, name, number, text, section="", nearby=""):
    allowed = allowed_estimates(name, section)
    schedule = allowed and name not in PHASE_ART
    location = f"{name}:{number}"
    if SENSITIVE.search(text) or re.search(r'"kty"\s*:.{0,2000}"[dk]"\s*:\s*"[\w+/=-]{12,}"', text):
        errors.append(f"{location}: possible copied key, certificate or credential material")
    if re.search(r"<!--|^\s*\[[^]]+\]:\s*#\s*(?:\(|[\"'])", text):
        errors.append(f"{location}: HTML or Markdown comment")
    if "\u2013" in text or "\u2014" in text:
        errors.append(f"{location}: en or em dash")
    if name.endswith(".mmd") and re.search(r"^\s*(?:%%(?!\{)|#\s)", text):
        errors.append(f"{location}: Mermaid comment")

    visible = ADDRESSES.sub(" ", text)
    version_text = re.sub(r"\b[\w.@+-]+(?:/[\w.@+-]+)+|\b[\w+-]+\.v\d+\b", "", visible)
    version_text = version_text.replace("Keycloak Admin API v2 Tests", "").replace("http-client:v2", "")
    version_text = re.sub(r"\bV8\b", "", version_text)
    if VERSIONS.search(version_text):
        errors.append(f"{location}: leading v on a version")
    # A numbered replacement in a Vega expression is a capture reference, not a price.
    vega_replace = name.endswith(".vl.json") and re.search(r'"(?:calculate|expr|labelExpr)"\s*:', text)
    # Keep the policy context local to the sentence or table cell containing the match.
    for cell in re.split(r"(?<!\\)\||;\s+|(?<=[.!?])\s+(?=[A-Z])", visible):
        money_text = re.sub(r"\$[1-9](?=\\+[nr]|')", "", cell) if vega_replace else cell
        money_text = re.sub(r"\b(?:bytes?|bits?) budgeted\b", "", money_text, flags=re.IGNORECASE)
        if MONEY.search(money_text) or (RATE.search(cell) and not PRODUCTIVITY.search(cell)):
            errors.append(f"{location}: commercial wording or a non-productivity rate")
        if not schedule and (TIME.search(cell) or ESTIMATE_NUMBER.search(cell)):
            phase_finish = (name in PHASE_ART and PHASE_FINISH.search(cell) and not NON_FINISH.search(cell)
                            and (ESTIMATED.search(cell) or ESTIMATED.search(nearby) or PLANNING.search(nearby)))
            if not phase_finish and not (RETENTION.search(cell) and not ESTIMATE_NUMBER.search(cell)):
                errors.append(f"{location}: time or effort figure outside the schedule")
        if not allowed and (ESTIMATED.search(cell) or PLANNING.search(cell) or UNVERIFIED.search(cell)):
            errors.append(f"{location}: schedule estimate or unresolved value outside the schedule")
        local_reason = REASON.search(cell) if schedule and name == PLAN else None
        if PROCESS.search(cell) or MISSING_INPUT.search(cell[:local_reason.start()] if local_reason else cell):
            errors.append(f"{location}: internal run or draft wording")
    if not schedule and BASIS in text:
        errors.append(f"{location}: schedule basis reference outside the schedule")


def _markdown(root, name, errors):
    lines = (root / name).read_text(encoding="utf-8").splitlines()
    section = ""
    table_start, count = None, 0
    evidence_lines = []
    statement_lines = []
    first_estimate = None
    for number, line in enumerate(lines, 1):
        if heading := re.match(r"^##\s+(.+?)\s*$", line):
            section = heading[1]
        if EVIDENCE_SENTENCE in line:
            evidence_lines.extend([number] * line.count(EVIDENCE_SENTENCE))
            if section != "Executive summary" or not line.startswith(EVIDENCE_SENTENCE + " ") or not line.rstrip().endswith("."):
                errors.append(f"{name}:{number}: Evidence limits must start a sentence in the executive summary")
        # The complete disclaimer is the only exception to the benchmark wording prohibition.
        if NOT_BENCHMARKED.search(line):
            if (name == PLAN and section in SCHEDULE and PLANNING.search(line)
                    and re.search(r"\b(?:from|based on|derived from) (?:the )?stated assumptions\b", line, re.IGNORECASE)
                    and re.search(r"\b(?:not|nor|or) (?:a )?delivery commitment\b", line, re.IGNORECASE)):
                statement_lines.append(number)
                line = NOT_BENCHMARKED.sub("", line)
            else:
                errors.append(f"{name}:{number}: unapproved benchmark disclaimer")
        if ESTIMATE_NUMBER.search(line) and first_estimate is None:
            first_estimate = number
        _scan(errors, name, number, line, section)
        if TABLE_DIVIDER.fullmatch(line) and number > 1 and TABLE_LINE.fullmatch(lines[number - 2]):
            table_start, count = number - 1, 0
        elif table_start and TABLE_LINE.fullmatch(line):
            count += 1
            if count == 51:
                errors.append(f"{name}:{table_start}: table exceeds 50 data rows")
        else:
            table_start = None
        if FIGURE.search(line):
            following = [(n, text) for n, text in enumerate(lines[number:], number + 1) if text.strip()]
            if following and following[0][1].startswith(("### ", "#### ")):
                following = following[1:]
            if (len(following) < 3 or not TABLE_LINE.fullmatch(following[0][1])
                    or not TABLE_DIVIDER.fullmatch(following[1][1]) or not TABLE_LINE.fullmatch(following[2][1])):
                errors.append(f"{name}:{number}: chart does not have an adjacent data table")
    if len(evidence_lines) != 1:
        errors.append(f"{name}: executive summary: expected one Evidence limits sentence, found {len(evidence_lines)}")
    if name == PLAN and (len(statement_lines) > 1 or (
        first_estimate is not None and (not statement_lines or statement_lines[0] >= first_estimate)
    )):
        errors.append(f"{name}: schedule: expected one planning-estimate disclaimer before the first estimate")


def _labels(file, name, errors):
    with file.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        fields = LABEL_FIELDS & set(reader.fieldnames or ())
        for row in reader:
            for field in sorted(fields):
                value = (row.get(field) or "").strip()
                if value.lower() not in EVIDENCE and not (value == "ESTIMATED" and name in {BASIS, ASSUMPTIONS}):
                    errors.append(f"{name}:{reader.line_num}: unsupported {field} evidence term")


def _svg(file, name, errors):
    document = ET.parse(file)
    nearby = " ".join(document.getroot().itertext()) if name in PHASE_ART else ""
    for index, node in enumerate(document.iter(), 1):
        if node.tag.rsplit("}", 1)[-1] in {"text", "title", "desc"}:
            _scan(errors, name, f"element {index}", "".join(node.itertext()), nearby=nearby)
        for attribute in ("aria-label", "title"):
            if attribute in node.attrib:
                _scan(errors, name, f"element {index}", node.attrib[attribute], nearby=nearby)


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
            elif file.suffix in {".csv", ".json", ".mmd"}:
                if file.suffix == ".csv":
                    _labels(file, name, errors)
                text = file.read_text(encoding="utf-8")
                for number, line in enumerate(text.splitlines(), 1):
                    _scan(errors, name, number, line, nearby=text if name in PHASE_ART else "")
        except (OSError, UnicodeError, csv.Error, ET.ParseError) as exc:
            errors.append(f"{name}: cannot check text: {exc}")
    return list(dict.fromkeys(errors))
