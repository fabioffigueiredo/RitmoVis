import Foundation

public enum SquatPhase: Equatable, Sendable { case unknown, standing, descending, bottom, ascending, trackingLost }

public struct SquatSample: Sendable {
    public let timestamp: TimeInterval
    public let kneeAngle: Double
    public let confidence: Double
    public init(timestamp: TimeInterval, kneeAngle: Double, confidence: Double) {
        self.timestamp = timestamp; self.kneeAngle = kneeAngle; self.confidence = confidence
    }
}

public struct RepEvent: Identifiable, Equatable, Sendable, Codable {
    public let id: UUID
    public let timestamp: TimeInterval
    public let confidence: Double
    public init(timestamp: TimeInterval, confidence: Double) { self.id = UUID(); self.timestamp = timestamp; self.confidence = confidence }
}

/// Conta ciclos observados; não classifica qualidade, amplitude segura ou técnica.
public struct SquatCounter: Sendable {
    public private(set) var phase: SquatPhase = .unknown
    public private(set) var repetitions = 0
    public private(set) var events: [RepEvent] = []
    public var minimumConfidence = 0.55
    // Thresholds mantidos: dataset real CC0 sustenta 155/105.
    // Modelo de fase treinado em dados sintéticos não é embarcado sem validação M0.
    public var experimentalPhaseModelEnabled = false
    public var standingAngle = 155.0
    public var bottomAngle = 105.0
    public var minimumPhaseDuration: TimeInterval = 0.18
    public var occlusionTimeout: TimeInterval = 0.45
    private var phaseSince: TimeInterval = 0
    private var lastValidTimestamp: TimeInterval?
    private var bottomConfidence: Double = 0

    public init() {}

    public mutating func consume(_ sample: SquatSample) -> RepEvent? {
        if let last = lastValidTimestamp, sample.timestamp <= last { return nil }
        guard sample.confidence >= minimumConfidence else {
            if let last = lastValidTimestamp, sample.timestamp - last >= occlusionTimeout { transition(to: .trackingLost, at: sample.timestamp) }
            return nil
        }
        if let last = lastValidTimestamp, sample.timestamp - last >= occlusionTimeout {
            transition(to: .trackingLost, at: sample.timestamp)
        }
        lastValidTimestamp = sample.timestamp
        if phase == .trackingLost || phase == .unknown { transition(to: sample.kneeAngle >= standingAngle ? .standing : .unknown, at: sample.timestamp); return nil }
        guard sample.timestamp - phaseSince >= minimumPhaseDuration else { return nil }
        switch phase {
        case .standing where sample.kneeAngle < standingAngle - 8: transition(to: .descending, at: sample.timestamp)
        case .descending where sample.kneeAngle <= bottomAngle: bottomConfidence = sample.confidence; transition(to: .bottom, at: sample.timestamp)
        case .bottom where sample.kneeAngle > bottomAngle + 8: transition(to: .ascending, at: sample.timestamp)
        case .ascending where sample.kneeAngle >= standingAngle:
            transition(to: .standing, at: sample.timestamp)
            repetitions += 1
            let event = RepEvent(timestamp: sample.timestamp, confidence: min(sample.confidence, bottomConfidence))
            events.append(event); return event
        default: break
        }
        return nil
    }

    public mutating func reset() { self = SquatCounter() }
    private mutating func transition(to newPhase: SquatPhase, at timestamp: TimeInterval) { phase = newPhase; phaseSince = timestamp }
}

public struct WorkoutPlan: Sendable { public var targetRepetitions: Int; public var duration: TimeInterval; public init(targetRepetitions: Int = 12, duration: TimeInterval = 60) { self.targetRepetitions = targetRepetitions; self.duration = duration } }

public enum Exercise: String, CaseIterable, Identifiable, Sendable { case bodyweightSquat = "Agachamento livre"; public var id: String { rawValue } }

/// Contagem adaptativa em duas passagens para clipe importado (offline).
/// Thresholds absolutos 155/105 falham quando câmera/ângulo comprimem a
/// amplitude observada do joelho (ex.: frontal, VHM sintético máx. 138°).
/// Aqui os limiares derivam dos percentis do próprio clipe, com guardrails.
/// Validado offline: VHM test MAE 0 em sequências de 10; vídeos reais
/// Pexels MAE 0,4 vs 0,8 do absoluto. Não substitui validação M0 no box.
/// Live continua com SquatCounter absoluto.
public struct AdaptiveClipResult: Sendable {
    public let repetitions: Int
    public let events: [RepEvent]
    public let bottomAngle: Double
    public let standingAngle: Double
    public let countsBySample: [Int]
}

public enum AdaptiveClipCounter {
    public static func analyze(samples: [SquatSample], minimumConfidence: Double = 0.55) -> AdaptiveClipResult? {
        let valid = samples.filter { $0.confidence >= minimumConfidence }
        guard valid.count >= 20 else { return nil }
        // Suavização causal de 3 amostras, igual à avaliação offline.
        var smoothed: [Double] = []
        for i in valid.indices {
            let start = max(0, i - 2)
            let window = valid[start...i].map(\.kneeAngle)
            smoothed.append(window.reduce(0, +) / Double(window.count))
        }
        let sorted = smoothed.sorted()
        func percentile(_ p: Double) -> Double {
            let idx = min(sorted.count - 1, max(0, Int((p / 100 * Double(sorted.count - 1)).rounded())))
            return sorted[idx]
        }
        let lo = percentile(2), hi = percentile(90), range = hi - lo
        guard range >= 25 else { return nil }
        let bottom = min(112.0, lo + 0.30 * range)
        let standing = max(110.0, min(155.0, lo + 0.65 * range))
        guard standing - bottom >= 12 else { return nil }
        var state = SquatPhase.unknown
        var stateSince = valid[0].timestamp
        var bottomConfidence = 0.0
        var events: [RepEvent] = []
        var counts: [Int] = []
        for (i, sample) in valid.enumerated() {
            let angle = smoothed[i]
            if sample.timestamp - stateSince >= 0.15 {
                switch state {
                case .unknown where angle >= standing:
                    state = .standing; stateSince = sample.timestamp
                case .standing where angle <= bottom:
                    state = .bottom; stateSince = sample.timestamp; bottomConfidence = sample.confidence
                case .bottom where angle >= standing:
                    state = .standing; stateSince = sample.timestamp
                    events.append(RepEvent(timestamp: sample.timestamp,
                                           confidence: min(sample.confidence, bottomConfidence)))
                default: break
                }
            }
            counts.append(events.count)
        }
        return AdaptiveClipResult(repetitions: events.count, events: events,
                                  bottomAngle: bottom, standingAngle: standing,
                                  countsBySample: counts)
    }
}
