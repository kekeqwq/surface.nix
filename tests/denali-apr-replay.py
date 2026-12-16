"""Replay the four upstream APR/Q6 fixes on the real pinned FullIO stack.

The daily kernel already carries the FullIO backport (graph_lock, OOB mute,
watermark work and graph close), so an upstream patch that applies to stock
rc4 is not evidence it applies here.  This test:

  1. replays the full daily patch list (the kernel's own `patches`) on every
     file it touches, using the checked-in GNU patch binary with fuzz=0,
  2. verifies the three APR/Q6 files now equal the reviewed daily digests,
  3. applies a5d51dee -> 822f34b6 -> c12be8fc -> d585740a on top,
  4. asserts those three files become the reviewed candidate digests and no
     other affected file changes,
  5. compiles and runs the C replay so the daily timeout and the fixed path
     are distinguished from the same extracted source text.

The C replay is the same fixture used by denali-apr.py.
"""

import argparse
import hashlib
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Reviewed daily (FullIO stack) post-image digests.  Only q6apm.c is touched
# by the daily patch list; apr.c and q6prm.c stay stock rc4, which is why
# the upstream APR patches land at near-zero offsets there.
DAILY_TOUCHED = {
    "sound/soc/qcom/qdsp6/q6apm.c": "d4ea6e343d575ec260767597ffd39a7215fa130905a82bd7b095f5ac48883d11",
}
# apr.c and q6prm.c are untouched by the local stack and must still be stock
# rc4; the four upstream fixes are what change them.
DAILY_STOCK = {
    "drivers/soc/qcom/apr.c": "80e235996a68a1fde81ad25a515ffcd596b1a31cc8b7ce6cd29df9259aec16fe",
    "sound/soc/qcom/qdsp6/q6prm.c": "77e2b8204bf937bcf022d7fb2447bd21c26d8f218dc64921adcd999466779c19",
}
# Reviewed candidate (daily + 4 fixes) post-image digests.
CANDIDATE = {
    "drivers/soc/qcom/apr.c": "21d25f52886bba799004b880e822fcc553bfecbd6e5a9bc6e0cdc925802c4d69",
    "sound/soc/qcom/qdsp6/q6apm.c": "9035b5bd244a139ecb75d185531f56a4f271a732d2f4b0aa4ffc0174f49ab4f6",
    "sound/soc/qcom/qdsp6/q6prm.c": "c97cebfda594a3da3de8b877c31ed07b53ca12e8a5fa1843930525cb4d4cae90",
}
# Patch order (a5d51dee only touches apr.c; the others are in the order the
# upstream queue published them).
ORDER = ["a5d51dee", "822f34b6", "c12be8fc", "d585740a"]
# Files read back for the C replay; they must be present after the daily
# replay and must not change when the four fixes are applied.
REPLAY_FILES = [
    "drivers/soc/qcom/apr.c",
    "sound/soc/qcom/qdsp6/audioreach.c",
    "sound/soc/qcom/qdsp6/audioreach.h",
    "sound/soc/qcom/qdsp6/q6apm.c",
    "sound/soc/qcom/qdsp6/q6apm.h",
    "sound/soc/qcom/qdsp6/q6apm-dai.c",
    "sound/soc/qcom/qdsp6/q6apm-lpass-dais.c",
    "sound/soc/qcom/qdsp6/q6dsp-lpass-ports.c",
    "sound/soc/qcom/qdsp6/q6prm.c",
    "sound/soc/qcom/qdsp6/topology.c",
    "include/linux/soc/qcom/apr.h",
    "include/dt-bindings/soc/qcom,apr.h",
    "include/dt-bindings/soc/qcom,gpr.h",
]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apply_one(patch: Path, tree: Path, patch_bin: Path):
    with patch.open("rb") as stream:
        subprocess.run([str(patch_bin), "--batch", "--forward", "--fuzz=0", "-p1"],
                       cwd=tree, stdin=stream, check=True)


def targets(patches, cwd):
    paths = set()
    for patch in patches:
        stats = subprocess.check_output(['git', 'apply', '--numstat', '-z', patch], cwd=cwd)
        if not stats:
            raise ValueError(f'empty patch: {patch}')
        for entry in stats.rstrip(b'\0').split(b'\0'):
            _, _, name = entry.decode().split('\t', 2)
            path = Path(name)
            if path.is_absolute() or '..' in path.parts or str(path) != name or not path.parts:
                raise ValueError(f'unexpected path in {patch}: {name!r}')
            paths.add(path)
    return sorted(paths, key=str)


