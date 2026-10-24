import SwiftUI

/// Place sheet. Owns its own NavigationStack so it can be presented directly with `.sheet`;
/// tapping a video pushes `VideoPlayerView`.
struct PlaceDetailView: View {
    let placeId: String
    @Environment(CatalogStore.self) private var store

    var body: some View {
        NavigationStack {
            if let place = store.place(placeId) {
                content(for: place)
                    .navigationTitle(place.name)
                    .navigationBarTitleDisplayMode(.inline)
            } else {
                ContentUnavailableView("Place not found", systemImage: "mappin.slash",
                                       description: Text(placeId))
            }
        }
    }

    @ViewBuilder
    private func content(for place: Place) -> some View {
        let videos = store.videos(forPlace: place.id)
        List {
            Section {
                header(for: place)
            }

            // Ratings section — phase 3

            Section("Videos") {
                if videos.isEmpty {
                    Text("No videos").foregroundStyle(.secondary)
                }
                ForEach(videos) { video in
                    NavigationLink {
                        VideoPlayerView(video: video, channelTitle: store.channel(video.channelId)?.title)
                    } label: {
                        VideoRow(video: video, currentPlaceId: place.id)
                    }
                }
            }
        }
    }

    private func header(for place: Place) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(place.name).font(.title2.bold())
            HStack(spacing: 8) {
                if let prefecture = place.prefecture {
                    Text(prefecture).foregroundStyle(.secondary)
                }
                Text(place.kind.rawValue.capitalized)
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 2)
                    .background(place.kind.isRegional ? Color.orange.opacity(0.2) : Color.accentColor.opacity(0.15),
                                in: Capsule())
            }
        }
    }
}

private struct VideoRow: View {
    let video: Video
    let currentPlaceId: String
    @Environment(CatalogStore.self) private var store

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            thumbnail
            VStack(alignment: .leading, spacing: 4) {
                Text(video.displayTitle).font(.subheadline.weight(.semibold)).lineLimit(2)
                if let original = video.originalTitleIfTranslated {
                    Text(original).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                }
                HStack(spacing: 6) {
                    if let duration = video.durationSec {
                        Text(Self.format(duration: duration))
                    }
                    if let channel = store.channel(video.channelId) {
                        Text(channel.title)
                    }
                }
                .font(.caption)
                .foregroundStyle(.secondary)

                Text(scopeCaption).font(.caption).foregroundStyle(.secondary)

                if video.scope == .multi || video.scope == .route {
                    let others = store.memberPlaces(of: video).filter { $0.id != currentPlaceId }
                    if !others.isEmpty {
                        FlowLabels(names: others.map(\.name))
                    }
                }
            }
        }
        .padding(.vertical, 2)
    }

    private var thumbnail: some View {
        AsyncImage(url: video.thumbnailURL) { phase in
            switch phase {
            case .success(let image):
                image.resizable().scaledToFill()
            default:
                Rectangle().fill(.quaternary)
                    .overlay { Image(systemName: "play.rectangle").foregroundStyle(.secondary) }
            }
        }
        .frame(width: 112, height: 63)
        .clipShape(RoundedRectangle(cornerRadius: 6))
    }

    private var scopeCaption: String {
        switch video.scope {
        case .spot:
            return "Spot"
        case .multi:
            return "Multi · \(video.placeIds.count) places"
        case .route:
            return "Route · \(video.placeIds.count) places"
        case .region:
            let name = video.regionId.flatMap { store.place($0)?.name } ?? "Region"
            return "Region · \(name)"
        }
    }

    static func format(duration seconds: Int) -> String {
        let h = seconds / 3600
        let m = (seconds % 3600) / 60
        let s = seconds % 60
        return h > 0 ? String(format: "%d:%02d:%02d", h, m, s) : String(format: "%d:%02d", m, s)
    }
}

/// Small wrapping row of place-name labels.
private struct FlowLabels: View {
    let names: [String]

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 4) { labels }
            // Fall back to scrolling when the labels don't fit on one line.
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 4) { labels }
            }
        }
    }

    private var labels: some View {
        ForEach(names, id: \.self) { name in
            Text(name)
                .font(.caption2)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(.quaternary, in: Capsule())
                .fixedSize()
        }
    }
}
