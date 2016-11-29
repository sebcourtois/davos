
from datetime import datetime

from pytd.util.systypes import MemSize

from pytd.core.metaproperty import BasePropertyFactory, _STR_TO_LIST_REXP
from pytd.core.metaproperty import MetaProperty
from pytd.core.metaproperty import EditState as Eds
from pytd.core.metaobject import MetaObject
from pytd.util.sysutils import toTimestamp, argToList, inDevMode, toUnicode

def syncProperty(sDbKey, **kwargs):
    params = {
    'type':'db_sync',
    'isMulti':False,
    'default':0,
    'accessor':'_dbnode',
    'reader':'getField({})'.format(sDbKey),
    'writer':'setField({})'.format(sDbKey),
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Enabled if inDevMode() else Eds.Disabled,
    'uiVisible':True,
    'uiCategory':"060_Sync",
    }
    params.update(**kwargs)
    return params

DrcLibraryProperties = (
('label',
    {
    'type':'drc_base',
    'isMulti':False,
    'accessor':'',
    'reader':'',
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiCategory':'010_General',
    'uiDecorated':True,
    }
),
)

DrcEntryProperties = (
('label',
    {
    'type':'drc_base',
    'isMulti':False,
    'accessor':'',
    'reader':'',
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'Name',
    'uiCategory':'010_General',
    'uiDecorated':True,
    }
),
('name',
    {
    'type':'drc_base',
    'isMulti':False,
    'accessor':'',
    'reader':'',
    'uiEditable':Eds.Disabled,
    'uiVisible':False,
    'uiCategory':'010_General',
    'uiDecorated':False,
    }
),
('fileSize',
    {
    'type':'drc_size',
    'isMulti':False,
    'default':0,
    'accessor':'',
    'reader':'getFileSize()',
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'File Size',
    'uiCategory':'050_File',
    }
),
('fsMtime',
    {
    'type':'drc_time',
    'isMulti':False,
    'default':0,
    'accessor':'',
    'reader':'lastModifiedTime()',
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'File Modified',
    'uiCategory':'051_File',
    }
),
# ('creationTime',
#     {
#     'type':'drc_time',
#     'isMulti':False,
#     'accessor':'_qfileinfo',
#     'reader':'created()',
#     'uiEditable':Eds.Disabled,
#     'uiVisible':True,
#     'uiDisplay':'Creation Date',
#     'uiCategory':'010_General',
#     }
# ),
('dbMtime',
    {
    'type':'db_time',
    'isMulti':False,
    'default':0,
    'accessor':'_dbnode',
    'reader':'getField(time)',
    'writer':'setField(time)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'Published',
    'uiCategory':'042_Version',
    }
),
('syncRules',
    {
    'type':'db_str',
    'isMulti':True,
    'default':[],
    'accessor':'_dbnode',
    'reader':'getField(sync_rules)',
    'writer':'setField(sync_rules)',
    'setter': 'setSyncRules',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Enabled if inDevMode() else Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'',
    'uiCategory':"060_Sync",
    }
),
)

