import Foundation

// Protótipo M1: outros exercícios, gesto de mão e tracking sob oclusão.
// Não classifica técnica/qualidade. Precisão só após M0 no box (50 reps,
// 2 anotadores, gate >=95%). Limiares abaixo são ponto de partida de
// datasets públicos (CC0/CC BY) e vídeos livres, ver training/RESULTS.md.

public enum ExerciseKind: String, CaseIterable, Sendable {
    case squat, pushUp, pullUp, lunge, deadlift, burpeeExperimental
    /// Ângulo articular principal e limiares alto (estendido) / baixo (flexionado).
    public var joint: String {
        switch self {
        case .squat, .lunge: return "joelho (quadril-joelho-tornozelo)"
        case .pushUp, .pullUp: return "cotovelo (ombro-cotovelo-punho)"
        case .deadlift: return "quadril (ombro-quadril-joelho)"
        case .burpeeExperimental: return "composto min(joelho, quadril), experimental"
        }
    }
    public var extendedAngle: Double {
        switch self {
        case .squat: return 155; case .lunge: return 150
        case .pushUp: return 155; case .pullUp: return 160
        case .deadlift: return 160; case .burpeeExperimental: return 155
        }
    }
    public var flexedAngle: Double {
        switch self {
        case .squat: return 105; case .lunge: return 100
        case .pushUp: return 100; case .pullUp: return 80
        case .deadlift: return 110; case .burpeeExperimental: return 100
        }
    }
}

/// Contador genérico de ciclo articular: estendido -> flexionado -> estendido.
/// Mesma máquina do agachamento, parametrizada por exercício.
public struct JointCycleCounter: Sendable {
    public let kind: ExerciseKind
    public private(set) var repetitions = 0
    public private(set) var events: [RepEvent] = []
    public var minimumConfidence = 0.55
    public var minimumPhaseDuration: TimeInterval = 0.18
    /// Hold sob oclusão: mantém estado sem contar nem resetar.
    public var occlusionHold: TimeInterval = 3.0
    private enum State { case unknown, extended, flexing, flexed, extending }
    private var state: State = .unknown
    private var stateSince: TimeInterval = 0
    private var lastValid: TimeInterval?
    private var flexedConfidence = 0.0
    public private(set) var isOccluded = false

    public init(kind: ExerciseKind) { self.kind = kind }

    public mutating func consume(timestamp: TimeInterval, angle: Double, confidence: Double) -> RepEvent? {
        if let last = lastValid, timestamp <= last { return nil }
        guard confidence >= minimumConfidence else {
            if let last = lastValid, timestamp - last > occlusionHold {
                state = .unknown; isOccluded = false; lastValid = nil
            } else if lastValid != nil { isOccluded = true }
            return nil
        }
        // Reaquisição após oclusão dentro do hold: retoma estado, sem inventar rep.
        isOccluded = false
        lastValid = timestamp
        guard timestamp - stateSince >= minimumPhaseDuration || state == .unknown else { return nil }
        let hi = kind.extendedAngle, lo = kind.flexedAngle
        switch state {
        case .unknown where angle >= hi: state = .extended; stateSince = timestamp
        case .extended where angle < hi - 8: state = .flexing; stateSince = timestamp
        case .flexing where angle <= lo: state = .flexed; stateSince = timestamp; flexedConfidence = confidence
        case .flexed where angle > lo + 8: state = .extending; stateSince = timestamp
        case .extending where angle >= hi:
            state = .extended; stateSince = timestamp; repetitions += 1
            let e = RepEvent(timestamp: timestamp, confidence: min(confidence, flexedConfidence))
            events.append(e); return e
        default: break
        }
        return nil
    }
    public mutating func reset() { self = JointCycleCounter(kind: kind) }
}

// MARK: - Gesto de mão
/// Amostra de mão. Coordenadas normalizadas, y cresce para baixo.
/// fingerExtension: 0 = punho fechado, 1 = dedos totalmente estendidos
/// (média ponta-base normalizada pelo tamanho da mão; fonte ideal:
/// MediaPipe Hands 21 landmarks; Pose 17-22 é aproximação grosseira).
public struct HandSample: Sendable {
    public let timestamp: TimeInterval
    public let wristY: Double
    public let shoulderY: Double
    public let fingerExtension: Double
    public let confidence: Double
    public let torsoLength: Double
    public init(timestamp: TimeInterval, wristY: Double, shoulderY: Double,
                fingerExtension: Double, confidence: Double, torsoLength: Double = 0.3) {
        self.timestamp = timestamp; self.wristY = wristY; self.shoulderY = shoulderY
        self.fingerExtension = fingerExtension; self.confidence = confidence
        self.torsoLength = torsoLength
    }
}

public enum HandGestureEvent: Equatable, Sendable { case startCounting, stopCounting }

