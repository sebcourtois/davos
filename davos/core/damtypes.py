
import os
import os.path as osp
import re
from fnmatch import fnmatch
from collections import OrderedDict

from pytd.util.fsutils import iterPaths, ignorePatterns, copyFile, pathNorm
from pytd.util.fsutils import pathRedir, pathEqual
from pytd.util.external import parse
from pytd.util.sysutils import qtGuiApp, argToTuple
from pytd.util.strutils import assertChars
from pytd.util.logutils import logMsg

from davos.core.drctypes import DrcFile

class DamUser(object):

    def __init__(self, proj, userData):

        self.loginName = userData["login"]
        self.name = userData.get("name", self.loginName)
        self.infos = userData.copy()

class DamEntity(object):

    parentEntityAttr = "parent"
    nameFormat = "{baseName}"
    sgEntityType = "Entity"

    def __init__(self, proj, **kwargs):

        self.project = proj

        sEntityName = kwargs["name"]
        self.confSection = kwargs.get("section", "")

        cls = self.__class__

        nameParts = cls.getNameParts(sEntityName)

        sParentAttr = cls.parentEntityAttr
        sParentName = kwargs.get(sParentAttr, "")
        if sParentAttr in nameParts.named.keys():
            if not sParentName:
                sParentName = nameParts[sParentAttr]
            else:
                sParsedName = nameParts[sParentAttr]
                if sParentName != sParsedName:
                    msg = "Bad '{}' arg: '{}'. Must match the name prefix: '{}'."
                    raise ValueError(msg.format(sParentAttr, sParentName, sParsedName))

        self.name = sEntityName

        for sAttr, value in nameParts.named.iteritems():
            setattr(self, sAttr, value)

    def getRcFile(self, sSpace, sRcName, **kwargs):

        bWeak = kwargs.pop("weak", False)
        bFail = kwargs.pop("fail", False)
        bCreate = kwargs.pop("create", False)
        if bCreate:
            bWeak = True
            kwargs.update(dbNode=True)

        if bWeak:
            try:
                sRcPath = self.getPath(sSpace, pathVar=sRcName)
            except AttributeError:
                sMsg = "{} has no such resource: '{}' !".format(self, sRcName)
                if bFail:
                    raise EnvironmentError(sMsg)
                logMsg(sMsg, warning=True)
                return None

            rcFile = self.getLibrary(sSpace)._weakFile(sRcPath, **kwargs)
            if not bCreate:
                return rcFile

            if rcFile.exists():
                return rcFile

            dbNode = rcFile._dbnode
            if dbNode:
                sMsg = "File already declared in DB: '{}'.".format(rcFile.absPath())
                raise EnvironmentError(sMsg + "\n{}".format(dbNode.dataRepr()))

            parentDir = rcFile.parentDir()
            if not parentDir.exists():
                os.makedirs(parentDir.absPath())

            open(rcFile.absPath(), "w+").close()
            rcFile.refresh(simple=True, dbNode=False)

        else:
            rcFile = self.getResource(sSpace, sRcName, isFile=True, fail=bFail, **kwargs)

        return rcFile

    def getResource(self, sSpace, sRcName="entity_dir", **kwargs):

        bFail = kwargs.pop("fail", False)
        bFile = kwargs.pop("isFile", False)

        try:
            sRcPath = self.getPath(sSpace, pathVar=sRcName)
        except AttributeError:
            sMsg = "{} has no such resource: '{}' !".format(self, sRcName)
            if bFail:
                raise EnvironmentError(sMsg)
            logMsg(sMsg, warning=True)
            return None

        proj = self.project
        library = self.getLibrary(sSpace)

        drcEntry = proj.entryFromPath(sRcPath, library=library, **kwargs)
        if bFile and drcEntry and (not isinstance(drcEntry, DrcFile)):
            drcEntry = None

        if bFail and (not drcEntry):
            sMsg = "No such {}: '{}'".format("file" if bFile else "resource", sRcPath)
            raise EnvironmentError(sMsg)

        return drcEntry

    def getPath(self, sSpace, pathVar="entity_dir", **kwargs):

        moreTokens = kwargs.pop("tokens", None)
        tokens = vars(self)
        if moreTokens:
            tokens = tokens.copy()
            tokens.update((k, v) for k, v in moreTokens.iteritems() if k not in tokens)

        return self.project.getPath(sSpace, self.confSection, pathVar, tokens=tokens, **kwargs)

    def getTemplatePath(self, pathVar="entity_dir", **kwargs):
        return self.project.getTemplatePath(self.confSection, pathVar=pathVar, **kwargs)

    def resourceFromPath(self, sEntryPath):

        proj = self.project

        drcEntry = proj.entryFromPath(sEntryPath, dbNode=False)
        if not drcEntry:
            return "", ""

        if drcEntry.isPublic():
            pubEntry = drcEntry
        else:
            pubEntry = drcEntry.getPublicFile(fail=True, dbNode=False)

        sPublicPath = pubEntry.absPath()

        pathIter = proj.iterRcPaths("public", self.confSection, tokens=vars(self))
        for sVar, sPath in pathIter:
            if pathEqual(sPath, sPublicPath):
                return sVar, sPath

    def parentEntity(self):
        return getattr(self, self.__class__.parentEntityAttr)

    def createDirsAndFiles(self, sSpace="public", **kwargs):

        bDryRun = kwargs.pop("dryRun", True)
        bCheckDb = kwargs.pop("checkDb", True)
        bLog = kwargs.pop("log", True)
        bLoadDbNodes = kwargs.pop("loadDbNodes", True)

        sEntityName = self.name

        library = self.getLibrary(sSpace)

        cls = self.__class__
        cls.assertNameParts(cls.getNameParts(sEntityName))

        sTemplatePath = self.getTemplatePath()
        if not sTemplatePath:
            raise EnvironmentError("{} has NO template configured.".format(self))

        sDestPathList = []

        bNewEntity = False
        sEntityDirPath = self.getPath(sSpace)
        entityDir = library._weakDir(sEntityDirPath, dbNode=False)

        if not osp.exists(sEntityDirPath):

            dbNode = entityDir.loadDbNode()
            if dbNode:
                sMsg = """{}'s directory already exists in DB: \n{}"""
                raise RuntimeError(sMsg.format(self, dbNode.dataRepr()))

            bNewEntity = True
            if not bDryRun:
                os.makedirs(sEntityDirPath)

                entityDir.refresh(simple=True, dbNode=False)

            sDestPathList.append(sEntityDirPath)

        if bCheckDb and bLoadDbNodes:
            entityDir.loadChildDbNodes(recursive=True, noVersions=True)

        ruledDirDct = OrderedDict()
        newDirList = []
        sSrcPathIter = iterPaths(sTemplatePath, ignoreFiles=ignorePatterns("*.db", ".*"))
        for sSrcPath in sSrcPathIter:

            sDestPath = pathRedir(sSrcPath, sTemplatePath, sEntityDirPath).format(**vars(self))

            bExists = False if bNewEntity else osp.exists(sDestPath)
            if bExists:
                continue

            bIsDir = (sSrcPath.endswith("/") or sDestPath.endswith("/"))

            if bCheckDb:
                if bIsDir:
                    sEntryType = "Directory"
                    drcEntry = library._weakDir(sDestPath, dbNode=False)
                else:
                    sEntryType = "File"
                    drcEntry = library._weakFile(sDestPath, dbNode=False)

                dbNode = drcEntry.loadDbNode(fromDb=False)
                if dbNode:
                    print "{} already exists in DB: '{}'".format(sEntryType,
                                                                 drcEntry.dbPath())
                    continue

            sDestPathList.append(sDestPath)

            bDirCreated = True
            if bIsDir:
                sDirPath = pathNorm(sDestPath)
                if not bDryRun:
                    os.makedirs(sDirPath)
            else:
                sDirPath = osp.dirname(sDestPath)
                if not osp.exists(sDirPath):
                    if not bDryRun:
                        os.makedirs(sDirPath)
                else:
                    bDirCreated = False

                if not bDryRun:
                    copyFile(sSrcPath, sDestPath, dry_run=bDryRun)

            if not bDryRun:
                drcDir = library.getEntry(sDirPath, dbNode=False)
            else:
                drcDir = library._weakDir(sDirPath, dbNode=False)

            if drcDir not in ruledDirDct:
                sSyncRuleList = []
                if bDirCreated:
                    sSyncRuleList = drcDir.getParam("default_sync_rules", None)
                    newDirList.append(drcDir)
                else:
                    dbNode = drcDir.loadDbNode(fromDb=False)
                    if dbNode:
                        drcDir.refresh(simple=True, dbNode=False)
                        sSyncRuleList = drcDir.syncRules

                if sSyncRuleList:
                    ruledDirDct[drcDir] = sSyncRuleList

        newDbNodeList = []
        for rcDir in newDirList:
            initData = rcDir.getDbNodeInitData(syncRules=False)
            newDbNodeList.append(initData)

        if newDbNodeList and (not bDryRun):
            newDbNodeList = self.project._db.createNodes(newDbNodeList)

            for dbnode in newDbNodeList:
                library._addDbNodeToCache(dbnode)

            for rcDir in newDirList:
                rcDir.refresh(simple=True, dbNode=False)

        for drcDir, sSyncRuleList in reversed(ruledDirDct.items()):
            #print drcDir, "default_sync_rules:", sSyncRuleList
            if not bDryRun:
                drcDir.setSyncRules(sSyncRuleList, applyRules=True, refresh=False)

        if bLog and sDestPathList:
            sSep = "\n    "
            sAction = "Created" if not bDryRun else "Missing"
            sMsg = '\n{} {} paths for "{}":'.format(sAction, sSpace.upper(), sEntityName)
            sMsg += sSep + sSep.join(sDestPathList)
            print sMsg, "\n"

        return sDestPathList

    @classmethod
    def assertNameParts(cls, nameParts):

        for k, v in nameParts.named.iteritems():

            if re.match("^[A-Z][a-z]", v):
                msg = ("Invalid {}: '{}'. Must NOT start with an uppercase !"
                        .format(k, v))
                raise ValueError(msg)

            if len(v) > 24:
                msg = ("Invalid {}: '{}'. Must NOT exceed 24 characters, got {} !"
                        .format(k, v, len(v)))
                raise ValueError(msg)

            assertChars(v, r"[a-zA-Z0-9]")

    @classmethod
    def getNameParts(cls, sEntityName):

        fmt = cls.nameFormat
        nameParts = parse.parse(fmt, sEntityName)
        if not nameParts:
            raise ValueError("Invalid '{}': Must match '{}' format."
                             .format(sEntityName, fmt))
        return nameParts

    def getLibrary(self, space="public"):
        return self.project.getLibrary(space, self.__class__.libraryName)

    def getSgInfo(self, fail=True):

        sgInfo = self._getSgInfo()

        if (not sgInfo) and fail:
            raise ValueError("{} NOT FOUND in Shotgun !!".format(self))

        return sgInfo

    def _getSgInfo(self):
        raise NotImplementedError("Must be implemented in sub-classes")

    def listSgTasks(self, in_sStepCodes=None, fail=False, moreFields=None, moreFilters=None):

        sStepCodes = argToTuple(in_sStepCodes)

        proj = self.project

        sgEntity = self.getSgInfo()
        sgSteps = None
        if sStepCodes:
            sgSteps = self.getSgSteps(*sStepCodes)

        sgTaskList = proj._shotgundb.getTasks(sgEntity, sgSteps,
                                              moreFields=moreFields,
                                              moreFilters=moreFilters)
        if (not sgTaskList) and fail:
            if sStepCodes:
                msg = ("<{}> No Shotgun Tasks found for given steps: {}"
                       .format(self, ", ".join(sStepCodes)))
            else:
                msg = "<{}> No Shotgun Task defined !".format(self)
            raise ValueError(msg)

        #sgTaskList.sort(key=lambda t:t['step']['list_order'])

        return sgTaskList

    def getSgSteps(self, *in_sStepCodes):

        sStepCodes = tuple(c.lower() for c in in_sStepCodes)

        sgStepIter = self.project.iterSgSteps(self.__class__.sgEntityType)

        if sStepCodes:
            return tuple(sgStep for sgStep in sgStepIter
                         if sgStep['code'].lower() in sStepCodes)
        else:
            return tuple(sgStepIter)

    def getSgTask(self, sTaskName, sStepName="", fail=False, sgEntity=None):

        shotgundb = self.project._shotgundb

        if not sgEntity:
            sgEntity = self.getSgInfo()

        sgTaskInfo = shotgundb._getTask(sgEntity, sTaskName, sStepName)
        if (not sgTaskInfo) and fail:
            sgTasks = shotgundb.getTasks(sgEntity)
            if not sgTasks:
                msg = "<{}> No Shotgun Task defined !".format(self)
            else:
                sTaskList = tuple(d["content"] for d in sgTasks)
                msg = ("<{}> No such Shotgun Task: '{}'. Are valid: {}."
                       .format(self, sTaskName, sTaskList))
            raise ValueError(msg)

        return sgTaskInfo

    def chooseSgTask(self, sStepCodes=None, fromList=None):

        in_sTaskList = fromList
        if in_sTaskList:
            in_sTaskList = tuple(s.lower() for s in in_sTaskList)

        sgTaskList = self.listSgTasks(sStepCodes, fail=True)
        if len(sgTaskList) == 1:
            taskNameOrInfo = sgTaskList[0]
        else:
            sTaskList = list(d['step']['name'] + '|' + d['content'] for d in sgTaskList)
            sgTaskDct = dict(zip(sTaskList, sgTaskList))

            if in_sTaskList:
                sTaskChoiceList = list(t for t in sTaskList if t.lower() in in_sTaskList)
                if not sTaskChoiceList:
                    raise ValueError("<{}> Unknown input tasks: {}. Are valid: {}."
                                     .format(self, in_sTaskList, sTaskList))
            else:
                sTaskChoiceList = sTaskList

            sMsg = "What was your task ?"
            if qtGuiApp():
                from PySide import QtGui
                sTaskName, bOk = QtGui.QInputDialog.getItem(None, "Make your choice !",
                                                            sMsg, sTaskChoiceList,
                                                            current=0,
                                                            editable=False)
                if not bOk:
                    raise RuntimeError("No task selected !")
            else:
                sChoiceList = ["Cancel"] + sTaskChoiceList
                for i, s in enumerate(sChoiceList):
                    sMsg += "\n{:>3} - {}".format(i, s)
                sMsg += '\n'

                iChoice = -1
                iChoiceList = range(len(sChoiceList))
                while iChoice not in iChoiceList:
                    try:
                        iChoice = int(raw_input(sMsg))
                    except ValueError:
                        iChoice = -1
                        continue

                sChoice = sChoiceList[iChoice]

                if sChoice == "Cancel":
                    raise RuntimeError("No task selected !")

                sTaskName = sChoice

            taskNameOrInfo = sgTaskDct[sTaskName]

        return taskNameOrInfo

    def findSgVersions(self, resourceName="", **kwargs):

        sgEntity = kwargs.pop("sgEntity", None)
        if sgEntity is None:
            sgEntity = self.getSgInfo()

        rcEntry = None
        if resourceName:
            rcEntry = self.getResource("public", resourceName, weak=True)

        return self.project.findSgVersions(sgEntity, rcEntry=rcEntry, **kwargs)

    def getDependencyConf(self, sDepType, sRcName=""):

        sSection = self.confSection
        depTypes = self.project.getDependencyTypes(sSection, sRcName)
        if not depTypes:
            raise EnvironmentError(u"No dependency types configured for '{}{}'."
                                   .format(sSection, "|" + sRcName if sRcName else ""))
        try:
            depConfDct = depTypes[sDepType]
        except KeyError:
            raise ValueError(u"'{}' has no such dependency type: '{}'. Are valid: {}."
                             .format(sSection, sDepType, depTypes.keys()))
        try:
            sDepDirName = depConfDct["dep_public_loc"]
        except KeyError:
            raise EnvironmentError(u"Bad '{}' config in '{}'. Missing 'dep_public_loc' key: {} !"
                                   .format(sDepType, sSection, depConfDct))

        entityDir = self.getResource("public", "entity_dir", fail=True, dbNode=False)
        pubLib = entityDir.library

        sSrcDirPath = depConfDct.get("dep_source_loc", "")
        if sSrcDirPath:
            sSpace, sSrcDirName = sSrcDirPath.split("|", 1)
            sSrcDirPath = self.getPath(sSpace, sSrcDirName)

        sDepDirPath = self.getPath("public", sDepDirName)
        pubDepDir = pubLib._weakDir(sDepDirPath, dbNode=False)

        depConfDct.update({"name":sDepType,
                           "dep_public_loc":pubDepDir,
                           "dep_source_loc":sSrcDirPath})

        return depConfDct

    def showShotgunPage(self):
        self.project._shotgundb.showInBrowser(self.getSgInfo())

    def __repr__(self):

        cls = self.__class__

        try:
            sClsName = cls.sgEntityType
            sRepr = "{}('{}')".format(sClsName, self.name)
        except AttributeError:
            sRepr = cls.__name__

        return sRepr


