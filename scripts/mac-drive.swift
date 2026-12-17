// Mouse, keys and window positions for the probes on a Mac runner.
//   mac-drive bounds <pid>        "x y width height" of each of the process's ordinary windows
//   mac-drive click <x> <y>       a left click (screen points, origin at the top left)
//   mac-drive move <x> <y>
//   mac-drive key <code> [cmd]    a key press (virtual key code; q is 12, w is 13)
import CoreGraphics
import Foundation

let a = CommandLine.arguments
func pause(_ ms: UInt32) { usleep(ms * 1000) }
let src = CGEventSource(stateID: .hidSystemState)

switch a.count > 1 ? a[1] : "" {
case "bounds":
  let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] ?? []
  for w in list where (w[kCGWindowOwnerPID as String] as? Int) == Int(a[2]) {
    if (w[kCGWindowLayer as String] as? Int) != 0 { continue }
    let b = w[kCGWindowBounds as String] as! [String: Any]
    print(b["X"]!, b["Y"]!, b["Width"]!, b["Height"]!)
  }
case "move", "click":
  let p = CGPoint(x: Double(a[2])!, y: Double(a[3])!)
  CGEvent(mouseEventSource: src, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
  pause(300)
  if a[1] == "click" {
    CGEvent(mouseEventSource: src, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
    pause(80)
    CGEvent(mouseEventSource: src, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left)?.post(tap: .cghidEventTap)
  }
case "key":
  for down in [true, false] {
    let e = CGEvent(keyboardEventSource: src, virtualKey: CGKeyCode(a[2])!, keyDown: down)
    if a.count > 3 && a[3] == "cmd" { e?.flags = .maskCommand }
    e?.post(tap: .cghidEventTap)
    pause(60)
  }
default:
  print("usage: see the source"); exit(2)
}
