import io
import sys
import unittest
from unittest.mock import MagicMock, patch

from scripts import create_test_login_codes, migrate_to_realtime
from utils import mongodb_realtime
from utils.cohort_config_manager import CohortConfigManager


class TestMongoDBSecrets(unittest.TestCase):
    def setUp(self):
        self.secrets = {
            "MONGODB_DATABASE_NAME": "target-db",
            "MONGODB_LEGACY_DATABASE_NAME": "source-db",
            "MONGODB_CONNECTION_STRING": "mongodb://example.invalid",
        }
        self.streamlit = patch.object(mongodb_realtime, "st")
        self.mock_st = self.streamlit.start()
        self.mock_st.secrets = self.secrets
        self.addCleanup(self.streamlit.stop)

    def test_missing_or_empty_database_names_fail_explicitly(self):
        for secret, getter in (
            ("MONGODB_DATABASE_NAME", mongodb_realtime.get_database_name),
            ("MONGODB_LEGACY_DATABASE_NAME", mongodb_realtime.get_legacy_database_name),
        ):
            for value in (None, "", "   "):
                with self.subTest(secret=secret, value=value):
                    self.secrets[secret] = value
                    with self.assertRaisesRegex(ValueError, secret):
                        getter()

    def test_app_and_cohort_manager_use_target_secret(self):
        client = MagicMock()
        with patch.object(mongodb_realtime, "get_mongo_client", return_value=client):
            mongodb_realtime.check_identifier("connection", "student")
            client.__getitem__.assert_called_with("target-db")
        self.assertEqual(CohortConfigManager("connection").database_name, "target-db")

    def test_migration_uses_configured_source_and_target(self):
        client = MagicMock()
        client["source-db"].valid_identifiers.find.return_value = []
        with patch.object(mongodb_realtime, "get_mongo_client", return_value=client):
            self.assertTrue(mongodb_realtime.migrate_legacy_data("connection"))
        client.__getitem__.assert_any_call("source-db")
        client.__getitem__.assert_any_call("target-db")
        client["target-db"].cohorts.update_one.assert_called_once()

        client.reset_mock()
        with patch.object(migrate_to_realtime, "get_mongo_client", return_value=client):
            self.assertTrue(migrate_to_realtime.backup_legacy_database("connection"))
            client.__getitem__.assert_called_with("source-db")
            self.assertTrue(migrate_to_realtime.create_database_indexes("connection"))
            client.__getitem__.assert_called_with("target-db")
        client["target-db"].audio_transcripts.create_index.assert_called()

    def test_migration_rejects_same_database_before_connecting(self):
        self.secrets["MONGODB_LEGACY_DATABASE_NAME"] = "target-db"
        with patch.object(mongodb_realtime, "get_mongo_client") as client:
            with self.assertRaisesRegex(ValueError, "must be different"):
                mongodb_realtime.migrate_legacy_data("connection")
            client.assert_not_called()
        with patch.object(migrate_to_realtime, "st") as streamlit, \
             patch.object(migrate_to_realtime, "backup_legacy_database") as backup:
            streamlit.secrets = self.secrets
            self.assertFalse(migrate_to_realtime.main())
            backup.assert_not_called()

    def test_test_codes_only_load_using_secret_connection(self):
        with patch.object(create_test_login_codes, "st") as streamlit, \
             patch.object(create_test_login_codes, "create_test_codes"), \
             patch.object(create_test_login_codes, "load_codes_to_mongodb") as load, \
             patch.object(sys, "stdout", new_callable=io.StringIO), \
             patch.object(sys, "argv", ["create_test_login_codes.py", "--load-mongodb"]):
            streamlit.secrets = self.secrets
            create_test_login_codes.main()
            load.assert_called_once_with("test_login_codes.csv", self.secrets["MONGODB_CONNECTION_STRING"])

    def test_test_codes_do_not_require_secrets_without_loading(self):
        with patch.object(create_test_login_codes, "st") as streamlit, \
             patch.object(create_test_login_codes, "create_test_codes"), \
             patch.object(sys, "stdout", new_callable=io.StringIO), \
             patch.object(sys, "argv", ["create_test_login_codes.py"]):
            create_test_login_codes.main()
            streamlit.secrets.get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
