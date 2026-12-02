import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    # Nullable because a Google-only account (see api/auth.py's /google
    # endpoint) never sets a password - there's nothing to hash. Such a
    # user simply can't use the password /login route; forgot-password on
    # that email is a no-op for the same reason register's duplicate-email
    # check already treats the address as taken.
    hashed_password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    # A sha256 hex digest of the raw reset token, never the token itself -
    # same principle as hashed_password. Both null once unused/consumed.
    reset_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reset_token_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Google's stable per-account identifier (the ID token's `sub` claim) -
    # not the email, because a user could change their Google account's
    # email later and `sub` is what stays constant. Unique but nullable:
    # most rows (password accounts) never set it.
    google_id: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)

    memberships: Mapped[list["ProjectMembership"]] = relationship(back_populates="user")
