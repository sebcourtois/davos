
import os

from datetime import datetime

from pytd.util.logutils import logMsg#, forceLog
from pytd.util.sysutils import chunkate, toStr, str_
#from .utils import damasServerPort

class DummyDbCon(object):

    def __init__(self, url) :
        #self.cj = cookielib.LWPCookieJar()
        self.serverURL = url
        self.token = None
        self.headers = {}

    def create(self, keys):
        logMsg(u"{}({})".format('dummy: create', keys), log='debug')
        return {}

    def update(self, id_, keys):
        logMsg(u"{}({})".format('dummy: update', id_, keys), log='debug')
        return []

    def delete(self, id_) :
        logMsg(u"{}({})".format('dummy: delete', id_), log='debug')
        return True

    def search(self, sQuery):
        logMsg(u"{}({})".format('dummy: search', sQuery), log='debug')
        return []

    def read(self, ids):
        logMsg(u"{}({})".format('dummy: read', ids), log='debug')
        return []

    def graph(self, ids):
        logMsg(u"{}({})".format('dummy: graph', ids), log='debug')
        return []

    def search_one(self, sQuery):
        logMsg(u"{}({})".format('dummy: search_one', sQuery), log='debug')
        return {}

    def verify(self):
        return True

class DrcDb(object):

    def __init__(self, project):

        if project._damasdb is None:
            raise AssertionError(u"No Damas instance found in {}".format(project))

        if project._authobj is None:
            raise AssertionError(u"No Authenticator instance found in {}"
                                 .format(project))

        self.project = project
        self._dbconn = project._damasdb

    @property
    def userLogin(self):
        damUser = self.project.loggedUser()
        return damUser.loginName if damUser else ""

    def createNode(self, data):

        rec = self._dbconn.create(data)
        if rec is None:
            raise DbCreateError("Failed to create node: {}".format(data))

        return DbNode(self, rec)

    def createNodes(self, dataList):

        recs = self._dbconn.create(dataList)
        if not recs:
            raise DbCreateError("Failed to create {} nodes".format(len(dataList)))

        nodes = len(recs) * [None]
        for i, r in enumerate(recs):
            nodes[i] = DbNode(self, r)

        return nodes

    def findOne(self, sQuery):
        rec = self._dbconn.search_one(sQuery)
        return DbNode(self, rec) if rec else None

    def findNodes(self, query, **kwargs):
        logMsg(query, log='all')

        bDict = kwargs.pop("asDict", False)
        sKeyField = kwargs.pop("keyField", "")
        bReturnIds = kwargs.pop("returnIds", False)

#        if bDict and (not sKeyField):
#            raise ValueError("To be able to return as dict, please provide a 'keyField'!")

        dbNodeList = self.__searchNodes(query, returnIds=bReturnIds, **kwargs)

        if bDict:
            if sKeyField:
                return dict((n.getField(sKeyField, fail=True), n) for n in dbNodeList) if dbNodeList else {}
            else:
                return dict((n.id_, n) for n in dbNodeList) if dbNodeList else {}

        return dbNodeList

    def __searchNodes(self, query, returnIds=False, **kwargs):
        logMsg(query, log='all')

        ids = self._search(query, **kwargs)
        #print len(ids)
        if not ids:
            return []
        elif returnIds:
            return ids

        recs = self._read(ids)
        if not recs:
            return []
        elif recs[0] is None:
            return []

        nodeList = len(recs) * [None]
        for i, r in enumerate(recs):
            nodeList[i] = DbNode(self, r)

        return nodeList

    def findRaw(self, query):

        ids = self._search(query)
        if not ids:
            return []

        return self._read(ids)

    def nodeForIds(self, ids):
        return list(DbNode(self, r) for r in self._read(ids) if r is not None)

    def updateNodes(self, nodes, data):

        ids = tuple(n.id_ for n in nodes)
        recs = self._update(ids, data)

#        print len(nodes), len(recs)
#        for node, rec in zip(nodes, recs):
#            print node.id_, rec["_id"]
#        print "------", set(n.id_ for n in nodes) - set(r["_id"] for r in recs)

        for node, rec in zip(nodes, recs):

            if node.id_ != rec["_id"]:
                msg = (" Ids mismatch between {} and update record id: {} != {} !"
                        .format(node, node.id_, rec["_id"]))
                raise ValueError(msg)

            node.loadData(rec)

    def _search(self, query, authOnFail=True, **kwargs):
        logMsg(query, log='all')

        dbconn = self._dbconn

        if isinstance(query, basestring):
            ids = dbconn.search(query)
        elif isinstance(query, dict):
            ids = dbconn.search_mongo(query, **kwargs)
        else:
            raise TypeError("Invalid query: '{}'".format(query))

        if ids is None:

            if not authOnFail:
                raise DbSearchError('Failed to search: "{}"'.format(query))

            bAuthOk = dbconn.verify()
            if not bAuthOk:
                try:
                    bAuthOk = self.project.authenticate()
                except Exception, e:
                    logMsg(toStr(e), warning=True)

            return self._search(query, authOnFail=False, **kwargs)

        return ids

    def _read(self, ids):

        maxRead = 30000

        numIds = len(ids)
        if numIds > maxRead:#TODO: remove when ids limit fixed in Damas
            #print numIds
            recs = []
            dbconn = self._dbconn
            for chunkIter in chunkate(ids, maxRead):
                subIds = tuple(chunkIter)
                #print len(subIds)
                recs.extend(dbconn.read(subIds))
        else:
            recs = self._dbconn.read(ids)
            if recs is None:
                raise DbReadError('Failed to read ids: \n\n{}'.format(ids))

        return recs

    def _update(self, ids, data):

        maxRead = 3200

        numIds = len(ids)
        if numIds > maxRead:#TODO: remove when ids limit fixed in Damas
            #print numIds
            recs = []
            dbconn = self._dbconn
            for chunkIt in chunkate(ids, maxRead):
                subIds = tuple(chunkIt)
                print "updating", len(subIds), "dbnodes"
                recs.extend(dbconn.update(subIds, data))
        else:
            recs = self._dbconn.update(ids, data)
            if recs is None:
                raise DbUpdateError('Failed to update ids: \n\n{}'.format(ids))

        return recs

    def createVersion(self, id_, data):

        rec = self._dbconn.version(id_, data)
        if rec is None:
            raise DbCreateError("Failed to version node: {}".format(data))

        return DbNode(self, rec)

