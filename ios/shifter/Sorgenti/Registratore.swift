// Shifter - registrazione nativa: continua a iPhone bloccato (background mode «audio»).
import AVFoundation

@MainActor final class Registratore: NSObject, ObservableObject {
    enum Stato { case fermo, registra, pausa, interrotta }

    // Fuori dalla copia di sicurezza su iCloud: è la voce di un reparto.
    static let file: URL = {
        let dir = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir.appendingPathComponent("registrazione.wav")
    }()

    @Published private(set) var stato = Stato.fermo
    @Published private(set) var interruzioni = 0
    @Published private(set) var daElaborare = FileManager.default.fileExists(atPath: Registratore.file.path)
    private var rec: AVAudioRecorder?

    var secondi: TimeInterval { rec?.currentTime ?? 0 }
    // quanto forte sente il microfono, da 0 a 1
    var livello: Double {
        rec?.updateMeters()
        return max(0, min(1, (Double(rec?.averagePower(forChannel: 0) ?? -60) + 50) / 40))
    }
    var titolo: String { UserDefaults.standard.string(forKey: "titolo") ?? "Consegne" }

    override init() {
        super.init()
        Self.ripara()
        NotificationCenter.default.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: .main) { [weak self] n in
            let inizio = n.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt == AVAudioSession.InterruptionType.began.rawValue
            Task { @MainActor in self?.interruzione(inizio) }
        }
    }

    // App chiusa a metà registrazione: nell'intestazione WAV mancano le lunghezze e l'audio risulterebbe vuoto. Si riscrivono.
    private static func ripara() {
        guard let h = try? FileHandle(forUpdating: file) else { return }
        defer { try? h.close() }
        guard let testa = try? h.read(upToCount: 8192), let d = testa.range(of: Data("data".utf8)), testa.count >= d.upperBound + 4,
              testa[d.upperBound..<d.upperBound + 4].allSatisfy({ $0 == 0 }), let fine = try? h.seekToEnd() else { return }
        let inizio = UInt64(d.upperBound + 4)
        guard fine > inizio else { return }
        for (valore, dove) in [(fine - 8, UInt64(4)), (fine - inizio, inizio - 4)] {
            var v = UInt32(truncatingIfNeeded: valore).littleEndian
            try? h.seek(toOffset: dove)
            try? h.write(contentsOf: Data(bytes: &v, count: 4))
        }
    }

    func inizia() async -> Bool {
        guard await AVAudioApplication.requestRecordPermission() else { return false }
        do {
            try AVAudioSession.sharedInstance().setCategory(.record, mode: .default)
            try AVAudioSession.sharedInstance().setActive(true)
            // 16 kHz mono, come vuole il riconoscimento vocale dell'app web
            let r = try AVAudioRecorder(url: Self.file, settings: [
                AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 16000, AVNumberOfChannelsKey: 1,
                AVLinearPCMBitDepthKey: 16, AVLinearPCMIsFloatKey: false, AVLinearPCMIsBigEndianKey: false,
            ])
            r.isMeteringEnabled = true
            guard r.record() else { return false }
            var escluso = URLResourceValues(); escluso.isExcludedFromBackup = true
            var f = Self.file; try? f.setResourceValues(escluso)
            let h = Calendar.current.component(.hour, from: .now)
            UserDefaults.standard.set("Consegne " + (h < 11 ? "del mattino" : h < 18 ? "del pomeriggio" : "della sera"), forKey: "titolo")
            rec = r; interruzioni = 0; stato = .registra; daElaborare = true
            return true
        } catch { return false }
    }

    func pausa() { rec?.pause(); stato = .pausa }

    func riprendi() {
        try? AVAudioSession.sharedInstance().setActive(true)
        if rec?.record() == true { stato = .registra }
    }

    // Telefonata, sveglia, Siri: il sistema ferma il microfono; alla fine si riparte da soli.
    private func interruzione(_ inizio: Bool) {
        if inizio, stato == .registra { stato = .interrotta; interruzioni += 1 }
        else if !inizio, stato == .interrotta { riprendi() }
    }

    func fine() {
        rec?.stop(); rec = nil; stato = .fermo
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        // l'interruzione resta scritta nel titolo delle note, perché chi legge controlli che non manchi nulla
        if interruzioni > 0 { UserDefaults.standard.set(titolo + " · ascolto interrotto " + (interruzioni == 1 ? "1 volta" : "\(interruzioni) volte"), forKey: "titolo") }
    }

    // Le note sono pronte e la pagina tiene la sua copia dell'audio insieme alle consegne: questo file non serve più.
    func scarta() {
        try? FileManager.default.removeItem(at: Self.file)
        daElaborare = false
    }
}
