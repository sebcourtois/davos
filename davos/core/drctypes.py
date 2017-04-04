
import os
import os.path as osp
from datetime import datetime, timedelta
import filecmp
from fnmatch import fnmatch
import shutil
from itertools import islice, groupby
from pprint import pprint, pformat
import subprocess
import traceback
from functools import partial

from PySide.QtCore import QDir

from pytd.gui.dialogs import confirmDialog
from pytd.util.logutils import logMsg, forceLog
from pytd.util.fsutils import pathJoin, pathSuffixed, normCase, sameFile
from pytd.util.fsutils import isFileStat, isDirStat, statSig
from pytd.util.fsutils import addEndSlash, pathNorm, pathRename, pathEqual
from pytd.util.fsutils import pathRedir, pathSplitDirs, pathNormAll
from pytd.util.fsutils import sha1HashFile
from pytd.util.fsutils import iterPaths
from pytd.util.qtutils import toQFileInfo
from pytd.util.qtutils import setWaitCursor
from pytd.util.strutils import padded
from pytd.util.external import parse
from pytd.util.sysutils import toStr, hostApp, qtGuiApp, timer, toUnicode
from pytd.util.sysutils import toTimestamp, inDevMode, getCaller
from pytd.gui.itemviews.utils import showPathInExplorer
from pytd.util.external.send2trash import send2trash
from pytd.util.utiltypes import OrderedTree

from davos.core.drcproperties import DrcMetaObject
from davos.core.drcproperties import DrcEntryProperties, DrcFileProperties

from davos.core.locktypes import LockFile
from davos.core.utils import promptForComment, assertPack
from davos.core.utils import writePackContent, readPackContent, mkPackFilePath
from davos.core.utils import versionFromName
from davos.core.utils import mkVersionSuffix
from davos.core.utils import splitStep
from davos.core.utils import isPack, mkIconPath

from pytd.util import fsutils
from tempfile import _get_candidate_names

copyFile = setWaitCursor(fsutils.copyFile)
shutilCopy2 = setWaitCursor(shutil.copy2)

_COPY_PRIV_SPACE_MSG = """
You have {0} version of '{1}':

    private file: {2}
    public  file: {3}
"""

class DrcEntry(DrcMetaObject):

    classUiPriority = 0

    propertiesDctItems = DrcEntryProperties
    propertiesDct = dict(propertiesDctItems)

    # defines which property will be displayed in TreeView.
    primaryProperty = propertiesDctItems[0][0]

    def __init__(self, library, absPathOrInfo=None, **kwargs):

        self.library = library
        self._qfileinfo = None
        self._qdir = None
        self._dbnode = None
        self._lockobj = None

        self.loadedChildren = []
        self.childrenLoaded = False

        super(DrcEntry, self).__init__()

        fileInfo = toQFileInfo(absPathOrInfo)
        if not fileInfo:
            return

        bAssertLib = kwargs.pop("assertLibrary", True)
        if bAssertLib and id(self) != id(library):
            sAbsPath = fileInfo.filePath()
            if not library.contains(fileInfo.absoluteFilePath()):
                msg = u"Path is NOT part of {}: '{}'".format(library, sAbsPath)
                raise AssertionError(msg)

        self.loadData(fileInfo, **kwargs)

    def loadData(self, fileInfo, **kwargs):

        fileInfo.setCaching(True)

        curFileinfo = self._qfileinfo
        bRefreshing = ((curFileinfo is not None) and (curFileinfo == fileInfo))
        if bRefreshing:
            curFileinfo.refresh()
            self._qdir.refresh()
        else:
            self._qfileinfo = fileInfo
            sAbsPath = fileInfo.absoluteFilePath()

            self._qdir = QDir(sAbsPath)
            self._qdir.setFilter(QDir.NoDotAndDotDot | QDir.Dirs | QDir.Files)

        self.name = fileInfo.fileName()

        if self.isPublic():

            cachedDbNode = self.loadDbNode(fromDb=False, fromCache=True)

            #curDbNode = self._dbnode
            #if curDbNode and (id(curDbNode) != id(cachedDbNode)):
            #    raise ValueError("{} dbnode differs".format(self))

            if (not cachedDbNode) and kwargs.get('dbNode', True):
                self._dbnode = self.loadDbNode(fromDb=True, fromCache=False)
            else:
                self._dbnode = cachedDbNode

        DrcMetaObject.loadData(self)

#        logMsg(self._dbnode, self.absPath(), log="debug")
#        if (not self._dbnode) and self.isPublic():
#            self._dbnode = self.loadDbNode(fromDb=kwargs.get('dbNode', True),
#                                           fromCache=True)
#            sDbPrptyNames = self.__class__.propertyPerAccessorDct["_dbnode"]
#            if self._dbnode:
#                logMsg(self._dbnode.dataRepr(), log="debug")
#            logMsg(self.__class__, sDbPrptyNames, log="debug")
#            DrcMetaObject.loadData(self)#, propertyNames=sDbPrptyNames)

        sEntryName = self.name
        sBaseName, self.extension = osp.splitext(sEntryName)
        if "-" in sBaseName:
            sBaseName = sBaseName.split("-", 1)[0]
        self.baseName = sBaseName
        self.label = sEntryName

        #print self, self._dbnode.logData() if self._dbnode else "Rien du tout"
        if not bRefreshing:
            if kwargs.get("remember", True):
                self._remember()

        fileInfo.setCaching(False)

    def parentDir(self, weak=True):
        try:
            if weak:
                p = self.relDirPath()
                if not isPack(p):
                    return self.library._weakDir(p, dbNode=False)
                else:
                    return self.library._weakFile(p, dbNode=False)
            else:
                return self.library.getEntry(self.relDirPath(), dbNode=False)
        except AssertionError:
            return None

    #@timer
    def refresh(self, **kwargs):
        logMsg(log="all")

        if self._writingValues_:
            return True

        bDbNode = kwargs.get("dbNode", True)
        bSimple = kwargs.get("simple", False)

        logMsg('Refreshing : {0}'.format(self), log='debug')

        fileInfo = self._qfileinfo
        if bSimple:
            self.__refresh(fileInfo, dbNode=bDbNode)
            return

        bChildren = kwargs.get("children", False)
        parent = kwargs.get("parent", None)

        if not fileInfo.exists():
            self._forget(parent=parent, recursive=True)
        else:
            self.__refresh(fileInfo, dbNode=bDbNode)

            self.updModelRow()

            if bChildren and self.childrenLoaded:

                oldChildren = self.loadedChildren[:]

                for child in self.iterChildren():
                    if child not in oldChildren:
                        child.addModelRow(self)
                        self.loadedChildren.append(child)

                for child in oldChildren:
                    child.refresh(children=False, parent=self, dbNode=False)

    def __refresh(self, fileInfo, dbNode=True):

#        print "--------before refresh----------", getCaller(fo=False, depth=3)
#        print self.dataRepr()
#        print "--------before refresh----------"

        if dbNode and self._dbnode:
            self._dbnode.refresh()
            dbNode = False

        self.loadData(fileInfo, dbNode=dbNode)

#        print "--------after refresh----------"
#        print self.dataRepr()
#        print "--------after refresh----------"

    def _askedToRefresh(self, bRefresh):

        if (not bRefresh) and (not self._dbnode) and self.isPublic():
            if inDevMode():
                print u"DbNode not loaded so forced to refresh: {}".format(self.absPath())
            return True

        return bRefresh

    def isPublic(self):
        return self.library.space == "public"

    def isPrivate(self):
        return self.library.space == "private"

    def getChild(self, sChildName, **kwargs):
        return self.library.getEntry(pathJoin(self.absPath(), sChildName), **kwargs)

    def getChildFile(self, sFilename, weak=False, **kwargs):
        sAbsPath = pathJoin(self.absPath(), sFilename)
        if weak:
            return self.library._weakFile(sAbsPath, **kwargs)
        else:
            return self.library.getEntry(sAbsPath, **kwargs)

    def getChildDir(self, sDirName, weak=False, **kwargs):
        sAbsPath = pathJoin(self.absPath(), sDirName)
        if weak:
            return self.library._weakDir(sAbsPath, **kwargs)
        else:
            return self.library.getEntry(sAbsPath, **kwargs)

    def listChildren(self, *nameFilters, **kwargs):
        return tuple(self.iterChildren(*nameFilters, **kwargs))

    def loadChildren(self):

        self.childrenLoaded = True
        loadedChildren = self.loadedChildren

        c = len(loadedChildren)
        loadedChildren.extend(self.iterChildren())

        model = self.library._itemmodel
        if not model:
            return

        bStateList = model.disableDynamicSortFilters()
        try:
            if c != len(loadedChildren):
                for child in islice(loadedChildren, c, None):
                    child.addModelRow(self)
        finally:
            model.restoreDynamicSortFilters(bStateList)

        return

    def iterChildren(self, *nameFilters, **kwargs):

        assert self.exists(), "No such directory: '{}'".format(self.absPath())

        if self.isPublic():
            self.loadChildDbNodes()

        getEntry = self.library.getEntry

        for fileInfo in self._qdir.entryInfoList(nameFilters, **kwargs):
            entry = getEntry(fileInfo, dbNode=False, assertLibrary=False)
            if entry:
                yield entry

    def hasChildren(self):
        return self.isDir()

    ''
    #=======================================================================
    # Pathname related methods
    #=======================================================================

    def absDirPath(self):
        return self._qfileinfo.absolutePath()

    def relDirPath(self):
        return self.library.absToRelPath(self.absDirPath())

    def absPath(self):
        return self._qfileinfo.absoluteFilePath()

    def relPath(self):
        return self.library.absToRelPath(self.absPath())

    def envPath(self, envVar=""):
        return self.library.absToEnvPath(self.absPath(), envVar=envVar)

    def dbPath(self):
        return self.library.absToDbPath(self.absPath())

    def imagePath(self):
        return ''

    def getEntity(self, fail=False, ctxData=None):

        if ctxData and ("dam_entity" in ctxData):
            damEntity = ctxData["dam_entity"]
        else:
            p = self.absPath()
            library = self.library
            damEntity = library.project.entityFromPath(p, fail=fail, library=library)

        if (not damEntity) and fail:
            raise RuntimeError("Could not get an ENTITY from '{}'.".format(p))

        return damEntity

    def getParam(self, sParam, default="NoEntry"):
        try:
            sSection, sRcName = self.sectionAndNameFromConfig(fail=True)
        except EnvironmentError as e:
            if default == "NoEntry":
                raise
            if inDevMode():
                logMsg(toStr(e), warning=True)

            return default

        return self.library.project.getRcParam(sSection, sRcName, sParam, default=default)

    def freeToPublish(self):
        return self.getParam("free_to_publish", self.library.freeToPublish())

    def sectionAndNameFromConfig(self, fail=False):

        data = self.contextFromPath()
        sSection = data.get("section")
        sRcName = data.get("resource")

        if not (sSection and sRcName):
            if fail:
                raise EnvironmentError("No configured resource found for '{}'."
                                       .format(self.absPath()))
        return sSection, sRcName

    def contextFromPath(self):
        return self.library.project.contextFromPath(self)

    def lastModifiedTime(self):
        return self._qfileinfo.lastModified()

    def setUtime(self, t, **kwargs):
        sAbsPath = kwargs.get("sourcePath", self.absPath())
        os.utime(sAbsPath, (t, t))

    def getFileSize(self):
        return self._qfileinfo.size()

    ''
    #=======================================================================
    # Database related methods
    #=======================================================================

    def createDbNode(self, data=None, **kwargs):

        assert self.isPublic(), u"File is NOT PUBLIC !"

        bCreated = False
        dbnode = None

        if kwargs.pop("check", True):
            dbnode = self.loadDbNode()

        if not dbnode:
            initData = self.getDbNodeInitData(data, **kwargs)
#            print "creating DbNode:"
#            pprint(initData)
            dbnode = self.library._db.createNode(initData)
            if dbnode:
                bCreated = True
                self._cacheDbNode(dbnode)
        else:
            msg = u"{} already exists: '{}' !".format(dbnode, dbnode.file)
            raise RuntimeError(msg)