DrcFileProperties = [
('lockOwner',
    {
    'type':'db_str',
    'isMulti':False,
    'default':'',
    'accessor':'_dbnode',
    'reader':'owner()',
    'lazy':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'Locked',
    'uiCategory':'040_Version',
    }
),
('currentVersion',
    {
    'type':'db_int',
    'isMulti':False,
    'default':0,
    'accessor':'_dbnode',
    'reader':'getField(version)',
    'writer':'setField(version)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'Version',
    'uiCategory':'041_Version',
    }
),
('author',
    {
    'type':'db_str',
    'isMulti':False,
    'default':'',
    'accessor':'_dbnode',
    'reader':'getField(author)',
    'writer':'setField(author)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'',
    'uiCategory':'043_Version',
    }
),
('comment',
    {
    'type':'db_str',
    'isMulti':False,
    'default':'',
    'accessor':'_dbnode',
    'reader':'getField(comment)',
    'writer':'setField(comment)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Enabled,
    'uiVisible':True,
    'uiDisplay':'',
    'uiCategory':'044_Version',
    }
),
('origin',
    {
    'type':'db_str',
    'isMulti':False,
    'default':'',
    'accessor':'_dbnode',
    'reader':'getField(origin)',
    'writer':'setField(origin)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'Published From',
    'uiCategory':'045_Version',
    }
),
('syncAngouleme',
    syncProperty("dmn_angouleme", uiDisplay="Angouleme")
),
('syncDreamwall',
    syncProperty("dream_wall", uiDisplay="DreamWall")
),
('syncPipangai',
    syncProperty("pipangai", uiDisplay="Pipangai")
),
('syncParis',
    syncProperty("dmn_paris", uiDisplay="Paris")
),
('syncOnline',
    syncProperty("online", uiDisplay="Online")
),
('syncDisabled',
    {
    'type':'db_bool',
    'isMulti':False,
    'default':False,
    'accessor':'_dbnode',
    'reader':'getField(sync_disabled)',
    'writer':'setField(sync_disabled)',
    'lazy':True,
    'copyable':False,
    'uiEditable':Eds.Enabled if inDevMode() else Eds.Disabled,
    'uiVisible':True,
    'uiCategory':"060_Sync",
    }
),
('syncAtNight',
    {
    'type':'db_bool',
    'isMulti':False,
    'default':False,
    'accessor':'_dbnode',
    'reader':'getField(sync_at_night)',
    'writer':'setField(sync_at_night)',
    'lazy':True,
    'copyable':False,
    'uiEditable':Eds.Enabled if inDevMode() else Eds.Disabled,
    'uiVisible':True,
    'uiCategory':"060_Sync",
    }
),
('syncPriority',
    {
    'type':'db_int',
    'isMulti':False,
    'default':0,
    'accessor':'_dbnode',
    'reader':'getField(sync_priority)',
    'writer':'setField(sync_priority)',
    'lazy':True,
    'copyable':False,
    'uiEditable':Eds.Enabled if inDevMode() else Eds.Disabled,
    'uiVisible':True,
    'uiCategory':"060_Sync",
    }
),
('locked',
    {
    'type':'db_bool',
    'isMulti':False,
    'default':False,
    'accessor':'_dbnode',
    'reader':'isLocked()',
    'writer':'setLocked()',
    'lazy':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':False,
    'uiDisplay':'',
    'uiCategory':None,
    }
),
('sourceSize',
    {
    'type':'db_size',
    'isMulti':False,
    'default':0,
    'accessor':'_dbnode',
    'reader':'getField(source_size)',
    'writer':'setField(source_size)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'',
    'uiCategory':'052_File',
    }
),
('checksum',
    {
    'type':'db_str',
    'isMulti':False,
    'default':'',
    'accessor':'_dbnode',
    'reader':'getField(checksum)',
    'writer':'setField(checksum)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'',
    'uiCategory':None,
    }
),
('sourceFile',
    {
    'type':'db_str',
    'isMulti':False,
    'default':'',
    'accessor':'_dbnode',
    'reader':'getField(sourceFile)',
    'writer':'setField(sourceFile)',
    'lazy':True,
    'copyable':True,
    'uiEditable':Eds.Disabled,
    'uiVisible':True,
    'uiDisplay':'',
    'uiCategory':None,
    }
),
]
DrcFileProperties.extend(DrcEntryProperties)

class DrcBaseProperty(MetaProperty):

    def __init__(self, sProperty, metaobj):
        super(DrcBaseProperty, self).__init__(sProperty, metaobj)
        self.viewItems = []

    def iconSource(self):
        return self._metaobj.iconSource()

    def imageSource(self):
        return self._metaobj.imagePath()

class DrcSizeProperty(DrcBaseProperty):

    def read(self):
        return MemSize(DrcBaseProperty.read(self))

class DrcTimeProperty(DrcBaseProperty):

    def read(self):
        value = DrcBaseProperty.read(self)
        if type(value).__name__ == "QDateTime":
            return value.toPython().replace(microsecond=0)
        elif value:
            return datetime.fromtimestamp(value)

