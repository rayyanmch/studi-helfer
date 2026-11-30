// Eingebettetes Python für Ordo, siehe OrdoPython.h.
// Vorlage: TestbedTests.m aus CPythons iOS-Testbed (BeeWare Python-Apple-support).

#import "OrdoPython.h"
#import <Python/Python.h>
#import <Security/Security.h>

static dispatch_once_t sOnce;
static NSString *sStartError = nil;
static PyObject *sCallFn = NULL; // studi_sync.appapi.call, nur mit GIL anfassen

static NSString *const kStartFailedJSON =
    @"{\"ok\":false,\"code\":\"internal\",\"message\":\"Ordo couldn't start. Close the app and open it again.\"}";
static NSString *const kCallFailedJSON =
    @"{\"ok\":false,\"code\":\"internal\",\"message\":\"Something went wrong. Try again.\"}";

#pragma mark - _ordo_native: iOS-Schlüsselbund für Python

static NSMutableDictionary *KeychainQuery(const char *service, const char *account) {
    return [@{
        (__bridge id)kSecClass : (__bridge id)kSecClassGenericPassword,
        (__bridge id)kSecAttrService : [NSString stringWithUTF8String:service],
        (__bridge id)kSecAttrAccount : [NSString stringWithUTF8String:account],
    } mutableCopy];
}

/// keychain_get(service, account) -> str | None
static PyObject *native_keychain_get(PyObject *self, PyObject *args) {
    const char *service, *account;
    if (!PyArg_ParseTuple(args, "ss", &service, &account)) return NULL;
    OSStatus status;
    NSString *value = nil;
    Py_BEGIN_ALLOW_THREADS
    NSMutableDictionary *query = KeychainQuery(service, account);
    query[(__bridge id)kSecReturnData] = @YES;
    query[(__bridge id)kSecMatchLimit] = (__bridge id)kSecMatchLimitOne;
    CFTypeRef data = NULL;
    status = SecItemCopyMatching((__bridge CFDictionaryRef)query, &data);
    if (status == errSecSuccess && data != NULL) {
        value = [[NSString alloc] initWithData:(__bridge_transfer NSData *)data encoding:NSUTF8StringEncoding];
    }
    Py_END_ALLOW_THREADS
    if (status == errSecItemNotFound) Py_RETURN_NONE;
    if (status != errSecSuccess) {
        PyErr_Format(PyExc_RuntimeError, "keychain read failed (%d)", (int)status);
        return NULL;
    }
    if (value == nil) Py_RETURN_NONE;
    return PyUnicode_FromString(value.UTF8String);
}

/// keychain_set(service, account, password) -> None. Nur nach dem ersten Entsperren lesbar, nie ins Backup.
static PyObject *native_keychain_set(PyObject *self, PyObject *args) {
    const char *service, *account, *password;
    if (!PyArg_ParseTuple(args, "sss", &service, &account, &password)) return NULL;
    OSStatus status;
    Py_BEGIN_ALLOW_THREADS
    NSData *secret = [[NSString stringWithUTF8String:password] dataUsingEncoding:NSUTF8StringEncoding];
    NSMutableDictionary *query = KeychainQuery(service, account);
    NSDictionary *update = @{
        (__bridge id)kSecValueData : secret,
        (__bridge id)kSecAttrAccessible : (__bridge id)kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
    };
    status = SecItemUpdate((__bridge CFDictionaryRef)query, (__bridge CFDictionaryRef)update);
    if (status == errSecItemNotFound) {
        [query addEntriesFromDictionary:update];
        status = SecItemAdd((__bridge CFDictionaryRef)query, NULL);
    }
    Py_END_ALLOW_THREADS
    if (status != errSecSuccess) {
        PyErr_Format(PyExc_RuntimeError, "keychain write failed (%d)", (int)status);
        return NULL;
    }
    Py_RETURN_NONE;
}

/// keychain_delete(service, account) -> bool (False, wenn es keinen Eintrag gab)
static PyObject *native_keychain_delete(PyObject *self, PyObject *args) {
    const char *service, *account;
    if (!PyArg_ParseTuple(args, "ss", &service, &account)) return NULL;
    OSStatus status;
    Py_BEGIN_ALLOW_THREADS
    status = SecItemDelete((__bridge CFDictionaryRef)KeychainQuery(service, account));
    Py_END_ALLOW_THREADS
    if (status == errSecItemNotFound) Py_RETURN_FALSE;
    if (status != errSecSuccess) {
        PyErr_Format(PyExc_RuntimeError, "keychain delete failed (%d)", (int)status);
        return NULL;
    }
    Py_RETURN_TRUE;
}