#            logMsg(u"DbNode already exists: '{}'".format(dbnode.file),
#                   warning=True)

        return dbnode, bCreated

    def getDbNodeInitData(self, data=None, **kwargs):

        initData = {} if data is None else data.copy()
        sDbPath = self.dbPath()
        initData.update({"file":sDbPath})

        sOrigin = os.environ.get("DAVOS_SITE")
        if sOrigin and ("origin" not in initData):
            initData.update({"origin":sOrigin})

        if (not sDbPath.endswith("/")) and kwargs.get("syncRules", True):
            try:
                parentDir = self.parentDir(weak=True)
                rulesPerExtDct = parentDir.getParam("per_ext_sync_rules", default={})
                _, sExt = osp.splitext(self.name)

                if sExt in rulesPerExtDct:
                    sRuleList = rulesPerExtDct[sExt]
                    initData["sync_rules"] = ",".join(sRuleList)
                else:
                    sRuleList, _ = self.inheritedSyncRules()

                syncData = self._evalSyncRules(sRuleList)
                initData.update((k, v) for k, v in syncData.iteritems()
                               if (k not in initData) or (v is not None))
            except Exception as e:
                if self.library.project._inSebMode():
                    raise
                sMsg = u"<createDbNode> {} could not inherit sync rules: {}"
                logMsg(sMsg.format(self, toStr(e)), warning=True)

        return initData

    #@forceLog(log="debug")
    def loadDbNode(self, fromDb=True, fromCache=True):
        logMsg(log='all')

        #assert self.isPublic(), "File is NOT PUBLIC !"

        cachedDbNodes = self.library._cachedDbNodes
        dbCacheKey = self.getDbCacheKey()

        dbnode = None
        if fromCache:
            dbnode = cachedDbNodes.get(dbCacheKey)

        if dbnode:
            logMsg(u"got from CACHE: '{}'".format(dbCacheKey), log='debug')
        elif fromDb:
            sQuery = u"file:/^{}$/i".format(self.dbPath())

            #print u"finding DbNode:", sQuery
            dbnode = self.library._db.findOne(sQuery)
            #print u"    - got:", dbnode

            if dbnode:
                logMsg(u"got from DB: '{}'".format(dbCacheKey), log='debug')
                self._cacheDbNode(dbnode)
            else:
                logMsg(u"No such dbnode in DB: '{}'".format(dbCacheKey), log='debug')
        else:
            logMsg(u"No such dbnode in CACHE: '{}'".format(dbCacheKey), log='debug')

        return dbnode

    def _cacheDbNode(self, dbnode, refresh=True):

        self.library._addDbNodeToCache(dbnode)
        if refresh:
            self.refresh(simple=True, dbNode=False)

    #@timer
    def loadChildDbNodes(self, sQuery="", **kwargs):

        library = self.library
        cachedDbNodes = library._cachedDbNodes

        dbNodeList = self.listChildDbNodes(sQuery, **kwargs)
        for dbNode in dbNodeList:

            sDbPath = dbNode.getField("file")

            dbCacheKey = normCase(sDbPath)
            cachedNode = cachedDbNodes.get(dbCacheKey)
            if cachedNode:
#                print "-----------------"
#                print "cachedNode", dbCacheKey
#                cachedNode.logData()
#                print "-----------------"
                cachedNode.refresh(dbNode._data)
            else:
                logMsg(u"loading: {}".format(dbCacheKey), log='debug')
                cachedDbNodes[dbCacheKey] = dbNode

        return dbNodeList

    def listChildDbNodes(self, sQuery="", recursive=False, **kwargs):

        assert self.isPublic(), "File is NOT PUBLIC !"

        sFullQuery = self.childDbNodesQuery(sQuery, recursive=recursive,
                                            noVersions=kwargs.pop("noVersions", False),
                                            files=kwargs.pop("files", True),
                                            dirs=kwargs.pop("dirs", True))

        nodes = self.library._db.findNodes(sFullQuery, **kwargs)

#        print sFullQuery, len(nodes)
#        for n in nodes:
#            n.logData()

        return nodes

    def childDbNodesQuery(self, sQuery="", recursive=False, noVersions=False,
                          files=True, dirs=True):
        if recursive:
            if noVersions:
                sBaseQuery = u"file:/^{}(.(?!-v\d{{3}}))".replace(u'?', u'%3F')
            else:
                sBaseQuery = u"file:/^{}."
        else:
            sBaseQuery = u"file:/^{}[^/]+[/]"

        if not files:
            sBaseQuery += u"*[/]$"
        elif not dirs:
            sBaseQuery += u"*[^/]$"
        else:
            sBaseQuery += u"*$"

        sBaseQuery += u"/i"

        sDbPath = addEndSlash(self.dbPath())
        sBaseQuery = sBaseQuery.format(sDbPath)

        return " ".join((sBaseQuery, sQuery))

    def getDbCacheKey(self):
        return normCase(self.dbPath())

    def deleteDbNode(self):

        dbnode = self._dbnode
        if not dbnode:
            dbnode = self.loadDbNode()
        if not dbnode:
            return True

        if not dbnode.delete():
            return False

        print u"delete DbNode of", self
        del self.library._cachedDbNodes[self.getDbCacheKey()]
        self._dbnode = None

        self.refresh(simple=True)

        return True

    ''
    #=======================================================================
    # Model/View related methods
    #=======================================================================

    def addModelRow(self, parent):

        model = self.library._itemmodel
        if not model:
            return

        parentPrpty = parent.metaProperty(model.primaryProperty)
        for parentItem in parentPrpty.viewItems:
            model.loadRow(self, parentItem)

    def addModelRows(self, children):

        model = self.library._itemmodel
        if not model:
            return

        parentPrpty = self.metaProperty(model.primaryProperty)
        for parentItem in parentPrpty.viewItems:
            model.loadRows(children, parentItem)

    def delModelRow(self):

        model = self.library._itemmodel
        if not model:
            return

        primePrpty = self.metaProperty(model.primaryProperty)

        for primeItem in primePrpty.viewItems:
            parentItem = primeItem.parent()
            if not parentItem:
                parentItem = model.invisibleRootItem()
            parentItem.removeRow(primeItem.row())

        del primePrpty.viewItems[:]

    def updModelRow(self):
        logMsg(log='all')

        model = self.library._itemmodel
        if not model:
            return

        primePrpty = self.metaProperty(model.primaryProperty)
        for primeItem in primePrpty.viewItems:
            primeItem.updateRow()

    ''
    #=======================================================================
    # Sync rules methods
    #=======================================================================

    def setSyncRules(self, in_sRuleList, **kwargs):
        return True

    def _evalSyncRules(self, in_sRuleList):
        return self.library.project._evalSyncRules(in_sRuleList)

    def inheritedSyncRules(self):

        library = self.library

        sCurrDbPath = self.dbPath()
        sDirList = pathSplitDirs(sCurrDbPath)
        sParentDirList = tuple(addEndSlash(pathJoin(*sDirList[:i + 1]))
                                    for i in xrange(len(sDirList) - 1))

        query = {"file":{"$in":sParentDirList},
                 "sync_rules":{"$exists":True, "$ne":""}}
        ruledNodeDct = library._db.findNodes(query, asDict=True, keyField="file")

        libNode = library.loadDbNode()
        if libNode:
            ruledNodeDct[libNode.file] = libNode

        sRuleList = []
        rcEntry = None
        sDbPath = sCurrDbPath
        while sDbPath not in ("", "/"):

            sDbPath = addEndSlash(osp.dirname(pathNorm(sDbPath)))

            dbNode = ruledNodeDct.get(sDbPath)
            if not dbNode:
                continue

            sRuleList = dbNode.getField("sync_rules")
            if not sRuleList:
                continue

            library._addDbNodeToCache(dbNode)
            rcEntry = library.entryFromDbPath(sDbPath)
            if rcEntry:
                rcEntry.refresh(simple=True)
                sRuleList = rcEntry.getPrpty("syncRules")
                break

            #print sDbPath, sRuleList, sLibDbPath
        return sRuleList, rcEntry

    def getSyncData(self, **kwargs):

        dbNode = self.loadDbNode(**kwargs)
        if not dbNode:
            return

        sAllSites = self.library.project.listAllSites()
        return dbNode.getData(*sAllSites)

    ''
    #=======================================================================
    # Misc. methods
    #=======================================================================

    def iconSource(self):
        return self._qfileinfo

    def sortingGroupId(self):
        return 1 if self.isDir() else 2

    def sendToTrash(self):
        assert not self.isPublic(), (u"Cannot delete a public file: \n\n    '{}'"
                                     .format(self.relPath()))
        send2trash(self.absPath())
        self.refresh(children=True)

    def showInExplorer(self, **kwargs):
        sPath = self.absPath()
        return showPathInExplorer(sPath, **kwargs)

    def copyValuesFrom(self, srcobj, moreDbData=None):

        sPropertyList = []

        for sProperty, _ in self.__class__.propertiesDctItems:

            srcprpty = srcobj.metaProperty(sProperty)
            if not srcprpty:
                continue

            if srcprpty.isCopyable():
                value = srcprpty.getattr_()
                # deferred write of all values
                self._setPrpty(sProperty, value, write=False)
                sPropertyList.append(sProperty)

        return self.writeAllValues(sPropertyList, moreDbData)

    def writeAllValues(self, propertyNames=None, moreDbData=None):
        self._writingValues_ = True
        try:
            res = self._writeAllValues(propertyNames, moreDbData)
        finally:
            self._writingValues_ = False
        return res

    '@forceLog(log="debug")'
    def _writeAllValues(self, propertyNames=None, moreDbData=None):

        cls = self.__class__
        sPropertyList = tuple(cls._iterPropertyArg(propertyNames))

        logMsg("sPropertyList", sPropertyList, log='debug')

        sDbNodePrptySet = set(cls.filterPropertyNames(sPropertyList,
                                                       accessor="_dbnode",
                                                       ))

        logMsg("sDbNodePrptySet", sDbNodePrptySet, log='debug')
        sOtherPrptySet = set(sPropertyList) - sDbNodePrptySet

        logMsg("sOtherPrptySet", sOtherPrptySet, log='debug')
        DrcMetaObject._writeAllValues(self, propertyNames=sOtherPrptySet)

        data = self.dataToStore(sDbNodePrptySet)
        if moreDbData:
            data.update(moreDbData)

        data = dict((k, v) for k, v in data.iteritems() if v not in ("", None))

        logMsg("Writing DbNode data:", data, self, log='debug')

        dbnode = self.loadDbNode()
        if not dbnode:
            self.createDbNode(data, check=False)
        else:
            return dbnode.setData(data)

    def _remember(self):
        logMsg(self.__class__.__name__, log='all')

        rcCacheKey = pathNorm(self.relPath(), case=True)
        _cachedEntries = self.library._cachedEntries

        if rcCacheKey in _cachedEntries:
            logMsg("Already in cache: {0}.".format(self), log="debug")
        else:
            logMsg("Caching: {0}.".format(self), log="debug")
            _cachedEntries[rcCacheKey] = self

    def _forget(self, parent=None, **kwargs):
        logMsg(self.__class__.__name__, log='all')

        bRecursive = kwargs.get("recursive", True)

        self.__forgetOne(parent)

        if bRecursive:
            for child in self.loadedChildren[:]:
                child._forget(parent, **kwargs)

    def __forgetOne(self, parent=None):
        logMsg(self.__class__.__name__, log='all')

        rcCacheKey = pathNorm(self.relPath(), case=True)
        _cachedEntries = self.library._cachedEntries

        if rcCacheKey not in _cachedEntries:
            logMsg("Already dropped: {0}.".format(self), log="debug")
        else:
            parentDir = parent if parent else self.parentDir()
            if parentDir and parentDir.loadedChildren:
                logMsg("Dropping {} from {}".format(self, parentDir), log="debug")
                parentDir.loadedChildren.remove(self)

            del self.loadedChildren[:]
            self.delModelRow()

            return _cachedEntries.pop(rcCacheKey)

    def __getattr__(self, sAttrName):

        sAccessor = '_qfileinfo'

        if (sAttrName == sAccessor) and not hasattr(self, sAccessor):
            s = "'{}' object has no attribute '{}'.".format(type(self).__name__, sAttrName)
            raise AttributeError(s)

        accessor = getattr(self, sAccessor)
        if hasattr(accessor, sAttrName):
            return getattr(accessor, sAttrName)
        else:
            s = "'{}' object has no attribute '{}'.".format(type(self).__name__, sAttrName)
            raise AttributeError(s)

    def __cmp__(self, other):

        if not isinstance(other, self.__class__):
            return cmp(1 , None)

        return cmp(pathNorm(self.absPath(), case=True) ,
                   pathNorm(other.absPath(), case=True))