class DbBaseProperty(DrcBaseProperty):

    def __init__(self, sProperty, metaobj):
        super(DbBaseProperty, self).__init__(sProperty, metaobj)

    def createAccessor(self):
        dbnode = self._metaobj.loadDbNode()
        if not dbnode:
            dbnode, _ = self._metaobj.createDbNode(check=False)
        return dbnode

class DbStrProperty(DbBaseProperty):

    def __init__(self, sProperty, metaobj):
        super(DbStrProperty, self).__init__(sProperty, metaobj)

    def read(self):
        value = DbBaseProperty.read(self)
        if self.isMulti():
            return value.split(u',') if value else []
        return value

    def castToWrite(self, in_value):
        value = DbBaseProperty.castToWrite(self, in_value)

        if self.isMulti():

            if value and isinstance(value, basestring):
                values = _STR_TO_LIST_REXP.findall(value)
            else:
                values = argToList(value)

            value = u",".join(toUnicode(v) for v in values) if value else None
        else:
            value = toUnicode(value)

        if value:
            value = value.replace(u"%", u"percent")

        return value

class DbIntProperty(DbBaseProperty):

    def __init__(self, sProperty, metaobj):
        super(DbIntProperty, self).__init__(sProperty, metaobj)

    def read(self):
        value = DbBaseProperty.read(self)
        if isinstance(value, basestring):
            return int(value) if value else self.defaultValue()
        return value

    def castToWrite(self, in_value):
        value = DbBaseProperty.castToWrite(self, in_value)
        value = int(value) if value else 0
        return value if value != self.defaultValue() else None

class DbBoolProperty(DbIntProperty):

    def __init__(self, sProperty, metaobj):
        super(DbBoolProperty, self).__init__(sProperty, metaobj)

    def read(self):
        return bool(DbIntProperty.read(self))

    def castToWrite(self, in_value):
        value = DbIntProperty.castToWrite(self, in_value)
        return value if value else None

class DbSizeProperty(DbIntProperty):

    def __init__(self, sProperty, metaobj):
        super(DbSizeProperty, self).__init__(sProperty, metaobj)

    def read(self):
        return MemSize(DbIntProperty.read(self))

class DbSyncProperty(DbBoolProperty):

    def __init__(self, sProperty, metaobj):
        super(DbSyncProperty, self).__init__(sProperty, metaobj)

    def castToWrite(self, in_value):
        value = DbBoolProperty.castToWrite(self, in_value)
        return toUnicode(value) if value else None

class DbTimeProperty(DbIntProperty):

    timeZone = "local"

    def read(self):
        timestamp = DbIntProperty.read(self)
        if not timestamp:
            return None

        # MongoDb timestamps are expressed in milliseconds.
        if self.__class__.timeZone == "utc":
            dateTime = datetime.utcfromtimestamp(timestamp / 1000)
        else:
            dateTime = datetime.fromtimestamp(timestamp / 1000)

        return dateTime

    def castToWrite(self, in_value):

        if isinstance(in_value, datetime):

            value = toTimestamp(in_value, self.__class__.timeZone)

        elif isinstance(in_value, (int, long)):

            if not in_value:
                raise ValueError("Bad value for {}.{}: {}."
                       .format(self._metaobj, self.name, in_value))

            try:
                datetime.fromtimestamp(in_value)
            except:
                raise
            else:
                value = in_value
        else:
            sAllowedTypes = tuple(t.__name__ for t in(datetime, int, long))
            raise TypeError("Got {} for {}.{}. Expected {}"
                            .format(type(in_value), self._metaobj, self.name,
                                    sAllowedTypes))

        # MongoDb timestamps are expressed in milliseconds.
        return value * 1000


class PropertyFactory(BasePropertyFactory):

    propertyTypeDct = {
    'drc_base' : DrcBaseProperty,
    'drc_size' : DrcSizeProperty,
    'drc_time' : DrcTimeProperty,
    'db_str' : DbStrProperty,
    'db_int' : DbIntProperty,
    'db_bool': DbBoolProperty,
    'db_sync': DbSyncProperty,
    'db_time' : DbTimeProperty,
    'db_size' : DbSizeProperty,
    }

class DrcMetaObject(MetaObject):

    propertyFactoryClass = PropertyFactory
