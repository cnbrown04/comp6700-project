import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from .comparator import NO_NAME_DIFF, NO_REQ_DIFF

NO_DIFF = "NO DIFFERENCES FOUND"
NO_MAPPING = "NO MAPPING FOUND"
DATAFRAME_COLUMNS = ["FilePath", "Line", "RULEID", "DefaultSeverity", "Message"]
CSV_COLUMNS = ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]

HADOLINT_RULES = ["DL1001"]
for number in range(0, 63):
    if number not in [17, 31, 39]:
        HADOLINT_RULES.append(f"DL30{number:02d}")
HADOLINT_RULES += ["DL4000", "DL4001", "DL4003", "DL4004", "DL4005", "DL4006"]

CIS_TO_HADOLINT = {
    "4.1": ["DL3002"],
    "4.2": ["DL3006", "DL3007", "DL3026"],
    "4.3": ["DL3015"],
    "4.6": ["DL3012"],
    "4.7": ["DL3009", "DL3014", "DL3019"],
    "4.9": ["DL3010", "DL3020"],
    "4.11": ["DL3008", "DL3013", "DL3016", "DL3018", "DL3028"],
}

KEYWORD_TO_CIS = [
    (r"\buser (for|in) the container|\bcontainer user|\bUSER instruction", "4.1"),
    (r"\bbase images?\b", "4.2"),
    (r"\bunnecessary packages?\b", "4.3"),
    (r"\bhealthcheck", "4.6"),
    (r"\bupdate instructions?\b", "4.7"),
    (r"\bCOPY\b|\bADD instruction", "4.9"),
    (r"\bverified packages?\b", "4.11"),
]


def load_diff_files(names_path, requirements_path):
    for path in [names_path, requirements_path]:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"text file not found: {path}")
        if path.suffix.lower() != ".txt":
            raise ValueError(f"expected a .txt file, got: {path.name}")

    names = []
    for line in Path(names_path).read_text().splitlines():
        if line.strip() != "":
            names.append(line.strip())
    if names == [NO_NAME_DIFF]:
        names = []

    requirements = []
    text = Path(requirements_path).read_text()
    if text.strip() != NO_REQ_DIFF:
        lines = [line for line in text.splitlines() if line.strip() != ""]
        for row in csv.reader(lines):
            if len(row) != 2:
                raise ValueError(f"{Path(requirements_path).name}: expected NAME,REQU but got {row}")
            requirements.append((row[0].strip(), row[1].strip()))

    return names, requirements


def map_differences_to_rules(names, requirements, output_path):
    if len(names) == 0 and len(requirements) == 0:
        Path(output_path).write_text(NO_DIFF + "\n")
        return []

    cis_ids = set()

    texts_to_check = list(names)
    for name, requirement in requirements:
        match = re.match(r"^\s*(\d+(?:\.\d+)+)\b", requirement)
        if match:
            cis_ids.add(match.group(1))
        texts_to_check.append(name)

    for text in texts_to_check:
        for pattern, cis_id in KEYWORD_TO_CIS:
            if re.search(pattern, text, flags=re.I):
                cis_ids.add(cis_id)

    rules = set()
    for cis_id in cis_ids:
        rules.update(CIS_TO_HADOLINT.get(cis_id, []))
    rules = sorted(rules)

    if len(rules) == 0:
        Path(output_path).write_text(NO_MAPPING + "\n")
    else:
        Path(output_path).write_text("\n".join(rules) + "\n")
    return rules


def safe_extract(zip_path, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if target != destination and destination not in target.parents:
                raise ValueError(f"unsafe path in zip: {member.filename}")
        archive.extractall(destination)


def find_dockerfiles(folder):
    dockerfiles = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if d != "__MACOSX")
        for filename in sorted(filenames):
            lower = filename.lower()
            if filename.startswith("._"):
                continue
            if lower.startswith("dockerfile") or lower.endswith(".dockerfile"):
                dockerfiles.append(Path(dirpath) / filename)
    return dockerfiles


def find_hadolint():
    hadolint = os.environ.get("HADOLINT") or shutil.which("hadolint")
    if not hadolint:
        raise FileNotFoundError("hadolint not found: install it from "
                                "https://github.com/hadolint/hadolint/releases "
                                "or set HADOLINT=/path/to/hadolint")
    return hadolint


