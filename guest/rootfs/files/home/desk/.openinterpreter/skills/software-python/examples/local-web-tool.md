# Round: a small local search tool with a cache

Request: "Make me a page where I type a word and see matching Wikipedia articles; keep results so the
same search is instant later."

Plan: copy the skeleton (it is this tool), make the venv, run it in the background, check the API, the
error case and the page, hand over.

## Setup

```bash
T=/home/desk/Desktop/wiki-search; mkdir -p $T && cd $T
cp -r /home/desk/.openinterpreter/skills/software-python/references/skeleton/. .
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
```

## Run and check (real output, 2026-12-19, trimmed)

```bash
mkdir -p data && setsid nohup .venv/bin/python app.py > data/server.log 2>&1 < /dev/null &
sleep 3
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:5000/
```
```
200
```

```bash
curl -s 'http://127.0.0.1:5000/api/search?q=predator+spyware' | head -c 260
```
```
{"fetched_at":1797691726.82,"query":"predator spyware","results":[{"snippet":"that makes malware used for
cyberattacks and covert surveillance. Its <mark>Predator</mark> <mark>spyware</mark> was used to target ...
```

```bash
curl -s -o /dev/null -w '%{http_code}\n' 'http://127.0.0.1:5000/api/search?q='
```
```
400
```

Then open `http://127.0.0.1:5000` in Firefox (computer use), search once, screenshot, and go through the
ui-design checklist.

## Two bugs met while building it, and the fixes

1. **Remote HTML in the page.** The first version put Wikipedia's snippet (HTML with `<span
   class="searchmatch">`) straight into `innerHTML`. Any source that returns HTML can inject script that
   way. Fix: the server strips all tags, escapes the text, and adds only its own `<mark>` tags
   (`safe_snippet` in app.py). Rule: never insert fetched HTML into a page unescaped.
2. **Stopping the server.** `setsid nohup ... & echo $! > data/server.pid` stored the PID of the wrapper
   shell, not of Python, so `kill $(cat data/server.pid)` left the server running and the next start
   failed with "Address already in use". `pkill -f 'python app.py'` from a script can also match the
   calling shell. Fix: the program writes its own PID (`os.getpid()`) at start; stop with
   `kill $(cat data/server.pid)`. Check with `curl` that the port is free before starting again.

## Hand over (what to tell the person)

"The search page runs at http://127.0.0.1:5000. Results are kept for a day in
Desktop/wiki-search/data/cache.db. To keep the tool, send yourself Desktop/wiki-search (README.md says how
to start it again)."
