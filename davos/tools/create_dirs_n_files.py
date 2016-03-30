
import sys
import os
import re

import csv
#import itertools as itl

from PySide import QtGui
from PySide.QtGui import QTreeWidgetItem, QTreeWidgetItemIterator
from PySide.QtCore import Qt

from pytd.util.qtutils import setWaitCursor
from pytd.util.fsutils import pathJoin
from pytd.util.sysutils import toStr, qtGuiApp, timer, inDevMode
from davos.core.damproject import DamProject
from davos.core.damtypes import DamAsset, DamShot
from pytd.util.strutils import assertChars
from pytd.util.utiltypes import OrderedTree
from pytd.gui.dialogs import QuickTreeDialog, confirmDialog
#from davos.core.drctypes import DrcEntry

osp = os.path

class TreeItem(QTreeWidgetItem):

    def __init__(self, *args, **kwargs):
        super(TreeItem, self).__init__(*args, **kwargs)

        if kwargs.get("checkable", True):
            self.setFlags(self.flags() | Qt.ItemIsTristate)
            self.setCheckState(0, Qt.Unchecked)

def iterMissingPathItems(proj, sEntityType, sgEntityList, parentDirs=None, update=False):

    if sEntityType == "asset":
        EntityCls = DamAsset
    elif sEntityType == "shot":
        EntityCls = DamShot
    else:
        raise ValueError("Invalid entity type: '{}'.".format(sEntityType))

    library = proj.getLibrary("public", EntityCls.libraryName)

    sAllDbPathList = []
    if parentDirs:
        for drcDir in parentDirs:
            sKeyIter = drcDir.listChildDbNodes(recursive=True, noVersions=True,
                                               asDict=True, keyField="file").iterkeys()
            sAllDbPathList.extend(sKeyIter)

    damEntityList = []
    numEntity = len(sgEntityList)
    for i, sgEntity in enumerate(sgEntityList):

        sEntityName = sgEntity["code"]
        damEntity = None

        print "{}/{} - loading {}".format(i + 1, numEntity, sEntityName)

        try:
            damEntity = EntityCls(proj, name=sEntityName)
            sDirPath = damEntity.getPath("public", "entity_dir")
            bExists = osp.exists(sDirPath)

            if update:
                if (not bExists):
                    continue

                if not parentDirs:
                    entityDir = library._weakDir(sDirPath, dbNode=False)
                    sKeyIter = entityDir.listChildDbNodes(recursive=True, noVersions=True,
                                                          asDict=True, keyField="file").iterkeys()
                    sAllDbPathList.extend(sKeyIter)

            elif bExists:
                continue

        except Exception as e:
            sErrorMsg = toStr(e)
            print "{}: {}".format(sEntityName, sErrorMsg)
            yield sEntityName, sErrorMsg
        else:
            damEntityList.append(damEntity)

    absToDbPath = library.absToDbPath
    def pathInDb(sAbsPath):
        bFound = True
        sDbPath = absToDbPath(sAbsPath)
        try:
            sAllDbPathList.remove(sDbPath)
        except ValueError:
            bFound = False
        return bFound

    numEntity = len(damEntityList)
    for i, damEntity in enumerate(damEntityList):

        sMissingPathList = []

        print "{}/{} - scanning {}".format(i + 1, numEntity, sEntityName)

        try:
            sMissingPathList = damEntity.createDirsAndFiles(dryRun=True, log=False,
                                                            checkDb=False)
            bNoDbError = True
            if bNoDbError:
                sMissingPathList = list(p for p in sMissingPathList if not pathInDb(p))
            else:
                sPathInDbList = list(p for p in sMissingPathList if pathInDb(p))
                if sPathInDbList:
                    sFilenames = "\n    ".join(osp.basename(p) for p in sPathInDbList)
                    sMsg = "{} files already exists in DB: {}".format(len(sPathInDbList),
                                                                      "\n    " + sFilenames)
                    raise EnvironmentError(sMsg)

        except Exception as e:
            sErrorMsg = toStr(e)
            print "{}: {}".format(sEntityName, sErrorMsg)
            yield sEntityName, sErrorMsg
        else:
            if sMissingPathList:
                yield damEntity, sMissingPathList

@setWaitCursor
@timer
def listMissingPathItems(rootDirList, update=False):

    missingPathItems = []

    proj = rootDirList[0].library.project

    assetItems = []
    astTypeItems = []
    shotItems = []
    sequenceItems = []
    for drcDir in rootDirList:

        drcLib = drcDir.library
        bAsset = (drcLib.name == "asset")
        bShot = (drcLib.name == "shot")
        pathData = proj.dataFromPath(drcDir)
