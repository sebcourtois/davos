
import os

from davos.core.damproject import DamProject
from pytd.util.sysutils import timer, argToTuple

def _iterWastedDbNodes(**kwargs):

    global proj, wastedDbNodes, dbNodeList

    iLimit = kwargs.pop("limit", 0)

    numDbNodes = len(dbNodeList)
    c = 0
    for dbnode in dbNodeList:
        c += 1

        if iLimit and c == iLimit:
            break

        sDbPath = dbnode.file

        print "Processing {}/{} DbNodes: {}".format(c, numDbNodes, sDbPath)

        sAbsPath = ""

        try:
            library = proj.libraryFromDbPath(sDbPath)
            sAbsPath = library.dbToAbsPath(sDbPath)
        except ValueError:
            pass

        bExists = False
        if not sAbsPath:
            sAbsPath = sDbPath
        else:
            bExists = os.path.exists(sAbsPath)

        if not bExists:
            yield dbnode, sAbsPath

@timer
def findWastedDbNodes(*args, **kwargs):
    return tuple(_iterWastedDbNodes(*args, **kwargs))

def deleteWastedDbNodes(bDryRun=True):

    global proj, wastedDbNodes, dbNodeList

    numNodes = len(wastedDbNodes)

    if (not bDryRun) and numNodes:
        if raw_input("Delete these nodes ? (yes/no)").strip() == "yes":
            for n, _ in wastedDbNodes:
                print "deleting", n.file
                n.delete()

            proj = None
            wastedDbNodes = None
            dbNodeList = None

proj = None
wastedDbNodes = None
dbNodeList = None

sProject = os.environ["DAVOS_INIT_PROJECT"]# if not project else project
proj = DamProject(sProject)
print sProject.center(80, "-")

def launch(sQuery, **kwargs):

    global proj, wastedDbNodes, dbNodeList

    dbNodeList = proj._db.findNodes(sQuery)

    if wastedDbNodes is None:
        wastedDbNodes = findWastedDbNodes(**kwargs)

    numNodes = len(wastedDbNodes)
    print '\n', '\n'.join(n.file + "\n    " + os.path.normpath(p) for n, p in wastedDbNodes)
    print "found {} unused DbNodes".format(numNodes)
