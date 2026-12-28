import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons

// Two panel instances stand in for two screens' bars.
ShellRoot {
  id: test
  property var first: null
  property var second: null
  property int step: 0
  readonly property string home: Quickshell.env("HOME")
  readonly property string configPath: home + "/.config/onlyvishesh.power-manager.json"
  readonly property string stayAwakePath: home + "/.local/state/omarchy/indicators/stay-awake"
  readonly property bool fire: Quickshell.env("SCREEN_OFF_FIRE") === "1"

  QtObject {
    id: fakeBar
    property color foreground: "white"
    property color barForeground: "white"
    property color background: "black"
    property color urgent: "red"
    property bool foregroundAnimationEnabled: false
    property string fontFamily: "sans-serif"
    property string position: "top"
    property bool vertical: false
    property int barSize: 32
    property var activePopout: null
    function moduleWidgets(name) { return [test.first, test.second] }
    function registerClickTarget(target) {}
    function unregisterClickTarget(target) {}
    function requestPopout(owner) { activePopout = owner }
    function releasePopout(owner) { activePopout = null }
    function showTooltip(target, text) {}
    function hideTooltip(target) {}
  }

  function fail(message) {
    console.log("SCREEN_OFF_SMOKE_FAIL:", message)
    Qt.exit(1)
  }
  function expect(condition, message) { if (!condition) fail(message) }
  function both(predicate) { return predicate(first) && predicate(second) }
  function writeConfig(minutes) {
    var config = {enabled: true, idle: {ac: {sleepAfterMinutes: 0, afterSleep: "ignore"},
                                        batteryHigh: {sleepAfterMinutes: 0, afterSleep: "ignore"},
                                        batteryLow: {sleepAfterMinutes: 0, afterSleep: "ignore"}},
                  screenOff: {ac: {afterMinutes: minutes}, batteryHigh: {afterMinutes: minutes},
                              batteryLow: {afterMinutes: minutes}}}
    shellProc.exec(["sh", "-c", "printf '%s\\n' \"$1\" > \"$2\"", "sh", JSON.stringify(config), configPath])
  }
  function run(command) { shellProc.exec(["sh", "-c", command, "sh", stayAwakePath]) }

  Process { id: shellProc }

  Component.onCompleted: {
    var component = Qt.createComponent(Quickshell.env("POWER_MANAGER_PANEL"))
    if (component.status !== Component.Ready) throw new Error(component.errorString())
    first = component.createObject(test, {bar: fakeBar, manageIpc: false})
    second = component.createObject(test, {bar: fakeBar, manageIpc: false})
    if (!first || !second) throw new Error(component.errorString())
  }

  Timer {
    interval: 1000
    repeat: true
    running: true
    onTriggered: {
      test.step++
      if (Quickshell.env("SCREEN_OFF_MISSING_CONFIG") === "1") {
        if (test.step === 1) {
          expect(both(p => p.screenOffMins === 0 && !p.screenOffArmed), "defaults should leave the timer off")
          console.log("PASS: no config file, timer off; creating file")
          writeConfig(5)
        } else {
          expect(both(p => p.screenOffMins === 5 && p.screenOffArmed), "a newly created config file was not picked up")
          console.log("PASS: newly created config file reaches both instances")
          console.log("SCREEN_OFF_SMOKE_PASS")
          Qt.quit()
        }
        return
      }
      switch (test.step) {
      case 1:
        expect(both(p => p.screenOffMins === 5 && p.screenOffArmed), "fixture should arm both instances")
        console.log("PASS: both instances armed from saved settings")
        // Unsaved edit, then close without Apply.
        first.openedFromMenu = true
        first.open()
        first.setVal("screenOff.ac.afterMinutes", 0)
        first.setVal("screenOff.batteryHigh.afterMinutes", 0)
        first.setVal("screenOff.batteryLow.afterMinutes", 0)
        expect(first.screenOffMins === 5 && first.screenOffArmed, "an unsaved value changed the timer")
        first.close()
        return
      case 2:
        expect(first.screenOffMins === 5 && first.screenOffArmed, "closing without Apply changed the timer")
        console.log("PASS: unsaved value ignored after closing without Apply")
        run("mkdir -p \"$(dirname \"$1\")\" && touch \"$1\"")
        return
      case 3:
        expect(both(p => p.omarchyStayAwake && !p.screenOffArmed), "Stay Awake did not disarm both instances")
        console.log("PASS: Stay Awake disarms both instances")
        run("rm -f \"$1\"")
        return
      case 4:
        expect(both(p => !p.omarchyStayAwake && p.screenOffArmed), "turning Stay Awake off did not rearm")
        console.log("PASS: turning Stay Awake off rearms both instances")
        writeConfig(0)
        return
      case 5:
        expect(both(p => p.screenOffMins === 0 && !p.screenOffArmed), "a saved zero did not reach both instances")
        console.log("PASS: saved zero reaches both instances")
        if (!test.fire) { console.log("SCREEN_OFF_SMOKE_PASS"); Qt.quit(); return }
        writeConfig(1)
        return
      default:
        // Firing check with a 1-minute timer: Stay Awake goes on 30s in, then off 10s later.
        // The display must not go off while it is on, and the countdown must restart after.
        var now = Math.floor(Date.now() / 1000)
        if (test.step === 6) console.log("FIRE_ARMED_AT", now)
        if (test.step === 36) { run("touch \"$1\""); console.log("STAY_AWAKE_ON_AT", now) }
        if (test.step === 46) { run("rm -f \"$1\""); console.log("STAY_AWAKE_OFF_AT", now) }
        if (test.step % 10 === 0) console.log("fire check: step", test.step, "armed", first.screenOffArmed)
        if (test.step === 140) { console.log("SCREEN_OFF_FIRE_DONE"); console.log("SCREEN_OFF_SMOKE_PASS"); Qt.quit() }
      }
    }
  }
}
