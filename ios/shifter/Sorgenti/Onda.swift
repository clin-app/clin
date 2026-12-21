// Shifter - onda in caratteri: un gradiente che si muove mentre l'app ascolta. Stessa formula dell'app web (logica.js, onda).
import SwiftUI

struct Onda: View {
    var forza: () -> Double = { 0.75 }      // da 0 a 1: la voce che arriva al microfono
    var ferma = false
    @Environment(\.accessibilityReduceMotion) private var calmo
    private static let scala = Array(" ..::-=+*#")

    var body: some View {
        // in sovrapposizione a uno spazio vuoto: i caratteri non allargano mai la schermata
        Color.clear.overlay {
            TimelineView(.animation(minimumInterval: 1 / 15, paused: ferma || calmo)) { t in
                Text(Self.quadro(t.date.timeIntervalSinceReferenceDate, forza()))
                    .font(.system(size: 13, design: .monospaced)).lineSpacing(2)
                    .foregroundStyle(.primary.opacity(0.62))
                    .fixedSize()
            }
        }
        .clipped()
        // sfuma ai bordi: niente riquadro
        .mask(EllipticalGradient(colors: [.black, .black.opacity(0.7), .clear], center: .center, startRadiusFraction: 0.05, endRadiusFraction: 0.5))
        .accessibilityHidden(true)
    }

    // tre onde lente che si incrociano; la forza le fa salire verso i caratteri più pieni
    static func quadro(_ t: Double, _ forza: Double) -> String {
        var s = ""
        for y in 0..<16 {
            for x in 0..<52 {
                let a = sin(Double(x) * 0.17 + t * 0.9) + sin(Double(y) * 0.45 - t * 0.6) + sin(Double(x + 2 * y) * 0.09 + t * 0.35)
                let v = (a / 6 + 0.5) * (0.3 + 0.7 * forza)
                s.append(scala[min(scala.count - 1, max(0, Int(v * Double(scala.count))))])
            }
            s.append("\n")
        }
        return s
    }
}
