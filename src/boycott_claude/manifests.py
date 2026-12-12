"""Static manifest and lockfile parsers for JS/TS, Python, Rust, and Go."""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from packaging.requirements import InvalidRequirement, Requirement

from boycott_claude.models import PublishedPackage

DEV_GROUP_NAMES = frozenset(
    {"dev", "test", "tests", "testing", "lint", "docs", "doc", "typing", "ci", "bench", "build"}
)

IGNORED_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "target",
        "dist",
        "build",
        "vendor",
        ".next",
        ".nuxt",
        ".pytest_cache",
        ".mypy_cache",
    }
)


@dataclass(frozen=True)
class ParsedDependency:
    ecosystem: str  # "npm" | "pypi" | "cargo" | "go"
    name: str
    scope: str  # "required" | "optional" | "dev"
    manifest_path: str
    version: str = ""
    is_transitive: bool = False


def normalize_package_name(ecosystem: str, name: str) -> str:
    """Normalize package names per ecosystem conventions."""
    cleaned = name.strip()
    eco = ecosystem.lower()
    if eco == "pypi":
        return re.sub(r"[-_.]+", "-", cleaned).lower()
    if eco == "cargo":
        return cleaned.lower().replace("_", "-")
    if eco == "npm":
        return cleaned.lower()
    if eco == "go":
        return cleaned
    return cleaned.lower()


def _parse_pep508_name(spec: str) -> tuple[str, str] | None:
    """Parse a PEP 508 requirement string and return (normalized_name, version_spec)."""
    line = spec.strip()
    if not line or line.startswith("#") or line.startswith("-"):
        return None
    # Strip inline comments
    if " #" in line:
        line = line.split(" #", 1)[0].strip()
    try:
        req = Requirement(line)
        return normalize_package_name("pypi", req.name), str(req.specifier)
    except InvalidRequirement:
        # Fallback for loose requirement lines like `pkg==1.0` or `pkg @ git+...`
        match = re.match(r"^([A-Za-z0-9_.\-]+)", line)
        if not match:
            return None
        return normalize_package_name("pypi", match.group(1)), ""


def parse_package_json(text: str, path: str) -> tuple[list[ParsedDependency], PublishedPackage | None]:
    deps: list[ParsedDependency] = []
    published: PublishedPackage | None = None
    try:
        data = json.loads(text)
    except ValueError:
        return deps, published
    if not isinstance(data, dict):
        return deps, published

    pkg_name = data.get("name")
    if isinstance(pkg_name, str) and pkg_name.strip() and not data.get("private"):
        published = PublishedPackage(ecosystem="npm", name=normalize_package_name("npm", pkg_name))

    section_scopes = (
        ("dependencies", "required"),
        ("optionalDependencies", "optional"),
        ("peerDependencies", "optional"),
        ("devDependencies", "dev"),
    )
    for section, scope in section_scopes:
        mapping = data.get(section)
        if isinstance(mapping, dict):
            for name, ver in mapping.items():
                if isinstance(name, str) and name.strip():
                    deps.append(
                        ParsedDependency(
                            ecosystem="npm",
                            name=normalize_package_name("npm", name),
                            scope=scope,
                            manifest_path=path,
                            version=str(ver or ""),
                            is_transitive=False,
                        )
                    )
    return deps, published


