// Shifter - la pagina: l'app web di docs/consegne servita dal bundle, senza rete propria.
import SwiftUI
import UniformTypeIdentifiers
import WebKit

final class Pagina: NSObject, ObservableObject, WKURLSchemeHandler, WKScriptMessageHandler, WKUIDelegate, WKNavigationDelegate {
    private(set) var web: WKWebView!
    var suRegistra: () -> Void = {}
    var suNote: () -> Void = {}
    private var importa = false       // la registrazione nativa è in elaborazione nella pagina
    private let radice = Bundle.main.resourceURL!.appendingPathComponent("consegne")

    override init() {
        super.init()
        let c = WKWebViewConfiguration()
        // Schema proprio: moduli, worker e archivio funzionano come su un sito, cosa che file:// non permette.
        c.setURLSchemeHandler(self, forURLScheme: "shifter")
        c.userContentController.add(self, name: "shifter")
        // L'invito «Aggiungi alla schermata Home» qui non serve.
        c.userContentController.addUserScript(WKUserScript(source: "Object.defineProperty(navigator, 'standalone', { get: () => true });", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        // Il pulsante «Registra» avvia la registrazione nativa; il cambio di schermata dice quando le note sono pronte.
        c.userContentController.addUserScript(WKUserScript(source: """
            document.addEventListener("click", (e) => {
              const b = e.target.closest("#registra");
              if (b && !b.disabled) { e.preventDefault(); e.stopImmediatePropagation(); webkit.messageHandlers.shifter.postMessage("registra"); }
            }, true);
            new MutationObserver(() => webkit.messageHandlers.shifter.postMessage(["casa", "ascolto", "lavoro", "report"].find((s) => !document.getElementById(s).hidden) || ""))
              .observe(document.querySelector("main"), { attributes: true, attributeFilter: ["hidden"], subtree: true });
            """, injectionTime: .atDocumentEnd, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: c)
        web.uiDelegate = self
        web.navigationDelegate = self
        web.load(URLRequest(url: URL(string: "shifter://app/index.html")!))
    }

    // Consegna la registrazione alla pagina per la stessa via di «Usa una registrazione».
    @MainActor func consegna(titolo: String) async {
        let partita = try? await web.callAsyncJavaScript("""
            const r = await fetch("registrazione.wav");
            if (!r.ok) return false;
            const dt = new DataTransfer();
            dt.items.add(new File([await r.blob()], titolo + ".wav", { type: "audio/wav" }));
            const campo = document.getElementById("file");
            campo.files = dt.files;
            campo.dispatchEvent(new Event("change"));
            for (let i = 0; i < 40 && document.getElementById("lavoro").hidden; i++) await new Promise((ok) => setTimeout(ok, 50));
            return !document.getElementById("lavoro").hidden;
            """, arguments: ["titolo": titolo], contentWorld: .page)
        importa = partita as? Bool == true
    }

    func userContentController(_ u: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let testo = m.body as? String else { return }
        if testo == "registra" { suRegistra() }
        // Il file nativo si toglie solo quando le note sono sullo schermo: a quel punto la pagina ha già salvato
        // l'audio con le consegne. Se l'elaborazione fallisce resta, e l'app lo ripropone.
        else if importa, testo == "report" { importa = false; suNote() }
        else if importa, testo == "casa" { importa = false }
    }

    // MARK: file dell'app web
    func webView(_ w: WKWebView, start t: WKURLSchemeTask) {
        let url = t.request.url!
        let percorso = url.path.isEmpty || url.path == "/" ? "/index.html" : url.path
        let file = percorso == "/registrazione.wav" ? Registratore.file : radice.appendingPathComponent(percorso).standardizedFileURL
        guard percorso == "/registrazione.wav" || file.path.hasPrefix(radice.standardizedFileURL.path + "/"),
              let dati = try? Data(contentsOf: file, options: .mappedIfSafe) else {
            t.didReceive(HTTPURLResponse(url: url, statusCode: 404, httpVersion: "HTTP/1.1", headerFields: nil)!)
            return t.didFinish()
        }
        let tipi = ["js": "text/javascript", "mjs": "text/javascript", "wasm": "application/wasm", "webmanifest": "application/manifest+json"]
        let tipo = tipi[file.pathExtension] ?? UTType(filenameExtension: file.pathExtension)?.preferredMIMEType ?? "application/octet-stream"
        t.didReceive(HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1", headerFields: ["Content-Type": tipo, "Content-Length": "\(dati.count)", "Cache-Control": "no-store"])!)
        t.didReceive(dati)
        t.didFinish()
    }
    func webView(_ w: WKWebView, stop t: WKURLSchemeTask) {}

    // La pagina non porta da nessun'altra parte.
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction) async -> WKNavigationActionPolicy {
        a.request.url?.scheme == "shifter" ? .allow : .cancel
    }

    // confirm() della pagina («Eliminare queste consegne?»): senza questo risponderebbe sempre no.
    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = UIAlertController(title: nil, message: m, preferredStyle: .alert)
        a.addAction(UIAlertAction(title: "Annulla", style: .cancel) { _ in completionHandler(false) })
        a.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler(true) })
        guard let c = w.window?.rootViewController else { return completionHandler(false) }
        c.present(a, animated: true)
    }
}

struct VistaPagina: UIViewRepresentable {
    let web: WKWebView
    func makeUIView(context: Context) -> WKWebView { web }
    func updateUIView(_ v: WKWebView, context: Context) {}
}