class DamAsset(DamEntity):

    parentEntityAttr = "assetType"
    nameFormat = "{assetType}_{baseName}_{variation}"
    sgEntityType = "Asset"
    libraryName = "asset_lib"

    def __init__(self, proj, **kwargs):
        super(DamAsset, self).__init__(proj, **kwargs)

        sAstType = self.assetType
        sAstTypeList = tuple(proj.iterAssetPrefixes())
        if sAstType not in sAstTypeList:
            raise ValueError("Unknown asset type: '{}'. Expected: {}."
                             .format(sAstType, sAstTypeList))

        if not self.confSection:
            self.confSection = proj._confobj.getSection(sAstType).name

    def iterMayaRcItems(self, **kwargs):

        sRcFilter = kwargs.get("filter", "*")

        proj = self.project

        pathIter = proj.iterRcPaths("public", self.confSection, tokens=vars(self))
        for sRcName, sPath in pathIter:
            sExt = osp.splitext(sPath)[1]
            if sExt in (".ma", ".mb"):
                if fnmatch(sRcName, sRcFilter):
                    yield sRcName, sPath

    def _getSgInfo(self):
        return self.project._shotgundb.getAssetInfo(self.name)


class DamShot(DamEntity):

    parentEntityAttr = "sequence"
    nameFormat = "{sequence}_{baseName}"
    sgEntityType = "Shot"
    libraryName = "shot_lib"

    def __init__(self, proj, **kwargs):
        super(DamShot, self).__init__(proj, **kwargs)
        if not self.confSection:
            self.confSection = "shot_lib"

    def _getSgInfo(self):
        return self.project._shotgundb.getShotInfo(self.name)

    def getSgRelatedAssets(self):
        content = self.project._shotgundb.getShotAssets(self.name)
        return content if content is not None else []