class DrcDir(DrcEntry):

    classUiPriority = 1

    def __init__(self, drcLibrary, absPathOrInfo=None, **kwargs):
        super(DrcDir, self).__init__(drcLibrary, absPathOrInfo, **kwargs)

    def _publishFiles(self, sSrcPathList, **kwargs):

        resList = []
        try:
            count = len(sSrcPathList)
            for i, sSrcPath in enumerate(sSrcPathList):
                print "Publishing {}/{}: {}".format(i + 1, count, toStr(sSrcPath))
                res = self.publishFile(sSrcPath, **kwargs)
                resList.append(res)
        finally:
            try:
                self.refresh(children=True)
            except:
                pass
        return res

    def publishFile(self, sNewVersPath, **kwargs):

        sFilename = kwargs.pop("newName", os.path.basename(sNewVersPath))
        sComment = kwargs.pop("comment", "updated")
        bDryRun = kwargs.pop("dryRun", False)

        fsStat = os.stat(sNewVersPath)
        iSrcSize = None
        bIsDir = isDirStat(fsStat)

        if bIsDir:
            if isPack(sNewVersPath, fail=True):
                iSrcSize = writePackContent(sNewVersPath, dirStat=fsStat)["dir_size"]
        elif isFileStat(fsStat):
            sExt = osp.splitext(sNewVersPath)[1]
            if not sExt:
                raise ValueError("File has no extension: {}".format(sNewVersPath))
            iSrcSize = fsStat.st_size
        else:
            raise TypeError("Path is neither a file nor a directory: {}"
                            .format(sNewVersPath))

        versFile = None
        bCreated = False

        pubFile = self.getChildFile(sFilename, weak=True, dbNode=False)
        latestFile = pubFile._assertPublishable(sNewVersPath, refresh=True)

        if bDryRun:
            return pubFile, versFile

        if not latestFile:

            if sComment == "updated":
                sComment = "first version"

            if bIsDir:
                os.makedirs(pubFile.absPath())
                writePackContent(pubFile.absPath())
            else:
                open(pubFile.absPath(), 'w').close()

            bCreated = True
            bNodeCreated = False

            dbnode = pubFile._dbnode
            if dbnode:
                dbnode.setData({"ongoing_copy":1})
            else:
                pubFile.createDbNode({"ongoing_copy":1}, check=False)
                bNodeCreated = True

        try:
            pubFile.refresh(simple=True, dbNode=False)
            res = pubFile.publishVersion(sNewVersPath, comment=sComment,
                                         sourceSize=iSrcSize, assertions=False,
                                         **kwargs)
            versFile, sgVersion = res
        except:
            if bCreated:
                try:
                    pubFile.suppress(dbNode=bNodeCreated)
                except Exception as e:
                    logMsg(toStr(e), warning=True)
            raise
        finally:
            dbnode = pubFile._dbnode
            if dbnode and dbnode.hasField("ongoing_copy"):
                dbnode.setField("ongoing_copy", None)

        if versFile:
            versFile.shotgunVersion = sgVersion
            logMsg(u"Published {}\n       as {}.\n".format(sNewVersPath, versFile.dbPath()))

        return pubFile, versFile

    def getHomonym(self, sSpace, weak=False, create=False):

        curLib = self.library
        homoLib = curLib.getHomonym(sSpace)

        sHomoLibPath = homoLib.absPath()
        sHomoPath = pathRedir(self.absPath(), curLib.absPath(), sHomoLibPath)

        if weak:
            return homoLib._weakDir(sHomoPath, dbNode=False)

        if not osp.exists(sHomoPath) and create:
            os.makedirs(sHomoPath)

        return homoLib.getEntry(sHomoPath, dbNode=False)

    def dbPath(self):
        return addEndSlash(DrcEntry.dbPath(self))

    def imagePath(self):
        sRootPath, sDirName = osp.split(self.absPath())
        sFileName = sDirName + "_preview.jpg"
        sImgPath = pathJoin(sRootPath, sDirName, sFileName)
        return sImgPath

    def iconSource(self):
        return 5#QFileIconProvider.Folder

    def sortingGroupId(self):
        return 1

    def getFileSize(self):
        return 0

    ''
    #=======================================================================
    # Sync rules methods
    #=======================================================================

    def setSyncRules(self, in_sRuleList, **kwargs):

        bRefresh = kwargs.pop("refresh", True)
        bDbNode = kwargs.pop("dbNode", True)
        subDirList = kwargs.pop("onSubDirs", None)
        bDryRun = kwargs.pop("dryRun", False)
        bPrompt = kwargs.pop("prompt", False)
        bApplyRules = kwargs.pop("applyRules", True)

        ruledEntry = None
        if not in_sRuleList:
            if not subDirList:
                sRuleList, ruledEntry = self.inheritedSyncRules()
        else:
            sRuleList = in_sRuleList

        rcEntryList = subDirList if subDirList else [self]

        sAbsPathList = []
        dbNodeDct = {}

        if bApplyRules:

            syncData = self._evalSyncRules(sRuleList)
            sMsg = "propagating sync flags:\n\n"
            sMsg += pformat(syncData, indent=0).strip().lstrip("{").rstrip("}")
            if ruledEntry:
                sMsg += ("\n\n" + "inherited from {}".format(ruledEntry.dbPath()))

            if bPrompt:
                sRes = confirmDialog(title='CONTINUE...',
                                     message=sMsg + " ?",
                                     button=['Continue', 'Cancel'],
                                     defaultButton='Cancel',
                                     cancelButton='Cancel',
                                     dismissString='Cancel',
                                     icon="question")
                if sRes == "Cancel":
                    logMsg("Canceled !", warning=True)
                    return True

            sMsg = "\n" + sMsg.replace("\n\n", "\n") + "\n"
            logMsg(sMsg)

            library = self.library

            ruledNodes = []
            dbNodeList = self.listChildDbNodes(recursive=True)#dbNodeList = None
#            if rcEntryList[0] == self:
#                dbNodeList = self.listChildDbNodes(recursive=True)
#                ruledNodes = list(n for n in dbNodeList if n.getField("sync_rules"))
#            else:
#                sQuery = "sync_rules:/.+/"
#                ruledNodes = self.listChildDbNodes(sQuery, recursive=True)

            ruledNodes = list(n for n in dbNodeList if n.getField("sync_rules"))
            dbNodeDct = dict((n.file, n) for n in dbNodeList)

            print "ruledNodes", len(ruledNodes)

            sExcludePaths = None
            if ruledNodes:
                dbToAbsPath = library.dbToAbsPath
                sExcludePaths = tuple(pathNormAll(dbToAbsPath(n.file)) for n in ruledNodes)
                for p in sExcludePaths:
                    logMsg(p, log="debug")

            count = len(rcEntryList)
            for i, rcEntry in enumerate(rcEntryList):

                print "scanning {}/{} directory: {}".format(i + 1, count, rcEntry.absPath())

                sAbsPathIter = rcEntry._beginApplySyncData(excludePaths=sExcludePaths)
                sAbsPathList.extend(sAbsPathIter)

#                if dbNodeList is None:
#                    dbNodeList = rcEntry.listChildDbNodes(recursive=True)
#
#                if dbNodeList:
#                    dbNodeDct.update((n.file, n) for n in dbNodeList)
#
#                dbNodeList = None

        for rcEntry in rcEntryList:

            # set sync rules before actually applying sync data on each child nodes
            if rcEntry._askedToRefresh(bRefresh):
                rcEntry.refresh(simple=True, dbNode=bDbNode)

            if (not bDryRun) and rcEntry.getPrpty("syncRules") != in_sRuleList:
                if not rcEntry._setPrpty("syncRules", in_sRuleList):
                    return False

        if bApplyRules:
            self.__applySyncData(syncData, sAbsPathList, dbNodeDct, dryRun=bDryRun, **kwargs)

        return True

    def __applySyncData(self, syncData, sAbsPathList, dbNodeDct, **kwargs):

        bUpdOnly = kwargs.pop("updateOnly", False)
        bDryRun = kwargs.pop("dryRun", False)
        bLog = kwargs.pop("logProcess", False)

        library = self.library
        proj = library.project

        sAllSites = proj.listAllSites()

        prunedData = dict((k, v) for k, v in syncData.iteritems() if v is not None)

        #print "Applying sync data:", syncData

        dbUpdateList = []
        dbCreateList = []
        #drcFileList = []
        numPaths = len(sAbsPathList)
        for i, sAbsPath in enumerate(sAbsPathList):

            if bLog:
                print "checking {}/{}: {}".format(i + 1, numPaths, sAbsPath)

            drcFile = library.getEntry(sAbsPath, dbNode=False)
            sDbPath = drcFile.dbPath()

            bCached = True
            dbnode = drcFile.loadDbNode(fromDb=False)
            if not dbnode:
                dbnode = dbNodeDct.get(sDbPath)
                bCached = False

            if not dbnode:
                if not bUpdOnly:
                    initData = drcFile.getDbNodeInitData(data=prunedData,
                                                         syncRules=False)
                    dbCreateList.append(initData)
            else:
                dbUpdateList.append(dbnode)

            if dbnode and (not bCached):
                drcFile._cacheDbNode(dbnode, refresh=False)

            #drcFileList.append(drcFile)
            #print dbNode.dataRepr()

        numUpdate = len(dbUpdateList)
        if numUpdate:
            sUpdIdList = tuple(n.id_ for n in dbUpdateList)

            # for each head file, its latest version needs to be updated too
            sortKey = lambda n: n._data["#parent"] + "_" + n.name
            dbVersIter = (n for n in dbNodeDct.itervalues()
                          if ("#parent" in n._data) and (n._data["#parent"] in sUpdIdList))
            dbVersList = sorted(dbVersIter, key=sortKey, reverse=True)
            grpIter = groupby(dbVersList, key=lambda n: n._data["#parent"])

            dbUpdateList.extend((next(g) for _, g in grpIter))

            for i, dbnode in enumerate(dbUpdateList):
                currData = dbnode.getData(*sAllSites)
                currData = dict((k, v) for k, v in currData.iteritems()
                                        if v is not None)
                if currData == prunedData:
                    dbUpdateList[i] = None

            dbUpdateList = list(n for n in dbUpdateList if n)

            numUpdate = len(dbUpdateList)

            if not bDryRun:
                proj._db.updateNodes(dbUpdateList, syncData)

            sSep = "\n" + ("updated     "  if not bDryRun else "will update ")
            print sSep + sSep.join(n.file for n in dbUpdateList)

        numCreate = len(dbCreateList)
        if numCreate:

            if not bDryRun:
                dbCreateList = proj._db.createNodes(dbCreateList)

            sSep = "\n" + ("created     "  if not bDryRun else "will create ")
            print sSep + sSep.join((x["file"] if isinstance(x, dict) else x.file)
                                        for x in dbCreateList)

        print "- created: {} - updated: {} -".format(numCreate, numUpdate)

        return {"db_create":dbCreateList, "db_update":dbUpdateList}

    def _beginApplySyncData(self, ignoreVersions=True, excludePaths=None):

        sExcludePaths = [] if excludePaths is None else excludePaths

        sPatrnList = ["*.db", ".*"]

        def ignorePaths(bDirNames, sDirPath, sNameList):

            if isPack(sDirPath):
                return sNameList[:]

            sIgnoredList = []
            for sName in sNameList:

                if bDirNames:
                    if (sName.lower() == "_version"):
                        logMsg("ignored:", pathJoin(sDirPath, sName), log="debug")
                        sIgnoredList.append(sName)
                        continue

                bPatrnMatched = False
                for sPatrn in sPatrnList:
                    if fnmatch(sName, sPatrn):
                        logMsg("ignored:", pathJoin(sDirPath, sName), log="debug")
                        sIgnoredList.append(sName)
                        bPatrnMatched = True
                        break
                if bPatrnMatched:
                    continue

                p = pathNormAll(pathJoin(sDirPath, sName))
                if p in sExcludePaths:
                    logMsg("ignored:", pathJoin(sDirPath, sName), log="debug")
                    sIgnoredList.append(sName)

            return sIgnoredList

        sAbsPathIter = iterPaths(self.absPath(),
                                 ignoreFiles=partial(ignorePaths, False),
                                 ignoreDirs=partial(ignorePaths, True),
                                 dirs=True, intermediateDirs=True)

        return (p for p in sAbsPathIter if (not p.endswith("/")) or isPack(p))

    def suppress(self, dbNode=True):
        os.rmdir(self.absPath())
        if dbNode:
            self.deleteDbNode()

    def hasChildren(self):
        return True

