import hashlib
import json
import re
from pathlib import Path

import yaml

MODEL_NAME = "google/gemma-3-1b-it"
PROMPT_TYPES = ["zero-shot", "few-shot", "chain-of-thought"]

YAML_PROMPT_TYPE = "chain-of-thought"

MAX_PDF_SIZE = 50 * 1024 * 1024


class Document:
    def __init__(self, name, path, text, requirements):
        self.name = name
        self.path = path
        self.text = text
        self.requirements = requirements


def check_pdf_path(path):
    if path is None or str(path).strip() == "":
        raise ValueError("document path is empty")

    pdf = Path(path).expanduser().resolve()
    if not pdf.exists():
        raise FileNotFoundError(f"document not found: {pdf}")
    if not pdf.is_file():
        raise ValueError(f"not a file: {pdf}")
    if pdf.suffix.lower() != ".pdf":
        raise ValueError(f"expected a .pdf file, got: {pdf.name}")

    size = pdf.stat().st_size
    if size == 0:
        raise ValueError(f"document is empty: {pdf.name}")
    if size > MAX_PDF_SIZE:
        raise ValueError(f"document is too big (over 50 MB): {pdf.name}")

    with open(pdf, "rb") as f:
        if f.read(5) != b"%PDF-":
            raise ValueError(f"file is not really a PDF: {pdf.name}")
    return pdf


def read_pdf_text(pdf):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(str(pdf))
        if reader.is_encrypted:
            raise ValueError(f"encrypted PDFs are not supported: {pdf.name}")
        pages = []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
        return "\n".join(pages)
    except PdfReadError as error:
        raise ValueError(f"could not read PDF {pdf.name}: {error}")


def requirement_sort_key(req_id):
    return [int(part) for part in req_id.split(".")]


def parse_requirements(text):
    lines = [line.strip() for line in text.splitlines()]
    heading_pattern = re.compile(r"^(\d+(?:\.\d+)+)\s+(\S.*)$")
    found = {}

    for i, line in enumerate(lines):
        if not line.startswith("Profile Applicability"):
            continue

        heading_lines = []
        for j in range(i - 1, max(i - 6, -1), -1):
            if lines[j] == "":
                continue
            heading_lines.insert(0, lines[j])
            match = heading_pattern.match(" ".join(heading_lines))
            if match:
                req_id = match.group(1)
                title = match.group(2)
                title = re.sub(r"\s*\((Manual|Automated)\)\s*$", "", title, flags=re.I)
                title = re.sub(r"\s+", " ", title).strip()
                if req_id not in found:
                    found[req_id] = title
                break

    requirements = []
    for req_id in sorted(found, key=requirement_sort_key):
        requirements.append((req_id, found[req_id]))
    return requirements


def load_documents(path1, path2):
    documents = []
    for path in [path1, path2]:
        pdf = check_pdf_path(path)
        text = read_pdf_text(pdf)
        if len(text.strip()) < 100:
            raise ValueError(f"no text found in {pdf.name}")

        requirements = parse_requirements(text)
        if len(requirements) == 0:
            raise ValueError(f"{pdf.name} does not look like a CIS benchmark (no requirements found)")

        documents.append(Document(pdf.stem, pdf, text, requirements))
    return documents[0], documents[1]

TASK_DESCRIPTION = (
    "You are a security analyst reading a CIS Docker security benchmark. A key "
    "data element (KDE) is the concrete object a requirement protects or "
    "configures, such as a file, a directory, a socket, a certificate, a daemon "
    "setting, a Dockerfile instruction, a user or a network resource. Name the "
    "object itself, not the property being checked (for a file, write the file "
    "name followed by \"file\", not its permissions or ownership). Use the "
    "object named in the requirement; do not invent a different one."
)

FEW_SHOT_EXAMPLES = [
    ("3.17 Ensure that the daemon.json file ownership is set to root:root", "daemon.json file"),
    ("3.10 Ensure that TLS CA certificate file permissions are set to 444 or more restrictively", "TLS CA certificate file"),
    ("2.3 Ensure the logging level is set to 'info'", "daemon logging level"),
    ("4.6 Ensure that HEALTHCHECK instructions have been added to container images", "HEALTHCHECK instruction"),
    ("5.10 Ensure that the host's network namespace is not shared", "host network namespace"),
]


def requirement_to_text(requirement):
    if isinstance(requirement, (tuple, list)):
        req_id, title = requirement
        return f"{req_id} {title}"
    return str(requirement)


def build_zero_shot_prompt(requirement):
    prompt = TASK_DESCRIPTION + "\n\n"
    prompt += "Name the key data element of the requirement below in 1 to 4 words. "
    prompt += "Answer with the name only.\n\n"
    prompt += "Requirement: " + requirement_to_text(requirement) + "\n"
    prompt += "Key data element:"
    return prompt


def build_few_shot_prompt(requirement):
    examples = []
    for example_req, example_kde in FEW_SHOT_EXAMPLES:
        examples.append(f"Requirement: {example_req}\nKey data element: {example_kde}")

    prompt = TASK_DESCRIPTION + "\n\n"
    prompt += "Name the key data element of the last requirement in 1 to 4 words, "
    prompt += "following the examples. Answer with the name only.\n\n"
    prompt += "\n\n".join(examples) + "\n\n"
    prompt += "Requirement: " + requirement_to_text(requirement) + "\n"
    prompt += "Key data element:"
    return prompt


