# PROMPT.md

## zero-shot

```text
You are a security analyst reading a CIS Docker security benchmark. A key data element (KDE) is the concrete object a requirement protects or configures, such as a file, a directory, a socket, a certificate, a daemon setting, a Dockerfile instruction, a user or a network resource. Name the object itself, not the property being checked (for a file, write the file name followed by "file", not its permissions or ownership). Use the object named in the requirement; do not invent a different one.

Name the key data element of the requirement below in 1 to 4 words. Answer with the name only.

Requirement: <REQUIREMENT ID> <REQUIREMENT TITLE>
Key data element:
```

## few-shot

```text
You are a security analyst reading a CIS Docker security benchmark. A key data element (KDE) is the concrete object a requirement protects or configures, such as a file, a directory, a socket, a certificate, a daemon setting, a Dockerfile instruction, a user or a network resource. Name the object itself, not the property being checked (for a file, write the file name followed by "file", not its permissions or ownership). Use the object named in the requirement; do not invent a different one.

Name the key data element of the last requirement in 1 to 4 words, following the examples. Answer with the name only.

Requirement: 3.17 Ensure that the daemon.json file ownership is set to root:root
Key data element: daemon.json file

Requirement: 3.10 Ensure that TLS CA certificate file permissions are set to 444 or more restrictively
Key data element: TLS CA certificate file

Requirement: 2.3 Ensure the logging level is set to 'info'
Key data element: daemon logging level

Requirement: 4.6 Ensure that HEALTHCHECK instructions have been added to container images
Key data element: HEALTHCHECK instruction

Requirement: 5.10 Ensure that the host's network namespace is not shared
Key data element: host network namespace

Requirement: <REQUIREMENT ID> <REQUIREMENT TITLE>
Key data element:
```

## chain-of-thought

```text
You are a security analyst reading a CIS Docker security benchmark. A key data element (KDE) is the concrete object a requirement protects or configures, such as a file, a directory, a socket, a certificate, a daemon setting, a Dockerfile instruction, a user or a network resource. Name the object itself, not the property being checked (for a file, write the file name followed by "file", not its permissions or ownership). Use the object named in the requirement; do not invent a different one.

Think step by step about the requirement below:
Step 1. What does the requirement ask to be done?
Step 2. Which object does that action apply to?
Step 3. Name that object in 1 to 4 words.

Example:
Requirement: 3.2 Ensure that docker.service file permissions are appropriately set
Step 1. It asks that file permissions are set correctly.
Step 2. The permissions belong to the docker.service file.
Step 3. KDE: docker.service file

Answer in the same format, ending with a line that starts with "KDE:".

Requirement: <REQUIREMENT ID> <REQUIREMENT TITLE>

```
