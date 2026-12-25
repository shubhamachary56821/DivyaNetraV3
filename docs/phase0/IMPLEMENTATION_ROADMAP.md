# Implementation Roadmap

## Proposed architecture
C++17 core, ported module by module. Python code stays untouched as the
behaviour reference until the C++ tests cover the same cases.

| Python now                  | C++17 target                  |
|-----------------------------|-------------------------------|
| core/config_manager.py      | config (nlohmann/json)        |
| system/logger.py            | logger with rotation          |
| core/event_bus.py           | event manager                 |
| core/event_store.py         | SQLite database manager       |
| core/state_manager.py and   | one application and mode      |
| system/mode_controller.py   | controller                    |
| cameras/camera_manager.py   | camera manager, bounded queue |

Hardware sits behind interfaces, with clearly labelled mocks.
CMake minimum 3.16. TensorRT is an optional build target for the Jetson.

## Phases (each ends with validation and approval)
1. Installer, detection, dry run, launcher
2. C++ foundation: config, logger, environment report, tests
3. Camera subsystem, with a laptop config using device 0
4. Inference interfaces and CPU backend
5. SQLite, events, sessions, sensors, workstation monitoring
6. Weekly reports and JSON export
7. GitHub and Telegram adapters (Firebase separate)
8. Optional voice
9. Jetson audit, build and validation

## Rules carried into the port
- Fix audit findings 1-6 and add a test for each.
- Manual activation; start in STANDBY.
- Get consent before enrolling or identifying any person.
- Never commit .env files, face data, snapshots, databases or logs.
