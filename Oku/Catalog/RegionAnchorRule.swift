import Foundation
import CoreLocation

/// How a region video's pin position is chosen. See DECISIONS.md ("Region pin position").
nonisolated enum RegionAnchorRule: String, CaseIterable, Sendable {
    case medoid, centroid, first, regionPlace

    /// Precedence: explicit override, then (if fewer than 2 members) the region place itself,
    /// then the selected rule.
    static func anchor(
        rule: RegionAnchorRule,
        override: CLLocationCoordinate2D?,
        members: [CLLocationCoordinate2D],
        regionCoordinate: CLLocationCoordinate2D
    ) -> CLLocationCoordinate2D {
        if let override { return override }
        guard members.count >= 2 else { return regionCoordinate }

        switch rule {
        case .medoid:
            var best = members[0]
            var bestSum = Double.infinity
            for (i, candidate) in members.enumerated() {
                var sum = 0.0
                for (j, other) in members.enumerated() where i != j {
                    sum += Geo.haversineMeters(candidate, other)
                }
                // Strict `<` keeps the earliest member on ties.
                if sum < bestSum {
                    bestSum = sum
                    best = candidate
                }
            }
            return best
        case .centroid:
            let n = Double(members.count)
            let lat = members.reduce(0) { $0 + $1.latitude } / n
            let lon = members.reduce(0) { $0 + $1.longitude } / n
            return CLLocationCoordinate2D(latitude: lat, longitude: lon)
        case .first:
            return members[0]
        case .regionPlace:
            return regionCoordinate
        }
    }
}
