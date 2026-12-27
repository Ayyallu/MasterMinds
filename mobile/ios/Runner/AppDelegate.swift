import Flutter
import UIKit
import UserNotifications

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate {
  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    let center = NotificationCenter.default
    center.addObserver(
      self, selector: #selector(coverWindows(_:)), name: UIScene.willDeactivateNotification, object: nil)
    center.addObserver(
      self, selector: #selector(uncoverWindows(_:)), name: UIScene.didActivateNotification, object: nil)
    // Exam reminders: shown while the app is open, and opened by a tap (US-79).
    UNUserNotificationCenter.current().delegate = self as UNUserNotificationCenterDelegate
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
  }

  // The app switcher shows an empty page instead of the app (US-102).
  private static let coverTag = 0x4D4D

  @objc private func coverWindows(_ notification: Notification) {
    guard let scene = notification.object as? UIWindowScene else { return }
    for window in scene.windows where window.viewWithTag(Self.coverTag) == nil {
      let cover = UIView(frame: window.bounds)
      cover.tag = Self.coverTag
      cover.backgroundColor = .systemBackground
      cover.autoresizingMask = [.flexibleWidth, .flexibleHeight]
      window.addSubview(cover)
    }
  }

  @objc private func uncoverWindows(_ notification: Notification) {
    guard let scene = notification.object as? UIWindowScene else { return }
    for window in scene.windows {
      window.viewWithTag(Self.coverTag)?.removeFromSuperview()
    }
  }
}
