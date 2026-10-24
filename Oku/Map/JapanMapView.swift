import SwiftUI
import MapKit

/// One pin on the map. Built by the caller from CatalogStore so the map knows nothing about the catalog.
struct MapPin: Equatable {
    var placeId: String
    var name: String
    var coordinate: CLLocationCoordinate2D
    var isRegional: Bool

    static func == (a: MapPin, b: MapPin) -> Bool {
        a.placeId == b.placeId && a.name == b.name && a.isRegional == b.isRegional
            && a.coordinate.latitude == b.coordinate.latitude
            && a.coordinate.longitude == b.coordinate.longitude
    }
}

/// Extent of a multi-place video, drawn while its place is selected.
struct VideoExtent: Equatable {
    enum Style { case route, multi, region }
    var videoId: String
    var style: Style
    var coordinates: [CLLocationCoordinate2D]   // route/multi: places in order; region: anchor first, then members

    static func == (a: VideoExtent, b: VideoExtent) -> Bool {
        a.videoId == b.videoId && a.style == b.style && a.coordinates.count == b.coordinates.count
    }
}

/// MKMapView wrapper. SwiftUI `Map` can't cluster, which several hundred pins need (DECISIONS.md).
struct JapanMapView: UIViewRepresentable {
    var pins: [MapPin]
    var extents: [VideoExtent]
    var onSelectPlace: (String) -> Void

    static let japanRegion = MKCoordinateRegion(
        center: .init(latitude: 36.5, longitude: 137.5),
        span: .init(latitudeDelta: 17, longitudeDelta: 19))

    func makeCoordinator() -> Coordinator { Coordinator(onSelectPlace: onSelectPlace) }

    func makeUIView(context: Context) -> MKMapView {
        let map = MKMapView()
        let config = MKStandardMapConfiguration(emphasisStyle: .muted)
        config.pointOfInterestFilter = .excludingAll
        map.preferredConfiguration = config
        map.delegate = context.coordinator
        map.showsCompass = true
        map.register(PlaceDotView.self, forAnnotationViewWithReuseIdentifier: PlaceDotView.reuseID)
        map.register(MKMarkerAnnotationView.self,
                     forAnnotationViewWithReuseIdentifier: MKMapViewDefaultClusterAnnotationViewReuseIdentifier)
        map.setRegion(Self.japanRegion, animated: false)
        return map
    }

    func updateUIView(_ map: MKMapView, context: Context) {
        context.coordinator.onSelectPlace = onSelectPlace
        context.coordinator.sync(pins: pins, on: map)
        context.coordinator.sync(extents: extents, on: map)
    }

    // MARK: - Coordinator

    final class Coordinator: NSObject, MKMapViewDelegate {
        var onSelectPlace: (String) -> Void
        private var annotations: [String: PlaceAnnotation] = [:]
        private var lastPins: [MapPin] = []
        private var lastExtents: [VideoExtent] = []
        private var extentOverlays: [MKOverlay] = []

        init(onSelectPlace: @escaping (String) -> Void) { self.onSelectPlace = onSelectPlace }

        /// Diff by placeId so SwiftUI updates don't churn hundreds of annotations.
        func sync(pins: [MapPin], on map: MKMapView) {
            guard pins != lastPins else { return }
            lastPins = pins

            let wanted = Dictionary(pins.map { ($0.placeId, $0) }, uniquingKeysWith: { a, _ in a })
            let stale = annotations.keys.filter { wanted[$0] == nil }
            map.removeAnnotations(stale.compactMap { annotations.removeValue(forKey: $0) })

            var added: [PlaceAnnotation] = []
            for pin in pins {
                if let existing = annotations[pin.placeId] {
                    if existing.pin != pin {
                        // isRegional changes the view class config, so re-add rather than mutate.
                        map.removeAnnotation(existing)
                        let fresh = PlaceAnnotation(pin)
                        annotations[pin.placeId] = fresh
                        added.append(fresh)
                    }
                } else {
                    let fresh = PlaceAnnotation(pin)
                    annotations[pin.placeId] = fresh
                    added.append(fresh)
                }
            }
            map.addAnnotations(added)
        }

        func sync(extents: [VideoExtent], on map: MKMapView) {
            guard extents != lastExtents else { return }
            lastExtents = extents
            map.removeOverlays(extentOverlays)
            extentOverlays = extents.compactMap { Self.overlay(for: $0) }
            map.addOverlays(extentOverlays, level: .aboveRoads)
        }

        private static func overlay(for extent: VideoExtent) -> MKOverlay? {
            switch extent.style {
            case .route, .multi:
                guard extent.coordinates.count >= 2 else { return nil }
                let line = ExtentPolyline(coordinates: extent.coordinates, count: extent.coordinates.count)
                line.style = extent.style
                return line
            case .region:
                guard let anchor = extent.coordinates.first else { return nil }
                let center = CLLocation(latitude: anchor.latitude, longitude: anchor.longitude)
                let farthest = extent.coordinates.dropFirst()
                    .map { center.distance(from: CLLocation(latitude: $0.latitude, longitude: $0.longitude)) }
                    .max() ?? 0
                return MKCircle(center: anchor, radius: max(25_000, farthest + 10_000))
            }
        }

