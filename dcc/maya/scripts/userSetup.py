"""Maya: a StudioHub menu with My Work. Put dcc/maya on MAYA_MODULE_PATH (see dcc/README.md)."""

import maya.cmds as cmds  # type: ignore[import-not-found]
import maya.utils  # type: ignore[import-not-found]


def _show(*_args):
    from studiohub_panel.hosts import show

    show()


def _menu():
    if cmds.about(batch=True):
        return
    if cmds.menu("studiohubMenu", exists=True):
        cmds.deleteUI("studiohubMenu")
    cmds.menu("studiohubMenu", label="StudioHub", parent="MayaWindow", tearOff=False)
    cmds.menuItem(label="My Work", command=_show)


maya.utils.executeDeferred(_menu)
