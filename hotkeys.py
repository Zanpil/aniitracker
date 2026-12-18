"""Global hotkeys that fire even while another app (the game) is focused.

One code path for macOS and Windows via pynput. On macOS the host process (Terminal,
or the packaged app) must be granted Accessibility / Input Monitoring in System Settings
> Privacy & Security, or the keys are silently ignored. If pynput is missing the app
still runs, just without global hotkeys.

shortcut: bindings are passed in by the caller; no in-app rebinding UI yet (that comes
with the shared settings of the future unified menu).
"""


def start(mapping, schedule):
    """Register global hotkeys.

    mapping:  {hotkey_string: callback}, e.g. {"<ctrl>+<alt>+h": fn}
    schedule: fn(callback) that runs the callback on the GUI thread (e.g. root.after),
              because pynput fires on its own thread and Tk is not thread-safe.
    Returns the listener (call .stop() to remove the hotkeys) or None if unavailable.
    """
    try:
        from pynput import keyboard
    except Exception:
        return None
    binds = {combo: (lambda cb=cb: schedule(cb)) for combo, cb in mapping.items()}
    listener = keyboard.GlobalHotKeys(binds)
    listener.daemon = True
    listener.start()
    return listener
