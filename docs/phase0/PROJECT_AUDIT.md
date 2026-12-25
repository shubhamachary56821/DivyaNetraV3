# Project Audit (2026-12-25)

## State
- Python code: configuration, event bus, SQLite event store, state manager,
  camera manager, mode controller, lifecycle manager, logger.
- 22/22 tests pass on the laptop (pyenv Python 3.10.11).
- Empty packages: alerts, identity, perception, sensors, ui, voice.
- No application entry point. No dependency file seen.

## Findings from reading the code (no failing tests written yet)
1. After a failed camera stop, logical mode is STANDBY, so standby() returns
   early and never retries the stop.
2. CUSTOM to CUSTOM with different cameras is ignored as "same mode".
3. Config severities (LOW, MEDIUM, HIGH) are rejected by EventStore, which
   accepts DEBUG, INFO, WARNING, ERROR, CRITICAL.
4. EventBus stores every event as severity INFO, source EventBus.
5. During camera reconnection, get_frame() still returns the last old frame.
6. A camera that ends in ERROR does not change the mode; nothing reacts.
7. Two SystemManager classes (core/ and system/). Tests use system/.
8. StateManager.activate_* changes mode without touching hardware.
9. camera_b uses device 2, which the laptop does not have.
10. CPU, RAM, thermal and auto-recovery settings exist but are not used
    by the code reviewed.

## Test gaps
No direct tests for CameraManager, EventStore, EventBus, ConfigManager
or StateManager.
