// camgrab: stream webcam frames to stdout for tools/bench/led-cam.py (macOS only).
//
// Usage: camgrab [--list] [--device NAME] [--width 640] [--height 480]
//                [--seconds N] [--lock-exposure-after S]
//
// Output on stdout: one JSON header line {"width":W,"height":H,"format":"BGRA"},
// then for each frame an 8-byte little-endian Float64 capture time in seconds,
// followed by W*H*4 bytes of BGRA pixels (rows packed, no padding).
// Progress and errors go to stderr. Exits 0 when the reader closes the pipe or the
// process that started it exits.

import AVFoundation
import Foundation

func fail(_ msg: String) -> Never {
  FileHandle.standardError.write(("camgrab: " + msg + "\n").data(using: .utf8)!)
  exit(1)
}

var args = Array(CommandLine.arguments.dropFirst())
func option(_ name: String) -> String? {
  guard let i = args.firstIndex(of: name), i + 1 < args.count else { return nil }
  return args[i + 1]
}

let devices = AVCaptureDevice.DiscoverySession(
  deviceTypes: [.external, .builtInWideAngleCamera], mediaType: .video, position: .unspecified
).devices

if args.contains("--list") {
  for d in devices { print(d.localizedName) }
  exit(0)
}

let width = Int32(option("--width") ?? "640")!
let height = Int32(option("--height") ?? "480")!
let seconds = Double(option("--seconds") ?? "0")!  // 0 = until the reader stops
let lockAfter = Double(option("--lock-exposure-after") ?? "-1")!

// Camera access is granted per terminal app (System Settings > Privacy > Camera).
if AVCaptureDevice.authorizationStatus(for: .video) == .notDetermined {
  let asked = DispatchSemaphore(value: 0)
  AVCaptureDevice.requestAccess(for: .video) { _ in asked.signal() }
  asked.wait()
}
guard AVCaptureDevice.authorizationStatus(for: .video) == .authorized else {
  fail("no camera access: allow this terminal app in System Settings > Privacy & Security > Camera")
}

let wanted = option("--device")
guard let device = devices.first(where: { wanted == nil || $0.localizedName.localizedCaseInsensitiveContains(wanted!) })
else { fail("no camera matching \(wanted ?? "any"); --list shows names") }

guard let format = device.formats.first(where: {
  let d = CMVideoFormatDescriptionGetDimensions($0.formatDescription)
  return d.width == width && d.height == height
    && $0.videoSupportedFrameRateRanges.contains { $0.maxFrameRate >= 29 }
}) else { fail("\(device.localizedName) has no 30 fps \(width)x\(height) format") }

let session = AVCaptureSession()
session.beginConfiguration()
guard let input = try? AVCaptureDeviceInput(device: device), session.canAddInput(input)
else { fail("can't open \(device.localizedName)") }
session.addInput(input)
do {
  try device.lockForConfiguration()
  device.activeFormat = format
  device.unlockForConfiguration()
} catch { fail("can't configure \(device.localizedName): \(error)") }

final class Sink: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
  let out = FileHandle.standardOutput
  var frames = 0
  func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer, from connection: AVCaptureConnection) {
    guard let px = CMSampleBufferGetImageBuffer(sample) else { return }
    CVPixelBufferLockBaseAddress(px, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(px, .readOnly) }
    let w = CVPixelBufferGetWidth(px), h = CVPixelBufferGetHeight(px)
    let stride = CVPixelBufferGetBytesPerRow(px)
    let base = CVPixelBufferGetBaseAddress(px)!.assumingMemoryBound(to: UInt8.self)
    var data = Data(capacity: 8 + w * h * 4)
    var t = CMSampleBufferGetPresentationTimeStamp(sample).seconds.bitPattern.littleEndian
    withUnsafeBytes(of: &t) { data.append(contentsOf: $0) }
    for row in 0..<h { data.append(base + row * stride, count: w * 4) }
    do { try out.write(contentsOf: data) } catch { exit(0) }  // reader closed the pipe
    frames += 1
  }
}

let output = AVCaptureVideoDataOutput()
// Width/height here make the output scale to the header's size even if the
// session preset picks a different capture format.
output.videoSettings = [
  kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
  kCVPixelBufferWidthKey as String: Int(width),
  kCVPixelBufferHeightKey as String: Int(height),
]
output.alwaysDiscardsLateVideoFrames = false
let sink = Sink()
output.setSampleBufferDelegate(sink, queue: DispatchQueue(label: "camgrab"))
guard session.canAddOutput(output) else { fail("can't add video output") }
session.addOutput(output)
session.commitConfiguration()

signal(SIGPIPE, SIG_IGN)
FileHandle.standardOutput.write(
  "{\"width\":\(width),\"height\":\(height),\"format\":\"BGRA\"}\n".data(using: .utf8)!)
session.startRunning()

// Auto-exposure settles first; locking then keeps the frame rate and brightness
// from drifting while LEDs flash on and off.
if lockAfter >= 0 {
  DispatchQueue.main.asyncAfter(deadline: .now() + lockAfter) {
    guard device.isExposureModeSupported(.locked), (try? device.lockForConfiguration()) != nil else {
      FileHandle.standardError.write("camgrab: exposure lock not supported\n".data(using: .utf8)!)
      return
    }
    device.exposureMode = .locked
    device.unlockForConfiguration()
  }
}
if seconds > 0 {
  DispatchQueue.main.asyncAfter(deadline: .now() + seconds) {
    session.stopRunning()
    exit(0)
  }
}
// A caller that dies without stopping us (crash, kill, timeout) would otherwise keep the
// camera busy for the next run: with no frames coming, we'd never see its pipe close.
let parent = getppid()
Thread.detachNewThread { while getppid() == parent { sleep(1) }; exit(0) }
dispatchMain()
