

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
    sgOpeList = sg.find("CustomNonProjectEntity01", [],
                        fields=["sg_login", "sg_password", "sg_company"])

    dbUserDict = proj._db.findNodes("username:/.+/", asDict=True, keyField="username")
    #pprint(dbUserDict)

    sUserGoneList = []
    for sgOpe in sgOpeList:

        sSgLogin = sgOpe["sg_login"]
        sSgPwd = sgOpe["sg_password"]
        company = sgOpe["sg_company"]
        if company:
            company = company["name"]
            
        bExists = (sSgLogin in dbUserDict)

        #print sSgLogin, fromUtf8(sCompany), bExists, sSgPwd

        if not company:
            if not bExists:
                logMsg("Cannot create '{}': No company defined.".format(sSgLogin))
            else:
                sUserGoneList.append(sSgLogin)
                logMsg("User has left: '{}'".format(sSgLogin))
            continue

        if not sSgPwd:
            if not bExists:
                logMsg("Cannot create '{}': No password defined.".format(sSgLogin))
            continue

        if len(sSgPwd) == 32:
            if not bExists:
                logMsg("Cannot create '{}': password already encrypted.".format(sSgLogin))
                continue
            sMd5Pwd = sSgPwd
        else:
            h = hashlib.md5()
            h.update(sSgPwd)
            sMd5Pwd = h.hexdigest()

        userData = {"username":sSgLogin,
                    "password":sMd5Pwd,
                    "company":fromUtf8(company),
                    }

        #print userData
        if bExists:
            userNode = dbUserDict[sSgLogin]
            updData = dict((k, v) for k, v in userData.iteritems()
                                    if v != userNode.getField(k))
#            for k, v in userData.iteritems():
#                v2 = userNode.getField(k)
#                print k, type(v), v, type(v2), v2, v2 == v

            if updData:
                print "\n", "update user:", sSgLogin, updData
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
