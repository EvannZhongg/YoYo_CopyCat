# YoYo CopyCat

English | [简体中文](README_zh.md)

Turn a yo-yo practice video into a 3D replay you can rotate, slow down and compare frame by frame. Supports 1A–5A. Analysis and storage stay on your machine.

![Hajime Sakauchi demo (2A) in the workbench](docs/demo.gif)

## Features

- **3D replay from a single camera**: reconstructs the skeleton, hands, yo-yos, string routes, axle contacts and trajectories, then plays them as an interactive 3D scene.
- **Practice tools**: free rotation and zoom, preset views, mirror mode for opposite-handed practice, step breakdown, step looping, 0.25×–2× speed and frame stepping.
- **Original video comparison**: the source video overlay stays frame-synchronized with the 3D replay.
- **1A–5A**: dual-string 2A and 3A with wrist wraps and finger returns, 4A off-string, 5A counterweight, body wraps and axle calibration.
- **Agent workflow**: hand the bundled CLI and Skill to a local Agent; it observes, calibrates, validates and publishes the final replay to the workbench.
- **Runs locally**. The Windows x64 installer bundles the model, runtime, player and CLI. Your videos and replays stay on your computer.

## Getting started

Download the Windows x64 installer from [GitHub Releases](https://github.com/EvannZhongg/YoYo_CopyCat/releases/latest). Choose a writable folder and optionally create a desktop shortcut. Launch YoYo CopyCat from the Start menu or double-click `yoyo` in the installation folder. It picks a free local port and opens the workbench in your default browser. Launching it again opens the same workbench.

Closing the tab leaves the service running. Click the tray icon to reopen the workbench. Right-click to check for updates or quit. You can also quit with the power button in the workbench. Pending analysis finishes before exit. Uninstalling from Windows Settings preserves your data, configuration and workspace.

The installed app includes the models, inference runtime, player and CLI. Workbench data lives in `data/` inside the install directory, the Agent workspace defaults to `workspace/`, and local state is in `.yoyo/`. Choose a directory only you can access. Do not package the whole install directory or configuration files when reporting issues.

The first launch loads five editable real replays and shows the Agent guide. Copy the prompt to your local Agent; it reads the generated `agent/bootstrap.md`, checks the version and models, configures the workspace and installs the matching Skill. Once configured, the workbench shows "Agent ready". Reopen the guide any time from "Guide". Use the ZH / EN buttons in the top-right to switch the interface language (Chinese by default). User trick names and steps keep their original text.

After startup the app checks for updates once in the background. When a newer version applies, click the download icon in the top-right; the installer is verified before it starts and the service closes. Update in place to keep your data, then re-run Agent setup after upgrading.

To work from source, see [Development and packaging](docs/development.md). Start from source with `node yoyo.mjs start`. Video inference and packaging need `end2end.onnx` or `rtmw.zip` matching [models/manifest.json](models/manifest.json) placed in `models/`; run `node yoyo.mjs models --check` to verify. Weights are not committed to Git.

## Using the workbench

1. Click "Upload video" and choose a division. The video is analyzed in its decoded orientation. Limits: 120 seconds and 256 MB. A fixed front-facing camera with both hands, yo-yos and strings in frame works best. Optionally enter the total string length in meters, including the part wound on the axle; for 2A and 3A the right and left strings can be set separately. See [Rope length and straight strands](docs/rope-reconstruction.md) for the length modes.
2. Click steps to jump, or loop the current step. Space plays or pauses, the arrow keys step frame by frame, drag to rotate and scroll to zoom. Turn on "Video" to compare hand positions and string routes with the source video.
3. Click "Mirror" to flip the 3D model, yo-yos, strings, counterweight and trails left to right. Contact labels follow the model; step text, the source video and exported data keep their original orientation. Opening another replay resets mirror mode.
4. Open "My tricks" to filter by division and switch replays. Click outside the dialog to close it. Use the pencil to rename a trick, Enter to save and Esc to cancel. Export the current trick as JSON, or import Agent JSON as a new revision from "Upload video". Uploaded videos and replays are stored in `data/`.
5. Deleting asks you to confirm the name and cannot be undone. Local video copies and previews are cleared only when the last reference is removed. Deleting the current replay opens the next available record. The five seeded replays can also be renamed or deleted and are not restored automatically.

Turn off "Body" in "Display" to look at the hands, yo-yos and strings alone.

In 2A and 3A replays, the orange string runs from the right middle finger R10 to the blue yo-yo Y0, and the teal string from the left middle finger L10 to the purple yo-yo Y1. The pairing stays the same when hands cross, a string mounts the other yo-yo's axle or mirror mode is on. The top-left shows winding state and reconstructed string length per string color; 4A shows mounted or off-string by axle contact.

## Analyze with an Agent

Configure the Agent from the first-run guide or "Guide" to load the [yoyo-analysis](skills/yoyo-analysis/SKILL.md) Skill. Keep intermediate results in the workspace `scratch/` or `replays/`. After validation and review, the Agent publishes the source video and final motion with `publish`; the workbench switches to the new replay when idle.

> Use $yoyo-analysis to analyze practice.mp4, 1A.

## Documentation

- [Development and packaging](docs/development.md): source setup, project structure, analysis and replay internals, packaging and updates.
- [From video evidence to verifiable motion](docs/annotation-flow.md): shared observation flow, dual-string and layered calibration, validation and troubleshooting.
- [Yo-yo, string and finger constraints](docs/finger-contact.md): finger surface contact, string length, direction and review checks.
- [Rope length and straight strands](docs/rope-reconstruction.md): length modes, why straight strands bend and how to diagnose them.
- [Yoyo analysis Skill](skills/yoyo-analysis/SKILL.md) and references, including the [motion protocol](skills/yoyo-analysis/references/PROTOCOL.md).
- Local API documentation: open `/docs` from the "Guide" dialog.

## License and feedback

This project is licensed under [PolyForm Noncommercial 1.0.0](LICENSE). Author: Evan Zhong. Report issues on [GitHub](https://github.com/EvannZhongg/YoYo_CopyCat), or zip the motion JSON and matching video and email them to [freakthrow@gmail.com](mailto:freakthrow@gmail.com). Check that the content is safe to share first.
