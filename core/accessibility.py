"""
macOS accessibility helpers.

Uses direct CoreFoundation/ApplicationServices calls so the trust check works
both in source mode and in packaged builds without depending on PyObjC import
surfaces for these symbols.
"""

from __future__ import annotations

import ctypes
import platform
import sys

_APP_SERVICES_PATH = (
    "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
)
_CORE_FOUNDATION_PATH = (
    "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
)

_FRAMEWORKS = None


def is_supported() -> bool:
    return sys.platform == "darwin"


def _load_frameworks():
    global _FRAMEWORKS

    if _FRAMEWORKS is not None:
        return _FRAMEWORKS

    if not is_supported():
        _FRAMEWORKS = False
        return _FRAMEWORKS

    try:
        app_services = ctypes.CDLL(_APP_SERVICES_PATH)
        core_foundation = ctypes.CDLL(_CORE_FOUNDATION_PATH)

        app_services.AXIsProcessTrusted.argtypes = []
        app_services.AXIsProcessTrusted.restype = ctypes.c_bool

        if hasattr(app_services, "AXIsProcessTrustedWithOptions"):
            app_services.AXIsProcessTrustedWithOptions.argtypes = [ctypes.c_void_p]
            app_services.AXIsProcessTrustedWithOptions.restype = ctypes.c_bool

        core_foundation.CFDictionaryCreate.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        core_foundation.CFDictionaryCreate.restype = ctypes.c_void_p
        core_foundation.CFRelease.argtypes = [ctypes.c_void_p]
        core_foundation.CFRelease.restype = None

        _FRAMEWORKS = (app_services, core_foundation)
    except Exception:
        _FRAMEWORKS = False

    return _FRAMEWORKS


def _create_prompt_options(app_services, core_foundation):
    prompt_key = ctypes.c_void_p.in_dll(
        app_services, "kAXTrustedCheckOptionPrompt"
    ).value
    true_value = ctypes.c_void_p.in_dll(core_foundation, "kCFBooleanTrue").value
    keys = (ctypes.c_void_p * 1)(prompt_key)
    values = (ctypes.c_void_p * 1)(true_value)
    return core_foundation.CFDictionaryCreate(None, keys, values, 1, None, None)


def is_process_trusted(prompt: bool = False) -> bool:
    """Return whether macOS has granted Accessibility access.

    Accessibility permission is not applicable on other platforms, so those
    callers are treated as trusted. On macOS, an unavailable framework or a
    failed trust query is indeterminate and must fail closed. Treating either
    case as trusted would let startup continue with nonfunctional input hooks.
    """
    if not is_supported():
        return True

    frameworks = _load_frameworks()
    if not frameworks:
        return False

    app_services, core_foundation = frameworks

    try:
        if prompt and hasattr(app_services, "AXIsProcessTrustedWithOptions"):
            options = _create_prompt_options(app_services, core_foundation)
            if options:
                try:
                    return bool(app_services.AXIsProcessTrustedWithOptions(options))
                finally:
                    core_foundation.CFRelease(options)

        return bool(app_services.AXIsProcessTrusted())
    except Exception:
        return False


def _version(text: str) -> tuple[int, ...]:
    try:
        return tuple(int(n) for n in text.split(".")[:2])
    except ValueError:
        return ()


def is_override_permission() -> bool:
    """macOS 27.3 moved what remapping apps need out of Accessibility, which
    is now for assistive apps only, to "System & App Protection Override".
    AXIsProcessTrusted still answers for it. An app is not listed there by
    itself: the user has to add it."""
    if sys.platform != "darwin":
        return False
    # macOS can report an older version to apps built with an older SDK, but
    # not an older kernel. macOS 27.3 has Darwin 27.3; later numbers can drift
    # apart (26.7 has Darwin 25.6), so either one is enough.
    return any(_version(text) >= (27, 3)
               for text in (platform.mac_ver()[0], platform.release()))


def privacy_settings_url() -> str:
    """Link to the pane with the permission. No link to the 27.3 pane is
    documented, so it stops at Privacy & Security there."""
    url = "x-apple.systempreferences:com.apple.preference.security"
    return url if is_override_permission() else url + "?Privacy_Accessibility"
