
import argparse

import os
os.environ["PYTHONINSPECT"] = "1"

try:
    import davos_env
    davos_env.load()
except ImportError:pass

from davos.core.damproject import DamProject
from davos.core.damtypes import *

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

def deleteJunkDbNodes(dryRun=True):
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
