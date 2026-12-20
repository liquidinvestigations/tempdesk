# Example: does this image carry Content Credentials (C2PA), and what do they say?

Subject: the public C2PA test image `CA.jpg` from github.com/contentauth/c2pa-rs (sdk/tests/fixtures), and
the EXIF sample `DSCN0010.jpg` as a file without credentials. Run on 2026-12-19. Outputs are real, trimmed.

## Question

A press office published an image and says it is "verified with Content Credentials". What does the
manifest say about its origin and edits, and is the signature trusted?

## Plan

1. `media.py meta` to see if a C2PA block (JUMBF) is present at all.
2. `c2patool FILE` to read the manifest: claim generator, ingredients, actions, signer, validation.
3. Compare with the claim; record the signer and the validation status.

## Commands

```bash
M=/home/desk/.openinterpreter/skills/osint-media-forensics/scripts/media.py
export OSINT_CASE=/home/desk/Desktop/press-image-check     # made with evidence.py init "press image check"
curl -sL -o $OSINT_CASE/sources/CA.jpg https://raw.githubusercontent.com/contentauth/c2pa-rs/main/sdk/tests/fixtures/CA.jpg
python3 -I $M meta $OSINT_CASE/sources/CA.jpg
c2patool $OSINT_CASE/sources/CA.jpg > $OSINT_CASE/sources/CA.c2pa.json
python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); m=d["manifests"][d["active_manifest"]]
print(m["claim_generator"], [i["title"] for i in m.get("ingredients", [])], m["signature_info"])
print([a["data"] for a in m["assertions"] if a["label"].startswith("c2pa.actions")])
print(d.get("validation_status"))' $OSINT_CASE/sources/CA.c2pa.json
c2patool $OSINT_CASE/sources/DSCN0010.jpg
```

## Output (trimmed)

```
media.py meta CA.jpg -> "segments": ["APP0:JFIF", "APP11:JUMBF(C2PA?)", "APP11:JUMBF(C2PA?)", ...],
  "c2pa_jumbf_present": true, "note": "No EXIF. ..."

make_test_images/0.33.1 c2pa-rs/0.33.1 ['A.jpg']
{'alg': 'Ps256', 'issuer': 'C2PA Test Signing Cert', 'common_name': 'C2PA Signer', 'time': '2024-08-06T21:53:37+00:00'}
[{'actions': [{'action': 'c2pa.opened', ...}, {'action': 'c2pa.color_adjustments', 'parameters': {'name': 'brightnesscontrast'}}]}]
[{'code': 'signingCredential.untrusted', 'explanation': 'signing certificate untrusted'}]

c2patool DSCN0010.jpg -> Error: No claim found
```

## Interpretation

- `CA.jpg` has a manifest. It says the image was made from an ingredient `A.jpg`, which was opened and
  had its brightness/contrast adjusted, by the tool `make_test_images`, signed on 2024-08-06.
- The signer is "C2PA Test Signing Cert" and the validation status is `signingCredential.untrusted`: the
  manifest is intact, but the certificate is not on a trust list. A credential is only as good as its
  signer. Report who signed, not "verified".
- The manifest lists the edits that the signing tool recorded. Edits made by tools that do not write C2PA
  are not listed, and taking a screenshot removes the manifest entirely.
- `DSCN0010.jpg` has no manifest ("No claim found"). This is normal: most photos have none. Absence says
  nothing about authenticity.

## notes.md

```
- CA.jpg: C2PA manifest present. Generator make_test_images/c2pa-rs 0.33.1; ingredient A.jpg; actions:
  opened, color_adjustments (brightnesscontrast). Signed 2024-08-06 by "C2PA Test Signing Cert":
  validation signingCredential.untrusted. Full manifest: sources/CA.c2pa.json.
```

## report.md

```
The image carries a Content Credentials manifest stating that it was derived from another image and
adjusted for brightness and contrast; the manifest is signed with a test certificate that is not on a
trust list, so the signer cannot be confirmed (c2patool 0.27.23, manifest saved as CA.c2pa.json).
```

## Pitfalls

- `media.py` only detects the C2PA block; it does not validate it. Use `c2patool` (or
  contentcredentials.org/verify in Firefox) for the content and the validation status.
- Save the full manifest JSON into `sources/` and add it to the ledger: it is the evidence, not your summary.
