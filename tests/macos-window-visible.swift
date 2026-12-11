import CoreFoundation
import CoreGraphics
import Foundation

guard CommandLine.arguments.count == 2,
      let pid = Int32(CommandLine.arguments[1]) else {
    fputs("usage: macos-window-visible.swift PID\n", stderr)
    exit(2)
}

let options: CGWindowListOption = [.optionOnScreenOnly, .excludeDesktopElements]
let deadline = Date().addingTimeInterval(5)
while Date() < deadline {
    let windows = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] ?? []
    for window in windows {
        guard let owner = window[kCGWindowOwnerPID as String] as? Int,
              owner == Int(pid),
              let layer = window[kCGWindowLayer as String] as? Int,
              layer == 0,
              let boundsValue = window[kCGWindowBounds as String] as? CFDictionary,
              let bounds = CGRect(dictionaryRepresentation: boundsValue),
              bounds.width >= 500,
              bounds.height >= 350 else {
            continue
        }
        print("\(Int(bounds.width))x\(Int(bounds.height))")
        exit(0)
    }
    Thread.sleep(forTimeInterval: 0.1)
}
exit(1)
