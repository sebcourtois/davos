
import re
import os
import os.path as osp

from PySide.QtGui import QFileDialog

from pytd.gui.itemviews.basecontextmenu import BaseContextMenu
from pytd.gui.dialogs import confirmDialog, promptDialog


from pytd.util.logutils import logMsg
from pytd.util.fsutils import  pathSuffixed, pathJoin
# from pytd.util.logutils import forceLog
from pytd.util.sysutils import toStr#, hostApp
from pytd.util.qtutils import setWaitCursor
from pytd.util.fsutils import topmostFoundDir
from pytd.util.sysutils import hostApp

from davos.gui.utils import choosePackages
from davos.core.drctypes import DrcFile, DrcPack
from davos.core.damtypes import DamAsset

from davos.tools import create_dirs_n_files


class BrowserContextMenu(BaseContextMenu):

    def __init__(self, parentView):
        super(BrowserContextMenu, self).__init__(parentView)

    def getActionTargets(self):

        view = self.view
        model = view.model()

        selectedItems = BaseContextMenu.getActionTargets(self)
        if not selectedItems:
            viewRootItem = model.itemFromIndex(view.rootIndex())
            if viewRootItem:
                selectedItems.append(viewRootItem)

        return selectedItems

    def getActionsConfig(self):

        # proj = self.model().metamodel

        actionsCfg = (
        { "label":"Refresh"             , "menu": "Main"    , "fnc":self.refreshItems               },

        { "label":"separator"           , "menu": "Main"    , "dev":False                           },
        { "label":"View (Read-only)"    , "menu": "Main"    , "fnc":self.openFile, "history":True   },
        { "label":"Import"              , "menu": "Main"    , "fnc":self.importFiles, "apps":["maya"]
                                        , "history":True},
        { "label":"Load References"     , "menu": "Main"    , "fnc":self.setMayaLoadReferences
                                        , "apps":["maya"], "checkable":True, "dev":False
                                        , "upd":self.updLoadReferencesAction},

        { "label":"separator"           , "menu": "Main"},
        { "label":"Edit"                , "menu": "Main"    , "fnc":self.editFile, "history":True    },
        { "label":"Publish..."          , "menu": "Main"    , "fnc":self.doPublish , "history":True  },

        { "label":"Off"                 , "menu": "Set Lock", "fnc":self.setFilesLocked, "args":[False]},
        { "label":"On"                  , "menu": "Set Lock", "fnc":self.setFilesLocked, "args":[True] },
        { "label":"Break"               , "menu": "Set Lock", "fnc":self.breakFilesLock, "dev":True    },
        { "label":"separator"           , "menu": "Main"},

        { "label":"Shotgun Page"        , "menu": "Go To"   , "fnc":self.showShotgunPage                },
        { "label":"Private Location"    , "menu": "Go To"   , "fnc":self.showPrivateLocation            },
        { "label":"Public Location"     , "menu": "Go To"   , "fnc":self.showLocation    , "dev":True   },

        { "label":"Custom Folder"       , "menu": "Add New"  , "fnc":self.createNewDirectory            },
        { "label":"Custom Asset"        , "menu": "Add New"  , "fnc":self.createNewAsset , "dev":True   },

        { "label":"Add New Entity Folder...", "menu": "Shotgun", "fnc":self.createDirsAndFiles, "kwargs":{"update":False}},
        { "label":"Update Entity Folders..." , "menu": "Shotgun", "fnc":self.createDirsAndFiles , "kwargs":{"update":True}},

        { "label":"Make Private Folder"     , "menu": "Advanced", "fnc":self.createPrivateDirs  , "dev":False  },
        { "label":"Update To Latest Version", "menu": "Advanced", "fnc":self.updateToLatest     , "dev":False  },
        { "label":"Break Lock"              , "menu": "Advanced", "fnc":self.breakFilesLock     , "dev":False  },
        { "label":"separator"           , "menu": "Advanced"    },
        { "label":"Remove Selected"     , "menu": "Advanced", "fnc":self.removeItems        , "dev":True},
        { "label":"Make Shotgun Version", "menu": "Advanced", "fnc":self.publishSgVersions  , "dev":True},

        { "label":"separator"           , "menu": "Main"},
        { "label":"Log Data"            , "menu": "DrcEntry", "fnc":self.logData            , "dev":True},
#        { "label":"Fix Not Up-to-date"  , "menu": "DrcEntry", "fnc":self.fixNotUpToDate     , "dev":True},

        { "label":"Log Data"            , "menu": "DbNode"  , "fnc":self.logDbNodeData      , "dev":True},
        { "label":"Delete"              , "menu": "DbNode"  , "fnc":self.deleteDbNode       , "dev":True},
        )

        return actionsCfg

    def updLoadReferencesAction(self, action, *itemList, **kwargs):
        proj = self.model()._metamodel
        action.setChecked(proj.mayaLoadReferences)

    def setMayaLoadReferences(self, *itemList, **kwargs):
        proj = self.model()._metamodel
        proj.mayaLoadReferences = kwargs["checked"]

    setMayaLoadReferences.act_on_types = ("?rcFile",)

    def editFile(self, *itemList):

        proj = self.model()._metamodel

        try:
            pubFile = itemList[-1]._metaobj
            pubFile.edit(openFile=True, existing="choose", prompt=True,
                         addToRecent=True)
        finally:
            proj.mayaLoadReferences = True

    editFile.act_on_types = ("?rcFile",)

    def openFile(self, *itemList):

        proj = self.model()._metamodel

        try:
            drcEntry = itemList[-1]._metaobj
            drcEntry.openIt(prompt=True, addToRecent=True)
        finally:
            proj.mayaLoadReferences = True

    openFile.act_on_types = ("?rcFile",)

    def importFiles(self, *itemList):

        proj = self.model()._metamodel

        try:
            if not hostApp():
                raise AssertionError("You can only import from inside another application.")

            drcFileList = tuple(item._metaobj for item in itemList)

            if len(drcFileList) > 1:
                for drcFile in drcFileList:
                    try:
                        drcFile.importIt()
                    except Exception as e:
                        sResult = confirmDialog(title='SORRY !',
                                                message=toStr(e),
                                                button=["Continue", "Abort"],
                                                defaultButton="Continue",
                                                cancelButton="Abort",
                                                dismissString="Abort",
                                                icon="critical")
                        if sResult == "Abort":
                            break
                        else:
                            continue
            else:
                drcFileList[0].importIt()
        finally:
            proj.mayaLoadReferences = True

    importFiles.act_on_types = ("?rcFile",)

    def setFilesLocked(self, bLock, *itemList):

        rcFileList = (item._metaobj for item in itemList)

        sAction = "Lock" if bLock else "Unlock"

        for rcFile in rcFileList:
            rcFile.refresh()
            if rcFile.setLocked(bLock):
                logMsg('{} {}.'.format(sAction + "ed", rcFile))

        return True

    setFilesLocked.act_on_types = ("?rcFile", "?rcPack")

    def breakFilesLock(self, *itemList):

        proj = self.model()._metamodel

        curUser = proj.loggedUser().infos
        sSgUser = curUser["sg_user"]["name"].lower()
        sSgRank = sSgUser.split(" ")[-1]
        bCanDoIt = (sSgUser == "development team") or (sSgRank in ("lead", "prod"))
        if not bCanDoIt:
            confirmDialog(title='WARNING !',
                          message="You are not allowed to break other user's lock.",
                          button=['OK'],
                          defaultButton='OK',
                          cancelButton='OK',
                          dismissString='OK',
                          icon="warning")
            return

        rcFileList = tuple(item._metaobj for item in itemList)
        if not rcFileList:
            return

        sConfirm = confirmDialog(title='DO YOU WANT TO...',
                                 message="...BREAK LOCK on selected files ?",
                                 button=['OK', 'Cancel'],
                                 defaultButton='Cancel',
                                 cancelButton='Cancel',
                                 dismissString='Cancel',
                                 icon="question")
        if sConfirm == 'Cancel':
            logMsg("Cancelled !", warning=True)
            return

        for rcFile in rcFileList:
            rcFile.refresh()
            if rcFile.setLocked(False, force=True):
                logMsg('{} {}.'.format("Lock broken:", rcFile))

    breakFilesLock.act_on_types = ("?rcFile", "?rcPack")

    def publishSgVersions(self, *itemList):

        versionFiles = list(item._metaobj for item in itemList)
        self.model()._metamodel.publishSgVersions(versionFiles)

    publishSgVersions.act_on_types = ("?rcFile",)

    @setWaitCursor
    def refreshItems(self, *itemList, **kwargs):

        for item in itemList:
            item._metaobj.refresh(children=True)

