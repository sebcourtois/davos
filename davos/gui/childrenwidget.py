
import functools

from PySide import QtGui
from PySide.QtCore import Qt

from pytd.util.sysutils import toUnicode, inDevMode
from pytd.util.fsutils import pathNorm, addEndSlash, pathJoin, pathSplitDirs
from pytd.gui.itemviews.utils import ItemUserRole
from pytd.gui.itemviews.baseproxymodel import BaseProxyModel
from pytd.gui.itemviews.baseselectionmodel import BaseSelectionModel

from .ui.ui_childrenwidget import Ui_ChildrenWidget
from davos.core.utils import setPref


class ChildrenProxyModel(BaseProxyModel):

    def __init__(self, parent=None):
        super(ChildrenProxyModel, self).__init__(parent)

        self.setDynamicSortFilter(True)
        self.setFilterCaseSensitivity(Qt.CaseInsensitive)

    def setSourceModel(self, model):
        BaseProxyModel.setSourceModel(self, model)
        self.filterRootIndex = model.indexFromItem(self.sourceModel().invisibleRootItem())

    def filterAcceptsRow(self, srcRow, srcParentIndex):

        regExp = self.filterRegExp()

        if not regExp.isValid():
            return True

        if regExp.isEmpty():
            return True

        if srcParentIndex == self.filterRootIndex:

            srcModel = self.sourceModel()
            srcIndex = srcModel.index(srcRow, 0, srcParentIndex)

            if srcIndex.parent() != self.filterRootIndex:
                return True

            bMatch = (regExp.indexIn(srcIndex.data(self.filterRole())) != -1)

            return bMatch

        return True


class ChildrenWidget(QtGui.QWidget, Ui_ChildrenWidget):

    selectModelClass = BaseSelectionModel

    def __init__(self, parent=None):
        super(ChildrenWidget, self).__init__(parent)

        self.setupUi(self)

        self.currentPathDirs = []
        self.pathHistoryLoaded = False

        slider = self.rowHeightSlider
        slider.setMinimum(16)
        slider.setMaximum(64)

        slider.valueChanged.connect(self.childrenView.setItemHeight)
        slider.setValue(self.childrenView.itemHeight)
        slider.sliderReleased.connect(self.onSliderReleased)

        pathSelector = self.pathSelector
        pathSelector.setInsertPolicy(QtGui.QComboBox.NoInsert)
        pathSelector.setMaxVisibleItems(25)
        pathSelector.setMaxCount(50)
#        for i in xrange(50):
#            pathSelector.addItem('{:05d}'.format(i))

        pathToolBar = pathSelector.toolBar
        self.pathToolBar = pathToolBar

        pathSelector.pathChanged.connect(self.onPathSelectorChanged)
        pathToolBar.actionTriggered.connect(self.pathActionTriggered)

    def setModel(self, treeModel):

        if isinstance(treeModel, QtGui.QSortFilterProxyModel):
            srcModel = treeModel.sourceModel()
            model = ChildrenProxyModel()
            model.setSourceModel(srcModel)
        else:
            model = treeModel

        self.childrenView.setModel(model)
        if isinstance(model, QtGui.QSortFilterProxyModel):
            self.filterEdit.textChanged.connect(model.setFilterWildcard)

        self.setSelectionModel(self.__class__.selectModelClass(model))

        self.childrenView.mainCtxMenu.beforeActionLaunched.connect(self.onContextMenuActionLaunched)

    def setSelectionModel(self, selectionModel):
        self.childrenView.setSelectionModel(selectionModel)

    def selectionModel(self):
        return self.childrenView.selectionModel()

    def model(self):
        return self.childrenView.model()

    def changeRootIndex(self, viewIndex):

        self.filterEdit.clear()
        self.childrenView.changeRootIndex(viewIndex)

    def resizeColumnsToContents(self):
        return self.childrenView.resizeColumnsToContents()

    def revealItem(self, item, **kwargs):
        self.childrenView.revealItem(item, **kwargs)

    def setContextMenuEnabled(self, bEnable):
        self.childrenView.contextMenuEnabled = bEnable

    def getSelectedLeaves(self):
        return self.childrenView.selectionModel().selectedLeaves[:]

    def backToParentIndex(self):
        if self.isVisible():
            self.childrenView.backToParentIndex()

    def pathActionTriggered(self, action):

        pathToolBar = self.pathToolBar

        newRootItem = pathToolBar.actionData(action)
        if not newRootItem:
            return

        childItem = None
        actionList = pathToolBar.actions()
        if actionList:
            #print tuple(a.text() for a in actionList)
            i = actionList.index(action)
            childAction = actionList[i - 1]
            childItem = pathToolBar.actionData(childAction)

        self.changeRootIndex(self.model().indexFromItem(newRootItem))

        if childItem:
            self.revealItem(childItem)

    def updatePathBar(self, index):

        pathToolBar = self.pathToolBar
        childrenView = self.childrenView

        pathToolBar.actionTriggered.disconnect(self.pathActionTriggered)

        def restore():
            pathToolBar.actionTriggered.connect(self.pathActionTriggered)

        pathToolBar.clear()
        self.currentPathDirs = []

