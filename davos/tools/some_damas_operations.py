
import argparse
import os;osp = os.path

from pytd.util.sysutils import inDevMode, timer, toStr, argToTuple
from pytd.util.qtutils import setWaitCursor
from pytd.util.logutils import logMsg
from pytd.gui.itemviews.utils import toDisplayText
from pytd.util.utiltypes import MemSize

try:
    import davos_env
    davos_env.load()
except ImportError:pass

from davos.core.damproject import DamProject
from davos.core.damtypes import DamAsset, DamShot

parser = argparse.ArgumentParser()
parser.add_argument("--project", "-p", default=os.environ.get("DAVOS_INIT_PROJECT"))
ns = parser.parse_args()

sProject = ns.project
if not sProject:
    sProject = raw_input("project: ")

proj = DamProject(sProject)
while not proj:
    sProject = raw_input("project: ")
    proj = DamProject(sProject)

print ""
print (" Project: '{}' ".format(sProject)).center(80, "-")

def deleteJunkDirDbNodes(dryRun=True):

    dirNodes = proj._db.findNodes("file:/^/zomb/.+/$/")
    ruledNodePaths = tuple(n.file for n in dirNodes if n.getField("sync_rules"))

    c = 0
    for n in dirNodes:
        if n.file in ruledNodePaths:
            continue

        if not dryRun:
            print "deleting", n.file
            n.delete()
        else:
            print n.file
        c += 1

    print len(dirNodes), c, len(ruledNodePaths)

@setWaitCursor
@timer
def setDefaultSyncRules(proj, entityType="", dryRun=True, includeOmitted=False,
                        moreFilters=None, moreFields=None):

    syncedPathItems = []

    if not entityType:
        sEntityTypes = ("asset", "shot")
    else:
        sEntityTypes = argToTuple(entityType)

    bAssets = "asset" in sEntityTypes
    bShots = "shot" in sEntityTypes

    if bAssets:
        allSgAstList = proj.listAllSgAssets(includeOmitted=includeOmitted,
                                            moreFilters=moreFilters, moreFields=moreFields)
#        allSgAstList.append({"code":"chfjhgrjlkhdjtr"})
        print "Assets:", len(allSgAstList)

    if bShots:
        allSgShotList = proj.listAllSgShots(includeOmitted=includeOmitted,
                                            moreFilters=moreFilters, moreFields=moreFields)
        print "Shots:", len(allSgShotList)

    if bAssets:
        syncedPathItems = list(iterSyncedResource(proj, "asset", allSgAstList))

    if bShots:
        syncedPathItems.extend(iterSyncedResource(proj, "shot", allSgShotList))

    seqDirSet = set(e.getResource("public", dbNode=False, weak=True).parentDir()
                    for e, _, _ in syncedPathItems)

    for seqDir in seqDirSet:
        print seqDir, "loadChildDbNodes"
        seqDir.loadChildDbNodes(recursive=True, noVersions=True)

    rcRuleItems = []
    for damEntity, sAbsPath, sSyncRuleList in reversed(syncedPathItems):

        rcEntry = damEntity.getLibrary().getEntry(sAbsPath, dbNode=False)
        #print rcEntry, sAbsPath, damEntity, rcEntry.syncRules
        if not rcEntry:
            continue

        if rcEntry.syncRules == sSyncRuleList:
            continue

        sTime = toDisplayText(rcEntry.dbMtime)

#        sTime = ""
#        dbNode = rcEntry._dbnode
#        if dbNode:
#            sTime = toDisplayText(datetime.fromtimestamp(dbNode.time / 1000))

        print damEntity, rcEntry, rcEntry.syncRules, sSyncRuleList, sTime
        rcRuleItems.append((rcEntry, sSyncRuleList))
#        if not dryRun:
#            rcEntry.setSyncRules(sSyncRuleList)

    return rcRuleItems

def iterSyncedResource(proj, sEntityType, sgEntityList):

    if sEntityType == "asset":
        EntityCls = DamAsset
    elif sEntityType == "shot":
        EntityCls = DamShot
    else:
        raise ValueError("Invalid entity type: '{}'.".format(sEntityType))

    #library = proj.getLibrary("public", EntityCls.libraryName)

    numEntity = len(sgEntityList)
    for i, sgEntity in enumerate(sgEntityList):

        sEntityName = sgEntity["code"]

        print "{}/{} - {}".format(i + 1, numEntity, sEntityName)

        try:
            damEntity = EntityCls(proj, name=sEntityName)
        except Exception as e:
            logMsg(toStr(e), warning=True)
            continue

        sSection = damEntity.confSection
        pathIter = proj.iterRcPaths("public", sSection, tokens=vars(damEntity))
        for sRcName, sAbsPath in pathIter:
            sSyncRuleList = proj.getRcParam(sSection, sRcName, "default_sync_rules", None)
            if sSyncRuleList:# and osp.exists(sAbsPath):
                #print damEntity, sRcName, sSyncRuleList
                yield damEntity, sAbsPath, sSyncRuleList


