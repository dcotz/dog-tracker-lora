# Meshtastic dog tracker requirements

**Draft for review · 12 December 2026**

## Purpose

The handler needs to find a dog using a handheld Meshtastic node. The handheld should guide the handler to within 10 m of the dog. From there, the handler can use sound or light to pinpoint the dog. Urban performance takes priority. The system will also be used in small woods and hilly terrain.

## Required capabilities

| ID | Requirement | How to verify |
| --- | --- | --- |
| REQ-01 | The dog tracker and handheld shall communicate in both directions using Meshtastic. | Receive the tracker’s position on the handheld and send a locator command back to the tracker. |
| REQ-02 | The handheld shall show the dog’s reported location relative to the handler so the handler can approach the dog. | Start from an unfamiliar location and follow the handheld’s guidance. Measure the separation when the handler believes the dog is within 10 m. |
| REQ-03 | The tracker shall send repeated position updates during a search without requiring the handler to request each fix. | Move the tracker along a known route. Record when each fix was taken and when it appeared on the handheld. |
| REQ-04 | The handler shall be able to activate a buzzer or lights on the tracker from the handheld for the final search. | With the tracker out of direct view, activate each available cue and verify that the handler can locate the tracker. |
| REQ-05 | Tracking and locator controls shall work in urban areas, small woods and hills. | Run the search and locator tests in each environment. Report urban results separately, including streets where buildings obstruct the radio path. |

## Performance targets

These targets guide field testing. They have not yet been demonstrated.

| ID | Target | Measurement |
| --- | --- | --- |
| T-01 | Get the handler within **10 m** before relying on sound or light. | Measure actual handler-to-tracker separation independently of the handheld. Test both stationary and moving targets. |
| T-02 | Maintain useful two-way communication at distances up to **2 km**. | At increasing distances through 2 km, record received updates, longest gap and successful locator commands in each environment. |
| T-03 | Ideally provide **at least 24 hours** of collar operation per charge. The handler expects to switch it off between outings. | Start fully charged and record powered-on tracking time, movement, update intervals and locator use until tracking stops. Exclude time switched off. |

### Position freshness

Measure the age of the position shown to the handler, including time spent waiting for transmission and any missed updates. At 5 m/s, a dog can move 10 m in two seconds before accounting for positioning error. A two-second update interval alone therefore cannot establish that T-01 is met.

## Proposed acceptance checks for review

- Show the age of the last known position and clearly indicate when updates stop. Test by interrupting communication and then restoring it.
- Run the urban search first. Include a street corner, buildings between the handler and tracker, and a moving target that stops out of sight. Record whether the handler reaches the 10 m target before activating a cue.
- Record each trial separately. A successful open-field trial cannot establish urban performance.

## Open decisions

- Must the full 2 km range be achieved in built-up streets? What proportion of urban searches must succeed, and how long can updates be interrupted?
- What dog speeds should the 10 m target cover? Use moving trials to set the maximum acceptable position age.
- Are both buzzer and lights required, or is one sufficient? At what distance and under which noise and lighting conditions must each cue be detectable?
- What mix of active search, ordinary tracking and stationary time represents a full day of use?