#            if index.isValid():
#                print "\n", index.model().itemFromIndex(index), index.model()

        if index.column() != 0:
            parentIndex = index.sibling(index.row(), 0)
        else:
            parentIndex = index

        treeRoot = childrenView.model().invisibleRootItem()

        bRoot = False
        count = 0
        lastAction = None
        while True:

            if not parentIndex.isValid():
                parentItem = treeRoot
                sDirName = ""
                bRoot = True
            else:
                model = parentIndex.model()
                parentItem = model.itemFromIndex(parentIndex)
                sDirName = toUnicode(model.data(parentIndex, Qt.DisplayRole))
                self.currentPathDirs.append(sDirName)

#           print parentItem

            viewIndex = childrenView.mappedIdx(parentIndex)
            icon = viewIndex.data(ItemUserRole.IconRole)
            if not icon:
                icon = QtGui.QIcon()

            curAction = pathToolBar.addAction(icon, sDirName)
            toolBtn = pathToolBar.widgetForAction(curAction)
            toolBtn.setLayoutDirection(Qt.LeftToRight)

            pathToolBar.setActionData(curAction, parentItem)

            if count == 0:
                lastAction = curAction

            if bRoot:
                toolBtn.setArrowType(Qt.RightArrow)
                break

            parentIndex = parentIndex.parent()

            count += 1

        spacerWidget = QtGui.QToolButton(pathToolBar)
        spacerWidget.setObjectName("spacer")
        spacerWidget.setSizePolicy(QtGui.QSizePolicy.Expanding,
                                   QtGui.QSizePolicy.Preferred)
        pathToolBar.insertWidget(lastAction, spacerWidget)

        spacerWidget.clicked.connect(functools.partial(self.pathSelector.setLineEditVisible, True))

        self.currentPathDirs.reverse()
        self.pathSelector.setEditText(self.currentPath())

        restore()

    def currentPath(self):
        return addEndSlash(("/" + "/".join(self.currentPathDirs)))

    def onPathSelectorChanged(self, sItemPath, bEdited):

        if not sItemPath:
            return

        bReached = self.reachItemFromPath(sItemPath)
        if bReached:
            self.addCurrentPathToHistory()
            if bEdited:
                self.pathSelector.setLineEditVisible(False)

    def reachItemFromPath(self, in_sItemPath):

        sItemPath = pathNorm(in_sItemPath).strip("/")

        if not sItemPath:
            self.pathSelector.setEditText(self.currentPath())
            return True

        sDirList = sItemPath.split("/")

        childrenView = self.childrenView
        viewModel = self.model()
        srcModel = childrenView.sourceModel()

        rootItem = srcModel.invisibleRootItem()

        iLastDir = len(sDirList) - 1
        bItemReached = False
        for i, sDirName in enumerate(sDirList):

            foundChild = srcModel.childFromText(sDirName, parentItem=rootItem)
            if not foundChild:
                break

            rootItem = foundChild
            rootIndex = rootItem.index()

            if srcModel.canFetchMore(rootIndex):
                srcModel.fetchMore(rootIndex)

            if i == iLastDir:
                bItemReached = True

        self.changeRootIndex(viewModel.mapFromSource(rootItem.index()))

        return bItemReached

    def onContextMenuActionLaunched(self, actionDct, checked):

        if (actionDct.get("history", False) or (inDevMode() and  actionDct.get("dev", False))):
            self.addCurrentPathToHistory()

    def addCurrentPathToHistory(self):

        pathSelector = self.pathSelector

        p = self.currentPath()
        if not p.strip("/"):
            return

        i = pathSelector.findText(p, flags=Qt.MatchFixedString)
        if i > 0:
            pathSelector.removeItem(i)
        elif i == 0:
            icon = pathSelector.itemData(i, Qt.DecorationRole)
            if not icon:
                pathSelector.removeItem(i)
            else:
                return

        rootIndex = self.childrenView.rootIndex()
        currItem = self.model().itemFromIndex(rootIndex)

        icon = rootIndex.data(ItemUserRole.IconRole)
        rcEntry = currItem._metaobj
        sEntryPath = pathJoin(rcEntry.library.fullName, rcEntry.relPath())

        pathSelector.insertItem(0, icon, p, sEntryPath)
        pathSelector.setCurrentIndex(-1)
        pathSelector.setEditText(p)

    def savePathHistoryToPrefs(self):

        if not self.pathHistoryLoaded:
            return False

        pathSelector = self.pathSelector

        count = pathSelector.count()
        sPathList = []
        for i in xrange(count):
            p = pathSelector.itemData(i)
            if p and len(pathSplitDirs(p)) > 2:
                sPathList.append(p)

        setPref("file_browser|path_history", sPathList)

        return True

    def onSliderReleased(self):
        self.childrenView.resizeColumnToContents(0)

