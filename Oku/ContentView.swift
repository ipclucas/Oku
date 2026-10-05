import SwiftUI

struct ContentView: View {
    @Environment(CatalogStore.self) private var store
    @State private var selectedPlaceId: String?

    var body: some View {
        JapanMapView(pins: pins, extents: extents, onSelectPlace: { selectedPlaceId = $0 })
            .ignoresSafeArea()
            .sheet(item: $selectedPlaceId) { id in
                PlaceDetailView(placeId: id)
                    .presentationDetents([.medium, .large])
                    .presentationBackgroundInteraction(.enabled(upThrough: .medium))
            }
    }

    private var pins: [MapPin] {
        store.pinnedPlaces.map {
            MapPin(placeId: $0.id, name: $0.name, coordinate: store.pinCoordinate(for: $0),
                   isRegional: $0.kind.isRegional)
        }
    }

    /// Extents of the selected place's multi-place videos (routes, groups, regions).
    private var extents: [VideoExtent] {
        guard let id = selectedPlaceId, let place = store.place(id) else { return [] }
        return store.videos(forPlace: id).compactMap { video in
            let members = store.memberPlaces(of: video).map(\.coordinate)
            switch video.scope {
            case .spot: return nil
            case .route: return VideoExtent(videoId: video.id, style: .route, coordinates: members)
            case .multi: return VideoExtent(videoId: video.id, style: .multi, coordinates: members)
            case .region:
                return VideoExtent(videoId: video.id, style: .region,
                                   coordinates: [store.pinCoordinate(for: place)] + members)
            }
        }
    }
}

extension String: @retroactive Identifiable {
    public var id: String { self }
}
