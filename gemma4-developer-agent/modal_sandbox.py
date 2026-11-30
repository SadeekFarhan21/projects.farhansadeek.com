"""A swegemma sandbox backend that runs each task container as a Modal Sandbox.

The scoring harness expects a Docker daemon (Container A for the agent, Container B for
grading). Modal functions can't run Docker, but Modal Sandboxes are containers we can start,
exec into and copy files to, which is everything swegemma's ContainerManager does. This class
reimplements that interface on top of them, with the same limits as the scoring box:
2 vCPU, 4 GiB, no network.

What gets copied in is decided by the harness, not here. In particular the data volume is
never mounted into task containers: tasks.jsonl holds the gold patches, and later snapshots of
the same repo contain fixes for earlier tasks.
"""

from __future__ import annotations

import asyncio
import shlex
import tarfile
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Literal

import modal

SANDBOX_APP_NAME = "gemma4-dev-agent-sandboxes"
SANDBOX_FILES = Path(__file__).parent / "data" / "sandbox_files"  # imp.py, telnetlib.py, setup.py


def sandbox_image() -> modal.Image:
    """The competition's docker/Dockerfile.sandbox, rebuilt as a Modal image.

    Also bakes in /sandbox/setup.py, which the harness runs to install test dependencies.
    """
    sp = "/usr/local/lib/python3.13/site-packages"
    return (
        modal.Image.from_registry("python:3.13-slim")
        .run_commands(
            "apt-get update -qq && apt-get install -y -qq --no-install-recommends git patch protobuf-compiler pigz"
            " && rm -rf /var/lib/apt/lists/*",
            "pip install --no-cache-dir pytest pytest-timeout==2.1.0 typer pdm-backend setuptools wheel"
            " poetry-core hatchling flit-core editables",
            "mkdir -p /wheels /workspace /sandbox",
            'git config --global user.email "agent@eval" && git config --global user.name "Agent"'
            " && git config --global init.defaultBranch main",
        )
        .add_local_file(SANDBOX_FILES / "imp.py", f"{sp}/imp.py", copy=True)
        .add_local_file(SANDBOX_FILES / "telnetlib.py", f"{sp}/telnetlib.py", copy=True)
        .add_local_file(SANDBOX_FILES / "setup.py", "/sandbox/setup.py", copy=True)
        .env({"TEST_TMPDIR": "/tmp"})
        .workdir("/workspace")
    )


