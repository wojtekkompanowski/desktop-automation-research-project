# Architecture

## Responsibilities

`main.py` owns the GUI, user configuration, session history, worker lifecycle, global hotkey, and stop coordination.

`silnik.py` owns target-window capture, visual detection, OCR, input execution, and recovery behavior.

`ustawienia.py` defines template paths and engine constants. `tlumaczenia.py` contains the Polish and English GUI text.

## Processing Pipeline

1. The worker activates the configured target window.
2. `mss` captures the window content directly into memory.
3. OpenCV restricts processing to a region of interest and searches for matching templates.
4. Visual filters reject unsuitable candidates.
5. EasyOCR reads state and value regions.
6. The workflow decides whether an action sequence should run.
7. PyAutoGUI and Windows input APIs execute the action.
8. Categorized logs report the current stage and result.

## Concurrency and Cancellation

The GUI runs on the main thread. Automation runs in a daemon worker thread.

A shared `threading.Event` acts as the stop signal. Long waits are split into short interruptible intervals, and pressed keys are released when a stop is requested.

## Local Data

Configuration and session history are stored under the user's AppData directory. OCR models, runtime data, and diagnostic images are excluded from the repository.

Diagnostic image saving is disabled by default through `SAVE_DEBUG_IMAGES = False`.

## Public Repository Boundary

The public repository contains the source code and portfolio screenshots. Private visual templates and copyrighted test-environment resources are excluded. Users must provide their own authorized templates.
