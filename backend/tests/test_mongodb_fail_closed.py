import pytest


def test_connection_failure_does_not_silently_switch_to_empty_mongomock(monkeypatch):
    import app.database.mongodb as mongodb
    from app.core.config import settings

    class BrokenAdmin:
        def command(self, *_args, **_kwargs):
            raise OSError("MongoDB unavailable for test")

    class BrokenClient:
        admin = BrokenAdmin()

    monkeypatch.setattr(mongodb, "_client_instance", None)
    monkeypatch.setattr(mongodb, "_is_mock", False)
    monkeypatch.setattr(settings, "USE_MONGOMOCK", False)
    monkeypatch.setattr(settings, "ALLOW_MONGOMOCK_FALLBACK", False)
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(mongodb, "MongoClient", lambda *_a, **_k: BrokenClient())

    with pytest.raises(RuntimeError, match="Persistent MongoDB is unavailable"):
        mongodb.get_mongo_client()
