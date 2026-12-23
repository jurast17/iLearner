from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
BINARIES_DIR = REPO_ROOT / "frontend" / "src-tauri" / "binaries"


def detect_target_triple() -> str:
    try:
        out = subprocess.check_output(["rustc", "-vV"], text=True, stderr=subprocess.STDOUT)
        for line in out.splitlines():
            if line.startswith("host:"):
                return line.split(":", 1)[1].strip()
    except Exception:
        pass
    if sys.platform == "win32":
        return "x86_64-pc-windows-msvc"
    if sys.platform == "darwin":
        import platform

        arch = platform.machine().lower()
        return "aarch64-apple-darwin" if arch in ("arm64", "aarch64") else "x86_64-apple-darwin"
    return "x86_64-unknown-linux-gnu"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build iLearner FastAPI sidecar via PyInstaller")
    parser.add_argument("--target", default=None, help="Rust/Tauri target triple override")
    args = parser.parse_args()

    target = args.target or detect_target_triple()
    is_win = "windows" in target or sys.platform == "win32"
    ext = ".exe" if is_win else ""
    sep = ";" if os.name == "nt" else ":"

    csl_dir = BACKEND_DIR / "app" / "csl_styles"
    dist_dir = BACKEND_DIR / "build_sidecar" / "dist"
    work_dir = BACKEND_DIR / "build_sidecar" / "work"
    spec_dir = BACKEND_DIR / "build_sidecar" / "spec"
    dist_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    spec_dir.mkdir(parents=True, exist_ok=True)
    BINARIES_DIR.mkdir(parents=True, exist_ok=True)

    hidden_imports = [
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "sqlalchemy.dialects.sqlite",
        "multipart",
        "python_multipart",
        "citeproc",
        "docx",
        "pptx",
        "fitz",
        "pymupdf",
        "cryptography",
        "app.main",
        "app.models",
    ]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--noconfirm",
        "--clean",
        "--name",
        "ilearner-backend",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--paths",
        str(BACKEND_DIR),
        "--add-data",
        f"{csl_dir}{sep}app/csl_styles",
        "--collect-data",
        "citeproc",
    ]
    for mod in hidden_imports:
        cmd.extend(["--hidden-import", mod])
    cmd.append(str(BACKEND_DIR / "run_server.py"))

    print(f"[build_sidecar] Building for target={target} ...")
    subprocess.check_call(cmd, cwd=str(BACKEND_DIR))

    built = dist_dir / f"ilearner-backend{ext}"
    if not built.is_file():
        raise FileNotFoundError(f"Expected sidecar output missing: {built}")

    dest = BINARIES_DIR / f"ilearner-backend-{target}{ext}"
    shutil.copy2(built, dest)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"[build_sidecar] Ready: {dest} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