def run_hadolint_once(hadolint, files, folder, ignore):
    command = [hadolint, "--format", "json", "--no-fail"]
    for rule in ignore:
        command += ["--ignore", rule]
    for file in files:
        command.append(str(file.relative_to(folder)))

    process = subprocess.run(command, cwd=folder, capture_output=True, text=True)
    if process.returncode != 0 or process.stdout.strip() == "":
        return None, process.stderr.strip()
    return json.loads(process.stdout), ""


def lint_batch(hadolint, files, folder, ignore):
    findings, error = run_hadolint_once(hadolint, files, folder, ignore)
    if findings is not None:
        return findings, []

    findings = []
    crashed = []
    for file in files:
        result, error = run_hadolint_once(hadolint, [file], folder, ignore)
        if result is None:
            crashed.append({"file": str(file.relative_to(folder)), "error": error[:300]})
        else:
            findings.extend(result)
    return findings, crashed


def scan_folder(folder, ignore, batch_size, workers):
    hadolint = find_hadolint()
    files = find_dockerfiles(folder)
    if len(files) == 0:
        raise ValueError(f"no Dockerfiles found in {folder}")

    batches = []
    for start in range(0, len(files), batch_size):
        batches.append(files[start:start + batch_size])

    def lint(batch):
        return lint_batch(hadolint, batch, folder, ignore)

    all_findings = []
    all_crashed = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for findings, crashed in pool.map(lint, batches):
            all_findings.extend(findings)
            all_crashed.extend(crashed)

    if len(all_crashed) == len(files):
        raise RuntimeError(f"hadolint failed on every file: {all_crashed[0]['error']}")
    return {"findings": all_findings, "failed": all_crashed, "files": len(files)}


def run_hadolint(rules_path, dockerfiles, batch_size=100, workers=None, cache_dir=None):
    lines = [line.strip() for line in Path(rules_path).read_text().splitlines() if line.strip()]
    if len(lines) == 0:
        raise ValueError(f"{rules_path} is empty")

    if lines[0] == NO_DIFF or lines[0] == NO_MAPPING:
        selected_rules = None
        ignore = []
    else:
        selected_rules = set(lines)
        unknown = selected_rules - set(HADOLINT_RULES)
        if unknown:
            raise ValueError(f"unknown hadolint rules in {rules_path}: {sorted(unknown)}")
        ignore = [rule for rule in HADOLINT_RULES if rule not in selected_rules]

    if workers is None:
        workers = os.cpu_count() or 4

    source = Path(dockerfiles).resolve()

    cache_file = None
    if cache_dir:
        info = source.stat()
        key = json.dumps([str(source), info.st_size, info.st_mtime_ns, sorted(selected_rules or [])])
        cache_file = Path(cache_dir) / ("hadolint-" + hashlib.sha256(key.encode()).hexdigest()[:16] + ".json")

    if cache_file and cache_file.exists():
        scan = json.loads(cache_file.read_text())
    else:
        if source.is_file() and zipfile.is_zipfile(source):
            with tempfile.TemporaryDirectory() as temp_folder:
                safe_extract(source, temp_folder)
                scan = scan_folder(Path(temp_folder), ignore, batch_size, workers)
        elif source.is_dir():
            scan = scan_folder(source, ignore, batch_size, workers)
        else:
            raise ValueError(f"dockerfiles must be a .zip file or a folder: {source}")
        if cache_file:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(json.dumps(scan))

    findings = scan["findings"]
    if selected_rules is not None:
        findings = [f for f in findings if f.get("code") in selected_rules]

    df = pd.DataFrame({
        "FilePath": [f.get("file") for f in findings],
        "Line": [f.get("line") for f in findings],
        "RULEID": [f.get("code") for f in findings],
        "DefaultSeverity": [f.get("level") for f in findings],
        "Message": [f.get("message") for f in findings],
    }, columns=DATAFRAME_COLUMNS)

    for column in ["RULEID", "DefaultSeverity", "Message"]:
        df[column] = df[column].astype("category")

    df.attrs["failed_files"] = scan["failed"]
    df.attrs["files_scanned"] = scan["files"]
    return df


def generate_csv(results, output_path):
    if results.empty:
        summary = pd.DataFrame(columns=CSV_COLUMNS)
    else:
        counts = results.groupby(["FilePath", "DefaultSeverity", "RULEID"], observed=True).size()
        summary = counts.reset_index(name="COUNT")
        summary = summary[CSV_COLUMNS]
        summary = summary.sort_values(["FilePath", "RULEID"]).reset_index(drop=True)

    summary.to_csv(output_path, index=False)
    return summary
