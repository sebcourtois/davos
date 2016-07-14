

from PySide import QtGui
from PySide.QtCore import Qt

from pytd.util.sysutils import toUnicode, inDevMode

from pytd.gui.itemviews.baseproxymodel import BaseProxyModel
from pytd.gui.itemviews.baseselectionmodel import BaseSelectionModel

from .ui.ui_childrenwidget import Ui_ChildrenWidget
from pytd.util.fsutils import pathNorm, addEndSlash
from pprint import pprint
from pytd.gui.itemviews.utils import ItemUserRole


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

        slider = self.rowHeightSlider
        slider.setMinimum(16)
        slider.setMaximum(64)

        slider.valueChanged.connect(self.childrenView.setItemHeight)
        slider.setValue(self.childrenView.itemHeight)
        slider.sliderReleased.connect(self.onSliderReleased)

        pathSelector = self.pathSelector
        pathSelector.setInsertPolicy(QtGui.QComboBox.NoInsert)

        pathToolBar = pathSelector.toolBar
        self.pathToolBar = pathToolBar

        self.currentPathDirs = []

        pathSelector.pathChanged.connect(self.onPathEditorValidated)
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
        if newRootItem:

            childItem = None
            actionList = pathToolBar.actions()
            if actionList:
                childItem = pathToolBar.actionData(actionList[-1])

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
        prevAction = None
        while True:

            if not parentIndex.isValid():
                parentItem = treeRoot
                sDirName = "Root"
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
                prevAction = curAction

            if bRoot:
                toolBtn.setArrowType(Qt.RightArrow)
                break

            #prevAction = curAction
            parentIndex = parentIndex.parent()

            count += 1

        spacerAction = QtGui.QAction(pathToolBar)
        spacerAction.setSeparator(True)
        pathToolBar.insertAction(prevAction, spacerAction)
        spacerWidget = pathToolBar.widgetForAction(spacerAction)
        spacerWidget.setObjectName("spacer")
        spacerWidget.setSizePolicy(QtGui.QSizePolicy.Expanding,
                                   QtGui.QSizePolicy.Preferred)

        self.currentPathDirs.reverse()
        self.pathSelector.setEditText(self.currentPath())

        restore()

    def currentPath(self):
        return addEndSlash(("/" + "/".join(self.currentPathDirs)))

    def onPathEditorValidated(self):

        sItemPath = self.pathSelector.currentText()

        if sItemPath:
            self.reachItemFromPath(sItemPath)

    def reachItemFromPath(self, sItemPath):

        if not sItemPath:
            self.pathSelector.setEditText(self.currentPath())
            return

        sItemPath = pathNorm(sItemPath)
        sDirList = sItemPath.strip("/").split("/")

        childrenView = self.childrenView
        viewModel = self.model()
        srcModel = childrenView.sourceModel()

        rootItem = srcModel.invisibleRootItem()
        rootIndex = rootItem.index()

        for sDirName in sDirList:

            startItem = rootItem.child(0, 0)
            if not startItem:
                break

            foundIndexes = srcModel.match(startItem.index(), Qt.DisplayRole,
                                          sDirName, flags=Qt.MatchFixedString)
            if not foundIndexes:
                break

            rootIndex = foundIndexes[0]

            if srcModel.canFetchMore(rootIndex):
                srcModel.fetchMore(rootIndex)

            rootItem = srcModel.itemFromIndex(rootIndex)

        self.changeRootIndex(viewModel.mapFromSource(rootIndex))

    def onContextMenuActionLaunched(self, actionDct, checked):

        pathSelector = self.pathSelector

        p = self.currentPath()
        if not p.strip("/"):
            return

        i = pathSelector.findText(p, flags=Qt.MatchFixedString)
        if i > 0:
            pathSelector.removeItem(i)
        elif i == 0:
            return

        icon = self.childrenView.rootIndex().data(ItemUserRole.IconRole)
        pathSelector.insertItem(0, icon, p)
        pathSelector.setCurrentIndex(-1)
        pathSelector.setEditText(p)

    def onSliderReleased(self):
        self.childrenView.resizeColumnToContents(0)