#         proj = self.model()._metamodel
#         for lib in proj.loadedLibraries.itervalues():
#             print ""
#             for d in lib._cachedEntries.iteritems():
#                 print d

        return

    def removeItems(self, *itemList):

        entryList = tuple(item._metaobj for item in itemList)

        sEntryList = "\n    " .join(entry.name for entry in entryList)

        sMsg = u'Are you sure you want to DELETE these resources: \n\n    ' + sEntryList

        sConfirm = confirmDialog(title='WARNING !',
                                 message=sMsg,
                                 button=['OK', 'Cancel'],
                                 defaultButton='Cancel',
                                 cancelButton='Cancel',
                                 dismissString='Cancel',
                                 icon="warning")

        if sConfirm == 'Cancel':
            logMsg("Cancelled !", warning=True)
            return

        if len(entryList) > 1:
            for entry in entryList:

                try:
                    entry.sendToTrash()
                except Exception, e:
                    sResult = confirmDialog(title='SORRY !',
                                            message=toStr(e),
                                            button=["Continue", "Abort"],
                                            defaultButton="Continue",
                                            cancelButton="Abort",
                                            dismissString="Abort",
                                            icon="critical")
                    if sResult == "Abort":
                        return
                    else:
                        continue
        else:
            entryList[0].sendToTrash()


    def doPublish(self, *itemList):

        item = itemList[-1]
        pubEntry = item._metaobj
        proj = self.model()._metamodel

        if isinstance(pubEntry, DrcFile):

            try:
                pubEntry.assertFreeToPublish()
            except EnvironmentError as e:
                confirmDialog(title='SORRY !',
                              message="Publishing not allowed:\n\n" + toStr(e),
                              button=["OK"],
                              icon="critical")
                return

            sAbsPath = pubEntry.absPath()
            if proj.isEditableResource(sAbsPath):

                if hostApp() == "maya":
                    sExt = osp.splitext(sAbsPath)[-1]
                    if sExt in (".ma", ".mb"):
                        raise EnvironmentError("Please, publish from integrated 'Davos' menu.")

                self.__publishEditedVersion(pubEntry)
            else:
                self.__publishRegularVersion(pubEntry)
        else:
            self.__publishFiles(pubEntry)

    doPublish.act_on_types = ("?rcFile", "?rcPack", "?rcDir")

    def __publishEditedVersion(self, pubFile):

        if not isinstance(pubFile, DrcFile):
            raise TypeError('A {} cannot be published.'.format(type(pubFile).__name__))

        sSrcFilePath = self.chooseEditedVersion(pubFile)
        if not sSrcFilePath:
            logMsg("Cancelled !", warning=True)
            return

        proj = self.model()._metamodel
        proj.publishEditedVersion(sSrcFilePath)

    def chooseEditedVersion(self, pubFile):

        privDir = pubFile.getPrivateDir()
        if not privDir:
            raise RuntimeError('Could not find the private directory !')

        sNameFilter = pathSuffixed(pubFile.nextVersionName(), '*').replace(' ', '?')
        sSrcFilePath, _ = QFileDialog.getOpenFileName(self.view,
                                                      "Select a file to publish...",
                                                      privDir.absPath(),
                                                      sNameFilter)
        return sSrcFilePath

    def __publishRegularVersion(self, pubFile):

        sSrcFilePath = self.chooseRegularVersion(pubFile)
        if not sSrcFilePath:
            logMsg("Cancelled !", warning=True)
            return

        pubFile.publishVersion(sSrcFilePath, autoLock=True)

    def chooseRegularVersion(self, rcEntry):

        proj = rcEntry.library.project
        curPrivDir = rcEntry.getPrivateDir(weak=True)
        sStartDirPath = topmostFoundDir(curPrivDir.absPath())

        sPrevSrcPath = osp.dirname(rcEntry.sourceFile)
        if sPrevSrcPath:
            sFoundDirPath = ""
            prevSrcLib = proj.libraryFromPath(sPrevSrcPath, anyUser=True)
            if not prevSrcLib:
                sFoundDirPath = topmostFoundDir(sPrevSrcPath)
            else:
                curSrcLib = curPrivDir.library
                if curSrcLib.owner == prevSrcLib.owner:
                    sFoundDirPath = topmostFoundDir(sPrevSrcPath)
            if sFoundDirPath:
                sStartDirPath = sFoundDirPath

        if isinstance(rcEntry, DrcPack):
            sNewVersPath = choosePackages(self.view, "Select a package to publish...",
                                           sStartDirPath, selectMode="single")
        elif isinstance(rcEntry, DrcFile):
            sExt = osp.splitext(rcEntry.name)[1]
            sNewVersPath = QFileDialog.getOpenFileName(self.view,
                                                       "Select a file to publish...",
                                                       sStartDirPath,
                                                       "File (*{})".format(sExt))[0]
        else:
            raise TypeError("Sorry, cannot publish a {}.".format(type(rcEntry)))

        return sNewVersPath

    def __publishFiles(self, pubDir):

        if not pubDir.freeToPublish():
            confirmDialog(title='SORRY !',
                          message="You can't add new files here.",
                          button=["OK"],
                          icon="information")
            return

        sRes = confirmDialog(title="DO YOU WANT TO...",
                                 message="publish ?",
                                 button=["Files", "Packages", "Cancel"],
                                 defaultButton="Cancel",
                                 cancelButton="Cancel",
                                 dismissString="Cancel",
                                 icon="question")
        if sRes == "Cancel":
            logMsg("Canceled !", warning=True)
            return
        elif sRes == "Files":
            sSrcPathList = self.chooseFiles(pubDir)
        elif sRes == "Packages":
            sSrcPathList = self.choosePacks(pubDir)

        if not sSrcPathList:
            logMsg("No {} selected: Canceled.".format(sRes.lower()), warning=True)
            return

        pubDir._publishFiles(sSrcPathList, autoLock=True, autoUnlock=True)

    def chooseFiles(self, pubDir):

        sStartDirPath = topmostFoundDir(pubDir.getHomonym("private", weak=True).absPath())
        sFilePathList, _ = QFileDialog.getOpenFileNames(self.view,
                                                        "Select files to publish...",
                                                        sStartDirPath,
                                                        "Files (*.*)")
        return sFilePathList

    def choosePacks(self, pubDir):

        sStartDirPath = topmostFoundDir(pubDir.getHomonym("private", weak=True).absPath())
        sPackPathList = choosePackages(self.view, "Select packages to publish...",
                                       sStartDirPath, selectMode="multi")
        return sPackPathList

    def createNewDirectory(self, *itemList):

        item = itemList[-1]
        pubDir = item._metaobj
        #proj = self.model()._metamodel

        if not pubDir.freeToPublish():
            confirmDialog(title='SORRY !',
                          message="You can't add new directories here.",
                          button=["OK"],
                          icon="information")
            return

        result = promptDialog(title='Please...',
                            message='Directory Name: ',
                            button=['OK', 'Cancel'],
                            defaultButton='OK',
                            cancelButton='Cancel',
                            dismissString='Cancel',
                            scrollableField=True,
                            )

        if result == 'Cancel':
            logMsg("Cancelled !" , warning=True)
            return

        sDirName = promptDialog(query=True, text=True)
        if not sDirName:
            return

        os.mkdir(pathJoin(pubDir.absPath(), sDirName.strip().replace(" ", "_")))
        pubDir.refresh(children=True)

    createNewDirectory.act_on_types = ("?rcDir",)

    def createDirsAndFiles(self, *itemList, **kwargs):

        drcDirList = tuple(item._metaobj for item in itemList)

        create_dirs_n_files.launch(drcDirList, dryRun=False, dialogParent=self.view, **kwargs)

    createDirsAndFiles.act_on_types = ("?rcDir",)

    def showShotgunPage(self, *itemList):

        item = itemList[-1]
        drcEntry = item._metaobj

        damEntity = drcEntry.getEntity(fail=True)
        damEntity.showShotgunPage()

    def showPrivateLocation(self, *itemList):

        item = itemList[-1]
        drcEntry = item._metaobj

        if isinstance(drcEntry, DrcFile):
            drcEntry.getPrivateFile(weak=True).showInExplorer()
        else:
            drcEntry.getHomonym("private", weak=True).showInExplorer(select=True)

    def showLocation(self, *itemList):

        item = itemList[-1]
        drcEntry = item._metaobj

        if drcEntry.isPublic():
            sMsg = u"Go to PUBLIC location of {} !?".format(drcEntry.name)
            sConfirm = confirmDialog(title='WARNING !',
                                     message=sMsg,
                                     button=['OK', 'Cancel'],
                                     defaultButton='Cancel',
                                     cancelButton='Cancel',
                                     dismissString='Cancel',
                                     icon="warning")

            if sConfirm == 'Cancel':
                logMsg("Cancelled !", warning=True)
                return

        drcEntry.showInExplorer(select=True)

    def logDbNodeData(self, *itemList):

        for item in itemList:
            item._metaobj._dbnode.logData()

    def deleteDbNode(self, *itemList):

        entryList = []
        msg = ""
        for item in itemList:
            entry = item._metaobj
            dbNode = entry._dbnode
            if dbNode:
                r = dbNode.dataRepr("file")
                r = re.sub(r"[\s{}]", "", r)
                msg += (r + "\n")
                entryList.append(entry)

        sMsg = u'Are you sure you want to DELETE these db nodes:\n\n' + msg

        sConfirm = confirmDialog(title='WARNING !',
                                 message=sMsg,
                                 button=['OK', 'Cancel'],
                                 defaultButton='Cancel',
                                 cancelButton='Cancel',
                                 dismissString='Cancel',
                                 icon="warning")

        if sConfirm == 'Cancel':
            logMsg("Cancelled !", warning=True)
            return

        for entry in entryList:
            entry.deleteDbNode()

    def createNewAsset(self, *itemList):

        item = itemList[-1]
        drcDir = item._metaobj

        library = drcDir.library
        if library.sectionName != "asset_lib":
            raise RuntimeError("Cannot create new asset under '{}'"
                               .format(library.sectionName))

        proj = library.project

        sSection = drcDir.name
        if not proj._confobj.hasSection(sSection):
            raise RuntimeError("No such asset type configured: '{}'."
                               .format(sSection))

        if not proj._confobj.getVar(sSection, "template_dir", ""):
            raise RuntimeError("No template configured for '{}'".format(sSection))

        result = promptDialog(title='Please...',
                              message='Entity Name: ',
                              button=['OK', 'Cancel'],
                              defaultButton='OK',
                              cancelButton='Cancel',
                              dismissString='Cancel',
                              scrollableField=True,
                              text=sSection + "_"
                              )

        if result == 'Cancel':
            logMsg("Cancelled !" , warning=True)
            return

        sEntityName = promptDialog(query=True, text=True)
        if not sEntityName:
            return

        damAst = DamAsset(proj, name=sEntityName, assetType=sSection)
        if damAst.assetType != sSection:
            raise ValueError("Bad asset type: '{}' ! Expected '{}'."
                             .format(damAst.assetType, sSection))

        damAst.createDirsAndFiles(dryRun=False)
        astDir = damAst.getResource("public", "entity_dir")
        if astDir:
            astDir.parentDir().refresh(children=True)
            astDir.setSyncRules(astDir.syncRules)

    createNewAsset.act_on_types = ("?rcDir",)

    def createPrivateDirs(self, *itemList):

        entryList = tuple(item._metaobj for item in itemList)

        for drcDir in entryList:
            drcDir.getHomonym("private", create=True)

    createPrivateDirs.act_on_types = ("?rcDir",)

    def updateToLatest(self, *itemList):

        drcFileList = tuple(item._metaobj for item in itemList)
        for drcFile in drcFileList:
            drcFile.updateToLatestVersion(prompt=True)

    updateToLatest.act_on_types = ("?rcFile", "?rcPack")

    def logData(self, *itemList):

        for item in itemList:
            print item._metaobj
            item._metaobj.logData()

#    def fixNotUpToDate(self, *itemList):
#
##        proj = self.model()._metamodel
#
##        if proj.name != "zombtest":
##            raise EnvironmentError("No allowed in project: '{}'".format(proj.name))
#
#        for item in itemList:
#
#            drcFile = item._metaobj
#            fsMTime = drcFile.getPrpty("fsMtime")
#            drcFile._setPrpty("dbMtime", fsMTime)
#            drcFile.refresh()

