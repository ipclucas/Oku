import SwiftUI

@main
struct OkuApp: App {
    @State private var store: CatalogStore?
    @State private var loadError: String?

    init() {
        do {
            _store = State(initialValue: CatalogStore(catalog: try CatalogStore.loadBundled()))
        } catch {
            _loadError = State(initialValue: error.localizedDescription)
        }
    }

    var body: some Scene {
        WindowGroup {
            if let store {
                ContentView().environment(store)
            } else {
                ContentUnavailableView("Catalog failed to load", systemImage: "exclamationmark.triangle",
                                       description: Text(loadError ?? "Unknown error"))
            }
        }
    }
}
