import zipfile

import pandas as pd
import pytest

from cisdiff import executor as ex

BAD_DOCKERFILE = """FROM ubuntu
RUN apt-get update && apt-get install -y curl
ADD app.py /app/
USER root
"""
GOOD_DOCKERFILE = """FROM ubuntu:22.04
COPY app.py /app/
USER app
"""


def test_load_diff_files(tmp_path):
    names = tmp_path / "names.txt"
    reqs = tmp_path / "reqs.txt"
    names.write_text("healthcheck instruction\n")
    reqs.write_text('healthcheck instruction,4.6 Ensure that HEALTHCHECK instructions have been added\n'
                    'apparmor profile,"5.2 Ensure that, if applicable, an AppArmor Profile is enabled"\n')
    assert ex.load_diff_files(names, reqs) == (
        ["healthcheck instruction"],
        [("healthcheck instruction", "4.6 Ensure that HEALTHCHECK instructions have been added"),
         ("apparmor profile", "5.2 Ensure that, if applicable, an AppArmor Profile is enabled")])

    names.write_text("NO DIFFERENCES IN REGARDS TO ELEMENT NAMES\n")
    reqs.write_text("NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS\n")
    assert ex.load_diff_files(names, reqs) == ([], [])

    with pytest.raises(FileNotFoundError):
        ex.load_diff_files(names, tmp_path / "missing.txt")
    wrong_ext = tmp_path / "reqs.csv"
    wrong_ext.write_text("a,b\n")
    with pytest.raises(ValueError):
        ex.load_diff_files(names, wrong_ext)
    reqs.write_text("only-one-field\n")
    with pytest.raises(ValueError):
        ex.load_diff_files(names, reqs)


def test_map_differences_to_rules(tmp_path):
    out = tmp_path / "rules.txt"
    assert ex.map_differences_to_rules([], [], out) == []
    assert out.read_text() == "NO DIFFERENCES FOUND\n"
    assert ex.map_differences_to_rules(
        ["devicemapper storage driver"],
        [("devicemapper storage driver", "2.7 Ensure devicemapper storage driver is not used")], out) == []
    assert out.read_text() == "NO MAPPING FOUND\n"
    rules = ex.map_differences_to_rules(
        ["healthcheck instruction"],
        [("copy instruction", "4.9 Ensure that COPY is used instead of ADD in Dockerfiles")], out)
    assert rules == ["DL3010", "DL3012", "DL3020"]
    assert out.read_text() == "DL3010\nDL3012\nDL3020\n"


@pytest.mark.skipif(not (ex.os.environ.get("HADOLINT") or ex.shutil.which("hadolint")),
                    reason="hadolint is not installed")


def test_run_hadolint(tmp_path):
    src = tmp_path / "dockerfiles"
    src.mkdir()
    (src / "bad.Dockerfile").write_text(BAD_DOCKERFILE)
    (src / "good.Dockerfile").write_text(GOOD_DOCKERFILE)
    (src / "notes.txt").write_text("not a dockerfile")
    archive = tmp_path / "dockerfiles.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for f in src.iterdir():
            zf.write(f, f"dockerfiles/{f.name}")

    rules = tmp_path / "rules.txt"
    rules.write_text("NO MAPPING FOUND\n")
    df = ex.run_hadolint(rules, archive)
    assert list(df.columns) == ex.DATAFRAME_COLUMNS
    assert set(df.FilePath) == {"dockerfiles/bad.Dockerfile"}
    assert {"DL3002", "DL3006", "DL3008", "DL3015", "DL3020"} <= set(df.RULEID)

    rules.write_text("DL3020\nDL3002\n")
    df = ex.run_hadolint(rules, src)
    assert sorted(df.RULEID) == ["DL3002", "DL3020"]
    assert set(df.DefaultSeverity) == {"warning", "error"}

    rules.write_text("NOT-A-RULE\n")
    with pytest.raises(ValueError):
        ex.run_hadolint(rules, src)


def test_generate_csv(tmp_path):
    df = pd.DataFrame([
        {"FilePath": "a.Dockerfile", "Line": 1, "RULEID": "DL3006", "DefaultSeverity": "warning", "Message": "m"},
        {"FilePath": "a.Dockerfile", "Line": 5, "RULEID": "DL3006", "DefaultSeverity": "warning", "Message": "m"},
        {"FilePath": "a.Dockerfile", "Line": 3, "RULEID": "DL3020", "DefaultSeverity": "error", "Message": "m"},
        {"FilePath": "b.Dockerfile", "Line": 2, "RULEID": "DL3006", "DefaultSeverity": "warning", "Message": "m"},
    ])
    out = tmp_path / "results.csv"
    ex.generate_csv(df, out)
    assert out.read_text() == ("FilePath,DefaultSeverity,RULEID,COUNT\n"
                               "a.Dockerfile,warning,DL3006,2\n"
                               "a.Dockerfile,error,DL3020,1\n"
                               "b.Dockerfile,warning,DL3006,1\n")

    ex.generate_csv(df.iloc[0:0], out)
    assert out.read_text() == "FilePath,DefaultSeverity,RULEID,COUNT\n"