/// Mão levantada + palma aberta (hold) inicia; mão levantada + fechada
/// (hold) encerra. Hold e histerese evitam disparo em movimento do exercício.
public struct HandGestureGate: Sendable {
    public private(set) var isCounting = false
    public var holdDuration: TimeInterval = 0.7
    public var raisedTorsoRatio = 0.35     // (ombro-punho)/torso; margem 0,25 deu stops espúrios
    public var openThreshold = 0.65
    public var closedThreshold = 0.35
    public var minimumConfidence = 0.5
    private var candidateSince: TimeInterval?
    private var candidateIsOpen: Bool?

    public init() {}

    public mutating func consume(_ s: HandSample) -> HandGestureEvent? {
        let raised = s.torsoLength > 0.05 && (s.shoulderY - s.wristY) / s.torsoLength >= raisedTorsoRatio
        guard raised, s.confidence >= minimumConfidence else {
            candidateSince = nil; candidateIsOpen = nil; return nil
        }
        let isOpen: Bool?
        if s.fingerExtension >= openThreshold { isOpen = true }
        else if s.fingerExtension <= closedThreshold { isOpen = false }
        else { isOpen = nil }
        guard let open = isOpen else { candidateSince = nil; candidateIsOpen = nil; return nil }
        // Só aceita transição útil: aberta quando parado, fechada quando contando.
        guard open != isCounting else { candidateSince = nil; candidateIsOpen = nil; return nil }
        if candidateIsOpen != open { candidateIsOpen = open; candidateSince = s.timestamp; return nil }
        guard let since = candidateSince, s.timestamp - since >= holdDuration else { return nil }
        candidateSince = nil; candidateIsOpen = nil
        isCounting = open
        return open ? .startCounting : .stopCounting
    }
    public mutating func reset() { self = HandGestureGate() }
}

// MARK: - Tracking do atleta sob oclusão
public struct AthleteObservation: Sendable {
    public let timestamp: TimeInterval
    public let centroidX: Double
    public let centroidY: Double
    public let confidence: Double
    public init(timestamp: TimeInterval, centroidX: Double, centroidY: Double, confidence: Double) {
        self.timestamp = timestamp; self.centroidX = centroidX
        self.centroidY = centroidY; self.confidence = confidence
    }
}

/// Mantém identidade do atleta: predição por velocidade, gate de distância
/// que cresce com o tempo de oclusão, hold sem trocar para outra pessoa.
/// Obstáculo passando na frente gera ausência, não troca de alvo.
public struct AthleteTracker: Sendable {
    public private(set) var isTracking = false
    public private(set) var isOccluded = false
    public private(set) var occludedSince: TimeInterval?
    public var maxOcclusion: TimeInterval = 3.0
    public var baseGate = 0.30               // ~1 tronco típico; gate 1 tronco aceita >=99% até 2s
    public var gateGrowthPerSecond = 0.12
    private var x = 0.0, y = 0.0, vx = 0.0, vy = 0.0
    private var lastTime: TimeInterval?

    public init() {}

    /// Retorna true se observação foi aceita como o mesmo atleta.
    public mutating func consume(_ o: AthleteObservation) -> Bool {
        guard o.confidence >= 0.4 else { return markOccluded(at: o.timestamp) }
        guard isTracking, let last = lastTime else {
            x = o.centroidX; y = o.centroidY; vx = 0; vy = 0
            lastTime = o.timestamp; isTracking = true; isOccluded = false
            occludedSince = nil; return true
        }
        let dt = max(0.001, o.timestamp - last)
        if dt > maxOcclusion { // perdeu de vez: reaquisição livre
            isTracking = false; isOccluded = false; occludedSince = nil
            return consume(o)
        }
        let px = x, py = y // sem predição CV: centroide inverte no ciclo, predição piorou p95
        let dist = hypot(o.centroidX - px, o.centroidY - py)
        let gate = baseGate + gateGrowthPerSecond * dt
        guard dist <= gate else { return markOccluded(at: o.timestamp) } // outra pessoa/obstáculo
        vx = 0.6 * vx + 0.4 * (o.centroidX - x) / dt
        vy = 0.6 * vy + 0.4 * (o.centroidY - y) / dt
        x = o.centroidX; y = o.centroidY; lastTime = o.timestamp
        isOccluded = false; occludedSince = nil
        return true
    }

    private mutating func markOccluded(at t: TimeInterval) -> Bool {
        if isTracking {
            if occludedSince == nil { occludedSince = lastTime ?? t }
            isOccluded = true
            if let since = occludedSince, t - since > maxOcclusion {
                isTracking = false; isOccluded = false; occludedSince = nil; lastTime = nil
            }
        }
        return false
    }
    public mutating func reset() { self = AthleteTracker() }
}
