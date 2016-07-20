

import os
import hashlib
from pprint import pprint

from davos.core.damproject import DamProject
from pytd.util.sysutils import fromUtf8
from pytd.util.logutils import logMsg

#from pytd.util.fsutils import iterPaths, ignorePatterns

sProject = os.environ["DAVOS_INIT_PROJECT"]

proj = DamProject(sProject)

print sProject.center(80, "-")

def launch(dryRun=True):

    sg = proj._shotgundb.sg
    sgOperatorList = sg.find("CustomNonProjectEntity01", [],
                             fields=["sg_login", "sg_password", "sg_company"])

    dbUserDict = proj._db.findNodes("username:/.*/", asDict=True, keyField="username")
    #pprint(dbUserDict)

    for sgOpe in sgOperatorList:

        sSgLogin = sgOpe["sg_login"]
        sSgPwd = sgOpe["sg_password"]
        sCompany = sgOpe["sg_company"]["name"]
        bExists = (sSgLogin in dbUserDict)

        #print sSgLogin, fromUtf8(sCompany), bExists, sSgPwd
        if not sSgPwd:
            if not bExists:
                logMsg("Cannot create '{}': No password defined.".format(sSgLogin))
            continue
        elif len(sSgPwd) == 32:
            if not bExists:
                logMsg("Cannot create '{}': password already encrypted.".format(sSgLogin))
                continue
            sMd5Pwd = sSgPwd
        else:
            h = hashlib.md5()
            h.update(sSgPwd)
            sMd5Pwd = h.hexdigest()

        userData = {"username":sSgLogin,
                    "password": sMd5Pwd,
                    "company":fromUtf8(sCompany),
                    }

        #print userData
        if bExists:
            userNode = dbUserDict[sSgLogin]
            updData = dict((k, v) for k, v in userData.iteritems()
                                    if v != userNode.getField(k))

            if updData:
                print "\n", "update user:", sSgLogin
                pprint(updData)
                if not dryRun:
                    userNode.setData(updData)
        else:
            sMsg = "create user:\n"
            sMsg += "login: {}\n".format(sSgLogin)
            sMsg += "pwd: {}\n".format(sSgPwd)
            print "\n" + sMsg
            if not dryRun:
                proj._db.createNode(userData)

        if (not dryRun) and (sSgPwd != sMd5Pwd):
            proj.updateSgEntity(sgOpe, sg_password=sMd5Pwd)

#print proj._db.findNodes("username:sebastienc")
#print proj._damasdb.signIn("devzombi", "Zomb1llen1um")


