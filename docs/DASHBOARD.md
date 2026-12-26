# DivyaNetra V2 Dashboard

## Start
    ./setup/dashboard_setup.sh            # first time only
    ./setup/launcher/create_dashboard_launcher.sh
Then open "DivyaNetra Dashboard". Errors go to data/dashboard/launcher.log.

## Demo
1. Start camera, then Face tracking.
2. Register a person who has consented.
3. Turn on Recognition and check the ARRIVED entry.
4. Show an unregistered volunteer: REVIEW entry.
5. Turn on Object detection.
6. Export attendance.

## Design
- Python dashboard: camera feed, face detection (YuNet), recognition (SFace),
  object detection (YOLOX-S), registration, attendance. ONNX on CPU.
- C++17 core: configuration, modes, logging, reports. The dashboard calls it
  for the smoke check. Vision inference is not in the C++ core yet.

## Data and privacy
- Face embeddings and visits: data/dashboard/people.db (local, not encrypted,
  ignored by Git). No frames are saved.
- Delete removes a person from the database, not from exported CSV files.

## Limits
- No liveness check: a photo of a registered face can match.
- Time in view is not time spent working.
- Not built: fire/smoke, fight detection, sensors, Telegram alerts.

## Jetson (not tested yet)
Run ./setup/dashboard_setup.sh --check first and keep the output.
Inference is CPU only; TensorRT is future work.

## Body tracking
The "Body, head and hands" button draws a skeleton, head and hands. While a face
is hidden, the name stays on the head for up to 20 seconds. Posture (standing or
sitting) needs the knees in view. It is an estimate, not proof of anything.

## Tasks
Assigning a task creates a private GitHub repository and invites the student.
Needs GITHUB_TOKEN in .env (fine-grained: all repositories, Administration
read and write, Contents read-only). "Check" counts the student's commits.
Deleting a person removes the local task records, not the GitHub repositories.
