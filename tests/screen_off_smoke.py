"""Check the screen-off timer against applied settings, Omarchy Stay Awake and multiple screens.

Run manually from an Omarchy Wayland session. Uses a temporary HOME and a fake
omarchy-brightness-display, so it never touches real settings or the display.

  python3 tests/screen_off_smoke.py            # quick checks (~6s)
  python3 tests/screen_off_smoke.py --fire     # also wait for the 1-minute timer (~2.5 min, don't touch input)
"""

import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
shell = Path("/usr/share/omarchy/shell")
if not shutil.which("quickshell") or not shell.is_dir():
    sys.exit("The screen-off smoke test requires Quickshell and an installed Omarchy shell")
display = os.environ.get("WAYLAND_DISPLAY", "")
if not display:
    sys.exit("Run the screen-off smoke test inside a Wayland session")
if not display.startswith("/"):
    display = str(Path(os.environ["XDG_RUNTIME_DIR"]) / display)
fire = "--fire" in sys.argv[1:]


def run(missing_config=False):
    with tempfile.TemporaryDirectory(prefix="power-manager-screen-off-") as directory:
        temporary = Path(directory)
        home = temporary / "home"
        (home / ".config").mkdir(parents=True)
        if not missing_config:
            (home / ".config/onlyvishesh.power-manager.json").write_text(
                '{"enabled":true,"idle":{"ac":{"sleepAfterMinutes":0},"batteryHigh":{"sleepAfterMinutes":0},'
                '"batteryLow":{"sleepAfterMinutes":0}},"screenOff":{"ac":{"afterMinutes":5},'
                '"batteryHigh":{"afterMinutes":5},"batteryLow":{"afterMinutes":5}}}\n')
        imports = temporary / "imports"
        imports.mkdir()
        (imports / "qs").symlink_to(shell, target_is_directory=True)
        runtime = temporary / "runtime"
        runtime.mkdir(mode=0o700)
        bin_dir = temporary / "bin"
        bin_dir.mkdir()
        marker = temporary / "display-off"
        fake = bin_dir / "omarchy-brightness-display"
        fake.write_text(f'#!/bin/sh\n[ "$1" = off ] && echo "$(date +%s) off" >> "{marker}"\nexit 0\n')
        fake.chmod(0o755)
        env = dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(runtime),
                   WAYLAND_DISPLAY=display, QML_IMPORT_PATH=str(imports),
                   QT_QPA_PLATFORM="wayland", QT_QPA_PLATFORMTHEME="generic",
                   PATH=f"{bin_dir}:{os.environ['PATH']}",
                   POWER_MANAGER_PANEL=(ROOT / "Panel.qml").as_uri(),
                   SCREEN_OFF_FIRE="1" if fire and not missing_config else "0",
                   SCREEN_OFF_MISSING_CONFIG="1" if missing_config else "0")
        timeout = 170 if fire and not missing_config else 15
        try:
            result = subprocess.run(["quickshell", "-p", str(ROOT / "tests/screen_off_smoke.qml"), "--no-color"],
                                    capture_output=True, text=True, env=env, timeout=timeout)
        except subprocess.TimeoutExpired as error:
            print((error.stdout or b"").decode() + (error.stderr or b"").decode(), end="")
            sys.exit("Screen-off smoke test timed out")
        output = result.stdout + result.stderr
        print("\n".join(line for line in output.splitlines()
                        if "PASS" in line or "FAIL" in line or "SCREEN OFF" in line or "_AT " in line
                        or "fire check" in line or "FIRE_DONE" in line or "ERROR" in line))
        calls = [int(line.split()[0]) for line in marker.read_text().splitlines()] if marker.exists() else []
        if fire and not missing_config:
            if "SCREEN_OFF_FIRE_DONE" not in output:
                sys.exit("Screen-off fire check did not finish")

            def stamp(name):
                match = re.search(name + r" (\d+)", output)
                if not match:
                    sys.exit(f"Missing {name} in test output")
                return int(match.group(1))

            stay_on, stay_off = stamp("STAY_AWAKE_ON_AT"), stamp("STAY_AWAKE_OFF_AT")
            print("display-off calls, seconds after Stay Awake went off:", [call - stay_off for call in calls])
            if not calls:
                sys.exit("The 1-minute timer never turned the display off (was input idle the whole time?)")
            early = [call for call in calls if call < stay_off + 55]
            if early:
                when = "while Stay Awake was on" if any(stay_on <= c <= stay_off for c in early) else "before the restarted countdown ended"
                sys.exit(f"Display turned off {when}: {[c - stay_off for c in early]}s relative to Stay Awake off")
        elif calls:
            sys.exit(f"Display was turned off unexpectedly: {calls}")
        if result.returncode or "SCREEN_OFF_SMOKE_PASS" not in output:
            sys.exit("Screen-off smoke test failed")


run()
run(missing_config=True)
print("ALL SCREEN-OFF CHECKS PASSED")
