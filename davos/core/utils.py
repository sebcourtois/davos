
import re
import os
from fnmatch import fnmatch

from pytd.gui.dialogs import promptDialog
from pytd.util.logutils import logMsg
from pytd.util.sysutils import importModule, inDevMode
from pytd.util.fsutils import pathSplitDirs, pathResolve
from pytd.util.fsutils import jsonRead, jsonWrite

from pytd.util.strutils import padded


_interDashesRgx = re.compile(r'-([a-z][0-9]+)')


def getConfigModule(sProjectName):

    try:
        sConfPkg = os.environ.get("DAVOS_CONF_PACKAGE", "davos.config")
        sConfigModule = sConfPkg + '.' + sProjectName
        modobj = importModule(sConfigModule)
    except ImportError:
        raise ImportError("No config module named '{}'".format(sConfigModule))

    return modobj

def versionFromName(sFileName):
    vers = findVersionFields(sFileName)
    return int(vers[0].strip('v')) if vers else None

def mkVersionSuffix(v):

    if not isinstance(v, int):
        raise TypeError("argument must be of type <int>. Got {}.".format(type(v)))

    return "".join(('-v', padded(v)))

def findVersionFields(s):
    return _interDashesRgx.findall(s)

def promptForComment(**kwargs):

    sComment = ""
    bOk = False

    result = promptDialog(title='Please...',
                          message='Leave a comment: ',
                          button=['OK', 'Cancel'],
                          defaultButton='OK',
                          cancelButton='Cancel',
                          dismissString='Cancel',
                          scrollableField=True,
                          **kwargs)

    if result == 'Cancel':
        logMsg("Cancelled !" , warning=True)
    elif result == 'OK':
        sComment = promptDialog(query=True, text=True)
        bOk = True

    return sComment, bOk

def projectNameFromPath(p):

    sConfPkg = os.environ.get("DAVOS_CONF_PACKAGE", "davos.config")
    pkg = importModule(sConfPkg)
    sPkgDirPath = os.path.dirname(pkg.__file__)

    sDirList = pathSplitDirs(p)

    for sFilename in os.listdir(sPkgDirPath):

        bIgnored = False
        for sPatrn in ("__*", ".*", "*.pyc"):
            if fnmatch(sFilename, sPatrn):
                bIgnored = True
                break

        if bIgnored:
            continue

        sModName = os.path.splitext(sFilename)[0]
        m = importModule(sConfPkg + '.' + sModName)

        sProjDir = m.project.dir_name
        if sProjDir in sDirList:
            return sModName

    return ""

def splitStep(sTaskName):
    return sTaskName.rsplit("|", 1) if ("|" in sTaskName) else ("", sTaskName)

def damasServerPort():
    return os.getenv("DAMAS_DEV_PORT", "8443") if inDevMode() else "8443"

def loadUserPrefs():

    global DAVOS_USER_PREFS

    try:
        p = pathResolve(r"%USERRPOFILE%\davos_user_prefs.json")
        DAVOS_USER_PREFS = jsonRead(p)
    except EnvironmentError:
        DAVOS_USER_PREFS = {}

    return DAVOS_USER_PREFS

def saveUserPrefs():

    global DAVOS_USER_PREFS

    if DAVOS_USER_PREFS:
        p = pathResolve(r"%USERRPOFILE%\davos_user_prefs.json")
        jsonWrite(p, DAVOS_USER_PREFS)