def replay_daily(source: Path, daily_patches: list[Path], tree: Path, patch_bin: Path):
    tree.mkdir(parents=True)
    files = targets(daily_patches, tree)
    # Headers the C replay includes are not patch targets, so copy them too.
    names = sorted({str(p) for p in files} | set(REPLAY_FILES))
    for name in names:
        src = source / name
        if src.is_file() and (src.is_symlink() or not src.resolve().is_relative_to(source)):
            raise ValueError(f'not a regular kernel input: {name}')
        if src.is_file():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, tree / name)
    # The C replay headers must exist in the base source.
    for name in REPLAY_FILES:
        if not (source / name).is_file():
            raise ValueError(f'missing kernel input: {name}')
    for patch in daily_patches:
        apply_one(patch, tree, patch_bin)
    return files


def run_replay(apr_py: Path, c_fixture: Path, cc: str, tree: Path, candidate: bool, work: Path):
    extract = runpy.run_path(str(apr_py))["extract"]
    api, code = extract(tree, candidate)
    # The fixture includes apr-api.h and apr-code.h by name.
    api_h = work / "apr-api.h"
    code_h = work / "apr-code.h"
    api_h.write_text(api)
    code_h.write_text(code)
    exe = work / ("replay-fixed" if candidate else "replay-daily")
    subprocess.run([cc, "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-Wno-unused-parameter", "-Wno-sign-compare", "-pthread",
                    "-UNDEBUG", f"-DCANDIDATE={int(candidate)}", "-I", work,
                    str(c_fixture), "-o", str(exe)], check=True)
    return subprocess.check_output([exe], timeout=20, text=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kernel_src", type=Path)
    parser.add_argument("daily_patches", nargs="+", type=Path)
    parser.add_argument("--apr-patch", dest="apr", action="append", type=Path, required=True)
    parser.add_argument("--patch-bin", type=Path, required=True)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--c-fixture", type=Path, required=True)
    parser.add_argument("--apr-py", type=Path, required=True)
    args = parser.parse_args()
    if len(args.apr) != len(ORDER):
        parser.error("need exactly four --apr-patch arguments in order")
    apr_patches = dict(zip(ORDER, args.apr))
    source = args.kernel_src.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        daily = work / "daily"
        files = {str(p) for p in replay_daily(source, args.daily_patches, daily, args.patch_bin)}
        # The daily stack touches q6apm.c and must not touch apr.c/q6prm.c.
        for rel in DAILY_TOUCHED:
            assert rel in files, f"daily patches do not touch {rel}"
        for rel, want in DAILY_TOUCHED.items():
            assert digest(daily / rel) == want, f"daily {rel} changed: {digest(daily / rel)} != {want}"
        # apr.c and q6prm.c must still be stock rc4: no local patch rewrites them.
        for rel, want in DAILY_STOCK.items():
            assert digest(daily / rel) == want, f"{rel} is not stock rc4: {digest(daily / rel)}"
            assert rel not in files, f"{rel} unexpectedly touched by the daily stack"
        # FullIO stack really is the daily stack, not stock rc4.
        q6apm = (daily / "sound/soc/qcom/qdsp6/q6apm.c").read_text()
        assert q6apm.count("fullio") > 100, "daily stack lacks the FullIO machinery"
        # Apply the four fixes on a copy.
        fixed = work / "fixed"
        shutil.copytree(daily, fixed)
        before = {rel: digest(fixed / rel) for rel in files if rel not in CANDIDATE}
        for name in ORDER:
            apply_one(apr_patches[name], fixed, args.patch_bin)
        for rel, want in CANDIDATE.items():
            got = digest(fixed / rel)
            assert got == want, f"{rel}: {got} != {want}"
        for rel, d in before.items():
            assert digest(fixed / rel) == d, f"unrelated file changed: {rel}"
        # C replay distinguishes the daily timeout from the fixed path.
        daily_out = run_replay(args.apr_py, args.c_fixture, args.cc, daily, False, work)
        assert "matched=0 timeout=1" in daily_out
        fixed_out = run_replay(args.apr_py, args.c_fixture, args.cc, fixed, True, work)
        assert "matched=1 timeout=0" in fixed_out
    print("APR/Q6 composition replay: daily FullIO stack reproduced, 4 fixes byte-identical, "
          "daily timeout vs fixed path confirmed", file=sys.stderr)


if __name__ == "__main__":
    main()
