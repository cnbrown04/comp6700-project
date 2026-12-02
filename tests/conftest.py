import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def escape_pdf_text(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(path, lines):
    ops = ["BT", "/F1 10 Tf", "14 TL", "40 800 Td"]
    for line in lines:
        ops.append(f"({escape_pdf_text(line)}) Tj T*")
    ops.append("ET")
    stream = "\n".join(ops).encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))
    return path

CIS_LINES = [
    "CIS Docker Benchmark test fixture",
    "4.1 Ensure that a user for the container has been created (Manual)",
    "Profile Applicability:",
    "Level 1 - Docker - Linux",
    "4.6 Ensure that HEALTHCHECK instructions have been added to",
    "container images (Manual)",
    "Profile Applicability:",
    "Level 1 - Docker - Linux",
    "4.9 Ensure that COPY is used instead of ADD in Dockerfiles (Manual)",
    "Profile Applicability:",
    "Level 1 - Docker - Linux",
]


@pytest.fixture


def cis_pdfs(tmp_path):
    a = make_pdf(tmp_path / "cis-a.pdf", CIS_LINES)
    b = make_pdf(tmp_path / "cis-b.pdf", CIS_LINES[:8])
    return a, b


class FakeLLM:
    model_name = "fake-llm"

    def __init__(self, answer):
        self.answer = answer
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.answer
