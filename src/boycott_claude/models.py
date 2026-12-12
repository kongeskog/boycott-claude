"""Typed data models for evidence, scores, and index artifacts."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from boycott_claude.config import SCHEMA_VERSION


@dataclass
class MatchedContributor:
    login: str
    commits: int
    commit_share: float
    match_reason: str
    company: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MatchedContributor:
        return cls(
            login=str(data["login"]),
            commits=int(data["commits"]),
            commit_share=float(data["commit_share"]),
            match_reason=str(data["match_reason"]),
            company=data.get("company"),
        )


@dataclass
class AttributionEvidence:
    is_anthropic_org: bool = False
    owner_login: str = ""
    recent_commits_sampled: int = 0
    recent_claude_commits: int = 0
    recent_claude_commit_ratio: float = 0.0
    recent_claude_commit_shas: list[str] = field(default_factory=list)
    recent_staff_commits: int = 0
    recent_staff_commit_ratio: float = 0.0
    total_commits_default_branch: int = 0
    all_time_claude_commits: int = 0
    total_merged_prs: int = 0
    merged_claude_prs: int = 0
    merged_claude_pr_ratio: float = 0.0
    top_contributors_total_commits: int = 0
    matched_staff_contributors: list[MatchedContributor] = field(default_factory=list)
    staff_contributor_share: float = 0.0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AttributionEvidence:
        return cls(
            is_anthropic_org=bool(data.get("is_anthropic_org", False)),
            owner_login=str(data.get("owner_login", "")),
            recent_commits_sampled=int(data.get("recent_commits_sampled", 0)),
            recent_claude_commits=int(data.get("recent_claude_commits", 0)),
            recent_claude_commit_ratio=float(data.get("recent_claude_commit_ratio", 0.0)),
            recent_claude_commit_shas=list(data.get("recent_claude_commit_shas", [])),
            recent_staff_commits=int(data.get("recent_staff_commits", 0)),
            recent_staff_commit_ratio=float(data.get("recent_staff_commit_ratio", 0.0)),
            total_commits_default_branch=int(data.get("total_commits_default_branch", 0)),
            all_time_claude_commits=int(data.get("all_time_claude_commits", 0)),
            total_merged_prs=int(data.get("total_merged_prs", 0)),
            merged_claude_prs=int(data.get("merged_claude_prs", 0)),
            merged_claude_pr_ratio=float(data.get("merged_claude_pr_ratio", 0.0)),
            top_contributors_total_commits=int(data.get("top_contributors_total_commits", 0)),
            matched_staff_contributors=[
                MatchedContributor.from_dict(item)
                for item in data.get("matched_staff_contributors", [])
            ],
            staff_contributor_share=float(data.get("staff_contributor_share", 0.0)),
        )


@dataclass
class PackageMatch:
    ecosystem: str
    name: str
    tier: str  # "core_sdk" | "integration_wrapper"
    scope: str  # "required" | "optional" | "dev"
    manifest_path: str = ""
    version: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PackageMatch:
        return cls(
            ecosystem=str(data["ecosystem"]),
            name=str(data["name"]),
            tier=str(data["tier"]),
            scope=str(data["scope"]),
            manifest_path=str(data.get("manifest_path", "")),
            version=str(data.get("version", "")),
        )


@dataclass
class ApiReferenceHit:
    path: str
    is_test_or_doc: bool = False
    multi_provider: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ApiReferenceHit:
        return cls(
            path=str(data["path"]),
            is_test_or_doc=bool(data.get("is_test_or_doc", False)),
            multi_provider=bool(data.get("multi_provider", False)),
        )


@dataclass
class DirectDepsEvidence:
    manifests_scanned: list[str] = field(default_factory=list)
    required_packages: list[PackageMatch] = field(default_factory=list)
    optional_packages: list[PackageMatch] = field(default_factory=list)
    dev_packages: list[PackageMatch] = field(default_factory=list)
    api_reference_hits: list[ApiReferenceHit] = field(default_factory=list)
    has_other_llm_providers: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DirectDepsEvidence:
        return cls(
            manifests_scanned=list(data.get("manifests_scanned", [])),
            required_packages=[
                PackageMatch.from_dict(item) for item in data.get("required_packages", [])
            ],
            optional_packages=[
                PackageMatch.from_dict(item) for item in data.get("optional_packages", [])
            ],
            dev_packages=[
                PackageMatch.from_dict(item) for item in data.get("dev_packages", [])
            ],
            api_reference_hits=[
                ApiReferenceHit.from_dict(item) for item in data.get("api_reference_hits", [])
            ],
            has_other_llm_providers=bool(data.get("has_other_llm_providers", False)),
        )


@dataclass
class TransitiveSdkHit:
    ecosystem: str
    package: str
    tier: str
    depth: int
    scope: str  # "runtime" | "optional" | "dev"
    chain: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TransitiveSdkHit:
        return cls(
            ecosystem=str(data["ecosystem"]),
            package=str(data["package"]),
            tier=str(data["tier"]),
            depth=int(data["depth"]),
            scope=str(data.get("scope", "runtime")),
            chain=list(data.get("chain", [])),
        )


@dataclass
class UpstreamIndexHit:
    repo: str
    ecosystem: str
    package: str
    depth: int
    scope: str
    upstream_score: int
    upstream_intrinsic_penalty: int
    penalty_added: float

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UpstreamIndexHit:
        return cls(
            repo=str(data["repo"]),
            ecosystem=str(data["ecosystem"]),
            package=str(data["package"]),
            depth=int(data["depth"]),
            scope=str(data.get("scope", "runtime")),
            upstream_score=int(data["upstream_score"]),
            upstream_intrinsic_penalty=int(data["upstream_intrinsic_penalty"]),
            penalty_added=float(data["penalty_added"]),
        )


@dataclass
class TransitiveDepsEvidence:
    source: str = "none"  # "sbom" | "registry" | "sbom+registry" | "none"
    total_dependencies_seen: int = 0
    direct_dependencies: list[dict[str, str]] = field(default_factory=list)
    depth2_dependencies: list[dict[str, str]] = field(default_factory=list)
    sdk_hits: list[TransitiveSdkHit] = field(default_factory=list)
    upstream_index_hits: list[UpstreamIndexHit] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TransitiveDepsEvidence:
        return cls(
            source=str(data.get("source", "none")),
            total_dependencies_seen=int(data.get("total_dependencies_seen", 0)),
            direct_dependencies=[dict(item) for item in data.get("direct_dependencies", [])],
            depth2_dependencies=[dict(item) for item in data.get("depth2_dependencies", [])],
            sdk_hits=[TransitiveSdkHit.from_dict(item) for item in data.get("sdk_hits", [])],
            upstream_index_hits=[
                UpstreamIndexHit.from_dict(item)
                for item in data.get("upstream_index_hits", [])
            ],
        )


@dataclass
class WorkflowRefHit:
    path: str
    matches: list[str] = field(default_factory=list)
    uses_claude_action: bool = False
    uses_anthropic_secret: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WorkflowRefHit:
        return cls(
            path=str(data["path"]),
            matches=list(data.get("matches", [])),
            uses_claude_action=bool(data.get("uses_claude_action", False)),
            uses_anthropic_secret=bool(data.get("uses_anthropic_secret", False)),
        )


@dataclass
class TextRefHit:
    path: str
    category: str  # "source" | "docs" | "mcp"
    matches: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TextRefHit:
        return cls(
            path=str(data["path"]),
            category=str(data["category"]),
            matches=list(data.get("matches", [])),
        )


@dataclass
class ReferencesEvidence:
    dot_claude_paths: list[str] = field(default_factory=list)
    claude_md_paths: list[str] = field(default_factory=list)
    mcp_config_hits: list[TextRefHit] = field(default_factory=list)
    workflow_hits: list[WorkflowRefHit] = field(default_factory=list)
    sbom_claude_actions: list[str] = field(default_factory=list)
    source_ref_hits: list[TextRefHit] = field(default_factory=list)
    doc_ref_hits: list[TextRefHit] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReferencesEvidence:
        return cls(
            dot_claude_paths=list(data.get("dot_claude_paths", [])),
            claude_md_paths=list(data.get("claude_md_paths", [])),
            mcp_config_hits=[
                TextRefHit.from_dict(item) for item in data.get("mcp_config_hits", [])
            ],
            workflow_hits=[
                WorkflowRefHit.from_dict(item) for item in data.get("workflow_hits", [])
            ],
            sbom_claude_actions=list(data.get("sbom_claude_actions", [])),
            source_ref_hits=[
                TextRefHit.from_dict(item) for item in data.get("source_ref_hits", [])
            ],
            doc_ref_hits=[
                TextRefHit.from_dict(item) for item in data.get("doc_ref_hits", [])
            ],
        )


@dataclass
class PenaltyBreakdown:
    attribution: int = 0
    direct_deps: int = 0
    transitive_deps: int = 0
    references: int = 0
    intrinsic_total: int = 0
    total: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PenaltyBreakdown:
        return cls(
            attribution=int(data.get("attribution", 0)),
            direct_deps=int(data.get("direct_deps", 0)),
            transitive_deps=int(data.get("transitive_deps", 0)),
            references=int(data.get("references", 0)),
            intrinsic_total=int(data.get("intrinsic_total", 0)),
            total=int(data.get("total", 0)),
        )


@dataclass
class ScoreBreakdown:
    score: int  # 100 = Clean (Claude-free), 0 = Anthropic-Native / Fully Claude-dependent
    grade: str  # A | B | C | D | F
    label: str  # Clean | Minimal | Moderate | Heavy | Anthropic-Native
    penalties: PenaltyBreakdown
    reasons: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScoreBreakdown:
        return cls(
            score=int(data["score"]),
            grade=str(data["grade"]),
            label=str(data["label"]),
            penalties=PenaltyBreakdown.from_dict(data["penalties"]),
            reasons=list(data.get("reasons", [])),
        )


@dataclass
class PublishedPackage:
    ecosystem: str
    name: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PublishedPackage:
        return cls(ecosystem=str(data["ecosystem"]), name=str(data["name"]))


@dataclass
class RepoEvidence:
    attribution: AttributionEvidence = field(default_factory=AttributionEvidence)
    direct_deps: DirectDepsEvidence = field(default_factory=DirectDepsEvidence)
    transitive_deps: TransitiveDepsEvidence = field(default_factory=TransitiveDepsEvidence)
    references: ReferencesEvidence = field(default_factory=ReferencesEvidence)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RepoEvidence:
        return cls(
            attribution=AttributionEvidence.from_dict(data.get("attribution", {})),
            direct_deps=DirectDepsEvidence.from_dict(data.get("direct_deps", {})),
            transitive_deps=TransitiveDepsEvidence.from_dict(data.get("transitive_deps", {})),
            references=ReferencesEvidence.from_dict(data.get("references", {})),
        )


@dataclass
class RepoReport:
    repo: str
    url: str
    scored_at: str
    description: str
    primary_language: str | None
    stars: int
    archived: bool
    default_branch: str
    ecosystems: list[str]
    categories: list[str]
    published_packages: list[PublishedPackage]
    scores: ScoreBreakdown
    evidence: RepoEvidence
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RepoReport:
        return cls(
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
            repo=str(data["repo"]),
            url=str(data["url"]),
            scored_at=str(data["scored_at"]),
            description=str(data.get("description") or ""),
            primary_language=data.get("primary_language"),
            stars=int(data.get("stars", 0)),
            archived=bool(data.get("archived", False)),
            default_branch=str(data.get("default_branch", "main")),
            ecosystems=list(data.get("ecosystems", [])),
            categories=list(data.get("categories", [])),
            published_packages=[
                PublishedPackage.from_dict(item)
                for item in data.get("published_packages", [])
            ],
            scores=ScoreBreakdown.from_dict(data["scores"]),
            evidence=RepoEvidence.from_dict(data.get("evidence", {})),
        )
