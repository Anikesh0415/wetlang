"""Shared adversarial test harness and fixtures for WetLang (Sections 1-7).

Design invariants:
1. Top-level imports are strictly Python stdlib + pytest. All compiler, bindings,
   wetlang, hypothesis, pynwb, and nwbinspector imports are lazy inside helper
   functions or fixtures so `pytest --collect-only` never fails regardless of
   milestone state (M1..M7).
2. `find_wetvm_dll()` resolves the native DLL deterministically without ever
   invoking `native/build.py`.
3. All temporary artifacts are routed through pytest's `tmp_path`.
"""

from __future__ import annotations

import ctypes
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import pytest


REPO_ROOT: Path = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

PYTHON_EXE: Path = Path(sys.executable)
NATIVE_INCLUDE_DIR: Path = REPO_ROOT / "native" / "include"
WETVM_DLL_CANDIDATES: Tuple[Path, ...] = (
    REPO_ROOT / "native" / "bin" / "wetvm.dll",
    REPO_ROOT / "native" / "wetvm.dll",
)

_EXTRA_CLANG_DIRS: Tuple[Path, ...] = (
    Path(r"C:\Program Files\LLVM\bin"),
    Path(r"C:\LLVM\bin"),
    Path(r"C:\msys64\mingw64\bin"),
    Path(r"C:\msys64\ucrt64\bin"),
)


def pytest_configure(config: pytest.Config) -> None:
    """Register adversarial suite markers without modifying pytest.ini."""
    markers = (
        "adversarial: Specification-driven adversarial and bug-reproducer tests",
        "sec1: Section 1 (Syntax, Grammar, Lexer, Parser & AST) defect reproducers",
        "sec2: Section 2 (Semantic Safety & Interlocks) defect reproducers",
        "sec3: Section 3 (C99 VM, ISA & Runtime) defect reproducers",
        "sec4: Section 4 (Biophysics & RTOS Scheduler) defect reproducers",
        "sec5: Section 5 (HAL, Transports & LSL) defect reproducers",
        "sec6: Section 6 (Neuromorphic Emitters & Cross-Compilers) defect reproducers",
        "sec7: Section 7 (Ephys, AER/NEO/CSR & NWB 2.x) defect reproducers",
        "compile_fail: Negative compilation and safety-interlock rejection tests",
        "property_fuzz: Hypothesis property-based and fuzzing tests",
        "biophysics_analytical: Analytical biophysics ground-truth error-bound tests",
        "nwb_inspector: Official NWB 2.x schema validation via pynwb and nwbinspector",
        "c99_abi: C99 native ABI, alignment, and strict compiler checks",
        "requires_dll: Tests requiring the compiled wetvm.dll shared library",
        "slow: Long-running soak or multi-seed fuzz tests",
    )
    for spec in markers:
        config.addinivalue_line("markers", spec)


def find_wetvm_dll() -> Optional[Path]:
    """Locate wetvm.dll deterministically without ever invoking native/build.py."""
    env_override = os.environ.get("WETVM_LIBRARY_PATH")
    if env_override:
        candidate = Path(env_override)
        if candidate.is_file():
            return candidate
    for candidate in WETVM_DLL_CANDIDATES:
        if candidate.is_file():
            return candidate
    return None


def find_clang() -> Optional[Path]:
    """Locate clang compiler executable on PATH or standard Windows LLVM paths."""
    which_clang = shutil.which("clang")
    if which_clang:
        return Path(which_clang)
    exe_names = ("clang.exe", "clang") if sys.platform == "win32" else ("clang",)
    for directory in _EXTRA_CLANG_DIRS:
        for exe_name in exe_names:
            candidate = directory / exe_name
            if candidate.is_file():
                return candidate
    return None


def has_module(name: str) -> bool:
    """Return True if an importable module spec exists without importing it."""
    return importlib.util.find_spec(name) is not None


