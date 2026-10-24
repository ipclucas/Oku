import Testing
import Foundation
import CoreLocation
@testable import Oku

@MainActor
struct CatalogTests {

    // MARK: Helpers

    static let catalogURL = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()      // OkuTests
        .deletingLastPathComponent()      // repo root
        .appendingPathComponent("OkuTests/Fixtures/sample_catalog.json")

    static func loadSample() throws -> Catalog {
        try CatalogStore.decode(Data(contentsOf: catalogURL))
    }

    static func coord(_ lat: Double, _ lon: Double) -> CLLocationCoordinate2D {
        CLLocationCoordinate2D(latitude: lat, longitude: lon)
    }

    static func same(_ a: CLLocationCoordinate2D, _ b: CLLocationCoordinate2D) -> Bool {
        abs(a.latitude - b.latitude) < 1e-9 && abs(a.longitude - b.longitude) < 1e-9
    }

    // MARK: Catalog loading

    @Test func sampleCatalogDecodes() throws {
        let catalog = try Self.loadSample()
        #expect(catalog.schemaVersion == Catalog.supportedSchemaVersion)
        #expect(catalog.places.count == 19)
        #expect(catalog.videos.count == 13)
        #expect(catalog.channels.count == 1)
    }

    @Test func translatedTitleIsHeadlineAndOriginalIsSecondary() throws {
        let videos = Dictionary(uniqueKeysWithValues: try Self.loadSample().videos.map { ($0.id, $0) })
        let translated = try #require(videos["SAMPLE00001"])
        #expect(translated.displayTitle == "Onomichi: Japan's Slope Town")
        #expect(translated.originalTitleIfTranslated == "尾道：坂の町")
        let plain = try #require(videos["SAMPLE00004"])   // no titleEn in the JSON
        #expect(plain.displayTitle == "Naoshima Art Island")
        #expect(plain.originalTitleIfTranslated == nil)
    }

