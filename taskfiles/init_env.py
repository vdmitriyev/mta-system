"""Copies the samples to envs/ with random values in place of the sample secrets.

Files that exist stay as they are. Each file gets its own random values, except for a
secret that is in more than one sample: the PostgreSQL password of the app and of the
PostgreSQL service must be the same. If a file that exists already has a value for such
a secret, the new files get this value.

python3 taskfiles/init_env.py            # the files of task app:init-env
python3 taskfiles/init_env.py envs/.env  # and also these copies of samples/webapp.env

Uses the standard library only: it runs before the virtual environment exists.
"""

import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEBAPP_SAMPLE = "samples/webapp.env"
# new file: its sample. The first files give the values (e.g. for PostgreSQL).
FILES = {
    "envs/webapp-dev-docker.env": WEBAPP_SAMPLE,
    "envs/webapp-dev-local.env": WEBAPP_SAMPLE,
    "envs/postgresql-service.env": "samples/postgresql-service.env",
    "envs/pgadmin4-service.env": "samples/pgadmin4-service.env",
    "envs/pgadmin4-proxy.env": "samples/pgadmin4-proxy.env",
}
# KEY=change-me-<name> and KEY=<CHANGE-ME> (lines in comments stay as they are)
SAMPLE_SECRET = re.compile(
    r"^(?P<head>\s*(?P<key>[A-Z0-9_]+)\s*=\s*)"
    r"(?P<value>change-me-[A-Za-z0-9-]+|<CHANGE-ME>)\s*$"
)


def secret_id(key: str, value: str) -> str:
    """change-me-<name> is the same secret in all files; <CHANGE-ME> is one per key"""

    return value if value.startswith("change-me-") else key


def sample_secrets(sample: Path) -> dict[str, str]:
    """key: secret ID, of the lines with a sample secret"""

    found = {}
    for line in sample.read_text(encoding="utf-8").splitlines():
        match = SAMPLE_SECRET.match(line)
        if match:
            found[match["key"]] = secret_id(match["key"], match["value"])
    return found


def values_of(path: Path) -> dict[str, str]:
    """KEY=value of the file, without comments"""

    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.strip().startswith("#"):
            values[key.strip()] = value.strip().strip("'\"")
    return values


def shared_secrets(files: dict[str, str]) -> set[str]:
    """IDs of the secrets that are in more than one sample"""

    samples = {}
    for sample in set(files.values()):
        for sid in sample_secrets(ROOT / sample).values():
            samples.setdefault(sid, set()).add(sample)
    return {sid for sid, found_in in samples.items() if len(found_in) > 1}


def known_values(files: dict[str, str], shared: set[str]) -> dict[str, str]:
    """secret ID: value of the shared secrets, from the files that exist"""

    known = {}
    for target, sample in files.items():
        path = ROOT / target
        if not path.is_file():
            continue
        values = values_of(path)
        for key, sid in sample_secrets(ROOT / sample).items():
            value = values.get(key, "")
            if sid in shared and value and not SAMPLE_SECRET.match(f"{key}={value}"):
                known.setdefault(sid, value)
    return known


def fill(sample: Path, known: dict[str, str], shared: set[str]) -> str:
    lines = []
    for line in sample.read_text(encoding="utf-8").splitlines(keepends=True):
        match = SAMPLE_SECRET.match(line)
        if match:
            sid = secret_id(match["key"], match["value"])
            value = secrets.token_hex(32)
            if sid in shared:
                value = known.setdefault(sid, value)
            line = f"{match['head']}{value}\n"
        lines.append(line)
    return "".join(lines)


def main(extra_webapp_files: list[str]) -> None:
    files = {name: WEBAPP_SAMPLE for name in extra_webapp_files}
    files.update(FILES)
    shared = shared_secrets(files)
    known = known_values(files, shared)
    for target, sample in files.items():
        path = ROOT / target
        if path.exists():
            print(f"kept    {target}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fill(ROOT / sample, known, shared), encoding="utf-8")
        print(f"created {target} (random secrets)")


if __name__ == "__main__":
    main(sys.argv[1:])
