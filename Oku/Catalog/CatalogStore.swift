import Foundation
import CoreLocation
import Observation

nonisolated enum CatalogError: LocalizedError {
    case missingResource(String)
    case unsupportedSchema(found: Int, expected: Int)
    case decoding(Error)

    var errorDescription: String? {
        switch self {
        case .missingResource(let name):
            return "catalog: \(name) not found in the app bundle."
        case .unsupportedSchema(let found, let expected):
            return "catalog: schemaVersion \(found) is not supported (expected \(expected))."
        case .decoding(let error):
            return "catalog: could not decode catalog.json (\(error.localizedDescription))."
        }
    }
}

/// Read-only, in-memory view over the catalog plus the derived pin logic.
@Observable
final class CatalogStore {
    private(set) var catalog: Catalog

    /// Changing this changes `pinCoordinate(for:)` results for region places.
    var anchorRule: RegionAnchorRule = .medoid

    // Indices, rebuilt in `init`. Derived data, not observable state.
    @ObservationIgnored private var placesById: [String: Place] = [:]
    @ObservationIgnored private var channelsById: [String: Channel] = [:]
    @ObservationIgnored private var spotVideosByPlace: [String: [Video]] = [:]   // spot/multi/route, catalog order
    @ObservationIgnored private var regionVideosByRegion: [String: [Video]] = [:] // catalog order
    @ObservationIgnored private var pinnedIds: Set<String> = []

    init(catalog: Catalog) {
        self.catalog = catalog
        rebuildIndices()
    }

    // MARK: Loading

    static func loadBundled(bundle: Bundle = .main) throws -> Catalog {
        guard let url = bundle.url(forResource: "catalog", withExtension: "json") else {
            throw CatalogError.missingResource("catalog.json")
        }
        let data = try Data(contentsOf: url)
        return try decode(data)
    }

    nonisolated static func decode(_ data: Data) throws -> Catalog {
        // Check the version first so a future schema reports as unsupported, not as a decoding error.
        struct Header: Decodable { var schemaVersion: Int }
        do {
            let header = try JSONDecoder().decode(Header.self, from: data)
            guard header.schemaVersion == Catalog.supportedSchemaVersion else {
                throw CatalogError.unsupportedSchema(found: header.schemaVersion,
                                                     expected: Catalog.supportedSchemaVersion)
            }
            return try JSONDecoder().decode(Catalog.self, from: data)
        } catch let error as CatalogError {
            throw error
        } catch {
            throw CatalogError.decoding(error)
        }
    }

    // MARK: Lookups

    func place(_ id: String) -> Place? { placesById[id] }
    func channel(_ id: String) -> Channel? { channelsById[id] }

    /// Places that get a pin: listed by any spot/multi/route video, or the `regionId` of a region
    /// video. Region members get no pin through a region video. Catalog order.
    var pinnedPlaces: [Place] {
        catalog.places.filter { pinnedIds.contains($0.id) }
    }

    /// spot/multi/route videos listing the place, plus region videos whose `regionId` is it.
    /// Newest first.
    func videos(forPlace id: String) -> [Video] {
        let merged = (spotVideosByPlace[id] ?? []) + (regionVideosByRegion[id] ?? [])
        return Self.sortedNewestFirst(merged)
    }

    /// The video's `placeIds` resolved in order (unknown ids are skipped).
    func memberPlaces(of video: Video) -> [Place] {
        video.placeIds.compactMap { placesById[$0] }
    }

    func pinCoordinate(for place: Place) -> CLLocationCoordinate2D {
        guard let regionVideos = regionVideosByRegion[place.id], !regionVideos.isEmpty else {
            return place.coordinate
        }

        let override = regionVideos
            .lazy
            .compactMap { $0.anchor }
            .first { $0.count == 2 }
            .map { CLLocationCoordinate2D(latitude: $0[0], longitude: $0[1]) }

        var seen = Set<String>()
        var members: [CLLocationCoordinate2D] = []
        for video in regionVideos {
            for member in memberPlaces(of: video) where seen.insert(member.id).inserted {
                members.append(member.coordinate)
            }
        }

        return RegionAnchorRule.anchor(rule: anchorRule,
                                       override: override,
                                       members: members,
                                       regionCoordinate: place.coordinate)
    }

    // MARK: Indexing

    private func rebuildIndices() {
        placesById = Dictionary(catalog.places.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        channelsById = Dictionary(catalog.channels.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })

        var spot: [String: [Video]] = [:]
        var region: [String: [Video]] = [:]
        var pinned = Set<String>()

        // Catalog order is kept here ("first non-nil anchor", "first-seen member order");
        // `videos(forPlace:)` does the newest-first sort.
        for video in catalog.videos {
            switch video.scope {
            case .spot, .multi, .route:
                for id in Set(video.placeIds) {
                    spot[id, default: []].append(video)
                    pinned.insert(id)
                }
            case .region:
                if let regionId = video.regionId {
                    region[regionId, default: []].append(video)
                    pinned.insert(regionId)
                }
            }
        }
        spotVideosByPlace = spot
        regionVideosByRegion = region
        pinnedIds = pinned
    }

    nonisolated private static func sortedNewestFirst(_ videos: [Video]) -> [Video] {
        let formatter = ISO8601DateFormatter()
        let keyed = videos.map { ($0, formatter.date(from: $0.publishedAt) ?? .distantPast) }
        return keyed
            .sorted { lhs, rhs in
                if lhs.1 != rhs.1 { return lhs.1 > rhs.1 }
                return lhs.0.id < rhs.0.id
            }
            .map(\.0)
    }
}