class DrcFile(DrcEntry):

    classUiPriority = 3

    propertiesDctItems = DrcFileProperties
    propertiesDct = dict(propertiesDctItems)

    def __init__(self, drcLibrary, absPathOrInfo=None, **kwargs):

        self.publishAsserted = False
        self.shotgunVersion = None

        self._previousLock = "NoLockToRestore"

        super(DrcFile, self).__init__(drcLibrary, absPathOrInfo, **kwargs)

    def loadData(self, fileInfo, **kwargs):

        bFileLock = False
        if bFileLock:
            sLogin = self.library.project.loggedUser().loginName
            self._lockobj = LockFile(fileInfo.absoluteFilePath(), sLogin)

        DrcEntry.loadData(self, fileInfo, **kwargs)

    def versionFromName(self):
        return versionFromName(self.name)

    def openIt(self, prompt=False, refresh=True, **kwargs):

        if self._askedToRefresh(refresh):
            self.refresh(simple=True)

        p = self.absPath()
        sExt = osp.splitext(p)[1]
        if sExt in (".ma", ".mb"):

            if hostApp() != "maya":
                raise RuntimeError("Can only be opened from Maya.")

            return self.mayaOpen(prompt=prompt, **kwargs)

        else:
            if os.name == "nt":
                os.system("explorer {}".format(toStr(osp.normpath(p))))
            else:
                raise NotImplementedError("Sorry, not implemented for your OS yet.")

    def mayaOpen(self, **kwargs):
        raise NotImplementedError("Sorry, not implemented yet.")

    def importIt(self, **kwargs):

        sHostApp = hostApp()
        if not sHostApp:
            raise AssertionError("You can only import from inside another application.")

        sAppTitle = sHostApp.capitalize()

        sAbsPath = self.absPath()
        sExt = osp.splitext(sAbsPath)[1].lower()

        proj = self.library.project
        allowedTexFmts = proj.getVar("project", "allowed_texture_formats")

        if (sHostApp == "maya"):
            if sExt in (".ma", ".mb", ".fbx"):
                return self.mayaImportScene()
            elif sExt in allowedTexFmts:
                return self.mayaImportImage()
            else:
                raise NotImplementedError("Can't import '{}' files to {}."
                                          .format(sExt, sAppTitle))
        else:
            raise NotImplementedError("Sorry, not implemented for {} yet."
                                      .format(sAppTitle))


    def edit(self, openFile=False, existing="", prompt=False, **kwargs):
        logMsg(log='all')

        if not self.setLocked(True):
            return None

        privFile = None
        try:
            editSrcFile = self._assertEditable(refresh=False, newerFix=True,
                                               prompt=prompt, strict=prompt)
            if editSrcFile == self:
                editSrcFile = None

            privFile, _ = self.copyToPrivateSpace(suffix=self.makeEditSuffix(),
                                                  existing=existing,
                                                  sourceFile=editSrcFile)
        finally:
            if not privFile:
                self.restoreLockState()

        if openFile and (not hostApp()):
            privFile.showInExplorer()

        return privFile

    def _assertEditable(self, **kwargs):

        proj = self.library.project

        assert not self.isVersionFile(), "File is already a version !"

        sAbsPath = self.absPath()
        try:
            proj.isEditableResource(self.absPath(), assertion=True)
        except EnvironmentError as e:
            raise EnvironmentError("File is NOT EDITABLE:\n    {}".format(toStr(e)))

        with open(sAbsPath, "a+b"):
            pass

        return self.assertLatestFile(**kwargs)

    def updateToLatestVersion(self, **kwargs):

        assert not self.isVersionFile(), "Cannot be applied onto a version file !"

        latestFile = self.assertLatestFile(newerFix=True, strict=False, **kwargs)
        if latestFile != self:
            logMsg(u"\nCopying '{}'\n   over '{}'".format(latestFile.absPath(), self.absPath()))
            self.makeCopyOf(latestFile.absPath(), inPlace=True, refresh=False)

        self.refresh(dbNode=False)

    def assertUpToDate(self, refresh=True):
        return self.assertLatestFile(refresh=refresh, strict=True,
                                     newerFix=False, prompt=False)

    def assertLatestFile(self, refresh=True, newerFix=False, prompt=False,
                         strict=False, returnVersion=False):

        sCurSite = self.library.project.getCurrentSite()

        if self._askedToRefresh(refresh):
            self.refresh(simple=True)

        sLatestOrig = self.origin
        bSameOrig = (sCurSite == sLatestOrig)
        iCurVers = self.currentVersion
        versionFile = self.getVersionFile(iCurVers, weak=True, dbNode=False)
        bVersExists = versionFile.exists()

        if not iCurVers:
            if not self.exists():
                if self._dbnode:
                    if sLatestOrig and not bSameOrig:
                        sMsg = ("File NOT received from '{}' yet: '{}'."
                                .format(sLatestOrig, self.dbPath()))
                        raise EnvironmentError(sMsg)
                return None
            else:
                if returnVersion:
                    return versionFile if bVersExists else None
                else:
                    return self
        elif not self.exists():
            sMsg = "Head file is MISSING: '{}' !".format(osp.normpath(self.absPath()))
            raise EnvironmentError(sMsg)

        sOrigMsg = "(from '{}')".format(sLatestOrig) if (sLatestOrig and (not bSameOrig)) else ""

        sHeadName = self.name
        sVersName = versionFile.name

        if not bVersExists:
            sVersDbPath = versionFile.dbPath()
            if sLatestOrig:
                if not bSameOrig:
                    raise EnvironmentError("Version NOT received from '{}' yet: '{}'."
                                           .format(sLatestOrig, sVersDbPath))
                else:
                    raise EnvironmentError("Latest version missing: '{}' !"
                                           .format(sVersDbPath))
            else:
                raise EnvironmentError("Version NOT yet received or missing: '{}'."
                                       .format(sVersDbPath))

        headTime = self.fsMtime
        versTime = versionFile.fsMtime
        headSize = self.fileSize
        versSize = versionFile.fileSize
        sHeadTime = headTime.strftime("%Y-%m-%d %H:%M:%S")
        sVersTime = versTime.strftime("%Y-%m-%d %H:%M:%S")

        sFixMsg = ("\nFIX IT: 'File Browser > Right Click > Advanced > Update To Latest Version' on '{}'.\n\n"
                   .format(sHeadName))

        # tests if head file is up-to-date and returns it if so
        if headTime == versTime:
            if headSize == versSize:
                return self if not returnVersion else versionFile
            elif strict:
                sMsg = """
Current file and latest version NOT the same !
    {hn:<{w}} : {hs:n}
    {vn:<{w}} : {vs:n} {orig}
""".lstrip()
                sMsg = sMsg.format(hn=sHeadName, hs=headSize,
                                   vn=sVersName, vs=versSize,
                                   orig=sOrigMsg, w=len(sVersName))
                raise EnvironmentError(sMsg + sFixMsg)

        sBaseMsg = """
Current file {cmp} than latest version !
    {hn:<{w}} : {ht}
    {vn:<{w}} : {vt} {orig}
""".lstrip()

        if headTime > versTime:

            if headSize <= versSize and self._dbnode.getField("ongoing_copy"):
                if strict:
                    sMsg = "Current file update uncompleted: {:n}/{:n}".format(headSize, versSize)
                    sCopyError = self._dbnode.getField("copy_error")
                    if sCopyError:
                        sMsg += "\n    " + sCopyError
                    raise EnvironmentError(sMsg + sFixMsg)
                else:
                    return versionFile

            sMsg = sBaseMsg.format(hn=sHeadName, ht=sHeadTime,
                                   vn=sVersName, vt=sVersTime,
                                   orig=sOrigMsg, w=len(sVersName),
                                   cmp="NEWER")

            #sMsg += "Probably saved/overwritten without being properly edited and published !\n"

            if (not newerFix) or strict :#or not (sLatestOrig and bSameOrig):
                raise EnvironmentError(sMsg + sFixMsg)

            elif newerFix:
                sMsg += ("\nCreating a new version NOT TO LOSE any potential WORK on '{}'.\n\n"
                         .format(sHeadName))
                if prompt:
                    res = confirmDialog(title='WARNING !',
                                        message=sMsg,
                                        button=['OK', 'Cancel'],
                                        defaultButton='Cancel',
                                        cancelButton='Cancel',
                                        dismissString='Cancel',
                                        icon="warning")
                    if res == "Cancel":
                        raise RuntimeWarning("Canceled !")
                else:
                    logMsg(sMsg, warning=True)

                sComment = "FIX: head file NEWER than latest version"
                bAutoUnlock = True if not self.getLockOwner(refresh=True) else False

                self.publishVersion(self.absPath(), comment=sComment,
                                    assertions=False, skipIfSame=False,
                                    autoLock=True, autoUnlock=bAutoUnlock,
                                    withSgVersion=False)

                return self if not returnVersion else versionFile

        elif strict:
            sMsg = sBaseMsg.format(hn=sHeadName, ht=sHeadTime,
                                   vn=sVersName, vt=sVersTime,
                                   orig=sOrigMsg, w=len(sVersName),
                                   cmp="OLDER")
            raise EnvironmentError(sMsg + sFixMsg)

        return versionFile

    def iterEditedOutcomeFiles(self):

        assert self.isPrivate(), "File is NOT private !"

        v, w = self.getEditNums()

        for sRcName, pubFile in self.iterOutcomeFiles():
            privFile = pubFile.getEditFile(v, w, weak=True)
            yield sRcName, privFile

    def getEditNums(self):

        editSuffixFmt = "-v{v:03d}.{w:03d}"
        editNameFmt = "{root}" + editSuffixFmt + "{ext}"

        parseRes = parse.parse(editNameFmt, self.name)
        if not parseRes:
            return None, None

        v = parseRes.named.get("v", None)
        w = parseRes.named.get("w", None)

        return v, w

    def iterOutcomeFiles(self, weak=False):

        pubFile = self if self.isPublic() else self.getPublicFile(fail=True)

        proj = pubFile.library.project

        damEntity = pubFile.getEntity()
        if damEntity:
            sOutRcList = []

            sSection, sCurRcName = pubFile.sectionAndNameFromConfig(fail=False)
            if (sSection and sCurRcName):
                sOutRcList = proj.getRcParam(sSection, sCurRcName, "outcomes", default=[])

            for sOutRcName in sOutRcList:
                bCreate = proj.getRcParam(sSection, sOutRcName, "auto_create", default=False)
                pubOutFile = damEntity.getRcFile("public", sOutRcName, fail=True, 
                                                 weak=weak, create=bCreate)
                yield sOutRcName, pubOutFile

    def getEditFile(self, v=None, w=None, weak=False):

        sSuffix = self.makeEditSuffix(v, w)
        return self.getPrivateFile(suffix=sSuffix, weak=weak)

    def makeEditSuffix(self, v=None, w=None):

        if v is None:
            v = self.currentVersion + 1

        sVersion = mkVersionSuffix(v)

        if w is not None:
            if isinstance(w, basestring):
                pass
            elif isinstance(w, int):
                w = padded(w)
            else:
                raise TypeError("argument 'w' must be of type <int> or <basestring>. Got {}."
                                .format(type(w)))
        else:
            w = padded(0)

        return "".join((sVersion, '.', w))

    def versionSuffix(self, v=None):
        if v is not None:
            if not isinstance(v, int):
                raise TypeError("argument 'v' must be of type <int>. Got {}."
                                .format(type(v)))
        else:
            v = self.currentVersion + 1

        return "".join(('-v', padded(v)))

    def copyToPrivateSpace(self, suffix="", existing="", dry_run=False, sourceFile=None):

        exisintValues = ('', 'keep', 'abort', 'replace', 'overwrite', 'fail', 'choose')
        if existing not in exisintValues:
            raise ValueError("Bad value for 'existing' kwarg: '{}'. Must be {}"
                             .format(existing, exisintValues))

        privFile = self.getPrivateFile(suffix=suffix, weak=True)

        if sourceFile:
            sSrcFilePath = sourceFile.absPath()
        else:
            sSrcFilePath = self.absPath()

        assert osp.isfile(sSrcFilePath), "File does NOT exist !"

        sPrivFilePath = privFile.absPath()
        # now let's make the private copy of that file
        if sSrcFilePath == sPrivFilePath:
            raise ValueError('Source and destination files are identical: "{0}".'
                             .format(sSrcFilePath))

        bDryRun = dry_run

        sPrivDirPath, sPrivFileName = osp.split(sPrivFilePath)
        if not osp.exists(sPrivDirPath):
            if not bDryRun:
                os.makedirs(sPrivDirPath)

        privLib = privFile.library

        bCopied = False
        bSameFiles = False

        def toRcFile(p):
            return privLib._weakFile(p) if bDryRun else privLib.getEntry(p)

        if osp.exists(sPrivFilePath):

            if existing == "":

                bSameFiles = filecmp.cmp(sSrcFilePath, sPrivFilePath, shallow=True)

                if not bSameFiles:

                    privFileTime = datetime.fromtimestamp(osp.getmtime(sPrivFilePath))
                    pubFileTime = datetime.fromtimestamp(osp.getmtime(sSrcFilePath))

                    sState = "an OLDER" if privFileTime < pubFileTime else "a NEWER"

                    sMsg = _COPY_PRIV_SPACE_MSG.format(sState, sPrivFileName,
                                                       privFileTime.strftime("%Y-%m-%d %H:%M"),
                                                       pubFileTime.strftime("%Y-%m-%d %H:%M"))

                    sConfirm = confirmDialog(title='WARNING !',
                                             message=sMsg.strip('\n'),
                                             button=['Keep', 'Overwrite', 'Cancel'],
                                             icon="warning")

                    if sConfirm == 'Cancel':
                        logMsg("Cancelled !", warning=True)
                        sConfirm = "abort"

                    existing = sConfirm.lower()
                else:
                    existing = "keep"

            if existing == 'abort':
                return None, bCopied
            elif existing == 'keep':
                return toRcFile(sPrivFilePath), bCopied
            elif existing == 'choose':
                if hostApp() and qtGuiApp():
                    privFile = self.choosePrivateFileToEdit()
                else:
                    privFile = self.lastEditFile()
                return privFile, bCopied
            elif existing == 'fail':
                raise RuntimeError("Private file already exists: '{}'"
                                   .format(sPrivFilePath))
            else:#existing in ('replace', 'overwrite')
                pass

        if bSameFiles:
            logMsg('\nAlready copied "{0}" \n\t to: "{1}"'.format(sSrcFilePath,
                                                                  sPrivFilePath))
        else:
            # logMsg('\nCoping "{0}" \n\t to: "{1}"'.format(sSrcFilePath, sPrivFilePath))
            _, bCopied = copyFile(sSrcFilePath, sPrivFilePath, dry_run=bDryRun)

        return toRcFile(sPrivFilePath), bCopied

    def choosePrivateFileToEdit(self):

        privDir = self.getPrivateDir()
        if not privDir:
            raise RuntimeError('Could not find the private directory !')

        sSuffix = self.makeEditSuffix(w='*')
        sNameFilter = pathSuffixed(self.name, sSuffix).replace(' ', '?')

        from PySide import QtGui
        sSrcFilePath, _ = QtGui.QFileDialog.getOpenFileName(None,
                                                            "Select a file to edit...",
                                                            privDir.absPath(),
                                                            sNameFilter
                                                            )
        if not sSrcFilePath:
            return None

        return privDir.library.getEntry(sSrcFilePath)

    def getPrivateFile(self, suffix="", weak=False, **kwargs):

        assert self.isPublic(), "File is NOT PUBLIC !"

        pubDir = self.parentDir()
        privDir = pubDir.getHomonym('private', weak=weak)
        if not privDir:
            return None

        sPrivDirPath = privDir.absPath()
        sPrivFileName = self.fileName()
        sPrivFilePath = pathJoin(sPrivDirPath, sPrivFileName)

        if suffix:
            sPrivFilePath = pathSuffixed(sPrivFilePath, suffix)

        if weak:
            return privDir.library._weakFile(sPrivFilePath, **kwargs)
        else:
            return privDir.library.getEntry(sPrivFilePath, **kwargs)

    def differsFrom(self, sNewVersPath, checksum=""):

        sNewVersSum = checksum

        sCurAbsPath = self.absPath()

        if sameFile(sCurAbsPath, sNewVersPath):
            return False, sNewVersSum

        sCurChecksum = self.getPrpty("checksum")
        if not sCurChecksum:
            return True, sNewVersSum

        if not sNewVersSum:
            sNewVersSum = sha1HashFile(sNewVersPath)

        bDiffers = (sNewVersSum != sCurChecksum)

        return bDiffers, sNewVersSum

    def getPublicFile(self, weak=False, fail=False, **kwargs):

        assert self.isPrivate(), "File is ALREADY PUBLIC !"

        pubFile = None

        privDir = self.parentDir()
        pubDir = privDir.getHomonym('public', weak=weak)
        if pubDir:

            sPubDirPath = pubDir.absPath()

            sPubFilename = self.strippedName()
            if (privDir == self.versionDir(weak=True)):
                v = self.versionFromName()
                sPubFilename = pathSuffixed(sPubFilename, mkVersionSuffix(v))

            sPubFilePath = pathJoin(sPubDirPath, sPubFilename)
            if weak:
                pubFile = pubDir.library._weakFile(sPubFilePath, **kwargs)
            else:
                pubFile = pubDir.library.getEntry(sPubFilePath, **kwargs)

        if (not pubFile) and fail:
            raise RuntimeError("Could not get public file from '{}'"
                               .format(self.absPath()))

        return pubFile

    def getPrivateDir(self, **kwargs):

        #assert self.isFile(), "File does NOT exist !"
        assert self.isPublic(), "File is NOT PUBLIC !"

        pubDir = self.parentDir()
        privDir = pubDir.getHomonym("private", **kwargs)
        return privDir

    @timer
    def getLatestBackupFile(self):

        backupDir = self.versionDir()
        if not backupDir:
            return None

        sNameFilter = pathSuffixed(self.name, '-v', '*')
        sEntryList = backupDir._qdir.entryList((sNameFilter,),
                                               filters=QDir.Files,
                                               sort=(QDir.Name | QDir.Reversed))
        if not sEntryList:
            return None

        sFilePath = pathJoin(backupDir.absPath(), sEntryList[0])
        return self.library.getEntry(sFilePath, dbNode=False)

    @timer
    def listBackupFiles(self):

        fileList = []

        backupDir = self.versionDir()
        if not backupDir:
            return fileList

        sNameFilter = pathSuffixed(self.name, '-v', '*')
        sEntryList = backupDir._qdir.entryList((sNameFilter,),
                                               filters=QDir.Files,
                                               sort=(QDir.Name | QDir.Reversed))
        if not sEntryList:
            return fileList

        getEntry = self.library.getEntry

        for sEntry in sEntryList:
            p = pathJoin(backupDir.absPath(), sEntry)
            fileList.append(getEntry(p, dbNode=False))

        return fileList

    def lastEditFile(self):

        privDir = self.getPrivateDir()
        if not privDir:
            return None

        sNameFilter = pathSuffixed(self.nextVersionName(), '*').replace(' ', '?')
        sEntryList = privDir._qdir.entryList((sNameFilter,),
                                               filters=QDir.Files,
                                               sort=(QDir.Name | QDir.Reversed))

        if not sEntryList:
            return None

        sFilePath = pathJoin(privDir.absPath(), sEntryList[0])
        return privDir.library.getEntry(sFilePath, dbNode=False)

    def assertEditedVersion(self, privFile, version=None, outcomes=True, remember=True):

        bPublishAsserted = privFile.publishAsserted

        iNxtVers = (self.currentVersion + 1) if version is None else version

        if not bPublishAsserted:

            assert privFile.isPrivate(), "File must live in a PRIVATE library !"
            assert not privFile.isReadOnly(), "File is READ-ONLY !"
            assert not privFile.isVersionFile(), "File is already a version !"

            p = privFile.absPath()
            self._assertPublishable(p)

            sPattern = pathSuffixed(self.name, '*')
            sSrcFilename = osp.basename(p)
            if not fnmatch(sSrcFilename, sPattern):
                raise AssertionError("Bad filename pattern: Expected '{}', got '{}'"
                                     .format(sPattern, sSrcFilename))

            iPrivVers = privFile.versionFromName()

            if iPrivVers < iNxtVers:
                msg = ("A v{} has already been published. You should be editing v{}."
                       .format(iPrivVers, iNxtVers))
                raise AssertionError(msg)

            elif iPrivVers > iNxtVers:
                msg = ("Got unexpected version {}. You should be editing v{}."
                       .format(iPrivVers, iNxtVers))
                raise AssertionError(msg)

        privOutcomeList = []
        if outcomes:
            missingItems = []
            for sRcName, outcomeFile in privFile.iterEditedOutcomeFiles():
                if outcomeFile.isFile():
                    privOutcomeList.append((sRcName, outcomeFile))
                elif not bPublishAsserted:
                    missingItems.append((sRcName, outcomeFile))

            if missingItems:
                sErrMsg = "Missing outcome files:\n"
                for sRcName, outcomeFile in missingItems:
                    sFixMsg = ""
                    if sRcName.endswith("capture"):
                        sFixMsg = "Do a 'Save And Capture' and retry publishing."
                    sErrMsg += "\n - " + (' : '.join((outcomeFile.name, sFixMsg)))

                if qtGuiApp():
                    sMsg = sErrMsg + "\n\nContinue publishing without these outcome files ?"
                    sResult = confirmDialog(title='WARNING !',
                                            message=sMsg,
                                            button=["Continue", "Abort"],
                                            defaultButton="Continue",
                                            cancelButton="Abort",
                                            dismissString="Abort",
                                            icon="warning")
                    if sResult == "Abort":
                        logMsg("Aborted !", warning=True)
                        raise AssertionError(sErrMsg.replace("\n\n", "\n"))
                else:
                    logMsg(sErrMsg, warning=True)

            if not bPublishAsserted:
                obsoleteItems = []
                for sRcName, outcomeFile in privOutcomeList:
                    timeDelta = privFile.fsMtime - outcomeFile.fsMtime
                    if timeDelta > timedelta(0, 600):
                        obsoleteItems.append((sRcName, outcomeFile))

                if obsoleteItems:
                    _, sRcName = self.sectionAndNameFromConfig(fail=True)
                    sErrMsg = ("Outcome files TOO OLD compared to current '{}':\n"
                               .format(sRcName))

                    for sRcName, outcomeFile in obsoleteItems:
                        sFixMsg = ""
                        if sRcName.endswith("capture"):
                            sFixMsg = "Do a 'Save And Capture' and retry publishing."
                        sErrMsg += "\n - " + (' : '.join((outcomeFile.name, sFixMsg)))

                    if qtGuiApp():
                        sResult = confirmDialog(title='WARNING !',
                                                message=sErrMsg,
                                                button=["Continue", "Abort"],
                                                defaultButton="Continue",
                                                cancelButton="Abort",
                                                dismissString="Abort",
                                                icon="warning")
                        if sResult == "Abort":
                            logMsg("Aborted !", warning=True)
                            raise AssertionError(sErrMsg.replace("\n\n", "\n"))
                    else:
                        logMsg(sErrMsg, warning=True)

            outcomePairs = tuple((f.getPublicFile(fail=True), f) for _, f in privOutcomeList)
            for pubOutcome, privOutcome in outcomePairs:
                pubOutcome.assertEditedVersion(privOutcome, version=iNxtVers,
                                               outcomes=False, remember=remember)

        if remember:
            privFile.publishAsserted = True

        return {"outcome_files":privOutcomeList}

    def publishEditedFile(self, privFile, **kwargs):

        if not privFile.publishAsserted:
            raise RuntimeError("DrcFile.assertEditedVersion() has not been applied to {} !"
                               .format(privFile))

        privFile.publishAsserted = False

        return self.publishVersion(privFile.absPath(), assertions=False, **kwargs)

    '@forceLog(log="debug")'
    def publishVersion(self, sNewVersPath, **kwargs):

        proj = self.library.project

        bAutoUnlock = kwargs.pop("autoUnlock", True)
        bSaveChecksum = kwargs.pop("saveChecksum", False)
        sNewVersSum = kwargs.pop("checksum", "")
        bAssertions = kwargs.pop("assertions", True)
        bSkipIfSame = kwargs.pop("skipIfSame", True)
        iSrcSize = kwargs.pop("sourceSize", None)
        bSgUpload = kwargs.pop("sgUpload", True)
        bSgUploadApart = kwargs.pop("sgUploadApart", kwargs.pop("uploadApart", True))

        sgVersion = None
        newVersFile = None

        if bAssertions:
            self._assertPublishable(sNewVersPath)

        bDifferent, sNewVersSum = self.differsFrom(sNewVersPath, checksum=sNewVersSum)
        if (not bDifferent) and bSkipIfSame:
            logMsg("Skipping version of {0}: Same file.".format(self))
            return newVersFile, sgVersion

        # first, get all needed infos from user or inputs
        try:
            prePublishInfos = self.beginPublish(sNewVersPath, **kwargs)
            if prePublishInfos is None:
                return newVersFile, sgVersion

            sComment = prePublishInfos["comment"]
            iNextVers = prePublishInfos["version"]
            sgVersionData = prePublishInfos["sg_version_data"]
            sgTask = sgVersionData["sg_task"]
            sSgUploadPath = sgVersionData.pop("sg_uploaded_movie", "")

            curVersFile = self.getVersionFile(self.currentVersion, weak=False)

        except Exception as e:
            self._abortPublish(e, newVersFile, sgVersion)
            raise

        # copy a first backup file if no version yet (usually an empty file)
        try:
            iCurVers = self.currentVersion
            if iCurVers == 0:
                initVersFile = self.getVersionFile(0, weak=True)
                if not initVersFile.exists():
                    initVersFile.createFromFile(self.absPath())
        except Exception as e:
            self._abortPublish(e, newVersFile, sgVersion)
            raise

        # create DbNode and DrcFile for new version.
        try:
            newVersFile = self._createVersion(sNewVersPath, iNextVers, sComment,
                                              saveChecksum=bSaveChecksum,
                                              checksum=sNewVersSum,
                                              sourceSize=iSrcSize)
        except Exception as e:
            self._abortPublish(e, newVersFile, sgVersion)
            raise

        # create shotgun version if possible else warn the user.
        if sgTask:
            bSgMandatory = proj.getVar("project", "sg_versions_mandatory", False)
            try:
                sgVersion = newVersFile.createSgVersion(sgVersionData, sComment)
                if not sgVersion:
                    raise RuntimeError("No Shotgun Version created !")
            except Exception as e:
                if bSgMandatory:
                    self._abortPublish(e, newVersFile, sgVersion)
                    raise
                else:
                    sMsg = "Failed to create Shotgun Version !\n\n\
Continue publishing WITHOUT Shotgun Version ??"
                    sResult = confirmDialog(title='WARNING !',
                                            message=sMsg,
                                            button=["Continue", "Abort"],
                                            defaultButton="Continue",
                                            cancelButton="Abort",
                                            dismissString="Abort",
                                            icon="warning")
                    if sResult == "Abort":
                        logMsg("Canceled !", warning=True)
                        return self._abortPublish(e, newVersFile, sgVersion)
                    else:
                        sMsg = "Failed to create Shotgun Version: " + toStr(e)
                        logMsg(sMsg, warning=True)

                sgVersion = None

        # copy source file as new version file
        while True:
            try:
                utcTime = toTimestamp(newVersFile.dbMtime)
                self.setUtime(utcTime, sourcePath=sNewVersPath)
                newVersFile.makeCopyOf(sNewVersPath, inPlace=True, refresh=False)
            except Exception as e:
                sMsg = "Failed to copy new version file: '{}'\n\n".format(newVersFile.name)
                sResult = confirmDialog(title='SORRY !',
                                        message=sMsg + toStr(e),
                                        button=["Retry", "Abort"],
                                        defaultButton="Retry",
                                        cancelButton="Abort",
                                        dismissString="Abort",
                                        icon="critical")
                if sResult == "Abort":
                    traceback.print_exc()
                    self._abortPublish(e, newVersFile, sgVersion)
                    raise RuntimeWarning(e.message)
                else:
                    continue
            else:
                break

        # copy source file over head file
        while True:
            bUndoable = True
            try:
                data = {"ongoing_copy":1}
                if isinstance(self, DrcPack) and self._dbnode:
                    if self._dbnode.getField("pkg_version_name_fixed", None) is None:
                        data["pkg_version_name_fixed"] = iNextVers
                
                self.copyValuesFrom(newVersFile, moreDbData=data)

                sAbsPath = self.absPath()
                if bDifferent:
                    bInPlaceCopy = False
                    try:
                        pathRename(sAbsPath, sAbsPath)
                    except OSError:
                        bInPlaceCopy = True

                    if bInPlaceCopy:
                        bUndoable = False

                    self.makeCopyOf(sNewVersPath, inPlace=bInPlaceCopy,
                                    refresh=False)
                else:
                    self.setUtime(utcTime)

            except Exception as e:
                sMsg = "Failed to update head file: '{}'\n\n".format(self.name)
                sResult = confirmDialog(title='SORRY !',
                                        message=sMsg + toStr(e),
                                        button=["Retry", "Abort"],
                                        defaultButton="Retry",
                                        cancelButton="Abort",
                                        dismissString="Abort",
                                        icon="critical")
                if sResult == "Abort":
                    traceback.print_exc()
                    if bUndoable:
                        self.copyValuesFrom(curVersFile)
                        self._abortPublish(e, newVersFile, sgVersion)
                    else:
                        try:
                            self._dbnode.setField("copy_error", toUnicode(e).strip())
                        except Exception as e2:
                            logMsg(toStr(e2), warning=True)
                        self._abortPublish(e)
                    raise RuntimeWarning(e.message)
                else:
                    continue
            else:
                break

        self.restoreLockState(autoUnlock=bAutoUnlock, refresh=False)
        self.refresh(dbNode=False)

        if sgVersion:
            if bSgUpload and sSgUploadPath:
                try:
                    proj.uploadSgVersion(sgVersion, sSgUploadPath, apart=bSgUploadApart)
                except Exception as e:
                    logMsg(toStr(e), warning=True)

        return newVersFile, sgVersion

    def beginPublish(self, sNewVersPath, comment="", autoLock=False, version=None,
                     sgTask=None, withSgVersion=True, checkLock=True, sgVersionData=None):
        logMsg(log='all')

        if sgVersionData is None:
            sgVersionData = {'sg_task':sgTask}
        elif not sgVersionData.get('sg_task'):
            sgVersionData['sg_task'] = sgTask

        if checkLock:
            self.ensureLocked(autoLock=autoLock)

        iNextVers = (self.currentVersion + 1)
        if version is not None:
            if version > self.currentVersion:
                iNextVers = version
            else:
                sMsg = ("'version' arg must be greater than current version: {}. Got {}."
                        .format(self.currentVersion, version))
                raise ValueError(sMsg)

        nextVersFile = self.getVersionFile(iNextVers, weak=True)

        bSgVersion = self.getParam('create_sg_version', False) if withSgVersion else False
        if bSgVersion:
            bSgMandatory = self.library.project.getVar("project", "sg_versions_mandatory", False)
            try:
                sgVersionData = self._beginPublishSgVersion(nextVersFile, sgVersionData)
                if bSgMandatory and (not sgVersionData):
                    raise RuntimeError("No Shotgun Task given or selected !")
            except Exception as e:
                if bSgMandatory:
                    raise
                else:
                    sMsg = "Could not get a Shotgun Task: \n\n{}\n\n\
Continue publishing WITHOUT Shotgun Version ??".format(toStr(e))
                    sResult = confirmDialog(title='WARNING !',
                                            message=sMsg,
                                            button=["Continue", "Abort"],
                                            defaultButton="Continue",
                                            cancelButton="Abort",
                                            dismissString="Abort",
                                            icon="warning")
                    if sResult == "Abort":
                        return
                    else:
                        sMsg = "Failed to get Shotgun Task: " + toStr(e)
                        logMsg(sMsg, warning=True)

        sComment = comment
        if not sComment:
            sComment, _ = promptForComment()
            if not sComment:
                raise RuntimeError("Comment has NOT been provided !")

        return {"comment":sComment,
                "version":iNextVers,
                "sg_version_data":sgVersionData
                }

    def _abortPublish(self, exc, versionFile=None, sgVersion=None):

        try:
            if versionFile:
                if versionFile._dbnode:
                    versionFile.deleteDbNode()

                if versionFile.exists():
                    versionFile.suppress(dbNode=False)

            if sgVersion:
                print "delete ", sgVersion
                self.library.project._shotgundb.sg.delete(sgVersion['type'],
                                                          sgVersion['id'])
        finally:
            self.restoreLockState()

            sMsg = "Publishing aborted: {0}".format(toStr(exc))
            logMsg(sMsg , warning=True)

        return versionFile, sgVersion

    def _assertPublishable(self, sNewVersPath, refresh=True):

        sSrcExt = osp.splitext(sNewVersPath)[1].lower()
        sCurExt = osp.splitext(self.name)[1].lower()
        if sSrcExt != sCurExt:
            raise EnvironmentError("Bad file extension: Expected '{}', got '{}'"
                                   .format(sCurExt, sSrcExt))

        latestFile = self.assertLatestFile(refresh=refresh)

        if latestFile:
            sAbsPath = self.absPath()
            open(sAbsPath, "a+b").close() #checks if allowed to write to the file

            #pathRename(sAbsPath, sAbsPath) #checks if the file can be deleted/renamed afterwards

        return latestFile

    def _beginPublishSgVersion(self, versionFile=None, sgVersionData=None):

        if sgVersionData is None:
            sgVersionData = {}

        in_sgTask = sgVersionData.get("sg_task")

        if not in_sgTask:
            damEntity = self.getEntity(fail=True)
            sTaskList = self.getParam("sg_tasks", default=[])
            if len(sTaskList) == 1:
                sStepName, sTaskName = splitStep(sTaskList[0])
                sgTask = damEntity.getSgTask(sTaskName, sStepName, fail=True)
            else:
                sStepCodes = self.getParam('sg_steps', None)
                sgTask = damEntity.chooseSgTask(sStepCodes, fromList=sTaskList)
        elif isinstance(in_sgTask, dict):
            sgTask = in_sgTask
        elif isinstance(in_sgTask, basestring):
            damEntity = self.getEntity(fail=True)
            sStepName, sTaskName = splitStep(in_sgTask)
            sgTask = damEntity.getSgTask(sTaskName, sStepName, fail=True)
        else:
            raise TypeError("'sgTask' kwarg must be {} or {}. Got {}."
                            .format(dict, basestring, type(in_sgTask)))

        sgVersionData["sg_task"] = sgTask

        sInStatus = sgVersionData.get("sg_status_list")
        if not sInStatus:
            self._setNewSgVersionStatus(sgVersionData)

        if versionFile:
            value = self.getParam("sg_path_to_movie", False)
            if value and (not isinstance(value, basestring)):
                sgVersionData["sg_path_to_movie"] = versionFile.envPath()

            value = self.getParam("sg_uploaded_movie", False)
            if value and (not isinstance(value, basestring)):
                sgVersionData["sg_uploaded_movie"] = versionFile.absPath()

        return sgVersionData

    def _setNewSgVersionStatus(self, sgVersionData):

        proj = self.library.project
        shotgundb = proj._shotgundb

        sgTask = sgVersionData["sg_task"]
        sTaskName = sgTask["content"]
        taskConf = proj.getVar("project", "sg_tasks_settings", {}).get(sTaskName.lower(), {})

        sValidStatusList = shotgundb.getAvailableStatuses("Version", "sg_status_list").keys()

        sConfStatus = self.getParam("sg_status", default="")
        if not sConfStatus:

            sConfStatusList = proj.getVar("project", "sg_publish_statuses")
            sStatusNameList = list(shotgundb.getStatus(s)["name"] for s in sConfStatusList
                                   if s in sValidStatusList)

            sMsg = "Choose a status for new version:"
            if qtGuiApp():
                from PySide import QtGui
                sStatusName, bOk = QtGui.QInputDialog.getItem(None, "Make your choice !",
                                                              sMsg, sStatusNameList,
                                                              current=0,
                                                              editable=False)
                if not bOk:
                    raise RuntimeError("No status selected !")
            else:
                sChoiceList = ["Cancel"] + sStatusNameList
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
                sStatusName = sChoice

            sStatusCode = shotgundb.getStatus(sStatusName)["code"]

        else:
            sStatusCode = shotgundb.getStatus(sConfStatus)["code"]
            if sStatusCode not in sValidStatusList:
                raise ValueError("Unexpected status: '{}'. Valid statuses: {}"
                                 .format(sStatusCode, sValidStatusList))

        sgVersionData["sg_status_list"] = sStatusCode

        sgStep = sgTask["step"]
        sStep = sgStep.get("name", sgStep.get("code", ""))

        if sStatusCode == "wfa" and sStep.lower() != "rendering" and taskConf.get("upd_status_art", False):
            sValidStatusList = shotgundb.getAvailableStatuses("Version", "sg_status_art")
            if sStatusCode in sValidStatusList:
                sgVersionData["sg_status_art"] = sStatusCode
