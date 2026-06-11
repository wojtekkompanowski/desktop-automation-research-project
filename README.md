# Desktop Automation Research Project

[![CI](https://github.com/wojtekkompanowski/desktop-automation-research-project/actions/workflows/ci.yml/badge.svg)](https://github.com/wojtekkompanowski/desktop-automation-research-project/actions/workflows/ci.yml)

An educational Windows desktop automation project built with Python, OpenCV, EasyOCR, and CustomTkinter.

The repository demonstrates a complete visual automation pipeline: capturing a target window, detecting interface elements, reading text, making decisions, executing input actions, and reporting concise runtime logs.

## Highlights

- Real-time screen capture and region-of-interest processing
- OpenCV template matching and visual filtering
- EasyOCR integration
- Interruptible worker thread controlled by a global stop signal
- Mouse and keyboard automation
- Local configuration and session history
- Polish and English GUI
- Concise categorized runtime logs

## Screenshots

### Main Interface

![Main Interface](docs/screenshots/gui-main.png)

### Settings

![Settings](docs/screenshots/gui-settings.png)

### Start Guide

![Start Guide](docs/screenshots/gui-instruction.png)

### Runtime Logs

![Runtime Logs](docs/screenshots/logs.png)

## Architecture

```text
Target Window
    |
    v
Screen Capture -> Computer Vision -> OCR Analysis
                                      |
                                      v
                              Decision Workflow
                                      |
                                      v
                             Action Execution
                                      |
                                      v
                            Logging and Monitoring
```

See [docs/architecture.md](docs/architecture.md) for a more detailed description.

## Public Repository Scope

The original development version used private image templates captured from a real-world test environment. Those templates and other copyrighted visual resources are intentionally not distributed.

The GUI can be launched without them, but the visual automation workflow requires user-provided templates. See [assets/README.md](assets/README.md) for the expected filenames.

Only create and use templates from software and environments that you are authorized to automate.

## Requirements

- Windows 10 or Windows 11
- Python 3.14 recommended
- A target window compatible with the configured capture and input workflow
- User-provided visual templates for automation experiments

EasyOCR may download model files during the first run. Local models, runtime configuration, history, and diagnostic images are excluded from Git.

## Installation

```powershell
git clone https://github.com/wojtekkompanowski/desktop-automation-research-project.git
cd desktop-automation-research-project

py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

Press `F10` to start or stop the worker.

## Quality Checks

The repository includes lightweight checks that do not require OCR models, a display session, or private visual templates:

```powershell
python -m compileall -q main.py silnik.py tlumaczenia.py ustawienia.py
python -m unittest discover -s tests -v
```

GitHub Actions runs the same checks on every push and pull request.

## Project Structure

```text
.github/              GitHub Actions and Dependabot configuration
assets/               User-provided visual templates and asset notice
docs/                 Architecture notes and portfolio screenshots
tests/                Repository-level quality checks
main.py               GUI, worker lifecycle, and application entry point
silnik.py             Capture, CV, OCR, and action engine
tlumaczenia.py        Polish and English GUI strings
ustawienia.py         Asset paths and engine constants
requirements.txt      Direct Python dependencies
```

## Known Limitations

- Windows-specific window management and input APIs are used.
- Visual matching depends on resolution, scaling, and target interface state.
- The public repository does not include private templates required for the full workflow.
- Functional desktop automation tests require an interactive Windows session.
- Diagnostic image saving is disabled by default with `SAVE_DEBUG_IMAGES = False`.

## Educational Purpose and Disclaimer

This project was created for software engineering education and research into computer vision, OCR, desktop GUI development, and interruptible automation workflows.

It was tested against a real-world visual environment to evaluate dynamic screen analysis. The repository is not affiliated with or endorsed by any third-party software publisher. It does not encourage violations of Terms of Service, End User License Agreements, or platform rules.

Users are responsible for ensuring that their use, modifications, and experiments are authorized and lawful.

## License

The source code is available under the [MIT License](LICENSE). Third-party trademarks and visual resources are not covered by this license.