    @Test func rejectsUnsupportedSchemaVersion() throws {
        let json = #"{"schemaVersion": 99, "generatedAt": "x", "channels": [], "places": [], "videos": []}"#
        #expect(throws: CatalogError.self) {
            try CatalogStore.decode(Data(json.utf8))
        }
    }

    @Test func realCatalogBundledInApp() throws {
        // The host app bundle ships the pipeline's catalog; it must decode at the supported version.
        let catalog = try CatalogStore.loadBundled(bundle: .main)
        #expect(catalog.schemaVersion == Catalog.supportedSchemaVersion)
    }

    // MARK: Store

    @Test func pinnedPlacesSkipRegionMembers() throws {
        let store = CatalogStore(catalog: try Self.loadSample())
        let ids = Set(store.pinnedPlaces.map(\.id))
        #expect(ids.contains("sample:noto"))
        #expect(ids.contains("sample:kochi-pref"))
        #expect(!ids.contains("sample:nanao"))
        #expect(!ids.contains("sample:wajima"))
        #expect(!ids.contains("sample:suzu"))
        #expect(ids.contains("sample:onomichi"))
        // 19 places minus the 3 Noto members.
        #expect(ids.count == 16)
    }

    @Test func videosForPlaceNewestFirst() throws {
        let store = CatalogStore(catalog: try Self.loadSample())
        let videos = store.videos(forPlace: "sample:onomichi")
        #expect(videos.map(\.id) == ["SAMPLE00013", "SAMPLE00002", "SAMPLE00001"])
    }

    @Test func regionVideosListedUnderRegionNotMembers() throws {
        let store = CatalogStore(catalog: try Self.loadSample())
        #expect(store.videos(forPlace: "sample:noto").map(\.id) == ["SAMPLE00011"])
        #expect(store.videos(forPlace: "sample:wajima").isEmpty)
    }

    @Test func memberPlacesKeepOrder() throws {
        let store = CatalogStore(catalog: try Self.loadSample())
        let video = try #require(store.catalog.videos.first { $0.id == "SAMPLE00005" })
        #expect(store.memberPlaces(of: video).map(\.id)
                == ["sample:kanazawa", "sample:shirakawago", "sample:takayama"])
    }

    @Test func pinCoordinateForRegionIsWajimaUnderMedoid() throws {
        // Hand-checked: summed distance to the other two members is ~71 km for Wajima,
        // ~83 km for Suzu and ~90 km for Nanao.
        let store = CatalogStore(catalog: try Self.loadSample())
        let noto = try #require(store.place("sample:noto"))
        let wajima = try #require(store.place("sample:wajima"))
        #expect(Self.same(store.pinCoordinate(for: noto), wajima.coordinate))
    }

    @Test func changingAnchorRuleMovesRegionPin() throws {
        let store = CatalogStore(catalog: try Self.loadSample())
        let noto = try #require(store.place("sample:noto"))
        store.anchorRule = .regionPlace
        #expect(Self.same(store.pinCoordinate(for: noto), noto.coordinate))
        store.anchorRule = .first
        let nanao = try #require(store.place("sample:nanao"))
        #expect(Self.same(store.pinCoordinate(for: noto), nanao.coordinate))
    }

    @Test func regionWithoutMembersUsesOwnCoordinate() throws {
        let store = CatalogStore(catalog: try Self.loadSample())
        let kochi = try #require(store.place("sample:kochi-pref"))
        #expect(Self.same(store.pinCoordinate(for: kochi), kochi.coordinate))
    }

    @Test func regionAnchorOverrideOnVideoWins() throws {
        var catalog = try Self.loadSample()
        let index = try #require(catalog.videos.firstIndex { $0.id == "SAMPLE00011" })
        catalog.videos[index].anchor = [37.5, 137.0]
        let store = CatalogStore(catalog: catalog)
        let noto = try #require(store.place("sample:noto"))
        #expect(Self.same(store.pinCoordinate(for: noto), Self.coord(37.5, 137.0)))
    }

    // MARK: RegionAnchorRule

    private let region = CatalogTests.coord(10, 10)

    @Test func medoidPicksMiddleOfCollinearPoints() {
        let a = Self.coord(35.0, 135.0)
        let b = Self.coord(35.5, 135.5)
        let c = Self.coord(36.0, 136.0)
        let result = RegionAnchorRule.anchor(rule: .medoid, override: nil, members: [a, c, b], regionCoordinate: region)
        #expect(Self.same(result, b))
    }

    @Test func medoidTiesGoToEarliestMember() {
        let a = Self.coord(35.0, 135.0)
        let b = Self.coord(35.0, 135.0)
        let result = RegionAnchorRule.anchor(rule: .medoid, override: nil, members: [a, b], regionCoordinate: region)
        #expect(Self.same(result, a))
        // Two distinct points are symmetric: earliest wins.
        let x = Self.coord(35.0, 135.0), y = Self.coord(36.0, 136.0)
        let r2 = RegionAnchorRule.anchor(rule: .medoid, override: nil, members: [x, y], regionCoordinate: region)
        #expect(Self.same(r2, x))
    }

    @Test func overrideWinsOverEverything() {
        let override = Self.coord(1, 2)
        for rule in RegionAnchorRule.allCases {
            let result = RegionAnchorRule.anchor(rule: rule, override: override,
                                                 members: [Self.coord(35, 135), Self.coord(36, 136)],
                                                 regionCoordinate: region)
            #expect(Self.same(result, override))
        }
        // Even with no members.
        #expect(Self.same(RegionAnchorRule.anchor(rule: .medoid, override: override, members: [], regionCoordinate: region), override))
    }

    @Test func fewerThanTwoMembersFallsBackToRegionCoordinate() {
        for rule in RegionAnchorRule.allCases {
            let none = RegionAnchorRule.anchor(rule: rule, override: nil, members: [], regionCoordinate: region)
            #expect(Self.same(none, region))
            let one = RegionAnchorRule.anchor(rule: rule, override: nil, members: [Self.coord(35, 135)], regionCoordinate: region)
            #expect(Self.same(one, region))
        }
    }

    @Test func centroidAndFirst() {
        let members = [Self.coord(34, 132), Self.coord(36, 136), Self.coord(38, 140)]
        let centroid = RegionAnchorRule.anchor(rule: .centroid, override: nil, members: members, regionCoordinate: region)
        #expect(Self.same(centroid, Self.coord(36, 136)))
        let first = RegionAnchorRule.anchor(rule: .first, override: nil, members: members, regionCoordinate: region)
        #expect(Self.same(first, members[0]))
        let regionPlace = RegionAnchorRule.anchor(rule: .regionPlace, override: nil, members: members, regionCoordinate: region)
        #expect(Self.same(regionPlace, region))
    }

    @Test func haversineKnownDistance() {
        // Tokyo Station to Osaka Station is ~400 km.
        let d = Geo.haversineMeters(Self.coord(35.6812, 139.7671), Self.coord(34.7025, 135.4959))
        #expect(d > 395_000 && d < 405_000)
        #expect(Geo.haversineMeters(Self.coord(35, 135), Self.coord(35, 135)) == 0)
    }
}
