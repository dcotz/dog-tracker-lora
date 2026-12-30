import XCTest
import CryptoKit

final class Handheld: XCTestCase {
    // The operator opens Tracking. Never launch, activate or tap controls.
    func testLivePeer() throws {
        continueAfterFailure = false
        let app = XCUIApplication(bundleIdentifier: "com.dcotz.DogTracking")
        guard app.state == .runningForeground else { throw XCTSkip("Bring Tracking to foreground") }
        let elements = app.descendants(matching: .any).allElementsBoundByIndex
        let labels = elements.map { $0.label }
        guard let start = labels.firstIndex(where: { $0.lowercased() == "handheld receiver" }),
              let end = labels[start...].firstIndex(of: "Reset receivers…"),
              let disconnect = (start..<end).first(where: {
                  elements[$0].elementType == .button && labels[$0] == "Disconnect"
              }),
              labels[start..<disconnect].contains("Connected"),
              let bluetooth = labels[start..<disconnect].lastIndex(where: { $0.hasPrefix("Bluetooth ID • ") })
        else { throw XCTSkip("No connected handheld section") }
        let ids = (bluetooth..<disconnect).filter {
            elements[$0].elementType == .staticText &&
            labels[$0].range(of: "^![0-9a-f]{8}$", options: .regularExpression) != nil
        }
        guard ids.count == 1, let i = ids.first, app.state == .runningForeground,
              elements[i].label == labels[i], elements[disconnect].label == "Disconnect" else {
            throw XCTSkip("Missing, ambiguous or changing receiver identity")
        }
        let digest = SHA256.hash(data: Data(labels[i].utf8)).map { String(format: "%02x", $0) }.joined()
        print("H02_LIVE_" + digest)
    }
}
