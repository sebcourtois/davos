
import os
import os.path as osp
from fnmatch import fnmatch

from PySide.QtCore import QFileInfo

from pytd.util.logutils import logMsg

from pytd.util.sysutils import listClassesFromModule, getCaller
from pytd.util.qtutils import toQFileInfo
from pytd.util.fsutils import pathNorm, normCase, pathStartsWith, pathJoin
from pytd.util.fsutils import pathRelativeTo, addEndSlash, pathRedir

from davos.core import drctypes
from davos.core.drctypes import DrcEntry, DrcDir, DrcFile, DrcPack
from davos.core.utils import isPack, insidePack


class DrcLibrary(DrcDir):

    classLabel = "library"
    classReprAttr = "fullName"
    classUiPriority = 0

    classDir = DrcDir
    classFile = DrcFile
    classPack = DrcPack

    def __init__(self, sLibSection, sLibPath, sSpace="", project=None, **kwargs):

        self._cachedEntries = {}
        self._cachedDbNodes = {}

        sOwner = kwargs.pop("owner", "")

        self.sectionName = sLibSection
        self.fullName = DrcLibrary.makeFullName(sOwner, sSpace, sLibSection)
        self.space = sSpace
        self.project = project
        self.owner = sOwner

        super(DrcLibrary, self).__init__(self, sLibPath, **kwargs)

    @property
    def _itemmodel(self):
        proj = self.project
        return proj._itemmodel if proj else None

    @property
    def _db(self):
        proj = self.project
        return proj._db if proj else None

    def loadData(self, fileInfo, **kwargs):
        logMsg(log="all")

        super(DrcLibrary, self).loadData(fileInfo, **kwargs)

        self.label = self.name if not self.project.showPrivateLibraries else self.fullName

    def addModelRow(self):

        model = self._itemmodel
        if model:
            model.loadRow(self, model)

    def displayModelRow(self):

        if (self.space == "private"):
            return self.project.showPrivateLibraries

        return True

    @staticmethod
    def makeFullName(*names):
        return "|".join(n for n in names if n)

    @staticmethod
    def listUiClasses():
        return sorted((cls for (_, cls) in listClassesFromModule(drctypes.__name__)
                            if hasattr(cls, "classUiPriority")), key=lambda c: c.classUiPriority)

    def entryFromDbPath(self, sDbPath, **kwargs):
        bWeak = kwargs.pop("weak", False)

        sAbsPath = self.dbToAbsPath(sDbPath)
        if bWeak:
            if sDbPath.endswith("/"):
                return self._weakDir(sAbsPath, **kwargs)
            else:
                return self._weakFile(sAbsPath, **kwargs)
        else:
            return self.getEntry(sAbsPath, **kwargs)

    def getEntry(self, pathOrInfo, weak=False, rcType=None, dbNode=True, **kwargs):
        logMsg(log="all")
        """
        weak means that we do not check if the path exists.  
        """

        fileInfo = None
        sRelPath = ""

        if isinstance(pathOrInfo, QFileInfo):
            sAbsPath = pathOrInfo.absoluteFilePath()
            fileInfo = pathOrInfo
        elif isinstance(pathOrInfo, basestring):
            sAbsPath = pathNorm(pathOrInfo)
            if not osp.isabs(sAbsPath):
                sRelPath = sAbsPath
                sAbsPath = self.relToAbsPath(sRelPath)
        else:
            raise TypeError("argument 'pathOrInfo' must be of type <QFileInfo> \
                            or <basestring>. Got {}.".format(type(pathOrInfo)))

        #ensures that absolute path starts with the same library's absolute path that is defined in the config.
        sLibAbsPath = self.absPath()
        sAbsPath = pathRedir(sAbsPath, sLibAbsPath, sLibAbsPath, fail=False)

        # entries are cached using their relative path the the library they belong to.
        if not sRelPath:
            sRelPath = self.absToRelPath(sAbsPath) if osp.isabs(sAbsPath) else sAbsPath

        # try to get an already cached entry...
        rcCacheKey = pathNorm(sRelPath, case=True)
        rcEntry = self._cachedEntries.get(rcCacheKey)
        if rcEntry:
            rcEntry.loadData(rcEntry._qfileinfo, dbNode=dbNode)
            if weak:
                return rcEntry
            else:
                return rcEntry if rcEntry.exists() else None

        if not weak:
            sIgnorePatterns = ("*.db", ".*")
            sName = osp.basename(sAbsPath)
            for sPattern in sIgnorePatterns:
                if fnmatch(sName, sPattern):
                    return None

        if not fileInfo:
            fileInfo = toQFileInfo(sAbsPath)

        cls = self.__class__
        # no cached entry found so make a new instance
        if weak:
            if rcType:
                rcCls = rcType
                if (rcCls is cls.classFile) and isPack(sAbsPath):
                    rcCls = cls.classPack
            else:
                if osp.splitext(sAbsPath)[1]:
                    rcCls = cls.classFile
                elif isPack(sAbsPath):
                    rcCls = cls.classPack
                else:
                    rcCls = cls.classDir
        else:
            if fileInfo.isDir():
                if isPack(sAbsPath):
                    rcCls = cls.classPack
                else:
                    rcCls = cls.classDir
            elif fileInfo.isFile():
                rcCls = cls.classFile
            else:
                return None

        if (rcCls is not cls.classPack) and insidePack(sAbsPath):
            rcCls = DrcEntry

        rcEntry = rcCls(self, fileInfo, dbNode=dbNode, **kwargs)

        return rcEntry

    def contains(self, sAbsPath):
        return pathStartsWith(sAbsPath, self.absPath())

    def absToRelPath(self, sAbsPath):
        return pathRelativeTo(sAbsPath, self.absPath())

    def relToAbsPath(self, sRelPath):
        return pathJoin(self.absPath(), sRelPath)

    def absToEnvPath(self, sAbsPath, envVar=""):

        if not envVar:
            sEnvVars = self.getVar(self.space + "_path_envars", default=None)
            if not sEnvVars:
                raise RuntimeError("No Env. variables configured for {}", self)
            sEnvVar = sEnvVars[0]
        else:
            sEnvVar = envVar

        if sEnvVar not in os.environ:
            raise EnvironmentError("No such env. variable: '{}'".format(sEnvVar))

        return pathRedir(sAbsPath, self.absPath(), "$" + sEnvVar)

    def absToDbPath(self, sAbsPath):

        bEndSlash = sAbsPath.endswith("/")

        sDbPath = pathRedir(sAbsPath, self.absPath(), self.dbPath())

        if bEndSlash:
            sDbPath = addEndSlash(sDbPath)

