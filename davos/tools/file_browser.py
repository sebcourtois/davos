
import sys
import os

from PySide import QtGui

from pytd.util.sysutils import qtGuiApp

from davos.gui.assetbrowserwindow import AssetBrowserWindow
from davos.core.utils import loadPrefs

WINDOW_NAME = "AssetBrowserWin"

def launch(sProject, argv):

    app = qtGuiApp()
    if not app:
        app = QtGui.QApplication(argv)

    #print QtGui.QStyleFactory.keys()
    #app.setStyle("Cleanlooks")

    loadPrefs()

    mainWin = AssetBrowserWindow(WINDOW_NAME)
    mainWin.show()

    if sProject:
        mainWin.setProject(sProject)

    status = app.exec_()
    sys.exit(status)

if __name__ == "__main__":

    launch(os.environ.get("DAVOS_INIT_PROJECT"), sys.argv)