def parse_package_lock_json(text: str, path: str) -> list[ParsedDependency]:
    deps: list[ParsedDependency] = []
    try:
        data = json.loads(text)
    except ValueError:
        return deps
    if not isinstance(data, dict):
        return deps

    seen: set[tuple[str, str]] = set()
    packages = data.get("packages")
    if isinstance(packages, dict):
        for pkg_path, meta in packages.items():
            if not pkg_path or not isinstance(meta, dict):
                continue
            if "node_modules/" not in pkg_path:
                continue
            name = pkg_path.rsplit("node_modules/", 1)[-1]
            if not name:
                continue
            norm = normalize_package_name("npm", name)
            scope = "dev" if meta.get("dev") else ("optional" if meta.get("optional") else "required")
            # Depth > 1 if nested node_modules; lockfile entries still tagged transitive=True
            key = (norm, scope)
            if key in seen:
                continue
            seen.add(key)
            deps.append(
                ParsedDependency(
                    ecosystem="npm",
                    name=norm,
                    scope=scope,
                    manifest_path=path,
                    version=str(meta.get("version") or ""),
                    is_transitive=True,
                )
            )
        return deps

    # Lockfile v1 fallback
    def _walk_v1(node: dict[str, Any]) -> None:
        for name, meta in node.items():
            if not isinstance(meta, dict):
                continue
            norm = normalize_package_name("npm", name)
            scope = "dev" if meta.get("dev") else ("optional" if meta.get("optional") else "required")
            key = (norm, scope)
            if key not in seen:
                seen.add(key)
                deps.append(
                    ParsedDependency(
                        ecosystem="npm",
                        name=norm,
                        scope=scope,
                        manifest_path=path,
                        version=str(meta.get("version") or ""),
                        is_transitive=True,
                    )
                )
            nested = meta.get("dependencies")
            if isinstance(nested, dict):
                _walk_v1(nested)

    top_deps = data.get("dependencies")
    if isinstance(top_deps, dict):
        _walk_v1(top_deps)
    return deps


def parse_pnpm_lock_yaml(text: str, path: str) -> list[ParsedDependency]:
    deps: list[ParsedDependency] = []
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return deps
    if not isinstance(data, dict):
        return deps

    seen: set[str] = set()
    for section in ("packages", "snapshots"):
        entries = data.get(section)
        if not isinstance(entries, dict):
            continue
        for raw_key, meta in entries.items():
            if not isinstance(raw_key, str):
                continue
            # Formats: "/@scope/pkg@1.0.0", "@scope/pkg@1.0.0(peer)", "/pkg/1.0.0"
            key = raw_key.lstrip("/").split("(", 1)[0]
            if key.startswith("@"):
                at_idx = key.find("@", 1)
                name = key[:at_idx] if at_idx != -1 else key
            else:
                at_idx = key.find("@")
                if at_idx != -1:
                    name = key[:at_idx]
                else:
                    name = key.split("/", 1)[0]
            if not name:
                continue
            norm = normalize_package_name("npm", name)
            if norm in seen:
                continue
            seen.add(norm)
            scope = "dev" if isinstance(meta, dict) and meta.get("dev") else "required"
            deps.append(
                ParsedDependency(
                    ecosystem="npm",
                    name=norm,
                    scope=scope,
                    manifest_path=path,
                    is_transitive=True,
                )
            )
    return deps


def parse_yarn_lock(text: str, path: str) -> list[ParsedDependency]:
    deps: list[ParsedDependency] = []
    seen: set[str] = set()
    # Matches top-level entry headers like `"@anthropic-ai/sdk@^0.30.0":` or `lodash@^4.17.21:`
    header_re = re.compile(r'^"?(@?[A-Za-z0-9._\-]+(?:/[A-Za-z0-9._\-]+)?)@[^:\n]+', re.MULTILINE)
    for match in header_re.finditer(text):
        raw_name = match.group(1)
        if raw_name in ("__metadata",):
            continue
        norm = normalize_package_name("npm", raw_name)
        if norm not in seen:
            seen.add(norm)
            deps.append(
                ParsedDependency(
                    ecosystem="npm",
                    name=norm,
                    scope="required",
                    manifest_path=path,
                    is_transitive=True,
                )
            )
    return deps


