import pytest
import yaml

from cisdiff import extractor as ex
from conftest import FakeLLM

REQ = ("4.9", "Ensure that COPY is used instead of ADD in Dockerfiles")


def test_load_documents(cis_pdfs, tmp_path):
    a, b = ex.load_documents(*cis_pdfs)
    assert a.name == "cis-a" and b.name == "cis-b"
    assert [r[0] for r in a.requirements] == ["4.1", "4.6", "4.9"]
    assert a.requirements[1] == ("4.6", "Ensure that HEALTHCHECK instructions have "
                                 "been added to container images")
    assert [r[0] for r in b.requirements] == ["4.1", "4.6"]

    not_pdf = tmp_path / "notes.pdf"
    not_pdf.write_text("this is not a pdf")
    wrong_ext = tmp_path / "doc.txt"
    wrong_ext.write_bytes(cis_pdfs[0].read_bytes())
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(FileNotFoundError):
        ex.load_documents(cis_pdfs[0], tmp_path / "missing.pdf")
    for bad in (not_pdf, wrong_ext, empty, tmp_path, ""):
        with pytest.raises(ValueError):
            ex.load_documents(cis_pdfs[0], bad)


def test_build_zero_shot_prompt():
    prompt = ex.build_zero_shot_prompt(REQ)
    assert isinstance(prompt, str)
    assert "Requirement: 4.9 Ensure that COPY is used instead of ADD in Dockerfiles" in prompt
    assert "key data element" in prompt.lower()
    assert "Example" not in prompt and "Step 1" not in prompt


def test_build_few_shot_prompt():
    prompt = ex.build_few_shot_prompt(REQ)
    assert isinstance(prompt, str)
    for requirement, kde in ex.FEW_SHOT_EXAMPLES:
        assert f"Requirement: {requirement}\nKey data element: {kde}" in prompt
    assert prompt.rstrip().endswith("Requirement: 4.9 Ensure that COPY is used instead "
                                    "of ADD in Dockerfiles\nKey data element:")


def test_build_chain_of_thought_prompt():
    prompt = ex.build_chain_of_thought_prompt(REQ)
    assert isinstance(prompt, str)
    for step in ("Step 1.", "Step 2.", "Step 3."):
        assert step in prompt
    assert "KDE:" in prompt
    assert "Requirement: 4.9 Ensure that COPY" in prompt


def test_identify_kdes(cis_pdfs, tmp_path):
    doc, _ = ex.load_documents(*cis_pdfs)
    llm = FakeLLM("Step 1. ...\nStep 2. ...\nStep 3. KDE: Dockerfile instruction")
    log = []
    kdes = ex.identify_kdes(doc, client=llm, output_dir=tmp_path, log=log)

    assert len(llm.prompts) == len(log) == 3 * len(doc.requirements)
    assert {r["prompt_type"] for r in log} == set(ex.PROMPT_TYPES)
    assert kdes == {"element1": {"name": "dockerfile instruction", "requirements": [
        "4.1 Ensure that a user for the container has been created",
        "4.6 Ensure that HEALTHCHECK instructions have been added to container images",
        "4.9 Ensure that COPY is used instead of ADD in Dockerfiles"]}}
    saved = tmp_path / "cis-a-kdes.yaml"
    assert yaml.safe_load(saved.read_text()) == kdes

    assert ex.parse_llm_output("Healthcheck Instruction\n") == "healthcheck instruction"
    assert ex.parse_llm_output("Step 2. The file.\nStep 3. docker.service file") == "docker.service file"
    assert ex.parse_llm_output("**KDE:** `daemon.json`") == "daemon.json"
    assert ex.parse_llm_output("   ") is None


def test_dump_llm_outputs(tmp_path):
    records = [
        {"llm": "google/gemma-3-1b-it", "prompt": "P1", "prompt_type": "zero-shot", "output": "O1"},
        {"llm": "google/gemma-3-1b-it", "prompt": "P2", "prompt_type": "few-shot", "output": "O2"},
    ]
    path = ex.dump_llm_outputs(records, tmp_path / "out" / "llm.txt")
    text = path.read_text()
    assert text == ("*LLM Name*\ngoogle/gemma-3-1b-it\n*Prompt Used*\nP1\n*Prompt Type*\n"
                    "zero-shot\n*LLM Output*\nO1\n\n"
                    "*LLM Name*\ngoogle/gemma-3-1b-it\n*Prompt Used*\nP2\n*Prompt Type*\n"
                    "few-shot\n*LLM Output*\nO2\n")