#        if sDbPath == sAbsPath:
#            raise ValueError("{} could not convert absolute to DB path: '{}'"
#                                 .format(self, sAbsPath))
        return sDbPath

    def dbToAbsPath(self, sDbPath):

        sAbsPath = pathRedir(sDbPath, self.dbPath(), self.absPath())

#        if sDbPath == sAbsPath:
#            raise ValueError("{} could not convert DB to absolute path: '{}'"
#                               .format(self, sDbPath))
        return sAbsPath

    def dbToRelPath(self, sDbPath):

        sDbPath = pathNorm(sDbPath)
        sRelPath = pathRelativeTo(sDbPath, pathNorm(self.dbPath()))
        return sRelPath

    def dbPath(self):
        sProjDbPath = self.project.getPath(self.space, "damas")
        return addEndSlash(pathJoin(sProjDbPath, self.name))

    def freeToPublish(self):
        return self.getVar("free_to_publish", False)

    def getHomonym(self, sSpace, weak=False, create=False):

        if self.space == sSpace:
            return self

        return self.project.getLibrary(sSpace, self.sectionName, dbNode=False)

    def getVar(self, sVarName, default="NoEntry", **kwargs):
        return self.project.getVar(self.sectionName, sVarName, default=default, **kwargs)

    def suppress(self):
        raise RuntimeError("You cannot delete a library !!")

    def sendToTrash(self):
        raise RuntimeError("You cannot delete a library !!")

    def _addDbNodeToCache(self, dbnode):

        sDbPath = dbnode.file

#        sAbsPath = self.dbToAbsPath(sDbPath)
#        if not self.contains(sAbsPath):
#            raise AssertionError(u"{} path not contained in {}: '{}'."
#                                 .format(dbnode, self, sDbPath))

        dbCacheKey = normCase(sDbPath)
        logMsg(u"caching: '{}'".format(dbCacheKey), log='debug')

        cachedDbNode = self._cachedDbNodes.get(dbCacheKey)
        if cachedDbNode:
            cachedDbNode.refresh(dbnode._data)
        else:
            self._cachedDbNodes[dbCacheKey] = dbnode

    def _weakDir(self, pathOrInfo, **kwargs):
        cls = self.__class__
        return self.getEntry(pathOrInfo, weak=True, rcType=cls.classDir, **kwargs)

    def _weakFile(self, pathOrInfo, **kwargs):
        cls = self.__class__
        return self.getEntry(pathOrInfo, weak=True, rcType=cls.classFile, **kwargs)

    def _remember(self):

        DrcEntry._remember(self)

        libCacheKey = self.fullName
        cacheDict = self.project.loadedLibraries

        if libCacheKey in cacheDict:
            logMsg("<{}> Already loaded : {}.".format(getCaller(depth=4, fo=False), self)
                   , log="debug")
        else:
            cacheDict[libCacheKey] = self

    def _forget(self, parent=None, **kwargs):

        DrcEntry._forget(self, parent, **kwargs)

        libCacheKey = self.fullName
        cacheDict = self.project.loadedLibraries

        if libCacheKey not in cacheDict:
            logMsg("<{}> Already dropped : {}.".format(getCaller(depth=4, fo=False), self), log="debug")
        else:
            return cacheDict.pop(libCacheKey)