# Named ContainerManager on purpose: swegemma's grader checks type(docker).__name__ and is
# stricter about missing JUnit reports for "real" sandboxes (verification.py, is_real_sandbox).
# Any other name would grade more leniently than the scorer does.
class ContainerManager:
    def __init__(self, image_id: str, timeout_seconds: int = 300):
        self.image = modal.Image.from_id(image_id)
        self.app = modal.App.lookup(SANDBOX_APP_NAME, create_if_missing=True)
        self.timeout_seconds = timeout_seconds
        self._sandboxes: dict[str, modal.Sandbox] = {}
        self._lock = threading.Lock()

    # -- lifecycle ---------------------------------------------------------------------------

    def start(self) -> str:
        sb = modal.Sandbox.create(
            "sleep", "infinity",
            app=self.app,
            image=self.image,
            cpu=(2.0, 2.0),          # request, limit: same as cpu_quota=200_000
            memory=(4096, 4096),     # MiB request, limit: same as mem_limit='4g'
            block_network=True,      # same as network_mode='none'
            workdir="/workspace",
            timeout=60 * 60 * 3,
        )
        with self._lock:
            self._sandboxes[sb.object_id] = sb
        return sb.object_id

    def stop(self, sandbox_id: str) -> None:
        with self._lock:
            sb = self._sandboxes.pop(sandbox_id, None)
        if sb is not None:
            try:
                sb.terminate()
            except Exception:
                pass

    def cleanup_all(self) -> None:
        for sid in list(self._sandboxes):
            self.stop(sid)

    async def start_async(self) -> str:
        return await asyncio.to_thread(self.start)

    async def stop_async(self, sandbox_id: str) -> None:
        await asyncio.to_thread(self.stop, sandbox_id)

    # -- commands ----------------------------------------------------------------------------

    def exec(self, sandbox_id: str, command: str, *, timeout: int | None = None):
        from adk_eval_core.sandbox import ExecutionResult

        sb = self._sandboxes[sandbox_id]
        timeout = timeout if timeout is not None else self.timeout_seconds
        # Same wrapping as the Docker backend, so timeouts surface as exit code 124.
        wrapped = f"timeout -k 5s {timeout} /bin/bash -c {shlex.quote(command)}"
        start = time.perf_counter()
        try:
            p = sb.exec("/bin/bash", "-c", wrapped, timeout=timeout + 30)
            stdout, stderr = p.stdout.read(), p.stderr.read()
            p.wait()
            exit_code = p.returncode if p.returncode is not None else 0
        except Exception as e:
            return ExecutionResult(status="error", exit_code=-1, stdout="", stderr=str(e),
                                   duration_seconds=time.perf_counter() - start)
        duration = time.perf_counter() - start
        cap = 10 * 1024 * 1024
        if len(stdout) > cap:
            stdout = stdout[:cap] + "\n...[Output truncated at 10MB limit]\n"
        if len(stderr) > cap:
            stderr = stderr[:cap] + "\n...[Output truncated at 10MB limit]\n"
        timed_out = exit_code == 124 and duration >= max(0.0, timeout - 1.0)
        status: Literal["ok", "error", "timeout"] = "timeout" if timed_out else ("ok" if exit_code == 0 else "error")
        return ExecutionResult(status=status, exit_code=exit_code, stdout=stdout, stderr=stderr,
                               duration_seconds=duration)

    async def exec_async(self, sandbox_id: str, command: str, *, timeout: int | None = None):
        return await asyncio.to_thread(self.exec, sandbox_id, command, timeout=timeout)

    # -- files -------------------------------------------------------------------------------

    def copy_to(self, sandbox_id: str, src: str | Path, dst: str | Path) -> None:
        """Docker put_archive semantics: a file lands at dst (or inside it if dst is a known
        directory); a directory's contents land inside dst."""
        from swegemma.sandbox.docker import ContainerManager as DockerManager

        src = Path(src)
        target_dir, _, expected = DockerManager._resolve_copy_destination(src, str(dst))
        fs = self._sandboxes[sandbox_id].filesystem
        fs.make_directory(target_dir, create_parents=True)
        if src.is_file():
            fs.copy_from_local(src, expected)
            return
        with tempfile.TemporaryDirectory() as tmp:
            tar_path = Path(tmp) / "dir.tar"
            with tarfile.open(tar_path, "w") as tar:
                for child in src.iterdir():
                    tar.add(child, arcname=child.name)
            staged = f"/var/tmp/_copy_{uuid.uuid4().hex}.tar"
            fs.copy_from_local(tar_path, staged)
        res = self.exec(sandbox_id, f"tar --no-same-owner -xf {staged} -C {shlex.quote(target_dir)} && rm -f {staged}")
        if res.exit_code != 0:
            raise RuntimeError(f"copy_to {src} -> {dst} failed: {res.stderr or res.stdout}")

    def copy_from(self, sandbox_id: str, src: str | Path, dst: str | Path) -> None:
        """Copies one file out. The harness only uses this for read_file/write_file on files;
        a missing file leaves dst absent, which the tools report as FileNotFoundError."""
        dst = Path(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._sandboxes[sandbox_id].filesystem.copy_to_local(str(src), dst)
        except Exception:
            dst.unlink(missing_ok=True)

    def extract_archive_to_container(self, sandbox_id: str, archive_path: Path,
                                     dst_dir: str = "/workspace") -> bool:
        """Its presence also tells the harness to stream test dependencies into site-packages."""
        staged = f"/var/tmp/_swegemma_ext_{uuid.uuid4().hex}_{Path(archive_path).name}"
        self._sandboxes[sandbox_id].filesystem.copy_from_local(archive_path, staged)
        d = shlex.quote(dst_dir)
        res = self.exec(
            sandbox_id,
            f"mkdir -p {d} && (tar --no-same-owner --unlink-first -I pigz -xf {staged} -C {d} 2>/dev/null"
            f" || tar --no-same-owner --unlink-first -xzf {staged} -C {d}) && rm -f {staged}",
        )
        return res.exit_code == 0

    def get_sandbox(self, sandbox_id: str, work_dir: str = "/workspace"):
        from swegemma.sandbox.base import ManagedSandbox

        return ManagedSandbox(manager=self, sandbox_id=sandbox_id, _work_dir=work_dir)
