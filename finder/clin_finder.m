// Clin nel Finder: la voce «Abilita Clin su questa cartella» direttamente nel menu del tasto destro.
//
// Un solo eseguibile, due parti. Dentro Clin.appex e' l'estensione del Finder: vive nella sandbox di macOS, non puo'
// aprire i documenti, legge solo l'elenco delle cartelle abilitate per scegliere la voce giusta. La scelta passa
// all'app che la contiene con un indirizzo `clin-finder:`, e l'app esegue `clin cartelle AZIONE CARTELLA`.
// Il pacchetto lo monta e lo firma clin_cartelle.py sul computer dell'utente. Per ricompilare: sh finder/compila.sh
#import <Cocoa/Cocoa.h>
#import <FinderSync/FinderSync.h>

extern int NSExtensionMain(int argc, const char *argv[]);
__attribute__((used)) static const char SORGENTE[] = "clin-sorgente:" CLIN_SORGENTE;

static id info(NSString *chiave) { return [NSBundle.mainBundle objectForInfoDictionaryKey:chiave]; }

// ------------------------------------------------------------------ estensione
@interface ClinMenu : FIFinderSync
@end

@implementation ClinMenu

- (instancetype)init {
    if ((self = [super init])) FIFinderSyncController.defaultController.directoryURLs = [NSSet setWithObject:[NSURL fileURLWithPath:@"/"]];
    return self;
}

- (NSArray<NSURL *> *)cartelle:(BOOL)sfondo {
    FIFinderSyncController *f = FIFinderSyncController.defaultController;
    NSArray<NSURL *> *scelte = sfondo ? (f.targetedURL ? @[f.targetedURL] : @[]) : f.selectedItemURLs;
    for (NSURL *u in scelte) if (!u.hasDirectoryPath || [@[@"app", @"photoslibrary", @"workflow"] containsObject:u.pathExtension.lowercaseString]) return @[];
    return scelte ?: @[];
}

- (NSMenu *)menuForMenuKind:(FIMenuKind)tipo {
    if (tipo != FIMenuKindContextualMenuForItems && tipo != FIMenuKindContextualMenuForContainer) return nil;
    BOOL sfondo = tipo == FIMenuKindContextualMenuForContainer;
    NSArray<NSURL *> *cartelle = [self cartelle:sfondo];
    if (!cartelle.count) return nil;
    NSData *dati = [NSData dataWithContentsOfFile:info(@"ClinElenco")];
    NSDictionary *letto = dati ? [NSJSONSerialization JSONObjectWithData:dati options:0 error:nil] : @{};
    BOOL ignoto = ![letto isKindOfClass:NSDictionary.class];        // elenco cifrato (CLIN_CHIAVE): si mostrano tutte le voci
    NSMutableSet<NSString *> *elenco = [NSMutableSet set];          // «Perché» si scrive in due modi: accenti uniti o staccati
    if (!ignoto) for (NSString *c in letto) [elenco addObject:c.precomposedStringWithCanonicalMapping];
    BOOL tutte = YES, dentro = NO;
    for (NSURL *u in cartelle) {
        NSString *p = u.path.precomposedStringWithCanonicalMapping;
        BOOL questa = [elenco containsObject:p];
        tutte = tutte && questa;
        if (!questa) for (NSString *c in elenco) dentro = dentro || [p hasPrefix:[c stringByAppendingString:@"/"]];
    }
    NSMenu *menu = [[NSMenu alloc] initWithTitle:@""];
    if (ignoto || (!tutte && !dentro)) [self voce:@"Abilita Clin su questa cartella" azione:@"abilita" sfondo:sfondo in:menu];
    if (ignoto || tutte) [self voce:@"Disabilita Clin su questa cartella" azione:@"disabilita" sfondo:sfondo in:menu];
    if (ignoto || tutte || dentro) [self voce:@"Cartelle abilitate in Clin" azione:@"finestra" sfondo:sfondo in:menu];
    return menu;
}

- (void)voce:(NSString *)titolo azione:(NSString *)azione sfondo:(BOOL)sfondo in:(NSMenu *)menu {
    // il Finder ricopia la voce e conserva solo titolo, tag e selettore: un selettore per azione
    SEL s = NSSelectorFromString([azione stringByAppendingString:@":"]);
    NSMenuItem *v = [menu addItemWithTitle:titolo action:s keyEquivalent:@""];
    v.target = self;
    v.tag = sfondo;
    NSImage *logo = [[NSBundle.mainBundle imageForResource:@"clin"] copy];
    logo.size = NSMakeSize(16, 16);
    v.image = logo;
}

- (void)abilita:(NSMenuItem *)v { [self chiedi:@"abilita" voce:v]; }
- (void)disabilita:(NSMenuItem *)v { [self chiedi:@"disabilita" voce:v]; }
- (void)finestra:(NSMenuItem *)v { [self chiedi:@"finestra" voce:v]; }

- (void)chiedi:(NSString *)azione voce:(NSMenuItem *)v {
    NSURLComponents *u = [NSURLComponents new];
    u.scheme = @"clin-finder";
    u.host = azione;
    NSMutableArray *voci = [NSMutableArray array];
    for (NSURL *c in [self cartelle:v.tag == 1]) [voci addObject:[NSURLQueryItem queryItemWithName:@"c" value:c.path]];
    u.queryItems = voci;
    [NSWorkspace.sharedWorkspace openURL:u.URL];
}
@end

// ------------------------------------------------------------------ app
@interface ClinApp : NSObject <NSApplicationDelegate>
@property BOOL chiamata;
@end

