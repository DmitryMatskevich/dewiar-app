"""Native Contacts adapter. Never requests access implicitly or reads notes/photos."""
import sys
import threading
import time


def permission():
    if sys.platform!='darwin':return {'state':'unavailable','granted':False,'limited':False}
    from Contacts import CNContactStore,CNEntityTypeContacts
    code=int(CNContactStore.authorizationStatusForEntityType_(CNEntityTypeContacts))
    return {'state':{0:'not_determined',1:'restricted',2:'denied',3:'authorized',4:'limited'}.get(code,'unknown'),
            'granted':code in (3,4),'limited':code==4}


class MacContacts:
    def status(self):return permission()

    def fetch(self,query=None,identifiers=None):
        import os
        if os.environ.get('DEWIAR_EXAM_LAUNCH') or os.environ.get('DEWIAR_DRY_TOOLS'):return []
        if not permission()['granted']:raise PermissionError('Разрешите ai_help доступ к Контактам macOS в системных настройках.')
        import Contacts as C
        keys=[C.CNContactIdentifierKey,C.CNContactGivenNameKey,C.CNContactMiddleNameKey,C.CNContactFamilyNameKey,
              C.CNContactOrganizationNameKey,C.CNContactJobTitleKey,
              C.CNContactPhoneNumbersKey,C.CNContactEmailAddressesKey,C.CNContactUrlAddressesKey,
              C.CNContactSocialProfilesKey,C.CNContactBirthdayKey]
        request=C.CNContactFetchRequest.alloc().initWithKeysToFetch_(keys)
        request.setUnifyResults_(True)
        if identifiers is not None:request.setPredicate_(C.CNContact.predicateForContactsWithIdentifiers_(identifiers))
        elif query:request.setPredicate_(C.CNContact.predicateForContactsMatchingName_(query))
        rows=[];overflow=[]
        def receive(contact,stop):
            if len(rows)>=20000:
                overflow.append(True);return
            birth=contact.birthday();birthday=None
            if birth and 1<=int(birth.month())<=12 and 1<=int(birth.day())<=31:
                birthday={'month':int(birth.month()),'day':int(birth.day())}
                if 1<=int(birth.year())<=9999:birthday['year']=int(birth.year())
                import datetime
                try:datetime.date(birthday.get('year',2000),birthday['month'],birthday['day'])
                except ValueError:birthday=None
            phones=list(contact.phoneNumbers());emails=list(contact.emailAddresses());profiles=list(contact.socialProfiles())
            social={str(x.value().service() or '').casefold():str(x.value().username() or x.value().urlString() or '') for x in profiles}
            label_names={str(getattr(C,k,'')):v for k,v in [('CNLabelHome','Домашний'),('CNLabelWork','Рабочий'),('CNLabelOther','Другой'),('CNLabelPhoneNumberMobile','Мобильный'),('CNLabelPhoneNumberMain','Основной'),('CNLabelPhoneNumberHomeFax','Домашний факс'),('CNLabelPhoneNumberWorkFax','Рабочий факс'),('CNLabelPhoneNumberPager','Пейджер'),('CNLabelSchool','Учебный'),('CNLabeliCloud','iCloud')] if getattr(C,k,None)}
            rows.append({'source_id':str(contact.identifier()),'given_name':str(contact.givenName() or ''),
                         'middle_name':str(contact.middleName() or ''),'family_name':str(contact.familyName() or ''),
                         'organization':str(contact.organizationName() or ''),'title':str(contact.jobTitle() or ''),
                         'note':'','facebook':social.get('facebook',''),'vk':social.get('vk',''),
                         'phones':[str(x.value().stringValue()) for x in phones],
                         'phone_labels':[label_names.get(str(x.label() or ''),str(x.label() or '')) for x in phones],
                         'emails':[str(x.value()) for x in emails],'email_labels':[label_names.get(str(x.label() or ''),str(x.label() or '')) for x in emails],
                         'websites':[str(x.value()) for x in contact.urlAddresses()],'birthday':birthday})
        result,error=C.CNContactStore.alloc().init().enumerateContactsWithFetchRequest_error_usingBlock_(request,None,receive)
        if not result:raise ValueError('Не удалось прочитать Контакты macOS. Проверьте разрешение и повторите.')
        if overflow:raise ValueError('Доступно больше 20 000 карточек. Импорт остановлен, данные не изменены.')
        return rows

    def create(self,row):
        import os
        if os.environ.get('DEWIAR_EXAM_LAUNCH') or os.environ.get('DEWIAR_DRY_TOOLS'):raise ValueError('В тестовом режиме системная адресная книга не изменяется')
        if not permission()['granted']:raise PermissionError('Доступ к Контактам macOS не разрешён.')
        import Contacts as C
        contact=build_contact(row)
        request=C.CNSaveRequest.alloc().init();request.addContact_toContainerWithIdentifier_(contact,None)
        ok,error=C.CNContactStore.alloc().init().executeSaveRequest_error_(request,None)
        if not ok:raise ValueError('macOS не подтвердила создание контакта. Проверьте Контакты перед повтором.')
        return str(contact.identifier())

    def update(self,source_id,row):
        import os
        if os.environ.get('DEWIAR_EXAM_LAUNCH') or os.environ.get('DEWIAR_DRY_TOOLS'):raise ValueError('В тестовом режиме системная адресная книга не изменяется')
        if not permission()['granted']:raise PermissionError('Доступ к Контактам macOS не разрешён.')
        import Contacts as C
        keys=[C.CNContactIdentifierKey,C.CNContactGivenNameKey,C.CNContactMiddleNameKey,C.CNContactFamilyNameKey,
              C.CNContactOrganizationNameKey,C.CNContactJobTitleKey,C.CNContactPhoneNumbersKey,
              C.CNContactEmailAddressesKey,C.CNContactUrlAddressesKey,C.CNContactSocialProfilesKey,C.CNContactBirthdayKey]
        fetch=C.CNContactFetchRequest.alloc().initWithKeysToFetch_(keys)
        fetch.setPredicate_(C.CNContact.predicateForContactsWithIdentifiers_([source_id]))
        matches=[]
        C.CNContactStore.alloc().init().enumerateContactsWithFetchRequest_error_usingBlock_(fetch,None,lambda card,stop:matches.append(card))
        if not matches:raise ValueError('Карточка macOS больше недоступна. Изменения не сохранены.')
        contact=matches[0].mutableCopy();replacement=build_contact(row)
        for getter,setter in [('givenName','setGivenName_'),('middleName','setMiddleName_'),('familyName','setFamilyName_'),
                              ('organizationName','setOrganizationName_'),('jobTitle','setJobTitle_'),
                              ('phoneNumbers','setPhoneNumbers_'),('emailAddresses','setEmailAddresses_'),('urlAddresses','setUrlAddresses_'),
                              ('socialProfiles','setSocialProfiles_'),('birthday','setBirthday_')]:
            getattr(contact,setter)(getattr(replacement,getter)())
        request=C.CNSaveRequest.alloc().init();request.updateContact_(contact)
        ok,error=C.CNContactStore.alloc().init().executeSaveRequest_error_(request,None)
        if not ok:raise ValueError('macOS не подтвердила изменение. Проверьте карточку в Контактах macOS.')
        return source_id

    def delete(self,source_id):
        import os
        if os.environ.get('DEWIAR_EXAM_LAUNCH') or os.environ.get('DEWIAR_DRY_TOOLS'):raise ValueError('В тестовом режиме системная адресная книга не изменяется')
        if not permission()['granted']:raise PermissionError('Доступ к Контактам macOS не разрешён.')
        import Contacts as C
        request_fetch=C.CNContactFetchRequest.alloc().initWithKeysToFetch_([C.CNContactIdentifierKey])
        request_fetch.setPredicate_(C.CNContact.predicateForContactsWithIdentifiers_([source_id]))
        matches=[]
        C.CNContactStore.alloc().init().enumerateContactsWithFetchRequest_error_usingBlock_(request_fetch,None,lambda card,stop:matches.append(card))
        if not matches:raise ValueError('Карточка macOS больше недоступна. Ничего не удалено.')
        request=C.CNSaveRequest.alloc().init();request.deleteContact_(matches[0].mutableCopy())
        ok,error=C.CNContactStore.alloc().init().executeSaveRequest_error_(request,None)
        if not ok:raise ValueError('macOS не подтвердила удаление. Проверьте Контакты macOS.')
        return True


