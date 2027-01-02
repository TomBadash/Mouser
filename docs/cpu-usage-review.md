# Idle CPU with the settings window open

Review of the CPU the app spends while nobody touches it, with the settings
window open. Scope: measured on `master` (`f0cdb05`, re-measured just before
opening this change); the same code path is present on the Tecknet/Zoom-reset
branches, so the finding is not tied to either of them.

## Symptom

A running 3.7.5 build with the settings window open idles at **2.7 % of one
core** (`top -l 2 -pid <pid> -stats pid,cpu,threads`, steady over 15 s),
and drops when the window is closed/hidden to the tray. The process has no
Python-side work in that state: every Python thread is blocked in
`lock_PyThread_acquire_lock`, so the cost is on the Qt scene-graph side.

## What is actually burning the CPU

`sample <pid> 5` on that process (`Thread_8573150: QSGRenderThread` and the
main thread):

```
QSGRenderThread
  QQuickWindowPrivate::renderSceneGraph              1821 / 2502 samples
    QSGBatchRenderer::Renderer::render
      -[CAMetalLayer nextDrawable] -> semaphore wait  1482   (vsync throttle)
      -> the remaining ~340 samples are one full-window frame each

main thread
  _dispatch_main_queue_drain
    QPlatformWindow::deliverUpdateRequest
      QQuickWindow::event -> QWaitCondition::wait      770   (waiting for the frame)
      QAnimationDriver::advanceAnimation                18
        QQmlAnimationTimer::updateAnimationsTime
          QSequentialAnimationGroupJob::updateCurrentTime
            QQmlPropertyPrivate::writeValueProperty
              QQuickItem::setScale -> QQuickItemPrivate::dirty
```

So: an *infinite sequential animation* is running, it writes `scale` on every
frame, and one dirty item makes Qt Quick repaint the **whole** 1500x828 window
(no partial updates on the Metal backend). That is the meaning of "CPU linked
to the window being open" — the window is repainted at display refresh rate
forever, whether or not anything visible changes.

The only animation with `loops: Animation.Infinite` in the whole QML tree is the
selected-hotspot pulse in `ui/qml/HotspotDot.qml`:

```qml
SequentialAnimation on scale {
    loops: Animation.Infinite
    running: isSelected        // mousePage.selectedButton === buttonKey
    ...
}
```

`isSelected` stays true for as long as a button is picked on the mouse page —
also when the app is in the background, and also after the ring/action panel
was used. There is no gate on window visibility or focus anywhere in the app
(`Window.active` / `Window.visible` are not referenced in any `.qml`).

## Measured baseline (reproducible)

`tools/cpu_probe.py` builds the same scene the app builds (`Main.qml` on a real
`Backend`, config stubbed, `MX Master 4` layout) and reports process CPU time /
wall time. It lets the scene settle for `--settle` seconds (6 s by default)
before starting the clock, so the number is the settled idle cost rather than
the first frames after startup:

| state                                   | CPU              |
|-----------------------------------------|------------------|
| window open, no hotspot selected         | 0.0 % of a core  |
| window open, hotspot `middle` selected   | **2.1 % of core** |

```
python tools/cpu_probe.py --seconds 6 --offscreen
python tools/cpu_probe.py --seconds 6 --offscreen --select middle
```

The 2.1 % is the pulse alone, forever; it matches the 2.7 % `top` reports on
the packaged app. The `--offscreen` form of the same command (no window on
screen, pulse still running) measures 2.4 % on the unfixed tree and 0.0 %
after the fix.

## Fix

* `ui/qml/HotspotDot.qml`: the pulse runs 3 cycles (4.8 s) to confirm the
  selection and then leaves the static accent ring — it no longer loops
  forever. It is also held back unless the settings window is in front of the
  user (`mousePage.windowInFront`), and its `scale` is put back to 1.0 when it
  stops. Driven by `start()`/`stop()` rather than a bound `running`, because an
  animation clears its own `running` flag when the last cycle ends, which would
  quietly drop the binding and stop the pulse from ever restarting.
* `ui/qml/MousePage.qml`: `windowInFront: Window.active && visibility not
  Hidden/Minimized` — the page-level flag for "the user can actually see
  this". `Window.active` alone is not enough: on macOS it stayed `true` after
  the window was hidden to the tray *and* after it was minimized (checked on a
  real cocoa window), so visibility is part of the test.

After the fix, the same probe reports 0.0 % for both states; the pulse itself
still costs ~5 % while it runs (measured with `--settle 0.5 --seconds 4`), which
is why it must not run while there is nothing to see.

`tests/test_hotspot_pulse_qml.py` pins this down: running when selected in
front, stopped when the window goes behind, restarted when it comes back,
`loops` finite, and the page flag still checking visibility.

## Costs looked at and dismissed

Measured or read during the review, none of them worth a change:

| item | cost |
|------|------|
| `_compute_mac_layout_char_table()` (macOS, `QTimer` 1.5 s, main thread) | 0.36 ms per refresh → 0.02 % of a core |
| `MemoryMonitor` (600 s interval) | syscall per 10 min |
| device-presence poll (5 s, backs off to 30 s when empty) | one IOKit enumeration per poll |
| actions-ring animation timer | only runs while the ring is shown |
| mouse-page `Timer`s (250 ms / 5 s) | one-shot release timers, idle otherwise |
| Python worker threads (HID, hook, replay) | all blocked while idle |

## Recommendation

Gate the pulse on the window actually being in front of the user, bound how
long it may run, and reset `scale` when it stops, so an unattended window
renders nothing at all while the "this button is selected" affordance is kept.
