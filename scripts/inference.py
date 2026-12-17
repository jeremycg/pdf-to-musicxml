"""Isolated JSON inference, independent of score formats. Python 3.10+."""
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
import subprocess
import tempfile
from typing import Callable, Protocol


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Request:
    role: str
    prompt: str
    schema: dict
    image: bytes | None = None


@dataclass(frozen=True)
class Generation:
    result: dict
    usage: dict


class Backend(Protocol):
    def identity(self) -> dict: ...
    def generate(self, request: Request) -> dict | Generation: ...


def token_usage(log):
    """Keep only numeric counters from the CLI, never prompts or messages."""
    fields = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
    for line in reversed(log.splitlines()):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "turn.completed":
            usage = event.get("usage")
            if isinstance(usage, dict):
                return {k: usage[k] for k in fields if type(usage.get(k)) is int and usage[k] >= 0}
    return {}


def check_shape(value, schema, path="result"):
    """Check the closed objects, arrays, enums, strings and integers used here."""
    kind = schema["type"]
    types = {"object": dict, "array": list, "integer": int, "string": str}
    if type(value) is not types[kind]:
        raise ValueError(f"{path}: expected {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path}: unsupported choice")
    if kind == "object":
        if set(value) != set(schema["properties"]):
            raise ValueError(f"{path}: extra or missing fields")
        for key, sub in schema["properties"].items():
            check_shape(value[key], sub, f"{path}.{key}")
    if kind == "array":
        for i, item in enumerate(value):
            check_shape(item, schema["items"], f"{path}[{i}]")


@dataclass(frozen=True)
class CodexExec:
    model: str | None = None
    timeout: int = 240
    executable: str = "codex"

    def _call(self, args, folder, prompt=None):
        env = os.environ.copy()
        for name in ("OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"):
            env.pop(name, None)
        try:
            return subprocess.run(
                [self.executable, *args], cwd=folder, env=env, input=prompt or "",
                text=True, capture_output=True, timeout=self.timeout, check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Codex timed out after {self.timeout}s") from exc

    def identity(self):
        with tempfile.TemporaryDirectory() as folder:
            version = self._call(["--version"], folder)
        if version.returncode or not version.stdout.strip():
            raise RuntimeError("Cannot identify Codex CLI")
        return {"backend": "codex-exec-v1", "cli": version.stdout.strip(),
                "model": self.model or "(CLI default)"}

    def generate(self, request):
        with tempfile.TemporaryDirectory(prefix="score-review-") as tmp:
            folder = Path(tmp)
            status = self._call(["login", "status"], folder)
            if status.returncode or "Logged in using ChatGPT" not in status.stdout + status.stderr:
                raise RuntimeError("ChatGPT sign-in required. Check codex login status.")
            (folder / "schema.json").write_text(canonical(request.schema))
            args = ["-a", "never", "exec", "--json", "--ephemeral", "--ignore-user-config",
                    "--sandbox", "read-only", "--skip-git-repo-check",
                    "--disable", "shell_tool", "--disable", "plugins",
                    "--disable", "multi_agent", "-c", 'web_search="disabled"',
                    "--output-schema", "schema.json", "--output-last-message", "answer.json"]
            if self.model:
                args += ["--model", self.model]
            if request.image is not None:
                (folder / "view.png").write_bytes(request.image)
                args += ["--image", "view.png"]
            proc = self._call([*args, "-"], folder, request.prompt)
            answer = folder / "answer.json"
            if proc.returncode or not answer.is_file():
                # CLI logs can echo the entire request. Never forward them to the console.
                if "Read-only file system" in proc.stderr:
                    raise RuntimeError("Codex needs writable local state")
                if any(x in (proc.stdout + proc.stderr).lower()
                       for x in ("usage limit", "rate limit exceeded", "usage_limit_reached")):
                    raise RuntimeError("Codex reported a usage limit")
                raise RuntimeError(f"codex exec failed or omitted its result (exit {proc.returncode})")
            return Generation(json.loads(answer.read_text(encoding="utf-8")), token_usage(proc.stdout))


class InvalidResponse(ValueError):
    """A generated response failed validation. Keep counters, never cache the answer."""

    def __init__(self, message, key, usage):
        super().__init__(message)
        self.key = key
        self.usage = usage


def run(request: Request, backend: Backend, cache: Path, validate: Callable,
        *, send=False, refresh=False):
    """Only a validated response may enter the private content-addressed cache."""
    identity = backend.identity()
    meta = {**identity, "role": request.role,
            "image_sha256": digest(request.image) if request.image is not None else None,
            "prompt_sha256": digest(request.prompt.encode()),
            "schema_sha256": digest(canonical(request.schema).encode())}
    key = digest(canonical(meta).encode())
    path = cache / (key + ".json")
    hit = path.is_file() and not refresh
    usage = {}
    if hit:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("request") != meta or "result" not in saved:
            raise ValueError("Invalid cache metadata. Use --refresh to regenerate.")
        data = saved["result"]
        usage = saved.get("usage", {})
    elif send:
        try:
            data = backend.generate(request)
        except json.JSONDecodeError as exc:
            raise InvalidResponse("Malformed JSON response", key, {}) from exc
        if isinstance(data, Generation):
            data, usage = data.result, data.usage
    else:
        return {"request": meta, "key": key, "status": "preview"}
    try:
        check_shape(data, request.schema)
        validate(data)
    except ValueError as exc:
        if hit:
            raise
        raise InvalidResponse(str(exc), key, usage) from exc
    record = {"request": meta, "result": data}
    if usage:
        record["usage"] = usage
    if not hit:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        payload = canonical(record).encode()
        if path.is_file():
            prior = path.read_bytes()
            if prior != payload:
                history = cache / "history"
                history.mkdir(mode=0o700, exist_ok=True)
                archive = history / f"{key}-{digest(prior)}.json"
                if not archive.exists():
                    archive.write_bytes(prior)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as fp:
            fp.write(payload)
        os.replace(fp.name, path)
    return {**record, "key": key, "status": "cached" if hit else "generated"}
