
import os

from davos.core.damproject import DamProject
from pytd.util.sysutils import timer, argToTuple

def _iterWastedDbNodes(proj, libraries=None, limit=0):

    if libraries:
        libraries = argToTuple(libraries)
        pubLibs = tuple(l for l in proj.loadedLibraries.itervalues()
                            if l.isPublic() and (l.sectionName in libraries))
    else:
        pubLibs = tuple(l for l in proj.loadedLibraries.itervalues()
                            if l.isPublic())

    for pubLib in pubLibs:

        dbNodeList = pubLib.loadChildDbNodes(recursive=True, noVersions=True)
        #print pubLib, len(dbNodeList)

        numDbNodes = len(dbNodeList)

        c = 0
        for dbnode in dbNodeList:
            c += 1

            if limit and c == limit:
                break

            print "Processing {}/{} db nodes from {}".format(c, numDbNodes,
                                                             pubLib)

            sDbPath = dbnode.file
            sAbsPath = ""

            try:
                sAbsPath = pubLib.dbToAbsPath(sDbPath)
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

    global proj, wastedNodes, dbNodeList

    numNodes = len(wastedNodes)

    if (not bDryRun) and numNodes:
        if raw_input("Delete these nodes ? (yes/no)").strip() == "yes":
            for n, _ in wastedNodes:
                print "deleting", n
                n.delete()

            proj = None
            wastedNodes = None
            dbNodeList = None

proj = None
wastedNodes = None
dbNodeList = None

def launch(project="", **kwargs):

    global proj, wastedNodes, dbNodeList

    sProject = os.environ["DAVOS_INIT_PROJECT"] if not project else project
    proj = DamProject(sProject)
    print sProject.center(80, "-")

    if wastedNodes is None:
        wastedNodes = findWastedDbNodes(proj, **kwargs)

    numNodes = len(wastedNodes)
    print '\n', '\n'.join(n.file + "\n    " + os.path.normpath(p) for n, p in wastedNodes)
    print "found {} unused DbNodes".format(numNodes)