        // MARK: MKMapViewDelegate

        func mapView(_ map: MKMapView, viewFor annotation: MKAnnotation) -> MKAnnotationView? {
            switch annotation {
            case let place as PlaceAnnotation:
                let view = map.dequeueReusableAnnotationView(withIdentifier: PlaceDotView.reuseID, for: place)
                (view as? PlaceDotView)?.configure(with: place.pin)
                return view
            case let cluster as MKClusterAnnotation:
                let view = map.dequeueReusableAnnotationView(
                    withIdentifier: MKMapViewDefaultClusterAnnotationViewReuseIdentifier, for: cluster)
                if let marker = view as? MKMarkerAnnotationView {
                    marker.markerTintColor = .systemIndigo
                    marker.glyphText = "\(cluster.memberAnnotations.count)"
                    marker.titleVisibility = .hidden
                    marker.subtitleVisibility = .hidden
                    // Colliding clusters would otherwise hide each other (and their members) silently.
                    marker.displayPriority = .required
                }
                return view
            default:
                return nil
            }
        }

        func mapView(_ map: MKMapView, didSelect annotation: MKAnnotation) {
            map.deselectAnnotation(annotation, animated: false)
            if let cluster = annotation as? MKClusterAnnotation {
                // showAnnotations hugs the screen edges; leave room for the pins and the sheet.
                let rect = cluster.memberAnnotations.reduce(MKMapRect.null) {
                    $0.union(MKMapRect(origin: MKMapPoint($1.coordinate), size: .init(width: 1, height: 1)))
                }
                map.setVisibleMapRect(rect, edgePadding: .init(top: 120, left: 60, bottom: 160, right: 60),
                                      animated: true)
            } else if let place = annotation as? PlaceAnnotation {
                onSelectPlace(place.pin.placeId)
            }
        }

        func mapView(_ map: MKMapView, rendererFor overlay: MKOverlay) -> MKOverlayRenderer {
            switch overlay {
            case let line as ExtentPolyline:
                let r = MKPolylineRenderer(polyline: line)
                r.strokeColor = UIColor.systemOrange.withAlphaComponent(0.85)
                r.lineWidth = 3
                r.lineCap = .round
                if line.style == .multi { r.lineDashPattern = [2, 6] }
                return r
            case let circle as MKCircle:
                let r = MKCircleRenderer(circle: circle)
                r.fillColor = UIColor.systemPurple.withAlphaComponent(0.10)
                r.strokeColor = UIColor.systemPurple.withAlphaComponent(0.6)
                r.lineWidth = 1.5
                r.lineDashPattern = [6, 4]
                return r
            default:
                return MKOverlayRenderer(overlay: overlay)
            }
        }
    }
}

// MARK: - Annotations

final class PlaceAnnotation: NSObject, MKAnnotation {
    let pin: MapPin
    var coordinate: CLLocationCoordinate2D { pin.coordinate }
    var title: String? { pin.name }

    init(_ pin: MapPin) { self.pin = pin }
}

final class ExtentPolyline: MKPolyline {
    var style: VideoExtent.Style = .route
}

/// Small dot for a place; a larger hollow ring for regional places (prefecture / named region).
/// Phase 3 will colour by rating and add a status glyph.
final class PlaceDotView: MKAnnotationView {
    static let reuseID = "PlaceDot"
    private static var imageCache: [Bool: UIImage] = [:]

    override init(annotation: MKAnnotation?, reuseIdentifier: String?) {
        super.init(annotation: annotation, reuseIdentifier: reuseIdentifier)
        clusteringIdentifier = "place"
        collisionMode = .circle
        canShowCallout = false
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    func configure(with pin: MapPin) {
        image = Self.image(regional: pin.isRegional)
        // One cluster group for everything: with separate groups, MapKit hides whichever
        // marker loses a collision with the other group's cluster instead of merging them.
        displayPriority = .defaultHigh
    }

    private static func image(regional: Bool) -> UIImage {
        if let cached = imageCache[regional] { return cached }
        // The canvas is the collision/tap frame; keep it near the cluster marker's size so
        // clustering kicks in before cluster markers can overlap each other.
        let canvas: CGFloat = 30
        let size: CGFloat = regional ? 26 : 16
        let img = UIGraphicsImageRenderer(size: .init(width: canvas, height: canvas)).image { ctx in
            let rect = CGRect(x: (canvas - size) / 2, y: (canvas - size) / 2, width: size, height: size)
            let cg = ctx.cgContext
            if regional {
                cg.setFillColor(UIColor.systemPurple.withAlphaComponent(0.18).cgColor)
                cg.fillEllipse(in: rect.insetBy(dx: 2, dy: 2))
                cg.setStrokeColor(UIColor.systemPurple.cgColor)
                cg.setLineWidth(3)
                cg.strokeEllipse(in: rect.insetBy(dx: 2, dy: 2))
            } else {
                cg.setFillColor(UIColor.white.cgColor)
                cg.fillEllipse(in: rect)
                cg.setFillColor(UIColor.systemRed.cgColor)
                cg.fillEllipse(in: rect.insetBy(dx: 2.5, dy: 2.5))
            }
        }
        imageCache[regional] = img
        return img
    }
}