def parse_pyproject_toml(text: str, path: str) -> tuple[list[ParsedDependency], PublishedPackage | None]:
    deps: list[ParsedDependency] = []
    published: PublishedPackage | None = None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return deps, published

    project = data.get("project")
    if isinstance(project, dict):
        name = project.get("name")
        if isinstance(name, str) and name.strip():
            published = PublishedPackage(ecosystem="pypi", name=normalize_package_name("pypi", name))

        for spec in project.get("dependencies") or []:
            if isinstance(spec, str):
                parsed = _parse_pep508_name(spec)
                if parsed:
                    deps.append(
                        ParsedDependency(
                            ecosystem="pypi",
                            name=parsed[0],
                            scope="required",
                            manifest_path=path,
                            version=parsed[1],
                        )
                    )

        opt_deps = project.get("optional-dependencies")
        if isinstance(opt_deps, dict):
            for group, specs in opt_deps.items():
                scope = "dev" if group.lower() in DEV_GROUP_NAMES else "optional"
                if isinstance(specs, list):
                    for spec in specs:
                        if isinstance(spec, str):
                            parsed = _parse_pep508_name(spec)
                            if parsed:
                                deps.append(
                                    ParsedDependency(
                                        ecosystem="pypi",
                                        name=parsed[0],
                                        scope=scope,
                                        manifest_path=path,
                                        version=parsed[1],
                                    )
                                )

    dep_groups = data.get("dependency-groups")
    if isinstance(dep_groups, dict):
        for specs in dep_groups.values():
            if isinstance(specs, list):
                for spec in specs:
                    if isinstance(spec, str):
                        parsed = _parse_pep508_name(spec)
                        if parsed:
                            deps.append(
                                ParsedDependency(
                                    ecosystem="pypi",
                                    name=parsed[0],
                                    scope="dev",
                                    manifest_path=path,
                                    version=parsed[1],
                                )
                            )

    # Hatch dynamic metadata hooks (e.g., [tool.hatch.metadata.hooks.uv-dynamic-versioning])
    hatch_hooks = (((data.get("tool") or {}).get("hatch") or {}).get("metadata") or {}).get("hooks")
    if isinstance(hatch_hooks, dict):
        for hook_cfg in hatch_hooks.values():
            if not isinstance(hook_cfg, dict):
                continue
            for spec in hook_cfg.get("dependencies") or []:
                if isinstance(spec, str):
                    parsed = _parse_pep508_name(spec)
                    if parsed:
                        deps.append(
                            ParsedDependency(
                                ecosystem="pypi",
                                name=parsed[0],
                                scope="required",
                                manifest_path=path,
                                version=parsed[1],
                            )
                        )
            h_opt = hook_cfg.get("optional-dependencies")
            if isinstance(h_opt, dict):
                for group, specs in h_opt.items():
                    scope = "dev" if group.lower() in DEV_GROUP_NAMES else "optional"
                    if isinstance(specs, list):
                        for spec in specs:
                            if isinstance(spec, str):
                                parsed = _parse_pep508_name(spec)
                                if parsed:
                                    deps.append(
                                        ParsedDependency(
                                            ecosystem="pypi",
                                            name=parsed[0],
                                            scope=scope,
                                            manifest_path=path,
                                            version=parsed[1],
                                        )
                                    )

    poetry = (data.get("tool") or {}).get("poetry")
    if isinstance(poetry, dict):
        if published is None and isinstance(poetry.get("name"), str):
            published = PublishedPackage(
                ecosystem="pypi",
                name=normalize_package_name("pypi", poetry["name"]),
            )
        pdeps = poetry.get("dependencies")
        if isinstance(pdeps, dict):
            for pkg, spec in pdeps.items():
                if pkg.lower() == "python":
                    continue
                is_opt = isinstance(spec, dict) and bool(spec.get("optional"))
                ver = spec.get("version", "") if isinstance(spec, dict) else str(spec)
                deps.append(
                    ParsedDependency(
                        ecosystem="pypi",
                        name=normalize_package_name("pypi", pkg),
                        scope="optional" if is_opt else "required",
                        manifest_path=path,
                        version=str(ver),
                    )
                )
        pdev = poetry.get("dev-dependencies")
        if isinstance(pdev, dict):
            for pkg, spec in pdev.items():
                deps.append(
                    ParsedDependency(
                        ecosystem="pypi",
                        name=normalize_package_name("pypi", pkg),
                        scope="dev",
                        manifest_path=path,
                        version=str(spec) if not isinstance(spec, dict) else str(spec.get("version", "")),
                    )
                )
        pgroups = poetry.get("group")
        if isinstance(pgroups, dict):
            for group_name, group_data in pgroups.items():
                if not isinstance(group_data, dict):
                    continue
                scope = "dev" if group_name.lower() in DEV_GROUP_NAMES else "optional"
                gdeps = group_data.get("dependencies")
                if isinstance(gdeps, dict):
                    for pkg, spec in gdeps.items():
                        deps.append(
                            ParsedDependency(
                                ecosystem="pypi",
                                name=normalize_package_name("pypi", pkg),
                                scope=scope,
                                manifest_path=path,
                                version=str(spec) if not isinstance(spec, dict) else str(spec.get("version", "")),
                            )
                        )

    return deps, published


