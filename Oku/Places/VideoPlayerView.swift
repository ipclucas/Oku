import SwiftUI
import WebKit

/// Plays a video in-app via the YouTube IFrame Player API, falling back to "Open in YouTube"
/// when the video is not embeddable or the player reports an error.
struct VideoPlayerView: View {
    let video: Video
    var channelTitle: String? = nil

    @Environment(\.openURL) private var openURL
    @State private var embedFailed = false

    private var showFallback: Bool { !video.embeddable || embedFailed }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            player
                .aspectRatio(16.0 / 9.0, contentMode: .fit)
                .frame(maxWidth: .infinity)
                .background(.black)

            VStack(alignment: .leading, spacing: 4) {
                Text(video.displayTitle).font(.headline)
                if let original = video.originalTitleIfTranslated {
                    Text(original).font(.subheadline).foregroundStyle(.secondary)
                }
                if let channelTitle {
                    Text(channelTitle).font(.subheadline).foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal)

            Spacer(minLength: 0)
        }
        .navigationTitle("Video")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button {
                    openURL(video.watchURL)
                } label: {
                    Label("Open in YouTube", systemImage: "arrow.up.right.square")
                }
            }
        }
    }

    @ViewBuilder
    private var player: some View {
        if showFallback {
            fallback
        } else {
            YouTubePlayerWebView(videoId: video.id) { _ in
                embedFailed = true
            }
        }
    }

    private var fallback: some View {
        ZStack {
            AsyncImage(url: video.thumbnailURL) { phase in
                if case .success(let image) = phase {
                    image.resizable().scaledToFill()
                } else {
                    Color.black
                }
            }
            .overlay(.black.opacity(0.45))

            VStack(spacing: 8) {
                Button {
                    openURL(video.watchURL)
                } label: {
                    Label("Open in YouTube", systemImage: "play.rectangle.fill")
                        .font(.headline)
                }
                .buttonStyle(.borderedProminent)

                Text(video.embeddable ? "This video can't be played here." : "The owner doesn't allow embedding.")
                    .font(.caption)
                    .foregroundStyle(.white.opacity(0.85))
            }
        }
        .clipped()
    }
}

/// WKWebView hosting the YouTube IFrame Player. `onError` receives the YouTube error code
/// (or -1 if the player API itself failed to load).
private struct YouTubePlayerWebView: UIViewRepresentable {
    let videoId: String
    let onError: (Int) -> Void

    /// YouTube rejects embeds with no referrer (error 152/153), so load with a real https origin.
    static let origin = "https://com.lucas.Oku"
    static let handlerName = "yt"

    func makeCoordinator() -> Coordinator { Coordinator(onError: onError) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.allowsInlineMediaPlayback = true
        config.mediaTypesRequiringUserActionForPlayback = []
        config.userContentController.add(context.coordinator, name: Self.handlerName)

        let webView = WKWebView(frame: .zero, configuration: config)
        webView.isOpaque = false
        webView.backgroundColor = .black
        webView.scrollView.isScrollEnabled = false
        webView.scrollView.backgroundColor = .black
        webView.loadHTMLString(Self.html(videoId: videoId), baseURL: URL(string: Self.origin))
        context.coordinator.loadedVideoId = videoId
        return webView
    }

    func updateUIView(_ webView: WKWebView, context: Context) {
        context.coordinator.onError = onError
        if context.coordinator.loadedVideoId != videoId {
            context.coordinator.loadedVideoId = videoId
            webView.loadHTMLString(Self.html(videoId: videoId), baseURL: URL(string: Self.origin))
        }
    }

    static func dismantleUIView(_ webView: WKWebView, coordinator: Coordinator) {
        webView.configuration.userContentController.removeScriptMessageHandler(forName: handlerName)
        webView.stopLoading()
    }

    final class Coordinator: NSObject, WKScriptMessageHandler {
        var onError: (Int) -> Void
        var loadedVideoId: String?

        init(onError: @escaping (Int) -> Void) { self.onError = onError }

        func userContentController(_ userContentController: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard let body = message.body as? [String: Any],
                  body["type"] as? String == "error" else { return }
            let code = (body["code"] as? Int) ?? -1
            onError(code)
        }
    }

    static func html(videoId: String) -> String {
        // Video IDs are [A-Za-z0-9_-]; strip anything else before interpolating into JS.
        let safeId = videoId.filter { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "_" || $0 == "-") }
        return """
        <!doctype html>
        <html>
        <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
        <meta name="referrer" content="strict-origin-when-cross-origin">
        <style>
          html, body { margin: 0; padding: 0; height: 100%; background: #000; overflow: hidden; }
          #player { position: absolute; inset: 0; width: 100%; height: 100%; }
        </style>
        </head>
        <body>
        <div id="player"></div>
        <script>
          function post(msg) { window.webkit.messageHandlers.\(handlerName).postMessage(msg); }
          var tag = document.createElement('script');
          tag.src = 'https://www.youtube.com/iframe_api';
          tag.onerror = function () { post({ type: 'error', code: -1 }); };
          document.head.appendChild(tag);
          function onYouTubeIframeAPIReady() {
            new YT.Player('player', {
              videoId: '\(safeId)',
              width: '100%',
              height: '100%',
              playerVars: { playsinline: 1, rel: 0, origin: '\(origin)' },
              events: {
                onError: function (e) { post({ type: 'error', code: e.data }); }
              }
            });
          }
        </script>
        </body>
        </html>
        """
    }
}
