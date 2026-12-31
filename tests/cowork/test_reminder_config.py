import hashlib

from helpers import CONFIG, ProjectCase
from cowork_next.common import CoworkError, dumps, loads
from cowork_next.config import parse_config
from cowork_next.engine import Engine


UNREAD = "ordinary_unread_reminder_seconds"
READ = "ordinary_read_reminder_seconds"


class ReminderConfigTests(ProjectCase):
    def apply(self, suffix):
        raw = CONFIG + suffix
        (self.root / "cowork/project.toml").write_text(raw)
        self.e.apply_config(raw, self.e.config_rev)
        return raw

    def old_normalized_values(self, **values):
        row = self.e.db.execute("SELECT rev,normalized FROM configs ORDER BY rev DESC LIMIT 1").fetchone()
        cfg = loads(row["normalized"])
        cfg["policy"].update(values)
        self.e.db.execute("UPDATE configs SET normalized=? WHERE rev=?", (dumps(cfg), row["rev"]))

    def reminder_values(self, policy):
        return policy[UNREAD], policy[READ]

    def test_new_config_uses_short_reminder_defaults(self):
        self.assertEqual(self.reminder_values(parse_config(CONFIG)["policy"]), (120, 600))

    def test_old_implicit_defaults_update_without_reinterpreting_other_policy(self):
        self.old_normalized_values(**{UNREAD: 21600, READ: 86400, "fanout": 7})
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertEqual(self.reminder_values(reader.policy), (120, 600))
            self.assertEqual(reader.policy["fanout"], 7)

    def test_explicit_long_reminder_intervals_remain_configured(self):
        raw = self.apply(f"\n{UNREAD} = 21600\n{READ} = 86400\n")
        self.assertEqual(self.reminder_values(parse_config(raw)["policy"]), (21600, 86400))
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertEqual(self.reminder_values(reader.policy), (21600, 86400))

    def test_omitted_read_default_respects_explicit_long_unread_interval(self):
        raw = self.apply(f"\n{UNREAD} = 3600\n")
        self.old_normalized_values(**{UNREAD: 3600, READ: 86400})
        self.assertEqual(self.reminder_values(parse_config(raw)["policy"]), (3600, 3600))
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertEqual(self.reminder_values(reader.policy), (3600, 3600))

    def test_explicit_read_value_keeps_current_implicit_unread_default(self):
        raw = self.apply(f"\n{READ} = 7200\n")
        self.old_normalized_values(**{UNREAD: 21600, READ: 7200})
        self.assertEqual(self.reminder_values(parse_config(raw)["policy"]), (120, 7200))
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertEqual(self.reminder_values(reader.policy), (120, 7200))

    def test_loading_old_defaults_does_not_change_database_bytes_or_rows(self):
        self.old_normalized_values(**{UNREAD: 21600, READ: 86400})
        before_hash = hashlib.sha256(self.e.path.read_bytes()).hexdigest()
        before_rows = list(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertEqual(self.reminder_values(reader.policy), (120, 600))
            reader.refresh_config()
            self.assertEqual(self.reminder_values(reader.policy), (120, 600))
        self.assertEqual(hashlib.sha256(self.e.path.read_bytes()).hexdigest(), before_hash)
        self.assertEqual(list(self.e.db.iterdump()), before_rows)

    def test_unapplied_disk_policy_does_not_change_effective_reminders(self):
        self.old_normalized_values(**{UNREAD: 21600, READ: 86400})
        raw = CONFIG + f"\n{UNREAD} = 21600\n{READ} = 86400\n"
        (self.root / "cowork/project.toml").write_text(raw)
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertTrue(reader.config_drift())
            self.assertEqual(self.reminder_values(reader.policy), (120, 600))
        self.e.apply_config(raw, self.e.config_rev)
        self.assertEqual(self.reminder_values(self.e.policy), (21600, 86400))

    def test_explicit_read_interval_shorter_than_unread_is_rejected(self):
        with self.assertRaisesRegex(CoworkError, "no more frequent"):
            parse_config(CONFIG + f"\n{UNREAD} = 3600\n{READ} = 600\n")

    def test_pre_reminder_snapshot_without_keys_uses_defaults_without_write(self):
        row = self.e.db.execute("SELECT normalized FROM configs WHERE rev=1").fetchone()
        cfg = loads(row[0])
        cfg["policy"].pop(UNREAD)
        cfg["policy"].pop(READ)
        self.e.db.execute("UPDATE configs SET normalized=? WHERE rev=1", (dumps(cfg),))
        before = list(self.e.db.iterdump())
        with Engine(self.root, readonly=True, clock=self.clock) as reader:
            self.assertEqual(self.reminder_values(reader.policy), (120, 600))
        self.assertEqual(list(self.e.db.iterdump()), before)
