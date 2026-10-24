import Foundation
import CoreLocation

// Mirrors catalog.json (schemaVersion 1). The pipeline writes it; the app only reads it.
// Contract lives in CLAUDE.md — change both sides together.

nonisolated struct Catalog: Codable, Sendable {
    static let supportedSchemaVersion = 1

    var schemaVersion: Int
    var generatedAt: String
    var channels: [Channel]
    var places: [Place]
    var videos: [Video]
}

nonisolated struct Channel: Codable, Sendable, Identifiable, Hashable {
    var id: String
    var title: String
}

nonisolated struct Place: Codable, Sendable, Identifiable, Hashable {
    enum Kind: String, Codable, Sendable {
        case spot, city, town, village, island, area, prefecture, region

        /// Prefecture/region places get the "regional" marker style.
        var isRegional: Bool { self == .prefecture || self == .region }
    }

    var id: String          // "gn:<geonameid>" or "custom:<slug>" — ratings key on this, keep stable
    var name: String
    var prefecture: String?
    var lat: Double
    var lon: Double
    var kind: Kind

    var coordinate: CLLocationCoordinate2D { .init(latitude: lat, longitude: lon) }
}

nonisolated struct Video: Codable, Sendable, Identifiable, Hashable {
    enum Scope: String, Codable, Sendable {
        case spot, multi, route, region
    }

    enum Confidence: String, Codable, Sendable {
        case high, medium, low, manual
    }

    var id: String          // YouTube video ID
    var channelId: String
    var title: String       // original (usually Japanese)
    var titleEn: String?    // English translation from the pipeline, if any
    var publishedAt: String
    var durationSec: Int?
    var embeddable: Bool
    var scope: Scope
    var placeIds: [String]  // ordered as mentioned / travelled
    var regionId: String?   // region scope only: the place that gets the pin
    var anchor: [Double]?   // [lat, lon] manual override for the region pin
    var confidence: Confidence

    /// English when available — the headline in lists. Show `title` as the secondary line.
    var displayTitle: String { titleEn ?? title }
    /// The original title, only when it differs from `displayTitle`.
    var originalTitleIfTranslated: String? { titleEn == nil ? nil : title }

    var watchURL: URL { URL(string: "https://www.youtube.com/watch?v=\(id)")! }
    var thumbnailURL: URL { URL(string: "https://i.ytimg.com/vi/\(id)/mqdefault.jpg")! }
}