def run_wetlang_cli(
    *args: str,
    stdin_text: Optional[str] = None,
    cwd: Optional[Path] = None,
    timeout: float = 30.0,
) -> subprocess.CompletedProcess[str]:
    """Run `python -m wetlang.cli <args>` in UTF-8 mode with REPO_ROOT on PYTHONPATH."""
    env = {
        **os.environ,
        "PYTHONPATH": str(REPO_ROOT),
        "PYTHONUTF8": "1",
    }
    return subprocess.run(
        [str(PYTHON_EXE), "-m", "wetlang.cli", *[str(a) for a in args]],
        input=stdin_text,
        cwd=str(cwd or REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def run_wetlang_check_json(
    source_text: str,
    filename: str = "test.wet",
    max_unsynced_ticks: Optional[int] = None,
    timeout: float = 30.0,
) -> Tuple[int, List[Dict[str, Any]], str, str]:
    """Run `wetlang check --stdin --format json` and parse diagnostic JSON safely."""
    cli_args: List[str] = [
        "check",
        "--stdin",
        "--filename",
        filename,
        "--format",
        "json",
    ]
    if max_unsynced_ticks is not None:
        cli_args.extend(["--max-unsynced-ticks", str(max_unsynced_ticks)])

    proc = run_wetlang_cli(*cli_args, stdin_text=source_text, timeout=timeout)
    diagnostics: List[Dict[str, Any]] = []
    stdout_stripped = proc.stdout.strip()
    if stdout_stripped:
        try:
            parsed = json.loads(stdout_stripped)
            if isinstance(parsed, list):
                diagnostics = [d for d in parsed if isinstance(d, dict)]
            elif isinstance(parsed, dict):
                diagnostics = [parsed]
        except json.JSONDecodeError:
            diagnostics = []
    return proc.returncode, diagnostics, proc.stdout, proc.stderr


def make_minimal_wet(
    body_lines: Union[str, Sequence[str]] = (),
    *,
    grid_rows: int = 8,
    grid_cols: int = 8,
    channel_name: str = "stim_ch",
    channel_row: int = 0,
    channel_col: int = 0,
    channel_mode: str = "biphasic_stim",
    include_organoid: bool = True,
    include_grid: bool = True,
    include_channel: bool = True,
    include_sync_tick: bool = True,
    extra_decls: Union[str, Sequence[str]] = (),
) -> str:
    """Build a minimal valid .wet program wrapping body statements in `fn main()`."""
    header: List[str] = []
    if include_organoid:
        header.append("organoid org { cells: 1000; }")
    if include_grid:
        header.append(f"grid mea[{grid_rows}, {grid_cols}];")
    if include_channel:
        header.append(
            f"channel {channel_name} = mea[{channel_row}, {channel_col}] mode: {channel_mode};"
        )
    if isinstance(extra_decls, str):
        if extra_decls.strip():
            header.append(extra_decls.rstrip())
    else:
        for decl in extra_decls:
            if decl.strip():
                header.append(decl.rstrip())

    if isinstance(body_lines, str):
        body_seq = [line for line in body_lines.splitlines() if line.strip()]
    else:
        body_seq = [line for line in body_lines if line.strip()]

    fn_lines: List[str] = ["fn main() {"]
    for line in body_seq:
        fn_lines.append(f"    {line}")
    if include_sync_tick:
        fn_lines.append("    sync_tick();")
    fn_lines.append("}")

    parts = [p for p in ["\n".join(header), "\n".join(fn_lines)] if p]
    return "\n\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Session-scoped shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture(scope="session")
def python_exe() -> str:
    return str(PYTHON_EXE)


@pytest.fixture(scope="session")
def wetvm_dll_path() -> Path:
    dll = find_wetvm_dll()
    if dll is None:
        pytest.skip(
            "wetvm.dll not found in WETVM_LIBRARY_PATH, native/bin/wetvm.dll, or native/wetvm.dll"
        )
    return dll


@pytest.fixture(scope="session")
def wetvm_lib(wetvm_dll_path: Path) -> ctypes.CDLL:
    from bindings.ffi import load_wetvm_lib

    return load_wetvm_lib(wetvm_dll_path)


@pytest.fixture(scope="session")
def wetvm_ffi(wetvm_dll_path: Path) -> Any:
    from bindings.ffi import WetVMFFI

    return WetVMFFI(wetvm_dll_path)


@pytest.fixture(scope="session")
def cli_runner() -> Callable[..., subprocess.CompletedProcess[str]]:
    return run_wetlang_cli


@pytest.fixture(scope="session")
def check_json() -> Callable[..., Tuple[int, List[Dict[str, Any]], str, str]]:
    return run_wetlang_check_json


@pytest.fixture(scope="session")
def compile_wet() -> Callable[..., Union[bytes, str]]:
    from compiler.emitter import compile_source

    def _compile(
        source: str,
        filename: str = "<test.wet>",
        target: str = "sim",
    ) -> Union[bytes, str]:
        return compile_source(source, filename=filename, target=target)

    return _compile


@pytest.fixture(scope="session")
def check_wet() -> Callable[..., List[Any]]:
    from compiler.semantic import check_source

    def _check(
        source: str,
        filename: str = "<test.wet>",
        max_unsynced_ticks: int = 1000,
    ) -> List[Any]:
        return check_source(
            source,
            filename=filename,
            max_unsynced_ticks=max_unsynced_ticks,
        )

    return _check


# ---------------------------------------------------------------------------
# Function-scoped fixtures with teardown / tmp_path isolation
# ---------------------------------------------------------------------------


@pytest.fixture(scope="function")
def wet_vm_factory(wetvm_dll_path: Path) -> Any:
    from bindings.runtime import WetVM

    created: List[Any] = []

    def _make_vm(config: Optional[Any] = None) -> Any:
        vm = WetVM(config=config, lib_path=wetvm_dll_path)
        created.append(vm)
        return vm

    try:
        yield _make_vm
    finally:
        for vm in reversed(created):
            try:
                vm.close()
            except Exception:
                pass


@pytest.fixture(scope="function")
def make_wet_file(tmp_path: Path) -> Callable[[str, str], Path]:
    def _write_wet(source: str, name: str = "prog.wet") -> Path:
        out_path = tmp_path / name
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(source, encoding="utf-8")
        return out_path

    return _write_wet


@pytest.fixture(scope="function")
def make_wbc_file(tmp_path: Path) -> Callable[[bytes, str], Path]:
    def _write_wbc(data: bytes, name: str = "prog.wbc") -> Path:
        out_path = tmp_path / name
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(data)
        return out_path

    return _write_wbc


@pytest.fixture(scope="function")
def nwb_output_path(tmp_path: Path) -> Path:
    return tmp_path / "test_output.nwb"