#        print pathData

        sEntityName = pathData.get("name")
        if not sEntityName:
            if bAsset:
                sAstType = pathData.get("assetType")
                if sAstType:
                    sSgAstType = proj.getVar(sAstType, "sg_type", default="")
                    if sSgAstType:
                        astTypeItems.append((sSgAstType, drcDir))
            elif bShot:
                    sSeqCode = pathData.get("sequence")
                    if sSeqCode:
                        sequenceItems.append((sSeqCode, drcDir))
        elif update:
            if bAsset:
                assetItems.append((sEntityName, drcDir))
            elif bShot:
                shotItems.append((sEntityName, drcDir))

    astFilters = []
    astTypeDirs = None
    if assetItems:
        astFilters = [["code", "in", tuple(s for s, _ in assetItems)]]
    elif astTypeItems:
        astFilters = [["sg_asset_type", "in", tuple(s for s, _ in astTypeItems)]]
        astTypeDirs = tuple(o for _, o in astTypeItems)

    shotFilters = []
    sequenceDirs = None
    if shotItems:
        shotFilters = [["code", "in", tuple(s for s, _ in shotItems)]]
    elif sequenceItems:
        shotFilters = [["sg_sequence.Sequence.code", "in", tuple(s for s, _ in sequenceItems)]]
        sequenceDirs = tuple(o for _, o in sequenceItems)


    if astFilters:

        sgAstList = proj.listAllSgAssets(includeOmitted=inDevMode(), moreFilters=astFilters)
    #    allSgAstList.append({"code":"chfjhgrjlkhdjtr"})
        print "Assets:", len(sgAstList)

        missingPathItems.extend(iterMissingPathItems(proj, "asset", sgAstList,
                                                     astTypeDirs, update=update))

    if shotFilters:

        sgShotList = proj.listAllSgShots(includeOmitted=inDevMode(), moreFilters=shotFilters)
        print "Shots:", len(sgShotList)

        missingPathItems.extend(iterMissingPathItems(proj, "shot", sgShotList,
                                                     sequenceDirs, update=update))

    return missingPathItems

def initProject(sProjName=""):

    sProject = os.environ["DAVOS_INIT_PROJECT"] if not sProjName else sProjName
    proj = DamProject(sProject)
    print sProject.center(80, "-")

    return proj

def launch(rootDirList, update=False, dryRun=True, project="", dialogParent=None):

    global TREE_ITEM_DCT
    TREE_ITEM_DCT = {}

    app = qtGuiApp()
    if not app:
        app = QtGui.QApplication(sys.argv)

    proj = initProject(project)

    dlg = QuickTreeDialog(dialogParent)
    treeWdg = dlg.treeWidget
    treeWdg.setHeaderLabels(("Entity Name", "Infos"))

    missingPathItems = listMissingPathItems(rootDirList, update=update)

    badEntityList = []
    treeDataList = []
    for damEntity, sMissingPaths in missingPathItems:

        if isinstance(damEntity, basestring):
            p = pathJoin("Errors", damEntity)
            badEntityList.append({"path":p, "texts":[damEntity, sMissingPaths],
                                  "flags":Qt.ItemIsEnabled,
                                  "roles":{Qt.ForegroundRole:(1, QtGui.QBrush(Qt.red))}
                                })
            continue

        drcLib = proj.getLibrary("public", damEntity.libraryName)
        sLibPath = drcLib.absPath()
        sEntityTitle = damEntity.sgEntityType + 's'

        sEntityPath = damEntity.getPath("public")
        sEntiTreePath = re.sub("^" + sLibPath, sEntityTitle, sEntityPath)

        roleData = {Qt.UserRole:(0, damEntity)}
        treeDataList.append({"path":sEntiTreePath, "flags":None, "roles":roleData})

        sTreePathList = tuple(re.sub("^" + sLibPath, sEntityTitle, p)
                              for p in sMissingPaths)

        tree = OrderedTree.fromPaths(sTreePathList)

        for sTreePath in tree.iterPaths(rootPath=sEntiTreePath):
            treeDataList.append({"path":sTreePath, "flags":Qt.NoItemFlags})

    treeWdg.createTree(badEntityList)

    treeWdg.defaultFlags |= Qt.ItemIsTristate
    treeWdg.defaultRoles = {Qt.CheckStateRole:(0, Qt.Unchecked)}
    treeWdg.createTree(treeDataList)

    for i in xrange(treeWdg.topLevelItemCount()):
        treeWdg.topLevelItem(i).setExpanded(True)

    dlg.show()

    while True:

        bOk = dlg.exec_()
        if not bOk:
            return

        bApply = False

        flags = (QTreeWidgetItemIterator.Checked | QTreeWidgetItemIterator.Enabled)
        treeIter = QTreeWidgetItemIterator(treeWdg, flags)
        damEntities = tuple(it.value().data(0, Qt.UserRole) for it in treeIter)
        damAssets = tuple(e for e in damEntities if isinstance(e, DamAsset))
        damShots = tuple(e for e in damEntities if isinstance(e, DamShot))
        if damAssets or damShots:

            sMsg = "Create directories and files for:\n"
            if damAssets:
                sMsg += "\n     - {} Assets".format(len(damAssets))

            if damShots:
                sMsg += "\n     - {} Shots".format(len(damShots))

            sConfirm = confirmDialog(title="WARNING !",
                                     message=sMsg,
                                     button=("Yes", "No"),
                                     defaultButton="No",
                                     cancelButton="No",
                                     dismissString="No",
                                     icon="warning",
                                    )

            if sConfirm == "Yes":
                bApply = True
                break

    if bApply:

        astDirList = len(damEntities) * [None]

        for i, damEntity in enumerate(damEntities):
            if not damEntity:
                continue
            damEntity.createDirsAndFiles(dryRun=dryRun, checkDb=False)
            astDirList[i] = damEntity.getResource("public", "entity_dir")

        for astDir in astDirList:
            if astDir:
                astDir.setSyncRules([])