@implementation ClinApp

- (BOOL)chiedi:(NSString *)titolo testo:(NSString *)testo si:(NSString *)si no:(NSString *)no {
    NSAlert *a = [NSAlert new];
    a.messageText = titolo;
    a.informativeText = testo;
    [a addButtonWithTitle:si];
    if (no) [a addButtonWithTitle:no];
    [NSApp activateIgnoringOtherApps:YES];
    return [a runModal] == NSAlertFirstButtonReturn;
}

- (void)application:(NSApplication *)app openURLs:(NSArray<NSURL *> *)indirizzi {
    self.chiamata = YES;
    for (NSURL *i in indirizzi) {
        NSURLComponents *u = [NSURLComponents componentsWithURL:i resolvingAgainstBaseURL:NO];
        NSMutableArray *cartelle = [NSMutableArray array];
        for (NSURLQueryItem *q in u.queryItems) if ([q.name isEqual:@"c"] && [q.value hasPrefix:@"/"]) [cartelle addObject:q.value];
        // un indirizzo puo' aprirlo chiunque, anche una pagina web: solo queste azioni, e togliere la protezione chiede conferma
        if ([u.host isEqual:@"finestra"]) [self esegui:@"finestra" su:@[]];
        else if ([u.host isEqual:@"abilita"] && cartelle.count) [self esegui:@"abilita" su:cartelle];
        else if ([u.host isEqual:@"disabilita"] && cartelle.count
                 && [self chiedi:@"Disabilitare Clin?" si:@"Disabilita" cartelle:cartelle]) [self esegui:@"disabilita" su:cartelle];
    }
    [NSApp terminate:nil];
}

- (BOOL)chiedi:(NSString *)titolo si:(NSString *)si cartelle:(NSArray *)cartelle {
    return [self chiedi:titolo testo:[NSString stringWithFormat:@"%@\n\nL’IA potrà leggere gli originali. Le copie già fatte restano.",
                                      [cartelle componentsJoinedByString:@"\n"]] si:si no:@"Annulla"];
}

- (void)esegui:(NSString *)azione su:(NSArray *)cartelle {
    NSArray *programma = info(@"ClinProgramma");
    NSTask *t = [NSTask new];
    t.executableURL = [NSURL fileURLWithPath:programma[0]];
    t.arguments = [[[programma subarrayWithRange:NSMakeRange(1, programma.count - 1)] arrayByAddingObjectsFromArray:@[@"cartelle", azione]]
                   arrayByAddingObjectsFromArray:cartelle];
    NSMutableDictionary *ambiente = [NSProcessInfo.processInfo.environment mutableCopy];
    [ambiente addEntriesFromDictionary:info(@"ClinAmbiente")];
    t.environment = ambiente;
    NSPipe *errori = [NSPipe pipe];
    t.standardError = errori;
    t.standardOutput = NSFileHandle.fileHandleWithNullDevice;
    NSError *e = nil;
    if (![t launchAndReturnError:&e]) {
        [self chiedi:@"Clin non parte" testo:@"Il programma è stato spostato o tolto: ripetere l’installazione." si:@"OK" no:nil];
        return;
    }
    NSData *detto = [errori.fileHandleForReading readDataToEndOfFile];
    [t waitUntilExit];
    if (t.terminationStatus) [self chiedi:@"Clin" testo:[[NSString alloc] initWithData:detto encoding:NSUTF8StringEncoding] ?: @"Non riuscito." si:@"OK" no:nil];
}

- (void)applicationDidFinishLaunching:(NSNotification *)n {
    // aperta da sola (dall'installazione o con un doppio clic): se manca il permesso lo chiede
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, NSEC_PER_SEC), dispatch_get_main_queue(), ^{
        if (self.chiamata) return;
        if (FIFinderSyncController.isExtensionEnabled) {
            if (![NSProcessInfo.processInfo.arguments containsObject:@"installa"])      // un aggiornamento non disturba
                [self chiedi:@"Clin è nel Finder" testo:@"Tasto destro su una cartella, «Abilita Clin su questa cartella»." si:@"OK" no:nil];
        } else if ([self chiedi:@"Aggiungere Clin al tasto destro?" testo:@"Nelle impostazioni scorri in fondo, fino a «Estensioni». Premi ⓘ accanto a «Clin nel Finder» e accendi l’interruttore. Si fa una volta sola."
                           si:@"Apri impostazioni" no:@"Non ora"]) {
            [self impostazioni];
            // la richiesta parte in un altro processo: chiudersi subito la farebbe perdere
            dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{ [NSApp terminate:nil]; });
            return;
        }
        [NSApp terminate:nil];
    });
}

- (void)impostazioni {
    // da macOS 15 le estensioni stanno in fondo a «Elementi login»: l'indirizzo ci porta, ma non sempre scorre da solo
    if (@available(macOS 15.0, *)) {
        if ([NSWorkspace.sharedWorkspace openURL:[NSURL URLWithString:@"x-apple.systempreferences:com.apple.LoginItems-Settings.extension?ExtensionItems"]]) return;
    }
    [FIFinderSyncController showExtensionManagementInterface];
}
@end

int main(int argc, const char *argv[]) {
    if ([NSBundle.mainBundle.bundlePath hasSuffix:@".appex"]) return NSExtensionMain(argc, argv);
    @autoreleasepool {
        static ClinApp *app;
        app = [ClinApp new];
        NSApplication.sharedApplication.delegate = app;
        [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
        [NSApp run];
    }
    return 0;
}
