import hashlib
import json
import os
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .agent.catalog import build_catalog, load_catalog_data
from .agent.llm import OpenRouterClient
from .agent.loop import Agent
from .cases import CASE_DIRS, case_files, case_path, read_case
from .clock import now_iso
from .errors import ExpectedError

STUDY_SETS = ("ajuste", "final")
FROZEN_INPUTS = ("prompt_agente", "prompt_cliente", "catalogo")


def load_dotenv(path):
    path = Path(path)
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def combined_sha256(*parts):
    h = hashlib.sha256()
    for part in parts:
        h.update(hashlib.sha256(part).digest())
    return h.hexdigest()


def git_commit(root):
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()

    try:
        dirty = git("status", "--porcelain", "--untracked-files=no")
        return git("rev-parse", "--short", "HEAD") + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "desconhecido"


@dataclass
class Project:
    root: Path
    config: dict
    config_bytes: bytes

    @classmethod
    def load(cls, root="."):
        root = Path(root).resolve()
        raw = (root / "config.toml").read_bytes()
        return cls(root, tomllib.loads(raw.decode("utf-8")), raw)

    def path(self, key):
        return self.root / self.config["caminhos"][key]

    def read_bytes(self, key):
        return self.path(key).read_bytes()

    def read_text(self, key):
        return self.path(key).read_text(encoding="utf-8")

    def load_cases(self, conjunto=None):
        conjuntos = [conjunto] if conjunto else STUDY_SETS
        return [(read_case(f), f) for c in conjuntos for f in case_files(self.path("casos"), c)]

    def find_case(self, caso_id):
        for conjunto in CASE_DIRS:
            path = case_path(self.path("casos"), conjunto, caso_id)
            if path.exists():
                return read_case(path), path
        return None, None

    def config_hash(self, case_file):
        inputs = [self.read_bytes(key) for key in FROZEN_INPUTS]
        return combined_sha256(self.config_bytes, *inputs, Path(case_file).read_bytes())

    def catalog_for(self, caso=None):
        overrides = ((caso or {}).get("ambiente") or {}).get("catalogo_overrides")
        return build_catalog(
            load_catalog_data(self.path("catalogo")), overrides, self.config["dominio"]["data_referencia"]
        )

    def client(self):
        load_dotenv(self.root / ".env")
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise ExpectedError("OPENROUTER_API_KEY ausente: crie o arquivo .env a partir de .env.example")
        cfg = self.config["openrouter"]
        return OpenRouterClient(
            key,
            cfg["url"],
            cfg.get("timeout_s", 180),
            cfg.get("tentativas_extras", 3),
            cache_anthropic=cfg.get("cache_anthropic", True),
        )

    def new_agent(self, client, modelo, toolbox):
        cfg = self.config["agente"]
        return Agent(
            client,
            modelo,
            self.read_text("prompt_agente"),
            toolbox,
            temperature=cfg.get("temperatura"),
            max_tokens=cfg.get("max_tokens"),
            max_rodadas=cfg.get("max_rodadas_ferramentas", 8),
        )


def freeze(project, conjunto=None, forcar=False):
    casos = project.load_cases(conjunto)
    arquivos = {project.config["caminhos"][key]: sha256(project.read_bytes(key)) for key in FROZEN_INPUTS}
    arquivos["config.toml"] = sha256(project.config_bytes)
    arquivos.update({str(f.relative_to(project.root)): sha256(f.read_bytes()) for _, f in casos})
    data = {
        "gerado_em": now_iso(),
        "git_commit": git_commit(project.root),
        "modelos": project.config["modelos"],
        "arquivos": dict(sorted(arquivos.items())),
        "config_hash_por_caso": dict(sorted((caso["id"], project.config_hash(f)) for caso, f in casos)),
    }
    path = project.path("congelamento")
    if conjunto:
        path = path.with_name(f"{path.stem}-{conjunto}{path.suffix}")
    write_freeze(path, data, forcar)
    return path, data


def write_freeze(path, data, forcar=False):
    path = Path(path)
    if path.exists() and not forcar:
        raise ExpectedError(f"{path} já registra o congelamento de uma coleta; use --forcar para substituir")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
