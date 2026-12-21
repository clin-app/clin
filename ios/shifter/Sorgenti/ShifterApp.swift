// Shifter per iOS - guscio minimo: l'app web così com'è, più la registrazione che continua a iPhone bloccato.
import SwiftUI

@main struct ShifterApp: App {
    var body: some Scene { WindowGroup { Contenuto() } }
}

struct Contenuto: View {
    @StateObject private var reg = Registratore()
    @StateObject private var pagina = Pagina()
    @Environment(\.scenePhase) private var fase
    @State private var chiedi = false
    @State private var negato = false

    var body: some View {
        VistaPagina(web: pagina.web)
            .ignoresSafeArea()
            .onAppear {
                pagina.suNote = { reg.scarta() }
                pagina.suRegistra = {
                    // una registrazione non ancora diventata note non si sovrascrive
                    if reg.daElaborare { chiedi = true } else { Task { negato = !(await reg.inizia()) } }
                }
                chiedi = reg.daElaborare
            }
            .onChange(of: fase) { if fase == .active, reg.stato == .interrotta { reg.riprendi() } }
            .fullScreenCover(isPresented: .constant(reg.stato != .fermo)) { ascolto }
            .confirmationDialog("C’è una registrazione non ancora elaborata.", isPresented: $chiedi, titleVisibility: .visible) {
                Button("Prepara le note") { consegna() }
                Button("Scarta la registrazione", role: .destructive) { reg.scarta() }
                Button("Non ora", role: .cancel) {}
            }
            .alert("Registrazione non avviata", isPresented: $negato) { Button("OK") {} } message: {
                Text("Serve il permesso di usare il microfono: Impostazioni, Shifter, Microfono.")
            }
    }

    private func consegna() { Task { await pagina.consegna(titolo: reg.titolo) } }

    private var ascolto: some View {
        VStack(spacing: 20) {
            Spacer()
            Text(reg.stato == .registra ? "In ascolto" : reg.stato == .pausa ? "In pausa" : "Interrotto")
                .font(.footnote.weight(.semibold)).textCase(.uppercase).foregroundStyle(.secondary)
            TimelineView(.periodic(from: .now, by: 0.5)) { _ in
                let s = Int(reg.secondi)
                Text(String(format: "%02d:%02d", s / 60, s % 60)).font(.system(size: 64, weight: .semibold)).monospacedDigit()
            }
            Onda(forza: { reg.livello }, ferma: reg.stato != .registra).frame(height: 190).opacity(reg.stato == .registra ? 1 : 0.35)
            Text(reg.stato == .interrotta ? "Un’altra app ha preso il microfono." : "Puoi bloccare l’iPhone: l’ascolto continua.")
                .font(.subheadline).foregroundStyle(.secondary)
            if reg.interruzioni > 0 {
                Text("Ascolto interrotto " + (reg.interruzioni == 1 ? "1 volta" : "\(reg.interruzioni) volte") + ": controllare che non manchi nulla.")
                    .font(.subheadline).multilineTextAlignment(.center)
            }
            Spacer()
            Button(reg.stato == .registra ? "Pausa" : "Riprendi") { reg.stato == .registra ? reg.pausa() : reg.riprendi() }
                .buttonStyle(.bordered).controlSize(.large)
            Button { reg.fine(); consegna() } label: { Text("Fine, prepara le note").frame(maxWidth: .infinity) }
                .buttonStyle(.borderedProminent).controlSize(.large)
                .tint(Color(red: 0.83, green: 0.94, blue: 0.42)).foregroundStyle(.black)      // lime di Clin, #d4f06b
        }
        .padding(24)
        .interactiveDismissDisabled()
    }
}