def parse_requirements_txt(text: str, path: str) -> list[ParsedDependency]:
    deps: list[ParsedDependency] = []
    lower_name = Path(path).name.lower()
    scope = "dev" if any(tok in lower_name for tok in ("dev", "test", "doc", "lint")) else "required"
    for line in text.splitlines():
        parsed = _parse_pep508_name(line)
        if parsed:
            deps.append(
                ParsedDependency(
                    ecosystem="pypi",
                    name=parsed[0],
                    scope=scope,
                    manifest_path=path,
                    version=parsed[1],
                )
            )
    return deps


def parse_toml_package_lock(text: str, path: str, ecosystem: str) -> list[ParsedDependency]:
    """Parse `uv.lock`, `poetry.lock`, or `Cargo.lock` [[package]] entries."""
    deps: list[ParsedDependency] = []
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return deps
    packages = data.get("package")
    if not isinstance(packages, list):
        return deps
    seen: set[str] = set()
    for pkg in packages:
        if not isinstance(pkg, dict) or not isinstance(pkg.get("name"), str):
            continue
        norm = normalize_package_name(ecosystem, pkg["name"])
        if norm in seen:
            continue
        seen.add(norm)
        deps.append(
            ParsedDependency(
                ecosystem=ecosystem,
                name=norm,
                scope="required",
                manifest_path=path,
                version=str(pkg.get("version") or ""),
                is_transitive=True,
            )
        )
    return deps


def parse_cargo_toml(text: str, path: str) -> tuple[list[ParsedDependency], PublishedPackage | None]:
    deps: list[ParsedDependency] = []
    published: PublishedPackage | None = None
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return deps, published

    pkg = data.get("package")
    if (
        isinstance(pkg, dict)
        and isinstance(pkg.get("name"), str)
        and pkg.get("publish") is not False
        and pkg.get("publish") != []
    ):
        published = PublishedPackage(
            ecosystem="cargo",
            name=normalize_package_name("cargo", pkg["name"]),
        )

    def _collect_table(table: Any, default_scope: str) -> None:
        if not isinstance(table, dict):
            return
        for raw_name, spec in table.items():
            crate_name = raw_name
            scope = default_scope
            version = ""
            if isinstance(spec, dict):
                if isinstance(spec.get("package"), str):
                    crate_name = spec["package"]
                if spec.get("optional"):
                    scope = "optional"
                version = str(spec.get("version") or "")
            elif isinstance(spec, str):
                version = spec
            deps.append(
                ParsedDependency(
                    ecosystem="cargo",
                    name=normalize_package_name("cargo", crate_name),
                    scope=scope,
                    manifest_path=path,
                    version=version,
                )
            )

    _collect_table(data.get("dependencies"), "required")
    _collect_table(data.get("dev-dependencies"), "dev")
    _collect_table(data.get("build-dependencies"), "dev")
    workspace = data.get("workspace")
    if isinstance(workspace, dict):
        _collect_table(workspace.get("dependencies"), "required")
    targets = data.get("target")
    if isinstance(targets, dict):
        for target_cfg in targets.values():
            if isinstance(target_cfg, dict):
                _collect_table(target_cfg.get("dependencies"), "required")
                _collect_table(target_cfg.get("dev-dependencies"), "dev")

    return deps, published


