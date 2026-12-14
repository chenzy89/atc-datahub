import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock, call
from subprocess import CalledProcessError

from scripts import deploy


class Deployment(unittest.TestCase):
    def test_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp)
            config = app / "config.json"
            config.write_text('{"database":{"path":"test.db"}}')
            db = sqlite3.connect(str(app / "test.db"))
            db.execute("CREATE TABLE example AS SELECT 7 AS value")
            db.close()
            with patch.multiple(deploy, APP=app, CONFIG=config, SAFE=app / "backups"):
                deploy.backup()
            copy = next((app / "backups").glob("*/aftn.db"))
            db = sqlite3.connect(str(copy))
            self.assertEqual(db.execute("SELECT value FROM example").fetchone(), (7,))
            db.close()

    def test_failed_tests_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "app"
            def install(action):
                old = app.with_name("app.backup-v1")
                if action == "apply":
                    old.mkdir()
                elif action == "check" and old.exists():
                    raise CalledProcessError(1, "check")
            runner = Mock(side_effect=[None, RuntimeError("test failure")])
            installer = Mock(side_effect=install)
            start = Mock()
            with patch.multiple(deploy, APP=app, verify=lambda: "v1", install=installer,
                                run=runner, page=Mock(), process=Mock(side_effect=[123, None]),
                                stop=Mock(), start=start, backup=Mock()), patch("builtins.input", return_value="YES"):
                with self.assertRaisesRegex(RuntimeError, "test failure"):
                    deploy.deploy("apply")
            self.assertEqual(installer.call_args_list[-1], call("rollback"))
            start.assert_called_once_with()

    def test_cancel(self):
        backup = Mock()
        with patch.multiple(deploy, verify=lambda: "test", install=Mock(), run=Mock(),
                            page=Mock(), process=lambda: 123, backup=backup), patch("builtins.input", return_value=""):
            deploy.deploy("apply")
        backup.assert_not_called()
