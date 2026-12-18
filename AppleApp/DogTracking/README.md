# Dog Tracking for iPhone

This standalone SwiftUI app checks that you can open the project, sign it, install it and launch it on an iPhone. It shows one static **Dog Tracking** screen. It has no packages, radio connection, maps, location services or backend. No Python setup is needed.

## Open in Xcode 16.2

Use a Mac with Xcode 16.2 and the iOS platform installed. The deployment target is iOS 16.0. For a device run use an iPhone running iOS 16 or later that your Xcode installation supports.

For a fresh checkout while this PR is open, run in Terminal

```sh
git clone --branch codex/iphone-test-app https://github.com/dcotz/dog-tracker-lora.git
cd dog-tracker-lora
open AppleApp/DogTracking/DogTracking.xcodeproj
```

In an existing clean checkout, run `git fetch origin` and `git switch codex/iphone-test-app`, then use the same `open` command. After merge, use updated `main` instead. You can also double-click **DogTracking.xcodeproj** in Finder. No project generator or workspace is required.

## Sign and run

1. In **Xcode → Settings → Accounts**, sign in with your Apple Account if needed.
2. Connect and unlock the iPhone. Accept the trust prompt. If prompted, enable **Settings → Privacy & Security → Developer Mode** on the phone, restart it and confirm.
3. In the project navigator, click the blue **DogTracking** project. Under **Targets**, select **DogTracking → Signing & Capabilities**.
4. Leave **Automatically manage signing** checked and select your **Personal Team**. The project has no preset team. If Apple reports that `com.dcotz.DogTracking` is unavailable, choose a unique bundle identifier locally. Keep personal team and signing changes out of commits.
5. Select the shared **DogTracking** scheme and your iPhone as the run destination. Press **⌘R**. Allow Xcode to finish device preparation. If iOS asks you to trust the developer, follow the prompt under **Settings → General → VPN & Device Management**, then run again.

**Success** means Xcode installs and opens the app and the phone displays **Dog Tracking** in the centre of the screen. No radio or permission prompts are expected from the app. A simulator can show the screen without a team, but only the physical phone verifies device signing.

Return to the Home Screen and look for the white wolf profile on black. Tap it to reopen the app. The launch screen content remains unchanged.

## Project layout

- [DogTrackingApp.swift](DogTracking/DogTrackingApp.swift) is the SwiftUI entry point and the complete screen.
- [AppIcon](DogTracking/Assets.xcassets/AppIcon.appiconset/AppIcon.png) supplies one opaque 1024 × 1024 PNG. Xcode generates the smaller sizes and iOS applies the corner mask.
- [Project settings](DogTracking.xcodeproj/project.pbxproj) define one iPhone target, automatic signing and a generated Info.plist.
- [Shared scheme](DogTracking.xcodeproj/xcshareddata/xcschemes/DogTracking.xcscheme) runs the Debug build.

The iPhone app is version 0.1.0 (build 2). Its version is independent of the desktop Position App.