static PyMethodDef kNativeMethods[] = {
    {"keychain_get", native_keychain_get, METH_VARARGS, "Read a password from the iOS keychain."},
    {"keychain_set", native_keychain_set, METH_VARARGS, "Save a password in the iOS keychain."},
    {"keychain_delete", native_keychain_delete, METH_VARARGS, "Remove a password from the iOS keychain."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef kNativeModule = {
    PyModuleDef_HEAD_INIT, "_ordo_native", "Native helpers of the Ordo iOS app.", -1, kNativeMethods,
};

static PyObject *PyInit__ordo_native(void) { return PyModule_Create(&kNativeModule); }

#pragma mark - Start und Aufrufe

@implementation OrdoPython

+ (NSString *)dataDirectory {
    NSString *base = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
    return [base stringByAppendingPathComponent:@"Studi-Helfer"];
}

+ (NSString *)filesDirectory {
    NSString *docs = NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES).firstObject;
    return [docs stringByAppendingPathComponent:@"Uni"];
}

+ (NSString *)start {
    dispatch_once(&sOnce, ^{
        NSDate *t0 = [NSDate date];
        sStartError = [self startPython];
        if (sStartError) {
            NSLog(@"[Ordo] Python start failed: %@", sStartError);
        } else {
            NSLog(@"[Ordo] Python ready in %.0f ms", -[t0 timeIntervalSinceNow] * 1000);
        }
    });
    return sStartError;
}

+ (NSString *)startPython {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *res = NSBundle.mainBundle.resourcePath;
    NSString *data = [self dataDirectory];
    NSString *files = [self filesDirectory];
    [fm createDirectoryAtPath:data withIntermediateDirectories:YES attributes:nil error:nil];
    [fm createDirectoryAtPath:files withIntermediateDirectories:YES attributes:nil error:nil];
    // Uni-Dateien lassen sich jederzeit neu laden: nicht ins iCloud-Backup
    [[NSURL fileURLWithPath:files isDirectory:YES] setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:nil];

    setenv("STUDI_DATA_DIR", data.UTF8String, 1);
    setenv("ORDO_DEFAULT_TARGET", files.UTF8String, 1);
    setenv("ORDO_PLATFORM", "ios", 1);
    setenv("ORDO_APP_DIR", [res stringByAppendingPathComponent:@"ordo_app"].UTF8String, 1);
    setenv("ORDO_PACKAGES_DIR", [res stringByAppendingPathComponent:@"app_packages"].UTF8String, 1);
    setenv("NO_COLOR", "1", 1);
    setenv("PYTHON_COLORS", "0", 1);
    NSString *cafile = [res stringByAppendingPathComponent:@"app_packages/certifi/cacert.pem"];
    if ([fm fileExistsAtPath:cafile]) setenv("SSL_CERT_FILE", cafile.UTF8String, 0);

    PyImport_AppendInittab("_ordo_native", PyInit__ordo_native);

    PyPreConfig preconfig;
    PyPreConfig_InitIsolatedConfig(&preconfig);
    preconfig.utf8_mode = 1;
    PyStatus status = Py_PreInitialize(&preconfig);
    if (PyStatus_Exception(status)) return [NSString stringWithFormat:@"pre-initialize: %s", status.err_msg];

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.use_system_logger = 1; // print() landet im System-Log (Konsole, `log show`)
    config.buffered_stdio = 0;
    config.write_bytecode = 0; // App-Paket ist signiert und schreibgeschützt
    config.install_signal_handlers = 0;

    NSString *home = [res stringByAppendingPathComponent:@"python"];
    wchar_t *wide = Py_DecodeLocale(home.UTF8String, NULL);
    status = PyConfig_SetString(&config, &config.home, wide);
    PyMem_RawFree(wide);
    if (PyStatus_Exception(status)) {
        PyConfig_Clear(&config);
        return [NSString stringWithFormat:@"home: %s", status.err_msg];
    }
    status = PyConfig_Read(&config);
    if (PyStatus_Exception(status)) {
        PyConfig_Clear(&config);
        return [NSString stringWithFormat:@"read config: %s", status.err_msg];
    }
    status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status)) return [NSString stringWithFormat:@"initialize: %s", status.err_msg];

    // Pakete als site-Ordner (führt .pth aus), App-Code vorn im Suchpfad
    if (PyRun_SimpleString("import os, site, sys\n"
                           "site.addsitedir(os.environ['ORDO_PACKAGES_DIR'])\n"
                           "sys.path.insert(0, os.environ['ORDO_APP_DIR'])\n") != 0) {
        return @"sys.path setup failed";
    }
    PyObject *module = PyImport_ImportModule("studi_sync.appapi");
    if (module == NULL) {
        PyErr_Print();
        return @"import studi_sync.appapi failed";
    }
    sCallFn = PyObject_GetAttrString(module, "call");
    Py_DECREF(module);
    if (sCallFn == NULL) {
        PyErr_Print();
        return @"studi_sync.appapi.call missing";
    }
    // GIL freigeben: jeder Aufruf holt ihn sich auf seinem eigenen Thread (PyGILState_Ensure)
    PyEval_SaveThread();
    return nil;
}

+ (NSString *)call:(NSString *)method argsJSON:(NSString *)argsJSON {
    if ([self start] != nil) return kStartFailedJSON;
    NSString *out = nil;
    PyGILState_STATE gil = PyGILState_Ensure();
    PyObject *result = PyObject_CallFunction(sCallFn, "ss", method.UTF8String, argsJSON.UTF8String);
    if (result != NULL && PyUnicode_Check(result)) {
        const char *text = PyUnicode_AsUTF8(result);
        if (text != NULL) out = [NSString stringWithUTF8String:text];
    }
    if (result == NULL || out == nil) PyErr_Print();
    Py_XDECREF(result);
    PyGILState_Release(gil);
    return out ?: kCallFailedJSON;
}

@end
