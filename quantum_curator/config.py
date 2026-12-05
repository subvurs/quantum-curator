"""Configuration for Quantum Curator."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Curator identity
    curator_name: str = Field(default="Mark Eatherly", description="Name shown as curator")
    curator_title: str = Field(default="Quantum Computing Researcher", description="Curator's title")
    curator_bio: str = Field(
        default="Passionate about quantum information science and its applications. "
        "Curating the latest developments in quantum computing, quantum physics, and quantum information theory.",
        description="Short bio for about page",
    )
    curator_twitter: str = Field(default="", description="Twitter/X handle for curator")
    curator_linkedin: str = Field(default="", description="LinkedIn URL for curator")
    curator_website: str = Field(default="", description="Personal website URL")

    # Site settings
    site_name: str = Field(default="Quantum Crier", description="Site name/title")
    site_tagline: str = Field(
        default="Daily curated insights from the quantum frontier",
        description="Site tagline/subtitle",
    )
    site_url: str = Field(default="https://quantumcrier.com", description="Published site URL")
    site_description: str = Field(
        default="A daily curated collection of the latest news, research, and developments "
        "in quantum computing, quantum physics, and quantum information science.",
        description="Site meta description",
    )

    @property
    def social_links(self) -> dict[str, str]:
        """Build social links from individual settings."""
        links = {}
        if self.curator_twitter:
            links["Twitter"] = f"https://twitter.com/{self.curator_twitter}"
        if self.curator_linkedin:
            links["LinkedIn"] = self.curator_linkedin
        if self.curator_website:
            links["Website"] = self.curator_website
        if self.bluesky_handle:
            links["Bluesky"] = f"https://bsky.app/profile/{self.bluesky_handle}"
        return links

    # Paths
    data_dir: Path = Field(default=Path("data"), description="Directory for database and cache")
    output_dir: Path = Field(default=Path("site_output"), description="Generated site output directory")

    # API keys
    anthropic_api_key: str = Field(default="", description="Anthropic API key for commentary generation")
    news_api_key: str = Field(default="", description="NewsAPI key for news aggregation")
    unsplash_api_key: str = Field(default="", description="Unsplash API key for stock photo search")

    # Content freshness
    max_article_age_days: int = Field(default=60, description="Maximum article age in days — older articles are dropped during fetch and excluded from the site")

    # Image generation
    generate_images: bool = Field(default=True, description="Auto-generate images for articles without one")

    # GitHub deployment
    github_token: str = Field(default="", description="GitHub PAT for deployment")
    github_repo: str = Field(default="quantum-pulse", description="GitHub repo name for Pages")
    github_username: str = Field(default="", description="GitHub username")
    github_branch: str = Field(default="gh-pages", description="Branch for GitHub Pages")
    custom_domain: str = Field(default="quantumcrier.com", description="Custom domain for GitHub Pages")

    # Qrater settings
    qrater_output_dir: Path = Field(default=Path("qrater_output"), description="Qrater site output directory")
    qrater_github_repo: str = Field(default="qrater", description="GitHub repo name for Qrater Pages")
    qrater_site_url: str = Field(default="https://qrater.org", description="Qrater published site URL")
    buttondown_username: str = Field(default="", description="Buttondown newsletter username for Qrater email signup")

    # Bluesky settings
    bluesky_handle: str = Field(default="", description="Bluesky handle (e.g. markeatherly.bsky.social)")
    bluesky_app_password: str = Field(default="", description="Bluesky app password for posting")

    # Twitter/X settings
    twitter_consumer_key: str = Field(default="", description="Twitter API consumer key")
    twitter_consumer_secret: str = Field(default="", description="Twitter API consumer secret")
    twitter_access_token: str = Field(default="", description="Twitter API access token")
    twitter_access_token_secret: str = Field(default="", description="Twitter API access token secret")

    # Email report settings
    smtp_email: str = Field(default="", description="Gmail address for sending/receiving daily insights report")
    smtp_app_password: str = Field(default="", description="Gmail app password for SMTP")

    # Aggregation settings
    max_posts_per_day: int = Field(default=15, description="Maximum posts to curate per day")
    max_articles_per_day: int = Field(default=30, description="Maximum articles to fetch per day")
    min_relevance_score: float = Field(default=0.3, description="Minimum relevance score to include")
    fetch_timeout: int = Field(default=30, description="HTTP timeout in seconds")

    # Commentary settings
    generate_commentary: bool = Field(default=True, description="Generate AI commentary for posts")
    commentary_style: str = Field(
        default="insightful",
        description="Commentary style: insightful, technical, accessible, brief",
    )
    claude_model: str = Field(default="claude-sonnet-4-5", description="Claude model for commentary")
    generate_subvurs_notes: bool = Field(default=True, description="Generate internal Subvurs research connection notes during curation")

    # LLM backend routing (K11 relocation: local gpt-oss PRIMARY, cloud CAPPED FALLBACK)
    llm_backend: str = Field(
        default="anthropic",
        description='LLM backend: "anthropic" (default, direct API) or "router" '
        "(K11 local-first router with capped cloud fallback). Box sets LLM_BACKEND=router.",
    )
    router_cli_cwd: str = Field(
        default="~/subvurs_deploy",
        description="Working dir from which `python -m router.cli` resolves "
        "(the parent of the router package). Env: ROUTER_CLI_CWD.",
    )
    router_python: str = Field(
        default="python",
        description="Python interpreter used to launch the router CLI (the router "
        "venv's python on the box). Env: ROUTER_PYTHON.",
    )
    router_timeout_sec: float = Field(
        default=700.0,
        description="Subprocess timeout for a single router call. gpt-oss cold "
        "load (~86s) + long generation can be slow. Env: ROUTER_TIMEOUT_SEC.",
    )
    subvurs_impact_scoring_enabled: bool = Field(
        default=True,
        description="Apply shared subvurs_impact scorer + gates during curation (Phase B; proposal §8)",
    )

    @property
    def database_path(self) -> Path:
        """Path to SQLite database."""
        return self.data_dir / "curator.db"

    @property
    def has_anthropic(self) -> bool:
        """Check if Anthropic API is configured."""
        return bool(self.anthropic_api_key)

    @property
    def uses_router(self) -> bool:
        """True when LLM calls are routed through the K11 local-first router."""
        return self.llm_backend == "router"

    @property
    def llm_available(self) -> bool:
        """Check if some LLM backend is usable for commentary/synthesis/etc.

        Under the default anthropic backend this is exactly `has_anthropic`. Under
        the router backend, the router itself owns its (local + capped-cloud)
        credentials, so Curator does not require ANTHROPIC_API_KEY — being on the
        router backend is sufficient. Call sites that previously guarded on
        `has_anthropic` should guard on this instead so the router path runs.
        """
        return self.has_anthropic or self.uses_router

    @property
    def has_news_api(self) -> bool:
        """Check if NewsAPI is configured."""
        return bool(self.news_api_key)

    @property
    def has_github(self) -> bool:
        """Check if GitHub deployment is configured."""
        return bool(self.github_token and self.github_username)

    @property
    def has_bluesky(self) -> bool:
        """Check if Bluesky posting is configured."""
        return bool(self.bluesky_handle and self.bluesky_app_password)

    @property
    def has_twitter(self) -> bool:
        """Check if Twitter/X posting is configured."""
        return bool(
            self.twitter_consumer_key
            and self.twitter_consumer_secret
            and self.twitter_access_token
            and self.twitter_access_token_secret
        )

    @property
    def has_email(self) -> bool:
        """Check if email reporting is configured."""
        return bool(self.smtp_email and self.smtp_app_password)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()


# Quantum-related keywords for relevance filtering
QUANTUM_KEYWORDS = [
    # Core terms
    "quantum computing",
    "quantum computer",
    "quantum information",
    "quantum physics",
    "quantum mechanics",
    "quantum technology",
    "quantum algorithm",
    "quantum supremacy",
    "quantum advantage",
    # Specific concepts
    "qubit",
    "qubits",
    "superposition",
    "entanglement",
    "quantum entanglement",
    "decoherence",
    "quantum error correction",
    "quantum cryptography",
    "quantum key distribution",
    "qkd",
    "quantum sensing",
    "quantum simulation",
    "quantum machine learning",
    "quantum neural network",
    "variational quantum",
    "vqe",
    "qaoa",
    # Hardware
    "superconducting qubit",
    "trapped ion",
    "photonic quantum",
    "topological qubit",
    "quantum processor",
    "quantum chip",
    # Companies/Labs
    "ibm quantum",
    "google quantum",
    "ionq",
    "rigetti",
    "d-wave",
    "honeywell quantum",
    "quantinuum",
    "amazon braket",
    "azure quantum",
    "xanadu",
    "pasqal",
    "atom computing",
    # Post-quantum cryptography (added 2026-12-05 with the NIST / IACR
    # sources; these items are quantum-relevant to the Q-day Clock and
    # Qwashed even when the word "quantum" appears only as "post-quantum")
    "post-quantum",
    "post-quantum cryptography",
    "pqc",
    "ml-kem",
    "ml-dsa",
    "kyber",
    "dilithium",
    "quantum-safe",
    "quantum-resistant",
    "harvest now, decrypt later",
    "cryptographically relevant quantum computer",
    "crqc",
    "lattice-based cryptography",
    # Research
    "arxiv quant-ph",
    "quantum research",
    "quantum paper",
    "quantum breakthrough",
]

# Topics for categorization
QUANTUM_TOPICS = {
    "hardware": ["processor", "chip", "qubit", "superconducting", "trapped ion", "photonic", "topological"],
    "algorithms": ["algorithm", "qaoa", "vqe", "grover", "shor", "variational", "optimization"],
    "error_correction": ["error correction", "fault tolerant", "surface code", "logical qubit"],
    "cryptography": ["cryptography", "qkd", "key distribution", "post-quantum", "encryption"],
    "machine_learning": ["machine learning", "neural network", "quantum ml", "qml"],
    "simulation": ["simulation", "chemistry", "materials", "drug discovery", "molecular"],
    "sensing": ["sensing", "metrology", "measurement", "precision"],
    "industry": ["startup", "funding", "investment", "commercial", "enterprise", "partnership"],
    "research": ["research", "paper", "arxiv", "publication", "discovery", "breakthrough"],
    "policy": ["policy", "regulation", "government", "national", "initiative", "strategy"],
}
