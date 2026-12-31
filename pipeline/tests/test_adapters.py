import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from pipeline.adapters.database import connect_sqlite, resolve_sync_url, select_database
from pipeline.adapters.storage import FilesystemStorage, GCSStorage, S3Storage, build_storage, select_storage


class DatabaseSelection(unittest.TestCase):
    def test_provider_switch_uses_connection_strings_only(self):
        self.assertEqual(select_database({}).provider, "sqlite")
        self.assertEqual(select_database({"DATABASE_URL": "postgresql://db.example/air"}).provider, "postgres")
        cases = {
            "postgres": ("DATABASE_URL", "postgresql://postgres.example/air"),
            "supabase": ("SUPABASE_DB_URL", "postgresql://aws-0-example.pooler.supabase.com/postgres"),
            "neon": ("NEON_DATABASE_URL", "postgresql://ep-example.neon.tech/neondb"),
            "cloudsql": ("CLOUDSQL_DATABASE_URL", "postgresql://cloudsql.example/air?host=/cloudsql/project:region:instance"),
        }
        for provider, (env_var, url) in cases.items():
            env = {"AIR_DATABASE_PROVIDER": provider, env_var: url}
            if provider == "neon":
                env["AIR_DB_ENV"] = "prod"
            selected = select_database(env)
            self.assertEqual(selected.provider, provider)
            self.assertEqual(selected.dialect, "postgres")
            self.assertEqual(selected.url, url)
            self.assertTrue(selected.url.startswith("postgresql://"))
        with self.assertRaisesRegex(ValueError, "AIR_DATABASE_PROVIDER"):
            select_database({"AIR_DATABASE_PROVIDER": "vendor-sdk"})
        with self.assertRaisesRegex(ValueError, "postgresql"):
            select_database({"AIR_DATABASE_PROVIDER": "neon", "AIR_DB_ENV": "prod", "NEON_DATABASE_URL": "https://console.neon.tech"})

    def test_sync_url_keeps_the_existing_neon_flag(self):
        env = {
            "AIR_DATABASE_PROVIDER": "supabase",
            "SUPABASE_DB_URL": "postgresql://supabase.example/postgres",
            "NEON_DATABASE_URL": "postgresql://neon.example/neondb",
            "DATABASE_URL": "postgresql://local.example/air",
        }
        self.assertEqual(resolve_sync_url(neon=False, environ=env), env["SUPABASE_DB_URL"])
        self.assertEqual(resolve_sync_url(neon=True, environ={**env, "AIR_DB_ENV": "prod"}), env["NEON_DATABASE_URL"])
        self.assertIsNone(resolve_sync_url(neon=False, environ={"AIR_DATABASE_PROVIDER": "sqlite"}))
        with self.assertRaisesRegex(ValueError, "AIR_DB_ENV"):
            resolve_sync_url(neon=True, environ={})
        with self.assertRaisesRegex(ValueError, "AIR_DB_ENV"):
            resolve_sync_url(neon=True, environ=env)
        self.assertIsNone(resolve_sync_url(neon=True, target_env="prod", environ={}))
        self.assertEqual(
            resolve_sync_url(neon=True, target_env="dev", environ={"DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/dev"}),
            "postgresql://example/dev",
        )
        self.assertIsNone(
            resolve_sync_url(
                neon=True,
                target_env="prod",
                environ={"DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/dev"},
            )
        )

    def test_sync_cli_env_flag_is_required_for_neon(self):
        from unittest.mock import patch
        from pipeline.air.cli import main
        with self.assertRaises(SystemExit):
            main(["sync", "--neon", "--env", "staging"])
        with patch("pipeline.air.cli.sync.sync_library", return_value={"status": "skipped"}) as mocked:
            self.assertEqual(main(["sync", "--neon", "--env", "prod"]), 0)
            mocked.assert_called_once()
            self.assertEqual(mocked.call_args.kwargs.get("target_env"), "prod")
            mocked.reset_mock()
            self.assertEqual(main(["sync", "--neon", "--env", "dev"]), 0)
            self.assertEqual(mocked.call_args.kwargs.get("target_env"), "dev")

    def test_sqlite_adapter_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            connection = connect_sqlite(str(Path(folder) / "journal.sqlite"))
            connection.execute("CREATE TABLE sample(id INTEGER PRIMARY KEY, name TEXT)")
            connection.execute("INSERT INTO sample(name) VALUES (?)", ("air",))
            connection.commit()
            self.assertEqual(connection.execute("SELECT name FROM sample").fetchone()["name"], "air")
            connection.close()


class StorageSelection(unittest.TestCase):
    def test_provider_switch(self):
        self.assertEqual(select_storage({}).provider, "filesystem")
        s3 = select_storage({"AIR_STORAGE_PROVIDER": "s3", "S3_BUCKET": "air", "S3_ENDPOINT": "https://s3.example"})
        self.assertEqual((s3.provider, s3.bucket, s3.endpoint), ("s3", "air", "https://s3.example"))
        r2 = select_storage({"R2_BUCKET": "public", "R2_ENDPOINT": "https://r2.example", "R2_ACCESS_KEY_ID": "key", "R2_SECRET_ACCESS_KEY": "secret"})
        self.assertEqual(r2.provider, "s3")
        self.assertTrue(r2.configured)
        gcs = select_storage({"AIR_STORAGE_PROVIDER": "gcs", "GCS_BUCKET": "air-media"})
        self.assertEqual(gcs.provider, "gcs")
        self.assertTrue(gcs.configured)
        with self.assertRaisesRegex(ValueError, "AIR_STORAGE_PROVIDER"):
            select_storage({"AIR_STORAGE_PROVIDER": "box"})

    def test_filesystem_s3_and_gcs_adapters_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            disk = build_storage(select_storage({"AIR_STORAGE_PROVIDER": "filesystem", "AIR_STORAGE_ROOT": folder}))
            self.assertIsInstance(disk, FilesystemStorage)
            disk.put_bytes("bam/web/stills/a.txt", b"place")
            self.assertEqual(disk.get_bytes("bam/web/stills/a.txt"), b"place")
            with self.assertRaises(ValueError):
                disk.put_bytes("../secret", b"no")
        client = Mock()
        client.get_object.return_value = {"Body": Mock(read=Mock(return_value=b"remote"))}
        s3 = S3Storage("bucket", client)
        s3.put_bytes("bam/web/stills/a.txt", b"remote")
        client.put_object.assert_called_once()
        self.assertEqual(s3.get_bytes("bam/web/stills/a.txt"), b"remote")
        store = {}
        transport = Mock()
        transport.put.side_effect = lambda bucket, key, data: store.__setitem__((bucket, key), data)
        transport.get.side_effect = lambda bucket, key: store[(bucket, key)]
        gcs = build_storage(select_storage({"AIR_STORAGE_PROVIDER": "gcs", "GCS_BUCKET": "air-media"}), transport=transport)
        self.assertIsInstance(gcs, GCSStorage)
        gcs.put_bytes("object", b"gcs")
        self.assertEqual(gcs.get_bytes("object"), b"gcs")
