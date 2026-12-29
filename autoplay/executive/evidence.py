"""Independent read-back. No imports from the renderer or execution loop."""
import hashlib
import json
import re
from pathlib import Path


def inspect(source: Path, folder: Path, key: str, stage: int) -> dict:
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    start, = [i for i, s in enumerate(lines) if s.startswith("# "+key+" ")]
    end = next((j for j in range(start+1, len(lines)) if lines[j].startswith("# ")), len(lines))
    expected = "\n".join(lines[start:end]).rstrip()+"\n"
    names = [key+".md", key+".json"][:stage]
    result = {}
    for name in names:
        path = folder/name
        if path.is_symlink() or path.resolve().parent != folder.resolve():
            raise ValueError("untrusted output")
        data = path.read_bytes()
        result[name] = hashlib.sha256(data).hexdigest()
        if name.endswith(".md"):
            if data.decode("utf8") != expected:
                raise ValueError("section mismatch")
        else:
            actual = json.loads(data)
            expected_tasks = [s[2:] for s in lines[start:end] if s.startswith("- "+key+".")]
            ids = [s.split()[0] for s in expected_tasks]
            if not ids or len(set(ids)) != len(ids):
                raise ValueError("missing or duplicate task")
            if actual != dict(id=key,title=lines[start][2:],tasks=expected_tasks,
                              source_line=start+1,sha256=result[key+".md"]):
                raise ValueError("index mismatch")
    return result

