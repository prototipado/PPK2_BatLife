"""Keep tkinter importable when PyInstaller's Tcl path probe is inconclusive."""


def pre_find_module_path(hook_api):
    # Tcl/Tk assets are bundled explicitly by BattLab-PPK2.spec.
    return
