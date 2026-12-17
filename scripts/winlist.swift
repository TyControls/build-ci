// Prints one line per on-screen window: "<owner pid> <layer> <width> <height>".
// The window server's list names the owning process without any permission prompt
// (only window titles and contents need the screen-recording permission).
//
// "winlist quit <pid>" asks that program to quit, the way the Dock does.
import AppKit
import CoreGraphics
import Foundation

if CommandLine.arguments.count == 3 && CommandLine.arguments[1] == "quit" {
    let app = NSRunningApplication(processIdentifier: pid_t(CommandLine.arguments[2])!)
    exit(app?.terminate() == true ? 0 : 1)
}

let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
let list = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] ?? []
for w in list {
    let pid = (w[kCGWindowOwnerPID as String] as? NSNumber)?.intValue ?? 0
    let layer = (w[kCGWindowLayer as String] as? NSNumber)?.intValue ?? 0
    let bounds = w[kCGWindowBounds as String] as? [String: Any] ?? [:]
    let width = (bounds["Width"] as? NSNumber)?.intValue ?? 0
    let height = (bounds["Height"] as? NSNumber)?.intValue ?? 0
    print("\(pid) \(layer) \(width) \(height)")
}