#            else:
#                raise ValueError("Unexpected art status: '{}'. Valid statuses: {}"
#                                 .format(sStatusCode, sValidStatusList))
        return sgVersionData

    def _createVersion(self, sNewVersPath, v, sComment, saveChecksum=False,
                       checksum="", sourceSize=None):

        versionFile = self.getVersionFile(v, weak=True, dbNode=True, refresh=True)
        dbnode = versionFile._dbnode
        if dbnode:
            sMsg = ("Version ALREADY exists: {}"
                    .format(dbnode.dataRepr("file", "version", "origin", "time")))
            raise RuntimeError(sMsg)

        #sLoggedUser = self.library.project.loggedUser().loginName

        bIsPack = isinstance(self, DrcPack)

        if saveChecksum and bIsPack:
            logMsg("Package does not support checksum yet", warning=True)
            saveChecksum = False

        if saveChecksum:
            if not checksum:
                sNewChecksum = sha1HashFile(sNewVersPath)
            else:
                sNewChecksum = checksum

            if sNewChecksum:
                versionFile._setPrpty("checksum", sNewChecksum, write=False)

        versionFile._setPrpty("comment", sComment, write=False)
        versionFile._setPrpty("sourceFile", sNewVersPath, write=False)
        versionFile._setPrpty("currentVersion", v, write=False)

        iSrcSize = sourceSize
        if iSrcSize is None:
            if isPack(sNewVersPath):
                iSrcSize = readPackContent(sNewVersPath)["dir_size"]
            else:
                iSrcSize = osp.getsize(sNewVersPath)

        versionFile._setPrpty("sourceSize", iSrcSize, write=False)

        sOrigin = os.environ.get("DAVOS_SITE", "")
        if sOrigin:
            versionFile._setPrpty("origin", sOrigin, write=False)

        versionFile._setPrpty("syncPriority", self.syncPriority, write=False)

        bStereoLayer = False
        if bIsPack:
            sNameParts = osp.basename(sNewVersPath).lower().split("_")
            if len(sNameParts) > 1 and (sNameParts[0] == "lyr") and (sNameParts[-1] in ("left", "right")):
                bStereoLayer = True

        if self.syncAtNight or (iSrcSize > int(5e+9)) or bStereoLayer:
            versionFile._setPrpty("syncAtNight", True, write=False)
            versionFile._setPrpty("syncDisabled", True, write=False)
        else:
            versionFile._setPrpty("syncAtNight", self.syncAtNight, write=False)
            versionFile._setPrpty("syncDisabled", self.syncDisabled, write=False)

        sPropertyList = ("checksum", "comment", "currentVersion",
                         "sourceFile", "sourceSize", "origin",
                         "syncDisabled", "syncAtNight", "syncPriority",
                         )
        versData = versionFile.dataToStore(sPropertyList)

        syncData = self.getSyncData()
        versData.update(syncData)

        versData = dict((k, v) for k, v in versData.iteritems() if v not in ("", None))
        versData['file'] = versionFile.dbPath()
        versData["ongoing_copy"] = 1

        headNode = self.loadDbNode()

        logMsg("Creating version node: {}".format(versData), log="debug")
        versNode = self.library._db.createVersion(headNode.id_, versData)
        if not versNode:
            raise RuntimeError("Could not create DbNode for {} !".format(versionFile))

        versionFile._cacheDbNode(versNode)

        return versionFile

    def createSgVersion(self, in_sgVersionData, comment=""):

        assert self.isPublic(), 'File is NOT PUBLIC !'
        assert self.isVersionFile(), "File is NOT a VERSION !"

        proj = self.library.project

        sgVersionData = in_sgVersionData.copy()
        sgTask = sgVersionData.pop("sg_task").copy()

        if "entity" not in sgTask:
            raise ValueError("'sgTask' arg must contain an 'entity' key !")

        sgEntity = sgTask.pop("entity")

        sVersionName = self.sgVersionName()
        sComment = comment
        if not comment:
            sComment = self.comment

        sgVersionData.update({"created_at":self.dbMtime})

        filters = [["created_at", "less_than", self.dbMtime]]
        prevSgVersList = proj.findSgVersions(sgEntity, rcEntry=self,
                                             moreFilters=filters, limit=1)
        if prevSgVersList:
            prevSgVers = prevSgVersList[0]
            sgRelease = prevSgVers["sg_current_release_version"]
            if sgRelease:
                sgVersionData["sg_current_release_version"] = sgRelease

        sgVersion = proj.createSgVersion(sVersionName,
                                         sgEntity,
                                         sgTask,
                                         sComment,
                                         self.envPath(),
                                         moreData=sgVersionData)

        sStatus = sgVersion.get("sg_status_list")
        sgStep = sgTask["step"]
        sStep = sgStep.get("name", sgStep.get("code", ""))
        
        if sStatus == "wfa" and sStep.lower() != "rendering":
            taskData = {"sg_status_list":"wfa"}
            try:
                proj.updateSgEntity(sgTask, **taskData)
            except Exception as e:
                logMsg(toStr(e), warning=True)

        return sgVersion

    def getSgVersion(self, create=False):

        proj = self.library.project

        sgVersion = proj.getSgVersion(self)

        if (sgVersion is None) and create:
            sgVersion = proj.publishSgVersions([self])[0]

        return sgVersion

    def sgVersionName(self):
        sBaseName, sExt = osp.splitext(self.name)
        if sExt.lower() in (".ma", ".mb"):
            return sBaseName
        return self.name

    def getVersionFile(self, v, weak=False, fail=False, dbNode=True, refresh=True):

        assert self.isPublic(), "File is NOT PUBLIC !"
        assert not self.isVersionFile(), "File is already a version !"

        if v == -1:
            if self._askedToRefresh(refresh):
                self.refresh(simple=True)
            v = self.currentVersion

        sFilename = ""
        if isinstance(self, DrcPack) and self._dbnode:
            fixedAtVersion = self._dbnode.getField("pkg_version_name_fixed", None)
            if (fixedAtVersion is None) or (v < fixedAtVersion):
                sFilename = DrcFile.nameFromVersion(self, v)

        if not sFilename:
            sFilename = self.nameFromVersion(v)

        sFilePath = pathJoin(self.versionDirPath(), sFilename)

        if weak:
            versFile = self.library._weakFile(sFilePath, dbNode=dbNode)
        else:
            versFile = self.library.getEntry(sFilePath, dbNode=dbNode)

        if fail and (not versFile):
            raise RuntimeError("No such version file: '{}'".format(sFilePath))

        return versFile

    def latestVersionFile(self, refresh=True):
        try:
            return next(self.iterVersionFiles(refresh=refresh))
        except StopIteration:
            return None

    def listVersionFiles(self, *args, **kwargs):
        return tuple(self.iterVersionFiles(*args, **kwargs))

    def iterVersionFiles(self, refresh=True):

        assert self.isPublic(), "File is NOT PUBLIC !"
        assert not self.isVersionFile(), "File is already a version !"

        if self._askedToRefresh(refresh):
            self.refresh(simple=True)

        sDirPath = self.versionDirPath()
        getEntry = self.library.getEntry

        for v in xrange(self.currentVersion, -1, -1):
            sFilePath = pathJoin(sDirPath, self.nameFromVersion(v))
            versFile = getEntry(sFilePath, dbNode=False)
            if versFile:
                yield versFile

    def getHeadFile(self, fail=False, dbNode=True):

        sFilename , sExt = osp.splitext(self.name)

        parentDir = self.parentDir().parentDir()

        sHeadDirPath = parentDir.absPath()
        sHeadFilename = sFilename.rsplit('-v', 1)[0] + sExt
        sHeadFilePath = pathJoin(sHeadDirPath, sHeadFilename)

        headFile = self.library.getEntry(sHeadFilePath, dbNode=dbNode)
        if (not headFile) and fail:
            raise RuntimeError("Could not get head file for version {}"
                               .format(self))
        return headFile

    def ensureLocked(self, autoLock=False, refresh=True):

        sLockOwner = self.getLockOwner(refresh=refresh)
        if not autoLock:
            if not sLockOwner:
                sMsg = u'"{0}" is not locked !'.format(self.name)
                raise RuntimeError(sMsg)

        if not self.setLocked(True, owner=sLockOwner):
            raise RuntimeError(u"Could not lock the file !")

        return sLockOwner

    def restoreLockState(self, autoUnlock=False, refresh=True):
        logMsg(log='all')

        try:
            sPrevLock = self._previousLock
            sLoggedUser = self.library.project.loggedUser().loginName

            bRestore = (sPrevLock in ("", sLoggedUser))

            if autoUnlock:
                bRestore = bRestore or (sPrevLock == "NoLockToRestore")
                bLock = False
                logMsg("auto-unlocking", log='debug')
            else:
                bRestore = bRestore and (sPrevLock != "NoLockToRestore")
                bLock = True if sPrevLock else False
                logMsg("restoring lock to {}".format(bLock), log='debug')

            if bRestore:
                self.setLocked(bLock, owner=sLoggedUser, refresh=False)
                if refresh:
                    self.refresh(dbNode=False)
        finally:
            self._previousLock = "NoLockToRestore"

    def createFromFile(self, sSrcFilePath, refresh=True):

        sAbsPath = self.absPath()

        assert not self.exists(), "File or directory already created: '{}'".format(sAbsPath)
        assert osp.exists(sSrcFilePath), "No such file or directory: '{}'".format(sSrcFilePath)

        sAbsDirPath = self.absDirPath()
        if not osp.exists(sAbsDirPath):
            os.makedirs(sAbsDirPath)

        self.makeCopyOf(sSrcFilePath)

        if refresh:
            self.refresh()

        return True

    @setWaitCursor
    def makeCopyOf(self, sSrcFilePath, **kwargs):

        bRefresh = kwargs.pop("refresh", False)

        if self._askedToRefresh(bRefresh):
            self.refresh(simple=True)

        dbnode = self._dbnode
        if dbnode:
            if not dbnode.getField("ongoing_copy"):
                dbnode.setField("ongoing_copy", 1)

        res = self._makeCopyOf(sSrcFilePath, **kwargs)

        if dbnode:
            dbnode.setData({"ongoing_copy":None, "copy_error":None})

        return res

    def _makeCopyOf(self, sSrcFilePath, **kwargs):

        bDryRun = kwargs.pop("dryRun", False)
        bInPlace = kwargs.pop("inPlace", False)

        return fsutils.copyFile(sSrcFilePath, self.absPath(),
                                in_place=bInPlace, dry_run=bDryRun)

    def versionDir(self, weak=False):

        if weak:
            backupDir = self.library._weakDir(self.versionDirPath(), dbNode=False)
        else:
            backupDir = self.library.getEntry(self.versionDirPath(), dbNode=False)

        return backupDir

    def versionDirPath(self):

        sVersionDirName = "_version"

        sDirPath = self.absDirPath()
        sDirList = pathSplitDirs(sDirPath)

        if pathEqual(sDirList[-1], sVersionDirName):
            return sDirPath

        return pathJoin(self.absDirPath(), sVersionDirName)

    def setLocked(self, bLock, **kwargs):
        logMsg(log='all')

        self._previousLock = "NoLockToRestore"

        if not kwargs.get("force", False):

            sLockOwner = kwargs.get("owner", "NoEntry")
            if sLockOwner == "NoEntry":
                sLockOwner = self.getLockOwner()

            if (not bLock) and (not sLockOwner):
                return True

            sLoggedUser = self.library.project.loggedUser(force=True).loginName

            if sLockOwner:
                if sLockOwner == sLoggedUser:
                    if bLock:
                        return True
                else:
                    if kwargs.get("warn", True):
                        self.__warnAlreadyLocked(sLockOwner)
                    return False

            #save the lock state so we can restore it later with restoreLockState()
            self._previousLock = sLockOwner

        if self._setPrpty('locked', bLock):
            if kwargs.get("refresh", True):
                self.refresh(dbNode=False)
            return True

        return False

    def getLockOwner(self, refresh=True):

        if self._askedToRefresh(refresh):
            self.refresh()

        if self.getPrpty("locked"):
            sLockOwner = self.getPrpty("lockOwner")
            if not sLockOwner:
                raise ValueError('Invalid value for lockOwner: "{0}"'.format(self))
            return sLockOwner

        return ""

    def setSyncRules(self, in_sRuleList, **kwargs):

        bRefresh = kwargs.get("refresh", True)
        bDryRun = kwargs.get("dryRun", False)

        ruledEntry = None
        if not in_sRuleList:
            sRuleList, ruledEntry = self.inheritedSyncRules()
        else:
            sRuleList = in_sRuleList

        # set sync rules before actually applying sync data on each child nodes
        if self._askedToRefresh(bRefresh):
            self.refresh(simple=True)

        db = self.library._db

        curNodeId = self._dbnode.id_
        versIds = db.findNodes({"#parent":curNodeId}, sort={"version":-1},
                                limit=1, returnIds=True)
        if versIds:
            updIds = (curNodeId, versIds[0])
        else:
            updIds = (curNodeId,)

        syncData = self._evalSyncRules(sRuleList)
        print self.relPath(), "will apply sync flags:"
        pprint(syncData)
        if ruledEntry:
            print 'inherited from', ruledEntry.dbPath()

        if (not bDryRun) and self.getPrpty("syncRules") != in_sRuleList:
            if not self._setPrpty("syncRules", in_sRuleList):
                return False

        if not bDryRun:
            recs = db._update(updIds, syncData)
            self._dbnode.refresh(recs[0])

        return True

    def nextVersionName(self):
        v = self.currentVersion + 1
        return self.nameFromVersion(v)

    def nameFromVersion(self, v):
        return pathSuffixed(self.name, mkVersionSuffix(v))

    def strippedName(self):
        sBaseName, sExt = osp.splitext(self.name)
        return sBaseName.rsplit('-v', 1)[0] + sExt

    def producerFromConfig(self):

        proj = self.library.project

        data = self.contextFromPath()
        sSection = data.get("section")
        sRcName = data.get("resource")

        if not (sSection and sRcName):
            return "", ""

        for sProducer, outcomes in proj.iterConfigOutcomes(sSection):
            if sRcName in outcomes:
                damEntity = proj._entityFromContext(data)
                return sProducer, damEntity.getPath("public", sProducer)

        return "", ""

    def getDbNodeInitData(self, data=None, **kwargs):
        initData = DrcEntry.getDbNodeInitData(self, data=data, **kwargs)
        iSyncPrio = self.getParam("default_sync_priority", None)
        if iSyncPrio:
            initData["sync_priority"] = iSyncPrio
        return initData

    def assertFreeToPublish(self):

        sProducer, sPath = self.producerFromConfig()
        if sProducer:
            raise EnvironmentError("File is an outcome of '{}'."
                                   .format(osp.basename(sPath)))
        return True

    def isReadOnly(self):
        return ("readonly" in self.name)

    def isVersionFile(self):
        return (self.parentDir(weak=True) == self.versionDir(weak=True))

    def imagePath(self):
        sRoot, sExt = osp.splitext(self.absPath())
        sImgPath = sRoot + sExt.replace('.', '_') + "_preview.jpg"
        return sImgPath

    def sortingGroupId(self):
        return 3

    def suppress(self, dbNode=True):
        os.remove(self.absPath())
        if dbNode:
            self.deleteDbNode()

    def showInExplorer(self, **kwargs):

        if not self.exists():
            return self.parentDir().showInExplorer()

        return DrcEntry.showInExplorer(self, isFile=True, **kwargs)

    def absToRelPath(self, sAbsPath):
        raise NotImplementedError('Not applicable to a File')

    def relToAbsPath(self, sRelPath):
        raise NotImplementedError('Not applicable to a File')

    def __warnAlreadyLocked(self, sLockOwner, **kwargs):
        sMsg = u'{1}\n\n{2:^{0}}\n\n{3:^{0}}'.format(len(self.name) + 2,
                                                     '"{0}"'.format(self.name),
                                                     "locked by",
                                                     (sLockOwner + " !").upper())
        confirmDialog(title="FILE LOCKED !",
                      message=sMsg,
                      button=["OK"],
                      defaultButton="OK",
                      cancelButton="OK",
                      dismissString="OK",
                      icon=kwargs.pop("icon", "critical"))
        return

