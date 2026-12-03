# Contributing to IrisOpenVideoLib

Testing on real cameras helps us document what works for each model and firmware
version. You can contribute a camera report without writing code.

## Test a camera

1. Use a camera and local network you own or have permission to test. Run the
   checks from your own network.
2. Start with read-only checks such as discovery, device information, and live
   video. Keep the write, movement, audio output, and destructive action gates
   off for these checks.
3. Record the camera brand, model, firmware, Iris version or commit, and the
   operation you tried. Include short steps, the expected result, the actual
   result, and any relevant sanitized error message.
4. [Submit a camera test](https://github.com/jeko1975/IrisOpenVideoLib/issues/new?template=camera-test.yml).
   Identify which results come from a physical camera, a simulated device, or an
   SDK comparison. Mark anything you have yet to test as untested.

GitHub issues are public. Use placeholders for usernames, passwords, tokens,
serial numbers, addresses, and stream URLs. Share short sanitized excerpts or
synthetic fixtures. Keep remote access to the camera and network under your own
control.

## Volunteer to collaborate

[Propose a collaboration](https://github.com/jeko1975/IrisOpenVideoLib/issues/new?template=collaboration.yml)
if you can test a model we have yet to cover, repeat a test after a change, help
with a driver, or improve the documentation. Describe the devices or areas you
can cover and the contribution you have in mind. The issue gives maintainers
and volunteers a place to coordinate the work.

## Contribute code or documentation

Fork the repository, make your change in your fork, and open a pull request.
Link any relevant issue and describe what you changed and how you checked it.
The repository owner (@jeko1975) reviews pull requests and must approve them
before they can be merged into `main`.

For new camera support, start from the existing ONVIF driver and use fake
devices or sanitized fixtures for automated tests. Document physical results
with the model and firmware that you measured.

See [Development](README.md#development) for setup and the test command.