def addMissingSyncFlags():

    proj.getLibrary("public", "shot_lib").loadChildDbNodes("file:/sq.+_ref.mov$/i")

    data = proj._evalSyncRules(["dmn_paris", "online", "dream_wall", "pipangai"])
    for sgShot in proj.listAllSgShots():

        shot = proj.getShot(sgShot["code"])
        movFile = shot.getResource("public", "animRef_movie", dbNode=False)

        if not movFile:
            continue

        if not movFile._dbnode:
            print "created:", movFile.createDbNode(data, syncRules=False, check=False)
            continue

        if not movFile.getSyncData(fromDb=False):
            print "updated:", movFile._dbnode.setData(data)
            continue

def iterFileFromDb(sRootDirPath, sFileSuffix, data=None, noVersions=False):

    if not sRootDirPath.startswith("/"):
        sRootDirPath = "/" + sRootDirPath

    if not sRootDirPath.endswith("/"):
        sRootDirPath += "/"

    library = proj.libraryFromDbPath(sRootDirPath)
    #print library

    sSuffix, sExt = sFileSuffix.rsplit('.', 1)
    if not sExt:
        sExt = u".+"

    if "*" in sSuffix:
        sSuffix = sSuffix.replace("*", ".*")

    if (not sSuffix) and noVersions:
        sQuery = (u"file:/^{}(.(?!-v\d{{3}}))*\.{}$/i".replace(u'?', u'%3F')
                  .format(sRootDirPath, sExt))
    else:
        sQuery = (u"file:/^{}.*{}\.{}$/i"
                  .format(sRootDirPath, sSuffix, sExt))

    if data:
        for k, v in data.iteritems():
            if v is None:
                continue
            sQuery += " {}:{}".format(k, v)

    print sQuery

    dbNodeList = proj._db.findNodes(sQuery)
    for n in dbNodeList:
        f = proj.entryFromDbNode(n, library=library, weak=True)
        if f:
            yield f

def logRcFileData(sDbDirPath, sFilePattern, sortBy="", **kwargs):

    sAllSites = proj.listAllSites()

    count = 0
    sizeSum = 0

    files = iterFileFromDb(sDbDirPath, sFilePattern, **kwargs)
    if sortBy:
        files = sorted(files, key=lambda f:getattr(f, sortBy))

    for f in files:

        syncData = f._dbnode.getData(*sAllSites)

        print "{:<48}| {:<15}| {:<30}| {}".format(f.name, toDisplayText(f.fileSize),
                                                  toDisplayText(f.fsMtime),
                                                  syncData,
                                                  #", ".join(sorted(syncData.iterkeys())),
                                                  )
        sizeSum += f.fileSize
        count += 1

    sMsg = "- {} '{}'  files".format(count, sFilePattern)
    print "{:<48}| {:<15}".format(sMsg, toDisplayText(MemSize(sizeSum)))

def setFileSyncRules(files, sRuleList, writeRules=True, dryRun=True):

    syncData = proj._evalSyncRules(sRuleList)
    if writeRules:
        syncData["sync_rules"] = ",".join(sRuleList)

    prunedData = dict((k, v) for k, v in syncData.iteritems() if v is not None)

    items = tuple((f, f.getDbNode(fromDb=False)) for f in files)

    sMsg = ""
    for f in (f for f, n in items if not n):
        sMsg += "\n{} has no cached DbNode !".format(f)
    if sMsg:
        raise RuntimeError(sMsg)

    def updNeeded(dbNode, cmpData):
        data = dbNode.getData(*cmpData.keys())
        return (data != cmpData)

    dbNodes = tuple((n for _, n in items if n and updNeeded(n, prunedData)))

    if not dryRun:
        proj._db.updateNodes(dbNodes, syncData)
        for f, _ in ((f, n) for f, n in items if n):
            f.refresh(dbNode=False)
    else:
        for n in dbNodes:
            print n.dataRepr()

    print len(dbNodes)

def setOriginsFromSourceFile(dryRun=True):

    originItems = [("\\\\ZOMBILLENIUM\\ZOMBIDAMAS\\", "dmn_angouleme"),
                   ("\\\\lv7000_fileserver\\Zombidamas\\", "dream_wall"),
                   ("\\\\ZOMBIWALK\\Projects\\", "dmn_paris"),
                   ("\\\\Servnas02\\zombidamas\\", "pipangai")]

    query = {"origin":{"$exists":True}}
    withOrigIds = proj._damasdb.search_mongo(query, None, None, None)

    for sSrcPath, sSite in originItems:

        p = sSrcPath.replace("\\", "/")
        ids = tuple(id_ for id_ in proj._damasdb.search("sourceFile:/^{}/i".format(p))
                    if id_ not in withOrigIds)

        print len(ids), sSite, p

#        for n in proj._db.nodeForIds(ids[:50]):
#            print n.dataRepr('file', 'origin', 'sourceFile')

        if not dryRun:
            proj._db._update(ids, {"origin":sSite})


def benchmark():
    @timer
    def test(sQuery):
        ids = proj._damasdb.search(sQuery)
        print "read(search('{}')) - {} ids".format(sQuery, len(ids))
        data = proj._db._read(ids)
        print "got {} nodes".format(len(data))

    sQueryList = ["file:/^/zomb/asset/vhl/.+\.mb$/",
                  "file:/^/zomb/asset/vhl/.+\.ma$/",
                  "file:/^/zomb/asset/.+\.mb$/",
                  "file:/^/zomb/asset/.+\.ma$/",
                  ]

    for sQuery in sQueryList:
        test(sQuery)