def build_contact(row):
    import Contacts as C
    contact=C.CNMutableContact.alloc().init()
    contact.setGivenName_(row['given_name']);contact.setFamilyName_(row['family_name']);contact.setMiddleName_(row['middle_name'])
    contact.setOrganizationName_(row['organization'])
    contact.setJobTitle_(row.get('title',''))
    def label(value,kind):
        raw=str(value or '').casefold()
        constants={'home':C.CNLabelHome,'work':C.CNLabelWork,'other':C.CNLabelOther}
        if kind=='phone':constants.update({'mobile':C.CNLabelPhoneNumberMobile,'main':C.CNLabelPhoneNumberMain,'iphone':C.CNLabelPhoneNumberiPhone,'home fax':C.CNLabelPhoneNumberHomeFax,'work fax':C.CNLabelPhoneNumberWorkFax,'pager':C.CNLabelPhoneNumberPager})
        if kind=='email':constants.update({'school':getattr(C,'CNLabelSchool','_$!<School>!$_'),'icloud':getattr(C,'CNLabeliCloud','_$!<iCloud>!$_')})
        return constants.get(raw,str(value) if value else C.CNLabelOther)
    contact.setPhoneNumbers_([C.CNLabeledValue.labeledValueWithLabel_value_(label(row.get('phone_labels',[])[i] if i<len(row.get('phone_labels',[])) else '', 'phone'),C.CNPhoneNumber.phoneNumberWithStringValue_(x)) for i,x in enumerate(row['phones'])])
    contact.setEmailAddresses_([C.CNLabeledValue.labeledValueWithLabel_value_(label(row.get('email_labels',[])[i] if i<len(row.get('email_labels',[])) else '', 'email'),x) for i,x in enumerate(row['emails'])])
    if row.get('websites'):
        contact.setUrlAddresses_([C.CNLabeledValue.labeledValueWithLabel_value_(C.CNLabelURLAddressHome,x) for x in row['websites']])
    if row.get('birthday'):
        from Foundation import NSDateComponents
        b=row['birthday'];date=NSDateComponents.alloc().init();date.setMonth_(b['month']);date.setDay_(b['day'])
        if b.get('year'):date.setYear_(b['year'])
        contact.setBirthday_(date)
    profiles=[]
    for service,value in ((getattr(C,'CNSocialProfileServiceFacebook','Facebook'),row.get('facebook','')),('VK',row.get('vk',''))):
        if value:
            profiles.append(C.CNLabeledValue.labeledValueWithLabel_value_(C.CNLabelOther,C.CNSocialProfile.alloc().initWithUrlString_username_userIdentifier_service_(value,value,'',service)))
    contact.setSocialProfiles_(profiles)
    return contact
