import XCTest
@testable import SquatCounterCore

final class ExerciseGestureTrackingTests: XCTestCase {
    private func feed(_ c: inout JointCycleCounter, _ angles: [Double], dt: Double = 0.2, conf: Double = 0.9, start: Double = 0) {
        for (i, a) in angles.enumerated() {
            _ = c.consume(timestamp: start + Double(i) * dt, angle: a, confidence: conf)
        }
    }
    func testPushUpElbowCycle() {
        var c = JointCycleCounter(kind: .pushUp)
        feed(&c, [165, 140, 95, 120, 160, 140, 95, 120, 160])
        XCTAssertEqual(c.repetitions, 2)
    }
    func testPullUpElbowCycle() {
        var c = JointCycleCounter(kind: .pullUp)
        feed(&c, [170, 120, 70, 110, 165])
        XCTAssertEqual(c.repetitions, 1)
    }
    func testDeadliftHipCycleAndPartialRejected() {
        var c = JointCycleCounter(kind: .deadlift)
        feed(&c, [170, 140, 105, 135, 165, 150, 130, 165]) // 2ª parcial: não desce ao limiar
        XCTAssertEqual(c.repetitions, 1)
    }
    func testOcclusionHoldResumesWithoutInventingRep() {
        var c = JointCycleCounter(kind: .pushUp)
        feed(&c, [165, 140, 95])                       // flexionado
        _ = c.consume(timestamp: 0.8, angle: 0, confidence: 0.1) // obstáculo 0,4s
        XCTAssertTrue(c.isOccluded)
        feed(&c, [120, 160], start: 1.2)
        XCTAssertEqual(c.repetitions, 1)
    }
    func testLongOcclusionResets() {
        var c = JointCycleCounter(kind: .pushUp)
        feed(&c, [165, 140, 95])
        _ = c.consume(timestamp: 4.0, angle: 0, confidence: 0.1)
        feed(&c, [120, 160], start: 4.2)
        XCTAssertEqual(c.repetitions, 0)
    }
    func testHandOpenStartsClosedStopsWithHold() {
        var g = HandGestureGate()
        func hand(_ t: Double, ext: Double, wristY: Double = 0.2) -> HandGestureEvent? {
            g.consume(.init(timestamp: t, wristY: wristY, shoulderY: 0.4,
                            fingerExtension: ext, confidence: 0.9))
        }
        XCTAssertNil(hand(0, ext: 0.9))
        XCTAssertNil(hand(0.3, ext: 0.9))
        XCTAssertEqual(hand(0.7, ext: 0.9), .startCounting)
        XCTAssertNil(hand(1.0, ext: 0.9))               // já contando: ignora
        XCTAssertNil(hand(1.2, ext: 0.1))
        XCTAssertEqual(hand(1.9, ext: 0.1), .stopCounting)
    }
    func testHandNotRaisedOrBriefDoesNotTrigger() {
        var g = HandGestureGate()
        XCTAssertNil(g.consume(.init(timestamp: 0, wristY: 0.5, shoulderY: 0.4,
                                     fingerExtension: 0.9, confidence: 0.9)))
        XCTAssertNil(g.consume(.init(timestamp: 1, wristY: 0.2, shoulderY: 0.4,
                                     fingerExtension: 0.9, confidence: 0.9)))
        XCTAssertNil(g.consume(.init(timestamp: 1.2, wristY: 0.6, shoulderY: 0.4,
                                     fingerExtension: 0.9, confidence: 0.9)))
        XCTAssertFalse(g.isCounting)
    }
    func testTrackerRejectsOtherPersonAndReacquiresAthlete() {
        var tr = AthleteTracker()
        XCTAssertTrue(tr.consume(.init(timestamp: 0, centroidX: 0.5, centroidY: 0.5, confidence: 0.9)))
        XCTAssertTrue(tr.consume(.init(timestamp: 0.1, centroidX: 0.51, centroidY: 0.5, confidence: 0.9)))
        // Obstáculo/outra pessoa longe: rejeita, entra em oclusão sem trocar alvo.
        XCTAssertFalse(tr.consume(.init(timestamp: 0.2, centroidX: 0.05, centroidY: 0.9, confidence: 0.9)))
        XCTAssertTrue(tr.isOccluded)
        // Atleta reaparece perto da predição após 1s: reaquisição.
        XCTAssertTrue(tr.consume(.init(timestamp: 1.2, centroidX: 0.55, centroidY: 0.5, confidence: 0.9)))
        XCTAssertFalse(tr.isOccluded)
    }
    func testTrackerLosesAfterLongOcclusion() {
        var tr = AthleteTracker()
        _ = tr.consume(.init(timestamp: 0, centroidX: 0.5, centroidY: 0.5, confidence: 0.9))
        _ = tr.consume(.init(timestamp: 3.0, centroidX: 0, centroidY: 0, confidence: 0.1))
        XCTAssertFalse(tr.isTracking)
    }
}
