
import os
import logging
import codecs
from datetime import datetime
from itertools import groupby

from tabulate import tabulate
from pprint import pprint

from davos.core.damproject import DamProject
from pytd.util.fsutils import addEndSlash, pathNorm, copyFile, pathResolve
from pytd.gui.itemviews.utils import toDisplayText
from pytd.util.logutils import logMsg
from pytd.util.sysutils import timer, reloadModule, unicode_, toTimestamp, toStr


#reloadModule(p=r"C:\Users\sebcourtois\DEVSPACE\eclipse\quick_dev\quick_tool5.py")

proj = DamProject("zombillenium")

strftime = lambda t: (datetime.fromtimestamp(int(t)).strftime("%Y-%m-%d %H:%M:%S"))

#logger = logging.getLogger("requests.packages.urllib3.connectionpool")
#if logger:
#    logger.disabled = False

@timer
def scan(proj, sDbPath):

    sDbPath = pathNorm(sDbPath)

    library = proj.libraryFromDbPath(sDbPath)

    sCurSite = proj.getCurrentSite()

    dbNodeDct = proj._db.findNodes({"file":{"$regex":"^{}".format(addEndSlash(sDbPath))},
                                    "source_size":{"$exists":True}}, asDict=True)

    sortKey = lambda n: n._data["#parent"] + "_" + n.name
    dbVersIter = (n for n in dbNodeDct.itervalues() if ("#parent" in n._data))
    dbVersList = sorted(dbVersIter, key=sortKey, reverse=True)
    grpIter = groupby(dbVersList, key=lambda n: n._data["#parent"])
    #for k, g in grpIter:
    #    vn = next(g)
    #    hn = dbNodeDct.get(vn.getField("#parent"))
    #    if int(vn.version) != int(hn.version):
    #        print vn.version, hn.version, hn.file
    dbNodeList = tuple(next(g) for _, g in grpIter)

    numNodes = len(dbNodeList)
    foundList = numNodes * [None]
    errorList = []
    for i, n in enumerate(dbNodeList):

        print "checking {}/{}: {}".format(i + 1, numNodes, n.file)

        rcEntry = library.entryFromDbPath(n.file, dbNode=False, assertLibrary=False)
        if not rcEntry:
            continue

        rcEntry._cacheDbNode(n)

        if rcEntry.fileSize != rcEntry.sourceSize:
            foundList[i] = rcEntry
            continue

        try:
            n = dbNodeDct[n.getField("#parent")]
        except KeyError as e:
            logMsg(e.message, warning=True)
            errorList.append((rcEntry, e))
            continue

        rcEntry = library.entryFromDbPath(n.file, dbNode=False, assertLibrary=False)
        if not rcEntry:
            sOrigin = n.origin
            if sOrigin and (sOrigin in n._data):
                if ("synced_" + sOrigin in n._data):
                    rcEntry = library.entryFromDbPath(n.file, weak=True, dbNode=False, assertLibrary=False)
                    errorList.append((rcEntry, EnvironmentError("missing")))
                continue

        rcEntry._cacheDbNode(n)
        if rcEntry.fileSize != rcEntry.sourceSize:
            foundList[i] = rcEntry

    return foundList, errorList, sDbPath

_CMPS = {-1:"<", 0:"=", 1:">"}

def cmpStr(v1, v2):
    try:
        return _CMPS.get(cmp(v1, v2), "")
    except Exception as e:
        print toStr(e)
        return ""

def report(foundList, errorList, sDbPath=""):

    def _u(v):
        return unicode_(v) if isinstance(v, basestring) else v

    numNodes = len(foundList)
    foundList = sorted((e for e in foundList if e), key=lambda e:e.dbMtime)
    table = []
    for rcEntry in foundList:
        try:
            dbnode = rcEntry._dbnode
            sOnlineTime = strftime(long(dbnode.synced_online) / 1000) if dbnode.synced_online else ""

            texts = map(_u, (rcEntry.dbPath(),
                             rcEntry.author,
                             rcEntry.origin,
                             strftime(toTimestamp(rcEntry.dbMtime)),
                             cmpStr(rcEntry.dbMtime, rcEntry.fsMtime),
                             strftime(toTimestamp(rcEntry.fsMtime)),
                             repr(rcEntry.fileSize),
                             cmpStr(rcEntry.fileSize, rcEntry.sourceSize),
                             repr(rcEntry.sourceSize),
                             sOnlineTime,
                             ))
        except Exception as e:
            print toStr(e), ":", rcEntry.absPath()
            continue

        table.append(texts)

    headers = ["file", "author", "site", "published", "", "modified",
               "current size", "", "source size", "synced online"]
    print tabulate(table, headers, tablefmt="simple")
    print len(foundList), "bad on", numNodes, "files - scan errors:", len(errorList)

    sFileName = sDbPath.strip("/").replace("/", "_") + "_report.html"
    sHtmlPath = pathResolve("%USERPROFILE%/Documents/{}".format(sFileName))

    sCharset = '<head>\n<meta charset="UTF-8">\n</head>\n'
    with codecs.open(sHtmlPath, "w", "utf_8") as fo:
        fo.writelines(sCharset + tabulate(table, headers, tablefmt="html"))

    for rcEntry, e in errorList:
        print rcEntry.dbPath(), type(e), e.message, toDisplayText(rcEntry.dbMtime)

def fix0Bytes(res, dryRun=True, refresh=False):

    badFileList = []
    for badFile in res[0]:

        if not badFile:
            continue

        #badFile.refresh()
        if badFile.fileSize:
            continue

    #    if badFile.origin != "pipangai":
    #        continue

        if badFile.isVersionFile():
            continue

        #print badFile._dbnode.dataRepr()

        badFileList.append(badFile)

    if dryRun:
        report(badFileList, [])

    else:
        for badFile in badFileList:
            print badFile.dbPath()
            latestVers = badFile.getVersionFile(-1, refresh=refresh)

            copyFile(latestVers.absPath(), badFile.absPath(), in_place=True, preserve_times=False)
            badFile.updateToLatestVersion(prompt=False)


#for rcEntry, e in errorList:
#    if rcEntry.isVersionFile():
#        rcEntry.refresh(simple=True)
#        headId = rcEntry.getHeadFile()._dbnode.id_
#        print rcEntry._dbnode.getField("#parent"), headId
#        #rcEntry._dbnode.setField("#parent", headId)
"""
res=scan(proj,"/zomb/asset"); report(*res)
"""
