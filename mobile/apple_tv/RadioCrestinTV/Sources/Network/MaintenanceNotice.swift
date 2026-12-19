import Foundation

/// What the API says while Radio Crestin's servers are under maintenance.
///
/// During a planned upgrade Cloudflare answers for the API and the HLS
/// hosts from static files: every GET gets a 404 whose JSON body says
/// `"error": "maintenance"`, with the text to show in `message` and, per
/// language, in `messages`; every POST and OPTIONS a 405 with no body. Both
/// carry an `X-Maintenance` header. The stations' own streams stay up, so
/// the app keeps playing them and only hides what needs the API.
///
/// Only that answer means maintenance: a network failure, a timeout or a
/// server fault (5xx) without it is an ordinary outage.
struct MaintenanceNotice: Equatable, Sendable {
    /// The API's text, in Romanian when it sent one. Shown only where no
    /// station is listed (the error screen of a launch with no catalog at
    /// all), where it is true that the stations will be back: the screens
    /// that list them show the app's own notice (`MaintenanceBanner`).
    let text: String

    /// The text the app shows when the API sent none (a 405 has no body):
    /// the API's own Romanian wording.
    static let defaultText = "Serverele Radio Creștin sunt în mentenanță. "
        + "Posturile vor reveni în curând — îți mulțumim pentru răbdare."

    /// The app's language: every screen of the TV app is in Romanian.
    static let language = "ro"

    init(text: String = Self.defaultText) {
        self.text = text
    }

    /// The notice an HTTP answer carries; nil when it is no maintenance
    /// answer.
    ///
    /// - Parameters:
    ///   - status: the answer's HTTP status.
    ///   - maintenanceHeader: its `X-Maintenance` header, if any.
    ///   - body: its body.
    init?(status: Int, maintenanceHeader: String?, body: Data) {
        let payload = (try? JSONSerialization.jsonObject(with: body))
            as? [String: Any]
        if let payload, Self.saysMaintenance(payload) {
            self.init(text: Self.text(of: payload) ?? Self.defaultText)
        } else if status == 405, !(maintenanceHeader ?? "").isEmpty {
            self.init()
        } else {
            return nil
        }
    }

    /// The notice `response` and `body` carry; nil when they are no
    /// maintenance answer.
    init?(response: HTTPURLResponse, body: Data) {
        self.init(
            status: response.statusCode,
            maintenanceHeader: response.value(forHTTPHeaderField: "X-Maintenance"),
            body: body
        )
    }

    /// `"error": "maintenance"`, or a GraphQL-style error whose
    /// `extensions.maintenance` is true.
    private static func saysMaintenance(_ payload: [String: Any]) -> Bool {
        if payload["error"] as? String == "maintenance" { return true }
        let errors = payload["errors"] as? [[String: Any]] ?? []
        return errors.contains { error in
            let extensions = error["extensions"] as? [String: Any]
            return extensions?["maintenance"] as? Bool == true
        }
    }

    /// `messages.ro`, else `message`, else the first error's `message`.
    private static func text(of payload: [String: Any]) -> String? {
        let messages = payload["messages"] as? [String: Any]
        let errors = payload["errors"] as? [[String: Any]]
        let candidates: [Any?] = [
            messages?[language], payload["message"], errors?.first?["message"],
        ]
        return candidates.lazy
            .compactMap { ($0 as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) }
            .first { !$0.isEmpty }
    }
}
