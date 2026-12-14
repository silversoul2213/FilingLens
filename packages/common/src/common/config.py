"""Application configuration via pydantic-settings.

Single source of truth for env-derived config across the workspace (API and,
later, ingestion/retrieval/agents). Fails fast: a required var with no default
raises ``ValidationError`` at construction time rather than surfacing as a
confusing runtime error deep in a request.
"""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Env-derived settings. ``DATABASE_URL`` is required (fail-fast)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        # The shared .env carries many keys (POSTGRES_*, LANGFUSE_*); ignore the
        # ones this model does not declare. NOTE: extra="forbid" is for *inbound
        # request* schemas, never for Settings.
        extra="ignore",
    )

    # Required, no default → missing env raises pydantic ValidationError.
    database_url: str

    # EDGAR / SEC ingestion — consumed by packages/ingestion.EdgarClient. All have
    # defaults so unit tests and the API construct Settings without these in .env.
    # The User-Agent default is a PLACEHOLDER: SEC 403-blocks generic/missing
    # User-Agents, so the live backfill must set EDGAR_USER_AGENT to a real
    # "AppName contact@email" in .env (the real contact email lives there /
    # in .env.example, never as a source default). The backfill CLI refuses to
    # run against live EDGAR while this is still the placeholder.
    edgar_user_agent: str = (
        "FilingLens/0.1 (set EDGAR_USER_AGENT to a real contact email)"
    )
    edgar_api_base_url: str = "https://data.sec.gov"
    edgar_archives_base_url: str = "https://www.sec.gov/Archives"
    edgar_cache_dir: str = ".edgar_cache"
    edgar_max_rps: int = 10

    # Retrieval models — consumed by packages/retrieval (real bge embedder +
    # cross-encoder) and the chunk-embedding backfill. Defaults are the pinned
    # CPU choices; unit tests never load these (they use a FakeEmbedder), so the
    # heavy models are downloaded only on the live/backfill path.
    #
    # embedding_dimension is the SINGLE source of the chunks.embedding vector
    # width: it must equal the model's real output dim AND the vector(N) in the
    # Alembic migration. A guard test asserts model↔dimension consistency so a
    # model swap that changes the width cannot silently mismatch the index.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    # bge English v1.5 retrieval prepends a short instruction to the QUERY side
    # only (documents are embedded verbatim).
    embedding_query_instruction: str = (
        "Represent this sentence for searching relevant passages:"
    )
    reranker_model: str = "BAAI/bge-reranker-base"
    # Max tokens the cross-encoder scores per (query, chunk) pair; longer pairs
    # are truncated, so the reranker guards against silently dropping a chunk's
    # tail past this length.
    reranker_max_length: int = 512

    # Fast-path /ask answerer — consumed by packages/agents + apps/api. The API
    # key defaults to None so everything except /ask constructs Settings keyless;
    # /ask fails closed (503) until ANTHROPIC_API_KEY is set in .env. SecretStr:
    # a stray repr/log shows '**********', never the key.
    anthropic_api_key: SecretStr | None = None
    answer_model: str = "claude-haiku-4-5"
    # Hybrid search returns candidate_k chunks. Optional reranking reorders its
    # top candidates before top_k and max_context_chunks bound the answer prompt.
    answer_top_k: int = 8
    answer_candidate_k: int = 50
    answer_rerank_enabled: bool = False
    answer_rerank_candidate_k: int = Field(default=20, ge=1)
    answer_max_tokens: int = 1024
    answer_max_context_chunks: int = 8


@lru_cache
def get_settings() -> Settings:
    """Process-wide cached settings. Tests must ``get_settings.cache_clear()``."""
    return Settings()
