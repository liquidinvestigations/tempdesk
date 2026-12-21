#!/usr/bin/env python3
"""One tool call to a desk MCP server over stdio: mcpcall.py SERVER-BINARY TOOL 'JSON-ARGS'. Prints the text result."""
import json, subprocess, sys
p = subprocess.Popen([sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)
def rpc(i, m, params):
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": params}) + "\n"); p.stdin.flush()
    for line in p.stdout:
        msg = json.loads(line)
        if msg.get("id") == i:
            return msg
rpc(0, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}})
p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n"); p.stdin.flush()
r = rpc(1, "tools/call", {"name": sys.argv[2], "arguments": json.loads(sys.argv[3])})
print("".join(c.get("text", "") for c in r.get("result", {}).get("content", [])) or json.dumps(r))
p.terminate()