class DrcPack(DrcFile):

    classUiPriority = 2

    propertiesDctItems = DrcFileProperties
    propertiesDct = dict(propertiesDctItems)

    def __init__(self, drcLibrary, absPathOrInfo=None, **kwargs):

        self.__contentInfo = {}
        self.__contentFileStat = None

        super(DrcPack, self).__init__(drcLibrary, absPathOrInfo, **kwargs)

    def _assertPublishable(self, sSrcPackPath, refresh=True):

        dirStat = assertPack(sSrcPackPath)
        writePackContent(sSrcPackPath, dirStat=dirStat)

        latestFile = self.assertLatestFile(refresh=refresh)
        if latestFile:
            p = self.contentFilePath()
            if osp.exists(p):
                open(p, "a+b").close()

        return latestFile

    def differsFrom(self, sNewVersPath, checksum=""):

        sCurAbsPath = self.absPath()

        if sameFile(sCurAbsPath, sNewVersPath):
            return False, ""

        return True, ""

    def _makeCopyOf(self, sSrcPackPath, **kwargs):

        bInPlace = kwargs.pop("inPlace", False)
        bDryRun = kwargs.pop("dryRun", False)
        beforeCopyFunc = kwargs.pop("beforeCopyCall", None)

        sCurRelPath = self.relPath()
        sDstPackPath = self.absPath()

        if sameFile(sSrcPackPath, sDstPackPath):
            sMsg = u"Source and destination files are the same:"
            sMsg += u"\n         source: ", sSrcPackPath
            sMsg += u"\n    destination: ", sDstPackPath
            raise EnvironmentError(sMsg)

        srcContent = readPackContent(sSrcPackPath, fail=False)
        sSrcFileList = srcContent["dir_subfiles"]
        sSrcDirList = srcContent["dir_subdirs"]

        sNewDirList = []
        sNewFileList = []
        sUpdFileList = []
        sSupFileList = []
        sSupDirList = []

        sTmpPackPath = ""
        try:
            dstStat = os.stat(sDstPackPath)
        except OSError:
            sNewDirList = sSrcDirList
            sNewFileList = sSrcFileList
            os.mkdir(sDstPackPath)
        else:# destination already exists
            if not isDirStat(dstStat):
                sMsg = ("Destination already exists but is NOT a directory: '{}'"
                        .format(sDstPackPath))
                raise EnvironmentError(sMsg)

            if not bInPlace:
