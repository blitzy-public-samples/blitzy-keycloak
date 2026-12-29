"""Validate the acceptance matrix in Document 4 (AAP §0.5.5.9)."""

import re
from pathlib import Path

TITLE = "Acceptance criteria"
DOCUMENT = "4-requirements-and-acceptance.md"
ID = re.compile(r"AC-\d{2,}")
EMPTY = re.compile(r"(?:[-\s]*|n/?a|none|tbd|unknown|to be verified)\.?", re.IGNORECASE)
COUNTABLE = re.compile(r"\b(?:\d+|zero|one|all|every|each|equals?|meets?|exceeds?|100%)\b", re.IGNORECASE)
# Required topics are matched against the population and threshold, not against today's IDs.
REQUIRED = {
    "vulnerable PROD assets": (r"\bPROD\b.*Q-VULN-KX.*Q-VULN-SIG", r"zero.*without.*exception"),
    "vulnerable assets in TEST, TOOLING and VENDORED": (
        r"TEST.*TOOLING.*VENDORED.*Q-VULN-KX.*Q-VULN-SIG", r"zero.*without.*exception"
    ),
    "weak or unresolved PROD assets": (
        r"\bPROD\b.*CLASSICAL-WEAK.*UNKNOWN", r"zero.*without.*exception"
    ),
    "counterparty interoperability": (r"counterparty[_ ]key", r"(?:one|1).*pass.*(?:per|each).*key"),
    "size limits": (r"(?:limit.check|capacity).*register", r"every.*fits.*zero failed.*zero unknown"),
    "component agility targets": (
        r"targeted component", r"(?:meets|equals|exceeds).*target.*zero.*unknown"
    ),
    "no hard-coded selection": (r"PROD selection point", r"zero.*level 1.*without.*exception"),
    "configuration-driven choice": (
        r"component and family pair.*(?:two|more than one).*algorithm", r"(?:one|1).*settings.only.*pass"
    ),
    "parity": (r"(?:parity[^|]*rows?|rows?[^|]*parity)", r"zero.*(?:unlisted|unintended).*differences"),
    "rollback": (r"\b(?:DE|design element).*wire format.*stored key", r"(?:one|1).*passed rollback"),
}


def run(root: Path) -> list[str]:
    try:
        lines = (root / DOCUMENT).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [f"{DOCUMENT}: cannot read acceptance matrix: {exc.strerror}"]
    errors = []
    criteria = {}
    columns = None
    for number, line in enumerate(lines, 1):
        if not line.lstrip().startswith("|"):
            if line.strip():
                columns = None
            continue
        cells = [cell.strip().strip("`") for cell in re.split(r"(?<!\\)\|", line.strip())[1:-1]]
        if cells == ["ID", "Population", "Threshold", "Closing evidence"]:
            columns = number
            continue
        if not cells or not ID.fullmatch(cells[0]):
            continue
        criterion = cells[0]
        location = f"{DOCUMENT}:{number}: {criterion}"
        if criterion in criteria:
            errors.append(f"{location}: duplicate criterion")
        if columns is None or len(cells) != 4:
            errors.append(f"{location}: expected ID, Population, Threshold and Closing evidence cells")
            continue
        population, threshold, evidence = cells[1:]
        criteria[criterion] = population, threshold, evidence
        for label, value in zip(("population", "threshold", "closing evidence"), cells[1:], strict=True):
            if EMPTY.fullmatch(value):
                errors.append(f"{location}: missing {label}")
        if not EMPTY.fullmatch(threshold) and not COUNTABLE.search(threshold):
            errors.append(f"{location}: threshold is not countable")

    for topic, (population_pattern, threshold_pattern) in REQUIRED.items():
        if not any(
            re.search(population_pattern, population, re.IGNORECASE)
            and re.search(threshold_pattern, threshold, re.IGNORECASE)
            and not EMPTY.fullmatch(evidence)
            for population, threshold, evidence in criteria.values()
        ):
            errors.append(f"{DOCUMENT}: acceptance matrix: missing required criterion for {topic}")
    return errors
