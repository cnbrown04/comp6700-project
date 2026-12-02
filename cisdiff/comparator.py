import csv
from pathlib import Path

import yaml

NO_NAME_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
NO_REQ_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"


def check_kde_data(data, file_name):
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{file_name}: expected a mapping of elements")

    for key, element in data.items():
        if not isinstance(element, dict) or "name" not in element:
            raise ValueError(f"{file_name}: element '{key}' has no name")
        requirements = element.get("requirements") or []
        if not isinstance(requirements, list):
            raise ValueError(f"{file_name}: requirements of '{key}' must be a list")
        element["name"] = str(element["name"])
        element["requirements"] = [str(req) for req in requirements]
    return data


def load_kde_yamls(path1, path2):
    results = []
    for path in [path1, path2]:
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"YAML file not found: {path}")
        if path.suffix.lower() not in [".yaml", ".yml"]:
            raise ValueError(f"expected a .yaml file, got: {path.name}")
        try:
            data = yaml.safe_load(path.read_text())
        except yaml.YAMLError as error:
            raise ValueError(f"invalid YAML in {path.name}: {error}")
        results.append(check_kde_data(data, path.name))
    return results[0], results[1]


def requirements_by_name(kdes):
    result = {}
    for element in kdes.values():
        name = element["name"]
        if name not in result:
            result[name] = set()
        result[name].update(element["requirements"])
    return result


def compare_element_names(kdes1, kdes2, output_path):
    names1 = set(requirements_by_name(kdes1))
    names2 = set(requirements_by_name(kdes2))
    different = sorted(names1.symmetric_difference(names2))

    with open(output_path, "w") as f:
        if len(different) == 0:
            f.write(NO_NAME_DIFF + "\n")
        else:
            for name in different:
                f.write(name + "\n")
    return different


def compare_element_requirements(kdes1, kdes2, output_path):
    reqs1 = requirements_by_name(kdes1)
    reqs2 = requirements_by_name(kdes2)
    all_names = sorted(set(reqs1) | set(reqs2))

    different = []
    for name in all_names:
        in_file1 = reqs1.get(name, set())
        in_file2 = reqs2.get(name, set())
        for requirement in sorted(in_file1.symmetric_difference(in_file2)):
            different.append((name, requirement))

    with open(output_path, "w", newline="") as f:
        if len(different) == 0:
            f.write(NO_REQ_DIFF + "\n")
        else:
            writer = csv.writer(f, lineterminator="\n")
            for name, requirement in different:
                writer.writerow([name, requirement])
    return different