#                pathRename(sDstPackPath, sDstPackPath)
                sTmpPackPath = sDstPackPath + "--tmp--"
                os.mkdir(sTmpPackPath)

                sNewDirList = sSrcDirList
                sNewFileList = sSrcFileList
            else:
                dstContent = readPackContent(sDstPackPath)
                sDstFileList = dstContent["dir_subfiles"]
                sDstDirList = dstContent["dir_subdirs"]

                sNewDirList = list(sSubDir for sSubDir in sSrcDirList
                                        if sSubDir not in sDstDirList)

                for sSubFile in sSrcFileList:
                    if sSubFile in sDstFileList:
                        sUpdFileList.append(sSubFile)
                    else:
                        sNewFileList.append(sSubFile)

                sSupFileList = list(sSubFile for sSubFile in sDstFileList
                                    if sSubFile not in sSrcFileList)

                sSupDirList = list(sSubDir for sSubDir in sDstDirList
                                   if sSubDir not in sSrcDirList)

        sCopyPackPath = sTmpPackPath if sTmpPackPath else sDstPackPath

        if beforeCopyFunc:
            beforeCopyFunc()

        try:
            # updates existing destination files
            n = len(sUpdFileList)
            for i, sUpdFile in enumerate(sUpdFileList):

                sSrcPath = pathJoin(sSrcPackPath, sUpdFile)
                sDstPath = pathJoin(sCopyPackPath, sUpdFile)

                bInPlaceCopy = False
                try:
                    pathRename(sDstPath, sDstPath)
                except OSError:
                    bInPlaceCopy = True

                print "update {}/{} files: {}".format(i + 1, n, pathJoin(sCurRelPath, sUpdFile))

                if not bDryRun:
                    fsutils.copyFile(sSrcPath, sDstPath, in_place=bInPlaceCopy,
                                     preserve_times=True, preserve_mode=True,
                                     verbose=0)

            # creates new directories into destination
            n = len(sNewDirList)
            for i, sNewDir in enumerate(sNewDirList):
                sDirPath = pathJoin(sCopyPackPath, sNewDir)
                print "create {}/{} dirs: {}".format(i + 1, n, pathJoin(sCurRelPath, sNewDir))
                if not bDryRun:
                    os.makedirs(sDirPath)

            # copies new files to destination
            n = len(sNewFileList)
            for i, sNewFile in enumerate(sNewFileList):

                sSrcPath = pathJoin(sSrcPackPath, sNewFile)
                sDstPath = pathJoin(sCopyPackPath, sNewFile)

                print "copy {}/{} files: {}".format(i + 1, n, pathJoin(sCurRelPath, sNewFile))
                if not bDryRun:
                    fsutils.copyFileData(sSrcPath, sDstPath,
                                         preserve_times=True, preserve_mode=True)

            # remove no longer used directories from destination
            tree = OrderedTree.fromPaths(sSupDirList + sSupFileList)
            sDeleteList = []
            for p, subTree in tree.walk():
                if p in sSupDirList:
                    sDeleteList.append(p)
                    subTree.clear()# don't walk futher

            n = len(sDeleteList)
            for i, sDelDir in enumerate(sDeleteList):
                sDirPath = pathJoin(sCopyPackPath, sDelDir)
                print "delete {}/{} dirs: {}".format(i + 1, n, pathJoin(sCurRelPath, sDelDir)),
                e = None
                if not bDryRun:
                    try:
                        self.removeTree(sDirPath)
                    except OSError as e:
                        pass
                print "- Error: " + toStr(e) if e else ""

            sDeleteList = tuple(p for p in tree.iterPaths() if p in sSupFileList)

            n = len(sDeleteList)
            for i, sDelFile in enumerate(sDeleteList):
                sFilePath = pathJoin(sCopyPackPath, sDelFile)
                print "delete {}/{} files: {}".format(i + 1, n, pathJoin(sCurRelPath, sDelFile)),
                e = None
                if not bDryRun:
                    try:
                        os.remove(sFilePath)
                    except OSError as e:
                        pass
                print "- Error: " + toStr(e) if e else ""

            if sTmpPackPath:
                if os.name == "nt": # on nt platform, destination must be removed first
                    self.removeTree(sDstPackPath)
                pathRename(sTmpPackPath, sDstPackPath)
        finally:
            if sTmpPackPath and osp.exists(sTmpPackPath):
                self.removeTree(sTmpPackPath)

        return {"new_files":sNewFileList,
                "new_dirs": sNewDirList,
                "upd_files":sUpdFileList,
                "del_files":sSupFileList,
                "del_dirs":sSupDirList,
                }

    @classmethod
    def roboCopy(cls, sSrcPath, sDstPath, **kwargs):

        bDryRun = kwargs.pop("dryRun", False)
        bSummary = kwargs.pop("summary", True)
        bInPlace = kwargs.pop("inPlace", False)

        sDryRun = "/L" if bDryRun else ""
        sNoSummary = "/NJS" if not bSummary else ""

        if sameFile(sSrcPath, sDstPath):
            sMsg = u"Source and destination files are the same:"
            sMsg += u"\n    source:      ", sSrcPath
            sMsg += u"\n    destination: ", sDstPath
            raise EnvironmentError(sMsg)

        sTmpPath = ""
        try:
            dstStat = os.stat(sDstPath)
        except OSError:
            pass
        else:
            if not isDirStat(dstStat):
                sMsg = ("Destination already exists but is NOT a directory: '{}'"
                        .format(sDstPath))
                raise EnvironmentError(sMsg)

            if not bInPlace:
                pathRename(sDstPath, sDstPath)
                sTmpPath = sDstPath + "--tmpcopy--"

        sCopyPath = sTmpPath if sTmpPath else sDstPath

        args = ["robocopy",
        osp.normpath(sSrcPath), osp.normpath(sCopyPath), "*.*",
        sDryRun, sNoSummary, "/FFT", "/NDL", "/NJH", "/MIR",
        "/UNICODE", "/DCOPY:T", "/R:0",
        "/XF", "Thumbs.db", "/XD", ".*"
        ]
        if bInPlace:
            args.extend(["/IS", "/IT", "/Z"])

        sCmd = subprocess.list2cmdline((a for a in args if a))
        print sCmd
        print u"\nCopying '{}'\n     to '{}'".format(sSrcPath, sDstPath)

        try:
            retCode = subprocess.call(sCmd)
            if retCode > 7:
                raise OSError("robocopy failed with status: {}".format(retCode))

            if sTmpPath:
                if os.name == "nt": # on nt platform, destination must be removed first
                    cls.removeTree(sDstPath)
                pathRename(sTmpPath, sDstPath)
        finally:
            if sTmpPath and osp.exists(sTmpPath):
                cls.removeTree(sTmpPath)

        return retCode

    def lastModifiedTime(self):
        try:
            fsStat = os.stat(self.contentFilePath())
        except OSError:
            return 0
        return fsStat.st_mtime

    def setUtime(self, t, **kwargs):

        osUtime = os.utime

        sAbsDirPath = kwargs.get("sourcePath", self.absPath())
        bContent = kwargs.get("content", True)

        if bContent:
            packContent = readPackContent(sAbsDirPath)

            for sSubFile in packContent["dir_subfiles"]:
                try:
                    osUtime(pathJoin(sAbsDirPath, sSubFile), (t, t))
                except OSError:
                    pass

            for sSubDir in packContent["dir_subdirs"]:
                try:
                    osUtime(pathJoin(sAbsDirPath, sSubDir), (t, t))
                except OSError:
                    pass
        else:
            osUtime(mkPackFilePath(sAbsDirPath), (t, t))

        osUtime(sAbsDirPath, (t, t))

    def getFileSize(self):
        return self.contentInfo().get("dir_size", 0)

    def contentInfo(self):

        #print getCaller(fo=0)
        #print "\n", self.dbPath(), "contentInfo", getCaller(fo=False)

        newInfo = {}

        try:
            fsStat = os.stat(self.contentFilePath())
        except OSError:# content file not found
