import os
from pathlib import Path
import subprocess
import tempfile
import unittest

WORKER = Path(__file__).resolve().parents[1] / "scripts/power-manager-profile-switch"


class ProfileEvents(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.config = self.base / "settings.json"
        self.config.write_text("{}")
        self.calls = self.base / "calls"
        self.calls.touch()
        supply = self.base / "supply"
        for name, kind in (("AC0", "Mains"), ("BAT0", "Battery"), ("mouse", "Battery")):
            device = supply / name
            device.mkdir(parents=True)
            (device / "type").write_text(kind)
        self.online = supply / "AC0/online"
        self.online.write_text("1")
        self.capacity = supply / "BAT0/capacity"
        self.capacity.write_text("80")
        (supply / "mouse/scope").write_text("Device")
        (supply / "mouse/capacity").write_text("100")

        # Keep all writes and power commands inside this fixture, even under root.
        self.worker = self.base / "worker"
        source = WORKER.read_text().replace("/home/*", '"$HOME"/users/*')
        source = source.replace("(( EUID == 0 ))", "true")
        source = source.replace("/run/omarchy-power-manager", "$HOME/runtime")
        source = source.replace('export PATH="', 'export PATH="$HOME:')
        self.worker.write_text(source)
        self.stub("id", "echo 1000")
        self.stub("powerprofilesctl", """
if [ "$1" = get ]; then echo balanced; exit 0; fi
echo "$2" >> "$HOME/calls"
test ! -f "$HOME/fail"
""")
        self.env = dict(HOME=str(self.base), PATH="/usr/bin:/bin",
                        OMARCHY_POWER_SUPPLY_PATH=str(supply))

    def stub(self, name, body):
        file = self.base / name
        file.write_text("#!/bin/sh\n" + body)
        file.chmod(0o755)

    def start(self, event=True):
        env = dict(self.env)
        if event:
            env.update(ACTION="change", SUBSYSTEM="power_supply")
        return subprocess.Popen(["bash", str(self.worker), str(self.config)],
                                env=env, stdout=subprocess.DEVNULL)

    def apply(self, event=True):
        self.assertEqual(self.start(event).wait(timeout=10), 0)

    def test_burst_manual_choice_and_transitions(self):
        self.apply(event=False)
        workers = [self.start() for _ in range(4)]
        self.assertEqual([p.wait(timeout=10) for p in workers], [0] * 4)
        self.assertEqual(self.calls.read_text().splitlines(), ["performance"])
        self.online.write_text("0")
        self.apply()
        self.capacity.write_text("30")
        self.apply()
        self.apply()
        self.online.write_text("1")
        self.apply()
        self.apply(event=False)
        self.assertEqual(self.calls.read_text().splitlines(),
                         ["performance", "balanced", "power-saver", "performance", "performance"])

    def test_concurrent_first_event_and_config_change(self):
        workers = [self.start() for _ in range(4)]
        self.assertEqual([p.wait(timeout=10) for p in workers], [0] * 4)
        self.config.write_text('{"profiles":{"ac":"power-saver"}}')
        self.apply()
        self.apply()
        self.assertEqual(self.calls.read_text().splitlines(), ["performance", "power-saver"])

    def test_retry_and_reenable(self):
        failure = self.base / "fail"
        failure.touch()
        self.apply()
        failure.unlink()
        self.apply()
        self.apply()
        self.config.write_text('{"enabled":false}')
        self.apply()
        self.config.write_text("{}")
        self.apply()
        self.assertEqual(self.calls.read_text().splitlines(), ["performance"] * 3)
