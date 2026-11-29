"""The PostgreSQL tables as SQLAlchemy Core metadata (design §6.1, §15)."""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

# SQLAlchemy's standard recipe, so constraint and index names are stable across migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING_CONVENTION)

questionnaire_versions = Table(
    "questionnaire_versions",
    metadata,
    Column("id", Integer, Identity(), primary_key=True),
    Column("url", Text, nullable=False),
    Column("version", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("content_hash", Text, nullable=False),
    Column("questionnaire_json", Text, nullable=False),
    Column("phrases_yaml", Text, nullable=False),
    Column("phrase_tables_yaml", Text, nullable=False),
    Column("active", Boolean, nullable=False),
    Column("registered_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("url", "version"),
)

sessions = Table(
    "sessions",
    metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", Text, nullable=False, index=True),
    Column(
        "questionnaire_version_id",
        Integer,
        ForeignKey("questionnaire_versions.id"),
        nullable=False,
    ),
    Column("status", Text, nullable=False),
    Column("state", JSONB, nullable=False),
    Column("state_schema", Integer, nullable=False, server_default=text("1")),
    Column("turn_count", Integer, nullable=False),
    Column("processing_token", Uuid, nullable=True),
    Column("processing_since", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

turns = Table(
    "turns",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column(
        "session_id",
        Uuid,
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("seq", Integer, nullable=False),
    Column("utterance", Text, nullable=True),
    Column("reply", Text, nullable=False),
    Column("a_input", JSONB, nullable=True),
    Column("a_output_raw", Text, nullable=True),
    Column("b_input", JSONB, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("session_id", "seq"),
)

model_errors = Table(
    "model_errors",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column(
        "session_id",
        Uuid,
        ForeignKey("sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    Column("turn_seq", Integer, nullable=False),
    Column("kind", Text, nullable=False),
    Column("raw_output", Text, nullable=True),
    Column("model_input", JSONB, nullable=False),
    Column("detail", Text, nullable=True),
    Column("session_state", JSONB, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, index=True),
)

# Web sessions and API keys belong to identity-provider subjects, not to `sessions`
# rows, so neither table has a foreign key (phase 5 design §5).
web_sessions = Table(
    "web_sessions",
    metadata,
    Column("id_hash", Text, primary_key=True),
    Column("sub", Text, nullable=False, index=True),
    Column("access_token", Text, nullable=False),
    Column("refresh_token", Text, nullable=False),
    Column("id_token", Text, nullable=True),
    Column("access_expires_at", DateTime(timezone=True), nullable=False),
    Column("csrf_token", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
)

api_keys = Table(
    "api_keys",
    metadata,
    Column("client_id", Text, primary_key=True),
    Column("client_uuid", Text, nullable=False, unique=True),
    Column("owner_sub", Text, nullable=False, index=True),
    Column("label", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

__all__ = [
    "api_keys",
    "metadata",
    "model_errors",
    "questionnaire_versions",
    "sessions",
    "turns",
    "web_sessions",
]