def parse_go_mod(text: str, path: str) -> tuple[list[ParsedDependency], PublishedPackage | None]:
    deps: list[ParsedDependency] = []
    published: PublishedPackage | None = None
    in_require_block = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue

        if line.startswith("module "):
            mod_path = line.split()[1].strip('"')
            published = PublishedPackage(ecosystem="go", name=normalize_package_name("go", mod_path))
            continue

        if line.startswith("require ("):
            in_require_block = True
            continue
        if in_require_block and line == ")":
            in_require_block = False
            continue

        is_indirect = "// indirect" in raw_line
        code_part = line.split("//", 1)[0].strip()
        if not code_part:
            continue

        if code_part.startswith("require "):
            parts = code_part[len("require ") :].strip().split()
            if len(parts) >= 2:
                deps.append(
                    ParsedDependency(
                        ecosystem="go",
                        name=normalize_package_name("go", parts[0].strip('"')),
                        scope="required",
                        manifest_path=path,
                        version=parts[1],
                        is_transitive=is_indirect,
                    )
                )
        elif in_require_block:
            parts = code_part.split()
            if len(parts) >= 2:
                deps.append(
                    ParsedDependency(
                        ecosystem="go",
                        name=normalize_package_name("go", parts[0].strip('"')),
                        scope="required",
                        manifest_path=path,
                        version=parts[1],
                        is_transitive=is_indirect,
                    )
                )

    return deps, published


def parse_go_sum(text: str, path: str) -> list[ParsedDependency]:
    deps: list[ParsedDependency] = []
    seen: set[str] = set()
    for raw_line in text.splitlines():
        parts = raw_line.strip().split()
        if len(parts) >= 2:
            mod = normalize_package_name("go", parts[0])
            if mod not in seen:
                seen.add(mod)
                deps.append(
                    ParsedDependency(
                        ecosystem="go",
                        name=mod,
                        scope="required",
                        manifest_path=path,
                        version=parts[1].removesuffix("/go.mod"),
                        is_transitive=True,
                    )
                )
    return deps


def parse_manifest_content(
    path: str,
    text: str,
) -> tuple[list[ParsedDependency], PublishedPackage | None]:
    """Dispatch parser by manifest or lockfile basename."""
    name = Path(path).name
    lower = name.lower()

    if lower == "package.json":
        return parse_package_json(text, path)
    if lower == "package-lock.json":
        return parse_package_lock_json(text, path), None
    if lower == "pnpm-lock.yaml":
        return parse_pnpm_lock_yaml(text, path), None
    if lower == "yarn.lock":
        return parse_yarn_lock(text, path), None
    if lower == "pyproject.toml":
        return parse_pyproject_toml(text, path)
    if re.match(r"^requirements.*\.txt$", lower):
        return parse_requirements_txt(text, path), None
    if lower in ("uv.lock", "poetry.lock"):
        return parse_toml_package_lock(text, path, "pypi"), None
    if lower == "cargo.toml":
        return parse_cargo_toml(text, path)
    if lower == "cargo.lock":
        return parse_toml_package_lock(text, path, "cargo"), None
    if lower == "go.mod":
        return parse_go_mod(text, path)
    if lower == "go.sum":
        return parse_go_sum(text, path), None
    return [], None


def is_supported_manifest(path: str, *, include_lockfiles: bool = False) -> bool:
    """Return True if path is a supported package manifest (and optionally lockfile)."""
    lower = Path(path).name.lower()
    if lower in ("package.json", "pyproject.toml", "cargo.toml", "go.mod"):
        return True
    if re.match(r"^requirements.*\.txt$", lower):
        return True
    if include_lockfiles and lower in (
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "uv.lock",
        "poetry.lock",
        "cargo.lock",
        "go.sum",
    ):
        return True
    return False


def scan_local_project_manifests(root: Path) -> tuple[list[str], list[ParsedDependency], list[PublishedPackage]]:
    """Walk a local project directory and parse all supported manifests and lockfiles."""
    scanned: list[str] = []
    all_deps: list[ParsedDependency] = []
    published: list[PublishedPackage] = []

    for dirpath, dirnames, filenames in root.walk():
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        rel_dir = dirpath.relative_to(root)
        # Avoid recursing deeply into nested examples/fixtures beyond depth 3
        if len(rel_dir.parts) > 3:
            dirnames[:] = []
            continue

        for fname in sorted(filenames):
            full_path = dirpath / fname
            rel_path = str(full_path.relative_to(root))
            if not is_supported_manifest(rel_path, include_lockfiles=True):
                continue
            try:
                text = full_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            scanned.append(rel_path)
            deps, pub = parse_manifest_content(rel_path, text)
            all_deps.extend(deps)
            if pub is not None:
                published.append(pub)

    return scanned, all_deps, published
