# Example 2: install a tool from the list and read its answer correctly

Question: on which sites is a public organisation address registered? The catalogue's e-mail section has tools
the desk does not preinstall. Holehe (ao0496) checks about 120 sites' sign-up and password-reset forms for an
address. Run on a normal desk and on a private desk on 2026-12-21, on `info@bellingcat.com`. Outputs are real, trimmed.

## 1. The record and its recipe

```bash
K=/home/desk/.openinterpreter/skills/osint-catalogue/scripts/catalogue.py
python3 -I $K show ao0496
```

```
 "kind": "tool-repo", "access": ["install"],
 "repo": {"stacks": ["python"], ...},
 "how": "cd $CASE && uv venv .venv && uv pip install --python .venv/bin/python git+https://github.com/megadose/holehe;
         then .venv/bin/<its command> --help (the command name is in its README)"
```

## 2. Install into the case folder

```bash
python3 -I /home/desk/.openinterpreter/skills/osint-investigation/scripts/evidence.py init "catalogue holehe example"
cd /home/desk/Desktop/catalogue-holehe-example
uv venv .venv
uv pip install --python .venv/bin/python git+https://github.com/megadose/holehe
.venv/bin/holehe info@bellingcat.com --only-used --no-color -T 15
```

```
  File ".../holehe/modules/social_media/facebook.py", line 4, in <module>
    import requests  # Adjust if using a different HTTP library
ModuleNotFoundError: No module named 'requests'
```

The current code imports a package that its install list does not name. Install it into the same venv and run again:

```bash
uv pip install --python .venv/bin/python requests
.venv/bin/holehe info@bellingcat.com --no-color -T 15 > sources/holehe-info-bellingcat-all.txt
for m in '\[+\]' '\[-\]' '\[x\]' '\[!\]'; do printf '%s %s\n' "$m" $(grep -c "^$m" sources/holehe-info-bellingcat-all.txt); done
```

## 3. What came back

| | normal desk | private desk |
|---|---|---|
| time | 15 s | 36 s |
| `[+]` used | 0 | 0 |
| `[-]` not used | 37 | 32 |
| `[x]` rate limit | 75 | 78 |
| `[!]` error | 12 | 14 |

(`grep -c '^\[+\]'` printed 1: that is the legend line `[+] Email used, [-] Email not used, ...`.)

```
[x] facebook.com
[x] about.me
[x] adobe.com
...
123 websites checked in 15.45 seconds
```

## What to conclude and write

- Two thirds of the sites answered with a rate limit from both desk kinds: the server's shared address and Tor
  exits are both known to them. "Not used" on 37 sites and nothing on the other 86 is not "the address is not
  registered anywhere".
- Write the counts, not a verdict: "Holehe 1.61 (from git), 2026-12-21: 0 sites confirmed, 37 not registered, 86 rate-limited
  or errors."
- Next steps for you: run the same command from the person's own connection, which these sites have not seen from many users,
  and send back the output file (examples/03 shows how to write the step).
- Any tool from the list: read `repo.stacks` first. Python and Node tools install as above; Go, Rust, .NET and Java
  tools need a release binary (examples/03 installs PhoneInfoga that way); Docker-only tools do not run on the desk.