class DbNode(object):

    __slots__ = ('__drcdb', '_dbconn', '_data', 'id_', '__dirty', 'name')

    def __init__(self, drcdb, record=None):

        self.__drcdb = drcdb
        self._dbconn = drcdb._dbconn
        self.id_ = ''
        self._data = None
        self.__dirty = False
        self.name = ''

        if record is not None:
            self.loadData(record)

    def loadData(self, in_data):

        if not isinstance(in_data, dict):
            raise TypeError("argument 'data' must be a {}. Got {}."
                            .format(dict, type(in_data)))
#        elif not data:
#            raise ValueError("Invalid value passed to argument 'data': {}"
#                             .format(data))
        data = in_data.copy()

        self.id_ = data.pop('_id', self.id_)
        self._data = data
        self.__dirty = False

        p = data.get('file', '')
        if p.endswith("/"):
            p = p[:-1]

        self.name = os.path.basename(p)

    def isDirty(self):
        return self.__dirty

    def getField(self, sField, default="", fail=False):
        if fail:
            return self._data[sField]
        else:
            return self._data.get(sField, default)

    def setField(self, sField, value, useCache=False):

        if useCache:
            self._data[sField] = value
            self.__dirty = True
        else:
            recs = self._dbconn.update(self.id_, {sField:value})
            if not recs:
                raise DbUpdateError("Failed to update {}".format(self))
                #return False

            self.loadData(recs[0])

        return True

    def hasField(self, sField):
        return sField in self._data

    def getData(self, *fields):

        if fields:
            data = dict((f, v) for f, v in self._data.iteritems() if f in fields)
        else:
            data = self._data.copy()

        return data

    def setData(self, data):

        recs = self._dbconn.update(self.id_, data)
        if not recs:
            raise DbUpdateError("Failed to update {}".format(self))
            #return False

        self.loadData(recs[0])

        return True

    def setLocked(self, bLock):

        if bLock:
            sUserLogin = self.__drcdb.userLogin
            if not sUserLogin:
                raise ValueError("Invalid user login: '{}'".format(sUserLogin))

            bSuccess = self.setField("lock", sUserLogin)
        else:
            bSuccess = self.setField("lock", None)

        return bSuccess

    def isLocked(self):
        return True if self.owner() else False

    def owner(self):
        return self.getField("lock")

    #@forceLog(log='debug')
    def refresh(self, data=None):
        logMsg(log='all')

        if data is None:

            if self.__dirty:
                recs = self._dbconn.update(self.id_, self._data)
                if not recs:
                    raise DbUpdateError("Failed to update {}: \n{}".format(self, self.dataRepr()))
                logMsg(u"Refeshing from DB update: {}.".format(self), log='debug')
            else:
                recs = self._dbconn.read(self.id_)
                if not recs:
                    raise DbReadError("Failed to read {}".format(self))
                logMsg(u"Refeshing from DB read: {}.".format(self), log='debug')

            newData = recs[0]

        else:
            logMsg(u"Refeshing from input data: {}.".format(self), log='debug')
            newData = data

        self.loadData(newData)

    def delete(self):
        return self._dbconn.delete(self.id_)

    def logData(self, *fields):
        print self.dataRepr(*fields)

    def dataRepr(self, *fields):

        bFilter = True if fields else False

        dataItems = [("id_", self.id_)]
        dataItems.extend(sorted(self._data.iteritems(), key=lambda x:x[0]))

        s = '{'
        for k, v in dataItems:

            if bFilter and (k not in fields):
                continue

            sTypeName = type(v).__name__

            if k in ("time", "ino_write") or k.startswith("synced_"):
                try:
                    v = datetime.fromtimestamp(int(v) / 1000).strftime("%Y-%m-%d %H:%M:%S")
                except Exception as e:
                    logMsg(toStr(e))
            elif isinstance(v, unicode):
                v = str_(v)

            s += "\n<{}> {}: {}".format(sTypeName, k, v)
        return (s + '\n}')

    def __getattr__(self, name):

        sAccessor = '_data'

        if (name == sAccessor) and not hasattr(self, sAccessor):
            s = "'{}' object has no attribute '{}'.".format(type(self).__name__, name)
            raise AttributeError(s)

        value = self._data.get(name, "")
        return value


    def __repr__(self):

        cls = self.__class__

        try:
            sRepr = ("{}({})".format(cls.__name__, getattr(self, "name", self.id_)))
        except AttributeError:
            sRepr = cls.__name__

        return sRepr


class DbError(Exception):
    pass

class DbFieldError(DbError):
    pass

class DbReadError(DbError):
    pass

class DbUpdateError(DbError):
    pass

class DbSearchError(DbError):
    pass

class DbDeleteError(DbError):
    pass

class DbCreateError(DbError):
    pass
