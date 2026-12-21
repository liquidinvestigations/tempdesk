import json, re, time, urllib.request, urllib.parse, collections
import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))) + "/"
T = ROOT + "tmp/osint-trial/"
entries = json.load(open(T + "entries.json"))
repos = {}
for e in entries:
    u = urllib.parse.urlparse(e["url"])
    if u.hostname in ("github.com", "www.github.com"):
        parts = [p for p in u.path.split("/") if p]
        if len(parts) >= 2:
            repos.setdefault(f"{parts[0]}/{parts[1]}".removesuffix(".git"), []).append(e["id"])
MANIFEST = [("python", ("pyproject.toml", "setup.py", "requirements.txt", "setup.cfg", "Pipfile")),
            ("node", ("package.json",)), ("go", ("go.mod",)), ("rust", ("Cargo.toml",)), ("ruby", ("Gemfile",)),
            ("php", ("composer.json",)), ("java", ("pom.xml", "build.gradle")), ("dotnet", (".sln", ".csproj")),
            ("docker", ("Dockerfile", "docker-compose.yml"))]
out = {}
for repo, ids in sorted(repos.items()):
    rec = {"ids": ids}
    try:
        req = urllib.request.Request(f"https://github.com/{repo}", headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            h = r.read(4_000_000).decode("utf-8", "replace")
        files = set(re.findall(r'\{"name":"([^"]+)","path":"[^"]+","contentType":"file"\}', h))
        rec["root_files"] = sorted(f for f in files if any(f == m or f.endswith(m) for _, ms in MANIFEST for m in ms))
        rec["stacks"] = [k for k, ms in MANIFEST if any(f == m or f.endswith(m) for m in ms for f in files)]
        exts = collections.Counter(f.rsplit(".", 1)[-1] for f in files if "." in f)
        rec["top_ext"] = [x for x, _ in exts.most_common(3)]
        m = re.search(r'"isArchived":(true|false)', h); rec["archived"] = m and m.group(1) == "true"
        m = re.search(r'"releaseCount":(\d+)', h); rec["releases"] = int(m.group(1)) if m else 0
        m = re.search(r'"stargazerCount":(\d+)', h); rec["stars"] = int(m.group(1)) if m else None
        m = re.search(r'"spdxId":"([^"]+)"', h); rec["license"] = m and m.group(1)
        rec["status"] = 200
    except urllib.error.HTTPError as ex:
        rec["status"] = ex.code
    except Exception as ex:
        rec["status"] = None; rec["error"] = str(ex)[:120]
    out[repo] = rec
    time.sleep(1.5)
json.dump(out, open(T + "github.json", "w"), indent=0)
print(len(out), collections.Counter(r["status"] for r in out.values()))
print(collections.Counter((r.get("stacks") or ["none"])[0] for r in out.values()))
print("archived", sum(1 for r in out.values() if r.get("archived")), "with releases", sum(1 for r in out.values() if r.get("releases")))