#            logMsg("Package file not found: {}."
#                   .format(self.contentFilePath()), warning=True)
            pass
        else:
            curStat = statSig(fsStat)
            prevStat = self.__contentFileStat
            curInfo = self.__contentInfo

            #print prevStat, curStat, prevStat != curStat
            if prevStat != curStat:
                if fsStat.st_size:
                    newInfo = readPackContent(self.absPath())

                self.__contentInfo = newInfo

            else:
                newInfo = curInfo

            self.__contentFileStat = curStat

        #print newInfo

        return newInfo

    def nameFromVersion(self, v):
        return self.name + mkVersionSuffix(v)

    def contentFilePath(self):
        return mkPackFilePath(self.absPath())

    def hasChildren(self):
        return True

    def iconSource(self):
        return mkIconPath("package_folder.png")

    def sortingGroupId(self):
        return 2

    def suppress(self, dbNode=True):
        self.removeTree(self.absPath())
        if dbNode:
            self.deleteDbNode()

    @staticmethod
    def removeTree(sDirPath):

        sRootPath, sDirName = osp.split(sDirPath)
        for sRand in _get_candidate_names():
            sTmpPath = pathJoin(sRootPath, ".wasted--{}--{}".format(sDirName, sRand))
            if not osp.exists(sTmpPath):
                break

        pathRename(sDirPath, sTmpPath)
        shutil.rmtree(sTmpPath, ignore_errors=True)

