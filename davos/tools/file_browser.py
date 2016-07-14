
import sys
import os

from PySide import QtGui

from pytd.util.sysutils import qtGuiApp

from davos.gui.assetbrowserwindow import AssetBrowserWindow

WINDOW_NAME = "AssetBrowserWin"

def launch(sProject, argv):

    app = qtGuiApp()
    if not app:
        app = QtGui.QApplication(argv)

    #print QtGui.QStyleFactory.keys()
    app.setStyle("Cleanlooks")

    mainWin = AssetBrowserWindow(WINDOW_NAME)
    mainWin.show()

    if sProject:
        mainWin.setProject(sProject)

    return sys.exit(app.exec_())

if __name__ == "__main__":

    launch(os.environ.get("DAVOS_INIT_PROJECT"), sys.argv)
