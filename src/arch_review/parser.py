"""Terraform HCL2 parser for extracting resources, references, and metadata."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

import hcl2

from arch_review.models import ParsedResource, ParsedStack

_REF_PATTERN = re.compile(r"\b(aws_[a-z0-9_]+)\.([a-zA-Z0-9_-]+)\b")


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def _normalize_hcl(obj: Any) -> Any:
    """Normalize python-hcl2 v4-v8 parsed structures (unquote string literals, drop __is_block__)."""
    if isinstance(obj, str):
        return _unquote(obj)
    if isinstance(obj, list):
        return [_normalize_hcl(item) for item in obj]
    if isinstance(obj, dict):
        return {
            _unquote(str(k)): _normalize_hcl(v)
            for k, v in obj.items()
            if k != "__is_block__"
        }
    return obj


def _extract_references(obj: Any) -> list[str]:
    """Extract referenced aws_* resource addresses from nested HCL attributes."""
    refs: set[str] = set()
    serialized = json.dumps(obj, default=str)
    for rtype, rname in _REF_PATTERN.findall(serialized):
        refs.add(f"{rtype}.{rname}")
    return sorted(refs)


def parse_terraform_files(files: dict[str, str]) -> ParsedStack:
    """Parse a mapping of {relative_filename: hcl_content} into a ParsedStack."""
    stack = ParsedStack(files=dict(files))

    for filename, content in sorted(files.items()):
        if not filename.endswith(".tf"):
            continue
        try:
            raw_parsed = hcl2.load(io.StringIO(content))
            parsed = _normalize_hcl(raw_parsed)
        except Exception as exc:
            stack.parse_errors.append(f"{filename}: {exc}")
            continue

        for block in parsed.get("resource", []):
            for rtype, instances in block.items():
                for rname, attrs in instances.items():
                    attr_dict = attrs if isinstance(attrs, dict) else {}
                    refs = [
                        ref
                        for ref in _extract_references(attr_dict)
                        if ref != f"{rtype}.{rname}"
                    ]
                    stack.resources.append(
                        ParsedResource(
                            resource_type=rtype,
                            name=rname,
                            file=filename,
                            attributes=attr_dict,
                            references=refs,
                        )
                    )

        for block in parsed.get("data", []):
            for dtype, instances in block.items():
                for dname, attrs in instances.items():
                    attr_dict = attrs if isinstance(attrs, dict) else {}
                    stack.data_sources.append(
                        ParsedResource(
                            resource_type=f"data.{dtype}",
                            name=dname,
                            file=filename,
                            attributes=attr_dict,
                            references=_extract_references(attr_dict),
                        )
                    )

        for block in parsed.get("variable", []):
            for vname in block.keys():
                stack.variables.append(vname)

        for block in parsed.get("module", []):
            for mname, attrs in block.items():
                stack.modules.append(
                    {
                        "name": mname,
                        "file": filename,
                        "source": attrs.get("source", "") if isinstance(attrs, dict) else "",
                    }
                )

    return stack


def load_terraform_dir(directory: str | Path) -> dict[str, str]:
    """Load all .tf files from a directory recursively (skipping .terraform)."""
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(f"Directory not found: {root}")
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*.tf")):
        if ".terraform" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        files[rel] = path.read_text(encoding="utf-8")
    return files
