from app.models import Base


def test_identity_tables():
    assert set(Base.metadata.tables) == {"users", "sessions", "identity_tokens", "user_preferences"}


def test_tokens_store_hashes_not_raw_tokens():
    for name in ("sessions", "identity_tokens"):
        columns = Base.metadata.tables[name].columns
        assert columns["token_hash"].unique
        assert "token" not in columns
        assert not columns["expires_at"].nullable


def test_preferences_private_defaults():
    columns = Base.metadata.tables["user_preferences"].columns
    assert columns["audio_enabled"].server_default.arg == "false"
    assert columns["reduced_motion"].server_default.arg == "true"
    assert columns["user_id"].unique
