
import os.path as osp
import locale

from PySide.QtCore import Qt
from PySide.QtCore import QDir
from PySide.QtGui import QSortFilterProxyModel
from PySide.QtGui import QFileDialog, QFileSystemModel
from PySide.QtGui import QAbstractItemView, QTreeView

from davos.core.utils import isPack

def choosePackages(parent=None, caption="", directory="", selectMode="single"):

    dialog = QFileDialog(parent, caption, osp.normcase(directory))
    dialog.setFileMode(QFileDialog.Directory)
    dialog.setFilter(QDir.NoDotAndDotDot | QDir.Dirs)# | QDir.Files)
    dialog.setNameFilters(["Packages ( pkg_* lyr_* )"])
    dialog.setOption(QFileDialog.ReadOnly)

    bMultiSelect = (selectMode == "multi")

    treeView = dialog.findChild(QTreeView)
    if bMultiSelect:
        treeView.setSelectionMode(QAbstractItemView.ExtendedSelection)

    if bMultiSelect:
        listView = dialog.itemDelegate().parent()
        listView.setSelectionMode(QAbstractItemView.ExtendedSelection)

    treeView.model().setNameFilterDisables(True)

    proxyModel = PackSortProxyModel(dialog)
    dialog.setProxyModel(proxyModel)

    res = dialog.exec_()
    if res and treeView.selectionModel().hasSelection():
        sDirList = dialog.selectedFiles()
        try:
            sDirList.remove(dialog.directory().absolutePath())
        except ValueError:
            pass
        return sDirList if bMultiSelect else sDirList[0]

    return [] if bMultiSelect else ""

class PackSortProxyModel(QSortFilterProxyModel):

    def __init__(self, parent=None):
        super(PackSortProxyModel, self).__init__(parent)

    def lessThan(self, leftIndex, rightIndex):

        leftTypeId = self.typeSortValue(leftIndex)
        rightTypeId = self.typeSortValue(rightIndex)

        if leftTypeId != rightTypeId:
            if self.sortOrder() == Qt.AscendingOrder:
                return leftTypeId > rightTypeId
            else:
                return leftTypeId < rightTypeId

        leftValue = self.sortValue(leftIndex)
        rightValue = self.sortValue(rightIndex)

        if isinstance(leftValue, basestring):
            return locale.strcoll(leftValue.lower(), rightValue.lower()) < 0

        return (leftValue < rightValue)

    def typeSortValue(self, srcIndex):

        if self.sourceModel().isDir(srcIndex):
            return 2 if isPack(srcIndex.data(QFileSystemModel.FileNameRole)) else 1
        else:
            return 0

    def sortValue(self, srcIndex):
        col = srcIndex.column()
        if col == 0:
            value = srcIndex.data(QFileSystemModel.FileNameRole)
        elif col == 1:
            value = self.sourceModel().size(srcIndex)
        elif col == 3:
            value = self.sourceModel().lastModified(srcIndex)
        else:
            value = srcIndex.data(Qt.DisplayRole)
        return value

