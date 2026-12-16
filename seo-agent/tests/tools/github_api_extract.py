"""Cut the four pull-request operations the content lane uses out of GitHub's REST API description.
Run with python -I; the description is data, nothing in it is executed."""
import json, sys
src, out, commit = sys.argv[1], sys.argv[2], sys.argv[3]
api = json.load(open(src, encoding="utf-8"))
WANT = {("/repos/{owner}/{repo}/pulls", "get"), ("/repos/{owner}/{repo}/pulls", "post"),
        ("/repos/{owner}/{repo}/pulls/{pull_number}", "get"), ("/repos/{owner}/{repo}/pulls/{pull_number}/files", "get")}

def deref(node):
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        assert ref.startswith("#/"), ref
        target = api
        for part in ref[2:].split("/"):
            target = target[part]
        node = target
    return node

def response_shape(schema, depth=0):
    """Of a response: which properties exist and which are required, two levels deep (enough to build an answer that is not made up)."""
    schema = deref(schema)
    if schema.get("type") == "array":
        return {"type": "array", "items": response_shape(schema["items"], depth)}
    out = {"type": schema.get("type"), "required": sorted(schema.get("required") or []), "properties": {}}
    for name, prop in (schema.get("properties") or {}).items():
        prop = deref(prop)
        entry = {"type": prop.get("type"), "nullable": bool(prop.get("nullable"))}
        if depth < 1 and prop.get("type") == "object" and prop.get("properties"):
            entry["required"] = sorted(prop.get("required") or [])
            entry["properties"] = {k: {"type": deref(v).get("type"), "nullable": bool(deref(v).get("nullable"))} for k, v in prop["properties"].items()}
        out["properties"][name] = entry
    return out

ops = {}
for path, method in sorted(WANT):
    op = api["paths"][path][method]
    params = []
    for p in op.get("parameters") or []:
        p = deref(p)
        schema = deref(p.get("schema") or {})
        params.append({"name": p["name"], "in": p["in"], "required": bool(p.get("required")), "type": schema.get("type"),
                       **({"enum": schema["enum"]} if "enum" in schema else {})})
    entry = {"operationId": op["operationId"], "parameters": params}
    if "requestBody" in op:
        body = deref(deref(op["requestBody"])["content"]["application/json"]["schema"])
        entry["requestBody"] = {"required": sorted(body.get("required") or []),
                                "properties": {k: {"type": deref(v).get("type"), **({"enum": deref(v)["enum"]} if "enum" in deref(v) else {})}
                                               for k, v in body["properties"].items()}}
    ok = next(code for code in op["responses"] if code.startswith("2"))
    entry["success"] = int(ok)
    entry["response"] = response_shape(deref(op["responses"][ok])["content"]["application/json"]["schema"])
    entry["other_responses"] = sorted(int(c) for c in op["responses"] if c != ok and c.isdigit())
    ops[f"{method.upper()} {path}"] = entry

json.dump({"source": "https://github.com/github/rest-api-description, descriptions/api.github.com/api.github.com.json",
           "commit": commit, "license": "MIT, Copyright (c) 2020 GitHub",
           "api_version_header": api["info"].get("version"), "note": "the four operations the content lane calls, cut out by tests/tools; nothing added",
           "operations": ops}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
print({k: (len(v["parameters"]), sorted(v.get("requestBody", {}).get("properties", {})), v["success"], v["other_responses"]) for k, v in ops.items()})
print(api["info"].get("version"), len(json.dumps(ops)))
