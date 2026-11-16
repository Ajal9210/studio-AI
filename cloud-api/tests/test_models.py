import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models import Base, User, Subscription, FeatureEntitlement, SupportConversation

class ModelTests(unittest.TestCase):
    def test_support_conversation_constraint_and_indexes_match_migration(self):
        table = SupportConversation.__table__
        constraints = {constraint.name for constraint in table.constraints}
        user_constraints = {constraint.name for constraint in User.__table__.constraints}
        indexes = {index.name for index in table.indexes}
        self.assertIn("ck_users_role", user_constraints)
        self.assertIn("ck_support_conversations_status", constraints)
        self.assertIn("ix_support_conversations_user_id", indexes)
        self.assertIn("ix_support_conversations_status", indexes)
        self.assertIn("ix_support_conversations_updated_at", indexes)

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
