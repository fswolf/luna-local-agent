"""A pretend language server for tests/test_code_tools.py: speaks enough LSP
over stdin/stdout to answer the questions core/lsp.py asks, about one
made-up function, `greet`, defined on line 1 of a.py and used on line 3
of b.py. On opening a file it asks the client for its configuration first
(a server's own request, which the client has to answer) and then
reports one error in b.py."""
import json
import sys


def read():
    length = None
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            sys.exit(0)
        line = line.strip()
        if not line:
            break
        if line.lower().startswith(b"content-length:"):
            length = int(line.split(b":", 1)[1])
    return json.loads(sys.stdin.buffer.read(length))


def send(msg):
    data = json.dumps(msg).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
    sys.stdout.buffer.flush()


root = ""
later = []                                       # what came in while waiting for the client's answer
while True:
    msg = later.pop(0) if later else read()
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if method == "initialize":
        root = params["rootUri"]
        send({"jsonrpc": "2.0", "id": mid, "result": {"capabilities": {"definitionProvider": True}}})
    elif method == "textDocument/didOpen":
        uri = params["textDocument"]["uri"]
        send({"jsonrpc": "2.0", "id": 900, "method": "workspace/configuration", "params": {"items": [{}]}})
        while True:                              # no report until the client has answered
            reply = read()
            if reply.get("id") == 900 and "method" not in reply:
                break
            later.append(reply)
        diags = []
        if uri.endswith("b.py"):
            diags = [{"range": {"start": {"line": 3, "character": 0}, "end": {"line": 3, "character": 5}},
                      "severity": 1, "message": "nope is not defined", "source": "fake"},
                     {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 1}},
                      "severity": 2, "message": "unused import", "source": "fake"}]
        send({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics", "params": {"uri": uri, "diagnostics": diags}})
    elif method == "workspace/symbol":
        found = [{"name": "greet", "kind": 12, "location": {"uri": root + "/a.py",
                  "range": {"start": {"line": 0, "character": 4}, "end": {"line": 0, "character": 9}}}}]
        send({"jsonrpc": "2.0", "id": mid, "result": [s for s in found if params["query"] in s["name"]]})
    elif method == "textDocument/references":
        send({"jsonrpc": "2.0", "id": mid, "result": [
            {"uri": root + "/a.py", "range": {"start": {"line": 0, "character": 4}, "end": {"line": 0, "character": 9}}},
            {"uri": root + "/b.py", "range": {"start": {"line": 2, "character": 0}, "end": {"line": 2, "character": 5}}}]})
    elif method == "textDocument/documentSymbol" and not params["textDocument"]["uri"].endswith("/a.py"):
        send({"jsonrpc": "2.0", "id": mid, "result": []})       # it only knows a.py
    elif method == "textDocument/documentSymbol":
        send({"jsonrpc": "2.0", "id": mid, "result": [
            {"name": "greet", "kind": 12, "range": {"start": {"line": 0, "character": 0}, "end": {"line": 1, "character": 0}},
             "selectionRange": {"start": {"line": 0, "character": 4}, "end": {"line": 0, "character": 9}},
             "children": [{"name": "who", "kind": 13, "range": {"start": {"line": 0, "character": 10},
                                                                 "end": {"line": 0, "character": 13}}}]}]})
    elif method == "shutdown":
        send({"jsonrpc": "2.0", "id": mid, "result": None})
    elif method == "exit":
        sys.exit(0)
    elif mid is not None:
        send({"jsonrpc": "2.0", "id": mid, "result": None})
