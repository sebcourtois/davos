
import traceback

#from PySide.QtCore import Slot, QObject
from PySide import QtGui

from pytd.util.sysutils import timer
from pytd.util.strutils import labelify
from pytd.util.sysutils import inDevMode

from davos.core.damproject import DamProject

from .ui.ui_assetbrowserwidget import Ui_AssetBrowserWidget
from davos.core.utils import getPref
from pytd.util.fsutils import pathJoin, addEndSlash
from pytd.util.logutils import logMsg

STYLE = """
QTreeView{
    border-style: dashed;
    border-width: 1px;
    border-color: red;
}
 """

class AssetBrowserWidget(QtGui.QWidget, Ui_AssetBrowserWidget):

    def __init__(self, parent=None):
        super(AssetBrowserWidget , self).__init__(parent)

        self.setupUi(self)
        self.splitter.splitterMoved.connect(self.autoResizeImage)

        self.project = None

        if inDevMode():
            self.setStyleSheet(STYLE)

    def autoResizeImage(self, *args):
        self.propertyEditorView.resizeImageButton(self.splitter.sizes()[1])

    def setProject(self, newProj, curntProj=None, **kwargs):

        bStandalone = kwargs.pop("standalone", False)

        if bStandalone:
            curntProj = None

        if isinstance(newProj, DamProject):
            proj = newProj
        else:
            if isinstance(newProj, basestring):
                sNewProjName = newProj
            else:
                raise TypeError, "Cannot set new project from {0}.".format(type(newProj))

            if curntProj and (sNewProjName == curntProj.name):
                proj = curntProj
            else:
                proj = DamProject(sNewProjName, empty=True, **kwargs)

        if proj:
#            if self.projSelector.currentText() != proj.name:
#                self.projSelector.selectProject(proj.name)
            self.loadProject(proj)

        else:#loads a dummy project if initialization of the project failed
            self.setupModelData(DamProject("", empty=True, **kwargs))

    @timer
    def loadProject(self, proj, **kwargs):

        self.project = proj

        bSuccess = proj.init(**kwargs)
        self.setupModelData(proj)

        if not bSuccess:
            return False

        proj.loadLibraries(noError=True)

        view = self.parent()
        if not view:
            view = self

        damUser = proj.loggedUser()
        sUserName = damUser.loginName if damUser else ""
        sWinTitle = " - ".join((labelify(proj.name), sUserName))

        view.setWindowTitle(sWinTitle)

        self.treeWidget.childrenWidget.resizeColumnsToContents()

        try:
            self.loadPathHistoryFromPrefs()
        except:
            traceback.print_exc()
            #logMsg(e.message, warning=True)

        return bSuccess

    def setupModelData(self, project):

        treeWidget = self.treeWidget

        self.propertyEditorView.disconnectFromTreeWidget()

        treeWidget.setupModelData(project)

        self.propertyEditorView.connectToTreeWidget(treeWidget)

    def loadPathHistoryFromPrefs(self):

        proj = self.project
        pathSelector = self.treeWidget.childrenWidget.pathSelector
        pathSelector.clear()

        sPathList = getPref("file_browser|path_history", [])
        for sPath in sPathList:

            sFullLibName, sRelPath = addEndSlash(sPath).split("/", 1)
            rcLib = proj.loadedLibraries.get(sFullLibName)
            if not rcLib:
                continue

            if sRelPath:
                rcDir = rcLib.getEntry(sRelPath, dbNode=False)
                if not rcDir:
                    continue
                sRelPath = rcDir.relPath()

            sTreePath = addEndSlash(("/" + pathJoin(rcLib.label, sRelPath)))
            sEntryPath = pathJoin(rcLib.fullName, sRelPath)
            pathSelector.addItem(sTreePath, sEntryPath)

        pathSelector.setCurrentIndex(-1)
        #pathSelector.setEditText(p)
        self.treeWidget.childrenWidget.pathHistoryLoaded = True

#    def __del__(self):
#        print "__del__", self.objectName()