def build_chain_of_thought_prompt(requirement):
    prompt = TASK_DESCRIPTION + "\n\n"
    prompt += "Think step by step about the requirement below:\n"
    prompt += "Step 1. What does the requirement ask to be done?\n"
    prompt += "Step 2. Which object does that action apply to?\n"
    prompt += "Step 3. Name that object in 1 to 4 words.\n\n"
    prompt += "Example:\n"
    prompt += "Requirement: 3.2 Ensure that docker.service file permissions are appropriately set\n"
    prompt += "Step 1. It asks that file permissions are set correctly.\n"
    prompt += "Step 2. The permissions belong to the docker.service file.\n"
    prompt += "Step 3. KDE: docker.service file\n\n"
    prompt += "Answer in the same format, ending with a line that starts with \"KDE:\".\n\n"
    prompt += "Requirement: " + requirement_to_text(requirement) + "\n"
    return prompt

PROMPT_BUILDERS = {
    "zero-shot": build_zero_shot_prompt,
    "few-shot": build_few_shot_prompt,
    "chain-of-thought": build_chain_of_thought_prompt,
}


class GemmaClient:
    def __init__(self, model_name=MODEL_NAME, cache_dir=".llm_cache", max_new_tokens=96):
        self.model_name = model_name
        self.max_new_tokens = max_new_tokens
        self.cache_dir = Path(cache_dir)
        self.pipe = None

    def load_model(self):
        import torch
        from transformers import pipeline

        if torch.cuda.is_available():
            self.pipe = pipeline("text-generation", model=self.model_name,
                                 device="cuda", dtype=torch.bfloat16)
        else:
            self.pipe = pipeline("text-generation", model=self.model_name,
                                 device="cpu", dtype=torch.float32)

    def generate(self, prompt):
        key_text = f"{self.model_name}\n{self.max_new_tokens}\n{prompt}"
        cache_file = self.cache_dir / (hashlib.sha256(key_text.encode()).hexdigest() + ".json")
        if cache_file.exists():
            return json.loads(cache_file.read_text())["output"]

        if self.pipe is None:
            self.load_model()
        messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]
        result = self.pipe(messages, max_new_tokens=self.max_new_tokens, do_sample=False)
        answer = result[0]["generated_text"][-1]["content"]

        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps({"prompt": prompt, "output": answer}))
        return answer


def parse_llm_output(output):
    kde_lines = re.findall(r"KDE\s*:\s*(.+)", output, flags=re.I)
    step3_lines = re.findall(r"Step 3\.?\s*(.+)", output, flags=re.I)

    if kde_lines:
        name = kde_lines[-1]
    elif step3_lines:
        name = step3_lines[-1]
    else:
        lines = [line for line in output.splitlines() if line.strip()]
        if len(lines) == 0:
            return None
        name = re.sub(r"^\s*key data element\s*:\s*", "", lines[0], flags=re.I)

    name = re.sub(r"[*`\"#]", "", name).replace("_", " ")
    name = re.sub(r"^\s*([-•]|step \d+\.?)\s*", "", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip(" :-,.;|()'").lower()
    name = re.sub(r"^(the|a|an)\s+", "", name)

    if name == "" or len(name) > 60 or len(name.split()) > 8:
        return None
    return name


def identify_kdes(document, client=None, prompt_types=PROMPT_TYPES,
                  yaml_prompt_type=YAML_PROMPT_TYPE, output_dir=".", log=None):
    if client is None:
        client = GemmaClient()
    if yaml_prompt_type not in prompt_types:
        raise ValueError(f"{yaml_prompt_type} must be one of {prompt_types}")

    requirements_by_kde = {}

    for prompt_type in prompt_types:
        build_prompt = PROMPT_BUILDERS[prompt_type]
        for req_id, title in document.requirements:
            prompt = build_prompt((req_id, title))
            answer = client.generate(prompt)

            if log is not None:
                log.append({
                    "llm": client.model_name,
                    "prompt": prompt,
                    "prompt_type": prompt_type,
                    "output": answer,
                    "document": document.name,
                })

            if prompt_type == yaml_prompt_type:
                kde_name = parse_llm_output(answer)
                if kde_name is None:
                    kde_name = "unidentified"
                if kde_name not in requirements_by_kde:
                    requirements_by_kde[kde_name] = []
                requirements_by_kde[kde_name].append(f"{req_id} {title}")

    kdes = {}
    number = 1
    for kde_name in sorted(requirements_by_kde):
        kdes[f"element{number}"] = {
            "name": kde_name,
            "requirements": requirements_by_kde[kde_name],
        }
        number += 1

    yaml_path = Path(output_dir) / f"{document.name}-kdes.yaml"
    yaml_path.parent.mkdir(parents=True, exist_ok=True)
    with open(yaml_path, "w") as f:
        yaml.safe_dump(kdes, f, sort_keys=False, allow_unicode=True, width=200)
    return kdes


def dump_llm_outputs(records, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    blocks = []
    for record in records:
        block = "*LLM Name*\n" + record["llm"] + "\n"
        block += "*Prompt Used*\n" + record["prompt"] + "\n"
        block += "*Prompt Type*\n" + record["prompt_type"] + "\n"
        block += "*LLM Output*\n" + record["output"] + "\n"
        blocks.append(block)

    path.write_text("\n".join(blocks))
    return path
