import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models import Base, User, Subscription, FeatureEntitlement

class ModelTests(unittest.TestCase):
    def test_schema_creates_on_ephemeral_sqlite(self):
        engine = create_engine("sqlite+pysqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            user = User(email="synthetic@example.test", password_hash="test-hash")
            session.add(user)
            session.flush()
            session.add(Subscription(user_id=user.id, addon_count=1))
            session.add(FeatureEntitlement(user_id=user.id, feature_code="audio_engine", enabled=True))
            session.commit()
            self.assertIsNotNone(user.id)
        engine.dispose()

if __name__ == "__main__":
    unittest.main()
