#!/usr/bin/python3 -I
"""get.py - install well-known third-party research tools on the desk, without root, with checksums.

  get.py list                 the tools this installer knows, and which are installed
  get.py install NAME...      install (or update) tools into ~/.local (the agent's home)
  get.py clean                drop uv's download cache (it lives in RAM on a desk)

Every download is checked before use:
  - GitHub release assets: against the sha256 digest GitHub publishes for the asset (API field "digest");
  - ExifTool: against the SHA2-256 line in https://exiftool.org/checksums.txt;
  - Python tools: installed by uv from PyPI, which checks the package hashes of the index.
Binaries go to ~/.local/bin; the JSON output prints their absolute paths. Each recipe was run from a private
(Tor-only) desk on 2026-12-19.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

HOME = os.path.expanduser("~")
BIN = os.path.join(HOME, ".local", "bin")
OPT = os.path.join(HOME, ".local", "opt")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0"}

GITHUB = {  # name: (repo, asset regex, tag prefix or None, files to put in BIN)
    "uv": ("astral-sh/uv", r"^uv-x86_64-unknown-linux-gnu\.tar\.gz$", None, ["uv", "uvx"]),
    "c2patool": ("contentauth/c2pa-rs", r"^c2patool-v[\d.]+-x86_64-unknown-linux-gnu\.tar\.gz$", "c2patool-", ["c2patool"]),
    "subfinder": ("projectdiscovery/subfinder", r"_linux_amd64\.zip$", None, ["subfinder"]),
}
PYTHON = {  # name: (PyPI package, command, what)
    "yt-dlp": ("yt-dlp", "yt-dlp", "download video, audio, subtitles and metadata from YouTube and ~1800 sites"),
    "maigret": ("maigret", "maigret", "username search across ~3000 sites (noisy; false positives)"),
    "sherlock": ("sherlock-project", "sherlock", "username search across ~400 sites (noisy; false positives)"),
    "trafilatura": ("trafilatura", "trafilatura", "clean article text and metadata from news pages"),
}
WHAT = {
    "uv": "Python package and tool installer (needed for the Python tools)",
    "c2patool": "read C2PA Content Credentials (provenance manifests) in images and video",
    "subfinder": "passive subdomain discovery from public sources (does not touch the target)",
    "exiftool": "read and compare metadata of almost any file type (needs perl, which the desk has)",
}


def http(url, timeout=300):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def check(data, sha256, label):
    got = hashlib.sha256(data).hexdigest()
    if got != sha256:
        sys.exit(f"checksum mismatch for {label}: expected {sha256}, got {got}. Not installed.")
    return got


def install_github(name):
    repo, rx, prefix, files = GITHUB[name]
    if prefix:
        rels = [r for r in json.loads(http(f"https://api.github.com/repos/{repo}/releases?per_page=40"))
                if r["tag_name"].startswith(prefix) and not r.get("prerelease")]
    else:
        rels = [json.loads(http(f"https://api.github.com/repos/{repo}/releases/latest"))]
    for rel in rels:
        asset = next((a for a in rel["assets"] if re.search(rx, a["name"])), None)
        if asset:
            break
    else:
        sys.exit(f"no release asset for {name}")
    digest = (asset.get("digest") or "").removeprefix("sha256:")
    if not digest:
        sys.exit(f"GitHub publishes no digest for {asset['name']}: not installing it unverified.")
    data = http(asset["browser_download_url"])
    check(data, digest, asset["name"])
    os.makedirs(BIN, exist_ok=True)
    found = {}
    if asset["name"].endswith(".zip"):
        z = zipfile.ZipFile(io.BytesIO(data))
        members = {os.path.basename(n): (lambda n=n: z.read(n)) for n in z.namelist()}
    else:
        t = tarfile.open(fileobj=io.BytesIO(data))
        members = {os.path.basename(m.name): (lambda m=m: t.extractfile(m).read()) for m in t.getmembers() if m.isfile()}
    for f in files:
        if f not in members:
            sys.exit(f"{f} not found in {asset['name']}")
        path = os.path.join(BIN, f)
        with open(path, "wb") as fh:
            fh.write(members[f]())
        os.chmod(path, 0o755)
        found[f] = path
    return {"name": name, "version": rel["tag_name"], "sha256": digest, "source_url": asset["browser_download_url"],
            "installed": found}


def install_exiftool():
    ver = http("https://exiftool.org/ver.txt").decode().strip()
    sums = http("https://exiftool.org/checksums.txt").decode()
    m = re.search(rf"SHA2-256\(Image-ExifTool-{re.escape(ver)}\.tar\.gz\)= ([0-9a-f]{{64}})", sums)
    if not m:
        sys.exit("no checksum for this ExifTool version in exiftool.org/checksums.txt")
    url = f"https://sourceforge.net/projects/exiftool/files/Image-ExifTool-{ver}.tar.gz/download"  # exiftool.org's own download link
    data = http(url)
    check(data, m.group(1), f"Image-ExifTool-{ver}.tar.gz")
    os.makedirs(OPT, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(OPT, filter="data")
    os.makedirs(BIN, exist_ok=True)
    link = os.path.join(BIN, "exiftool")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(os.path.join(OPT, f"Image-ExifTool-{ver}", "exiftool"), link)
    return {"name": "exiftool", "version": ver, "sha256": m.group(1), "source_url": url, "installed": {"exiftool": link}}


def uv_path():
    p = os.path.join(BIN, "uv")
    if not os.path.exists(p):
        install_github("uv")
    return p


def install_python(name):
    pkg, cmd, _ = PYTHON[name]
    uv = uv_path()
    p = subprocess.run([uv, "tool", "install", "--force", pkg], capture_output=True, text=True,
                       env=dict(os.environ, UV_TOOL_BIN_DIR=BIN))
    if p.returncode != 0:
        sys.exit(f"uv tool install {pkg} failed:\n{p.stderr[-2000:]}")
    subprocess.run([uv, "cache", "clean"], capture_output=True)
    ver = subprocess.run([os.path.join(BIN, cmd), "--version"], capture_output=True, text=True)
    return {"name": name, "version": (ver.stdout or ver.stderr).strip().splitlines()[-1:] or None,
            "source_url": f"https://pypi.org/project/{pkg}/", "installed": {cmd: os.path.join(BIN, cmd)},
            "note": "uv cache cleaned (it is RAM on a desk)"}


def main():
    names = sorted([*GITHUB, *PYTHON, "exiftool"])
    p = argparse.ArgumentParser(description="Install research tools on the desk (no root), with checksums.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    s = sub.add_parser("install")
    s.add_argument("names", nargs="+", choices=names)
    sub.add_parser("clean")
    a = p.parse_args()
    if a.cmd == "list":
        def cmd(n):
            return PYTHON[n][1] if n in PYTHON else n
        rows = [{"name": n, "what": WHAT.get(n) or PYTHON[n][2],
                 "preinstalled": shutil.which(cmd(n), path="/usr/local/bin"),  # baked into the image
                 "home_copy": shutil.which(cmd(n), path=BIN)}                   # a newer copy from `install`
                for n in names]
        print(json.dumps({"bin_dir": BIN, "tools": rows}, indent=1))
        return 0
    if a.cmd == "clean":
        if os.path.exists(os.path.join(BIN, "uv")):
            subprocess.run([os.path.join(BIN, "uv"), "cache", "clean"])
        print(json.dumps({"cleaned": True}))
        return 0
    done = []
    for n in a.names:
        if n in GITHUB:
            done.append(install_github(n))
        elif n in PYTHON:
            done.append(install_python(n))
        else:
            done.append(install_exiftool())
    print(json.dumps({"bin_dir": BIN, "results": done,
                      "hint": f"call the tools by absolute path, or export PATH=\"{BIN}:$PATH\""}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
