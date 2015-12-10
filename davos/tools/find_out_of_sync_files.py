
import os

from davos.core.damproject import DamProject
from pytd.util.sysutils import timer, argToTuple

def _iterOutOfSyncFiles(proj, libraries=None, limit=0):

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
            if sDbPath.endswith("/"):
                continue

            sAbsPath = pubLib.dbToAbsPath(sDbPath)
            drcFile = pubLib.getEntry(sAbsPath)
            if not drcFile:
                print "No such file: '{}'".format(sAbsPath)
                continue

            if not drcFile.isUpToDate(refresh=False):
                yield drcFile

@timer
def findOutOfSyncFiles(*args, **kwargs):
    return tuple(_iterOutOfSyncFiles(*args, **kwargs))

proj = None
foundFiles = None

def launch(bDryRun=True, project="", **kwargs):

    global proj, foundFiles

    sProject = os.environ["DAVOS_INIT_PROJECT"] if not project else project
    proj = DamProject(sProject)
    print sProject.center(80, "-")

    if foundFiles is None:
        foundFiles = findOutOfSyncFiles(proj, **kwargs)

    #numNodes = len(foundFiles)
    print '\n', '\n'.join(f.dbPath() for f in foundFiles)
    #print "found {}/{} unused DbNodes".format(numNodes, len(dbNodeList))