def loadTreeItem(parent, sItemPath, sTextList, flags=None, userData=None, **kwargs):

    global TREE_ITEM_DCT

    item = TreeItem(parent, sTextList, **kwargs)
    TREE_ITEM_DCT[sItemPath] = item

    if flags is not None:
        item.setFlags(flags)

    if userData is not None:
        item.setData(0, Qt.UserRole, userData)

    return item

def createFromCsv(sEntityType, sCsvFilePath, project="", **kwargs):

    if sEntityType == "asset":
        sEntityFields = ("Asset Name", "asset name")
        entityCls = DamAsset
    elif sEntityType == "shot":
        sEntityFields = ("Shot Code", "shot code")
        entityCls = DamShot
    else:
        raise ValueError("Invalid entity type: '{}'".format(sEntityType))

    sProject = os.environ["DAVOS_INIT_PROJECT"] if not project else project
    proj = DamProject(sProject)
    print sProject.center(80, "-")

    iMaxCount = kwargs.get("maxCount", -1)

    with open(sCsvFilePath, 'rb') as csvFile:

        dialect = csv.Sniffer().sniff(csvFile.read(4096))
        csvFile.seek(0)

        reader = csv.reader(csvFile, dialect)

        iNameColumn = -1
        iHeaderRow = 0

        for row in reader:

            bFound = False
            for sField in sEntityFields:
                try:
                    iNameColumn = row.index(sField)
                except ValueError:
                    pass
                else:
                    bFound = True
                    break

            if bFound:
                break

            iHeaderRow += 1

        assert iNameColumn != -1, 'Asset names missing from "{}" !'.format(sCsvFilePath)

        csvFile.seek(0)
        for _ in xrange(iHeaderRow + 1):
            reader.next()

        sEntityList = []
        damEntityList = []
        sErrorList = []
        for row in reader:

            sEntityName = row[iNameColumn]
            if sEntityName in sEntityList:
                continue

            sEntityList.append(sEntityName)

            try:
                assertChars(sEntityName, r'[\w]')
            except AssertionError, e1:
                sErrorList.append(toStr(e1))
                continue

            try:
                damEntity = entityCls(proj, name=sEntityName)
            except Exception, e2:
                sErrorList.append(toStr(e2))
                continue

            print sEntityName
            damEntityList.append(damEntity)

        if sErrorList:
            raise RuntimeError("\n".join(sErrorList))

    count = 0
    for damEntity in damEntityList:

        if count == iMaxCount:
            break

        if damEntity.createDirsAndFiles(**kwargs):
            count += 1

    sCreated = "will create" if kwargs.get("dryRun") else "created"
    print "{} asset directories {}.".format(count, sCreated)
