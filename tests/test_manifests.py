"""Unit tests for JS/TS, Python, Rust, and Go manifest & lockfile parsers."""

from __future__ import annotations

from boycott_claude.manifests import (
    parse_cargo_toml,
    parse_go_mod,
    parse_package_json,
    parse_package_lock_json,
    parse_pnpm_lock_yaml,
    parse_pyproject_toml,
    parse_requirements_txt,
    parse_toml_package_lock,
)


def test_parse_package_json_scopes() -> None:
    text = """
    {
      "name": "@example/my-lib",
      "dependencies": { "@anthropic-ai/sdk": "^0.30.0", "zod": "^3.23.0" },
      "optionalDependencies": { "@ai-sdk/anthropic": "^1.0.0" },
      "devDependencies": { "vitest": "^2.0.0" }
    }
    """
    deps, pub = parse_package_json(text, "package.json")
    assert pub is not None and pub.ecosystem == "npm" and pub.name == "@example/my-lib"
    by_name = {d.name: d.scope for d in deps}
    assert by_name["@anthropic-ai/sdk"] == "required"
    assert by_name["@ai-sdk/anthropic"] == "optional"
    assert by_name["vitest"] == "dev"


def test_parse_package_lock_v3() -> None:
    text = """
    {
      "lockfileVersion": 3,
      "packages": {
        "": { "name": "app" },
        "node_modules/wrapper": { "version": "1.0.0" },
        "node_modules/wrapper/node_modules/@anthropic-ai/sdk": { "version": "0.31.0" },
        "node_modules/jest": { "version": "29.0.0", "dev": true }
      }
    }
    """
    deps = parse_package_lock_json(text, "package-lock.json")
    names = {(d.name, d.scope, d.is_transitive) for d in deps}
    assert ("@anthropic-ai/sdk", "required", True) in names
    assert ("jest", "dev", True) in names


def test_parse_pnpm_lock() -> None:
    text = """
    lockfileVersion: '9.0'
    packages:
      '@anthropic-ai/sdk@0.32.0':
        resolution: {integrity: sha512-abc}
      'lodash@4.17.21':
        resolution: {integrity: sha512-def}
    """
    deps = parse_pnpm_lock_yaml(text, "pnpm-lock.yaml")
    names = {d.name for d in deps}
    assert "@anthropic-ai/sdk" in names
    assert "lodash" in names


def test_parse_pyproject_toml_pep621_and_groups() -> None:
    text = """
    [project]
    name = "My_Cool_Lib"
    dependencies = ["httpx>=0.27", "pydantic>=2"]

    [project.optional-dependencies]
    anthropic = ["anthropic>=0.40.0"]
    dev = ["pytest>=8.0"]

    [dependency-groups]
    lint = ["ruff>=0.6"]
    """
    deps, pub = parse_pyproject_toml(text, "pyproject.toml")
    assert pub is not None and pub.name == "my-cool-lib"
    by_name = {d.name: d.scope for d in deps}
    assert by_name["httpx"] == "required"
    assert by_name["anthropic"] == "optional"
    assert by_name["pytest"] == "dev"
    assert by_name["ruff"] == "dev"


def test_parse_pyproject_toml_hatch_dynamic_hooks() -> None:
    text = """
    [project]
    name = "pydantic-ai-slim"

    [tool.hatch.metadata.hooks.uv-dynamic-versioning]
    dependencies = ["httpx>=0.27"]

    [tool.hatch.metadata.hooks.uv-dynamic-versioning.optional-dependencies]
    anthropic = ["anthropic>=1.15.0,<3"]
    dev = ["pytest>=8.0"]
    """
    deps, pub = parse_pyproject_toml(text, "pydantic_ai_slim/pyproject.toml")
    assert pub is not None and pub.name == "pydantic-ai-slim"
    by_name = {d.name: d.scope for d in deps}
    assert by_name["httpx"] == "required"
    assert by_name["anthropic"] == "optional"
    assert by_name["pytest"] == "dev"


def test_parse_requirements_txt_and_uv_lock() -> None:
    req_deps = parse_requirements_txt("anthropic==0.40.0 # sdk\n-r base.txt\nrequests>=2\n", "requirements.txt")
    assert {d.name for d in req_deps} == {"anthropic", "requests"}
    assert all(d.scope == "required" for d in req_deps)

    dev_deps = parse_requirements_txt("pytest>=8\n", "requirements-dev.txt")
    assert dev_deps[0].scope == "dev"

    lock = """
    [[package]]
    name = "anthropic"
    version = "0.40.0"
    """
    lock_deps = parse_toml_package_lock(lock, "uv.lock", "pypi")
    assert lock_deps[0].name == "anthropic" and lock_deps[0].is_transitive is True


def test_parse_cargo_toml_and_go_mod() -> None:
    cargo = """
    [package]
    name = "my_crate"

    [dependencies]
    serde = "1.0"
    anthropic_sdk = { version = "0.2", optional = true }

    [dev-dependencies]
    tokio = "1"
    """
    cdeps, cpub = parse_cargo_toml(cargo, "Cargo.toml")
    assert cpub is not None and cpub.name == "my-crate"
    c_map = {d.name: d.scope for d in cdeps}
    assert c_map["serde"] == "required"
    assert c_map["anthropic-sdk"] == "optional"
    assert c_map["tokio"] == "dev"

    unpub_cargo = """
    [package]
    name = "internal_ignore"
    publish = false
    """
    _, unpub = parse_cargo_toml(unpub_cargo, "crates/ignore/Cargo.toml")
    assert unpub is None

    gomod = """
    module github.com/acme/service

    require (
        github.com/gin-gonic/gin v1.10.0
        github.com/anthropics/anthropic-sdk-go v0.2.0 // indirect
    )
    """
    gdeps, gpub = parse_go_mod(gomod, "go.mod")
    assert gpub is not None and gpub.name == "github.com/acme/service"
    g_map = {d.name: d.is_transitive for d in gdeps}
    assert g_map["github.com/gin-gonic/gin"] is False
    assert g_map["github.com/anthropics/anthropic-sdk-go"] is True
