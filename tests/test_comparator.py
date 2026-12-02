import pytest
import yaml

from cisdiff import comparator as cmp

OLD = {
    "element1": {"name": "docker.service file", "requirements": [
        "3.1 Ensure that the docker.service file ownership is set to root:root",
        "3.2 Ensure that docker.service file permissions are appropriately set"]},
    "element2": {"name": "apparmor profile", "requirements": [
        "5.2 Ensure that, if applicable, an AppArmor Profile is enabled"]},
}
NEW = {
    "element1": {"name": "docker.service file", "requirements": [
        "3.1 Ensure that the docker.service file ownership is set to root:root"]},
    "element2": {"name": "healthcheck instruction", "requirements": [
        "4.6 Ensure that HEALTHCHECK instructions have been added to container images"]},
}


def write(path, data):
    path.write_text(yaml.safe_dump(data))
    return path


def test_load_kde_yamls(tmp_path):
    a = write(tmp_path / "a-kdes.yaml", OLD)
    b = write(tmp_path / "b-kdes.yaml", NEW)
    assert cmp.load_kde_yamls(a, b) == (OLD, NEW)

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("element1: [unclosed")
    no_name = write(tmp_path / "noname.yaml", {"element1": {"requirements": []}})
    not_mapping = write(tmp_path / "list.yaml", ["a", "b"])
    wrong_ext = write(tmp_path / "kdes.txt", OLD)
    for bad in (bad_yaml, no_name, not_mapping, wrong_ext):
        with pytest.raises(ValueError):
            cmp.load_kde_yamls(a, bad)
    with pytest.raises(FileNotFoundError):
        cmp.load_kde_yamls(a, tmp_path / "missing.yaml")


def test_compare_element_names(tmp_path):
    out = tmp_path / "names.txt"
    assert cmp.compare_element_names(OLD, NEW, out) == ["apparmor profile", "healthcheck instruction"]
    assert out.read_text() == "apparmor profile\nhealthcheck instruction\n"

    assert cmp.compare_element_names(OLD, OLD, out) == []
    assert out.read_text() == "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES\n"


def test_compare_element_requirements(tmp_path):
    out = tmp_path / "reqs.txt"
    diff = cmp.compare_element_requirements(OLD, NEW, out)
    assert diff == [
        ("apparmor profile", "5.2 Ensure that, if applicable, an AppArmor Profile is enabled"),
        ("docker.service file", "3.2 Ensure that docker.service file permissions are appropriately set"),
        ("healthcheck instruction", "4.6 Ensure that HEALTHCHECK instructions have been added to container images"),
    ]
    assert out.read_text() == (
        'apparmor profile,"5.2 Ensure that, if applicable, an AppArmor Profile is enabled"\n'
        "docker.service file,3.2 Ensure that docker.service file permissions are appropriately set\n"
        "healthcheck instruction,4.6 Ensure that HEALTHCHECK instructions have been added to container images\n")

    assert cmp.compare_element_requirements(NEW, NEW, out) == []
    assert out.read_text() == "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS\n"
